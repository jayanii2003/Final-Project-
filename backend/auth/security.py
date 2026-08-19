"""
Token issuing/validation and role-based access control.

Two token classes are issued:

``access``
    Full-privilege session token. Only ever minted once *every* required
    authentication factor has succeeded.

``mfa_pending``
    Short-lived token returned after the password factor succeeds but before
    the TypingDNA biometric factor does. It carries ``typ="mfa_pending"`` and is
    rejected by :func:`decode_access_token`, so it cannot reach any protected
    resource — it is only accepted by the biometric-verification endpoint.

Splitting the two is what makes the MFA airtight: there is no window in which a
password alone yields a usable session.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

import jwt

from core.config import settings
# Re-exported so existing call sites (`from auth.security import get_password_hash`)
# keep working after the passlib removal.
from auth.passwords import (  # noqa: F401
    hash_password,
    needs_rehash,
    verify_password,
)

ALGORITHM = settings.JWT_ALGORITHM
ACCESS_TOKEN_EXPIRE_MINUTES = settings.ACCESS_TOKEN_EXPIRE_MINUTES

TOKEN_TYPE_ACCESS = "access"
TOKEN_TYPE_MFA_PENDING = "mfa_pending"


class _SecretResolver:
    """Resolve the JWT signing secret, refusing weak defaults in production."""

    _DEV_FALLBACK = "aeg-development-only-signing-key-change-me"
    _cached: Optional[str] = None

    @classmethod
    def get(cls) -> str:
        if cls._cached is not None:
            return cls._cached
        secret = (settings.JWT_SECRET_KEY or "").strip()
        insecure = {"", "your_secret_key", "changeme", "secret"}
        if secret.lower() in insecure:
            if settings.is_production:
                raise RuntimeError(
                    "JWT_SECRET_KEY must be set to a strong random value in production."
                )
            secret = cls._DEV_FALLBACK
        cls._cached = secret
        return secret


def get_password_hash(password: str) -> str:
    """Hash a password. Kept as a named alias for backwards compatibility."""
    return hash_password(password)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(
    data: dict,
    expires_delta: Optional[timedelta] = None,
    *,
    token_type: str = TOKEN_TYPE_ACCESS,
) -> str:
    """Mint a signed JWT.

    ``jti`` and ``iat`` are always included so tokens can be individually
    revoked and audited.
    """
    to_encode = dict(data)
    if expires_delta is None:
        minutes = (
            settings.MFA_TOKEN_EXPIRE_MINUTES
            if token_type == TOKEN_TYPE_MFA_PENDING
            else ACCESS_TOKEN_EXPIRE_MINUTES
        )
        expires_delta = timedelta(minutes=minutes)
    issued = _now()
    to_encode.update(
        {
            "exp": issued + expires_delta,
            "iat": issued,
            "jti": uuid.uuid4().hex,
            "typ": token_type,
        }
    )
    return jwt.encode(to_encode, _SecretResolver.get(), algorithm=ALGORITHM)


def create_mfa_pending_token(data: dict) -> str:
    """Mint the short-lived token used between the password and biometric factors."""
    return create_access_token(data, token_type=TOKEN_TYPE_MFA_PENDING)


def _decode(token: str, *, expected_type: Optional[str]) -> Optional[dict]:
    if not token or not isinstance(token, str):
        return None
    try:
        payload = jwt.decode(
            token,
            _SecretResolver.get(),
            algorithms=[ALGORITHM],
            options={"require": ["exp", "iat", "sub"]},
        )
    except jwt.PyJWTError:
        return None
    if expected_type is not None and payload.get("typ") != expected_type:
        return None
    return payload


def decode_access_token(token: str) -> Optional[dict]:
    """Decode a *full-privilege* token.

    Returns ``None`` for expired, tampered, malformed, or ``mfa_pending``
    tokens. This is the single chokepoint every protected route goes through,
    which is why the demo/offline token fallbacks were removed: an unverifiable
    token is now always a rejection.
    """
    return _decode(token, expected_type=TOKEN_TYPE_ACCESS)


def decode_mfa_pending_token(token: str) -> Optional[dict]:
    """Decode a token that is only valid for completing the biometric factor."""
    return _decode(token, expected_type=TOKEN_TYPE_MFA_PENDING)


# ── Role-based access control ────────────────────────────────────────────────

ROLE_STUDENT = "Student"
ROLE_LECTURER = "Lecturer"
ROLE_ADMIN = "Admin"
ALL_ROLES = (ROLE_STUDENT, ROLE_LECTURER, ROLE_ADMIN)

# Admins inherit every lecturer capability; lecturers inherit student read paths.
_ROLE_RANK = {ROLE_STUDENT: 1, ROLE_LECTURER: 2, ROLE_ADMIN: 3}


def normalise_role(role: Optional[str]) -> str:
    """Map free-form role text onto a canonical role name."""
    if not role:
        return ""
    cleaned = role.strip().lower()
    for canonical in ALL_ROLES:
        if canonical.lower() == cleaned:
            return canonical
    if cleaned in {"instructor", "teacher", "staff"}:
        return ROLE_LECTURER
    if cleaned in {"administrator", "sysadmin"}:
        return ROLE_ADMIN
    if cleaned in {"learner", "pupil"}:
        return ROLE_STUDENT
    return role.strip().capitalize()


def role_satisfies(actual: str, required: str) -> bool:
    """True when ``actual`` meets or exceeds the ``required`` role."""
    return _ROLE_RANK.get(normalise_role(actual), 0) >= _ROLE_RANK.get(
        normalise_role(required), 99
    )


def role_in(actual: str, allowed: Iterable[str]) -> bool:
    """True when ``actual`` is one of ``allowed`` (no hierarchy applied)."""
    canonical = normalise_role(actual)
    return any(canonical == normalise_role(item) for item in allowed)


# ── Cookie naming ────────────────────────────────────────────────────────────

COOKIE_BY_ROLE = {
    ROLE_STUDENT: "auth_token",
    ROLE_LECTURER: "lecturer_token",
    ROLE_ADMIN: "admin_token",
}
ALL_COOKIE_NAMES = tuple(COOKIE_BY_ROLE.values())


def cookie_name_for_role(role: str) -> str:
    return COOKIE_BY_ROLE.get(normalise_role(role), "auth_token")
