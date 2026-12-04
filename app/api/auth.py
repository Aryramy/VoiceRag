import os
import time
import json
import hmac
import hashlib
import base64
import logging
from typing import Optional, Dict, Any
from fastapi import APIRouter, Request, Response, HTTPException, status, Depends
from pydantic import BaseModel
from app.config import settings

logger = logging.getLogger("auth_api")
router = APIRouter(prefix="/api/auth", tags=["auth"])

COOKIE_NAME = "admin_session"
COOKIE_MAX_AGE = 86400 * 7  # 7 days


def _get_secret() -> bytes:
    secret = settings.ADMIN_SESSION_SECRET or "voicerag_secret_admin_session_key_2026"
    return secret.encode("utf-8")


def create_session_token(role: str = "admin") -> str:
    payload = {
        "role": role,
        "iat": int(time.time()),
        "exp": int(time.time() + COOKIE_MAX_AGE),
    }
    raw_payload = base64.urlsafe_b64encode(json.dumps(payload).encode("utf-8")).decode("utf-8")
    sig = hmac.new(_get_secret(), raw_payload.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{raw_payload}.{sig}"


def verify_session_token(token: Optional[str]) -> bool:
    if not token or "." not in token:
        return False
    try:
        raw_payload, sig = token.split(".", 1)
        expected_sig = hmac.new(_get_secret(), raw_payload.encode("utf-8"), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return False
        payload_bytes = base64.urlsafe_b64decode(raw_payload.encode("utf-8"))
        payload = json.loads(payload_bytes.decode("utf-8"))
        if payload.get("exp", 0) < time.time():
            return False
        return payload.get("role") == "admin"
    except Exception as e:
        logger.debug(f"Session token verification error: {e}")
        return False


def require_admin(request: Request) -> Dict[str, Any]:
    """FastAPI dependency that enforces admin authentication.
    Checks HttpOnly cookie 'admin_session' or Authorization header.
    Returns 401 if unauthenticated.
    """
    token = request.cookies.get(COOKIE_NAME)
    if token and verify_session_token(token):
        return {"role": "admin", "method": "cookie"}

    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        bearer_val = auth_header[7:].strip()
        if verify_session_token(bearer_val):
            return {"role": "admin", "method": "bearer_token"}
        if bearer_val == settings.ADMIN_PASSWORD:
            return {"role": "admin", "method": "bearer_password"}

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Admin authentication required",
        headers={"WWW-Authenticate": "Bearer"},
    )


class LoginRequest(BaseModel):
    password: str


@router.post("/login")
async def login(req: LoginRequest, response: Response):
    admin_pw = settings.ADMIN_PASSWORD or "admin123"
    if not hmac.compare_digest(req.password, admin_pw):
        logger.warning("[Auth] Failed login attempt with incorrect password")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid admin credentials",
        )

    token = create_session_token("admin")
    response.set_cookie(
        key=COOKIE_NAME,
        value=token,
        max_age=COOKIE_MAX_AGE,
        httponly=True,
        samesite="lax",
        secure=False,  # Set to True in production with HTTPS
        path="/",
    )
    logger.info("[Auth] Admin login successful; admin_session cookie issued")
    return {"status": "ok", "authenticated": True, "token": token}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(key=COOKIE_NAME, path="/")
    logger.info("[Auth] Admin logout; admin_session cookie cleared")
    return {"status": "ok", "authenticated": False}


@router.get("/me")
async def check_auth(request: Request):
    token = request.cookies.get(COOKIE_NAME)
    is_authed = verify_session_token(token)
    if not is_authed:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.startswith("Bearer "):
            bearer_val = auth_header[7:].strip()
            is_authed = verify_session_token(bearer_val) or bearer_val == settings.ADMIN_PASSWORD
    return {"authenticated": is_authed}
