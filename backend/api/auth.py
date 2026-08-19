"""
Authentication API — local JWT, Firebase, and TypingDNA multi-factor.

Sign-in flow
------------
``POST /api/auth/login`` verifies the password. If the account has the biometric
factor enrolled, it returns **no session token** — only a short-lived
``mfa_pending`` token plus ``mfaRequired: true``. A usable session is minted
only by ``POST /api/auth/mfa/typing``, after the typing sample matches. There is
therefore no window in which a password alone yields access.

If the account is not yet enrolled, login succeeds and the response asks the
client to contribute an enrolment sample. Enrolment is progressive: the factor
switches on once ``TYPINGDNA_ENROLMENT_TARGET`` samples exist, so a user is
never locked out by a factor they have not had a chance to register.

Failed-password lockout
-----------------------
Five consecutive failures lock an account for fifteen minutes. Counting happens
on the user row, so it survives a restart and cannot be evaded by rotating IPs.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from ai.typingdna import (
    enrol_sample,
    extract_feature_vector,
    provider_status,
    verify_sample,
)
from api.deps import client_ip, get_current_user, record_audit
from auth import firebase as firebase_auth
from auth.passwords import hash_password, needs_rehash, verify_password
from auth.security import (
    ROLE_ADMIN,
    ROLE_LECTURER,
    ROLE_STUDENT,
    cookie_name_for_role,
    create_access_token,
    create_mfa_pending_token,
    decode_mfa_pending_token,
    normalise_role,
)
from core.config import settings
from database.session import get_db
from models.domain import (
    BiometricSampleDB,
    TypingProfileDB,
    UserDB,
    timestamp_str,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

MAX_FAILED_LOGINS = 5
LOCKOUT_MINUTES = 15


# ── Schemas ──────────────────────────────────────────────────────────────────

class KeystrokeEvent(BaseModel):
    key: str = ""
    dwell_ms: float = 0.0
    flight_ms: float = 0.0
    down_ms: Optional[float] = None
    up_ms: Optional[float] = None


class RegisterSchema(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    password: str = Field(min_length=8, max_length=128)
    role: str
    department: Optional[str] = None
    university_id: Optional[str] = None


class LoginSchema(BaseModel):
    email: EmailStr
    password: str
    role: Optional[str] = None
    # Typing telemetry captured while the credentials were typed.
    keystrokes: List[KeystrokeEvent] = Field(default_factory=list)
    typing_pattern: Optional[str] = None


class MfaTypingSchema(BaseModel):
    mfa_token: str
    keystrokes: List[KeystrokeEvent] = Field(default_factory=list)
    typing_pattern: Optional[str] = None


class FirebaseLoginSchema(BaseModel):
    id_token: str
    role: Optional[str] = ROLE_STUDENT
    full_name: Optional[str] = None
    department: Optional[str] = None
    university_id: Optional[str] = None


class EnrolSchema(BaseModel):
    keystrokes: List[KeystrokeEvent] = Field(default_factory=list)
    typing_pattern: Optional[str] = None


# ── Helpers ──────────────────────────────────────────────────────────────────

def _run(coro):
    """Run an async provider call from a sync endpoint."""
    return asyncio.run(coro)


def _profile_for(db: Session, user_id: str) -> Optional[TypingProfileDB]:
    return (
        db.query(TypingProfileDB).filter(TypingProfileDB.user_id == user_id).first()
    )


def _stored_vectors(profile: Optional[TypingProfileDB]) -> List[List[float]]:
    """Decrypt the enrolled feature vectors from the profile."""
    if not profile:
        return []
    baseline = profile.baseline_metrics or {}
    vectors = baseline.get("vectors") if isinstance(baseline, dict) else None
    if not isinstance(vectors, list):
        return []
    return [v for v in vectors if isinstance(v, list) and v]


def _user_payload(user: UserDB) -> Dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role,
        "status": user.status,
        "department": user.department,
        "university_id": user.university_id,
        "created_at": user.created_at,
        "mfa_enabled": bool(user.mfa_enabled),
        "typing_enrolment_count": user.typing_enrolment_count or 0,
        "auth_provider": user.auth_provider or "local",
    }


def _set_session_cookie(response: Response, user: UserDB, token: str) -> None:
    """Set the role-scoped session cookie.

    ``httponly`` keeps the token out of reach of page scripts, which is the
    single most valuable hardening step available here — the previous
    implementation wrote it with ``document.cookie`` from the client, leaving it
    readable by any injected script.
    """
    response.set_cookie(
        key=cookie_name_for_role(user.role),
        value=token,
        max_age=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        path="/",
        httponly=True,
        samesite="lax",
        secure=settings.is_production,
    )


def _is_locked(user: UserDB) -> Optional[int]:
    """Remaining lockout seconds, or ``None`` when not locked."""
    if not user.locked_until:
        return None
    try:
        until = datetime.strptime(user.locked_until, "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc
        )
    except (ValueError, TypeError):
        return None
    remaining = (until - datetime.now(timezone.utc)).total_seconds()
    return int(remaining) if remaining > 0 else None


def _register_failure(db: Session, user: UserDB) -> None:
    user.failed_login_count = (user.failed_login_count or 0) + 1
    if user.failed_login_count >= MAX_FAILED_LOGINS:
        until = datetime.now(timezone.utc) + timedelta(minutes=LOCKOUT_MINUTES)
        user.locked_until = until.strftime("%Y-%m-%d %H:%M:%S")
        user.failed_login_count = 0


def _clear_failures(user: UserDB) -> None:
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = timestamp_str()


def _issue_session(
    db: Session,
    user: UserDB,
    response: Response,
    *,
    request: Request,
    factors: List[str],
) -> Dict[str, Any]:
    """Mint a full-privilege session token."""
    token = create_access_token(
        {
            "sub": user.id,
            "email": user.email,
            "role": normalise_role(user.role),
            "name": user.full_name,
            "amr": factors,  # authentication methods actually satisfied
        }
    )
    _clear_failures(user)
    _set_session_cookie(response, user, token)
    record_audit(
        db,
        action="auth.login",
        actor=user,
        target_type="user",
        target_id=user.id,
        detail=f"factors={'+'.join(factors)}",
        ip_address=client_ip(request),
    )
    db.commit()
    return {
        "access_token": token,
        "token_type": "bearer",
        "mfaRequired": False,
        "factors": factors,
        "user": _user_payload(user),
    }


# ── Registration ─────────────────────────────────────────────────────────────

@router.post("/register", status_code=status.HTTP_201_CREATED)
def register_user(
    payload: RegisterSchema, request: Request, db: Session = Depends(get_db)
) -> Dict[str, Any]:
    """Register a Student or Lecturer.

    Admin accounts are never self-registerable; they are seeded or promoted by
    an existing admin.
    """
    role = normalise_role(payload.role)
    if role not in {ROLE_STUDENT, ROLE_LECTURER}:
        raise HTTPException(
            status_code=400, detail="Role must be either 'Student' or 'Lecturer'."
        )

    email = payload.email.strip().lower()
    if db.query(UserDB).filter(UserDB.email == email).first():
        raise HTTPException(status_code=409, detail="That email is already registered.")

    prefix = "stu" if role == ROLE_STUDENT else "lec"
    user = UserDB(
        id=f"{prefix}-{uuid.uuid4().hex[:8]}",
        email=email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password),
        role=role,
        # A lecturer can create exams and see cohort data, so the role is
        # gated behind admin approval; students self-serve.
        status="Approved" if role == ROLE_STUDENT else "Pending",
        department=payload.department,
        university_id=payload.university_id,
        auth_provider="local",
        created_at=timestamp_str()[:10],
    )
    db.add(user)
    record_audit(
        db,
        action="auth.register",
        actor_id=user.id,
        actor_role=role,
        target_type="user",
        target_id=user.id,
        detail=f"role={role} status={user.status}",
        ip_address=client_ip(request),
    )
    db.commit()

    return {
        "message": (
            "Registration successful. You can sign in now."
            if user.status == "Approved"
            else "Registration received. An administrator must approve your account."
        ),
        "requiresApproval": user.status == "Pending",
        "user": _user_payload(user),
    }


# ── Login ────────────────────────────────────────────────────────────────────

@router.post("/login")
def login_user(
    payload: LoginSchema,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Verify the password factor, then either issue a session or demand MFA."""
    email = payload.email.strip().lower()
    user = db.query(UserDB).filter(UserDB.email == email).first()

    # One generic message for unknown-email and wrong-password, so the endpoint
    # cannot be used to enumerate registered accounts.
    invalid = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password."
    )
    if not user:
        raise invalid

    locked_for = _is_locked(user)
    if locked_for:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Too many failed attempts. Try again in "
                f"{max(1, locked_for // 60)} minute(s)."
            ),
        )

    if payload.role and normalise_role(payload.role) != normalise_role(user.role):
        # Wrong portal for this account — same generic error, no role disclosure.
        raise invalid

    if not user.hashed_password:
        if user.auth_provider == "firebase":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="This account signs in with Firebase. Use the Firebase sign-in option.",
            )
        raise invalid

    if not verify_password(payload.password, user.hashed_password):
        _register_failure(db, user)
        record_audit(
            db,
            action="auth.login_failed",
            actor=user,
            target_type="user",
            target_id=user.id,
            detail="bad password",
            ip_address=client_ip(request),
            success=False,
        )
        db.commit()
        raise invalid

    # Transparently upgrade the work factor on successful login.
    if needs_rehash(user.hashed_password):
        user.hashed_password = hash_password(payload.password)

    if user.status == "Pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is pending administrator approval.",
        )
    if user.status == "Rejected":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your registration was rejected. Please contact support.",
        )

    profile = _profile_for(db, user.id)
    vectors = _stored_vectors(profile)
    keystrokes = [k.model_dump() for k in payload.keystrokes]

    # ── Second factor required ───────────────────────────────────────────────
    if user.mfa_enabled and vectors:
        mfa_token = create_mfa_pending_token(
            {"sub": user.id, "email": user.email, "role": normalise_role(user.role)}
        )
        # If the client already sent a sample, try to settle both factors now.
        if keystrokes or payload.typing_pattern:
            result = _run(
                verify_sample(
                    user.id,
                    typing_pattern=payload.typing_pattern,
                    keystroke_events=keystrokes,
                    existing_vectors=vectors,
                )
            )
            _record_biometric(
                db, user, keystrokes, payload.typing_pattern, result, context="login"
            )
            if result.verified:
                if profile:
                    profile.last_match_score = result.score
                    profile.last_verified_at = timestamp_str()
                db.commit()
                return _issue_session(
                    db, user, response, request=request, factors=["password", "typing"]
                )
            db.commit()

        record_audit(
            db,
            action="auth.mfa_required",
            actor=user,
            target_type="user",
            target_id=user.id,
            ip_address=client_ip(request),
        )
        db.commit()
        return {
            "mfaRequired": True,
            "mfaToken": mfa_token,
            "mfaType": "typing-biometric",
            "expiresInSeconds": settings.MFA_TOKEN_EXPIRE_MINUTES * 60,
            "provider": provider_status()["activeProvider"],
            "message": "Type the verification phrase to confirm your identity.",
            "user": {"id": user.id, "full_name": user.full_name, "role": user.role},
        }

    # ── Password-only session, with progressive enrolment ────────────────────
    session = _issue_session(
        db, user, response, request=request, factors=["password"]
    )

    # Enrolment samples are *not* taken from the credential keystrokes. The
    # timings of an email address and a password do not compare cleanly against
    # the much longer verification phrase, and a profile built from one and
    # checked against the other scored genuine users around 30 out of 100
    # against a threshold of 65, locking them out of their own accounts. The
    # client contributes samples on the phrase itself via /biometric/enrol, so
    # enrolment and verification measure the same text.

    target = settings.TYPINGDNA_ENROLMENT_TARGET
    session["enrolment"] = {
        "enrolled": bool(user.mfa_enabled),
        "samplesCollected": user.typing_enrolment_count or 0,
        "samplesRequired": target,
        "message": (
            "Typing biometric enabled."
            if user.mfa_enabled
            else f"{max(0, target - (user.typing_enrolment_count or 0))} more typing "
            f"sample(s) needed to enable biometric verification."
        ),
    }
    return session


