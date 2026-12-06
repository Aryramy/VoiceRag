import re
import time
import json
import asyncio
import logging
from typing import Dict, Any, List, Optional, AsyncGenerator
from urllib.parse import urlparse
import httpx
import psutil

logger = logging.getLogger("local_llm_service")

ALLOWED_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "host.docker.internal"}


def is_masked_key(key: Optional[str]) -> bool:
    """Returns True if the API key is empty, masked with asterisks or ellipsis."""
    if not key:
        return True
    k = str(key).strip()
    if not k:
        return True
    if re.fullmatch(r"\*+", k):
        return True
    if "..." in k:
        return True
    return False


def resolve_local_api_key(api_key: Optional[str] = None) -> str:
    """
    Returns the resolved unmasked API key for local LLM requests.
    Falls back to settings.LOCAL_LLM_API_KEY if the provided key is omitted or masked.
    """
    if api_key and not is_masked_key(api_key):
        return api_key.strip()
    try:
        from app.config import settings
        vault_key = getattr(settings, "LOCAL_LLM_API_KEY", "") or ""
        if vault_key and not is_masked_key(vault_key):
            return vault_key.strip()
    except Exception:
        pass
    return ""


class LocalSSRFError(ValueError):
    """Raised when a local LLM URL violates loopback-only SSRF constraints."""
    pass


def validate_and_normalize_local_url(raw_url: str, require_v1: bool = False) -> str:
    """
    Validates and normalizes local loopback URLs to prevent Server-Side Request Forgery (SSRF).
    
    Rules:
    - Handle bare host:port without scheme (e.g. "127.0.0.1:11434" or "localhost:9931") by prepending "http://".
    - Scheme must be strictly 'http' (unencrypted local IPC).
    - Host must be one of: 127.0.0.1, localhost, ::1, host.docker.internal.
    - Embedded credentials (user:pass@) are strictly prohibited.
    - Port must be between 1 and 65535.
    - If require_v1=True, normalizes path to end with '/v1'.
    - If require_v1=False, normalizes path to root or strips trailing '/v1'.
    """
    url = (raw_url or "").strip()
    if not url:
        raise LocalSSRFError("Local server URL cannot be empty.")
    if "://" not in url:
        url = f"http://{url}"

    if not url.startswith("http://"):
        raise LocalSSRFError(
            f"Invalid scheme. Only unencrypted http:// loopback connections are permitted for local LLM runtimes, got: {url}"
        )

    try:
        parsed = urlparse(url)
    except Exception as e:
        raise LocalSSRFError(f"Malformed local URL: {e}")

    if parsed.username or parsed.password:
        raise LocalSSRFError("Embedded user credentials in local LLM URLs are strictly prohibited.")

    hostname = (parsed.hostname or "").lower().strip("[]")
    if hostname not in ALLOWED_LOCAL_HOSTS:
        raise LocalSSRFError(
            f"Blocked host: '{hostname}' is not an authorized local loopback host. Allowed: {sorted(ALLOWED_LOCAL_HOSTS)}"
        )

    port = parsed.port or 80
    if port < 1 or port > 65535:
        raise LocalSSRFError(f"Port {port} is out of valid range (1-65535).")

    host_str = f"[{hostname}]" if ":" in hostname else hostname
    base = f"http://{host_str}:{port}" if parsed.port else f"http://{host_str}"
    path = parsed.path.rstrip("/")

    if require_v1:
        if not path.endswith("/v1"):
            path = f"{path}/v1" if path else "/v1"
        return f"{base}{path}"
    else:
        # Strip trailing /v1 if root server base URL is requested
        if path.endswith("/v1"):
            path = path[:-3].rstrip("/")
        return f"{base}{path}" if path else base


