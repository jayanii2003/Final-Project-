"""
Shared FastAPI dependencies: authentication, authorisation, audit logging.

Every protected route goes through :func:`get_current_user`, which accepts a
token from either the ``Authorization: Bearer`` header or a role cookie and
resolves it to a live database user. There is deliberately no offline/demo
bypass: an unverifiable token is always a 401.

Role checks use factory dependencies (:func:`require_role`, :func:`require_any_role`)
so a route's authorisation requirement is declared in its signature and cannot
be forgotten in the body.
"""

from __future__ import annotations

import uuid
from typing import Callable, Iterable, List, Optional

from fastapi import Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from auth.security import (
    ALL_COOKIE_NAMES,
    ROLE_ADMIN,
    ROLE_LECTURER,
    ROLE_STUDENT,
    decode_access_token,
    normalise_role,
    role_in,
    role_satisfies,
)
from database.session import get_db
from models.domain import AuditLogDB, UserDB, timestamp_str


def extract_token(request: Request) -> Optional[str]:
    """Pull a bearer token from the Authorization header, else a role cookie."""
    header = request.headers.get("Authorization") or ""
    if header.startswith("Bearer "):
        token = header[len("Bearer "):].strip()
        if token:
            return token
    for name in ALL_COOKIE_NAMES:
        token = request.cookies.get(name)
        if token:
            return token
    return None


def get_current_user(
    request: Request, db: Session = Depends(get_db)
) -> UserDB:
    """Resolve the authenticated user, or raise 401.

    ``WWW-Authenticate`` is set so a browser client can distinguish "not logged
    in" from "logged in but forbidden".
    """
    unauthorised = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated.",
        headers={"WWW-Authenticate": "Bearer"},
    )

    token = extract_token(request)
    if not token:
        raise unauthorised

    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid. Please sign in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user = db.query(UserDB).filter(UserDB.id == payload.get("sub")).first()
    if not user:
        raise unauthorised

    if user.status == "Pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account is pending administrator approval.",
        )
    if user.status == "Rejected":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your account has been rejected. Please contact support.",
        )

    # The role is authoritative from the database, not from the token: an admin
    # demoted after their token was issued loses access immediately.
    return user


def get_optional_user(
    request: Request, db: Session = Depends(get_db)
) -> Optional[UserDB]:
    """Resolve the user if a valid token is present, else ``None``."""
    try:
        return get_current_user(request, db)
    except HTTPException:
        return None


def require_role(required: str) -> Callable[..., UserDB]:
    """Dependency factory enforcing a minimum role (admins inherit)."""

    def dependency(user: UserDB = Depends(get_current_user)) -> UserDB:
        if not role_satisfies(user.role, required):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires the {required} role.",
            )
        return user

    return dependency


def require_any_role(*allowed: str) -> Callable[..., UserDB]:
    """Dependency factory enforcing membership of an exact role set."""

    def dependency(user: UserDB = Depends(get_current_user)) -> UserDB:
        if not role_in(user.role, allowed):
            joined = ", ".join(allowed)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"This action requires one of: {joined}.",
            )
        return user

    return dependency


# Ready-made dependencies for the three portals.
require_student = require_any_role(ROLE_STUDENT)
require_lecturer = require_role(ROLE_LECTURER)
require_admin = require_role(ROLE_ADMIN)
require_staff = require_any_role(ROLE_LECTURER, ROLE_ADMIN)


def assert_owns_or_staff(user: UserDB, student_id: str) -> None:
    """Guard student-scoped resources.

    A student may only read their own records; lecturers and admins may read
    any. Without this check, ``/attempts/{student_id}`` is an authenticated
    endpoint that still leaks every student's results to every student.
    """
    if user.id == student_id:
        return
    if role_in(user.role, (ROLE_LECTURER, ROLE_ADMIN)):
        return
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="You can only access your own records.",
    )


def client_ip(request: Request) -> Optional[str]:
    """Best-effort client IP, honouring a single proxy hop."""
    forwarded = request.headers.get("X-Forwarded-For")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else None


def record_audit(
    db: Session,
    *,
    action: str,
    actor: Optional[UserDB] = None,
    actor_id: Optional[str] = None,
    actor_role: Optional[str] = None,
    target_type: Optional[str] = None,
    target_id: Optional[str] = None,
    detail: Optional[str] = None,
    ip_address: Optional[str] = None,
    success: bool = True,
) -> AuditLogDB:
    """Append an audit entry.

    Added to the session but **not** committed, so the audit record shares the
    caller's transaction — an action that rolls back does not leave a log entry
    claiming it happened.
    """
    entry = AuditLogDB(
        id=f"aud-{uuid.uuid4().hex[:12]}",
        actor_id=actor.id if actor else actor_id,
        actor_role=normalise_role(actor.role) if actor else actor_role,
        action=action,
        target_type=target_type,
        target_id=target_id,
        detail=detail,
        ip_address=ip_address,
        success=success,
        created_at=timestamp_str(),
    )
    db.add(entry)
    return entry


def parse_options(raw: Optional[str]) -> List[str]:
    """Decode a question's stored options list.

    Historically stored either as JSON or as a pipe-delimited string, so both
    are accepted.
    """
    if not raw:
        return []
    import json

    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return [str(item) for item in parsed]
    except (ValueError, TypeError):
        pass
    return [part.strip() for part in str(raw).split("|") if part.strip()]
