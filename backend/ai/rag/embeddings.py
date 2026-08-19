"""
Text embedding with a pluggable backend.

Two encoders, selected by ``RAG_EMBEDDING_BACKEND``:

``hashing`` (default, always available)
    A feature-hashing encoder: word unigrams, word bigrams and character
    4-grams are hashed into a fixed-dimensional vector with signed buckets,
    weighted by sublinear term frequency, then L2-normalised.

    This is not a neural sentence embedding and does not capture synonymy. What
    it *does* give — deterministically, offline, with zero model download and
    sub-millisecond latency — is robust lexical/morphological similarity:
    character 4-grams make it tolerant of inflection and typos ("normalise" vs
    "normalization"), and bigrams capture short phrases. Paired with the BM25
    lexical scorer in the retriever, it is a genuinely effective retrieval
    signal for a course-material corpus, where the vocabulary of a query
    (a topic name) overlaps heavily with the vocabulary of the answer.

``sentence-transformers``
    True dense semantic embeddings, used when the package is installed. Better
    at synonymy; costs a model download and ~10× the latency.

``auto`` prefers sentence-transformers when importable, else hashing.

Dimensionality is fixed by ``RAG_EMBEDDING_DIM`` for the hashing encoder and by
the model for sentence-transformers. Vectors of differing dimension are never
compared: the store records which model produced each vector and the retriever
skips mismatches rather than silently returning garbage similarities.
"""

from __future__ import annotations

import base64
import hashlib
import logging
import math
import re
import threading
from collections import Counter
from typing import Any, Dict, List, Optional, Sequence

from core.config import settings

logger = logging.getLogger(__name__)

_WORD = re.compile(r"[a-z0-9']+")

HASHING_MODEL_NAME = "aeg-hashing-v1"

# Very common English words carry no retrieval signal but do inflate similarity
# between unrelated chunks, so they are dropped before hashing.
_STOPWORDS = frozenset(
    """
    a an and are as at be been being but by can could did do does doing for from
    had has have having he her hers him his how i if in into is it its itself me
    my of on once only or other our ours out over own same she should so some
    such than that the their theirs them then there these they this those to too
    under until up very was we were what when where which while who whom why
    will with would you your yours
    """.split()
)


def _tokenize(text: str) -> List[str]:
    """Lowercase word tokens with stopwords removed."""
    return [w for w in _WORD.findall((text or "").lower()) if w not in _STOPWORDS]


def _char_ngrams(word: str, n: int = 4) -> List[str]:
    """Character n-grams of a word, boundary-padded.

    Padding with '<'/'>' means the start and end of a word are distinguishable,
    so "ion>" (a suffix) does not collide with "iona" (mid-word).
    """
    if len(word) < 3:
        return []
    padded = f"<{word}>"
    if len(padded) <= n:
        return [padded]
    return [padded[i : i + n] for i in range(len(padded) - n + 1)]


def _bucket(token: str, dim: int) -> tuple[int, float]:
    """Hash a token to ``(index, sign)`` using the signed hashing trick.

    Signed hashing makes hash collisions cancel in expectation rather than
    always adding, which keeps the inner product an unbiased estimator of the
    true (unhashed) inner product.
    """
    digest = hashlib.blake2b(token.encode("utf-8"), digest_size=8).digest()
    value = int.from_bytes(digest, "big")
    index = value % dim
    sign = 1.0 if (value >> 63) & 1 else -1.0
    return index, sign


class HashingEncoder:
    """Deterministic feature-hashing encoder."""

    model_name = HASHING_MODEL_NAME

    # Relative contribution of each feature family.
    UNIGRAM_WEIGHT = 1.0
    BIGRAM_WEIGHT = 0.7
    CHARGRAM_WEIGHT = 0.45

    def __init__(self, dim: Optional[int] = None) -> None:
        self.dim = int(dim or settings.RAG_EMBEDDING_DIM) or 384

    def encode(self, text: str) -> List[float]:
        words = _tokenize(text)
        if not words:
            return [0.0] * self.dim

        features: Counter[str] = Counter()
        for word in words:
            features[f"w:{word}"] += self.UNIGRAM_WEIGHT
            for gram in _char_ngrams(word):
                features[f"c:{gram}"] += self.CHARGRAM_WEIGHT
        for left, right in zip(words, words[1:]):
            features[f"b:{left}_{right}"] += self.BIGRAM_WEIGHT

        vector = [0.0] * self.dim
        for token, raw_weight in features.items():
            # Sublinear TF: the 20th occurrence of a word says far less than the
            # 2nd, so raw counts would let a repeated term dominate the vector.
            weight = 1.0 + math.log(raw_weight) if raw_weight > 1.0 else raw_weight
            index, sign = _bucket(token, self.dim)
            vector[index] += sign * weight

        norm = math.sqrt(sum(v * v for v in vector))
        if norm == 0.0:
            return vector
        return [v / norm for v in vector]

    def encode_batch(self, texts: Sequence[str]) -> List[List[float]]:
        return [self.encode(text) for text in texts]


