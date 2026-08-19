"""
Encryption-at-rest for behavioural and biometric data.

The non-functional requirement is that *all* stored behavioural/biometric data
is encrypted. Rather than relying on every call site to remember, this module
provides SQLAlchemy ``TypeDecorator`` column types — ``EncryptedText`` and
``EncryptedJSON`` — so encryption happens transparently in the ORM layer. A
column declared as ``EncryptedJSON`` physically cannot hold plaintext.

Scheme
------
AES-256-GCM (AEAD) with a random 96-bit nonce per value:

    token = "aeg1." + base64url(nonce ‖ ciphertext ‖ tag)

GCM authenticates as well as encrypts, so tampering with a stored biometric
blob is detected on read rather than silently decoding to garbage.

Key management
--------------
The data-encryption key comes from ``BIOMETRIC_ENCRYPTION_KEY`` (32 raw bytes,
urlsafe-base64 encoded). When it is absent — developer machines, CI — a key is
derived from the JWT secret via HKDF-SHA256 with a fixed info string, and a
warning is logged. In production a missing key is a hard failure: we refuse to
start rather than silently persist recoverable-by-anyone biometrics.
"""

from __future__ import annotations

import base64
import json
import logging
import os
from typing import Any, Optional

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from core.config import settings

logger = logging.getLogger(__name__)

_TOKEN_PREFIX = "aeg1."
_NONCE_BYTES = 12


class EncryptionUnavailable(RuntimeError):
    """Raised when encryption is required but no usable key/backend exists."""


# ── Key derivation ───────────────────────────────────────────────────────────

def _derive_key_from_secret(secret: str) -> bytes:
    """HKDF-SHA256 expand of a low-entropy secret into a 32-byte AES key."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=b"aeg-biometric-salt-v1",
        info=b"adaptive-exam-generator/biometric-dek/v1",
    )
    return hkdf.derive(secret.encode("utf-8"))


def _load_key() -> bytes:
    """Resolve the 32-byte data-encryption key."""
    raw = settings.BIOMETRIC_ENCRYPTION_KEY.strip()
    if raw:
        try:
            key = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
        except Exception as exc:  # noqa: BLE001 - surface config errors clearly
            raise EncryptionUnavailable(
                "BIOMETRIC_ENCRYPTION_KEY is not valid urlsafe-base64"
            ) from exc
        if len(key) != 32:
            raise EncryptionUnavailable(
                f"BIOMETRIC_ENCRYPTION_KEY must decode to 32 bytes, got {len(key)}"
            )
        return key

    if settings.is_production:
        raise EncryptionUnavailable(
            "BIOMETRIC_ENCRYPTION_KEY must be set in production. Generate one with: "
            'python -c "import base64,os;print(base64.urlsafe_b64encode(os.urandom(32)).decode())"'
        )

    secret = settings.JWT_SECRET_KEY or "aeg-development-only-secret"
    logger.warning(
        "BIOMETRIC_ENCRYPTION_KEY is not set — deriving a development key from the "
        "JWT secret. Set an explicit key before deploying."
    )
    return _derive_key_from_secret(secret)


class BiometricCipher:
    """AES-256-GCM cipher for biometric/behavioural payloads.

    Instantiated lazily so that importing this module never fails on a machine
    where ``cryptography`` has not been installed yet.
    """

    def __init__(self) -> None:
        self._aesgcm: Any = None
        self._loaded = False

    def _ensure(self) -> Any:
        if self._loaded:
            if self._aesgcm is None:
                raise EncryptionUnavailable("Encryption backend is unavailable")
            return self._aesgcm
        self._loaded = True
        try:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        except ImportError as exc:  # pragma: no cover - dependency guard
            raise EncryptionUnavailable(
                "The 'cryptography' package is required to store biometric data. "
                "Install it with: pip install cryptography"
            ) from exc
        self._aesgcm = AESGCM(_load_key())
        return self._aesgcm

    # ── Public API ───────────────────────────────────────────────────────────

    def encrypt(self, plaintext: str, *, aad: Optional[bytes] = None) -> str:
        """Encrypt a UTF-8 string into a self-describing token."""
        aesgcm = self._ensure()
        nonce = os.urandom(_NONCE_BYTES)
        ct = aesgcm.encrypt(nonce, plaintext.encode("utf-8"), aad)
        return _TOKEN_PREFIX + base64.urlsafe_b64encode(nonce + ct).decode("ascii")

    def decrypt(self, token: str, *, aad: Optional[bytes] = None) -> str:
        """Decrypt a token produced by :meth:`encrypt`.

        Values written before encryption was introduced are returned as-is so a
        pre-existing database stays readable; they are re-encrypted on next write.
        """
        if not token.startswith(_TOKEN_PREFIX):
            return token  # legacy plaintext row
        aesgcm = self._ensure()
        blob = base64.urlsafe_b64decode(token[len(_TOKEN_PREFIX):])
        nonce, ct = blob[:_NONCE_BYTES], blob[_NONCE_BYTES:]
        return aesgcm.decrypt(nonce, ct, aad).decode("utf-8")

    def is_token(self, value: str) -> bool:
        return isinstance(value, str) and value.startswith(_TOKEN_PREFIX)


cipher = BiometricCipher()


# ── SQLAlchemy column types ──────────────────────────────────────────────────

class EncryptedText(TypeDecorator):
    """A ``Text`` column whose contents are AES-GCM encrypted at rest."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Optional[str], dialect) -> Optional[str]:
        if value is None:
            return None
        return cipher.encrypt(value)

    def process_result_value(self, value: Optional[str], dialect) -> Optional[str]:
        if value is None:
            return None
        try:
            return cipher.decrypt(value)
        except Exception:  # noqa: BLE001
            # A tampered or key-rotated row must not take down the whole query.
            logger.error("Failed to decrypt an encrypted column; returning None")
            return None


