"""HS256 JWT creation and pinned verification for VoiceRAG access sessions."""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Tuple
import jwt
from jwt import InvalidTokenError
from app.config import settings

JWT_ALGORITHM = "HS256"
JWT_ISSUER = "voicerag-api"
JWT_AUDIENCE = "voicerag-client"
REQUIRED_JWT_CLAIMS = ("sub", "jti", "role", "token_version", "iss", "aud", "iat", "nbf", "exp")


class JWTValidationError(Exception):
    """Raised when a JWT fails signature, algorithm, claim, or expiry checks."""


def _get_jwt_secret() -> str:
    secret = (settings.JWT_SECRET or "").strip()
    if not secret or len(secret) < 32:
        raise RuntimeError("JWT_SECRET is missing or shorter than 32 characters.")
    return secret


def create_access_token(
    *,
    user_id: str,
    role: str,
    token_version: int,
    jti: str | None = None,
    expires_minutes: int | None = None,
) -> Tuple[str, str, datetime]:
    """Mint a signed HS256 JWT with unique jti and strict claims. Returns (jwt_str, jti, expires_at)."""
    now = datetime.now(timezone.utc)
    ttl_minutes = expires_minutes if expires_minutes is not None else settings.ACCESS_TOKEN_EXPIRE_MINUTES
    expires_at = now + timedelta(minutes=ttl_minutes)
    token_jti = jti or str(uuid.uuid4())

    payload: Dict[str, Any] = {
        "sub": str(user_id),
        "jti": token_jti,
        "role": role,
        "token_version": int(token_version),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE,
        "iat": int(now.timestamp()),
        "nbf": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    encoded = jwt.encode(payload, _get_jwt_secret(), algorithm=JWT_ALGORITHM)
    return encoded, token_jti, expires_at


def decode_access_token(token: str) -> Dict[str, Any]:
    """Verify HS256 signature with pinned algorithm, issuer, audience, and required claims."""
    if not token or not isinstance(token, str):
        raise JWTValidationError("Missing access token.")
    try:
        header = jwt.get_unverified_header(token)
    except InvalidTokenError as exc:
        raise JWTValidationError("Malformed JWT header.") from exc

    if header.get("alg") != JWT_ALGORITHM:
        raise JWTValidationError("Unexpected JWT signing algorithm.")

    try:
        claims = jwt.decode(
            token,
            _get_jwt_secret(),
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={
                "require": list(REQUIRED_JWT_CLAIMS),
                "verify_signature": True,
                "verify_exp": True,
                "verify_nbf": True,
                "verify_iat": True,
                "verify_iss": True,
                "verify_aud": True,
            },
        )
    except InvalidTokenError as exc:
        raise JWTValidationError(f"Invalid or expired JWT: {exc}") from exc

    if not isinstance(claims.get("sub"), str) or not claims["sub"]:
        raise JWTValidationError("Missing subject claim.")
    if not isinstance(claims.get("jti"), str) or not claims["jti"]:
        raise JWTValidationError("Missing jti claim.")
    if not isinstance(claims.get("token_version"), int):
        raise JWTValidationError("Invalid token_version claim.")
    if claims.get("role") not in ("user", "admin"):
        raise JWTValidationError("Invalid role claim.")

    return claims
