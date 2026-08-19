"""
Firebase Authentication integration.

Firebase is the identity provider: the browser completes sign-in with the
Firebase client SDK and sends the resulting ID token here. This module verifies
that token with the Firebase Admin SDK — checking signature, issuer, audience
and expiry against Google's rotating public keys — and maps it onto a local
``UserDB`` row.

Local JWT auth is kept alongside it rather than replaced, for two reasons: the
project must run without Firebase credentials (dev, CI, offline demos), and a
sole dependence on an external IdP would make the whole platform unavailable
whenever that IdP is. When ``FIREBASE_PROJECT_ID`` and credentials are absent,
:func:`is_available` returns ``False`` and the Firebase routes report themselves
as unconfigured instead of failing opaquely.

Provisioning
------------
A verified token for an unknown email creates a local user (just-in-time
provisioning) with the requested role — except ``Admin``, which is never
self-assignable: a Firebase user asking for admin is provisioned as a Lecturer
in ``Pending`` status and must be promoted by an existing admin.
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from auth.security import ROLE_ADMIN, ROLE_LECTURER, ROLE_STUDENT, normalise_role
from core.config import settings
from models.domain import UserDB, timestamp_str

logger = logging.getLogger(__name__)

_init_lock = threading.Lock()
_app: Any = None
_init_error: Optional[str] = None


class FirebaseUnavailable(RuntimeError):
    """Raised when Firebase is required but not configured."""


def is_available() -> bool:
    """True when Firebase credentials are configured."""
    return settings.firebase_enabled


def _credentials():
    """Build a Firebase credential from a path or inline JSON."""
    from firebase_admin import credentials  # noqa: PLC0415

    inline = settings.FIREBASE_CREDENTIALS_JSON.strip()
    if inline:
        try:
            return credentials.Certificate(json.loads(inline))
        except (json.JSONDecodeError, ValueError) as exc:
            raise FirebaseUnavailable(
                f"FIREBASE_CREDENTIALS_JSON is not valid service-account JSON: {exc}"
            ) from exc

    path = settings.FIREBASE_CREDENTIALS_PATH.strip()
    if path:
        return credentials.Certificate(path)

    raise FirebaseUnavailable(
        "Set FIREBASE_CREDENTIALS_PATH or FIREBASE_CREDENTIALS_JSON to enable Firebase."
    )


def get_app() -> Any:
    """Initialise (once) and return the Firebase Admin app."""
    global _app, _init_error

    if _app is not None:
        return _app
    if _init_error is not None:
        raise FirebaseUnavailable(_init_error)

    with _init_lock:
        if _app is not None:
            return _app
        if not is_available():
            _init_error = "Firebase is not configured on this deployment."
            raise FirebaseUnavailable(_init_error)
        try:
            import firebase_admin  # noqa: PLC0415

            # Reuse an app the host process may already have initialised.
            try:
                _app = firebase_admin.get_app()
            except ValueError:
                _app = firebase_admin.initialize_app(
                    _credentials(), {"projectId": settings.FIREBASE_PROJECT_ID}
                )
            logger.info(
                "Firebase Admin initialised for project %s", settings.FIREBASE_PROJECT_ID
            )
            return _app
        except FirebaseUnavailable:
            raise
        except Exception as exc:  # noqa: BLE001
            _init_error = f"Firebase initialisation failed: {exc}"
            logger.error(_init_error)
            raise FirebaseUnavailable(_init_error) from exc


def verify_id_token(id_token: str, *, check_revoked: bool = True) -> Dict[str, Any]:
    """Verify a Firebase ID token and return its decoded claims.

    ``check_revoked`` costs a round trip to Google but catches tokens belonging
    to a user who has since been disabled or had their sessions revoked — worth
    it on a sign-in path.
    """
    if not id_token or not isinstance(id_token, str):
        raise ValueError("An ID token is required.")

    app = get_app()
    from firebase_admin import auth as firebase_auth  # noqa: PLC0415

    try:
        claims = firebase_auth.verify_id_token(
            id_token, app=app, check_revoked=check_revoked
        )
    except firebase_auth.RevokedIdTokenError as exc:
        raise ValueError("This Firebase session has been revoked.") from exc
    except firebase_auth.ExpiredIdTokenError as exc:
        raise ValueError("This Firebase token has expired.") from exc
    except firebase_auth.UserDisabledError as exc:
        raise ValueError("This Firebase account is disabled.") from exc
    except firebase_auth.InvalidIdTokenError as exc:
        raise ValueError(f"Invalid Firebase token: {exc}") from exc

    # Defence in depth: verify_id_token already checks the audience, but an
    # explicit comparison makes a project misconfiguration obvious rather than
    # silently accepting tokens minted for a different Firebase project.
    audience = claims.get("aud")
    if audience and audience != settings.FIREBASE_PROJECT_ID:
        raise ValueError("This token was issued for a different Firebase project.")

    return claims


def resolve_user(
    db: Session,
    claims: Dict[str, Any],
    *,
    requested_role: str = ROLE_STUDENT,
    full_name: Optional[str] = None,
    department: Optional[str] = None,
    university_id: Optional[str] = None,
) -> tuple[UserDB, bool]:
    """Map verified claims onto a local user, provisioning if needed.

    Returns ``(user, created)``.
    """
    uid = claims.get("uid") or claims.get("sub")
    email = (claims.get("email") or "").strip().lower()
    if not uid:
        raise ValueError("The Firebase token carries no user id.")
    if not email:
        raise ValueError(
            "The Firebase account has no email address, which this platform requires."
        )
    if claims.get("email_verified") is False:
        raise ValueError("Please verify your email address with Firebase first.")

    # Prefer the uid: an email can be reassigned, a uid cannot.
    user = db.query(UserDB).filter(UserDB.firebase_uid == uid).first()
    if user:
        return user, False

    user = db.query(UserDB).filter(UserDB.email == email).first()
    if user:
        # Link an existing local account to this Firebase identity.
        user.firebase_uid = uid
        user.auth_provider = "firebase"
        if not user.full_name and (full_name or claims.get("name")):
            user.full_name = full_name or claims.get("name")
        return user, False

    role = normalise_role(requested_role) or ROLE_STUDENT
    if role == ROLE_ADMIN:
        # Never allow self-service admin provisioning.
        logger.warning(
            "Firebase sign-up for %s requested Admin; provisioning as pending Lecturer.",
            email,
        )
        role = ROLE_LECTURER
    if role not in {ROLE_STUDENT, ROLE_LECTURER}:
        role = ROLE_STUDENT

    prefix = "stu" if role == ROLE_STUDENT else "lec"
    user = UserDB(
        id=f"{prefix}-{uuid.uuid4().hex[:8]}",
        email=email,
        full_name=(full_name or claims.get("name") or email.split("@")[0]).strip(),
        hashed_password=None,  # Firebase owns the credential.
        role=role,
        status="Approved" if role == ROLE_STUDENT else "Pending",
        department=department,
        university_id=university_id,
        firebase_uid=uid,
        auth_provider="firebase",
        created_at=timestamp_str()[:10],
    )
    db.add(user)
    db.flush()
    return user, True


def revoke_sessions(uid: str) -> None:
    """Revoke every refresh token for a Firebase user (admin lockout)."""
    app = get_app()
    from firebase_admin import auth as firebase_auth  # noqa: PLC0415

    firebase_auth.revoke_refresh_tokens(uid, app=app)


def status() -> Dict[str, Any]:
    """Configuration report for the admin health panel."""
    detail = "Configured"
    healthy = False
    if not is_available():
        detail = "Not configured — the platform is using local JWT authentication."
    else:
        try:
            get_app()
            healthy = True
        except FirebaseUnavailable as exc:
            detail = str(exc)
    return {
        "configured": is_available(),
        "healthy": healthy,
        "projectId": settings.FIREBASE_PROJECT_ID or None,
        "detail": detail,
    }
