"""
Module and learning-material API.

Reads require authentication; writes require staff. Material creation accepts
``content_text``, which is chunked into the RAG corpus immediately so uploaded
content can ground micro-lessons without a separate indexing step.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field
import uuid

from ai.rag.ingest import ingest_material, ingest_module_outcomes
from ai.rag.vector_store import invalidate_index
from api.deps import get_current_user, record_audit, require_staff
from database.session import get_db
from models.domain import (
    LearningMaterialDB,
    ModuleDB,
    UserDB,
    display_date,
    today_str,
)

router = APIRouter(prefix="/api/modules", tags=["Modules"])

class MaterialCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    type: str
    size: Optional[str] = "1.5 MB"
    topic: Optional[str] = None
    file_url: Optional[str] = None
    # Extracted text. When supplied, the material is indexed for retrieval.
    content_text: Optional[str] = None

class ModuleCreate(BaseModel):
    name: str
    code: str
    semester: str
    year: str
    credits: int
    department: Optional[str] = "Computer Science"
    description: Optional[str] = ""
    learning_outcomes: Optional[str] = ""
    image_url: Optional[str] = None

class ModuleUpdate(BaseModel):
    name: Optional[str] = None
    code: Optional[str] = None
    semester: Optional[str] = None
    year: Optional[str] = None
    credits: Optional[int] = None
    department: Optional[str] = None
    description: Optional[str] = None
    learning_outcomes: Optional[str] = None
    status: Optional[str] = None

@router.get("/")
def get_all_modules(
    db: Session = Depends(get_db), _: UserDB = Depends(get_current_user)
):
    modules = db.query(ModuleDB).all()
    result = []
    for m in modules:
        exams_count = len(m.exams)
        result.append({
            "id": m.id,
            "code": m.code,
            "name": m.name,
            "semester": m.semester,
            "year": m.year,
            "credits": m.credits,
            "department": m.department,
            "description": m.description,
            "learningOutcomes": m.learning_outcomes,
            "students": m.students_count,
            "exams": exams_count,
            "progress": m.progress,
            "status": m.status,
            "lastUpdated": m.last_updated
        })
    return result

@router.post("/", status_code=status.HTTP_201_CREATED)
def create_module(
    data: ModuleCreate,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
):
    mod_id = data.code.lower().replace(" ", "")
    existing = db.query(ModuleDB).filter(ModuleDB.id == mod_id).first()
    if existing:
        mod_id = f"{mod_id}-{str(uuid.uuid4())[:4]}"

    new_mod = ModuleDB(
        id=mod_id,
        code=data.code,
        name=data.name,
        semester=data.semester,
        year=data.year,
        credits=data.credits,
        department=data.department,
        description=data.description,
        learning_outcomes=data.learning_outcomes,
        image_url=data.image_url,
        status="Active",
        students_count=0,
        progress=0,
        last_updated=today_str()
    )
    db.add(new_mod)
    db.commit()
    db.refresh(new_mod)
    return {"message": "Module created successfully", "module_id": new_mod.id}

@router.get("/{module_id}")
def get_module_details(
    module_id: str,
    db: Session = Depends(get_db),
    _: UserDB = Depends(get_current_user),
):
    m = db.query(ModuleDB).filter(ModuleDB.id == module_id).first()
    if not m:
        # Fallback case insensitivity check
        m = db.query(ModuleDB).filter(ModuleDB.code.ilike(module_id)).first()
    if not m:
        raise HTTPException(status_code=404, detail="Module not found")

    materials = [{
        "id": mat.id,
        "title": mat.title,
        "type": mat.type,
        "size": mat.size,
        "date": mat.date
    } for mat in m.materials]

    exams = [{
        "id": ex.id,
        "name": ex.name,
        "questions": ex.questions_count,
        "duration": ex.duration,
        "status": ex.status,
        "avgScore": ex.avg_score
    } for ex in m.exams]

    return {
        "id": m.id,
        "code": m.code,
        "name": m.name,
        "semester": m.semester,
        "year": m.year,
        "credits": m.credits,
        "department": m.department,
        "description": m.description,
        "learningOutcomes": m.learning_outcomes,
        "status": m.status,
        "students": m.students_count,
        "progress": m.progress,
        "lastUpdated": m.last_updated,
        "materials": materials,
        "exams": exams
    }

@router.put("/{module_id}")
def update_module(
    module_id: str,
    data: ModuleUpdate,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
):
    m = db.query(ModuleDB).filter(ModuleDB.id == module_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Module not found")

    if data.name: m.name = data.name
    if data.code: m.code = data.code
    if data.semester: m.semester = data.semester
    if data.year: m.year = data.year
    if data.credits: m.credits = data.credits
    if data.department: m.department = data.department
    if data.description: m.description = data.description
    if data.learning_outcomes: m.learning_outcomes = data.learning_outcomes
    if data.status: m.status = data.status

    m.last_updated = today_str()

    # Re-index the module's overview when the retrievable text changed, so the
    # corpus never serves a description the instructor has since rewritten.
    reindexed = 0
    if data.description is not None or data.learning_outcomes is not None:
        reindexed = ingest_module_outcomes(db, m)

    record_audit(
        db, action="module.update", actor=user, target_type="module", target_id=m.id
    )
    db.commit()
    if reindexed:
        invalidate_index()
    return {"message": "Module updated successfully", "corpusChunks": reindexed}

@router.delete("/{module_id}")
def delete_module(
    module_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
):
    m = db.query(ModuleDB).filter(ModuleDB.id == module_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Module not found")

    db.delete(m)
    db.commit()
    return {"message": "Module deleted successfully"}

@router.post("/{module_id}/materials")
def add_material(
    module_id: str,
    data: MaterialCreate,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
):
    m = db.query(ModuleDB).filter(ModuleDB.id == module_id).first()
    if not m:
        raise HTTPException(status_code=404, detail="Module not found")

    mat = LearningMaterialDB(
        id=f"mat-{uuid.uuid4().hex[:8]}",
        module_id=m.id,
        title=data.title.strip(),
        type=data.type,
        size=data.size,
        topic=data.topic,
        file_url=data.file_url,
        content_text=data.content_text,
        date=display_date(),
    )
    db.add(mat)
    db.flush()

    # Index straight away when text was supplied: material that is not in the
    # corpus cannot ground a micro-lesson, and requiring a separate ingest step
    # is exactly how an uploaded lecture silently stays invisible to the engine.
    chunks = ingest_material(db, mat) if data.content_text else 0

    record_audit(
        db,
        action="module.add_material",
        actor=user,
        target_type="material",
        target_id=mat.id,
        detail=f"module={m.code} chunks={chunks}",
    )
    db.commit()
    if chunks:
        invalidate_index()

    return {
        "message": "Material added successfully",
        "materialId": mat.id,
        "corpusChunks": chunks,
        "indexed": bool(mat.indexed),
        "hint": (
            None
            if data.content_text
            else "Send content_text (or POST /api/corpus/material/{id}/text) so this "
                 "material can ground micro-lessons."
        ),
    }

