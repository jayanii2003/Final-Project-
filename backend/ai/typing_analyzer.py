"""
Typing-dynamics analyzer.

Converts raw keystroke telemetry into the behavioural indicators the adaptive
engine consumes: confidence, hesitation, stress and correction behaviour.

Signals
-------
WPM
    ``chars / 5 / minutes`` — the standard word-equivalent rate.

Dwell / flight time
    Hold duration per key, and the gap between consecutive keys. Flight is
    computed on the backend from ordered ``down``/``up`` timestamps when the
    client provides them, because the previous client-side derivation reduced
    algebraically to zero for every keystroke.

Rhythm consistency
    Inverse of the dwell-time coefficient of variation. Using the *coefficient*
    rather than the raw standard deviation makes this comparable between fast
    and slow typists — a slow, metronomic typist should read as consistent.

Hesitation index
    Driven by the long tail of the flight distribution. Uses the 90th
    percentile against the median, so a handful of long "thinking pauses"
    register even when the bulk of typing is fluent — which is precisely the
    signature of uncertainty on one part of an answer.

Correction rate
    Backspace/delete presses per total keystroke. High correction with high
    speed reads as fluent self-editing; high correction with high hesitation
    reads as genuine uncertainty, and the two are weighted differently.

Stress index
    Composite of erratic rhythm, heavy correction and long pauses.

Confidence score
    ``0-100`` composite. Deliberately *not* a raw speed measure: a fast typist
    who backspaces constantly and pauses at every clause is not confident.
"""

from __future__ import annotations

import json
import math
import statistics
from typing import Any, Dict, List, Optional, Sequence

# Keys that represent a correction rather than content.
_CORRECTION_KEYS = {"Backspace", "Delete"}
# Keys that produce no character and should not count toward content typing.
_NON_CONTENT_KEYS = {
    "Shift", "Control", "Alt", "Meta", "CapsLock", "Tab", "Escape",
    "ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End",
    "PageUp", "PageDown", "Insert", "ContextMenu", "NumLock", "ScrollLock",
}

NEUTRAL_CONFIDENCE = 50.0


