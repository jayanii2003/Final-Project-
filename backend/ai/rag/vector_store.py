"""
Vector store over the ``knowledge_chunks`` table.

Rather than pulling in FAISS/Chroma — an extra native dependency and a second
copy of the data to keep consistent — the corpus lives in the application
database and is scored in-process. For a course-material corpus (hundreds to
low tens of thousands of chunks, filtered by module and topic before scoring)
an exact scan is both fast enough and *exact*, whereas an ANN index would trade
accuracy for a speedup we do not need at this scale.

Two scorers:

``cosine``
    Dense similarity against the query embedding.

``BM25``
    Okapi BM25 lexical relevance. Retained alongside the dense scorer because
    the two fail differently: BM25 nails exact terminology ("3NF", "ACID") that
    a hashed or even a neural embedding can blur, while the dense scorer
    handles paraphrase. The retriever fuses both.

A small in-process cache keyed on the corpus fingerprint avoids re-reading and
re-parsing every chunk on each query; it invalidates automatically when chunks
are added, changed or removed.
"""

from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from ai.rag.embeddings import (
    HASHING_MODEL_NAME,
    cosine_similarity,
    deserialize_vector,
    get_encoder_info,
)
from models.domain import KnowledgeChunkDB

logger = logging.getLogger(__name__)

_WORD = re.compile(r"[a-z0-9']+")

# BM25 parameters. k1 controls term-frequency saturation, b controls
# length normalisation; these are the standard Okapi defaults.
BM25_K1 = 1.5
BM25_B = 0.75


def tokenize(text: str) -> List[str]:
    return _WORD.findall((text or "").lower())


@dataclass
class StoredChunk:
    """An in-memory view of one corpus chunk."""

    id: str
    content: str
    topic: Optional[str]
    module_code: Optional[str]
    title: Optional[str]
    source_type: str
    source_id: Optional[str]
    vector: List[float] = field(default_factory=list)
    embedding_model: Optional[str] = None
    tokens: List[str] = field(default_factory=list)
    term_frequencies: Counter = field(default_factory=Counter)

    @property
    def length(self) -> int:
        return len(self.tokens)


@dataclass
class ScoredChunk:
    """A chunk with its retrieval scores."""

    chunk: StoredChunk
    dense_score: float = 0.0
    lexical_score: float = 0.0
    fused_score: float = 0.0
    dense_rank: Optional[int] = None
    lexical_rank: Optional[int] = None

    def to_citation(self) -> Dict[str, object]:
        return {
            "chunkId": self.chunk.id,
            "title": self.chunk.title,
            "topic": self.chunk.topic,
            "moduleCode": self.chunk.module_code,
            "sourceType": self.chunk.source_type,
            "sourceId": self.chunk.source_id,
            "score": round(self.fused_score, 4),
            "excerpt": (
                self.chunk.content[:240] + "…"
                if len(self.chunk.content) > 240
                else self.chunk.content
            ),
        }


