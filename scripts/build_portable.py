#!/usr/bin/env python3
"""Automated Windows Portable Packager for VoiceRag.

Builds:
  - dist/VoiceRag-Portable/
  - dist/VoiceRag-Portable.zip

Caches downloaded relocatable runtimes in .build_cache/ to make rebuilds fast.
Aborts with non-zero exit if any secret, .env, DB, Qdrant index, or test file
is found inside the assembled portable artifact.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD_CACHE_DIR = REPO_ROOT / ".build_cache"
DIST_DIR = REPO_ROOT / "dist"
BUNDLE_NAME = "VoiceRag-Portable"
BUNDLE_DIR = DIST_DIR / BUNDLE_NAME
ZIP_PATH = DIST_DIR / f"{BUNDLE_NAME}.zip"

EXCLUDED_PIP_PACKAGES = {"pytest", "playwright"}
API_KEY_PATTERNS = (
    re.compile(r"sk-proj-[A-Za-z0-9_-]{20,}"),
    re.compile(r"sk-or-v1-[A-Za-z0-9]{20,}"),
    re.compile(r"AIzaSy[A-Za-z0-9_-]{25,}"),
)


def _download_file(url: str, dest: Path) -> Path:
    if dest.exists() and dest.stat().st_size > 0:
        print(f"[Cache Hit] {dest.name}")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    print(f"[Download] {url} -> {dest.name}")
    req = urllib.request.Request(url, headers={"User-Agent": "VoiceRag-Portable-Builder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(tmp, "wb") as out:
        shutil.copyfileobj(resp, out, length=1024 * 256)
    os.replace(tmp, dest)
    return dest


def _resolve_python_standalone_asset() -> Tuple[str, str]:
    """Fetch latest python-build-standalone Windows x86_64 CPython 3.12 release metadata."""
    cached_meta = BUILD_CACHE_DIR / "pbs_latest.json"
    if cached_meta.exists():
        release = json.loads(cached_meta.read_text(encoding="utf-8"))
    else:
        api_url = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
        req = urllib.request.Request(api_url, headers={"User-Agent": "VoiceRag-Portable-Builder/1.0"})
        with urllib.request.urlopen(req, timeout=30) as resp:
            release = json.loads(resp.read().decode("utf-8"))
        cached_meta.parent.mkdir(parents=True, exist_ok=True)
        cached_meta.write_text(json.dumps(release), encoding="utf-8")

    assets = release.get("assets", [])
    # Prefer CPython 3.12 install_only_stripped (or install_only) for Windows x86_64
    for preferred_suffix in (
        "x86_64-pc-windows-msvc-install_only_stripped.tar.gz",
        "x86_64-pc-windows-msvc-install_only.tar.gz",
    ):
        for asset in assets:
            name = asset.get("name", "")
            if name.startswith("cpython-3.12.") and name.endswith(preferred_suffix):
                return name, asset["browser_download_url"]
    raise RuntimeError("Could not find a Windows x86_64 CPython 3.12 install_only asset in python-build-standalone.")


def _prepare_portable_python(target_runtime_dir: Path) -> Path:
    asset_name, download_url = _resolve_python_standalone_asset()
    archive_path = _download_file(download_url, BUILD_CACHE_DIR / asset_name)

    target_runtime_dir.mkdir(parents=True, exist_ok=True)
    print(f"[Extract] Unpacking {asset_name} -> {target_runtime_dir}")
    with tarfile.open(archive_path, "r:gz") as tf:
        tf.extractall(target_runtime_dir, filter="data")

    py_exe = target_runtime_dir / "python" / "python.exe"
    if not py_exe.exists():
        raise RuntimeError(f"Expected python.exe at {py_exe} after extraction.")

    # Filter out test-only packages from requirements.txt
    req_src = REPO_ROOT / "requirements.txt"
    req_lines: List[str] = []
    for raw in req_src.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        pkg_name = re.split(r"[<>=!~\[\s;]", line, maxsplit=1)[0].strip().lower()
        if pkg_name in EXCLUDED_PIP_PACKAGES:
            print(f"[Lean] Excluding test-only dependency from portable runtime: {line}")
            continue
        req_lines.append(line)

    lean_req_file = BUILD_CACHE_DIR / "requirements-portable.txt"
    lean_req_file.write_text("\n".join(req_lines) + "\n", encoding="utf-8")

    print("[Pip] Installing runtime dependencies into portable Python...")
    subprocess.run(
        [
            str(py_exe),
            "-m", "pip",
            "install",
            "--no-warn-script-location",
            "--no-cache-dir",
            "-r", str(lean_req_file),
        ],
        check=True,
    )

    # Verify pytest and AGPL pymupdf are absent and permissive core + parser imports work
    subprocess.run(
        [
            str(py_exe),
            "-c",
            (
                "import importlib.util, fastapi, uvicorn, livekit.agents, qdrant_client, fastembed, alembic, sqlalchemy, "
                "pypdf, pdfplumber, pypdfium2, docx, pptx, openpyxl, defusedxml, PIL, yaml; "
                "assert importlib.util.find_spec('pytest') is None, 'pytest should not be in portable runtime'; "
                "assert importlib.util.find_spec('pymupdf') is None, 'AGPL pymupdf must not be in portable runtime'; "
                "assert importlib.util.find_spec('pymupdf4llm') is None, 'pymupdf4llm must not be in portable runtime'; "
                "print('PORTABLE_PYTHON_OK')"
            ),
        ],
        check=True,
    )
    return py_exe


def _generate_third_party_notices(bundle_dir: Path, py_exe: Path) -> None:
    """Collect license notices and metadata from site-packages *.dist-info and write THIRD_PARTY_LICENSES.txt."""
    print("[Licenses] Generating THIRD_PARTY_LICENSES.txt (and verifying .dist-info licenses)...")
    script = r'''
import json, importlib.metadata as md
from pathlib import Path

site_pkgs = Path(__file__ if '__file__' in globals() else '.').resolve()
items = []
for d in sorted(md.distributions(), key=lambda x: x.metadata.get("Name", "").lower()):
    name = d.metadata.get("Name", "unknown")
    version = d.metadata.get("Version", "")
    lic = d.metadata.get("License") or d.metadata.get("License-Expression") or ""
    classifiers = [c.split("::")[-1].strip() for c in (d.metadata.get_all("Classifier") or []) if "License" in c]
    lic_files = []
    if hasattr(d, "_path") and d._path and Path(d._path).exists():
        dist_dir = Path(d._path)
        for p in sorted(dist_dir.rglob("*")):
            if p.is_file() and any(tok in p.name.upper() for tok in ("LICENSE", "COPYING", "NOTICE")):
                try:
                    lic_files.append((p.name, p.read_text(encoding="utf-8", errors="replace")[:4000]))
                except Exception:
                    pass
    items.append({
        "name": name,
        "version": version,
        "license": (lic.splitlines()[0].strip() if lic else ", ".join(classifiers) or "See dist-info"),
        "files": lic_files,
    })
print(json.dumps(items))
'''
    raw = subprocess.check_output([str(py_exe), "-c", script], text=True)
    pkgs = json.loads(raw)

    lines = [
        "VoiceRag Portable — Third-Party Software Licenses & Notices",
        "=============================================================",
        "",
        "Full original license files are preserved inside runtime/python/Lib/site-packages/*.dist-info/.",
        "",
    ]
    for p in pkgs:
        lines.append(f"- {p['name']} ({p['version']}): {p['license']}")
    lines.append("")
    lines.append("Included License Texts (abbreviated / full notice headers):")
    lines.append("----------------------------------------------------------")
    for p in pkgs:
        if not p["files"]:
            continue
        lines.append(f"\n=== {p['name']} ({p['version']}) ===")
        for fname, txt in p["files"]:
            lines.append(f"[{fname}]\n{txt.strip()}\n")

    (bundle_dir / "THIRD_PARTY_LICENSES.txt").write_text("\n".join(lines), encoding="utf-8")


def _resolve_node_version() -> str:
    try:
        out = subprocess.check_output(["node", "-v"], text=True).strip()
        if out.startswith("v"):
            return out
    except Exception:
        pass
    return "v22.14.0"


def _prepare_portable_node(target_node_dir: Path) -> Path:
    node_ver = _resolve_node_version()
    url = f"https://nodejs.org/dist/{node_ver}/win-x64/node.exe"
    cached_node = _download_file(url, BUILD_CACHE_DIR / f"node-{node_ver}-win-x64.exe")
    target_node_dir.mkdir(parents=True, exist_ok=True)
    dest_node = target_node_dir / "node.exe"
    shutil.copy2(cached_node, dest_node)
    return dest_node


def _build_and_stage_frontend(bundle_dir: Path) -> None:
    frontend_dir = REPO_ROOT / "frontend"
    print("[Frontend] Building Next.js with NEXT_OUTPUT_STANDALONE=1...")
    env = os.environ.copy()
    env["NEXT_OUTPUT_STANDALONE"] = "1"
    npm_cmd = ["cmd", "/c", "npm", "run", "build"] if sys.platform == "win32" else ["npm", "run", "build"]
    subprocess.run(npm_cmd, cwd=str(frontend_dir), env=env, check=True)

    standalone_root = frontend_dir / ".next" / "standalone"
    if not standalone_root.exists():
        raise RuntimeError(f"Next.js standalone output missing at {standalone_root}")

    server_root = standalone_root
    if not (server_root / "server.js").exists():
        candidates = list(standalone_root.rglob("server.js"))
        if not candidates:
            raise RuntimeError(f"Could not locate server.js inside {standalone_root}")
        server_root = candidates[0].parent

    target_fe = bundle_dir / "frontend-standalone"
    print(f"[Frontend] Staging standalone app from {server_root} -> {target_fe}")
    shutil.copytree(
        server_root,
        target_fe,
        ignore=shutil.ignore_patterns(".env", ".env.*"),
    )

    static_src = frontend_dir / ".next" / "static"
    if not static_src.exists():
        raise RuntimeError(f"Next.js static assets missing at {static_src}")
    shutil.copytree(static_src, target_fe / ".next" / "static", dirs_exist_ok=True)

    public_src = frontend_dir / "public"
    if public_src.exists():
        shutil.copytree(public_src, target_fe / "public", dirs_exist_ok=True)
    else:
        print("[Frontend] Note: frontend/public does not exist; skipping public/ copy.")

    if not (target_fe / "server.js").exists():
        raise RuntimeError(f"Staged frontend-standalone missing server.js at {target_fe / 'server.js'}")


def _copy_app_assets(bundle_dir: Path, skip_models: bool = False) -> None:
    print("[Copy] Staging app/, alembic/, bin/, launcher scripts, and models...")
    shutil.copytree(
        REPO_ROOT / "app",
        bundle_dir / "app",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "*.pyo", ".pytest_cache"),
    )
    shutil.copytree(
        REPO_ROOT / "alembic",
        bundle_dir / "alembic",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copy2(REPO_ROOT / "alembic.ini", bundle_dir / "alembic.ini")

    livekit_src = REPO_ROOT / "bin" / "livekit-server.exe"
    if not livekit_src.exists():
        raise RuntimeError(f"Required binary missing: {livekit_src}")
    (bundle_dir / "bin").mkdir(parents=True, exist_ok=True)
    shutil.copy2(livekit_src, bundle_dir / "bin" / "livekit-server.exe")

    for root_file in ("launcher.py", "Start-VoiceRag.bat", "Stop-VoiceRag.bat"):
        src = REPO_ROOT / root_file
        if not src.exists():
            raise RuntimeError(f"Required launcher file missing: {src}")
        shutil.copy2(src, bundle_dir / root_file)

    fastembed_src = REPO_ROOT / ".models_cache" / "fastembed"
    if not skip_models and fastembed_src.exists():
        shutil.copytree(
            fastembed_src,
            bundle_dir / "models" / "fastembed",
            ignore=shutil.ignore_patterns(".locks", "*.lock", "*.tmp"),
        )
    elif not skip_models:
        print(f"[Warn] FastEmbed cache directory not found at {fastembed_src}; portable users will download models on first launch.")

    readme = "\n".join([
        "VoiceRag Portable (Windows Zero-Admin Edition)",
        "==============================================",
        "",
        "How to Run:",
        "  1. Double-click Start-VoiceRag.bat",
        "  2. On first launch, check the console window or %LOCALAPPDATA%\\VoiceRag\\FIRST_RUN_CREDENTIALS.txt",
        "     for your generated one-time administrator email & password.",
        "  3. Open http://127.0.0.1:3000 (opens automatically once ready).",
        "  4. Double-click Stop-VoiceRag.bat or press Ctrl+C in the launcher console to shut down cleanly.",
        "",
        "All user data, databases, vector indexes, uploads, logs, and .env secrets live strictly in:",
        "  %LOCALAPPDATA%\\VoiceRag\\",
        "",
    ])
    (bundle_dir / "README-PORTABLE.txt").write_text(readme, encoding="utf-8")


def _load_dev_secrets_for_exclusion() -> Set[str]:
    """Collect real secret values from repo .env so we assert none leaked into dist/."""
    secrets_to_check: Set[str] = set()
    repo_env = REPO_ROOT / ".env"
    if not repo_env.exists():
        return secrets_to_check
    secret_key_hints = ("API_KEY", "SECRET", "PASSWORD", "TOKEN")
    for raw in repo_env.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip().upper()
        val = val.strip().strip('"').strip("'")
        if any(tok in key for tok in secret_key_hints):
            if len(val) >= 12 and val.lower() not in (
                "devkey",
                "secret",
                "admin123",
                "<generate_64_character_random_hex_secret>",
                "voicerag_secret_admin_session_key_2026",
            ):
                secrets_to_check.add(val)
    return secrets_to_check


def verify_bundle_cleanliness(bundle_dir: Path) -> None:
    """Strict Exclusion Guard: abort immediately if any secrets, DBs, vector indexes, or tests leak."""
    print("[Guard] Running strict exclusion & secret leakage audit on dist/VoiceRag-Portable...")
    forbidden_dir_names = {
        "qdrant_storage",
        "qdrant_local_db",
        ".git",
        "tests",
        "__pycache__",
        ".pytest_cache",
    }
    forbidden_rel_prefixes = (
        "data/knowledge_base",
        "data/branding",
    )
    forbidden_ext = {".db", ".db-wal", ".db-shm", ".sqlite", ".sqlite3"}
    forbidden_exact_names = {
        ".env",
        ".env.local",
        ".env.production",
        ".env.development",
        "first_run_credentials.txt",
        ".config_version.json",
    }

    dev_secrets = _load_dev_secrets_for_exclusion()
    scan_text_exts = {".py", ".ini", ".json", ".js", ".mjs", ".txt", ".bat", ".yaml", ".yml", ".ts", ".tsx"}

    for root, dirs, files in os.walk(bundle_dir):
        root_path = Path(root)
        rel_root = root_path.relative_to(bundle_dir).as_posix().lower()

        for dname in list(dirs):
            d_lower = dname.lower()
            rel_child = f"{rel_root}/{d_lower}".lstrip("./")
            # Skip third-party python site-packages / node_modules internal __pycache__ or tests directories?
            # Top-level app/ or bundle must have zero forbidden dirs; inside site-packages still forbid qdrant/git.
            in_third_party = rel_root.startswith("runtime/") or rel_root.startswith("frontend-standalone/node_modules")
            if d_lower in forbidden_dir_names:
                if in_third_party and d_lower in ("tests", "__pycache__"):
                    continue
                raise AssertionError(f"Forbidden directory leaked into portable bundle: {root_path / dname}")
            if any(rel_child == pref or rel_child.startswith(pref + "/") for pref in forbidden_rel_prefixes):
                raise AssertionError(f"Forbidden mutable data directory leaked into bundle: {root_path / dname}")

        for fname in files:
            fpath = root_path / fname
            f_lower = fname.lower()
            rel_file = fpath.relative_to(bundle_dir).as_posix().lower()

            if f_lower in forbidden_exact_names or f_lower.startswith(".env."):
                raise AssertionError(f"Forbidden env/state file leaked into bundle: {fpath}")
            if fpath.suffix.lower() in forbidden_ext:
                raise AssertionError(f"Forbidden database file leaked into bundle: {fpath}")
            if "pymupdf" in f_lower or "fitz" == fpath.stem.lower():
                raise AssertionError(f"AGPL PyMuPDF artifact found inside portable bundle: {fpath}")

            in_third_party = (
                rel_file.startswith("runtime/")
                or rel_file.startswith("frontend-standalone/node_modules/")
                or rel_file.startswith("models/")
            )
            if not in_third_party and fpath.suffix.lower() in scan_text_exts:
                try:
                    if fpath.stat().st_size <= 2 * 1024 * 1024:
                        content = fpath.read_text(encoding="utf-8", errors="ignore")
                        for pat in API_KEY_PATTERNS:
                            if pat.search(content):
                                raise AssertionError(f"Potential API key pattern matched inside {fpath}")
                        for sec in dev_secrets:
                            if sec in content:
                                raise AssertionError(f"Real secret from repo .env leaked inside {fpath}")
                except AssertionError:
                    raise
                except Exception:
                    pass

    print("[Guard] Exclusion & secret verification PASSED (zero leaks found).")


def _create_zip(bundle_dir: Path, zip_path: Path) -> None:
    print(f"[Zip] Creating {zip_path}...")
    tmp_zip = zip_path.with_suffix(".zip.tmp")
    if tmp_zip.exists():
        tmp_zip.unlink()
    with zipfile.ZipFile(tmp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, _dirs, files in os.walk(bundle_dir):
            for fname in files:
                full_path = Path(root) / fname
                arcname = Path(BUNDLE_NAME) / full_path.relative_to(bundle_dir)
                zf.write(full_path, arcname.as_posix())
    os.replace(tmp_zip, zip_path)


def _dir_size_mb(path: Path) -> float:
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    return total / (1024 * 1024)


def main() -> int:
    parser = argparse.ArgumentParser(description="Build VoiceRag Windows Portable ZIP")
    parser.add_argument("--skip-models", action="store_true", help="Do not bundle .models_cache/fastembed")
    args = parser.parse_args()

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    BUILD_CACHE_DIR.mkdir(parents=True, exist_ok=True)

    if BUNDLE_DIR.exists():
        print(f"[Clean] Removing previous build folder {BUNDLE_DIR}...")
        shutil.rmtree(BUNDLE_DIR)
    BUNDLE_DIR.mkdir(parents=True, exist_ok=True)

    py_exe = _prepare_portable_python(BUNDLE_DIR / "runtime")
    _prepare_portable_node(BUNDLE_DIR / "runtime" / "node")
    _build_and_stage_frontend(BUNDLE_DIR)
    _copy_app_assets(BUNDLE_DIR, skip_models=args.skip_models)
    _generate_third_party_notices(BUNDLE_DIR, py_exe)
    verify_bundle_cleanliness(BUNDLE_DIR)
    _create_zip(BUNDLE_DIR, ZIP_PATH)

    folder_mb = _dir_size_mb(BUNDLE_DIR)
    zip_mb = ZIP_PATH.stat().st_size / (1024 * 1024)
    print("\n============================================================")
    print("  VoiceRag Portable Build Complete!")
    print(f"  Folder: {BUNDLE_DIR} ({folder_mb:.1f} MB)")
    print(f"  ZIP:    {ZIP_PATH} ({zip_mb:.1f} MB)")
    print("============================================================")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
