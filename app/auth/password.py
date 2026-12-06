"""Genuine Argon2id password hashing, verification, and password policy validation."""

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

password_hasher = PasswordHasher(
    time_cost=2,
    memory_cost=19456,
    parallelism=1,
    type=Type.ID,
)

_COMMON_WEAK_PASSWORDS = {
    "password",
    "password123",
    "12345678",
    "123456789",
    "qwerty123",
    "changeme",
    "letmein",
    "welcome1",
    "<unique_strong_random_password>",
}


class PasswordPolicyError(ValueError):
    """Raised when a password fails security policy checks."""


def hash_password(password: str) -> str:
    """Hash a plaintext password using Argon2id with a unique cryptographic salt."""
    if not isinstance(password, str) or not password or not password.strip():
        raise PasswordPolicyError("Password must not be empty.")
    if len(password) > 256:
        raise PasswordPolicyError("Password exceeds maximum allowed length (256 characters).")
    return password_hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id PHC string."""
    if not password or not password_hash or not password_hash.startswith("$argon2id$"):
        return False
    try:
        return bool(password_hasher.verify(password_hash, password))
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def check_needs_rehash(password_hash: str) -> bool:
    """Return True if an existing hash should be upgraded to current Argon2id parameters."""
    if not password_hash or not password_hash.startswith("$argon2id$"):
        return True
    try:
        return bool(password_hasher.check_needs_rehash(password_hash))
    except InvalidHashError:
        return True


def is_weak_password(password: str) -> bool:
    lowered = (password or "").strip().lower()
    return lowered in _COMMON_WEAK_PASSWORDS or lowered == "admin123"


def validate_password_policy(
    password: str,
    *,
    is_production: bool = False,
    is_bootstrap: bool = False,
) -> None:
    """Enforce reasonable password strength without overly brittle rules."""
    if not isinstance(password, str) or not password or not password.strip():
        raise PasswordPolicyError("Password must not be empty.")
    if len(password) > 256:
        raise PasswordPolicyError("Password must be 256 characters or fewer.")

    min_len = 12 if (is_production and is_bootstrap) else 8
    if len(password) < min_len:
        raise PasswordPolicyError(f"Password must be at least {min_len} characters long.")

    lowered = password.strip().lower()
    if lowered in _COMMON_WEAK_PASSWORDS:
        raise PasswordPolicyError("Password is too common or uses a placeholder value.")

    if is_production and lowered == "admin123":
        raise PasswordPolicyError("Insecure default bootstrap password is forbidden in production.")

    classes = sum([
        any(c.islower() for c in password),
        any(c.isupper() for c in password),
        any(c.isdigit() for c in password),
        any(not c.isalnum() for c in password),
    ])
    required_classes = 3 if (is_production and is_bootstrap) else 2
    if classes < required_classes:
        raise PasswordPolicyError(
            f"Password must include at least {required_classes} character types (uppercase, lowercase, numbers, or symbols)."
        )