def _percentile(values: Sequence[float], pct: float) -> float:
    """Linear-interpolated percentile (``pct`` in 0-100)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    rank = (pct / 100.0) * (len(ordered) - 1)
    low = math.floor(rank)
    high = math.ceil(rank)
    if low == high:
        return float(ordered[int(rank)])
    weight = rank - low
    return float(ordered[low] * (1 - weight) + ordered[high] * weight)


def _stdev(data: Sequence[float]) -> float:
    """Population standard deviation."""
    if len(data) < 2:
        return 0.0
    return statistics.pstdev(data)


def _clamp(value: float, low: float = 0.0, high: float = 100.0) -> float:
    return max(low, min(high, value))


def _empty_metrics() -> Dict[str, Any]:
    return {
        "wpm": 0.0,
        "avg_dwell_ms": 0.0,
        "avg_flight_ms": 0.0,
        "backspace_count": 0,
        "rhythm_consistency": 0.0,
        "hesitation_index": 0.0,
        "stress_index": 0.0,
        "correction_rate": 0.0,
        "confidence_score": NEUTRAL_CONFIDENCE,
        "keystroke_count": 0,
        "sample_quality": "none",
    }


def normalise_events(raw_events: Optional[Sequence[Any]]) -> List[Dict[str, Any]]:
    """Coerce client payloads into a uniform event list.

    Accepts either the derived form ``{key, dwell_ms, flight_ms}`` or the raw
    form ``{key, down_ms, up_ms}``. When raw timestamps are present, flight time
    is recomputed here — the authoritative place for it — as the gap between
    one key's release and the next key's press.
    """
    if not raw_events:
        return []

    events: List[Dict[str, Any]] = []
    for item in raw_events:
        if isinstance(item, dict):
            data = item
        elif hasattr(item, "model_dump"):
            data = item.model_dump()
        elif hasattr(item, "dict"):
            data = item.dict()
        else:
            continue
        events.append(
            {
                "key": str(data.get("key", "")),
                "dwell_ms": float(data.get("dwell_ms") or 0.0),
                "flight_ms": float(data.get("flight_ms") or 0.0),
                "down_ms": data.get("down_ms"),
                "up_ms": data.get("up_ms"),
            }
        )

    # Recompute dwell/flight from raw timestamps where available.
    timed = [e for e in events if e["down_ms"] is not None]
    if len(timed) >= 2:
        timed.sort(key=lambda e: float(e["down_ms"]))
        previous_up: Optional[float] = None
        for event in timed:
            down = float(event["down_ms"])
            up = float(event["up_ms"]) if event["up_ms"] is not None else None
            if up is not None and up >= down:
                event["dwell_ms"] = up - down
            if previous_up is not None:
                # Negative values mean overlapping keypresses (rollover typing);
                # clamp to zero rather than polluting the distribution.
                event["flight_ms"] = max(0.0, down - previous_up)
            previous_up = up if up is not None else down
        return timed

    return events


def analyze_keystrokes(
    keystroke_events: Optional[Sequence[Any]],
    total_chars: int = 0,
    time_seconds: int = 0,
) -> Dict[str, Any]:
    """Compute the full behavioural profile for a set of keystroke events."""
    events = normalise_events(keystroke_events)
    if not events:
        return _empty_metrics()

    total_keys = len(events)
    corrections = sum(1 for e in events if e["key"] in _CORRECTION_KEYS)
    content_events = [
        e for e in events
        if e["key"] not in _CORRECTION_KEYS and e["key"] not in _NON_CONTENT_KEYS
    ]

    dwells = [e["dwell_ms"] for e in content_events if e["dwell_ms"] > 0]
    flights = [e["flight_ms"] for e in content_events if e["flight_ms"] > 0]

    # ── Speed ────────────────────────────────────────────────────────────────
    if total_chars <= 0:
        total_chars = len(content_events)
    if time_seconds > 0:
        minutes = time_seconds / 60.0
    else:
        # Fall back to the telemetry's own span when no wall-clock was supplied.
        span_ms = sum(dwells) + sum(flights)
        minutes = max(span_ms / 60000.0, 1e-6)
    minutes = max(minutes, 1.0 / 60.0)  # floor at one second
    wpm = (total_chars / 5.0) / minutes

    avg_dwell = statistics.fmean(dwells) if dwells else 0.0
    avg_flight = statistics.fmean(flights) if flights else 0.0

    # ── Rhythm consistency (scale-invariant) ─────────────────────────────────
    dwell_cv = (_stdev(dwells) / avg_dwell) if avg_dwell > 0 else 0.0
    # A CV of 0 is perfectly metronomic; 1.0 is highly erratic.
    consistency_score = _clamp(100.0 * (1.0 - min(dwell_cv, 1.0)))

    # ── Hesitation from the flight-time tail ─────────────────────────────────
    if len(flights) >= 4:
        median_flight = statistics.median(flights)
        p90_flight = _percentile(flights, 90.0)
        # How many times longer the slowest pauses are than the typical gap.
        tail_ratio = (p90_flight / median_flight) if median_flight > 0 else 1.0
        # 1x → no hesitation, 6x or more → maximal.
        hesitation_index = _clamp((tail_ratio - 1.0) / 5.0 * 100.0)
    elif flights:
        hesitation_index = _clamp(avg_flight / 12.0)
    else:
        hesitation_index = 0.0

    # ── Correction behaviour ─────────────────────────────────────────────────
    correction_rate = corrections / total_keys if total_keys else 0.0
    # 0% → 100 points, 25% or more → 0 points.
    correction_score = _clamp(100.0 - (correction_rate * 400.0))

    # ── Speed score ──────────────────────────────────────────────────────────
    # Saturates at 60 WPM: beyond that, extra speed says nothing about mastery.
    speed_score = _clamp((wpm / 60.0) * 100.0)

    # ── Composite confidence ─────────────────────────────────────────────────
    # Weights favour rhythm and hesitation (comprehension signals) over raw
    # speed (a typing-skill signal that mostly reflects the keyboard, not the
    # curriculum).
    confidence_score = _clamp(
        0.35 * consistency_score
        + 0.30 * (100.0 - hesitation_index)
        + 0.25 * correction_score
        + 0.10 * speed_score
    )

    # ── Stress ───────────────────────────────────────────────────────────────
    stress_index = _clamp(
        0.40 * hesitation_index
        + 0.35 * (100.0 - correction_score)
        + 0.25 * (100.0 - consistency_score)
    )

    # Below ~15 keystrokes the distributions are too thin to trust; the caller
    # uses this to down-weight the biometric term instead of acting on noise.
    if total_keys >= 40:
        quality = "high"
    elif total_keys >= 15:
        quality = "medium"
    else:
        quality = "low"

    return {
        "wpm": round(wpm, 1),
        "avg_dwell_ms": round(avg_dwell, 1),
        "avg_flight_ms": round(avg_flight, 1),
        "backspace_count": corrections,
        "rhythm_consistency": round(consistency_score, 1),
        "hesitation_index": round(hesitation_index, 1),
        "stress_index": round(stress_index, 1),
        "correction_rate": round(correction_rate, 4),
        "confidence_score": round(confidence_score, 1),
        "keystroke_count": total_keys,
        "sample_quality": quality,
    }


def analyze_response(
    keystroke_events: Optional[Sequence[Any]],
    *,
    answer_text: str = "",
    time_taken_seconds: int = 0,
    first_keystroke_delay_ms: float = 0.0,
) -> Dict[str, Any]:
    """Per-question analysis, including the pre-answer thinking pause.

    ``first_keystroke_delay_ms`` is the gap between the question rendering and
    the first key pressed — the purest available measure of "did they know this
    immediately?" — and is blended into the question-level hesitation score.
    """
    metrics = analyze_keystrokes(
        keystroke_events,
        total_chars=len(answer_text or ""),
        time_seconds=time_taken_seconds,
    )

    # Map the initial pause onto 0-100: under 1s is instant recall, 15s+ is a
    # full stall.
    delay_seconds = max(0.0, first_keystroke_delay_ms) / 1000.0
    if delay_seconds <= 1.0:
        delay_score = 0.0
    else:
        delay_score = _clamp((delay_seconds - 1.0) / 14.0 * 100.0)

    metrics["first_keystroke_delay_ms"] = round(first_keystroke_delay_ms, 1)
    metrics["initial_hesitation"] = round(delay_score, 1)
    # Combine typing-level and question-level hesitation.
    metrics["hesitation_index"] = round(
        _clamp(0.6 * metrics["hesitation_index"] + 0.4 * delay_score), 1
    )
    # Recompute confidence with the sharper hesitation term.
    metrics["confidence_score"] = round(
        _clamp(
            0.35 * metrics["rhythm_consistency"]
            + 0.30 * (100.0 - metrics["hesitation_index"])
            + 0.25 * _clamp(100.0 - metrics["correction_rate"] * 400.0)
            + 0.10 * _clamp(metrics["wpm"] / 60.0 * 100.0)
        ),
        1,
    )
    return metrics


def aggregate_response_metrics(per_response: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """Roll per-question metrics up to an attempt-level summary.

    Weighted by keystroke count so a one-word answer does not carry the same
    influence as a long worked response.
    """
    if not per_response:
        return _empty_metrics()

    weights = [max(1.0, float(m.get("keystroke_count", 0))) for m in per_response]
    total_weight = sum(weights)

    def _weighted(field: str) -> float:
        return sum(
            float(m.get(field, 0.0)) * w for m, w in zip(per_response, weights)
        ) / total_weight

    return {
        "wpm": round(_weighted("wpm"), 1),
        "avg_dwell_ms": round(_weighted("avg_dwell_ms"), 1),
        "avg_flight_ms": round(_weighted("avg_flight_ms"), 1),
        "backspace_count": int(sum(int(m.get("backspace_count", 0)) for m in per_response)),
        "rhythm_consistency": round(_weighted("rhythm_consistency"), 1),
        "hesitation_index": round(_weighted("hesitation_index"), 1),
        "stress_index": round(_weighted("stress_index"), 1),
        "correction_rate": round(_weighted("correction_rate"), 4),
        "confidence_score": round(_weighted("confidence_score"), 1),
        "keystroke_count": int(sum(int(m.get("keystroke_count", 0)) for m in per_response)),
        "sample_quality": max(
            (m.get("sample_quality", "none") for m in per_response),
            key=lambda q: {"none": 0, "low": 1, "medium": 2, "high": 3}.get(q, 0),
        ),
    }


def parse_keystroke_json(raw_json: Optional[str]) -> List[Dict[str, Any]]:
    """Parse keystroke data stored as a JSON string.

    Retained for rows written before keystroke storage moved to the encrypted
    ``EncryptedJSON`` column type, which returns decoded objects directly.
    """
    if not raw_json:
        return []
    if isinstance(raw_json, list):
        return raw_json
    try:
        parsed = json.loads(raw_json)
    except (json.JSONDecodeError, TypeError):
        return []
    return parsed if isinstance(parsed, list) else []


def interpret_confidence(score: float) -> str:
    """Human-readable band, used in student-facing feedback."""
    if score >= 80:
        return "Very confident"
    if score >= 65:
        return "Confident"
    if score >= 45:
        return "Uncertain"
    if score >= 25:
        return "Hesitant"
    return "Struggling"
