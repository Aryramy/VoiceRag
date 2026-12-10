#!/usr/bin/env python3
"""Zero-admin portable Windows launcher for VoiceRag (standard library only).

Resolves APP_DIR from script location (read-only safe) and DATA_DIR from
VOICERAG_DATA_DIR or %LOCALAPPDATA%\\VoiceRag. Keeps all SQLite DBs, Qdrant vectors,
uploads, branding assets, logs, and .env secrets strictly inside DATA_DIR.
"""
from __future__ import annotations

import argparse
import ctypes
from ctypes import wintypes
import json
import os
import secrets
import shutil
import signal
import socket
import string
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path
from typing import Dict, List, Optional, TextIO, Tuple

APP_DIR = Path(__file__).resolve().parent
PORTS_TO_CHECK: Tuple[Tuple[str, int], ...] = (
    ("LiveKit Signaling", 7880),
    ("FastAPI Backend", 8000),
    ("Next.js Frontend", 3000),
)


def resolve_data_dir() -> Path:
    explicit = (os.environ.get("VOICERAG_DATA_DIR") or "").strip()
    if explicit:
        return Path(explicit).resolve()
    local_app_data = (os.environ.get("LOCALAPPDATA") or "").strip()
    if local_app_data:
        return (Path(local_app_data) / "VoiceRag").resolve()
    return (Path.home() / "AppData" / "Local" / "VoiceRag").resolve()


def ensure_data_layout(data_dir: Path) -> Dict[str, Path]:
    subdirs = {
        "root": data_dir,
        "data": data_dir / "data",
        "uploads": data_dir / "data" / "knowledge_base",
        "branding": data_dir / "data" / "branding",
        "logs": data_dir / "logs",
        "qdrant": data_dir / "qdrant_storage",
        "offline_qdrant": data_dir / "qdrant_local_db",
    }
    for path in subdirs.values():
        path.mkdir(parents=True, exist_ok=True)
    return subdirs


def _generate_strong_password(length: int = 18) -> str:
    """Generate a strong >=16-char password satisfying all password policy classes."""
    rng = secrets.SystemRandom()
    uppers = string.ascii_uppercase
    lowers = string.ascii_lowercase
    digits = string.digits
    symbols = "!@#$%^&*-_=+"
    all_chars = uppers + lowers + digits + symbols
    chars = [
        rng.choice(uppers),
        rng.choice(uppers),
        rng.choice(lowers),
        rng.choice(lowers),
        rng.choice(digits),
        rng.choice(digits),
        rng.choice(symbols),
        rng.choice(symbols),
    ]
    chars.extend(rng.choice(all_chars) for _ in range(max(0, length - len(chars))))
    rng.shuffle(chars)
    return "".join(chars)


def parse_env_file(env_path: Path) -> Dict[str, str]:
    values: Dict[str, str] = {}
    if not env_path.exists():
        return values
    for raw_line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        if len(val) >= 2 and ((val[0] == val[-1] == '"') or (val[0] == val[-1] == "'")):
            val = val[1:-1]
        if key:
            values[key] = val
    return values


