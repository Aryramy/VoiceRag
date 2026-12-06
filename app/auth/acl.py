"""Authorization visibility helpers, ACL cache-versioning, and fail-closed role scoping."""

import hashlib
import threading
from datetime import datetime, timezone
from typing import Dict, Optional, Tuple
from app.auth.database import auth_db_session
from app.auth.models import AuthAclState

VALID_VISIBILITIES = ("public", "admin_only")
ALL_VISIBILITIES = ("public", "admin_only", "quarantined")

_cache_lock = threading.Lock()
_RAG_RETRIEVAL_CACHE: Dict[str, Tuple[int, object]] = {}


def normalize_visibility(raw: Optional[str]) -> str:
    val = (raw or "").strip().lower()
    if val in VALID_VISIBILITIES:
        return val
    raise ValueError("visibility must be 'public' or 'admin_only'.")


def allowed_visibilities_for_role(role: Optional[str]) -> Tuple[str, ...]:
    """Return allowed document visibilities for the verified DB role (fail-closed)."""
    if (role or "").strip().lower() == "admin":
        return ("public", "admin_only")
    return ("public",)


def get_kb_acl_version() -> int:
    """Read current monotonic KB ACL version from voicerag_auth.db (defaults to 1)."""
    try:
        with auth_db_session() as db:
            row = db.get(AuthAclState, "kb_acl_version")
            if row is None:
                return 1
            return int(row.version)
    except Exception:
        return 1


def bump_kb_acl_version() -> int:
    """Atomically increment kb_acl_version and invalidate all cached retrieval entries."""
    with _cache_lock:
        _RAG_RETRIEVAL_CACHE.clear()
    try:
        with auth_db_session() as db:
            row = db.get(AuthAclState, "kb_acl_version")
            now = datetime.now(timezone.utc)
            if row is None:
                row = AuthAclState(key="kb_acl_version", version=2, updated_at=now)
                db.add(row)
            else:
                row.version = int(row.version) + 1
                row.updated_at = now
            db.commit()
            return int(row.version)
    except Exception:
        return 1


def build_auth_scoped_cache_key(
    *,
    user_role: str,
    query: str,
    acl_version: Optional[int] = None,
    extra: str = "",
) -> str:
    """Build an authorization-isolated cache key scoped by role, allowed visibilities, and acl_version."""
    eff_role = "admin" if (user_role or "").strip().lower() == "admin" else "user"
    vis_scope = ",".join(allowed_visibilities_for_role(eff_role))
    ver = acl_version if acl_version is not None else get_kb_acl_version()
    raw = f"role={eff_role}|vis={vis_scope}|acl={ver}|q={query.strip().lower()}|{extra}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def get_cached_rag_result(cache_key: str) -> Optional[object]:
    ver = get_kb_acl_version()
    with _cache_lock:
        entry = _RAG_RETRIEVAL_CACHE.get(cache_key)
        if entry is None:
            return None
        cached_ver, payload = entry
        if cached_ver != ver:
            _RAG_RETRIEVAL_CACHE.pop(cache_key, None)
            return None
        return payload


def set_cached_rag_result(cache_key: str, payload: object) -> None:
    ver = get_kb_acl_version()
    with _cache_lock:
        if len(_RAG_RETRIEVAL_CACHE) > 256:
            _RAG_RETRIEVAL_CACHE.clear()
        _RAG_RETRIEVAL_CACHE[cache_key] = (ver, payload)