class ThinkTagScrubber:
    """
    Stateful streaming buffer that removes <think>...</think> reasoning tags
    across arbitrary token chunk boundaries.
    """

    def __init__(self):
        self.in_think = False
        self.saw_think = False
        self.buffer = ""

    def feed(self, chunk: str) -> str:
        """
        Feeds a newly arrived text chunk into the scrubber.
        Returns the non-thinking text ready to be spoken or displayed.
        """
        if not chunk:
            return ""

        self.buffer += chunk
        out: List[str] = []

        while self.buffer:
            if self.in_think:
                end_idx = self.buffer.lower().find("</think>")
                if end_idx != -1:
                    self.in_think = False
                    self.buffer = self.buffer[end_idx + len("</think>"):]
                else:
                    # Keep partial matching suffix for '</think>' if buffer ends with it
                    prefix_matched = False
                    low_buf = self.buffer.lower()
                    target = "</think>"
                    for i in range(len(target) - 1, 0, -1):
                        if low_buf.endswith(target[:i]):
                            self.buffer = self.buffer[-i:]
                            prefix_matched = True
                            break
                    if not prefix_matched:
                        self.buffer = ""
                    break
            else:
                start_idx = self.buffer.lower().find("<think>")
                if start_idx != -1:
                    out.append(self.buffer[:start_idx])
                    self.in_think = True
                    self.saw_think = True
                    self.buffer = self.buffer[start_idx + len("<think>"):]
                else:
                    # Keep partial matching suffix for '<think>' if buffer ends with it
                    prefix_matched = False
                    low_buf = self.buffer.lower()
                    target = "<think>"
                    for i in range(len(target) - 1, 0, -1):
                        if low_buf.endswith(target[:i]):
                            out.append(self.buffer[:-i])
                            self.buffer = self.buffer[-i:]
                            prefix_matched = True
                            break
                    if not prefix_matched:
                        out.append(self.buffer)
                        self.buffer = ""
                    break

        return "".join(out)

    def flush(self) -> str:
        """Flushes any remaining text when token stream completes."""
        if self.in_think:
            self.buffer = ""
            return ""
        rem = self.buffer
        self.buffer = ""
        return rem


def get_system_hardware_profile() -> Dict[str, Any]:
    """
    Inspects host memory and processor capacity using psutil.
    Recommends a local chat model preset based on available RAM.
    """
    mem = psutil.virtual_memory()
    total_ram_gb = round(mem.total / (1024 ** 3), 2)
    available_ram_gb = round(mem.available / (1024 ** 3), 2)
    cpu_count = psutil.cpu_count(logical=True) or 2

    # Presets threshold mapping aligned with curated local catalog:
    # fast_laptop: 8GB min
    # balanced_recommended: 12GB min
    # high_accuracy_gpu: 20GB min
    if total_ram_gb >= 20.0:
        recommended_preset = "high_accuracy_gpu"
        recommended_model = "qwen3:8b"
    elif total_ram_gb >= 12.0:
        recommended_preset = "balanced_recommended"
        recommended_model = "qwen3.5:4b"
    else:
        recommended_preset = "fast_laptop"
        recommended_model = "gemma3:1b"

    return {
        "total_ram_gb": total_ram_gb,
        "available_ram_gb": available_ram_gb,
        "cpu_count": cpu_count,
        "recommended_preset": recommended_preset,
        "recommended_preset_id": recommended_preset,
        "recommended_model": recommended_model,
    }