class SentenceTransformerEncoder:
    """Dense semantic encoder backed by sentence-transformers."""

    def __init__(self, model_name: str) -> None:
        import os  # noqa: PLC0415

        from sentence_transformers import SentenceTransformer  # noqa: PLC0415

        # Load from the local cache first.
        #
        # By default the Hub client revalidates every model file over the network
        # on each load — roughly 25 HTTP round trips even when the weights are
        # already cached. That added ~20s to startup and, worse, made the service
        # dependent on reaching huggingface.co simply to boot. Setting
        # HF_HUB_OFFLINE for the cache-only attempt skips all of it; if the model
        # genuinely is not cached yet, we clear the flag and download once.
        previous = os.environ.get("HF_HUB_OFFLINE")
        os.environ["HF_HUB_OFFLINE"] = "1"
        try:
            self._model = SentenceTransformer(model_name)
            logger.debug("Loaded %s from the local cache", model_name)
        except Exception:  # noqa: BLE001 - not cached, or cache incomplete
            if previous is None:
                os.environ.pop("HF_HUB_OFFLINE", None)
            else:
                os.environ["HF_HUB_OFFLINE"] = previous
            logger.info(
                "Downloading embedding model %s (first run only)…", model_name
            )
            self._model = SentenceTransformer(model_name)
        finally:
            # Leave the environment as we found it either way.
            if previous is None:
                os.environ.pop("HF_HUB_OFFLINE", None)
            else:
                os.environ["HF_HUB_OFFLINE"] = previous

        self.model_name = f"st:{model_name}"
        # `get_sentence_embedding_dimension` was renamed to
        # `get_embedding_dimension`; prefer the new name and fall back so the
        # encoder keeps working on both sides of that release.
        get_dim = getattr(
            self._model,
            "get_embedding_dimension",
            None,
        ) or self._model.get_sentence_embedding_dimension
        self.dim = int(get_dim())

    def encode(self, text: str) -> List[float]:
        vector = self._model.encode(
            text or "", normalize_embeddings=True, show_progress_bar=False
        )
        return [float(v) for v in vector]

    def encode_batch(self, texts: Sequence[str]) -> List[List[float]]:
        if not texts:
            return []
        vectors = self._model.encode(
            list(texts), normalize_embeddings=True, show_progress_bar=False
        )
        return [[float(v) for v in row] for row in vectors]


# ── Encoder resolution (lazy, thread-safe, cached) ───────────────────────────

_encoder: Optional[Any] = None
_encoder_lock = threading.Lock()


def get_encoder() -> Any:
    """Return the active encoder, constructing it on first use."""
    global _encoder
    if _encoder is not None:
        return _encoder
    with _encoder_lock:
        if _encoder is not None:
            return _encoder

        backend = settings.RAG_EMBEDDING_BACKEND.strip().lower()
        if backend in {"auto", "sentence-transformers", "st"}:
            try:
                _encoder = SentenceTransformerEncoder(settings.RAG_EMBEDDING_MODEL)
                logger.info(
                    "RAG embeddings: sentence-transformers (%s, dim=%d)",
                    settings.RAG_EMBEDDING_MODEL,
                    _encoder.dim,
                )
                return _encoder
            except Exception as exc:  # noqa: BLE001
                if backend != "auto":
                    logger.warning(
                        "sentence-transformers backend requested but unavailable (%s); "
                        "falling back to the hashing encoder",
                        exc,
                    )
                else:
                    logger.info(
                        "sentence-transformers not available; using the hashing encoder"
                    )

        _encoder = HashingEncoder()
        logger.info("RAG embeddings: hashing encoder (dim=%d)", _encoder.dim)
        return _encoder


def reset_encoder() -> None:
    """Drop the cached encoder — used by tests that switch backends."""
    global _encoder
    with _encoder_lock:
        _encoder = None


