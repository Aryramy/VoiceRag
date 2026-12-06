"""Auth API module re-exporting production RBAC router and dependencies."""

from app.auth.dependencies import AuthenticatedUser, get_current_user, require_admin
from app.auth.router import router

__all__ = [
    "AuthenticatedUser",
    "get_current_user",
    "require_admin",
    "router",
]