async def get_ollama_status(base_url: str = "http://127.0.0.1:11434") -> Dict[str, Any]:
    """
    Queries Ollama '/api/tags' and '/api/ps' to inspect available and currently running models.
    Treats '/api/tags' as primary health check (timeout 5.0s, trust_env=False).
    Makes '/api/ps' best-effort.
    Probes fallback candidates (localhost, 127.0.0.1, [::1]) if the primary host refuses connection.
    Returns error_detail string on failure.
    """
    clean_url = validate_and_normalize_local_url(base_url, require_v1=False)
    parsed = urlparse(clean_url)
    port = parsed.port or 11434
    host = (parsed.hostname or "127.0.0.1").lower().strip("[]")

    candidates = [clean_url]
    if host in ("127.0.0.1", "localhost", "::1"):
        fallbacks = [f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}"]
        for fb in fallbacks:
            if fb not in candidates:
                candidates.append(fb)

    models: List[str] = []
    running_models: List[str] = []
    version = ""
    error = None
    error_detail = None
    online = False
    active_url = clean_url

    for cand in candidates:
        try:
            timeout_cfg = httpx.Timeout(connect=3.0, read=5.0, write=5.0, pool=5.0)
            async with httpx.AsyncClient(base_url=cand, timeout=timeout_cfg, follow_redirects=False, trust_env=False) as client:
                # 1. Primary Health Check: /api/tags
                tags_resp = await client.get("/api/tags")
                if tags_resp.status_code == 200:
                    online = True
                    active_url = cand
                    try:
                        data = tags_resp.json()
                        models = [m.get("name") for m in data.get("models", []) if m.get("name")]
                    except Exception as parse_err:
                        logger.warning(f"[OllamaStatus] JSON parse error from {cand}/api/tags: {parse_err}")

                    # 2. Best-effort version check
                    try:
                        ver_resp = await client.get("/api/version")
                        if ver_resp.status_code == 200:
                            version = ver_resp.json().get("version", "")
                    except Exception as v_err:
                        logger.debug(f"[OllamaStatus] Optional /api/version failed on {cand}: {v_err}")

                    # 3. Best-effort /api/ps check
                    try:
                        ps_resp = await client.get("/api/ps")
                        if ps_resp.status_code == 200:
                            ps_data = ps_resp.json()
                            running_models = [m.get("name") for m in ps_data.get("models", []) if m.get("name")]
                    except Exception as ps_err:
                        logger.debug(f"[OllamaStatus] Optional /api/ps check failed on {cand}: {ps_err}")

                    break
                else:
                    error_detail = f"Ollama returned HTTP status {tags_resp.status_code} on {cand}/api/tags"
        except Exception as e:
            error_detail = f"Connection failed to {cand}: {type(e).__name__}: {str(e)}"
            continue

    if not online:
        error = f"Ollama engine unreachable on port {port}"
        if not error_detail:
            error_detail = f"Failed to connect to Ollama at {clean_url}. Ensure Ollama is running ('ollama serve')."

    hw = get_system_hardware_profile()

    return {
        "online": online,
        "ollama_running": online,
        "runtime": "ollama",
        "version": version,
        "models": models,
        "installed_models": models,
        "running_models": running_models,
        "hardware": hw,
        "error": error,
        "error_detail": error_detail if not online else None,
        "base_url": active_url
    }


