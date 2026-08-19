"""
Corpus ingestion â€” turning course content into retrievable knowledge.

Sources, in descending authority:

``material``  Instructor-uploaded learning material (``LearningMaterialDB.content_text``).
              The best source: it is what the student was actually taught.
``question``  Question text plus its explanation. A well-written explanation is
              a dense, precisely-targeted statement of the concept, which makes
              these unusually high-value chunks despite being short.
``outcome``   Module descriptions and learning outcomes. Broad, but guarantees
              every module has *some* on-topic content even before any material
              is uploaded.

Ingestion is idempotent: re-ingesting a source replaces its chunks rather than
duplicating them, so an instructor can edit material and re-index safely.
"""

from __future__ import annotations

import hashlib
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy.orm import Session

from ai.rag.chunker import chunk_text
from ai.rag.embeddings import (
    describe_encoder,
    embed_batch,
    get_encoder_info,
    serialize_vector,
)
from ai.rag.vector_store import invalidate_index
from core.config import settings
from models.domain import (
    KnowledgeChunkDB,
    LearningMaterialDB,
    ModuleDB,
    QuestionDB,
    timestamp_str,
)

logger = logging.getLogger(__name__)


@dataclass
class IngestReport:
    """Summary of one ingestion run."""

    chunks_created: int = 0
    chunks_deleted: int = 0
    sources_processed: int = 0
    sources_skipped: int = 0
    duration_ms: float = 0.0
    embedding_model: str = ""
    errors: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "chunksCreated": self.chunks_created,
            "chunksDeleted": self.chunks_deleted,
            "sourcesProcessed": self.sources_processed,
            "sourcesSkipped": self.sources_skipped,
            "durationMs": round(self.duration_ms, 2),
            "embeddingModel": self.embedding_model,
            "errors": self.errors,
        }


def _chunk_id(source_type: str, source_id: str, index: int, content: str) -> str:
    """Deterministic chunk id.

    Hashing the content means re-ingesting unchanged material produces the same
    ids, which keeps the primary key stable across runs.
    """
    digest = hashlib.blake2b(content.encode("utf-8"), digest_size=6).hexdigest()
    return f"kc-{source_type[:3]}-{source_id[:20]}-{index}-{digest}"


def _delete_source_chunks(db: Session, source_type: str, source_id: str) -> int:
    """Remove existing chunks for a source so re-ingestion never duplicates."""
    deleted = (
        db.query(KnowledgeChunkDB)
        .filter(
            KnowledgeChunkDB.source_type == source_type,
            KnowledgeChunkDB.source_id == source_id,
        )
        .delete(synchronize_session=False)
    )
    return int(deleted or 0)


def _persist_chunks(
    db: Session,
    *,
    source_type: str,
    source_id: str,
    module_code: Optional[str],
    topic: Optional[str],
    title: Optional[str],
    texts: Sequence[str],
) -> int:
    """Embed and insert a batch of chunk texts."""
    if not texts:
        return 0

    encoder = get_encoder_info()
    vectors = embed_batch(texts)
    now = timestamp_str()

    for index, (text, vector) in enumerate(zip(texts, vectors)):
        chunk = KnowledgeChunkDB(
            id=_chunk_id(source_type, source_id, index, text),
            module_code=module_code,
            topic=topic,
            source_type=source_type,
            source_id=source_id,
            title=title,
            content=text,
            token_count=len(text.split()),
            embedding=serialize_vector(vector),
            embedding_dim=encoder["dimension"],
            embedding_model=encoder["model"],
            created_at=now,
        )
        db.merge(chunk)
    return len(texts)


# â”€â”€ Per-source ingestion â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def ingest_material(db: Session, material: LearningMaterialDB) -> int:
    """Chunk and index one learning material's extracted text."""
    text = (material.content_text or "").strip()
    if not text:
        return 0

    module = db.query(ModuleDB).filter(ModuleDB.id == material.module_id).first()
    chunks = chunk_text(
        text,
        max_tokens=settings.RAG_CHUNK_TOKENS,
        overlap_tokens=settings.RAG_CHUNK_OVERLAP,
    )
    _delete_source_chunks(db, "material", material.id)
    created = _persist_chunks(
        db,
        source_type="material",
        source_id=material.id,
        module_code=module.code if module else None,
        topic=material.topic,
        title=material.title,
        texts=[c.content for c in chunks],
    )
    material.indexed = created > 0
    return created


def ingest_question(db: Session, question: QuestionDB) -> int:
    """Index a question's text and explanation as one chunk.

    Kept as a single chunk rather than split: a question and its explanation are
    a single semantic unit, and splitting them would strand the explanation from
    the question it explains.
    """
    explanation = (question.explanation or "").strip()
    if not explanation:
        # Without an explanation there is nothing to teach from â€” the question
        # text alone would retrieve well and then teach nothing.
        return 0

    body = f"{question.topic}: {question.text.strip()}\n\nExplanation: {explanation}"
    if question.correct_answer:
        body += f"\n\nCorrect answer: {question.correct_answer}"

    _delete_source_chunks(db, "question", question.id)
    return _persist_chunks(
        db,
        source_type="question",
        source_id=question.id,
        module_code=question.module_code,
        topic=question.topic,
        title=f"Worked question: {question.topic}",
        texts=[body],
    )


