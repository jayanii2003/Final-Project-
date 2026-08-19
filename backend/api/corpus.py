"""
RAG corpus administration.

Instructors control what the recommendation engine is allowed to teach from, so
corpus management is a first-class, staff-only surface rather than a background
detail:

    POST /api/corpus/ingest              (re)build the corpus
    POST /api/corpus/material/{id}/text  attach extracted text to a material
    POST /api/corpus/note                add instructor-authored text directly
    GET  /api/corpus/stats               composition + encoder health
    POST /api/corpus/search              retrieval probe ("what would it teach?")
    DELETE /api/corpus/chunk/{id}        remove one chunk
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ai.rag.embeddings import describe_encoder
from ai.rag.ingest import add_manual_chunk, corpus_stats, ingest_all, ingest_material
from ai.rag.retriever import retrieve
from ai.rag.vector_store import index_stats, invalidate_index
from api.deps import record_audit, require_staff
from database.session import get_db
from models.domain import KnowledgeChunkDB, LearningMaterialDB, UserDB

router = APIRouter(prefix="/api/corpus", tags=["Knowledge Corpus"])


class IngestRequest(BaseModel):
    module_code: Optional[str] = None
    rebuild: bool = False


class MaterialTextRequest(BaseModel):
    content_text: str = Field(min_length=1)
    topic: Optional[str] = None


class NoteRequest(BaseModel):
    content: str = Field(min_length=1)
    topic: Optional[str] = None
    module_code: Optional[str] = None
    title: Optional[str] = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    module_code: Optional[str] = None
    topic: Optional[str] = None
    top_k: int = Field(5, ge=1, le=20)


@router.post("/ingest", status_code=status.HTTP_202_ACCEPTED)
def ingest_corpus(
    payload: IngestRequest,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """(Re)index course content into the retrieval corpus."""
    report = ingest_all(db, module_code=payload.module_code, rebuild=payload.rebuild)
    record_audit(
        db,
        action="corpus.ingest",
        actor=user,
        target_type="corpus",
        target_id=payload.module_code or "all",
        detail=(
            f"created={report.chunks_created} deleted={report.chunks_deleted} "
            f"rebuild={payload.rebuild}"
        ),
        success=not report.errors,
    )
    db.commit()
    return {"report": report.to_dict(), "stats": corpus_stats(db)}


@router.post("/material/{material_id}/text")
def set_material_text(
    material_id: str,
    payload: MaterialTextRequest,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Attach extracted text to a material and index it immediately.

    Text extraction from PDFs/videos happens outside this service (or is pasted
    by the instructor); this is the ingestion boundary. Indexing the single
    material here â€” rather than requiring a full rebuild â€” means an upload is
    usable for remediation seconds later.
    """
    material = (
        db.query(LearningMaterialDB)
        .filter(LearningMaterialDB.id == material_id)
        .first()
    )
    if not material:
        raise HTTPException(status_code=404, detail="Learning material not found.")

    material.content_text = payload.content_text
    if payload.topic:
        material.topic = payload.topic

    created = ingest_material(db, material)
    record_audit(
        db,
        action="corpus.material_indexed",
        actor=user,
        target_type="material",
        target_id=material_id,
        detail=f"chunks={created}",
    )
    db.commit()
    invalidate_index()

    return {
        "materialId": material_id,
        "title": material.title,
        "topic": material.topic,
        "chunksCreated": created,
        "indexed": bool(material.indexed),
        "characters": len(payload.content_text),
    }


@router.post("/note", status_code=status.HTTP_201_CREATED)
def add_note(
    payload: NoteRequest,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Add instructor-authored text straight into the corpus."""
    created = add_manual_chunk(
        db,
        content=payload.content,
        topic=payload.topic,
        module_code=payload.module_code,
        title=payload.title,
    )
    if created == 0:
        raise HTTPException(status_code=400, detail="The note produced no chunks.")

    record_audit(
        db,
        action="corpus.note_added",
        actor=user,
        target_type="corpus",
        target_id=payload.topic or "note",
        detail=f"chunks={created}",
    )
    db.commit()
    return {"chunksCreated": created, "topic": payload.topic}


@router.get("/stats")
def get_corpus_stats(
    db: Session = Depends(get_db), _: UserDB = Depends(require_staff)
) -> Dict[str, Any]:
    """Corpus composition and encoder health."""
    stats = corpus_stats(db)
    stats["index"] = index_stats()
    stats["encoder"] = describe_encoder()
    return stats


@router.post("/search")
def search_corpus(
    payload: SearchRequest,
    db: Session = Depends(get_db),
    _: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Probe retrieval directly.

    Lets an instructor see exactly which passages would ground a lesson on a
    topic â€” the difference between trusting the recommendation engine and being
    able to verify it.
    """
    result = retrieve(
        db,
        payload.query,
        module_code=payload.module_code,
        topic=payload.topic,
        top_k=payload.top_k,
    )
    return {
        "query": payload.query,
        "candidateCount": result.candidate_count,
        "latencyMs": round(result.latency_ms, 2),
        "denseUsed": result.dense_used,
        "lexicalUsed": result.lexical_used,
        "results": [
            {
                "chunkId": scored.chunk.id,
                "title": scored.chunk.title,
                "topic": scored.chunk.topic,
                "moduleCode": scored.chunk.module_code,
                "sourceType": scored.chunk.source_type,
                "sourceId": scored.chunk.source_id,
                "fusedScore": round(scored.fused_score, 5),
                "denseScore": round(scored.dense_score, 4),
                "lexicalScore": round(scored.lexical_score, 3),
                "denseRank": scored.dense_rank,
                "lexicalRank": scored.lexical_rank,
                "content": scored.chunk.content,
            }
            for scored in result.results
        ],
    }


@router.get("/chunks")
def list_chunks(
    module_code: Optional[str] = Query(None),
    topic: Optional[str] = Query(None),
    source_type: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db),
    _: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Browse the corpus."""
    query = db.query(KnowledgeChunkDB)
    if module_code:
        query = query.filter(KnowledgeChunkDB.module_code == module_code)
    if topic:
        query = query.filter(KnowledgeChunkDB.topic == topic)
    if source_type:
        query = query.filter(KnowledgeChunkDB.source_type == source_type)

    total = query.count()
    rows = query.offset(offset).limit(limit).all()
    return {
        "total": int(total),
        "limit": limit,
        "offset": offset,
        "chunks": [
            {
                "id": row.id,
                "moduleCode": row.module_code,
                "topic": row.topic,
                "sourceType": row.source_type,
                "sourceId": row.source_id,
                "title": row.title,
                "tokenCount": row.token_count,
                "embeddingModel": row.embedding_model,
                "content": row.content,
                "createdAt": row.created_at,
            }
            for row in rows
        ],
    }


@router.delete("/chunk/{chunk_id}")
def delete_chunk(
    chunk_id: str,
    db: Session = Depends(get_db),
    user: UserDB = Depends(require_staff),
) -> Dict[str, Any]:
    """Remove a single chunk (e.g. incorrect or outdated content)."""
    chunk = db.query(KnowledgeChunkDB).filter(KnowledgeChunkDB.id == chunk_id).first()
    if not chunk:
        raise HTTPException(status_code=404, detail="Chunk not found.")

    db.delete(chunk)
    record_audit(
        db,
        action="corpus.chunk_deleted",
        actor=user,
        target_type="chunk",
        target_id=chunk_id,
    )
    db.commit()
    invalidate_index()
    return {"message": "Chunk removed.", "id": chunk_id}

