"""
TypingDNA integration — keystroke-dynamics enrolment and verification.

Two providers sit behind one interface:

``TypingDNACloudProvider``
    Talks to the real TypingDNA REST API (``/auto``, ``/verify``, ``/save``,
    ``/user``) using HTTP Basic auth with the API key/secret pair. Used whenever
    ``TYPINGDNA_API_KEY``/``TYPINGDNA_API_SECRET`` are configured *and* the
    client supplied a genuine SDK-produced typing pattern.

``LocalBiometricProvider``
    A self-contained keystroke-dynamics matcher used when no credentials are
    configured, or when the browser could not load the TypingDNA SDK. It builds
    a feature vector from dwell/flight distributions and scores a candidate
    against the enrolled baseline using a z-score distance. This is a genuine
    behavioural-biometric comparison — not a stub — but it is *not* TypingDNA,
    and every response is labelled with which provider produced it so the UI
    and the audit log never overstate the assurance level.

    **Known limitation, measured.** The comparison is *distributional*: it uses
    means, medians, standard deviations and coefficients of variation of dwell
    and flight times. It separates typists whose timing distributions differ —
    a slow deliberate typist scores 7/100 against a fast one's baseline — but it
    is blind to the *order* in which those timings occur. Two samples drawn from
    the same dwell/flight ranges in a different sequence score ~99, i.e. as the
    same person. Distinguishing those requires per-digraph comparison of a known
    phrase, which is exactly what TypingDNA's same-text mode provides and why the
    cloud provider is worth configuring for high-stakes verification.

The router (:func:`get_provider`) picks per call, so a deployment can add
TypingDNA credentials later with no code change.
"""

from __future__ import annotations

import asyncio
import logging
import math
import statistics
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from core.config import settings

logger = logging.getLogger(__name__)

# A TypingDNA pattern is a long comma/pipe-delimited numeric string produced by
# their JS SDK. We only forward strings that plausibly match that shape.
_MIN_TYPINGDNA_PATTERN_LEN = 40


@dataclass
class BiometricResult:
    """Outcome of an enrolment or verification call."""

    action: str                 # enrol | verify | skipped
    provider: str               # typingdna | local | none
    success: bool
    score: float = 0.0          # 0-100 similarity
    threshold: float = 0.0
    verified: bool = False
    enrolment_count: int = 0
    enrolled: bool = False
    message: str = ""
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action,
            "provider": self.provider,
            "success": self.success,
            "score": round(self.score, 2),
            "threshold": self.threshold,
            "verified": self.verified,
            "enrolmentCount": self.enrolment_count,
            "enrolled": self.enrolled,
            "message": self.message,
        }


def looks_like_typingdna_pattern(pattern: Optional[str]) -> bool:
    """Heuristic: does this string look like an SDK-produced typing pattern?"""
    if not pattern or not isinstance(pattern, str):
        return False
    if len(pattern) < _MIN_TYPINGDNA_PATTERN_LEN:
        return False
    # TypingDNA patterns are digits, commas, pipes, dots and minus signs only.
    allowed = set("0123456789,|.-")
    return all(ch in allowed for ch in pattern.strip())


# ── Feature extraction (shared by the local provider and the analyzer) ───────