def ensure_data_env_file(env_path: Path, has_bundled_fastembed: bool) -> Dict[str, str]:
    """Create DATA_DIR/.env with random secrets on first run (never persists bootstrap password)."""
    if not env_path.exists():
        jwt_secret = secrets.token_hex(32)
        admin_session_secret = secrets.token_hex(32)
        lk_key = f"lk_{secrets.token_hex(8)}"
        lk_secret = secrets.token_hex(24)
        offline_flag = "true" if has_bundled_fastembed else "false"
        template = "\n".join([
            "# VoiceRag Local User Configuration (auto-generated on first launch)",
            "APP_ENV=development",
            "COOKIE_SECURE=false",
            "APP_BASE_URL=http://127.0.0.1:3000",
            "ALLOWED_ORIGINS=http://127.0.0.1:3000,http://localhost:3000",
            f"JWT_SECRET={jwt_secret}",
            f"ADMIN_SESSION_SECRET={admin_session_secret}",
            "",
            "# Loopback LiveKit WebRTC Settings",
            "LIVEKIT_URL=ws://127.0.0.1:7880",
            f"LIVEKIT_API_KEY={lk_key}",
            f"LIVEKIT_API_SECRET={lk_secret}",
            "",
            "# Retrieval & Local Embeddings Defaults",
            "EMBEDDING_PROVIDER=local",
            f"OFFLINE_MODELS_ONLY={offline_flag}",
            "",
            "# Voice Mode (configure API keys in Admin Control Plane -> AI Providers to enable cloud voice)",
            "VOICE_ENGINE_MODE=modular_tts",
            "VOICE_PROVIDER=disabled",
            "",
        ])
        env_path.write_text(template, encoding="utf-8")
        print(f"[Setup] Created fresh configuration file: {env_path}")

    env_vals = parse_env_file(env_path)
    # Backfill LiveKit keys into parsed dict if an older custom .env omitted them
    env_vals.setdefault("LIVEKIT_URL", "ws://127.0.0.1:7880")
    env_vals.setdefault("LIVEKIT_API_KEY", "devkey")
    env_vals.setdefault("LIVEKIT_API_SECRET", "secret")
    return env_vals


def prepare_first_run_bootstrap(data_dir: Path) -> Optional[Tuple[str, str, Path]]:
    """Generate ephemeral one-time admin credentials when voicerag_auth.db does not exist yet."""
    auth_db_path = data_dir / "data" / "voicerag_auth.db"
    if auth_db_path.exists():
        return None

    email = (os.environ.get("BOOTSTRAP_ADMIN_EMAIL") or "admin@voicerag.local").strip()
    password = (os.environ.get("BOOTSTRAP_ADMIN_PASSWORD") or "").strip() or _generate_strong_password(18)
    creds_file = data_dir / "FIRST_RUN_CREDENTIALS.txt"
    creds_body = "\n".join([
        "VoiceRag First-Run Administrator Credentials",
        "==========================================",
        "Web URL:  http://127.0.0.1:3000",
        f"Email:    {email}",
        f"Password: {password}",
        "",
        "IMPORTANT:",
        "- Sign in with these one-time credentials, then rotate your password in Admin Control Plane.",
        "- Delete this file after saving your password securely.",
        "",
    ])
    creds_file.write_text(creds_body, encoding="utf-8")
    return email, password, creds_file


def resolve_python_executable() -> Path:
    portable_py = APP_DIR / "runtime" / "python" / "python.exe"
    if portable_py.exists():
        return portable_py
    venv_py = APP_DIR / ".venv" / "Scripts" / "python.exe"
    if venv_py.exists():
        return venv_py
    return Path(sys.executable).resolve()


def resolve_node_executable() -> Path:
    portable_node = APP_DIR / "runtime" / "node" / "node.exe"
    if portable_node.exists():
        return portable_node
    which_node = shutil.which("node")
    if which_node:
        return Path(which_node).resolve()
    raise FileNotFoundError(
        "Node.js runtime not found at runtime\\node\\node.exe or on PATH."
    )


def resolve_frontend_server_js() -> Path:
    direct = APP_DIR / "frontend-standalone" / "server.js"
    if direct.exists():
        return direct
    nested = APP_DIR / "frontend" / ".next" / "standalone" / "server.js"
    if nested.exists():
        return nested
    raise FileNotFoundError(
        "Next.js standalone server not found (expected frontend-standalone\\server.js)."
    )


def resolve_fastembed_dir() -> Path:
    bundled = APP_DIR / "models" / "fastembed"
    if bundled.exists():
        return bundled
    dev_cache = APP_DIR / ".models_cache" / "fastembed"
    return dev_cache


def _is_port_in_use(port: int, host: str = "127.0.0.1") -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.5)
    try:
        return sock.connect_ex((host, port)) == 0
    finally:
        sock.close()