def _record_biometric(
    db: Session,
    user: UserDB,
    keystrokes: List[Dict[str, Any]],
    typing_pattern: Optional[str],
    result: Any,
    *,
    context: str,
) -> None:
    """Persist a biometric sample (encrypted) plus its match outcome."""
    db.add(
        BiometricSampleDB(
            id=f"bio-{uuid.uuid4().hex[:10]}",
            user_id=user.id,
            context=context,
            typing_pattern=typing_pattern,
            keystroke_events=keystrokes or None,
            match_score=getattr(result, "score", None),
            verified=bool(getattr(result, "verified", False)),
            captured_at=timestamp_str(),
        )
    )


def _absorb_enrolment(
    db: Session,
    user: UserDB,
    keystrokes: List[Dict[str, Any]],
    typing_pattern: Optional[str],
) -> Dict[str, Any]:
    """Add one enrolment sample to the user's typing profile."""
    profile = _profile_for(db, user.id)
    if profile is None:
        profile = TypingProfileDB(
            id=f"tp-{uuid.uuid4().hex[:10]}",
            user_id=user.id,
            patterns=[],
            baseline_metrics={"vectors": []},
            enrolment_count=0,
            created_at=timestamp_str(),
        )
        db.add(profile)
        db.flush()

    vectors = _stored_vectors(profile)
    result = _run(
        enrol_sample(
            user.id,
            typing_pattern=typing_pattern,
            keystroke_events=keystrokes,
            existing_vectors=vectors,
        )
    )
    if not result.success:
        return {"accepted": False, "message": result.message}

    vector = result.raw.get("vector") or (
        extract_feature_vector(keystrokes) if keystrokes else None
    )
    if vector and any(vector):
        vectors.append(vector)
        # Keep only the most recent samples: an old vector from a different
        # keyboard or posture drags the baseline away from current behaviour.
        vectors = vectors[-8:]

    patterns = list(profile.patterns or [])
    if typing_pattern:
        patterns.append(typing_pattern)
        patterns = patterns[-8:]

    # Reassign (rather than mutate) so SQLAlchemy sees the change on the
    # TypeDecorator column and re-encrypts it.
    profile.patterns = patterns
    profile.baseline_metrics = {"vectors": vectors}
    profile.enrolment_count = len(vectors)
    profile.updated_at = timestamp_str()

    target = settings.TYPINGDNA_ENROLMENT_TARGET
    profile.is_enrolled = len(vectors) >= target
    user.typing_enrolment_count = len(vectors)
    if profile.is_enrolled:
        user.mfa_enabled = True

    return {
        "accepted": True,
        "samplesCollected": len(vectors),
        "samplesRequired": target,
        "enrolled": profile.is_enrolled,
        "provider": result.provider,
        "message": result.message,
    }