def extract_feature_vector(keystroke_events: Sequence[Dict[str, Any]]) -> List[float]:
    """Reduce raw keystroke events to a fixed-length behavioural feature vector.

    Features (10 dimensions):
        0 mean dwell, 1 stdev dwell, 2 median dwell,
        3 mean flight, 4 stdev flight, 5 median flight,
        6 backspace ratio, 7 keys/second,
        8 dwell coefficient of variation, 9 flight coefficient of variation

    Coefficients of variation are included because they are scale-invariant:
    they capture *rhythm* independently of whether someone is typing fast or
    slow today, which makes the vector far more stable across sessions.

    Events are normalised first. The client sends raw ``down_ms``/``up_ms``
    timestamps and lets the server derive dwell and flight — reading
    ``dwell_ms``/``flight_ms`` directly produced an all-zero vector for every
    real request, so enrolment rejected every genuine sample as "not enough
    keystroke data". Normalising here keeps this function agreeing with
    :mod:`ai.typing_analyzer` about what an event looks like.
    """
    from ai.typing_analyzer import normalise_events  # noqa: PLC0415 - avoids a cycle

    events = normalise_events(list(keystroke_events))
    if not events:
        return [0.0] * 10

    dwells = [
        float(e.get("dwell_ms", 0) or 0)
        for e in events
        if float(e.get("dwell_ms", 0) or 0) > 0
    ]
    flights = [
        float(e.get("flight_ms", 0) or 0)
        for e in events
        if float(e.get("flight_ms", 0) or 0) > 0
    ]
    total = len(events)
    backspaces = sum(
        1 for e in events if str(e.get("key", "")) in ("Backspace", "Delete")
    )

    def _mean(values: List[float]) -> float:
        return statistics.fmean(values) if values else 0.0

    def _stdev(values: List[float]) -> float:
        return statistics.pstdev(values) if len(values) > 1 else 0.0

    def _median(values: List[float]) -> float:
        return statistics.median(values) if values else 0.0

    mean_dwell, sd_dwell = _mean(dwells), _stdev(dwells)
    mean_flight, sd_flight = _mean(flights), _stdev(flights)

    # Total elapsed time from the flight sum (inter-key gaps) plus hold times.
    elapsed_ms = sum(dwells) + sum(flights)
    keys_per_second = (total / (elapsed_ms / 1000.0)) if elapsed_ms > 0 else 0.0

    return [
        mean_dwell,
        sd_dwell,
        _median(dwells),
        mean_flight,
        sd_flight,
        _median(flights),
        backspaces / total if total else 0.0,
        keys_per_second,
        (sd_dwell / mean_dwell) if mean_dwell > 0 else 0.0,
        (sd_flight / mean_flight) if mean_flight > 0 else 0.0,
    ]


# Per-dimension tolerances (in the units of each feature). A deviation of one
# tolerance costs roughly one "z unit" of similarity. Derived from typical
# intra-user variance reported in the keystroke-dynamics literature.
_FEATURE_TOLERANCE = [
    35.0,   # mean dwell ms
    25.0,   # stdev dwell ms
    35.0,   # median dwell ms
    90.0,   # mean flight ms
    70.0,   # stdev flight ms
    90.0,   # median flight ms
    0.08,   # backspace ratio
    2.0,    # keys/second
    0.35,   # dwell CV
    0.45,   # flight CV
]
_FEATURE_WEIGHT = [1.2, 1.0, 1.0, 1.3, 1.0, 1.0, 0.8, 0.9, 1.1, 1.1]


def compare_feature_vectors(candidate: Sequence[float], baseline: Sequence[float]) -> float:
    """Score a candidate vector against a baseline on a 0-100 similarity scale.

    Uses a weighted normalised L2 distance mapped through an exponential decay,
    so a perfect match is 100 and similarity falls off smoothly rather than
    hitting a cliff at an arbitrary cutoff.
    """
    if not candidate or not baseline:
        return 0.0
    n = min(len(candidate), len(baseline), len(_FEATURE_TOLERANCE))
    if n == 0:
        return 0.0

    total_weight = 0.0
    accumulated = 0.0
    for i in range(n):
        tolerance = _FEATURE_TOLERANCE[i] or 1.0
        weight = _FEATURE_WEIGHT[i]
        z = (float(candidate[i]) - float(baseline[i])) / tolerance
        accumulated += weight * (z * z)
        total_weight += weight

    rms = math.sqrt(accumulated / total_weight) if total_weight else 0.0
    # exp(-rms) maps 0 → 100, 1 z-unit → ~37, 2 → ~13.
    return round(100.0 * math.exp(-rms), 2)


def aggregate_baseline(vectors: Sequence[Sequence[float]]) -> List[float]:
    """Element-wise mean of enrolled vectors — the user's behavioural template."""
    if not vectors:
        return []
    width = min(len(v) for v in vectors)
    return [statistics.fmean([float(v[i]) for v in vectors]) for i in range(width)]