def _is_pid_running_windows(pid: int) -> bool:
    if pid <= 0 or sys.platform != "win32":
        return False
    SYNCHRONIZE = 0x00100000
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    handle = ctypes.windll.kernel32.OpenProcess(
        SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, pid
    )
    if not handle:
        return False
    try:
        wait_res = ctypes.windll.kernel32.WaitForSingleObject(handle, 0)
        WAIT_TIMEOUT = 0x00000102
        return wait_res == WAIT_TIMEOUT
    finally:
        ctypes.windll.kernel32.CloseHandle(handle)


def check_existing_instance_or_ports(pids_file: Path) -> None:
    if pids_file.exists():
        try:
            payload = json.loads(pids_file.read_text(encoding="utf-8"))
            running_pids = [
                int(v)
                for k, v in payload.items()
                if k.endswith("_pid") and isinstance(v, int) and _is_pid_running_windows(v)
            ]
            if running_pids:
                raise RuntimeError(
                    f"VoiceRag appears to already be running (PIDs: {', '.join(map(str, running_pids))}).\n"
                    "Run Stop-VoiceRag.bat first before starting a new session."
                )
        except (ValueError, OSError):
            pass

    busy = [(label, port) for label, port in PORTS_TO_CHECK if _is_port_in_use(port)]
    if busy:
        details = ", ".join(f"{label} (127.0.0.1:{port})" for label, port in busy)
        raise RuntimeError(
            f"Required local port(s) already in use: {details}.\n"
            "If an earlier VoiceRag instance is open, run Stop-VoiceRag.bat or close the conflicting app."
        )


def _create_kill_on_close_job() -> Optional[int]:
    """Create a Windows Job Object with KILL_ON_JOB_CLOSE so closing the window leaves zero orphans."""
    if sys.platform != "win32":
        return None
    try:
        kernel32 = ctypes.windll.kernel32
        JobObjectExtendedLimitInformation = 9
        JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x00002000

        class IO_COUNTERS(ctypes.Structure):
            _fields_ = [
                ("ReadOperationCount", ctypes.c_uint64),
                ("WriteOperationCount", ctypes.c_uint64),
                ("OtherOperationCount", ctypes.c_uint64),
                ("ReadTransferCount", ctypes.c_uint64),
                ("WriteTransferCount", ctypes.c_uint64),
                ("OtherTransferCount", ctypes.c_uint64),
            ]

        class JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("PerProcessUserTimeLimit", ctypes.c_int64),
                ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD),
                ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t),
                ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t),
                ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD),
            ]

        class JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
            _fields_ = [
                ("BasicLimitInformation", JOBOBJECT_BASIC_LIMIT_INFORMATION),
                ("IoInfo", IO_COUNTERS),
                ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t),
            ]

        job = kernel32.CreateJobObjectW(None, None)
        if not job:
            return None

        info = JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
        info.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        ok = kernel32.SetInformationJobObject(
            job,
            JobObjectExtendedLimitInformation,
            ctypes.byref(info),
            ctypes.sizeof(info),
        )
        if not ok:
            kernel32.CloseHandle(job)
            return None
        return int(job)
    except Exception:
        return None


def _assign_process_to_job(job_handle: Optional[int], proc: subprocess.Popen) -> None:
    if sys.platform != "win32" or not job_handle:
        return
    try:
        proc_handle = getattr(proc, "_handle", None)
        if proc_handle:
            ctypes.windll.kernel32.AssignProcessToJobObject(
                wintypes.HANDLE(job_handle), wintypes.HANDLE(int(proc_handle))
            )
    except Exception:
        pass


def _close_handle(job_handle: Optional[int]) -> None:
    if sys.platform == "win32" and job_handle:
        try:
            ctypes.windll.kernel32.CloseHandle(wintypes.HANDLE(job_handle))
        except Exception:
            pass


def _write_pids_file(pids_file: Path, pid_map: Dict[str, int]) -> None:
    tmp = pids_file.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(pid_map, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, pids_file)