async def get_local_server_status(
    runtime: Optional[str] = None,
    base_url: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Unified status inspector for all supported local LLM runtimes (Ollama, llama.cpp, LM Studio, vLLM).
    - If runtime is Ollama: queries /api/tags and /api/ps.
    - If runtime is llama.cpp: queries /health (unauthenticated) and /v1/models (authenticated with Bearer token).
    - If runtime is LM Studio or vLLM: queries /v1/models (authenticated with Bearer token if configured).
    - Automatically infers runtime from loopback ports (9931/8080 -> llamacpp, 1234 -> lmstudio, 8000 -> vllm).
    - Resolves masked API keys (e.g. 'local-...c033') to the vaulted settings.LOCAL_LLM_API_KEY.
    """
    from app.config import settings

    raw_url = (base_url or getattr(settings, "LOCAL_LLM_URL", "") or "http://127.0.0.1:11434").strip()
    clean_base = validate_and_normalize_local_url(raw_url, require_v1=False)
    parsed = urlparse(clean_base)
    port = parsed.port or 11434

    # Determine runtime
    rt = (runtime or "").lower().strip()
    if not rt:
        if port in (9931, 8080):
            rt = "llamacpp"
        elif port == 1234:
            rt = "lmstudio"
        elif port == 8000:
            rt = "vllm"
        elif "/v1" in raw_url and port != 11434:
            rt = "llamacpp"
        elif getattr(settings, "LOCAL_CHAT_RUNTIME", None):
            rt = settings.LOCAL_CHAT_RUNTIME.lower().strip()
        else:
            rt = "ollama"

    # If runtime is ollama, delegate directly to get_ollama_status
    if rt == "ollama":
        res = await get_ollama_status(raw_url)
        res["runtime"] = "ollama"
        return res

    clean_key = resolve_local_api_key(api_key)
    clean_v1 = validate_and_normalize_local_url(raw_url, require_v1=True)
    timeout_cfg = httpx.Timeout(connect=2.5, read=4.0, write=4.0, pool=4.0)

    online = False
    version = rt
    models: List[str] = []
    error = None
    error_detail = None
    headers = {"Authorization": f"Bearer {clean_key}"} if clean_key else {}

    try:
        async with httpx.AsyncClient(timeout=timeout_cfg, follow_redirects=False, trust_env=False) as client:
            # 1. For llama.cpp: check public /health endpoint first (safe, never triggers 401)
            if rt == "llamacpp":
                try:
                    health_resp = await client.get(f"{clean_base}/health")
                    if health_resp.status_code in (200, 204):
                        online = True
                        h_data = health_resp.json() if health_resp.content else {}
                        h_status = h_data.get("status", "ok")
                        if h_status != "ok":
                            version = f"llamacpp ({h_status})"
                except Exception as h_err:
                    logger.debug(f"[LocalStatus] /health probe failed on {clean_base}: {h_err}")

            # 2. Query OpenAI-compatible /v1/models
            models_url = f"{clean_v1}/models"
            try:
                models_resp = await client.get(models_url, headers=headers)
                if models_resp.status_code == 200:
                    online = True
                    m_data = models_resp.json()
                    # Check "data" list (OpenAI standard)
                    if "data" in m_data and isinstance(m_data["data"], list):
                        for m in m_data["data"]:
                            mid = m.get("id") or m.get("name")
                            if mid and mid not in models:
                                models.append(mid)
                    # Check "models" list (llama.cpp variant)
                    if "models" in m_data and isinstance(m_data["models"], list):
                        for m in m_data["models"]:
                            mname = m.get("name") or m.get("model") or m.get("id")
                            if mname and mname not in models:
                                models.append(mname)
                elif models_resp.status_code == 401:
                    if not online:
                        online = True  # Server process is definitely alive
                    error = "HTTP 401: Unauthorized"
                    error_detail = "Invalid or missing Local API Key. Please verify your API Key matches the server's --api-key / --api-key-file."
                else:
                    if not online:
                        error_detail = f"Server returned HTTP {models_resp.status_code} on {models_url}"
            except Exception as m_err:
                if not online:
                    error_detail = f"Connection failed to {models_url}: {type(m_err).__name__}: {str(m_err)}"

    except Exception as exc:
        error_detail = f"Failed to connect to {rt} at {clean_base}: {type(exc).__name__}: {str(exc)}"

    if not online:
        error = f"{rt} engine unreachable on port {port}"
        if not error_detail:
            error_detail = f"Cannot reach {rt} at {clean_base}. Ensure the server is running."

    hw = get_system_hardware_profile()

    return {
        "online": online,
        "runtime": rt,
        "ollama_running": False,
        "version": version,
        "models": models,
        "installed_models": models,
        "running_models": models,
        "hardware": hw,
        "error": error,
        "error_detail": error_detail if not online or error else None,
        "base_url": raw_url,
        "auth_configured": bool(clean_key),
    }


async def auto_detect_local_servers() -> List[Dict[str, Any]]:
    """
    Probes common local LLM ports in parallel with 1.0s timeout and follow_redirects=False.
    """
    probe_targets = [
        {"port": 11434, "name": "Ollama", "runtime": "ollama", "check_path": "/api/tags", "v1": False},
        {"port": 1234, "name": "LM Studio", "runtime": "lmstudio", "check_path": "/v1/models", "v1": True},
        {"port": 9931, "name": "llama.cpp", "runtime": "llamacpp", "check_path": "/health", "v1": True},
        {"port": 8080, "name": "llama.cpp (Alt)", "runtime": "llamacpp", "check_path": "/health", "v1": True},
        {"port": 8000, "name": "vLLM", "runtime": "vllm", "check_path": "/v1/models", "v1": True},
    ]

    clean_key = resolve_local_api_key()
    auth_headers = {"Authorization": f"Bearer {clean_key}"} if clean_key else {}

    async def probe_one(target: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        base_host = f"http://127.0.0.1:{target['port']}"
        check_url = f"{base_host}{target['check_path']}"
        target_url = f"{base_host}/v1" if target.get("v1") else base_host
        try:
            async with httpx.AsyncClient(timeout=1.0, follow_redirects=False, trust_env=False) as client:
                headers = auth_headers if target.get("v1") and target["check_path"] != "/health" else {}
                resp = await client.get(check_url, headers=headers)
                if resp.status_code in (200, 204):
                    models: List[str] = []
                    try:
                        data = resp.json()
                        if target["runtime"] == "ollama":
                            models = [m.get("name") for m in data.get("models", []) if m.get("name")]
                        elif "data" in data and isinstance(data["data"], list):
                            models = [m.get("id") for m in data["data"] if isinstance(m, dict) and "id" in m]
                        elif "models" in data and isinstance(data["models"], list):
                            models = [m.get("name") or m.get("model") or m.get("id") for m in data["models"] if isinstance(m, dict)]
                    except Exception:
                        pass

                    # If llama.cpp /health succeeded but model list is empty, try /v1/models with key
                    if target["runtime"] == "llamacpp" and not models:
                        try:
                            m_resp = await client.get(f"{base_host}/v1/models", headers=auth_headers)
                            if m_resp.status_code == 200:
                                m_data = m_resp.json()
                                if "data" in m_data and isinstance(m_data["data"], list):
                                    models = [m.get("id") for m in m_data["data"] if isinstance(m, dict) and "id" in m]
                                elif "models" in m_data and isinstance(m_data["models"], list):
                                    models = [m.get("name") or m.get("model") or m.get("id") for m in m_data["models"] if isinstance(m, dict)]
                        except Exception:
                            pass

                    return {
                        "port": target["port"],
                        "name": target["name"],
                        "runtime": target["runtime"],
                        "url": target_url,
                        "models": models,
                        "online": True
                    }
        except Exception:
            return None
        return None

    results = await asyncio.gather(*(probe_one(t) for t in probe_targets))
    return [r for r in results if r is not None]


async def stream_ollama_pull(model_tags: str | List[str], base_url: str = "http://127.0.0.1:11434") -> AsyncGenerator[str, None]:
    """
    Streams Server-Sent Events (SSE) representing download progress from Ollama /api/pull.
    Parses NDJSON chunks and yields formatted SSE events (`data: {...}\n\n`).
    """
    clean_url = validate_and_normalize_local_url(base_url, require_v1=False)
    tags = [model_tags] if isinstance(model_tags, str) else list(model_tags)

    for tag in tags:
        tag = tag.strip()
        if not tag:
            continue

        pull_url = f"{clean_url}/api/pull"
        yield f"data: {json.dumps({'status': 'pulling', 'model': tag, 'message': f'Starting pull for {tag}...' })}\n\n"

        try:
            timeout_cfg = httpx.Timeout(connect=5.0, read=3600.0, write=5.0, pool=5.0)
            async with httpx.AsyncClient(timeout=timeout_cfg, follow_redirects=False, trust_env=False) as client:
                async with client.stream("POST", pull_url, json={"name": tag, "stream": True}) as response:
                    if response.status_code != 200:
                        err_bytes = await response.aread()
                        err_str = err_bytes.decode(errors="replace")
                        yield f"data: {json.dumps({'status': 'error', 'model': tag, 'error': f'Ollama pull failed ({response.status_code}): {err_str}'})}\n\n"
                        return

                    async for line in response.aiter_lines():
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            payload = json.loads(line)
                            payload["model"] = tag
                            yield f"data: {json.dumps(payload)}\n\n"
                        except Exception:
                            yield f"data: {json.dumps({'status': line, 'model': tag})}\n\n"

            yield f"data: {json.dumps({'status': 'success', 'model': tag, 'completed': True})}\n\n"
        except Exception as exc:
            logger.error(f"[OllamaPull] Exception during model pull for {tag}: {exc}")
            yield f"data: {json.dumps({'status': 'error', 'model': tag, 'error': str(exc)})}\n\n"


async def stream_local_chat(
    runtime: str = "ollama",
    base_url: str = "http://127.0.0.1:11434",
    model: str = "",
    messages: Optional[List[Dict[str, str]]] = None,
    max_tokens: int = 200,
    temperature: float = 0.1,
    disable_thinking: bool = True,
    scrub_think_tags: bool = True,
    api_key: str = "",
    num_ctx: int = 4096,
    usage_out: Optional[Dict[str, Any]] = None,
) -> AsyncGenerator[str, None]:
    """
    Unified streaming generator for local LLM engines.
    
    Supports:
    - Ollama native /api/chat endpoint (with think: False, keep_alive: "10m", and num_predict).
    - OpenAI-compatible /v1/chat/completions endpoint (LM Studio, llama.cpp, vLLM).
    - ThinkTagScrubber filtering reasoning tokens in real-time.
    """
    if not messages:
        messages = [{"role": "user", "content": "Hello"}]

    scrubber = ThinkTagScrubber() if scrub_think_tags else None
    rt = (runtime or "ollama").lower().strip()
    clean_api_key = resolve_local_api_key(api_key)

    if rt == "ollama":
        clean_url = validate_and_normalize_local_url(base_url, require_v1=False)
        chat_url = f"{clean_url}/api/chat"

        payload: Dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
            "keep_alive": "10m",
            "options": {
                "num_predict": max_tokens,
                "temperature": temperature,
                "num_ctx": num_ctx,
            }
        }
        if disable_thinking:
            payload["think"] = False

        headers = {"Content-Type": "application/json"}
        if clean_api_key:
            headers["Authorization"] = f"Bearer {clean_api_key}"

        timeout_cfg = httpx.Timeout(connect=10.0, read=240.0, write=30.0, pool=10.0)
        async with httpx.AsyncClient(timeout=timeout_cfg, follow_redirects=False, trust_env=False) as client:
            async with client.stream("POST", chat_url, json=payload, headers=headers) as resp:
                if resp.status_code != 200:
                    err_msg = (await resp.aread()).decode(errors="replace")
                    raise RuntimeError(f"Ollama chat call failed ({resp.status_code}): {err_msg}")

                async for line in resp.aiter_lines():
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        data = json.loads(line)
                        if data.get("done"):
                            prompt_eval_count = data.get("prompt_eval_count", 0)
                            prompt_eval_duration = data.get("prompt_eval_duration", 0) or 0
                            prompt_eval_ms = round(prompt_eval_duration / 1_000_000, 2) if prompt_eval_duration > 100_000 else round(float(prompt_eval_duration), 2)
                            eval_count = data.get("eval_count", 0)
                            if usage_out is not None:
                                usage_out["input_tokens"] = int(prompt_eval_count or 0)
                                usage_out["output_tokens"] = int(eval_count or 0)
                                usage_out["has_usage"] = bool(prompt_eval_count or eval_count)
                            eval_duration = data.get("eval_duration", 0) or 0
                            eval_ms = round(eval_duration / 1_000_000, 2) if eval_duration > 100_000 else round(float(eval_duration), 2)
                            load_duration = data.get("load_duration", 0) or 0
                            load_ms = round(load_duration / 1_000_000, 2) if load_duration > 100_000 else round(float(load_duration), 2)
                            logger.info(
                                f"[LocalLLM][Ollama Telemetry] prompt_eval_count={prompt_eval_count} "
                                f"prompt_eval_ms={prompt_eval_ms:.1f}ms ({prompt_eval_ms/1000:.2f}s) | "
                                f"eval_count={eval_count} eval_ms={eval_ms:.1f}ms ({eval_ms/1000:.2f}s) | "
                                f"load_ms={load_ms:.1f}ms"
                            )

                        chunk_text = data.get("message", {}).get("content", "")
                        if chunk_text:
                            if scrubber:
                                clean_chunk = scrubber.feed(chunk_text)
                                if clean_chunk:
                                    yield clean_chunk
                            else:
                                yield chunk_text
                    except Exception:
                        continue

    else:
        # OpenAI-compatible local server (LM Studio, llama.cpp, vLLM, etc.)
        clean_v1_url = validate_and_normalize_local_url(base_url, require_v1=True)
        chat_url = f"{clean_v1_url}/chat/completions"

        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if disable_thinking:
            payload["chat_template_kwargs"] = {"thinking": False}

        headers = {"Content-Type": "application/json"}
        if clean_api_key:
            headers["Authorization"] = f"Bearer {clean_api_key}"

        timeout_cfg = httpx.Timeout(connect=10.0, read=240.0, write=30.0, pool=10.0)
        async with httpx.AsyncClient(timeout=timeout_cfg, follow_redirects=False, trust_env=False) as client:
            async with client.stream("POST", chat_url, json=payload, headers=headers) as resp:
                if resp.status_code != 200:
                    err_msg = (await resp.aread()).decode(errors="replace")
                    raise RuntimeError(f"Local OpenAI chat endpoint failed ({resp.status_code}): {err_msg}")

                async for line in resp.aiter_lines():
                    line = line.strip()
                    if not line or not line.startswith("data: "):
                        continue
                    data_str = line[len("data: "):].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        data = json.loads(data_str)
                        if usage_out is not None and isinstance(data.get("usage"), dict):
                            u_obj = data["usage"]
                            usage_out["input_tokens"] = int(u_obj.get("prompt_tokens") or u_obj.get("input_tokens") or 0)
                            usage_out["output_tokens"] = int(u_obj.get("completion_tokens") or u_obj.get("output_tokens") or 0)
                            usage_out["has_usage"] = bool(usage_out["input_tokens"] or usage_out["output_tokens"])
                        choices = data.get("choices", [])
                        if choices:
                            delta = choices[0].get("delta", {})
                            chunk_text = delta.get("content", "")
                            if chunk_text:
                                if scrubber:
                                    clean_chunk = scrubber.feed(chunk_text)
                                    if clean_chunk:
                                        yield clean_chunk
                                else:
                                    yield chunk_text
                    except Exception:
                        continue

    if scrubber:
        final_chunk = scrubber.flush()
        if final_chunk:
            yield final_chunk


async def test_local_connection(
    runtime: str = "ollama",
    base_url: str = "http://127.0.0.1:11434",
    model: str = "",
    api_key: str = "",
) -> Dict[str, Any]:
    """
    Tests connectivity to the designated local LLM server.
    Measures tokens per second throughput using a 10-token probe.
    Verifies voice-readiness (>= 15 tokens/sec).
    Returns plain-English, actionable error messages on failure.
    """
    rt = (runtime or "ollama").lower().strip()
    target_model = model.strip()
    clean_key = resolve_local_api_key(api_key)

    # 1. Validate URL first
    try:
        clean_url = validate_and_normalize_local_url(base_url, require_v1=(rt != "ollama"))
    except LocalSSRFError as e:
        return {
            "success": False,
            "runtime": rt,
            "model": target_model,
            "base_url": base_url,
            "tokens_per_sec": 0.0,
            "voice_ready": False,
            "has_think_tags": False,
            "probe_output": "",
            "latency_ms": 0.0,
            "error": str(e),
            "message": f"Security restriction: {str(e)}"
        }

    # 2. Check server reachability and model list
    server_online = False
    available_models: List[str] = []
    try:
        if rt == "ollama":
            status = await get_ollama_status(clean_url)
            server_online = status.get("online", False)
            available_models = status.get("models", [])
            if not server_online:
                return {
                    "success": False,
                    "runtime": rt,
                    "model": target_model,
                    "base_url": clean_url,
                    "tokens_per_sec": 0.0,
                    "voice_ready": False,
                    "has_think_tags": False,
                    "probe_output": "",
                    "latency_ms": 0.0,
                    "error": status.get("error") or "Ollama server unreachable",
                    "message": f"Ollama is not running on {clean_url}. Please launch Ollama using 'ollama serve' or start the Ollama desktop application."
                }
        else:
            async with httpx.AsyncClient(timeout=3.0, follow_redirects=False, trust_env=False) as client:
                models_url = f"{clean_url}/models"
                headers = {"Authorization": f"Bearer {clean_key}"} if clean_key else {}
                resp = await client.get(models_url, headers=headers)
                if resp.status_code == 200:
                    server_online = True
                    data = resp.json()
                    available_models = [m.get("id") for m in data.get("data", []) if isinstance(m, dict) and "id" in m]
                    if not available_models and "models" in data and isinstance(data["models"], list):
                        available_models = [m.get("name") or m.get("model") or m.get("id") for m in data["models"] if isinstance(m, dict)]
                elif resp.status_code == 401:
                    return {
                        "success": False,
                        "runtime": rt,
                        "model": target_model,
                        "base_url": clean_url,
                        "tokens_per_sec": 0.0,
                        "voice_ready": False,
                        "has_think_tags": False,
                        "probe_output": "",
                        "latency_ms": 0.0,
                        "error": "HTTP 401: Unauthorized",
                        "message": f"Authentication failed on {rt} ({clean_url}): HTTP 401 Unauthorized. Please verify the Local API Key matches the server's --api-key / --api-key-file."
                    }
    except Exception as exc:
        return {
            "success": False,
            "runtime": rt,
            "model": target_model,
            "base_url": clean_url,
            "tokens_per_sec": 0.0,
            "voice_ready": False,
            "has_think_tags": False,
            "probe_output": "",
            "latency_ms": 0.0,
            "error": str(exc),
            "message": f"Cannot connect to {rt} at {clean_url}. Ensure the local server is running and listening on loopback."
        }

    # If model is omitted, select first available or fail
    if not target_model:
        if available_models:
            target_model = available_models[0]
        else:
            return {
                "success": False,
                "runtime": rt,
                "model": "",
                "base_url": clean_url,
                "tokens_per_sec": 0.0,
                "voice_ready": False,
                "has_think_tags": False,
                "probe_output": "",
                "latency_ms": 0.0,
                "error": "No model specified",
                "message": f"Connected to {rt}, but no models are loaded. Please pull or load a model first."
            }

    # Verify target model is available if models list is non-empty
    if available_models and target_model not in available_models:
        # Check partial tag match (e.g. 'qwen3.5:4b' vs 'qwen3.5:4b-instruct')
        has_match = any(target_model in m or m.startswith(target_model.split(":")[0]) for m in available_models)
        if not has_match:
            return {
                "success": False,
                "runtime": rt,
                "model": target_model,
                "base_url": clean_url,
                "tokens_per_sec": 0.0,
                "voice_ready": False,
                "has_think_tags": False,
                "probe_output": "",
                "latency_ms": 0.0,
                "error": f"Model '{target_model}' not found",
                "message": f"Model '{target_model}' was not found in {rt}. Available models: {', '.join(available_models[:5]) or 'none'}. Please download it first."
            }

    # 3. 10-token probe to measure throughput and check <think> tags
    probe_messages = [
        {"role": "user", "content": "Count from 1 to 5: 1, 2,"}
    ]
    tokens_received = 0
    raw_chunks: List[str] = []
    has_think_tags = False

    t0 = time.perf_counter()
    first_token_time = None
    try:
        async for chunk in stream_local_chat(
            runtime=rt,
            base_url=clean_url,
            model=target_model,
            messages=probe_messages,
            max_tokens=10,
            temperature=0.0,
            disable_thinking=True,
            scrub_think_tags=False,  # Keep raw to detect if think tags leaked
            api_key=clean_key,
        ):
            if first_token_time is None:
                first_token_time = time.perf_counter()
            tokens_received += 1
            raw_chunks.append(chunk)
            if "<think>" in chunk.lower() or "</think>" in chunk.lower():
                has_think_tags = True
    except Exception as exc:
        return {
            "success": False,
            "runtime": rt,
            "model": target_model,
            "base_url": clean_url,
            "tokens_per_sec": 0.0,
            "voice_ready": False,
            "has_think_tags": False,
            "probe_output": "",
            "latency_ms": 0.0,
            "error": str(exc),
            "message": f"Inference test failed on model '{target_model}': {str(exc)}"
        }

    total_time = max(0.001, time.perf_counter() - t0)
    latency_ms = round(total_time * 1000, 1)
    
    # Estimate tokens per second
    tps = round(tokens_received / total_time, 1) if tokens_received > 0 else 0.0
    voice_ready = tps >= 15.0

    probe_output = "".join(raw_chunks).strip()
    if "<think>" in probe_output.lower():
        has_think_tags = True

    status_desc = "Optimal for Voice AI" if voice_ready else "Sub-optimal for Voice (< 15 t/s, recommend lighter model)"
    return {
        "success": True,
        "runtime": rt,
        "model": target_model,
        "base_url": clean_url,
        "tokens_per_sec": tps,
        "voice_ready": voice_ready,
        "has_think_tags": has_think_tags,
        "probe_output": probe_output,
        "latency_ms": latency_ms,
        "error": None,
        "message": f"Connected to {rt} successfully! Throughput: {tps} tokens/sec ({status_desc})."
    }
