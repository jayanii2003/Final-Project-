"""
Administration API.

Every endpoint here was previously unauthenticated: ``GET /api/admin/users``
returned the whole user table and ``DELETE /api/admin/users/{id}`` deleted any
account, both to anonymous callers. All routes now require the Admin role.

    GET    /api/admin/stats                     platform counters
    GET    /api/admin/approvals                 pending lecturer registrations
    POST   /api/admin/approvals/{id}/approve
    POST   /api/admin/approvals/{id}/reject
    GET    /api/admin/users                     user directory
    PATCH  /api/admin/users/{id}/role           role assignment
    PATCH  /api/admin/users/{id}/status         suspend / reinstate
    POST   /api/admin/users/{id}/reset-password
    DELETE /api/admin/users/{id}
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session

from api.deps import client_ip, record_audit, require_admin
from auth.passwords import generate_password, hash_password
from auth.security import ROLE_ADMIN, ROLE_LECTURER, ROLE_STUDENT, normalise_role
from database.session import get_db
from models.domain import (
    ExamAttemptDB,
    ExamDB,
    MicroLessonDB,
    ModuleDB,
    QuestionDB,
    SkillGapDB,
    UserDB,
    timestamp_str,
)

router = APIRouter(prefix="/api/admin", tags=["Administration"])


class RoleChangeRequest(BaseModel):
    role: str


class StatusChangeRequest(BaseModel):
    status: str = Field(pattern="^(Approved|Pending|Rejected)$")
    reason: Optional[str] = None


@router.get("/stats")
def get_admin_stats(
    db: Session = Depends(get_db), admin: UserDB = Depends(require_admin)
) -> Dict[str, Any]:
    """Platform counters for the admin dashboard."""
    role_counts = dict(
        db.query(UserDB.role, func.count(UserDB.id)).group_by(UserDB.role).all()
    )

    def _count(model, *filters):
        query = db.query(func.count(model.id))
        for condition in filters:
            query = query.filter(condition)
        return int(query.scalar() or 0)

    return {
        # Read from the authenticated admin rather than hardcoded, as the
        # original did — the dashboard now greets whoever is signed in.
        "adminName": admin.full_name,
        "adminRole": "System Administrator",
        "totalStudents": int(role_counts.get(ROLE_STUDENT, 0)),
        "activeStudents": _count(
            UserDB, UserDB.role == ROLE_STUDENT, UserDB.status == "Approved"
        ),
        "totalLecturers": int(role_counts.get(ROLE_LECTURER, 0)),
        "pendingApprovals": _count(
            UserDB, UserDB.role == ROLE_LECTURER, UserDB.status == "Pending"
        ),
        "totalAdmins": int(role_counts.get(ROLE_ADMIN, 0)),
        "totalModules": _count(ModuleDB),
        "activeModules": _count(ModuleDB, ModuleDB.status == "Active"),
        "totalExams": _count(ExamDB),
        "publishedExams": _count(ExamDB, ExamDB.status.in_(["Active", "Completed"])),
        "totalQuestions": _count(QuestionDB),
        "totalAttempts": _count(ExamAttemptDB, ExamAttemptDB.status == "Completed"),
        "openSkillGaps": _count(
            SkillGapDB, SkillGapDB.status.in_(["open", "remediating"])
        ),
        "microLessons": _count(MicroLessonDB),
        "biometricEnrolled": _count(UserDB, UserDB.mfa_enabled.is_(True)),
    }


@router.get("/approvals")
def get_pending_approvals(
    db: Session = Depends(get_db), _: UserDB = Depends(require_admin)
) -> List[Dict[str, Any]]:
    """Lecturer registrations awaiting approval."""
    pending = (
        db.query(UserDB)
        .filter(UserDB.role == ROLE_LECTURER, UserDB.status == "Pending")
        .order_by(UserDB.created_at)
        .all()
    )
    return [
        {
            "id": user.id,
            "name": user.full_name,
            "email": user.email,
            "department": user.department or "Unspecified",
            "universityId": user.university_id,
            "authProvider": user.auth_provider,
            "registrationDate": user.created_at,
        }
        for user in pending
    ]


@router.post("/approvals/{user_id}/approve")
def approve_lecturer(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin: UserDB = Depends(require_admin),
) -> Dict[str, Any]:
    """Approve a pending registration."""
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.status == "Approved":
        return {"message": f"{user.full_name} is already approved.", "id": user.id}

    user.status = "Approved"
    record_audit(
        db,
        action="admin.approve_user",
        actor=admin,
        target_type="user",
        target_id=user.id,
        detail=f"role={user.role}",
        ip_address=client_ip(request),
    )
    db.commit()
    return {"message": f"{user.full_name} approved.", "id": user.id, "status": user.status}


@router.post("/approvals/{user_id}/reject")
def reject_lecturer(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin: UserDB = Depends(require_admin),
) -> Dict[str, Any]:
    """Reject a pending registration."""
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    user.status = "Rejected"
    record_audit(
        db,
        action="admin.reject_user",
        actor=admin,
        target_type="user",
        target_id=user.id,
        detail=f"role={user.role}",
        ip_address=client_ip(request),
    )
    db.commit()
    return {"message": f"{user.full_name} rejected.", "id": user.id, "status": user.status}


@router.get("/users")
def get_all_users(
    role: Optional[str] = Query(None),
    status_filter: Optional[str] = Query(None, alias="status"),
    search: Optional[str] = Query(None),
    limit: int = Query(200, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: UserDB = Depends(require_admin),
) -> Dict[str, Any]:
    """User directory. Password hashes are never included."""
    query = db.query(UserDB)
    if role:
        query = query.filter(UserDB.role == normalise_role(role))
    if status_filter:
        query = query.filter(UserDB.status == status_filter)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            UserDB.full_name.ilike(pattern)
            | UserDB.email.ilike(pattern)
            | UserDB.university_id.ilike(pattern)
        )

    total = query.count()
    users = (
        query.order_by(UserDB.role, UserDB.full_name).offset(offset).limit(limit).all()
    )

    attempt_counts = dict(
        db.query(ExamAttemptDB.student_id, func.count(ExamAttemptDB.id))
        .filter(ExamAttemptDB.status == "Completed")
        .group_by(ExamAttemptDB.student_id)
        .all()
    )

    return {
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "users": [
            {
                "id": user.id,
                "name": user.full_name,
                "email": user.email,
                "role": user.role,
                "status": user.status,
                "department": user.department,
                "universityId": user.university_id,
                "authProvider": user.auth_provider,
                "mfaEnabled": bool(user.mfa_enabled),
                "biometricSamples": user.typing_enrolment_count or 0,
                "lastLoginAt": user.last_login_at,
                "attempts": int(attempt_counts.get(user.id, 0)),
                "createdDate": user.created_at,
            }
            for user in users
        ],
    }


@router.patch("/users/{user_id}/role")
def change_user_role(
    user_id: str,
    payload: RoleChangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: UserDB = Depends(require_admin),
) -> Dict[str, Any]:
    """Assign a role."""
    role = normalise_role(payload.role)
    if role not in {ROLE_STUDENT, ROLE_LECTURER, ROLE_ADMIN}:
        raise HTTPException(
            status_code=400, detail="Role must be Student, Lecturer, or Admin."
        )

    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")

    # Guard against an admin demoting themselves out of the only admin account
    # and locking the whole platform out of administration.
    if user.id == admin.id and role != ROLE_ADMIN:
        remaining = (
            db.query(func.count(UserDB.id))
            .filter(UserDB.role == ROLE_ADMIN, UserDB.id != user.id)
            .scalar()
            or 0
        )
        if remaining == 0:
            raise HTTPException(
                status_code=409,
                detail="You are the only administrator. Promote another before demoting yourself.",
            )

    previous = user.role
    user.role = role
    if role == ROLE_ADMIN:
        user.status = "Approved"

    record_audit(
        db,
        action="admin.change_role",
        actor=admin,
        target_type="user",
        target_id=user.id,
        detail=f"{previous} -> {role}",
        ip_address=client_ip(request),
    )
    db.commit()
    return {
        "message": f"{user.full_name} is now a {role}.",
        "id": user.id,
        "previousRole": previous,
        "role": user.role,
    }


@router.patch("/users/{user_id}/status")
def change_user_status(
    user_id: str,
    payload: StatusChangeRequest,
    request: Request,
    db: Session = Depends(get_db),
    admin: UserDB = Depends(require_admin),
) -> Dict[str, Any]:
    """Suspend or reinstate an account."""
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == admin.id and payload.status != "Approved":
        raise HTTPException(
            status_code=409, detail="You cannot suspend your own account."
        )

    previous = user.status
    user.status = payload.status
    record_audit(
        db,
        action="admin.change_status",
        actor=admin,
        target_type="user",
        target_id=user.id,
        detail=f"{previous} -> {payload.status}"
        + (f" reason={payload.reason}" if payload.reason else ""),
        ip_address=client_ip(request),
    )
    db.commit()
    return {"id": user.id, "previousStatus": previous, "status": user.status}


@router.post("/users/{user_id}/reset-password")
def reset_user_password(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin: UserDB = Depends(require_admin),
) -> Dict[str, Any]:
    """Issue a random temporary password.

    Returned once, in this response only — it is stored as a hash, so it cannot
    be retrieved again afterwards.
    """
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.auth_provider == "firebase":
        raise HTTPException(
            status_code=409,
            detail="This account authenticates via Firebase; reset the password there.",
        )

    temporary = generate_password(16)
    user.hashed_password = hash_password(temporary)
    user.failed_login_count = 0
    user.locked_until = None

    record_audit(
        db,
        action="admin.reset_password",
        actor=admin,
        target_type="user",
        target_id=user.id,
        ip_address=client_ip(request),
    )
    db.commit()
    return {
        "id": user.id,
        "temporaryPassword": temporary,
        "message": "Share this password securely. It cannot be retrieved again.",
    }


@router.delete("/users/{user_id}")
def delete_user(
    user_id: str,
    request: Request,
    db: Session = Depends(get_db),
    admin: UserDB = Depends(require_admin),
) -> Dict[str, Any]:
    """Permanently delete a user and their dependent records."""
    user = db.query(UserDB).filter(UserDB.id == user_id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.id == admin.id:
        raise HTTPException(
            status_code=409, detail="You cannot delete your own account."
        )
    if user.role == ROLE_ADMIN:
        remaining = (
            db.query(func.count(UserDB.id))
            .filter(UserDB.role == ROLE_ADMIN, UserDB.id != user.id)
            .scalar()
            or 0
        )
        if remaining == 0:
            raise HTTPException(
                status_code=409, detail="Cannot delete the last administrator."
            )

    name = user.full_name
    record_audit(
        db,
        action="admin.delete_user",
        actor=admin,
        target_type="user",
        target_id=user.id,
        detail=f"name={name} role={user.role} email={user.email}",
        ip_address=client_ip(request),
    )
    # Cascades handle attempts, responses, gaps, lessons and biometric samples.
    db.delete(user)
    db.commit()
    return {"message": f"{name} deleted.", "id": user_id}


@router.get("/system/purge-biometrics")
def purge_expired_biometrics(
    dry_run: bool = Query(True),
    db: Session = Depends(get_db),
    admin: UserDB = Depends(require_admin),
) -> Dict[str, Any]:
    """Delete raw biometric samples past the retention window.

    Derived aggregates on the attempt (mean dwell, confidence) are kept, so
    analytics and academic records survive the purge — only the raw keystroke
    vectors, which are the actually-sensitive artefact, are removed.
    """
    from datetime import datetime, timedelta, timezone

    from core.config import settings
    from models.domain import BiometricSampleDB

    cutoff = (
        datetime.now(timezone.utc) - timedelta(days=settings.BIOMETRIC_RETENTION_DAYS)
    ).strftime("%Y-%m-%d %H:%M:%S")

    query = db.query(BiometricSampleDB).filter(
        BiometricSampleDB.captured_at < cutoff
    )
    count = query.count()

    if not dry_run and count:
        query.delete(synchronize_session=False)
        record_audit(
            db,
            action="admin.purge_biometrics",
            actor=admin,
            target_type="biometric_samples",
            detail=f"deleted={count} cutoff={cutoff}",
        )
        db.commit()

    return {
        "retentionDays": settings.BIOMETRIC_RETENTION_DAYS,
        "cutoff": cutoff,
        "matched": int(count),
        "deleted": 0 if dry_run else int(count),
        "dryRun": dry_run,
    }