def _terminate_process_tree(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()


def _http_is_ok(url: str) -> bool:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=2.0) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def _tail_file(path: Path, max_lines: int = 25) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-max_lines:])
    except Exception:
        return ""


def run_alembic_migrations(python_exe: Path, env: Dict[str, str], log_dir: Path) -> None:
    print("[Init] Applying auth database migrations (alembic upgrade head)...")
    log_path = log_dir / "alembic.log"
    res = subprocess.run(
        [str(python_exe), "-m", "alembic", "upgrade", "head"],
        cwd=str(APP_DIR),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    log_path.write_text((res.stdout or "") + "\n" + (res.stderr or ""), encoding="utf-8")
    if res.returncode != 0:
        raise RuntimeError(
            f"Alembic migration failed (exit {res.returncode}). See {log_path}:\n{res.stderr or res.stdout}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="VoiceRag Portable Windows Launcher")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")
    parser.add_argument("--health-timeout", type=int, default=90, help="Health check timeout in seconds")
    args = parser.parse_args()

    data_dir = resolve_data_dir()
    dirs = ensure_data_layout(data_dir)
    pids_file = dirs["logs"] / "pids.json"

    print("============================================================")
    print("  VoiceRag Portable Launcher")
    print(f"  App Directory:  {APP_DIR}")
    print(f"  Data Directory: {data_dir}")
    print("============================================================")

    check_existing_instance_or_ports(pids_file)

    python_exe = resolve_python_executable()
    node_exe = resolve_node_executable()
    livekit_exe = APP_DIR / "bin" / "livekit-server.exe"
    if not livekit_exe.exists():
        raise FileNotFoundError(f"LiveKit binary not found at {livekit_exe}")
    frontend_server_js = resolve_frontend_server_js()
    fastembed_dir = resolve_fastembed_dir()

    has_bundled_models = fastembed_dir.exists() and any(fastembed_dir.iterdir())
    env_file_path = data_dir / ".env"
    parsed_env = ensure_data_env_file(env_file_path, has_bundled_fastembed=has_bundled_models)
    first_run_creds = prepare_first_run_bootstrap(data_dir)

    # Assemble deterministic child environment isolated to DATA_DIR
    child_env = os.environ.copy()
    for k, v in parsed_env.items():
        child_env[k] = v

    auth_db_url = f"sqlite:///{(dirs['data'] / 'voicerag_auth.db').as_posix()}"
    child_env.update({
        "VOICERAG_DATA_DIR": str(data_dir),
        "VOICERAG_ENV_FILE": str(env_file_path),
        "AUTH_DB_URL": auth_db_url,
        "VOICERAG_APP_DB_PATH": str(dirs["data"] / "app.db"),
        "VOICERAG_CHECKPOINT_DB_PATH": str(dirs["data"] / "langgraph_checkpoints.db"),
        "QDRANT_STORAGE_PATH": str(dirs["qdrant"]),
        "OFFLINE_QDRANT_PATH": str(dirs["offline_qdrant"]),
        "VOICERAG_UPLOAD_DIR": str(dirs["uploads"]),
        "VOICERAG_BRANDING_DIR": str(dirs["branding"]),
        "FASTEMBED_CACHE_DIR": str(fastembed_dir),
        "OMP_NUM_THREADS": "1",
        "OPENBLAS_NUM_THREADS": "1",
        "MKL_NUM_THREADS": "1",
        "HF_HUB_DISABLE_SYMLINKS_WARNING": "1",
        "PYTHONUNBUFFERED": "1",
        "PYTHONIOENCODING": "utf-8",
        "PYTHONPATH": str(APP_DIR),
    })

    run_alembic_migrations(python_exe, child_env, dirs["logs"])

    job_handle = _create_kill_on_close_job()
    processes: List[Tuple[str, subprocess.Popen, Path, TextIO]] = []
    shutting_down = False

    def cleanup_all() -> None:
        nonlocal shutting_down
        if shutting_down:
            return
        shutting_down = True
        print("\n[Shutdown] Stopping VoiceRag services cleanly...")
        for label, proc, _lp, fh in reversed(processes):
            try:
                _terminate_process_tree(proc)
            finally:
                try:
                    fh.flush()
                    fh.close()
                except Exception:
                    pass
        try:
            if pids_file.exists():
                pids_file.unlink()
        except Exception:
            pass
        _close_handle(job_handle)
        print("[Shutdown] All VoiceRag services stopped.")

    def _sig_handler(_signum, _frame):
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, _sig_handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, _sig_handler)

    try:
        # 1. LiveKit Server strictly locked to loopback (127.0.0.1)
        lk_log_path = dirs["logs"] / "livekit_server.log"
        lk_log = open(lk_log_path, "w", encoding="utf-8", errors="replace")
        lk_env = child_env.copy()
        lk_key = parsed_env.get("LIVEKIT_API_KEY", "devkey")
        lk_secret = parsed_env.get("LIVEKIT_API_SECRET", "secret")
        lk_env["LIVEKIT_KEYS"] = f"{lk_key}: {lk_secret}"
        lk_proc = subprocess.Popen(
            [
                str(livekit_exe),
                "--dev",
                "--bind", "127.0.0.1",
                "--node-ip", "127.0.0.1",
                "--port", "7880",
                "--rtc.port_range_start", "50000",
                "--rtc.port_range_end", "50100",
                "--rtc.tcp_port", "7881",
            ],
            cwd=str(APP_DIR),
            env=lk_env,
            stdout=lk_log,
            stderr=subprocess.STDOUT,
        )
        _assign_process_to_job(job_handle, lk_proc)
        processes.append(("LiveKit Server", lk_proc, lk_log_path, lk_log))
        print(f"[1/4] LiveKit Server started (PID {lk_proc.pid})")

        # 2. FastAPI Backend (inject one-time bootstrap creds ONLY in subprocess env when DB is fresh)
        api_log_path = dirs["logs"] / "fastapi.log"
        api_log = open(api_log_path, "w", encoding="utf-8", errors="replace")
        api_env = child_env.copy()
        if first_run_creds is not None:
            api_env["BOOTSTRAP_ADMIN_EMAIL"] = first_run_creds[0]
            api_env["BOOTSTRAP_ADMIN_PASSWORD"] = first_run_creds[1]
        api_proc = subprocess.Popen(
            [
                str(python_exe),
                "-m", "uvicorn",
                "app.main:app",
                "--host", "127.0.0.1",
                "--port", "8000",
            ],
            cwd=str(APP_DIR),
            env=api_env,
            stdout=api_log,
            stderr=subprocess.STDOUT,
        )
        _assign_process_to_job(job_handle, api_proc)
        processes.append(("FastAPI Backend", api_proc, api_log_path, api_log))
        print(f"[2/4] FastAPI Backend started (PID {api_proc.pid})")

        # 3. LiveKit Voice Worker
        wrk_log_path = dirs["logs"] / "livekit_worker.log"
        wrk_log = open(wrk_log_path, "w", encoding="utf-8", errors="replace")
        wrk_env = child_env.copy()
        wrk_env["IS_WORKER"] = "1"
        wrk_proc = subprocess.Popen(
            [
                str(python_exe),
                str(APP_DIR / "app" / "worker" / "livekit_worker.py"),
                "dev",
            ],
            cwd=str(APP_DIR),
            env=wrk_env,
            stdout=wrk_log,
            stderr=subprocess.STDOUT,
        )
        _assign_process_to_job(job_handle, wrk_proc)
        processes.append(("LiveKit Voice Worker", wrk_proc, wrk_log_path, wrk_log))
        print(f"[3/4] LiveKit Voice Worker started (PID {wrk_proc.pid})")

        # 4. Next.js Standalone Server
        fe_log_path = dirs["logs"] / "frontend.log"
        fe_log = open(fe_log_path, "w", encoding="utf-8", errors="replace")
        fe_env = child_env.copy()
        fe_env.update({
            "NODE_ENV": "production",
            "HOSTNAME": "127.0.0.1",
            "PORT": "3000",
            "FASTAPI_BACKEND_URL": "http://127.0.0.1:8000",
            "NEXT_PUBLIC_APP_URL": "http://127.0.0.1:3000",
            "NEXT_PUBLIC_LIVEKIT_URL": parsed_env.get("LIVEKIT_URL", "ws://127.0.0.1:7880"),
        })
        fe_proc = subprocess.Popen(
            [str(node_exe), str(frontend_server_js)],
            cwd=str(frontend_server_js.parent),
            env=fe_env,
            stdout=fe_log,
            stderr=subprocess.STDOUT,
        )
        _assign_process_to_job(job_handle, fe_proc)
        processes.append(("Next.js Frontend", fe_proc, fe_log_path, fe_log))
        print(f"[4/4] Next.js Frontend started (PID {fe_proc.pid})")

        pid_map = {
            "livekit_worker_pid": wrk_proc.pid,
            "frontend_pid": fe_proc.pid,
            "fastapi_pid": api_proc.pid,
            "livekit_server_pid": lk_proc.pid,
            "launcher_pid": os.getpid(),
        }
        _write_pids_file(pids_file, pid_map)

        print("\n[Wait] Waiting for FastAPI and Next.js health checks...")
        deadline = time.monotonic() + float(args.health_timeout)
        backend_ok = False
        frontend_ok = False
        while time.monotonic() < deadline:
            for label, proc, lp, _fh in processes:
                if proc.poll() is not None:
                    raise RuntimeError(
                        f"{label} exited unexpectedly during startup (code {proc.returncode}).\n"
                        f"Log tail ({lp}):\n{_tail_file(lp)}"
                    )
            if not backend_ok:
                backend_ok = _http_is_ok("http://127.0.0.1:8000/health")
            if backend_ok and not frontend_ok:
                frontend_ok = _http_is_ok("http://127.0.0.1:3000/api/health")
            if backend_ok and frontend_ok:
                break
            time.sleep(0.5)

        if not (backend_ok and frontend_ok):
            raise RuntimeError(
                f"Timed out waiting for services to become healthy (backend={backend_ok}, frontend={frontend_ok}).\n"
                f"Check logs in {dirs['logs']}."
            )

        print("\n============================================================")
        print("  VoiceRag is READY!")
        print("  App UI:      http://127.0.0.1:3000")
        print("  API Health:  http://127.0.0.1:8000/health")
        print(f"  Data Folder: {data_dir}")
        print(f"  Logs Folder: {dirs['logs']}")
        if first_run_creds is not None:
            print("------------------------------------------------------------")
            print("  FIRST-RUN ADMIN CREDENTIALS (save & rotate after login):")
            print(f"    Email:    {first_run_creds[0]}")
            print(f"    Password: {first_run_creds[1]}")
            print(f"    Saved to: {first_run_creds[2]}")
        print("------------------------------------------------------------")
        print("  Keep this window open. Press Ctrl+C or run Stop-VoiceRag.bat to stop.")
        print("============================================================\n")

        no_browser = args.no_browser or (os.environ.get("VOICERAG_NO_BROWSER", "").strip() == "1")
        if not no_browser:
            try:
                webbrowser.open("http://127.0.0.1:3000")
            except Exception:
                pass

        while True:
            time.sleep(1.0)
            for label, proc, lp, _fh in processes:
                if proc.poll() is not None:
                    raise RuntimeError(
                        f"{label} exited unexpectedly with code {proc.returncode}.\n"
                        f"Log tail ({lp}):\n{_tail_file(lp)}"
                    )

    except KeyboardInterrupt:
        print("\n[Signal] Ctrl+C received.")
        cleanup_all()
        return 0
    except Exception as exc:
        print(f"\n[ERROR] {exc}", file=sys.stderr)
        cleanup_all()
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
