"""
Document chunking for the RAG corpus.

Splits course material into retrieval units that are large enough to carry a
complete idea but small enough that a retrieved chunk is mostly *relevant*
rather than mostly padding.

Strategy: recursive splitting on progressively finer separators (blank line →
newline → sentence → word), packing sentences up to the token budget with a
configurable overlap. Overlap matters because a definition frequently straddles
a boundary; without it, the sentence that names a concept and the sentence that
explains it can land in different chunks and neither retrieves well.

Token counting uses a whitespace/punctuation word count rather than a real BPE
tokenizer. That keeps the module dependency-free; the budget is a retrieval
heuristic, not a hard model limit, so an approximate count is sufficient.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional

# Sentence-boundary heuristic that avoids splitting on common abbreviations and
# decimal numbers ("e.g.", "3.5", "Fig. 2").
_SENTENCE_END = re.compile(
    r"(?<![A-Z])(?<!\b[A-Za-z])(?<!\be\.g)(?<!\bi\.e)(?<!\betc)(?<!\bFig)(?<!\bvs)"
    r"(?<!\d)[.!?]+[\s]+(?=[A-Z(\[])"
)
_WORD = re.compile(r"[A-Za-z0-9_']+")
_WHITESPACE_RUN = re.compile(r"[ \t]{2,}")


@dataclass
class Chunk:
    """One retrievable unit of text."""

    content: str
    token_count: int
    index: int
    heading: Optional[str] = None


def count_tokens(text: str) -> int:
    """Approximate token count (word-based)."""
    return len(_WORD.findall(text or ""))


def clean_text(text: str) -> str:
    """Normalise whitespace while preserving paragraph structure."""
    if not text:
        return ""
    # Normalise line endings and collapse runs of blank lines to exactly one.
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = _WHITESPACE_RUN.sub(" ", text)
    return text.strip()


def split_sentences(text: str) -> List[str]:
    """Split a paragraph into sentences, never returning empty fragments."""
    if not text:
        return []
    parts = _SENTENCE_END.split(text)
    sentences = [part.strip() for part in parts if part and part.strip()]
    return sentences or [text.strip()]


def _looks_like_heading(line: str) -> bool:
    """Detect a section heading so chunks can be labelled with their context."""
    stripped = line.strip()
    if not stripped or len(stripped) > 90:
        return False
    if stripped.startswith("#"):
        return True
    # "3.2 Normalization" / "Chapter 4:" / an ALL-CAPS or Title Case short line
    if re.match(r"^(chapter|section|unit|lecture|topic|part)\b", stripped, re.I):
        return True
    if re.match(r"^\d+(\.\d+)*[.)]?\s+\S", stripped) and not stripped.endswith("."):
        return True
    if stripped.isupper() and len(stripped.split()) <= 10:
        return True

    # Title Case headings ("Third Normal Form", "Graph Traversal Algorithms") —
    # by far the most common form in lecture notes, and missed entirely by the
    # rules above. Require a short, unpunctuated line whose alphabetic words are
    # mostly capitalised, so an ordinary short sentence is not misread as one.
    if len(stripped) > 60 or stripped.endswith((".", "!", "?", ",", ";")):
        return False
    words = [w for w in stripped.rstrip(":").split() if w[:1].isalpha()]
    if not 1 < len(words) <= 8:
        return False
    capitalised = sum(1 for w in words if w[:1].isupper())
    return capitalised / len(words) >= 0.6


def chunk_text(
    text: str,
    *,
    max_tokens: int = 180,
    overlap_tokens: int = 40,
    min_tokens: int = 20,
) -> List[Chunk]:
    """Split ``text`` into overlapping chunks of roughly ``max_tokens`` words.

    ``min_tokens`` chunks are merged forward rather than emitted, so a stray
    heading or one-line paragraph never becomes its own retrieval unit — such
    chunks match everything weakly and crowd out real content.
    """
    cleaned = clean_text(text)
    if not cleaned:
        return []

    overlap_tokens = max(0, min(overlap_tokens, max_tokens // 2))

    # ── Pass 1: paragraphs, tracking the most recent heading ─────────────────
    blocks: List[tuple[str, Optional[str]]] = []
    current_heading: Optional[str] = None
    for raw_block in cleaned.split("\n\n"):
        block = raw_block.strip()
        if not block:
            continue
        lines = block.split("\n")
        # A block whose first line is a heading contributes that heading, and
        # the remainder (if any) becomes body text.
        if _looks_like_heading(lines[0]):
            current_heading = lines[0].lstrip("#").strip()
            remainder = "\n".join(lines[1:]).strip()
            if remainder:
                blocks.append((remainder, current_heading))
            continue
        blocks.append((block, current_heading))

    # ── Pass 2: pack sentences into chunks ───────────────────────────────────
    chunks: List[Chunk] = []
    buffer: List[str] = []
    buffer_tokens = 0
    buffer_heading: Optional[str] = None

    def flush() -> None:
        nonlocal buffer, buffer_tokens, buffer_heading
        if not buffer:
            return
        content = " ".join(buffer).strip()
        if content:
            chunks.append(
                Chunk(
                    content=content,
                    token_count=count_tokens(content),
                    index=len(chunks),
                    heading=buffer_heading,
                )
            )
        # Carry the tail of this chunk into the next one for overlap.
        if overlap_tokens > 0 and buffer:
            tail: List[str] = []
            tail_tokens = 0
            for sentence in reversed(buffer):
                sentence_tokens = count_tokens(sentence)
                if tail_tokens + sentence_tokens > overlap_tokens and tail:
                    break
                tail.insert(0, sentence)
                tail_tokens += sentence_tokens
            buffer = tail
            buffer_tokens = tail_tokens
        else:
            buffer = []
            buffer_tokens = 0

    for block, heading in blocks:
        if buffer_heading is None:
            buffer_heading = heading
        for sentence in split_sentences(block):
            sentence_tokens = count_tokens(sentence)

            # A single sentence longer than the budget is split on word count
            # rather than being emitted as an oversized chunk.
            if sentence_tokens > max_tokens:
                flush()
                buffer_heading = heading
                words = sentence.split()
                step = max_tokens - overlap_tokens or max_tokens
                for start in range(0, len(words), step):
                    piece = " ".join(words[start : start + max_tokens])
                    if count_tokens(piece) >= min_tokens or not chunks:
                        chunks.append(
                            Chunk(
                                content=piece,
                                token_count=count_tokens(piece),
                                index=len(chunks),
                                heading=heading,
                            )
                        )
                continue

            if buffer_tokens + sentence_tokens > max_tokens and buffer:
                flush()
                buffer_heading = heading
            buffer.append(sentence)
            buffer_tokens += sentence_tokens

    # Final flush without carrying overlap forward.
    if buffer:
        content = " ".join(buffer).strip()
        if content:
            # Merge a too-small trailing remnant into the previous chunk.
            if chunks and count_tokens(content) < min_tokens:
                previous = chunks[-1]
                merged = f"{previous.content} {content}".strip()
                chunks[-1] = Chunk(
                    content=merged,
                    token_count=count_tokens(merged),
                    index=previous.index,
                    heading=previous.heading,
                )
            else:
                chunks.append(
                    Chunk(
                        content=content,
                        token_count=count_tokens(content),
                        index=len(chunks),
                        heading=buffer_heading,
                    )
                )

    return chunks
