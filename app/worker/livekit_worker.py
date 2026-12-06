import asyncio
import os
import sys


import json
import re
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
import logging
from dotenv import load_dotenv

# Ensure project root is in sys.path for direct script execution
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

load_dotenv()

from app.config import settings, resolve_tts_voice, get_voice_display_name
from app.core.intents import (
    is_noise_or_phantom,
    get_noise_or_phantom_reason,
    normalize_transcript,
    classify_social_intent,
    detect_social_language,
    select_social_response,
)

# Populate environment variables
os.environ.setdefault("LIVEKIT_URL", settings.LIVEKIT_URL or "ws://127.0.0.1:7880")
os.environ.setdefault("LIVEKIT_API_KEY", settings.LIVEKIT_API_KEY or "devkey")
os.environ.setdefault("LIVEKIT_API_SECRET", settings.LIVEKIT_API_SECRET or "secret")

from livekit.agents import (
    AgentServer,
    JobContext,
    JobProcess,
    Agent,
    AgentSession,
    TurnHandlingOptions,
    cli,
    stt,
    llm,
    StopResponse,
    UserInputTranscribedEvent,
)
from livekit.plugins import silero
from livekit.plugins import openai
from langchain_core.messages import HumanMessage, AIMessage
from app.graph.workflow import graph
from app.graph.nodes import (
    detect_user_language,
    detect_is_hinglish,
    romanize_script,
    normalize_context_chunk,
)
from app.core.database import (
    get_chat_history,
    save_chat_message,
    record_api_usage,
    record_usage_background,
    set_telemetry_context,
    reset_telemetry_context,
)
from app.core.pricing import calculate_cost
import time
from app.worker.audio_pipeline import strip_citations_for_tts
from app.worker.adapters import (
    create_stt_adapter,
    create_tts_adapter,
    create_realtime_model,
    build_gemini_live_instructions,
    install_realtime_thinking_hook,
    pop_realtime_thinking_tokens,
)
from app.core.qdrant_client import search_qdrant, get_reranker, expand_query_for_retrieval

