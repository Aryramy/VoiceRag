"""Append-only authentication & authorization audit logger."""

import re
from typing import Optional
from sqlalchemy.orm import Session
from app.auth.models import AuthAuditLog

_SECRET_PATTERNS = [
    re.compile(r"AIza[0-9A-Za-z\-_]{16,}"),
    re.compile(r"AQ\.[0-9A-Za-z\-_]{16,}"),
    re.compile(r"sk-[0-9A-Za-z\-_]{12,}"),
    re.compile(r"\$argon2id\$[^\s]+"),
    re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-_\.=]{12,}"),
    re.compile(r"(?i)((?:password|secret|token|api_key)\s*[=:]\s*)[^\s,;]+"),
]


def sanitize_audit_details(details: str) -> str:
    """Redact accidental secret/token patterns before persisting audit entries."""
    cleaned = str(details or "")
    for idx, rx in enumerate(_SECRET_PATTERNS):
        if idx >= 4:
            cleaned = rx.sub(r"\1[REDACTED]", cleaned)
        else:
            cleaned = rx.sub("[REDACTED]", cleaned)
    return cleaned


def record_audit_event(
    db: Session,
    *,
    actor_email: str,
    action: str,
    target: str = "",
    details: str = "",
    request_id: Optional[str] = None,
) -> AuthAuditLog:
    """Append a new immutable audit event to the current database session."""
    entry = AuthAuditLog(
        actor_email=(actor_email or "system").strip().lower(),
        action=action.strip().upper(),
        target=(target or "").strip()[:320],
        details=sanitize_audit_details(details),
        request_id=request_id,
    )
    db.add(entry)
    return entry