class CorpusIndex:
    """Loaded, tokenised corpus plus the BM25 statistics it needs."""

    def __init__(self, chunks: Sequence[StoredChunk]) -> None:
        self.chunks: List[StoredChunk] = list(chunks)
        self.document_frequency: Counter = Counter()
        for chunk in self.chunks:
            for term in set(chunk.tokens):
                self.document_frequency[term] += 1
        self.document_count = len(self.chunks)
        self.average_length = (
            sum(chunk.length for chunk in self.chunks) / self.document_count
            if self.document_count
            else 0.0
        )

    # ── Scoring ──────────────────────────────────────────────────────────────

    def bm25_scores(
        self, query_tokens: Sequence[str], candidates: Sequence[StoredChunk]
    ) -> Dict[str, float]:
        """Okapi BM25 score per candidate chunk id."""
        if not query_tokens or not candidates or self.document_count == 0:
            return {}
        avg_len = self.average_length or 1.0
        scores: Dict[str, float] = {}
        query_counts = Counter(query_tokens)

        for chunk in candidates:
            score = 0.0
            for term, query_count in query_counts.items():
                tf = chunk.term_frequencies.get(term, 0)
                if tf == 0:
                    continue
                df = self.document_frequency.get(term, 0)
                # Probabilistic IDF with the +0.5 smoothing that keeps the value
                # positive even for a term appearing in most documents.
                idf = math.log(
                    1.0 + (self.document_count - df + 0.5) / (df + 0.5)
                )
                denominator = tf + BM25_K1 * (
                    1.0 - BM25_B + BM25_B * (chunk.length / avg_len)
                )
                score += idf * (tf * (BM25_K1 + 1.0)) / denominator * query_count
            if score > 0.0:
                scores[chunk.id] = score
        return scores

    def dense_scores(
        self, query_vector: Sequence[float], candidates: Sequence[StoredChunk]
    ) -> Dict[str, float]:
        """Cosine similarity per candidate chunk id.

        Chunks embedded by a different model (or with no embedding) are skipped
        rather than scored against an incompatible vector space.
        """
        if not query_vector or not candidates:
            return {}
        expected_model = get_encoder_info()["model"]
        expected_dim = len(query_vector)
        scores: Dict[str, float] = {}
        mismatched = 0
        for chunk in candidates:
            if not chunk.vector:
                continue
            if chunk.embedding_model and chunk.embedding_model != expected_model:
                mismatched += 1
                continue
            if len(chunk.vector) != expected_dim:
                mismatched += 1
                continue
            similarity = cosine_similarity(query_vector, chunk.vector)
            if similarity > 0.0:
                scores[chunk.id] = similarity
        if mismatched:
            logger.debug(
                "Skipped %d chunk(s) embedded with a different model/dimension; "
                "re-run corpus ingestion to re-embed them.",
                mismatched,
            )
        return scores

    def filter_candidates(
        self,
        *,
        module_code: Optional[str] = None,
        topic: Optional[str] = None,
        source_types: Optional[Sequence[str]] = None,
    ) -> List[StoredChunk]:
        """Narrow the corpus before scoring.

        Filters are applied as *preferences*, not hard constraints: if the topic
        filter leaves nothing, we widen to the module, then to everything. A
        student with a gap in a topic that has no dedicated material should
        still get a lesson grounded in the module's other material rather than
        an empty result.
        """
        pool = self.chunks
        if source_types:
            allowed = set(source_types)
            filtered = [c for c in pool if c.source_type in allowed]
            pool = filtered or pool

        if module_code:
            module_matches = [
                c for c in pool
                if (c.module_code or "").upper() == module_code.upper()
            ]
        else:
            module_matches = list(pool)

        if topic:
            topic_lower = topic.lower()
            topic_matches = [
                c for c in module_matches
                if c.topic and c.topic.lower() == topic_lower
            ]
            if topic_matches:
                return topic_matches
            # Loosen to a substring match on topic or title.
            partial = [
                c for c in module_matches
                if (c.topic and topic_lower in c.topic.lower())
                or (c.title and topic_lower in c.title.lower())
            ]
            if partial:
                return partial

        return module_matches or list(pool)


# ── Cache ────────────────────────────────────────────────────────────────────

class _IndexCache:
    """Fingerprint-keyed cache of the loaded corpus."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._index: Optional[CorpusIndex] = None
        self._fingerprint: Optional[Tuple] = None
        self._loaded_at: float = 0.0

    def get(self, db: Session) -> CorpusIndex:
        fingerprint = self._compute_fingerprint(db)
        with self._lock:
            if self._index is not None and self._fingerprint == fingerprint:
                return self._index
            index = self._load(db)
            self._index = index
            self._fingerprint = fingerprint
            self._loaded_at = time.time()
            logger.info("RAG corpus index loaded: %d chunk(s)", index.document_count)
            return index

    def invalidate(self) -> None:
        with self._lock:
            self._index = None
            self._fingerprint = None

    @property
    def stats(self) -> Dict[str, object]:
        return {
            "loaded": self._index is not None,
            "chunkCount": self._index.document_count if self._index else 0,
            "loadedAt": self._loaded_at or None,
        }

    @staticmethod
    def _compute_fingerprint(db: Session) -> Tuple:
        """Cheap change-detection: row count plus the latest timestamp.

        Catches inserts, deletes and updates without reading chunk bodies.
        """
        row = db.query(
            func.count(KnowledgeChunkDB.id),
            func.max(KnowledgeChunkDB.created_at),
            func.max(KnowledgeChunkDB.id),
        ).one()
        return (row[0], row[1], row[2])

    @staticmethod
    def _load(db: Session) -> CorpusIndex:
        rows = db.query(KnowledgeChunkDB).all()
        chunks: List[StoredChunk] = []
        for row in rows:
            tokens = tokenize(row.content)
            chunks.append(
                StoredChunk(
                    id=row.id,
                    content=row.content,
                    topic=row.topic,
                    module_code=row.module_code,
                    title=row.title,
                    source_type=row.source_type or "material",
                    source_id=row.source_id,
                    vector=deserialize_vector(row.embedding),
                    embedding_model=row.embedding_model or HASHING_MODEL_NAME,
                    tokens=tokens,
                    term_frequencies=Counter(tokens),
                )
            )
        return CorpusIndex(chunks)


_cache = _IndexCache()


def get_index(db: Session) -> CorpusIndex:
    """Load (or reuse) the corpus index for this database."""
    return _cache.get(db)


def invalidate_index() -> None:
    """Force a reload on the next query — call after ingesting chunks."""
    _cache.invalidate()


def index_stats() -> Dict[str, object]:
    return _cache.stats