@router.post("/mfa/typing")
def complete_typing_mfa(
    payload: MfaTypingSchema,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Complete the biometric factor and issue a session."""
    claims = decode_mfa_pending_token(payload.mfa_token)
    if not claims:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="This verification step expired. Please sign in again.",
        )

    user = db.query(UserDB).filter(UserDB.id == claims.get("sub")).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown user.")

    profile = _profile_for(db, user.id)
    vectors = _stored_vectors(profile)
    if not vectors:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="No enrolled typing profile exists for this account.",
        )

    keystrokes = [k.model_dump() for k in payload.keystrokes]
    if not keystrokes and not payload.typing_pattern:
        raise HTTPException(
            status_code=400, detail="A typing sample is required to verify."
        )

    result = _run(
        verify_sample(
            user.id,
            typing_pattern=payload.typing_pattern,
            keystroke_events=keystrokes,
            existing_vectors=vectors,
        )
    )
    _record_biometric(
        db, user, keystrokes, payload.typing_pattern, result, context="login"
    )

    if profile:
        profile.last_match_score = result.score
        profile.last_verified_at = timestamp_str()

    if not result.verified:
        record_audit(
            db,
            action="auth.mfa_failed",
            actor=user,
            target_type="user",
            target_id=user.id,
            detail=f"score={result.score} threshold={result.threshold} provider={result.provider}",
            ip_address=client_ip(request),
            success=False,
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=(
                f"Your typing rhythm did not match the enrolled profile "
                f"(score {result.score:.0f}, required {result.threshold:.0f})."
            ),
        )

    session = _issue_session(
        db, user, response, request=request, factors=["password", "typing"]
    )
    session["biometric"] = result.to_dict()
    return session


# ── Firebase ─────────────────────────────────────────────────────────────────

@router.post("/firebase")
def firebase_login(
    payload: FirebaseLoginSchema,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Exchange a verified Firebase ID token for a platform session."""
    if not firebase_auth.is_available():
        raise HTTPException(
            status_code=status.HTTP_501_NOT_IMPLEMENTED,
            detail=(
                "Firebase authentication is not configured on this deployment. "
                "Use email and password sign-in."
            ),
        )

    try:
        claims = firebase_auth.verify_id_token(payload.id_token)
    except firebase_auth.FirebaseUnavailable as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail=str(exc)
        ) from exc

    try:
        user, created = firebase_auth.resolve_user(
            db,
            claims,
            requested_role=payload.role or ROLE_STUDENT,
            full_name=payload.full_name,
            department=payload.department,
            university_id=payload.university_id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if user.status == "Pending":
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is pending administrator approval.",
        )
    if user.status == "Rejected":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Your account was rejected."
        )

    session = _issue_session(
        db, user, response, request=request, factors=["firebase"]
    )
    session["created"] = created
    return session


