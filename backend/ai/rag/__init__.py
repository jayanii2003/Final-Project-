"""
Retrieval-Augmented Generation for skill-gap remediation.

Pipeline
--------
``ingest``     course materials, questions and learning outcomes → chunks
``embeddings`` chunk text → dense vector (pluggable backend)
``vector_store`` persistence + cosine / BM25 scoring over the corpus
``retriever``  hybrid dense+lexical retrieval fused with RRF
``generator``  grounded micro-lesson synthesis (LLM, or extractive fallback)

Every generated lesson carries citations back to the chunks that grounded it,
so an instructor can audit what the system taught a student and from where.
"""

from ai.rag.chunker import chunk_text
from ai.rag.embeddings import embed_text, embed_batch, get_encoder_info
from ai.rag.generator import generate_micro_lesson
from ai.rag.retriever import retrieve

__all__ = [
    "chunk_text",
    "embed_text",
    "embed_batch",
    "get_encoder_info",
    "generate_micro_lesson",
    "retrieve",
]