logger = logging.getLogger("livekit_worker")
logger.propagate = False
if not logger.handlers:
    _console_handler = logging.StreamHandler(sys.stdout)
    _console_handler.setFormatter(logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s"))
    logger.addHandler(_console_handler)
logger.setLevel(logging.INFO)

logging.getLogger("aiosqlite").setLevel(logging.WARNING)
logging.getLogger("livekit.agents.voice.transcription").setLevel(logging.ERROR)
logging.getLogger("livekit.agents.transcription").setLevel(logging.ERROR)


def _safe_perf_delta_ms(ref_ts: Optional[float], now_ts: Optional[float] = None, max_stale_s: float = 15.0) -> float:
    """Compute millisecond delta from ref_ts while ignoring unset or stale (>max_stale_s) timestamps."""
    if ref_ts is None:
        return 0.0
    delta_s = (now_ts if now_ts is not None else time.perf_counter()) - ref_ts
    if delta_s < 0.0 or delta_s > max_stale_s:
        return 0.0
    return delta_s * 1000.0


SEARCH_KB_TOOL_DESCRIPTION = (
    "Search the enterprise knowledge base for company policies, SLAs, forms, email templates, "
    "procedures, deadlines, requirements, fees, and internal documentation. Do NOT call this tool "
    "for greetings, casual small talk, jokes, or general conversation.\n\n"
    "QUERY CONSTRUCTION RULES:\n"
    "1. Always preserve specific qualifiers from the user's question (language pair, word count, "
    "form number, email template number, priority level, task vs project, Ramadan/holiday). "
    "Example: pass 'Arabic to English translation 4500 words SLA' instead of collapsing to 'translation turnaround time'.\n"
    "2. Include policy synonyms when phrasing queries: for 'emergency' include 'URGENT priority Direct Task'; "
    "for 'reject' or 'rejected' include 'declined returned'; for turnaround/how long include 'SLA completion time business days'."
)


def _extract_chunk_section_and_page(raw_text: str) -> Tuple[str, str]:
    """Extract section heading and page label from raw Qdrant chunk text before cleaning."""
    if not raw_text:
        return "", ""
    section = ""
    m_sec = re.match(r"^\s*\[([^\[\]\n]{3,160})\]", raw_text)
    if m_sec:
        section = re.sub(r"\s+", " ", m_sec.group(1)).strip()
    else:
        m_hd = re.search(r"(?:^|\n)#{1,6}\s*\*{0,2}([^\n*#]{3,140})", raw_text)
        if m_hd:
            section = re.sub(r"\s+", " ", m_hd.group(1)).strip(" *#:")

    page = ""
    m_pg = re.search(
        r"Pa\s*(?:<mark>)?g(?:</mark>)?\s*e\s*(\d+)\s*(?:<mark>)?\|(?:</mark>)?\s*(\d+)",
        raw_text,
        re.IGNORECASE,
    )
    if not m_pg:
        m_pg = re.search(r"\|\s*Page\s*(\d+)\s*\|\s*(\d+)\s*\|", raw_text, re.IGNORECASE)
    if m_pg:
        page = f"{m_pg.group(1)}/{m_pg.group(2)}"
    return section, page


async def retrieve_kb_tool_payload(
    query: str,
    timeout: float = 8.0,
    user_role: str = "user",
) -> Tuple[str, List[Dict[str, Any]], int]:
    """Retrieve and format 5-6 distinct KB chunks within a ~6,000-char (~1,500 token) budget.

    Aligns with /api/chat/stream by running expand_query_for_retrieval and
    normalize_context_chunk while preserving Markdown table rows and chunk section/page metadata.

    Returns:
        (payload_text, formatted_citations, hit_count)
    """
    expanded_query = expand_query_for_retrieval(query)
    reranker_active = (
        bool(getattr(settings, "ENABLE_RERANKER", False))
        or os.environ.get("IS_WORKER") == "1"
        or get_reranker() is not None
    )
    active_threshold = (
        settings.RERANKER_GATE_THRESHOLD if reranker_active else settings.FALLBACK_SCORE_THRESHOLD
    )
    active_chunk_floor = settings.RERANKER_CHUNK_FLOOR if reranker_active else None

    docs, max_score = await asyncio.wait_for(
        search_qdrant(
            query=expanded_query,
            top_k=6,
            min_score_threshold=active_threshold,
            chunk_floor=active_chunk_floor,
            user_role=user_role,
        ),
        timeout=timeout,
    )
    hits = docs if (docs and max_score >= active_threshold) else []
    if not hits:
        logger.info(f"[GeminiLive][RAG] query='{query}' hits=0 max_score={max_score:.3f} returned_chars=0")
        return "No matching documents were found in the knowledge base for that query.", [], 0

    # Deduplicate distinct chunks by (id, chunk_index) while deprioritizing Table of Contents
    # boilerplate behind substantive policy/table sections so key tables fit in the payload.
    distinct_hits: List[Dict[str, Any]] = []
    seen_keys = set()
    for d in hits:
        key = (str(d.get("id", "")), d.get("chunk_index"))
        if key in seen_keys:
            continue
        seen_keys.add(key)
        distinct_hits.append(d)
        if len(distinct_hits) >= 6:
            break

    distinct_hits.sort(
        key=lambda d: 1 if _extract_chunk_section_and_page(str(d.get("text", "")))[0].lower() == "table of contents" else 0
    )

    formatted_cites = [
        {
            "chunk_id": str(d.get("id", "chunk")),
            "source_file": str(d.get("source_file", "Knowledge Base")),
            "text": str(d.get("text", ""))[:600],
        }
        for d in distinct_hits
    ]

    max_payload_chars = 6000
    max_chunk_chars = 1900
    summary_parts: List[str] = []
    total_chars = 0
    chunk_summaries: List[str] = []

    for d in distinct_hits:
        src = str(d.get("source_file", "Knowledge Base"))
        score = float(d.get("score", 0.0) or 0.0)
        chunk_idx = d.get("chunk_index")
        raw_text = str(d.get("text", ""))
        section, page = _extract_chunk_section_and_page(raw_text)
        normalized_txt = normalize_context_chunk(raw_text).strip()
        normalized_txt = re.sub(
            r"\|\s*PRC\s*\|\s*\n(\|[^|\n]*\|[^|\n]*\|)\s*Coordinator\s*\|",
            r"|PRC Coordinator|\n\1|",
            normalized_txt,
        )
        if not normalized_txt:
            continue

        header_parts = [src]
        if chunk_idx is not None:
            header_parts.append(f"chunk={chunk_idx}")
        if section:
            header_parts.append(f'section="{section}"')
        if page:
            header_parts.append(f"page={page}")
        header_parts.append(f"score={score:.3f}")
        header = "[" + " | ".join(header_parts) + "]"

        snippet = f"{header}\n{normalized_txt[:max_chunk_chars]}"
        separator_len = 2 if summary_parts else 0
        if summary_parts and total_chars + separator_len + len(snippet) > max_payload_chars:
            remaining = max_payload_chars - total_chars - separator_len
            if remaining > max(len(header) + 120, 260):
                summary_parts.append(snippet[:remaining])
                total_chars += separator_len + remaining
                meta_lbl = f"{src}#c{chunk_idx if chunk_idx is not None else '?'}"
                if page:
                    meta_lbl += f"(p.{page})"
                chunk_summaries.append(f"{meta_lbl}:{score:.3f}")
            break
        summary_parts.append(snippet)
        total_chars += separator_len + len(snippet)
        meta_lbl = f"{src}#c{chunk_idx if chunk_idx is not None else '?'}"
        if page:
            meta_lbl += f"(p.{page})"
        chunk_summaries.append(f"{meta_lbl}:{score:.3f}")

    payload = "\n\n".join(summary_parts) or "Matching documents found, but text was empty."
    logger.info(
        f"[GeminiLive][RAG] query='{query}' hits={len(distinct_hits)} max_score={max_score:.3f} "
        f"returned_chars={len(payload)} chunks=[{', '.join(chunk_summaries)}]"
    )
    return payload, formatted_cites, len(distinct_hits)


async def publish_voice_metadata(
    ctx: Optional[JobContext],
    provider: str,
    model: str,
    lang: str,
    req_voice: str,
    eff_voice: str,
    voice_name: str,
    fallback_applied: Any,
    extra_attrs: Optional[Dict[str, str]] = None,
) -> None:
    """Publishes live in-call voice attributes to the LiveKit room participant."""
    try:
        fb_str = "true" if (str(fallback_applied).lower() in ("true", "1") or fallback_applied is True) else "false"
        attrs = {
            "tts_provider": str(provider or ""),
            "tts_model": str(model or ""),
            "tts_language": str(lang or ""),
            "tts_requested_voice": str(req_voice or ""),
            "tts_effective_voice": str(eff_voice or ""),
            "tts_voice_name": str(voice_name or eff_voice or ""),
            "tts_fallback_applied": fb_str,
            "agent_state": "idle",
            "input_mode": "voice_activity",
        }
        if extra_attrs:
            attrs.update({str(k): str(v) for k, v in extra_attrs.items()})
        if ctx and hasattr(ctx, "room") and ctx.room and hasattr(ctx.room, "local_participant") and ctx.room.local_participant:
            await ctx.room.local_participant.set_attributes(attrs)
            logger.info(f"[LiveKit][Metadata] Published voice attributes: {attrs}")
    except Exception as exc:
        logger.warning(f"[LiveKit][Metadata] Failed to publish voice attributes: {exc}")


async def _maybe_autotitle_session(sid: str, first_query: str):
    """Auto-generates a clean 4-6 word title for a newly created session on its first query."""
    try:
        from app.core.database import get_db_connection
        db, lock = await get_db_connection()
        async with lock:
            async with db.execute("SELECT title FROM sessions WHERE session_id = ?", (sid,)) as c:
                row = await c.fetchone()
                if row:
                    curr_title = row[0] or ""
                    if curr_title.startswith("Session ") or curr_title in ("New Session", "New Chat", ""):
                        words = [w for w in re.sub(r'[^\w\s]', '', first_query).split() if len(w) > 2]
                        new_title = " ".join(words[:5]).title() if words else f"Chat {sid[:6]}"
                        await db.execute("UPDATE sessions SET title = ? WHERE session_id = ?", (new_title, sid))
                        await db.commit()
                        logger.info(f"[AutoTitle] Auto-titled session {sid}: '{new_title}'")
    except Exception as e:
        logger.debug(f"[AutoTitle] Could not auto-title session: {e}")


async def check_semantic_route(
    query: str,
    last_assistant_message: Optional[str] = None,
    session_id: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Evaluates query against semantic router with strict 50ms timeout.
    Fails closed (returns None) on timeout or error to fall through to Gate 3 (RAG).
    """
    # 1. Direct in-memory fast-path if SemanticRouter is initialized in current process
    try:
        from app.core.semantic_router import get_semantic_router
        router = get_semantic_router()
        if router.is_initialized:
            res = router.route(query, last_assistant_message=last_assistant_message)
            if res.matched:
                return res.to_dict()
            return None
    except Exception:
        pass

    # 2. Out-of-process HTTP proxy to FastAPI /api/internal-route with strict 50ms timeout
    try:
        from app.core.qdrant_client import get_http_client
        from app.auth.internal_service import INTERNAL_SERVICE_HEADER, get_internal_service_token
        http_c = get_http_client()
        resp = await http_c.post(
            "http://127.0.0.1:8000/api/internal-route",
            json={
                "query": query,
                "last_assistant_message": last_assistant_message,
                "session_id": session_id,
            },
            headers={INTERNAL_SERVICE_HEADER: get_internal_service_token()},
            timeout=0.050,  # 50 ms strict timeout
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get("matched"):
                return data
    except Exception as e:
        logger.debug(f"[SemanticRouter] Proxy check failed or timed out (fail-closed to Gate 3): {e}")

    return None


class RomanizingSTTWrapper(stt.STT):
    """Intercepts STT transcription frames to ensure Urdu/Hindi script is transliterated
    to Roman Hinglish, while strictly preserving authentic Arabic script and English text.
    """
    def __init__(self, wrapped: stt.STT):
        super().__init__(capabilities=wrapped.capabilities)
        self._wrapped = wrapped

    async def _recognize_impl(
        self,
        buffer,
        *,
        language=None,
        conn_options=None,
    ):
        event = await self._wrapped._recognize_impl(
            buffer, language=language, conn_options=conn_options
        )
        if event and event.alternatives:
            for alt in event.alternatives:
                if alt.text and detect_user_language(alt.text) == "hi" and re.search(r'[\u0600-\u06FF\u0900-\u097F]', alt.text):
                    alt.text = await romanize_script(alt.text)
        return event

    def stream(self, *args, **kwargs):
        return self._wrapped.stream(*args, **kwargs)

    def update_wrapped(self, wrapped: stt.STT) -> None:
        """Dynamically hot-swaps the underlying STT provider adapter."""
        self._wrapped = wrapped
        self._capabilities = wrapped.capabilities


CONFIG_VERSION_FILE = PROJECT_ROOT / ".config_version.json"
ENV_FILE = PROJECT_ROOT / ".env"


class ConfigSyncManager:
    """Manages conversational turn-boundary configuration synchronization with LKG fallback.
    Tracks max(mtime(.config_version.json), mtime(.env)) so manual edits to .env hot-reload immediately.
    """

    def __init__(
        self,
        session: AgentSession,
        vad: Any,
        adapted_stt: Optional[RomanizingSTTWrapper],
        tts_ref: Optional[List[Any]],
        session_id: str,
        ctx: Optional[JobContext] = None,
        realtime_llm: Optional[Any] = None,
        agent_ref: Optional[List[Any]] = None,
    ):
        self.session = session
        self.vad = vad
        self.adapted_stt = adapted_stt
        self.tts_ref = tts_ref
        self.session_id = session_id
        self.ctx = ctx
        self.realtime_llm = realtime_llm
        self.agent_ref = agent_ref
        self.turn_lock = asyncio.Lock()
        self.is_turn_in_progress = False

        # Read initial version and modification timestamps
        self._last_applied_mtime: float = self._get_max_mtime()
        self.last_applied_version: int = self._read_version_number()

        # Last Known Good (LKG) snapshots
        self.lkg_stt = adapted_stt._wrapped if adapted_stt else None
        self.lkg_tts = tts_ref[0] if tts_ref else None
        self.lkg_env = dict(os.environ)

    def _get_max_mtime(self) -> float:
        """Returns max modification time of .config_version.json and .env."""
        mtimes: List[float] = []
        if CONFIG_VERSION_FILE.exists():
            try:
                mtimes.append(CONFIG_VERSION_FILE.stat().st_mtime)
            except OSError:
                pass
        if ENV_FILE.exists():
            try:
                mtimes.append(ENV_FILE.stat().st_mtime)
            except OSError:
                pass
        return max(mtimes) if mtimes else 0.0

    def _read_version_number(self) -> int:
        """Reads integer version from .config_version.json if available."""
        if not CONFIG_VERSION_FILE.exists():
            return 0
        try:
            with open(CONFIG_VERSION_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return data.get("version", 0)
        except Exception:
            return 0

    async def check_and_reload_if_needed(self, force: bool = False) -> None:
        """Inspects max(mtime(.config_version.json), mtime(.env)) and hot-reloads adapters immediately."""
        current_mtime = self._get_max_mtime()
        current_version = self._read_version_number()

        mtime_changed = current_mtime > self._last_applied_mtime
        version_changed = current_version > self.last_applied_version

        if not force and not mtime_changed and not version_changed:
            return

        logger.info(
            f"[ConfigSync] Config modification detected (mtime: {self._last_applied_mtime:.2f} -> {current_mtime:.2f}, "
            f"version: {self.last_applied_version} -> {current_version}). Synchronizing at turn boundary..."
        )

        try:
            # Reload fresh settings from .env with override=True
            from dotenv import load_dotenv, dotenv_values
            env_path = PROJECT_ROOT / ".env"
            load_dotenv(env_path, override=True)
            env_vals = dotenv_values(env_path)
            for k, v in env_vals.items():
                if v is not None:
                    os.environ[k] = str(v)
                    if hasattr(settings, k):
                        try:
                            field_type = type(getattr(settings, k))
                            setattr(settings, k, field_type(v))
                        except Exception:
                            setattr(settings, k, v)

            if self.realtime_llm is not None:
                # Native Gemini Live session: update voice/instructions dynamically without STT/TTS pipeline swap
                live_voice = getattr(settings, "GEMINI_LIVE_VOICE", "Charon") or "Charon"
                if hasattr(self.realtime_llm, "update_options"):
                    self.realtime_llm.update_options(voice=live_voice)
                if self.agent_ref and self.agent_ref[0] is not None and hasattr(self.agent_ref[0], "update_instructions"):
                    await self.agent_ref[0].update_instructions(build_gemini_live_instructions())
                self.lkg_env = dict(os.environ)
                self._last_applied_mtime = current_mtime
                self.last_applied_version = max(current_version, self.last_applied_version + 1 if mtime_changed else current_version)
                if self.ctx:
                    live_model = getattr(settings, "GEMINI_LIVE_MODEL", "gemini-3.8-live")
                    vname = get_voice_display_name("gemini", live_voice)
                    await publish_voice_metadata(
                        ctx=self.ctx,
                        provider="gemini-live",
                        model=live_model,
                        lang="en",
                        req_voice=live_voice,
                        eff_voice=live_voice,
                        voice_name=vname,
                        fallback_applied=False,
                    )
                logger.info(
                    f"[ConfigSync] Synchronized Gemini Live session to config version {self.last_applied_version} (voice={live_voice})."
                )
                return

            # Standard mode: Re-instantiate candidate STT and TTS adapters in sandbox
            candidate_stt = create_stt_adapter(vad=self.vad)
            candidate_tts = create_tts_adapter(session_id=self.session_id)

            # Atomic swap into active LiveKit session
            if self.adapted_stt is not None:
                self.adapted_stt.update_wrapped(candidate_stt)
            if self.tts_ref is not None:
                self.tts_ref[0] = candidate_tts

            if hasattr(self.session, "tts"):
                setattr(self.session, "tts", candidate_tts)
            if hasattr(self.session, "_tts"):
                setattr(self.session, "_tts", candidate_tts)

            # Update LKG state and tracking markers
            self.lkg_stt = candidate_stt
            self.lkg_tts = candidate_tts
            self.lkg_env = dict(os.environ)
            self._last_applied_mtime = current_mtime
            self.last_applied_version = max(current_version, self.last_applied_version + 1 if mtime_changed else current_version)
            logger.info(
                f"[ConfigSync] Successfully synchronized to config version {self.last_applied_version} (mtime {self._last_applied_mtime:.2f}). "
                f"Active STT: {settings.effective_stt_provider}, TTS: {settings.effective_tts_provider}, LLM: {settings.effective_llm_provider}"
            )

            # Publish updated voice metadata after hot-reload
            if self.ctx:
                reload_provider = settings.effective_tts_provider
                reload_model = settings.effective_tts_model
                reload_req_v, reload_eff_v, reload_fb = resolve_tts_voice(reload_provider, reload_model, "en")
                reload_vname = get_voice_display_name(reload_provider, reload_eff_v)
                await publish_voice_metadata(
                    ctx=self.ctx,
                    provider=reload_provider,
                    model=reload_model,
                    lang="en",
                    req_voice=reload_req_v,
                    eff_voice=reload_eff_v,
                    voice_name=reload_vname,
                    fallback_applied=reload_fb
                )

        except Exception as exc:
            logger.error(
                f"[ConfigSync] Adapter hot-reload failed for version {current_version}: {exc}. "
                f"Falling back to Last-Known-Good (LKG) adapters."
            )
            # Revert environment variables to LKG
            os.environ.clear()
            os.environ.update(self.lkg_env)
            if self.adapted_stt is not None and self.lkg_stt is not None:
                self.adapted_stt.update_wrapped(self.lkg_stt)
            if self.tts_ref is not None and self.lkg_tts is not None:
                self.tts_ref[0] = self.lkg_tts
                if hasattr(self.session, "tts"):
                    setattr(self.session, "tts", self.lkg_tts)
                if hasattr(self.session, "_tts"):
                    setattr(self.session, "_tts", self.lkg_tts)
            # Prevent infinite retry loop on broken config
            self._last_applied_mtime = current_mtime
            self.last_applied_version = current_version

def prewarm_fnc(proc: JobProcess):
    """Prewarms heavy/blocking models before jobs connect."""
    os.environ["IS_WORKER"] = "1"
    t0 = time.perf_counter()
    logger.info("[Prewarm] Starting prewarm_fnc (Silero VAD & SDKs)...")
    
    # 1. Silero VAD (tuned to 380ms silence window for natural conversational turn-taking)
    vad = silero.VAD.load(
        min_speech_duration=settings.SILERO_VAD_MIN_SPEECH_DURATION,
        activation_threshold=settings.SILERO_VAD_ACTIVATION_THRESHOLD,
        deactivation_threshold=settings.SILERO_VAD_DEACTIVATION_THRESHOLD,
        min_silence_duration=0.38,
        prefix_padding_duration=0.4,
    )
    proc.userdata["vad"] = vad

    # 2. Pre-import OpenAI streaming dependencies so they don't block the event loop on first turn
    try:
        import openai.lib.streaming.chat
    except Exception:
        pass

    elapsed_ms = (time.perf_counter() - t0) * 1000
    logger.info(
        f"[Prewarm] Finished prewarming in {elapsed_ms:.1f}ms (vad={elapsed_ms:.1f}ms)"
    )

server = AgentServer(setup_fnc=prewarm_fnc)

def _reload_env_settings():
    """Reloads .env into os.environ and updates settings attributes so running worker reflects recent changes."""
    try:
        from dotenv import load_dotenv, dotenv_values
        env_path = PROJECT_ROOT / ".env"
        if env_path.exists():
            load_dotenv(env_path, override=True)
            env_vals = dotenv_values(env_path)
            for k, v in env_vals.items():
                if v is not None:
                    os.environ[k] = str(v)
                    if hasattr(settings, k):
                        try:
                            field_type = type(getattr(settings, k))
                            setattr(settings, k, field_type(v))
                        except Exception:
                            setattr(settings, k, v)
    except Exception as e:
        logger.warning(f"[LiveKit Worker] Failed to reload .env settings: {e}")

def validate_worker_session(user_id: str, jti: str, token_version: int) -> Optional[str]:
    """Validate LiveKit participant session against voicerag_auth.db; returns DB role or None."""
    try:
        from app.auth.database import auth_db_session
        from app.auth.sessions import is_session_valid
        with auth_db_session() as db:
            res = is_session_valid(
                db,
                user_id=user_id,
                jti=jti,
                token_version=int(token_version),
            )
            if res is None:
                return None
            user, _sess = res
            return user.role
    except Exception as exc:
        logger.warning(f"[LiveKitAuth] Session validation error: {exc}")
        return None


@server.rtc_session()
async def entrypoint(ctx: JobContext):
    os.environ["IS_WORKER"] = "1"
    
    # Always reload .env settings at job start so worker picks up config changes dynamically
    _reload_env_settings()

    if getattr(settings, "effective_voice_provider", "").lower() == "disabled":
        logger.info("[LiveKit Worker] Voice provider is set to 'disabled'. Finalizing job cleanly.")
        try:
            await ctx.connect()
            ctx.shutdown("Voice provider is set to 'disabled' in settings.")
        except Exception as e:
            logger.warning(f"[LiveKit Worker] Clean shutdown on disabled voice failed: {e}")
        return

    session_id = ctx.room.name
    logger.info(f"Incoming room job for room: {session_id}")
    
    # 1. Connect agent worker WebRTC transport to the room
    await ctx.connect()
    logger.info(f"Agent successfully connected to WebRTC room: {session_id}")

    # 2. Wait for user participant to join
    participant = await ctx.wait_for_participant()
    logger.info(f"Participant joined room: {participant.identity}")

    # Resolve real session_id and bound auth identity from participant/room metadata
    bound_session_id = None
    bound_user_id: Optional[str] = None
    bound_jti: Optional[str] = None
    bound_token_version: Optional[int] = None
    bound_role: str = "user"
    for meta_raw in (
        getattr(participant, "metadata", None) if participant else None,
        getattr(ctx.room, "metadata", None),
    ):
        if not meta_raw:
            continue
        try:
            meta = json.loads(meta_raw)
        except Exception:
            continue
        if isinstance(meta, dict):
            if not bound_session_id and meta.get("session_id"):
                bound_session_id = str(meta["session_id"])
            if not bound_user_id and meta.get("user_id"):
                bound_user_id = str(meta["user_id"])
            if not bound_jti and meta.get("jti"):
                bound_jti = str(meta["jti"])
            if bound_token_version is None and meta.get("token_version") is not None:
                bound_token_version = int(meta["token_version"])

    if bound_user_id or bound_jti:
        if not (bound_user_id and bound_jti and bound_token_version is not None):
            logger.warning("[LiveKitAuth] Incomplete participant auth metadata; rejecting session.")
            ctx.shutdown("Unauthorized session metadata.")
            return
        validated_role = validate_worker_session(bound_user_id, bound_jti, bound_token_version)
        if validated_role is None:
            logger.warning(f"[LiveKitAuth] Revoked or invalid session for user={bound_user_id}; shutting down.")
            ctx.shutdown("Session revoked or expired.")
            return
        bound_role = validated_role
    elif settings.is_production:
        logger.warning("[LiveKitAuth] Unauthenticated LiveKit join blocked in production.")
        ctx.shutdown("Authentication required.")
        return

    if bound_session_id:
        session_id = bound_session_id
        logger.info(f"[LiveKit] Bound worker to existing client session: {session_id}")

    # Track participant mode & state
    current_input_mode = "voice_activity"
    current_agent_state = "idle"

    async def update_agent_state(state: str, searching_kb: Optional[bool] = None):
        nonlocal current_agent_state
        current_agent_state = state
        if ctx.room and hasattr(ctx.room, "local_participant") and ctx.room.local_participant:
            try:
                attrs = {
                    "agent_state": state,
                    "input_mode": current_input_mode,
                }
                if searching_kb is not None:
                    attrs["searching_kb"] = "true" if searching_kb else "false"
                await ctx.room.local_participant.set_attributes(attrs)
            except Exception as ex:
                logger.debug(f"[LiveKit][State] Failed to set agent_state: {ex}")

    # Register LiveKit RPCs: set_input_mode, start_turn, end_turn, cancel_turn
    lp = getattr(ctx.room, "local_participant", None)
    if lp and hasattr(lp, "register_rpc_method"):
        async def rpc_set_input_mode(data):
            nonlocal current_input_mode
            try:
                payload_obj = json.loads(data.payload) if data.payload else {}
                target_mode = payload_obj.get("mode") if isinstance(payload_obj, dict) else str(data.payload)
            except Exception:
                target_mode = str(data.payload or "voice_activity").strip()

            if target_mode in ("push_to_talk", "voice_activity"):
                current_input_mode = target_mode
            await update_agent_state(current_agent_state)
            return json.dumps({"status": "ok", "mode": current_input_mode})

        async def rpc_start_turn(data):
            logger.info("[LiveKit][PTT] RPC start_turn received")
            await update_agent_state("listening")
            return json.dumps({"status": "ok", "state": "listening"})

        async def rpc_end_turn(data):
            logger.info("[LiveKit][PTT] RPC end_turn received")
            await update_agent_state("thinking")
            return json.dumps({"status": "ok", "state": "thinking"})

        async def rpc_cancel_turn(data):
            logger.info("[LiveKit][PTT] RPC cancel_turn received")
            await update_agent_state("idle")
            return json.dumps({"status": "ok", "state": "idle"})

        lp.register_rpc_method("set_input_mode", rpc_set_input_mode)
        lp.register_rpc_method("start_turn", rpc_start_turn)
        lp.register_rpc_method("end_turn", rpc_end_turn)
        lp.register_rpc_method("cancel_turn", rpc_cancel_turn)
        logger.info("[LiveKit][RPC] Registered RPC methods: set_input_mode, start_turn, end_turn, cancel_turn")

    # ------------------------------------------------------------------
    # Branch A: Persistent Native Gemini Live (VOICE_MODE=gemini_live)
    # ------------------------------------------------------------------
    if settings.is_gemini_live_active:
        live_model_id = (getattr(settings, "GEMINI_LIVE_MODEL", None) or "gemini-3.8-live").strip()
        live_voice_id = (getattr(settings, "GEMINI_LIVE_VOICE", None) or "Charon").strip()
        live_vname = get_voice_display_name("gemini", live_voice_id)
        await publish_voice_metadata(
            ctx=ctx,
            provider="gemini-live",
            model=live_model_id,
            lang="en",
            req_voice=live_voice_id,
            eff_voice=live_voice_id,
            voice_name=live_vname,
            fallback_applied=False,
            extra_attrs={"searching_kb": "false"},
        )

        live_instructions = build_gemini_live_instructions()
        install_realtime_thinking_hook()
        realtime_llm = create_realtime_model(voice=live_voice_id, instructions=live_instructions)

        # Native RealtimeModel session: NO Silero VAD, NO GeminiSTT, NO GeminiLiveTTSAdapter
        session = AgentSession(llm=realtime_llm)

        turn_perf_state: Dict[str, Optional[float]] = {
            "user_speech_end_ts": None,
        }
        persist_queue: asyncio.Queue[tuple[str, str, str]] = asyncio.Queue()
        pending_citations_ref: List[List[Dict[str, Any]]] = [[]]
        autotitled_ref = [False]
        tool_used_in_turn = [False]

        async def _db_persist_worker():
            while True:
                sender, content, citations_json = await persist_queue.get()
                try:
                    await save_chat_message(session_id, sender, content, citations_json, user_id=bound_user_id)
                    if sender == "user" and not autotitled_ref[0]:
                        autotitled_ref[0] = True
                        asyncio.create_task(_maybe_autotitle_session(session_id, content))
                except Exception as db_err:
                    logger.warning(f"[GeminiLive][Persist] Async DB save failed: {db_err}")
                finally:
                    persist_queue.task_done()

        persist_task = asyncio.create_task(_db_persist_worker())

        async def _publish_citations_attr(formatted_cites: List[Dict[str, Any]]) -> None:
            if ctx.room and hasattr(ctx.room, "local_participant") and ctx.room.local_participant:
                try:
                    await ctx.room.local_participant.set_attributes({
                        "rag_citations": json.dumps(formatted_cites)[:3500],
                    })
                except Exception as cex:
                    logger.debug(f"[GeminiLive][Citations] Attribute publish failed: {cex}")

        @llm.function_tool(
            name="search_knowledge_base",
            description=SEARCH_KB_TOOL_DESCRIPTION,
        )
        async def search_knowledge_base(query: str) -> str:
            """Search the enterprise knowledge base with high-recall, qualifier-preserving queries.

            Args:
                query: Rich search query preserving all specific user qualifiers (e.g., Arabic to English,
                    4500 words, 974 form, Email 6, Ramadan) plus policy synonyms such as 'URGENT priority
                    Direct Task' for emergencies or 'declined returned' for rejections.
            """
            t_tool0 = time.perf_counter()
            speech_ref = turn_perf_state["user_speech_end_ts"]
            logger.info(
                f"[PERF] tool_call_received name=search_knowledge_base query='{query}' "
                f"delta_ms={_safe_perf_delta_ms(speech_ref, t_tool0):.2f}"
            )
            asyncio.create_task(update_agent_state("thinking", searching_kb=True))

            hit_count = 0
            tool_used_in_turn[0] = True
            _tel_tok = set_telemetry_context(
                session_id=session_id,
                user_id=bound_user_id,
                channel="voice_live",
            )
            try:
                payload, formatted_cites, hit_count = await retrieve_kb_tool_payload(
                    query,
                    timeout=8.0,
                    user_role=bound_role,
                )
            except asyncio.TimeoutError:
                logger.warning(f"[GeminiLive][RAG] search_knowledge_base timed out after 8.0s for '{query}'")
                pending_citations_ref[0] = []
                return "Knowledge base search timed out. Let the user know you could not reach the documents right now."
            except asyncio.CancelledError:
                logger.info(f"[GeminiLive][RAG] search_knowledge_base cancelled on barge-in for '{query}'")
                asyncio.create_task(update_agent_state(current_agent_state, searching_kb=False))
                raise
            except Exception as exc:
                logger.warning(f"[GeminiLive][RAG] search_knowledge_base failed: {exc}")
                pending_citations_ref[0] = []
                return "Knowledge base lookup encountered a temporary error. Apologize briefly and ask the user to try again."
            finally:
                reset_telemetry_context(_tel_tok)
                t_tool1 = time.perf_counter()
                logger.info(
                    f"[PERF] tool_response_sent name=search_knowledge_base "
                    f"tool_ms={(t_tool1 - t_tool0)*1000:.2f} "
                    f"delta_ms={_safe_perf_delta_ms(speech_ref, t_tool1):.2f} hits={hit_count}"
                )
                asyncio.create_task(update_agent_state(current_agent_state, searching_kb=False))

            pending_citations_ref[0] = formatted_cites
            if formatted_cites:
                asyncio.create_task(_publish_citations_attr(formatted_cites))
            return payload

        agent = Agent(
            instructions=live_instructions,
            tools=[search_knowledge_base],
        )
        agent_ref = [agent]

        sync_manager = ConfigSyncManager(
            session=session,
            vad=None,
            adapted_stt=None,
            tts_ref=None,
            session_id=session_id,
            ctx=ctx,
            realtime_llm=realtime_llm,
            agent_ref=agent_ref,
        )

        @session.on("user_state_changed")
        def on_live_user_state(ev):
            old_st = getattr(ev, "old_state", None)
            new_st = getattr(ev, "new_state", None)
            if new_st == "speaking":
                turn_perf_state["user_speech_end_ts"] = None
            elif old_st == "speaking" and new_st == "listening":
                turn_perf_state["user_speech_end_ts"] = time.perf_counter()
                logger.info("[PERF] user_speech_end mode=gemini_live delta_ms=0.00")

        @session.on("user_input_transcribed")
        def on_live_user_speech(ev: UserInputTranscribedEvent):
            if ev.is_final and turn_perf_state["user_speech_end_ts"] is None:
                turn_perf_state["user_speech_end_ts"] = time.perf_counter()
                logger.info("[PERF] user_speech_end source=transcript_final mode=gemini_live delta_ms=0.00")
            logger.info(f"[LiveKit Speech Event][Live] is_final={ev.is_final}, transcript='{ev.transcript}'")

        @session.on("speech_created")
        def on_live_speech_created(ev):
            delta = _safe_perf_delta_ms(turn_perf_state["user_speech_end_ts"])
            logger.info(
                f"[PERF] first_model_audio_chunk_received source={getattr(ev, 'source', 'realtime')} "
                f"delta_ms={delta:.2f} mode=gemini_live model={live_model_id}"
            )

        @session.on("agent_state_changed")
        def on_live_agent_state(ev):
            new_st = str(getattr(ev, "new_state", "idle") or "idle")
            if new_st == "speaking":
                delta = _safe_perf_delta_ms(turn_perf_state["user_speech_end_ts"])
                turn_perf_state["user_speech_end_ts"] = None
                logger.info(
                    f"[PERF] playback_started delta_ms={delta:.2f} mode=gemini_live model={live_model_id}"
                )
                asyncio.create_task(update_agent_state("speaking", searching_kb=False))
            elif new_st == "idle":
                turn_perf_state["user_speech_end_ts"] = None
                asyncio.create_task(update_agent_state("idle", searching_kb=False))
            else:
                asyncio.create_task(update_agent_state(new_st))

        @session.on("conversation_item_added")
        def on_live_conversation_item(ev):
            item = getattr(ev, "item", None)
            if not item or getattr(item, "type", None) != "message":
                return
            role = getattr(item, "role", "")
            raw_content = getattr(item, "content", [])
            if isinstance(raw_content, list):
                text_parts = [str(c) for c in raw_content if isinstance(c, str) and c.strip()]
                text_val = " ".join(text_parts).strip()
            else:
                text_val = str(raw_content or "").strip()
            if not text_val:
                return
            if role == "user":
                persist_queue.put_nowait(("user", text_val, "[]"))
            elif role == "assistant":
                cites = pending_citations_ref[0]
                pending_citations_ref[0] = []
                persist_queue.put_nowait(("agent", text_val, json.dumps(cites)))

        @session.on("metrics_collected")
        def on_live_metrics_collected(ev):
            try:
                m = getattr(ev, "metrics", ev)
                req_id = getattr(m, "request_id", None) or f"{session_id}_{int(time.time()*1000)}"
                in_details = getattr(m, "input_token_details", None)
                out_details = getattr(m, "output_token_details", None)
                raw_in = int(getattr(m, "input_tokens", 0) or 0)
                raw_out = int(getattr(m, "output_tokens", 0) or 0)

                text_in = int(getattr(in_details, "text_tokens", 0) or 0) if in_details else 0
                audio_in = int(getattr(in_details, "audio_tokens", 0) or 0) if in_details else 0
                cached_in = int(getattr(in_details, "cached_tokens", 0) or 0) if in_details else 0
                if text_in == 0 and raw_in > audio_in:
                    text_in = max(0, raw_in - audio_in)

                text_out = int(getattr(out_details, "text_tokens", 0) or 0) if out_details else 0
                audio_out = int(getattr(out_details, "audio_tokens", 0) or 0) if out_details else 0
                if text_out == 0 and raw_out > audio_out:
                    text_out = max(0, raw_out - audio_out)

                thinking_t = pop_realtime_thinking_tokens(str(req_id))
                duration_s = float(getattr(m, "duration", 0.0) or 0.0)
                op = "live_tool_call" if tool_used_in_turn[0] else "live_audio_turn"
                tool_used_in_turn[0] = False

                if (text_in + text_out + audio_in + audio_out + thinking_t + cached_in) <= 0:
                    return

                record_usage_background(
                    request_id=str(req_id),
                    session_id=session_id,
                    user_id=bound_user_id,
                    channel="voice_live",
                    capability="live_model",
                    operation=op,
                    provider="gemini",
                    model_id=live_model_id,
                    input_tokens=text_in,
                    output_tokens=text_out,
                    cached_tokens=cached_in,
                    thinking_tokens=thinking_t,
                    audio_input_tokens=audio_in,
                    audio_output_tokens=audio_out,
                    usage_source="provider_exact",
                    latency_ms=max(0.0, duration_s * 1000.0),
                    status="success",
                    metadata_json={
                        "total_tokens": int(getattr(m, "total_tokens", 0) or 0),
                        "thinking_tokens": thinking_t,
                    },
                )
            except Exception as m_err:
                logger.warning(f"[GeminiLive][Telemetry] Failed processing live metrics: {m_err}")

        await session.start(room=ctx.room, agent=agent)

        async def idle_live_config_watcher():
            while True:
                await asyncio.sleep(2.0)
                if bound_user_id and bound_jti and bound_token_version is not None:
                    if validate_worker_session(bound_user_id, bound_jti, bound_token_version) is None:
                        logger.warning(f"[LiveKitAuth] Active GeminiLive session revoked for user={bound_user_id}")
                        asyncio.create_task(_cleanup_and_shutdown("session_revoked"))
                        return
                if not sync_manager.is_turn_in_progress:
                    async with sync_manager.turn_lock:
                        await sync_manager.check_and_reload_if_needed()

        watcher_task = asyncio.create_task(idle_live_config_watcher())
        cleanup_started = [False]

        async def _cleanup_and_shutdown(reason: str) -> None:
            if cleanup_started[0]:
                return
            cleanup_started[0] = True
            logger.info(f"[GeminiLive] Cleaning up room={getattr(ctx.room, 'name', session_id)} reason={reason}")
            try:
                await asyncio.wait_for(persist_queue.join(), timeout=2.0)
            except Exception:
                pass
            for bg_task in (watcher_task, persist_task):
                if bg_task and not bg_task.done():
                    bg_task.cancel()
                    try:
                        await bg_task
                    except (asyncio.CancelledError, Exception):
                        pass
            try:
                from app.core.database import close_db_connection
                await close_db_connection()
            except Exception:
                pass
            try:
                ctx.shutdown(reason=reason)
            except Exception as shutdown_err:
                logger.debug(f"[GeminiLive] ctx.shutdown notice: {shutdown_err}")

        @session.on("close")
        def on_live_session_close(ev):
            asyncio.create_task(_cleanup_and_shutdown("session_closed"))

        @ctx.room.on("participant_disconnected")
        def on_live_participant_disconnected(participant):
            if not getattr(ctx.room, "remote_participants", None):
                asyncio.create_task(_cleanup_and_shutdown("remote_participant_disconnected"))

        try:
            greeting_msg = (getattr(settings, "AGENT_GREETING", None) or "Hello! How can I help you today?").strip()
            if greeting_msg:
                await session.generate_reply(
                    instructions=f"Greet the user warmly and naturally in one brief spoken sentence. Example: '{greeting_msg}'"
                )
        except Exception as e:
            logger.warning(f"[GeminiLive] Initial greeting notice: {e}")
        return

    # ------------------------------------------------------------------
    # Branch B: Standard Modular Pipeline (STT -> LangGraph -> TTS)
    # ------------------------------------------------------------------
    # Publish initial in-call voice metadata to LiveKit participant
    init_provider = settings.effective_tts_provider
    init_model = settings.effective_tts_model
    init_req_v, init_eff_v, init_fb = resolve_tts_voice(init_provider, init_model, "en")
    init_vname = get_voice_display_name(init_provider, init_eff_v)
    await publish_voice_metadata(
        ctx=ctx,
        provider=init_provider,
        model=init_model,
        lang="en",
        req_voice=init_req_v,
        eff_voice=init_eff_v,
        voice_name=init_vname,
        fallback_applied=init_fb
    )

    # 3. Configure plugins: Silero VAD (prewarmed in proc.userdata) + Replaceable STT & TTS Adapters
    vad = ctx.proc.userdata.get("vad") if hasattr(ctx, "proc") and hasattr(ctx.proc, "userdata") else None
    if vad is None:
        logger.info("[LiveKit][Cold] Prewarmed Silero VAD not found in proc.userdata, loading on the fly...")
        vad = silero.VAD.load(
            min_speech_duration=settings.SILERO_VAD_MIN_SPEECH_DURATION,
            activation_threshold=settings.SILERO_VAD_ACTIVATION_THRESHOLD,
            deactivation_threshold=settings.SILERO_VAD_DEACTIVATION_THRESHOLD,
            min_silence_duration=0.55,
            prefix_padding_duration=0.5,
        )
    else:
        logger.info("[LiveKit][Warm] Reusing prewarmed Silero VAD from proc.userdata (0ms)")
    
    raw_stt = create_stt_adapter(vad=vad)
    adapted_stt = RomanizingSTTWrapper(raw_stt)

    # Replaceable TTS dynamic instantiation
    tts = create_tts_adapter(session_id=session_id)

    logger.info(
        f"Active Providers: STT='{settings.effective_stt_provider}', TTS='{settings.effective_tts_provider}'"
    )

    # 4. TurnHandlingOptions with responsive VAD endpointing & crisp barge-in
    turn_handling: TurnHandlingOptions = {
        "turn_detection": "vad",
        "endpointing": {
            "mode": "fixed",
            "min_delay": 0.35,
            "max_delay": 1.2,
        },
        "interruption": {
            "enabled": True,
            "mode": "vad",
            "min_duration": 0.25,
            "min_words": 1,
            "discard_audio_if_uninterruptible": True,
            "resume_false_interruption": True,
            "false_interruption_timeout": 1.2,
        }
    }

    session = AgentSession(
        vad=vad,
        stt=adapted_stt,
        tts=tts,
        turn_handling=turn_handling
    )

    turn_perf_state: Dict[str, Optional[float]] = {
        "user_speech_end_ts": None,
    }

    tts_ref = [tts]
    sync_manager = ConfigSyncManager(
        session=session,
        vad=vad,
        adapted_stt=adapted_stt,
        tts_ref=tts_ref,
        session_id=session_id,
        ctx=ctx
    )

    async def handle_user_query(user_transcript: str):
        if getattr(settings, "effective_voice_provider", "").lower() == "disabled":
            logger.info("[LiveKit Worker] Voice provider is disabled. Short-circuiting turn.")
            return

        user_transcript = user_transcript.strip()
        if not user_transcript:
            return

        async with sync_manager.turn_lock:
            await sync_manager.check_and_reload_if_needed()

        sync_manager.is_turn_in_progress = True
        tts = tts_ref[0]

        asyncio.create_task(_maybe_autotitle_session(session_id, user_transcript))
        await update_agent_state("thinking")

        t_speech_committed = time.perf_counter()
        if turn_perf_state["user_speech_end_ts"] is None:
            turn_perf_state["user_speech_end_ts"] = t_speech_committed
        speech_end_ref = turn_perf_state["user_speech_end_ts"]
        logger.info(
            f"[PERF] user_speech_end delta_ms={(t_speech_committed - speech_end_ref)*1000:.2f} mode=standard"
        )
        turn_id = f"{session_id}_{int(t_speech_committed * 1000)}"

        # Compute STT duration for telemetry
        stt_duration = max(1.0, len(user_transcript.split()) * 0.4)

        # -------------------------------------------------------------
        # Gate 1: Noise & Phantom Hallucination Filter
        # -------------------------------------------------------------
        if settings.ENABLE_GATE1_NOISE_FILTER:
            drop_reason = get_noise_or_phantom_reason(user_transcript)
            if drop_reason:
                logger.info(
                    f"[Gate 1] Dropped unaddressed noise/phantom speech: reason='{drop_reason}', char_count={len(user_transcript)}"
                )
                record_usage_background(
                    request_id=f"{turn_id}_stt_dropped",
                    session_id=session_id,
                    user_id=bound_user_id,
                    channel="voice_modular",
                    capability="stt",
                    operation="stt_transcribe",
                    provider=settings.effective_stt_provider,
                    model_id=settings.effective_stt_model,
                    audio_duration_seconds=stt_duration,
                    usage_source="estimated",
                    status="dropped",
                    metadata_json={
                        "dropped_by_gate1": True,
                        "reason": drop_reason,
                        "char_count": len(user_transcript),
                    },
                )
                sync_manager.is_turn_in_progress = False
                await update_agent_state("idle")
                return

        # Record valid incoming STT request
        record_usage_background(
            request_id=f"{turn_id}_stt",
            session_id=session_id,
            user_id=bound_user_id,
            channel="voice_modular",
            capability="stt",
            operation="stt_transcribe",
            provider=settings.effective_stt_provider,
            model_id=settings.effective_stt_model,
            audio_duration_seconds=stt_duration,
            usage_source="estimated",
            status="success",
            metadata_json={"transcript": user_transcript},
        )

        # Check DB for previous assistant message to resolve sticky context & questions
        session_db_history: List[Dict[str, Any]] = []
        last_asst_text: Optional[str] = None
        last_session_lang: str = "en"
        try:
            session_db_history = await get_chat_history(session_id, limit=50, user_id=bound_user_id)
            for msg in reversed(session_db_history):
                if msg.get("sender") == "agent":
                    if not last_asst_text:
                        last_asst_text = msg.get("content", "")
                elif msg.get("sender") == "user" and msg.get("content"):
                    last_session_lang = detect_user_language(msg.get("content", ""))
                    break
        except Exception as e:
            logger.warning(f"[Gate 2] Failed to inspect recent chat history: {e}")

        # -------------------------------------------------------------
        # Gate 2 & Gate 2.5: Intent Classification for Dynamic LLM Routing
        # (Routes to dynamic conversational LLM; does NOT speak static templates)
        # -------------------------------------------------------------
        detected_route = "rag"
        initial_needs_retrieval = True

        if settings.ENABLE_GATE2_SOCIAL_FASTPATH:
            norm_text = normalize_transcript(user_transcript)
            social_intent = classify_social_intent(
                norm_text,
                last_assistant_message=last_asst_text
            )
            if social_intent:
                detected_route = "social"
                initial_needs_retrieval = False
                logger.info(
                    f"[Gate 2] Social intent matched: intent={social_intent}, routing to dynamic conversational LLM"
                )

        if detected_route == "rag" and settings.ENABLE_SEMANTIC_SOCIAL_ROUTER:
            semantic_match = await check_semantic_route(
                query=user_transcript,
                last_assistant_message=last_asst_text,
                session_id=session_id
            )
            if semantic_match and semantic_match.get("matched"):
                social_intent = semantic_match.get("intent") or "SOCIAL_SMALLTALK"
                detected_route = "social"
                initial_needs_retrieval = False
                logger.info(
                    f"[Gate 2.5/SemanticRouter] Social semantic route matched: intent={social_intent}, "
                    f"score={semantic_match.get('score', 0.0):.3f}, routing to dynamic conversational LLM"
                )

        # -------------------------------------------------------------
        # Gate 3: Intelligent Knowledge & Conversation Routing (LangGraph)
        # -------------------------------------------------------------
        user_lang = detect_user_language(
            user_transcript,
            history=[HumanMessage(content=m.get("content", "")) for m in session_db_history if m.get("sender") == "user"]
        )

        # For Hindi/Hinglish with Urdu/Devanagari script, spawn background romanization
        # so RAG graph begins immediately without waiting ~1.0s
        if user_lang == "hi" and re.search(r'[\u0600-\u06FF\u0900-\u097F]', user_transcript):
            async def _bg_log_roman(raw_t: str):
                try:
                    r_text = await romanize_script(raw_t)
                    logger.info(f"User Speech Romanized [HI]: '{r_text}'")
                except Exception:
                    pass
            asyncio.create_task(_bg_log_roman(user_transcript))

        logger.info(f"User Speech Committed [{user_lang.upper()}]: '{user_transcript}'")
        
        api_key = settings.effective_llm_api_key
        is_local_llm = settings.effective_llm_provider == "local"
        config = {
            "configurable": {
                "thread_id": f"{bound_user_id}::{session_id}" if bound_user_id else session_id,
                "api_key": api_key,
                "openrouter_key": api_key,
                "max_tokens": 150 if is_local_llm else settings.LOCAL_MAX_TOKENS,
                "disable_thinking": True,
                "scrub_think_tags": True,
                "is_voice": True,
            }
        }

        # Inspect existing messages in LangGraph checkpointer for this session
        current_state = await graph.aget_state(config)
        existing_msgs = current_state.values.get("messages", []) if current_state else []

        # If checkpointer has no history yet, seed it with already-fetched SQLite history (0ms redundant DB read)
        messages_to_pass = []
        if not existing_msgs:
            for entry in session_db_history:
                sender = entry.get("sender")
                content = entry.get("content", "")
                if sender == "user":
                    messages_to_pass.append(HumanMessage(content=content))
                elif sender == "agent":
                    messages_to_pass.append(AIMessage(content=content))

        # Pass current turn's user speech as HumanMessage into LangGraph
        messages_to_pass.append(HumanMessage(content=user_transcript))

        initial_state = {
            "raw_query": user_transcript,
            "question": user_transcript,
            "translated_query": "",
            "rewritten_query": "",
            "route": detected_route,
            "needs_retrieval": initial_needs_retrieval,
            "messages": messages_to_pass,
            "session_id": session_id,
            "request_id": turn_id,
            "user_id": bound_user_id,
            "user_role": bound_role,
        }

        # Persist user speech to SQLite
        try:
            await save_chat_message(session_id, "user", user_transcript, user_id=bound_user_id)
        except Exception as e:
            logger.warning(f"Failed to save user speech to DB: {e}")
        
        if user_lang == "ar":
            fallback_msg = "عذراً، لم أجد معلومات محددة بخصوص ذلك في قاعدة بياناتنا."
        elif user_lang == "hi":
            fallback_msg = "Maaf kijiye, mujhe is baare mein hamari knowledge base mein koi specific jankari nahi mili."
        else:
            fallback_msg = settings.FALLBACK_STRICT_RESPONSE

        try:
            t_tool0 = time.perf_counter()
            if detected_route == "rag":
                asyncio.create_task(update_agent_state("thinking", searching_kb=True))
                logger.info(
                    f"[PERF] tool_call_received name=langgraph_rag delta_ms={(t_tool0 - speech_end_ref)*1000:.2f}"
                )
            else:
                asyncio.create_task(update_agent_state("thinking", searching_kb=False))
            result = await graph.ainvoke(initial_state, config=config)
            if detected_route == "rag":
                t_tool1 = time.perf_counter()
                logger.info(
                    f"[PERF] tool_response_sent name=langgraph_rag tool_ms={(t_tool1 - t_tool0)*1000:.2f} "
                    f"delta_ms={(t_tool1 - speech_end_ref)*1000:.2f}"
                )
            raw_answer = result.get("final_answer") or fallback_msg
            detected_lang = result.get("detected_language") or user_lang
            # Enforce Hard Citation Invariant before DB write
            route = result.get("route", "rag")
            needs_retrieval = result.get("needs_retrieval", True)
            is_context_relevant = result.get("is_context_relevant", False)

            if route != "rag" or not needs_retrieval or not is_context_relevant:
                citations = []
            else:
                citations = result.get("citations", [])

            # Persist agent response and citations to SQLite
            try:
                citations_json = json.dumps(citations)
                await save_chat_message(session_id, "agent", raw_answer, citations_json, user_id=bound_user_id)
            except Exception as e:
                logger.warning(f"Failed to save agent response to DB: {e}")

            # Dynamic Voice Resolution: Select language-appropriate voice
            provider = settings.effective_tts_provider
            model = settings.effective_tts_model
            requested_voice_id, effective_voice_id, fallback_applied = resolve_tts_voice(
                provider=provider,
                model=model,
                lang=detected_lang
            )

            # Update active TTS voice using latest adapter reference
            tts = tts_ref[0]
            if hasattr(tts, "update_voice"):
                tts.update_voice(effective_voice_id)
            elif hasattr(tts, "update_options"):
                tts.update_options(voice=effective_voice_id)
            elif hasattr(tts, "_opts"):
                tts._opts.voice = effective_voice_id

            logger.info(
                f"[TTS][Turn] Provider: {provider}, Model: {model}, Language: {detected_lang}, "
                f"Requested: {requested_voice_id}, Effective: {effective_voice_id}, Fallback: {fallback_applied}"
            )

            voice_name = get_voice_display_name(provider, effective_voice_id)
            await publish_voice_metadata(
                ctx=ctx,
                provider=provider,
                model=model,
                lang=detected_lang,
                req_voice=requested_voice_id,
                eff_voice=effective_voice_id,
                voice_name=voice_name,
                fallback_applied=fallback_applied
            )

            # Clean response for TTS engine
            spoken_text = strip_citations_for_tts(raw_answer, lang=detected_lang)
            if detected_lang == "hi" and re.search(r'[\u0600-\u06FF\u0900-\u097F]', spoken_text):
                spoken_text = await romanize_script(spoken_text)

            logger.info(f"TTS Spoken Output [{detected_lang.upper()}]: {spoken_text}")
            logger.info(
                f"TTS Voice Active: {effective_voice_id} (Provider: {provider}, Model: {model})"
            )

            if hasattr(tts, "session_id"):
                tts.session_id = session_id
            if hasattr(tts, "user_id"):
                tts.user_id = bound_user_id

            # If not native Gemini TTS, track character-billed / OpenAI-compatible TTS here
            if settings.effective_tts_provider != "gemini":
                record_usage_background(
                    request_id=f"{turn_id}_tts",
                    session_id=session_id,
                    user_id=bound_user_id,
                    channel="voice_modular",
                    capability="tts",
                    operation="tts_synthesize",
                    provider=settings.effective_tts_provider,
                    model_id=settings.effective_tts_model,
                    character_count=len(spoken_text),
                    audio_duration_seconds=max(1.0, len(spoken_text.split()) * 0.4),
                    usage_source="provider_exact",
                    status="success",
                    metadata_json={"character_count": len(spoken_text)},
                )

            await update_agent_state("speaking", searching_kb=False)
            logger.info(
                f"[PERF] playback_started delta_ms={(time.perf_counter() - speech_end_ref)*1000:.2f} mode=standard"
            )
            say_handle = session.say(spoken_text)
            if asyncio.iscoroutine(say_handle):
                await say_handle
        except Exception as e:
            logger.error(f"Error executing LangGraph pipeline: {e}")
            await update_agent_state("speaking", searching_kb=False)
            say_handle = session.say(fallback_msg)
            if asyncio.iscoroutine(say_handle):
                await say_handle
        finally:
            turn_perf_state["user_speech_end_ts"] = None
            await update_agent_state("idle", searching_kb=False)
            sync_manager.is_turn_in_progress = False
            await sync_manager.check_and_reload_if_needed()

    class VoiceRAGAgent(Agent):
        async def on_user_turn_completed(
            self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
        ) -> None:
            user_text = "".join(new_message.content) if isinstance(new_message.content, list) else str(new_message.content or "")
            logger.info(f"[Turn Completed] User message: '{user_text}'")
            if user_text:
                await handle_user_query(user_text)
            raise StopResponse()

    agent_instructions = (
        settings.get_agent_persona_prompt()
        if hasattr(settings, "get_agent_persona_prompt")
        else "You are an enterprise voice assistant."
    )
    agent = VoiceRAGAgent(
        instructions=agent_instructions,
        turn_handling=turn_handling
    )
    await session.start(room=ctx.room, agent=agent)

    # Background idle configuration monitor for zero-turn periods & out-of-turn session revocation
    async def idle_config_watcher():
        while True:
            await asyncio.sleep(2.0)
            if bound_user_id and bound_jti and bound_token_version is not None:
                if validate_worker_session(bound_user_id, bound_jti, bound_token_version) is None:
                    logger.warning(f"[LiveKitAuth] Active StandardVoice session revoked for user={bound_user_id}")
                    asyncio.create_task(_cleanup_standard_session("session_revoked"))
                    return
            if not sync_manager.is_turn_in_progress:
                async with sync_manager.turn_lock:
                    await sync_manager.check_and_reload_if_needed()

    watcher_task = asyncio.create_task(idle_config_watcher())
    std_cleanup_started = [False]

    async def _cleanup_standard_session(reason: str) -> None:
        if std_cleanup_started[0]:
            return
        std_cleanup_started[0] = True
        logger.info(f"[StandardVoice] Cleaning up room={getattr(ctx.room, 'name', session_id)} reason={reason}")
        if watcher_task and not watcher_task.done():
            watcher_task.cancel()
            try:
                await watcher_task
            except (asyncio.CancelledError, Exception):
                pass
        try:
            from app.core.database import close_db_connection
            await close_db_connection()
        except Exception:
            pass
        try:
            ctx.shutdown(reason=reason)
        except Exception as shutdown_err:
            logger.debug(f"[StandardVoice] ctx.shutdown notice: {shutdown_err}")

    # 6. Greet participant to publish initial audio track & activate visualizer
    try:
        greeting_msg = (getattr(settings, "AGENT_GREETING", None) or "Hello! How can I help you today?").strip()
        if greeting_msg:
            await session.say(greeting_msg)
    except Exception as e:
        logger.warning(f"Initial greeting notice: {e}")

    # 7. Event listeners
    @session.on("close")
    def on_standard_session_close(ev):
        asyncio.create_task(_cleanup_standard_session("session_closed"))

    @ctx.room.on("participant_disconnected")
    def on_standard_participant_disconnected(participant):
        if not getattr(ctx.room, "remote_participants", None):
            asyncio.create_task(_cleanup_standard_session("remote_participant_disconnected"))

    @session.on("user_state_changed")
    def on_user_state_changed(ev):
        old_st = getattr(ev, "old_state", None)
        new_st = getattr(ev, "new_state", None)
        if new_st == "speaking":
            turn_perf_state["user_speech_end_ts"] = None
        elif old_st == "speaking" and new_st == "listening":
            turn_perf_state["user_speech_end_ts"] = time.perf_counter()
            logger.info("[PERF] user_speech_end source=vad_state_changed delta_ms=0.00")

    @session.on("user_input_transcribed")
    def on_user_speech(ev: UserInputTranscribedEvent):
        if ev.is_final and turn_perf_state["user_speech_end_ts"] is None:
            turn_perf_state["user_speech_end_ts"] = time.perf_counter()
        logger.info(f"[LiveKit Speech Event] is_final={ev.is_final}, transcript='{ev.transcript}'")

if __name__ == "__main__":
    os.environ["IS_WORKER"] = "1"
    cli.run_app(server)
