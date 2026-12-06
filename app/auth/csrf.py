"""Synchronizer-token CSRF protection and Origin validation for cookie-authenticated endpoints."""

import hashlib
import hmac
import secrets
from typing import Optional
from fastapi import HTTPException, Request, Response, status
from app.config import settings

CSRF_COOKIE_NAME = "voicerag_csrf"
CSRF_HEADER_NAME = "X-CSRF-Token"
STATE_CHANGING_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def _csrf_hmac_key() -> bytes:
    secret = (settings.JWT_SECRET or "").strip()
    if not secret:
        raise RuntimeError("JWT_SECRET must be set to sign CSRF tokens.")
    return hashlib.sha256(f"voicerag-csrf:{secret}".encode("utf-8")).digest()


def generate_csrf_token(jti: str) -> str:
    """Create an HMAC-signed CSRF token bound to the current session jti."""
    nonce = secrets.token_hex(16)
    msg = f"{jti}:{nonce}".encode("utf-8")
    sig = hmac.new(_csrf_hmac_key(), msg, hashlib.sha256).hexdigest()
    return f"{nonce}.{sig}"


def verify_csrf_token_signature(token: str, jti: str) -> bool:
    if not token or "." not in token or not jti:
        return False
    nonce, sig = token.split(".", 1)
    if not nonce or not sig:
        return False
    expected = hmac.new(_csrf_hmac_key(), f"{jti}:{nonce}".encode("utf-8"), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def set_csrf_cookie(response: Response, csrf_token: str) -> None:
    max_age = settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60
    response.set_cookie(
        key=CSRF_COOKIE_NAME,
        value=csrf_token,
        max_age=max_age,
        httponly=False,  # Readable by same-origin frontend JS to populate X-CSRF-Token header
        samesite="lax",
        secure=settings.COOKIE_SECURE,
        path="/",
    )


def clear_csrf_cookie(response: Response) -> None:
    response.delete_cookie(key=CSRF_COOKIE_NAME, path="/")


def validate_origin_header(request: Request) -> None:
    """Validate Origin (or Referer host if Origin omitted) when present against ALLOWED_ORIGINS."""
    allowed = {o.rstrip("/").lower() for o in settings.allowed_origins_list}
    origin = request.headers.get("origin")
    if origin:
        if origin.rstrip("/").lower() not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin request rejected.",
            )
        return

    referer = request.headers.get("referer")
    if referer and allowed:
        from urllib.parse import urlparse
        parsed = urlparse(referer)
        if parsed.scheme and parsed.netloc:
            ref_origin = f"{parsed.scheme}://{parsed.netloc}".lower()
            if ref_origin not in allowed:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Cross-origin referer rejected.",
                )


def enforce_csrf(request: Request, session_jti: Optional[str]) -> None:
    """Enforce synchronizer-token CSRF validation for cookie-authenticated state-changing requests."""
    if not settings.CSRF_PROTECTION_ENABLED:
        return
    if request.method.upper() not in STATE_CHANGING_METHODS:
        return

    validate_origin_header(request)

    cookie_token = request.cookies.get(CSRF_COOKIE_NAME)
    header_token = request.headers.get(CSRF_HEADER_NAME)
    if not cookie_token or not header_token:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Missing CSRF token.",
        )
    if not hmac.compare_digest(cookie_token, header_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="CSRF token mismatch.",
        )
    if session_jti and not verify_csrf_token_signature(header_token, session_jti):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid CSRF token signature.",
        )