def warm_encoder_async() -> Optional[threading.Thread]:
    """Load the encoder on a background thread.

    Constructing a sentence-transformers model costs ~18 seconds (importing
    torch, then building the model). Doing it inline at startup delays the
    server accepting connections; doing it purely on demand pushes that delay
    onto the first user who triggers retrieval — measured at 19s for the first
    corpus search, which is unacceptable inside a request.

    Warming it in the background gives neither penalty: the server is ready
    immediately, and the model is almost always loaded before anyone can
    authenticate and reach a retrieval path. :func:`get_encoder` holds a lock, so
    a request arriving mid-warm simply waits for the same instance rather than
    starting a second load.

    Returns the thread (useful in tests), or ``None`` when the encoder is already
    loaded or the configured backend needs no warming.
    """
    if _encoder is not None:
        return None
    if expected_model_name() == HASHING_MODEL_NAME:
        return None  # instant to construct; nothing to warm

    def _warm() -> None:
        try:
            get_encoder()
        except Exception:  # noqa: BLE001 - get_encoder already falls back
            logger.debug("Background encoder warm-up failed", exc_info=True)

    thread = threading.Thread(
        target=_warm, name="aeg-embedding-warmup", daemon=True
    )
    thread.start()
    return thread


def embed_text(text: str) -> List[float]:
    return get_encoder().encode(text or "")


def embed_batch(texts: Sequence[str]) -> List[List[float]]:
    return get_encoder().encode_batch(list(texts))


def get_encoder_info() -> Dict[str, Any]:
    """Encoder metadata, surfaced on the admin panel and stored per chunk.

    Constructs the encoder if it is not already loaded. Use
    :func:`describe_encoder` when you only need the *identity* of the encoder and
    must not pay that cost.
    """
    encoder = get_encoder()
    return {
        "model": encoder.model_name,
        "dimension": encoder.dim,
        "semantic": not isinstance(encoder, HashingEncoder),
    }


def encoder_is_loaded() -> bool:
    return _encoder is not None


def expected_model_name() -> str:
    """The model name the active configuration will produce — without loading it.

    Loading sentence-transformers costs ~18 seconds (importing torch, then
    building the model). Anything that merely needs to *compare* the configured
    encoder against the model recorded on stored chunks — the staleness check on
    every startup, the admin health panel — must not trigger that. Availability
    is probed with ``find_spec``, which does not import the package.
    """
    if _encoder is not None:
        return _encoder.model_name

    backend = settings.RAG_EMBEDDING_BACKEND.strip().lower()
    if backend in {"auto", "sentence-transformers", "st"}:
        import importlib.util  # noqa: PLC0415

        if importlib.util.find_spec("sentence_transformers") is not None:
            return f"st:{settings.RAG_EMBEDDING_MODEL}"
        if backend != "auto":
            # Explicitly requested but unavailable — the loader will fall back.
            return HASHING_MODEL_NAME
    return HASHING_MODEL_NAME


def describe_encoder() -> Dict[str, Any]:
    """Encoder identity without forcing it to load."""
    if _encoder is not None:
        return {**get_encoder_info(), "loaded": True}
    name = expected_model_name()
    semantic = name.startswith("st:")
    return {
        "model": name,
        # For a not-yet-loaded sentence-transformers model the true dimension is
        # only known after loading; report the configured value.
        "dimension": settings.RAG_EMBEDDING_DIM if not semantic else None,
        "semantic": semantic,
        "loaded": False,
    }


# ── Vector (de)serialisation ─────────────────────────────────────────────────

def serialize_vector(vector: Sequence[float]) -> str:
    """Pack a float vector into base64 float32 for compact DB storage.

    float32 halves the storage versus float64 and costs ~1e-7 relative
    precision — utterly irrelevant for cosine ranking.
    """
    import struct

    packed = struct.pack(f"<{len(vector)}f", *[float(v) for v in vector])
    return base64.b64encode(packed).decode("ascii")


def deserialize_vector(encoded: Optional[str]) -> List[float]:
    """Inverse of :func:`serialize_vector`."""
    if not encoded:
        return []
    import struct

    try:
        raw = base64.b64decode(encoded)
    except Exception:  # noqa: BLE001
        return []
    count = len(raw) // 4
    if count == 0:
        return []
    return list(struct.unpack(f"<{count}f", raw[: count * 4]))


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    """Cosine similarity, tolerant of unnormalised input and length mismatch."""
    if not left or not right or len(left) != len(right):
        return 0.0
    dot = 0.0
    left_norm = 0.0
    right_norm = 0.0
    for a, b in zip(left, right):
        dot += a * b
        left_norm += a * a
        right_norm += b * b
    if left_norm <= 0.0 or right_norm <= 0.0:
        return 0.0
    return dot / math.sqrt(left_norm * right_norm)