def ingest_module_outcomes(db: Session, module: ModuleDB) -> int:
    """Index a module's description and learning outcomes."""
    pieces: List[str] = []
    if module.description:
        pieces.append(module.description.strip())
    if module.learning_outcomes:
        outcomes = [
            line.strip(" -â€¢\t")
            for line in module.learning_outcomes.splitlines()
            if line.strip()
        ]
        if outcomes:
            pieces.append(
                f"Learning outcomes for {module.name}: " + "; ".join(outcomes) + "."
            )
    text = "\n\n".join(pieces).strip()
    if not text:
        return 0

    chunks = chunk_text(
        text,
        max_tokens=settings.RAG_CHUNK_TOKENS,
        overlap_tokens=settings.RAG_CHUNK_OVERLAP,
    )
    _delete_source_chunks(db, "outcome", module.id)
    return _persist_chunks(
        db,
        source_type="outcome",
        source_id=module.id,
        module_code=module.code,
        topic=None,
        title=f"{module.code} overview",
        texts=[c.content for c in chunks],
    )


def add_manual_chunk(
    db: Session,
    *,
    content: str,
    topic: Optional[str] = None,
    module_code: Optional[str] = None,
    title: Optional[str] = None,
    source_id: Optional[str] = None,
) -> int:
    """Index instructor-authored text pasted directly into the corpus."""
    text = (content or "").strip()
    if not text:
        return 0
    identifier = source_id or hashlib.blake2b(
        text.encode("utf-8"), digest_size=8
    ).hexdigest()
    chunks = chunk_text(
        text,
        max_tokens=settings.RAG_CHUNK_TOKENS,
        overlap_tokens=settings.RAG_CHUNK_OVERLAP,
    )
    _delete_source_chunks(db, "manual", identifier)
    created = _persist_chunks(
        db,
        source_type="manual",
        source_id=identifier,
        module_code=module_code,
        topic=topic,
        title=title or (topic or "Instructor note"),
        texts=[c.content for c in chunks],
    )
    db.commit()
    invalidate_index()
    return created


# â”€â”€ Bulk ingestion â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€

def ingest_all(
    db: Session,
    *,
    module_code: Optional[str] = None,
    rebuild: bool = False,
) -> IngestReport:
    """(Re)build the corpus.

    ``rebuild=True`` drops every chunk first â€” necessary after switching
    embedding backends, since vectors from different models are not comparable
    and the retriever would otherwise skip them all.
    """
    started = time.perf_counter()
    report = IngestReport(embedding_model=get_encoder_info()["model"])

    if rebuild:
        report.chunks_deleted = int(
            db.query(KnowledgeChunkDB).delete(synchronize_session=False) or 0
        )
        db.commit()

    # â”€â”€ Modules â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    module_query = db.query(ModuleDB)
    if module_code:
        module_query = module_query.filter(ModuleDB.code == module_code)
    modules = module_query.all()

    for module in modules:
        try:
            created = ingest_module_outcomes(db, module)
            report.chunks_created += created
            report.sources_processed += 1
        except Exception as exc:  # noqa: BLE001 - one bad source must not abort the run
            db.rollback()
            message = f"module {module.id}: {exc}"
            logger.exception("Ingestion failed for %s", message)
            report.errors.append(message)

    # â”€â”€ Materials â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    material_query = db.query(LearningMaterialDB)
    if module_code:
        module_ids = [m.id for m in modules]
        if not module_ids:
            module_ids = ["__none__"]
        material_query = material_query.filter(
            LearningMaterialDB.module_id.in_(module_ids)
        )

    for material in material_query.all():
        try:
            created = ingest_material(db, material)
            if created:
                report.chunks_created += created
                report.sources_processed += 1
            else:
                report.sources_skipped += 1
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            message = f"material {material.id}: {exc}"
            logger.exception("Ingestion failed for %s", message)
            report.errors.append(message)

    # â”€â”€ Questions â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€â”€
    question_query = db.query(QuestionDB)
    if module_code:
        question_query = question_query.filter(QuestionDB.module_code == module_code)

    for question in question_query.all():
        try:
            created = ingest_question(db, question)
            if created:
                report.chunks_created += created
                report.sources_processed += 1
            else:
                report.sources_skipped += 1
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            message = f"question {question.id}: {exc}"
            logger.exception("Ingestion failed for %s", message)
            report.errors.append(message)

    db.commit()
    invalidate_index()
    report.duration_ms = (time.perf_counter() - started) * 1000.0
    logger.info(
        "Corpus ingestion complete: %d chunk(s) from %d source(s) in %.0fms",
        report.chunks_created,
        report.sources_processed,
        report.duration_ms,
    )
    return report


def corpus_stats(db: Session) -> Dict[str, Any]:
    """Corpus composition, for the admin panel and the startup staleness check.

    Deliberately uses :func:`describe_encoder` rather than ``get_encoder_info``:
    this runs on every startup, and constructing a sentence-transformers model
    just to read its name added ~18 seconds to boot even when there was no
    embedding work to do.
    """
    from sqlalchemy import func

    total = db.query(func.count(KnowledgeChunkDB.id)).scalar() or 0
    by_source = dict(
        db.query(KnowledgeChunkDB.source_type, func.count(KnowledgeChunkDB.id))
        .group_by(KnowledgeChunkDB.source_type)
        .all()
    )
    by_model = dict(
        db.query(KnowledgeChunkDB.embedding_model, func.count(KnowledgeChunkDB.id))
        .group_by(KnowledgeChunkDB.embedding_model)
        .all()
    )
    encoder = describe_encoder()
    expected = encoder["model"]
    stale = sum(count for model, count in by_model.items() if model != expected)
    return {
        "totalChunks": int(total),
        "bySourceType": {k: int(v) for k, v in by_source.items()},
        "byEmbeddingModel": {str(k): int(v) for k, v in by_model.items()},
        "activeEncoder": encoder,
        "staleChunks": int(stale),
        "needsRebuild": stale > 0,
    }