# ── Providers ────────────────────────────────────────────────────────────────

class LocalBiometricProvider:
    """Offline keystroke-dynamics matcher (no third-party dependency)."""

    name = "local"

    async def enrol(
        self,
        user_id: str,
        *,
        keystroke_events: Sequence[Dict[str, Any]],
        existing_vectors: Sequence[Sequence[float]],
        **_: Any,
    ) -> BiometricResult:
        vector = extract_feature_vector(keystroke_events)
        if not any(vector):
            return BiometricResult(
                action="enrol",
                provider=self.name,
                success=False,
                message="Not enough keystroke data to enrol a typing profile.",
            )
        count = len(existing_vectors) + 1
        target = settings.TYPINGDNA_ENROLMENT_TARGET
        return BiometricResult(
            action="enrol",
            provider=self.name,
            success=True,
            enrolment_count=count,
            enrolled=count >= target,
            message=(
                f"Typing sample {count} of {target} captured."
                if count < target
                else "Typing profile enrolled."
            ),
            raw={"vector": vector},
        )

    async def verify(
        self,
        user_id: str,
        *,
        keystroke_events: Sequence[Dict[str, Any]],
        existing_vectors: Sequence[Sequence[float]],
        **_: Any,
    ) -> BiometricResult:
        if not existing_vectors:
            return BiometricResult(
                action="verify",
                provider=self.name,
                success=False,
                message="No enrolled typing profile to verify against.",
            )
        candidate = extract_feature_vector(keystroke_events)
        if not any(candidate):
            return BiometricResult(
                action="verify",
                provider=self.name,
                success=False,
                message="Not enough keystroke data to verify.",
            )
        baseline = aggregate_baseline(existing_vectors)
        score = compare_feature_vectors(candidate, baseline)
        threshold = settings.TYPINGDNA_MATCH_THRESHOLD
        return BiometricResult(
            action="verify",
            provider=self.name,
            success=True,
            score=score,
            threshold=threshold,
            verified=score >= threshold,
            enrolment_count=len(existing_vectors),
            enrolled=True,
            message=(
                "Typing rhythm matched." if score >= threshold else "Typing rhythm did not match."
            ),
            raw={"vector": candidate, "baseline": baseline},
        )


class TypingDNACloudProvider:
    """Client for the hosted TypingDNA API."""

    name = "typingdna"

    def __init__(self) -> None:
        self._base = settings.TYPINGDNA_BASE_URL.rstrip("/")
        self._auth = (settings.TYPINGDNA_API_KEY, settings.TYPINGDNA_API_SECRET)
        self._timeout = settings.TYPINGDNA_TIMEOUT_SECONDS

    async def _post(self, path: str, data: Dict[str, Any]) -> Dict[str, Any]:
        import httpx

        url = f"{self._base}{path}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.post(url, data=data, auth=self._auth)
            response.raise_for_status()
            return response.json()

    async def _get(self, path: str) -> Dict[str, Any]:
        import httpx

        url = f"{self._base}{path}"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            response = await client.get(url, auth=self._auth)
            response.raise_for_status()
            return response.json()

    async def enrol(
        self, user_id: str, *, typing_pattern: str, **_: Any
    ) -> BiometricResult:
        payload = await self._post(f"/save/{user_id}", {"tp": typing_pattern})
        count = int(payload.get("count") or payload.get("patterns_count") or 0)
        target = settings.TYPINGDNA_ENROLMENT_TARGET
        success = bool(payload.get("success"))
        return BiometricResult(
            action="enrol",
            provider=self.name,
            success=success,
            enrolment_count=count,
            enrolled=count >= target,
            message=str(payload.get("message", "")),
            raw=payload,
        )

    async def verify(
        self, user_id: str, *, typing_pattern: str, **_: Any
    ) -> BiometricResult:
        # /auto enrols when the user has too few patterns and verifies otherwise,
        # which is exactly the progressive-enrolment behaviour we want.
        payload = await self._post(f"/auto/{user_id}", {"tp": typing_pattern})
        success = bool(payload.get("success"))
        # result: 1 = match, 0 = no match, -1 = enrolled (not enough patterns yet)
        result = int(payload.get("result", -1))
        score = float(payload.get("net_score") or payload.get("score") or 0.0)
        count = int(payload.get("count") or 0)
        threshold = settings.TYPINGDNA_MATCH_THRESHOLD

        if result == -1:
            return BiometricResult(
                action="enrol",
                provider=self.name,
                success=success,
                enrolment_count=count,
                enrolled=False,
                message=str(payload.get("message", "Additional typing samples required.")),
                raw=payload,
            )
        return BiometricResult(
            action="verify",
            provider=self.name,
            success=success,
            score=score,
            threshold=threshold,
            verified=result == 1 and score >= threshold,
            enrolment_count=count,
            enrolled=True,
            message=str(payload.get("message", "")),
            raw=payload,
        )

    async def user_status(self, user_id: str) -> Dict[str, Any]:
        return await self._get(f"/user/{user_id}")


