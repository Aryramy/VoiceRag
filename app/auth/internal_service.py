"""Internal service-to-service authentication between FastAPI and LiveKit worker."""

import hashlib
import hmac
from fastapi import HTTPException, Request, status
from app.config import settings

INTERNAL_SERVICE_HEADER = "X-Internal-Service-Token"


def get_internal_service_token() -> str:
    """Derive a deterministic HMAC-SHA256 internal token from JWT_SECRET."""
    secret = (settings.JWT_SECRET or "").strip()
    if not secret:
        raise RuntimeError("JWT_SECRET must be set for internal service authentication.")
    return hmac.new(
        secret.encode("utf-8"),
        b"voicerag-internal-service-v1",
        hashlib.sha256,
    ).hexdigest()


def require_internal_service(request: Request) -> None:
    """Reject internal-search / internal-route calls lacking a valid service token."""
    provided = (request.headers.get(INTERNAL_SERVICE_HEADER) or "").strip()
    expected = get_internal_service_token()
    if not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal service credentials.",
        )