@router.get("/firebase/status")
def firebase_status() -> Dict[str, Any]:
    """Whether the client should offer Firebase sign-in."""
    return firebase_auth.status()


# ── Biometric enrolment / management ─────────────────────────────────────────

@router.post("/biometric/enrol")
def enrol_biometric(
    payload: EnrolSchema,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """Contribute one enrolment sample to the caller's typing profile."""
    keystrokes = [k.model_dump() for k in payload.keystrokes]
    if not keystrokes and not payload.typing_pattern:
        raise HTTPException(status_code=400, detail="A typing sample is required.")

    outcome = _absorb_enrolment(db, user, keystrokes, payload.typing_pattern)
    db.commit()
    if not outcome.get("accepted"):
        raise HTTPException(status_code=400, detail=outcome.get("message"))
    return outcome


@router.get("/biometric/status")
def biometric_status(
    db: Session = Depends(get_db), user: UserDB = Depends(get_current_user)
) -> Dict[str, Any]:
    """The caller's enrolment state."""
    profile = _profile_for(db, user.id)
    return {
        "enrolled": bool(user.mfa_enabled),
        "samplesCollected": user.typing_enrolment_count or 0,
        "samplesRequired": settings.TYPINGDNA_ENROLMENT_TARGET,
        "lastMatchScore": profile.last_match_score if profile else None,
        "lastVerifiedAt": profile.last_verified_at if profile else None,
        "provider": provider_status(),
    }


@router.delete("/biometric")
def reset_biometric(
    request: Request,
    db: Session = Depends(get_db),
    user: UserDB = Depends(get_current_user),
) -> Dict[str, Any]:
    """Delete the caller's typing profile and disable the biometric factor.

    Users must be able to withdraw biometric data on request — a data-protection
    requirement, not a convenience.
    """
    profile = _profile_for(db, user.id)
    if profile:
        db.delete(profile)
    db.query(BiometricSampleDB).filter(
        BiometricSampleDB.user_id == user.id
    ).delete(synchronize_session=False)

    user.mfa_enabled = False
    user.typing_enrolment_count = 0
    record_audit(
        db,
        action="auth.biometric_reset",
        actor=user,
        target_type="user",
        target_id=user.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return {"message": "Your typing profile and biometric samples were deleted."}


# ── Session ──────────────────────────────────────────────────────────────────

@router.get("/me")
def get_me(user: UserDB = Depends(get_current_user)) -> Dict[str, Any]:
    """The authenticated user."""
    return _user_payload(user)


@router.post("/logout")
def logout(response: Response, request: Request) -> Dict[str, Any]:
    """Clear every session cookie.

    All three are cleared rather than just the caller's role cookie: a browser
    that somehow holds two is fully signed out instead of silently staying
    authenticated in another portal.
    """
    from auth.security import ALL_COOKIE_NAMES

    for name in ALL_COOKIE_NAMES:
        response.delete_cookie(key=name, path="/")
    return {"message": "Signed out."}
