"""
Hybrid retrieval with Reciprocal Rank Fusion.

The dense and lexical scorers produce scores on incomparable scales — cosine
lives in [0, 1] while BM25 is unbounded and corpus-dependent — so they cannot
simply be added. RRF sidesteps this entirely by fusing *ranks* rather than
scores:

    RRF(d) = Σ_r  1 / (k + rank_r(d))

A document ranked first by either retriever gets a large contribution; one
ranked highly by *both* gets the largest total. The constant ``k`` (default 60,
the value from the original RRF paper) damps the difference between the top few
ranks so that a narrow win at rank 1 does not swamp a strong consensus further
down. RRF is also scale-free and needs no tuning per corpus, which matters here
because the corpus changes every time an instructor uploads material.

After fusion the results are diversified so a single long document cannot
occupy every slot in the context window (see :func:`_diversify`).
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence

from sqlalchemy.orm import Session

from ai.rag.embeddings import embed_text
from ai.rag.vector_store import (
    ScoredChunk,
    StoredChunk,
    get_index,
    tokenize,
)
from core.config import settings

logger = logging.getLogger(__name__)


@dataclass
class RetrievalResult:
    """The outcome of one retrieval call."""

    results: List[ScoredChunk]
    query: str
    candidate_count: int
    latency_ms: float
    dense_used: bool
    lexical_used: bool

    @property
    def top_score(self) -> float:
        return self.results[0].fused_score if self.results else 0.0

    def context_text(self, *, max_chars: int = 6000) -> str:
        """Concatenate retrieved chunks into a numbered grounding context."""
        parts: List[str] = []
        used = 0
        for position, scored in enumerate(self.results, start=1):
            chunk = scored.chunk
            label = chunk.title or chunk.topic or chunk.source_type
            block = f"[{position}] ({label}) {chunk.content}"
            if used + len(block) > max_chars and parts:
                break
            parts.append(block)
            used += len(block)
        return "\n\n".join(parts)

    def citations(self) -> List[Dict[str, object]]:
        return [scored.to_citation() for scored in self.results]

    def to_dict(self) -> Dict[str, object]:
        return {
            "query": self.query,
            "candidateCount": self.candidate_count,
            "resultCount": len(self.results),
            "topScore": round(self.top_score, 4),
            "latencyMs": round(self.latency_ms, 2),
            "denseUsed": self.dense_used,
            "lexicalUsed": self.lexical_used,
            "citations": self.citations(),
        }


def _rank_map(scores: Dict[str, float]) -> Dict[str, int]:
    """Convert a score map into 1-based ranks (highest score = rank 1)."""
    ordered = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    return {chunk_id: rank for rank, (chunk_id, _score) in enumerate(ordered, start=1)}


def _diversify(
    scored: Sequence[ScoredChunk], top_k: int, *, max_per_source: int = 2
) -> List[ScoredChunk]:
    """Cap how many chunks any single source may contribute.

    Without this, a long uploaded PDF chunked into 40 pieces reliably fills the
    entire context window with near-duplicate passages from one section, and the
    generated lesson inherits that narrowness. Relaxes the cap only if there is
    not enough diversity in the corpus to fill ``top_k``.
    """
    selected: List[ScoredChunk] = []
    per_source: Dict[str, int] = {}
    overflow: List[ScoredChunk] = []

    for item in scored:
        key = f"{item.chunk.source_type}:{item.chunk.source_id or item.chunk.id}"
        if per_source.get(key, 0) < max_per_source:
            selected.append(item)
            per_source[key] = per_source.get(key, 0) + 1
        else:
            overflow.append(item)
        if len(selected) >= top_k:
            return selected

    # Backfill from the overflow if diversity alone could not fill the window.
    for item in overflow:
        if len(selected) >= top_k:
            break
        selected.append(item)
    return selected


def retrieve(
    db: Session,
    query: str,
    *,
    module_code: Optional[str] = None,
    topic: Optional[str] = None,
    top_k: Optional[int] = None,
    candidate_k: Optional[int] = None,
    source_types: Optional[Sequence[str]] = None,
) -> RetrievalResult:
    """Retrieve the most relevant corpus chunks for ``query``."""
    started = time.perf_counter()
    top_k = top_k or settings.RAG_TOP_K
    candidate_k = candidate_k or settings.RAG_CANDIDATE_K
    rrf_k = settings.RAG_RRF_K

    index = get_index(db)
    if index.document_count == 0:
        return RetrievalResult(
            results=[],
            query=query,
            candidate_count=0,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            dense_used=False,
            lexical_used=False,
        )

    candidates = index.filter_candidates(
        module_code=module_code, topic=topic, source_types=source_types
    )
    if not candidates:
        return RetrievalResult(
            results=[],
            query=query,
            candidate_count=0,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            dense_used=False,
            lexical_used=False,
        )

    # ── Score with both retrievers ───────────────────────────────────────────
    query_tokens = tokenize(query)
    lexical_scores = index.bm25_scores(query_tokens, candidates)

    dense_scores: Dict[str, float] = {}
    try:
        query_vector = embed_text(query)
        dense_scores = index.dense_scores(query_vector, candidates)
    except Exception as exc:  # noqa: BLE001 - lexical alone is still useful
        logger.warning("Dense retrieval unavailable (%s); using BM25 only", exc)

    dense_ranks = _rank_map(dense_scores)
    lexical_ranks = _rank_map(lexical_scores)

    # ── Reciprocal Rank Fusion ───────────────────────────────────────────────
    by_id: Dict[str, StoredChunk] = {c.id: c for c in candidates}
    fused: Dict[str, ScoredChunk] = {}
    for chunk_id in set(dense_ranks) | set(lexical_ranks):
        chunk = by_id.get(chunk_id)
        if chunk is None:
            continue
        score = 0.0
        dense_rank = dense_ranks.get(chunk_id)
        lexical_rank = lexical_ranks.get(chunk_id)
        if dense_rank is not None:
            score += 1.0 / (rrf_k + dense_rank)
        if lexical_rank is not None:
            score += 1.0 / (rrf_k + lexical_rank)
        fused[chunk_id] = ScoredChunk(
            chunk=chunk,
            dense_score=dense_scores.get(chunk_id, 0.0),
            lexical_score=lexical_scores.get(chunk_id, 0.0),
            fused_score=score,
            dense_rank=dense_rank,
            lexical_rank=lexical_rank,
        )

    ranked = sorted(fused.values(), key=lambda s: s.fused_score, reverse=True)[
        :candidate_k
    ]

    # If neither retriever matched anything (e.g. a topic name absent from all
    # material), fall back to the topic-filtered chunks in corpus order so the
    # generator still has *something* on-topic to ground against.
    if not ranked:
        ranked = [
            ScoredChunk(chunk=chunk, fused_score=0.0) for chunk in candidates[:candidate_k]
        ]

    results = _diversify(ranked, top_k)

    return RetrievalResult(
        results=results,
        query=query,
        candidate_count=len(candidates),
        latency_ms=(time.perf_counter() - started) * 1000.0,
        dense_used=bool(dense_scores),
        lexical_used=bool(lexical_scores),
    )


def build_gap_query(
    topic: str,
    *,
    module_name: Optional[str] = None,
    missed_questions: Optional[Sequence[str]] = None,
    wrong_answers: Optional[Sequence[str]] = None,
) -> str:
    """Compose a retrieval query from a diagnosed skill gap.

    Including the text of the questions the student actually got wrong makes
    retrieval markedly sharper than the topic name alone: "Normalization" is a
    broad query, whereas "Normalization — which normal form eliminates
    transitive dependencies" pulls the specific passage that addresses the
    misconception.
    """
    parts: List[str] = [topic]
    if module_name:
        parts.append(module_name)
    for question in (missed_questions or [])[:4]:
        if question:
            parts.append(question)
    for answer in (wrong_answers or [])[:4]:
        if answer:
            parts.append(str(answer))
    return " ".join(parts)