_local_provider = LocalBiometricProvider()
_cloud_provider: Optional[TypingDNACloudProvider] = None


def get_provider(typing_pattern: Optional[str] = None):
    """Choose a provider for this call.

    The cloud provider is only used when credentials exist *and* the caller
    supplied a real SDK pattern — otherwise TypingDNA would reject the payload
    and we would fail a legitimate user.
    """
    global _cloud_provider
    if settings.typingdna_enabled and looks_like_typingdna_pattern(typing_pattern):
        if _cloud_provider is None:
            _cloud_provider = TypingDNACloudProvider()
        return _cloud_provider
    return _local_provider


async def enrol_sample(
    user_id: str,
    *,
    typing_pattern: Optional[str],
    keystroke_events: Sequence[Dict[str, Any]],
    existing_vectors: Sequence[Sequence[float]],
) -> BiometricResult:
    """Record one enrolment sample, falling back to local on any cloud error."""
    provider = get_provider(typing_pattern)
    try:
        return await provider.enrol(
            user_id,
            typing_pattern=typing_pattern or "",
            keystroke_events=keystroke_events,
            existing_vectors=existing_vectors,
        )
    except Exception as exc:  # noqa: BLE001 - degrade rather than block login
        logger.warning("TypingDNA enrolment failed (%s); using local provider", exc)
        return await _local_provider.enrol(
            user_id,
            keystroke_events=keystroke_events,
            existing_vectors=existing_vectors,
        )


async def verify_sample(
    user_id: str,
    *,
    typing_pattern: Optional[str],
    keystroke_events: Sequence[Dict[str, Any]],
    existing_vectors: Sequence[Sequence[float]],
) -> BiometricResult:
    """Verify a typing sample against the user's enrolled profile."""
    provider = get_provider(typing_pattern)
    try:
        return await provider.verify(
            user_id,
            typing_pattern=typing_pattern or "",
            keystroke_events=keystroke_events,
            existing_vectors=existing_vectors,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("TypingDNA verification failed (%s); using local provider", exc)
        return await _local_provider.verify(
            user_id,
            keystroke_events=keystroke_events,
            existing_vectors=existing_vectors,
        )


def provider_status() -> Dict[str, Any]:
    """Reported on the admin dashboard so the assurance level is never implicit."""
    return {
        "typingDnaConfigured": settings.typingdna_enabled,
        "activeProvider": "typingdna" if settings.typingdna_enabled else "local",
        "matchThreshold": settings.TYPINGDNA_MATCH_THRESHOLD,
        "enrolmentTarget": settings.TYPINGDNA_ENROLMENT_TARGET,
        "baseUrl": settings.TYPINGDNA_BASE_URL if settings.typingdna_enabled else None,
    }


def run_sync(coro):
    """Run an async provider call from a synchronous endpoint."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    raise RuntimeError("run_sync() must not be called from an async context")
