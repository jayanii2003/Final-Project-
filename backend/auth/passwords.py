"""
Password hashing built on the standard library, with legacy-hash migration.

The original implementation used ``passlib``'s ``sha256_crypt``. This module
makes PBKDF2-HMAC-SHA256 via ``hashlib`` the primary scheme because it is:

  * stdlib-only — no third-party dependency in the authentication path;
  * a FIPS-approved KDF and an OWASP-recommended password hash;
  * tunable — the iteration count is embedded in every hash, so it can be raised
    over time and existing users upgrade transparently on their next login.

Stored format (``$``-delimited, self-describing)::

    pbkdf2_sha256$<iterations>$<b64 salt>$<b64 derived key>

Verification is constant-time via :func:`hmac.compare_digest`.

**Legacy hashes.** Databases created by the original code contain
``sha256_crypt`` digests (``$5$rounds=535000$...``). Those users must still be
able to sign in, so :func:`verify_password` falls back to passlib for any hash
that is not in the native format, and :func:`needs_rehash` reports it as
outdated — so the login path silently re-hashes it to PBKDF2 on first successful
authentication. passlib is therefore an *optional* dependency needed only until
the last legacy hash has been migrated; if it is absent, native hashes keep
working and legacy ones are refused rather than crashing.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import logging
import os
import secrets
from typing import Tuple

logger = logging.getLogger(__name__)

ALGORITHM = "pbkdf2_sha256"
# OWASP's 2023+ guidance for PBKDF2-HMAC-SHA256.
DEFAULT_ITERATIONS = 600_000
SALT_BYTES = 16
KEY_BYTES = 32


def _b64e(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def hash_password(password: str, *, iterations: int = DEFAULT_ITERATIONS) -> str:
    """Hash a plaintext password into the storable ``$``-delimited format."""
    if not isinstance(password, str) or not password:
        raise ValueError("password must be a non-empty string")
    salt = os.urandom(SALT_BYTES)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations, KEY_BYTES)
    return f"{ALGORITHM}${iterations}${_b64e(salt)}${_b64e(dk)}"


def _parse(stored: str) -> Tuple[str, int, bytes, bytes]:
    algorithm, iter_text, salt_b64, key_b64 = stored.split("$", 3)
    return algorithm, int(iter_text), _b64d(salt_b64), _b64d(key_b64)


def is_native_hash(stored: str) -> bool:
    """True when a hash uses this module's own scheme."""
    return bool(stored) and stored.startswith(f"{ALGORITHM}$")


def _verify_legacy(password: str, stored: str) -> bool:
    """Verify a hash produced by the original passlib-based implementation.

    Supports the ``sha256_crypt`` digests (``$5$...``) found in databases created
    before the switch to PBKDF2, plus the other common passlib schemes in case a
    deployment used one. Returns ``False`` if passlib is unavailable — refusing a
    legacy login is the correct failure mode; crashing the endpoint is not.
    """
    try:
        from passlib.context import CryptContext  # noqa: PLC0415
    except ImportError:
        logger.warning(
            "A legacy password hash was encountered but passlib is not installed, "
            "so it cannot be verified. Install passlib to migrate these accounts, "
            "or reset the affected passwords."
        )
        return False

    try:
        context = CryptContext(
            schemes=["sha256_crypt", "sha512_crypt", "bcrypt", "pbkdf2_sha256"],
            deprecated="auto",
        )
        return bool(context.verify(password, stored))
    except Exception:  # noqa: BLE001 - unknown scheme or corrupt digest
        return False


def verify_password(password: str, stored: str) -> bool:
    """Constant-time verification of a password against a stored hash.

    Tries the native PBKDF2 scheme first, then falls back to legacy schemes so
    accounts created by the original implementation can still sign in (and be
    transparently upgraded — see :func:`needs_rehash`).

    Returns ``False`` — never raises — for empty, malformed, or unknown-scheme
    hashes, so a corrupt row cannot turn into a 500 on the login path.
    """
    if not password or not stored:
        return False

    if not is_native_hash(stored):
        return _verify_legacy(password, stored)

    try:
        algorithm, iterations, salt, expected = _parse(stored)
    except (ValueError, TypeError, base64.binascii.Error):  # type: ignore[attr-defined]
        return False
    if algorithm != ALGORITHM:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations, len(expected)
    )
    return hmac.compare_digest(candidate, expected)


def needs_rehash(stored: str, *, iterations: int = DEFAULT_ITERATIONS) -> bool:
    """True when a valid hash uses outdated parameters and should be upgraded.

    Call after a successful :func:`verify_password` to transparently migrate a
    user — both onto the current work factor and off any legacy scheme. A legacy
    ``sha256_crypt`` hash always reports ``True``, which is what makes the
    migration automatic: one successful login per account is enough.
    """
    if not stored:
        return True
    if not is_native_hash(stored):
        return True
    try:
        algorithm, stored_iterations, _salt, key = _parse(stored)
    except (ValueError, TypeError, base64.binascii.Error):  # type: ignore[attr-defined]
        return True
    return (
        algorithm != ALGORITHM
        or stored_iterations < iterations
        or len(key) != KEY_BYTES
    )


def generate_password(length: int = 16) -> str:
    """Generate a cryptographically random password (admin-initiated resets)."""
    alphabet = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789!@#$%^&*"
    return "".join(secrets.choice(alphabet) for _ in range(length))