class EncryptedJSON(TypeDecorator):
    """A JSON-serialisable value stored AES-GCM encrypted.

    Use for keystroke vectors, TypingDNA patterns, and any other raw behavioural
    telemetry. Reads return the decoded Python object.
    """

    impl = Text
    cache_ok = True

    def process_bind_param(self, value: Any, dialect) -> Optional[str]:
        if value is None:
            return None
        return cipher.encrypt(json.dumps(value, separators=(",", ":"), default=str))

    def process_result_value(self, value: Optional[str], dialect) -> Any:
        if value is None:
            return None
        try:
            decrypted = cipher.decrypt(value)
        except Exception:  # noqa: BLE001
            logger.error("Failed to decrypt an encrypted JSON column; returning None")
            return None
        if decrypted is None:
            return None
        try:
            return json.loads(decrypted)
        except (json.JSONDecodeError, TypeError):
            return None


# ── Convenience helpers ──────────────────────────────────────────────────────

def encrypt_json(value: Any) -> Optional[str]:
    """Encrypt a Python object for manual (non-ORM) storage."""
    if value is None:
        return None
    return cipher.encrypt(json.dumps(value, separators=(",", ":"), default=str))


def decrypt_json(token: Optional[str]) -> Any:
    """Inverse of :func:`encrypt_json`, tolerant of legacy plaintext JSON."""
    if not token:
        return None
    try:
        raw = cipher.decrypt(token)
    except Exception:  # noqa: BLE001
        return None
    try:
        return json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None


def encryption_status() -> dict:
    """Report whether encryption is live — surfaced on the admin dashboard."""
    try:
        cipher._ensure()  # noqa: SLF001 - internal probe by design
        available = True
        detail = "AES-256-GCM active"
    except EncryptionUnavailable as exc:
        available = False
        detail = str(exc)
    return {
        "available": available,
        "algorithm": "AES-256-GCM",
        "explicitKey": bool(settings.BIOMETRIC_ENCRYPTION_KEY.strip()),
        "retentionDays": settings.BIOMETRIC_RETENTION_DAYS,
        "detail": detail,
    }
