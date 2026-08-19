"""
Adaptive examination engine.

Combines three signals that the original implementation kept separate (and, in
the case of the last two, never used at all):

1. **Item Response Theory** — a 2-parameter logistic model estimates latent
   ability θ and quantifies how informative each candidate item is.
2. **Reinforcement learning** — :mod:`ai.rl_agent` chooses whether to go
   easier / stay / go harder, learning from a reward that includes behaviour.
3. **Keystroke biometrics** — the typing-derived confidence score adjusts the
   *effective* ability used for item targeting, so a student who is answering
   correctly but with heavy hesitation is not pushed as hard as their raw score
   alone would suggest.

The fusion happens in :func:`select_next_item`, which returns both the chosen
item and a full explanation of why it was chosen.

Why 2PL rather than the original 1PL
------------------------------------
The 1PL (Rasch) model assumes every item discriminates equally. Real question
banks contain items that separate strong from weak students sharply and items
that barely separate them at all. Carrying a discrimination parameter ``a``
lets a well-calibrated item dominate selection, and lets us *learn* calibration
from response data (:func:`calibrate_item`) instead of hardcoding three
difficulty tiers forever.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from ai.rl_agent import (
    ACTION_DELTA,
    ACTION_SAME,
    AdaptiveRLAgent,
    AdaptiveState,
    describe_action,
)
from core.config import settings

# ── Difficulty ↔ IRT mapping ─────────────────────────────────────────────────
DIFFICULTY_B: Dict[str, float] = {
    "Beginner": -1.0,
    "Intermediate": 0.0,
    "Advanced": 1.5,
}
DEFAULT_DISCRIMINATION = 1.0

THETA_MIN, THETA_MAX = -3.0, 3.0


def difficulty_to_b(difficulty: Optional[str]) -> float:
    return DIFFICULTY_B.get(difficulty or "Intermediate", 0.0)


def b_to_difficulty(b: float) -> str:
    """Nearest difficulty label for a target b value."""
    return min(DIFFICULTY_B.items(), key=lambda kv: abs(kv[1] - b))[0]


def item_parameters(question: Dict[str, Any]) -> tuple[float, float]:
    """Resolve ``(b, a)`` for an item, preferring learned calibration."""
    b = question.get("irt_difficulty")
    if b is None:
        b = difficulty_to_b(question.get("difficulty"))
    a = question.get("irt_discrimination") or DEFAULT_DISCRIMINATION
    # Guard against a degenerate calibration making an item infinitely decisive.
    return float(b), max(0.2, min(3.0, float(a)))


# ── Core IRT ─────────────────────────────────────────────────────────────────

def probability_correct(theta: float, b: float, a: float = DEFAULT_DISCRIMINATION) -> float:
    """2PL model: ``P(correct | θ) = 1 / (1 + exp(-a(θ - b)))``.

    The exponent is clamped because ``math.exp`` overflows around 710, which a
    mis-calibrated item could otherwise trigger.
    """
    exponent = max(-60.0, min(60.0, -a * (theta - b)))
    return 1.0 / (1.0 + math.exp(exponent))


def item_information(theta: float, b: float, a: float = DEFAULT_DISCRIMINATION) -> float:
    """Fisher information ``a² · P · (1-P)`` — maximal when ``b ≈ θ``."""
    p = probability_correct(theta, b, a)
    return (a ** 2) * p * (1.0 - p)


def update_theta(
    theta: float,
    is_correct: bool,
    b: float,
    learning_rate: float = 0.5,
    a: float = DEFAULT_DISCRIMINATION,
) -> float:
    """Single gradient step on the log-likelihood (kept for compatibility)."""
    p = probability_correct(theta, b, a)
    delta = learning_rate * a * ((1.0 if is_correct else 0.0) - p)
    return max(THETA_MIN, min(THETA_MAX, theta + delta))


def estimate_theta_mle(
    responses: Sequence[Dict[str, Any]],
    *,
    prior_mean: float = 0.0,
    prior_sd: float = 1.0,
    max_iterations: int = 30,
    tolerance: float = 1e-4,
) -> tuple[float, float]:
    """Maximum *a posteriori* estimate of θ with a Normal prior.

    Returns ``(theta, standard_error)``.

    Newton-Raphson on the penalised log-likelihood. The prior is what makes
    this well-behaved on the all-correct / all-incorrect response patterns that
    a pure MLE cannot fit at all (it diverges to ±∞) — a very common situation
    in the first few items of an adaptive exam.
    """
    if not responses:
        return prior_mean, prior_sd

    theta = prior_mean
    for _ in range(max_iterations):
        first_derivative = -(theta - prior_mean) / (prior_sd ** 2)
        second_derivative = -1.0 / (prior_sd ** 2)

        for response in responses:
            b, a = item_parameters(response)
            p = probability_correct(theta, b, a)
            observed = 1.0 if response.get("is_correct") else 0.0
            first_derivative += a * (observed - p)
            second_derivative -= (a ** 2) * p * (1.0 - p)

        if abs(second_derivative) < 1e-9:
            break
        step = first_derivative / second_derivative
        theta -= step
        theta = max(THETA_MIN, min(THETA_MAX, theta))
        if abs(step) < tolerance:
            break

    # SE from the observed information (test information + prior precision).
    total_information = 1.0 / (prior_sd ** 2)
    for response in responses:
        b, a = item_parameters(response)
        total_information += item_information(theta, b, a)
    standard_error = 1.0 / math.sqrt(total_information) if total_information > 0 else prior_sd

    return round(theta, 4), round(standard_error, 4)


def calibrate_item(times_served: int, times_correct: int, current_b: Optional[float]) -> Optional[float]:
    """Refine an item's difficulty from observed pass rates.

    Uses the logit of the empirical pass rate, shrunk toward the current value
    in proportion to how much evidence exists. Below 10 exposures we leave the
    item alone — early estimates from a handful of responses are worse than the
    author's original difficulty label.
    """
    if times_served < 10 or times_correct < 0:
        return current_b
    pass_rate = times_correct / times_served
    # Laplace smoothing keeps the logit finite at 0% and 100%.
    smoothed = (times_correct + 1.0) / (times_served + 2.0)
    empirical_b = -math.log(smoothed / (1.0 - smoothed))
    empirical_b = max(THETA_MIN, min(THETA_MAX, empirical_b))

    base = current_b if current_b is not None else 0.0
    # Weight grows with exposure, saturating at 50 responses.
    weight = min(1.0, times_served / 50.0)
    return round(base * (1.0 - weight) + empirical_b * weight, 4)


# ── Biometric fusion ─────────────────────────────────────────────────────────

def effective_ability(
    theta: float,
    *,
    confidence: float,
    hesitation: float,
    sample_quality: str = "medium",
) -> float:
    """Adjust θ by behavioural evidence to get the item-targeting ability.

    A student answering correctly but hesitantly is likely operating at the
    edge of their competence — or guessing — so we target slightly below their
    measured θ. A student answering fluently gets targeted slightly above.

    The adjustment is scaled by ``sample_quality`` because a five-keystroke
    sample cannot support the same inference as a sustained one. This keeps the
    biometric signal from injecting noise on multiple-choice items where the
    student barely types at all.
    """
    quality_weight = {"high": 1.0, "medium": 0.6, "low": 0.25, "none": 0.0}.get(
        sample_quality, 0.5
    )
    if quality_weight == 0.0:
        return theta

    # Map confidence and hesitation onto a single [-1, 1] behavioural score.
    behavioural = (confidence / 100.0) - (hesitation / 100.0)
    adjustment = (
        settings.ADAPTIVE_BIOMETRIC_WEIGHT * quality_weight * behavioural
    )
    return max(THETA_MIN, min(THETA_MAX, theta + adjustment))


# ── Item selection ───────────────────────────────────────────────────────────

@dataclass
class AdaptiveDecision:
    """A fully-explained next-item decision."""

    question: Optional[Dict[str, Any]]
    action: str
    action_source: str
    theta: float
    theta_standard_error: float
    effective_theta: float
    target_b: float
    success_probability: float
    information: float
    state_key: str
    action_distribution: Dict[str, float] = field(default_factory=dict)
    latency_ms: float = 0.0
    explanation: str = ""
    exhausted: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action,
            "actionSource": self.action_source,
            "theta": round(self.theta, 3),
            "thetaStandardError": round(self.theta_standard_error, 3),
            "effectiveTheta": round(self.effective_theta, 3),
            "targetDifficulty": round(self.target_b, 3),
            "successProbability": round(self.success_probability, 3),
            "information": round(self.information, 4),
            "stateKey": self.state_key,
            "actionDistribution": {
                k: round(v, 4) for k, v in self.action_distribution.items()
            },
            "latencyMs": round(self.latency_ms, 2),
            "explanation": self.explanation,
            "exhausted": self.exhausted,
        }


def select_next_item(
    *,
    agent: AdaptiveRLAgent,
    theta: float,
    theta_standard_error: float,
    candidates: Sequence[Dict[str, Any]],
    answered_ids: Sequence[str],
    confidence: float = 50.0,
    hesitation: float = 50.0,
    correct_streak: int = 0,
    incorrect_streak: int = 0,
    sample_quality: str = "medium",
    explore: bool = True,
    topic_priority: Optional[Dict[str, float]] = None,
) -> AdaptiveDecision:
    """Choose the next question by fusing RL, IRT and biometrics.

    1. Build the discrete state and ask the RL agent for a difficulty action.
    2. Convert the action into a target ``b`` around the biometrically-adjusted
       ability.
    3. Among unanswered items, score candidates by proximity to that target,
       weighted by Fisher information and any topic priority (used to
       preferentially probe suspected weak areas).
    """
    started = time.perf_counter()

    state = AdaptiveState.from_signals(
        theta, confidence, hesitation, correct_streak, incorrect_streak
    )
    state_key = state.key()
    action, source, distribution = agent.select_action(state_key, explore=explore)

    adjusted_theta = effective_ability(
        theta, confidence=confidence, hesitation=hesitation, sample_quality=sample_quality
    )
    target_b = max(THETA_MIN, min(THETA_MAX, adjusted_theta + ACTION_DELTA.get(action, 0.0)))

    answered = set(answered_ids)
    available = [q for q in candidates if q.get("id") not in answered]

    if not available:
        return AdaptiveDecision(
            question=None,
            action=action,
            action_source=source,
            theta=theta,
            theta_standard_error=theta_standard_error,
            effective_theta=adjusted_theta,
            target_b=target_b,
            success_probability=0.0,
            information=0.0,
            state_key=state_key,
            action_distribution=distribution,
            latency_ms=(time.perf_counter() - started) * 1000.0,
            explanation="No further questions available in this bank.",
            exhausted=True,
        )

    priority = topic_priority or {}

    def score(question: Dict[str, Any]) -> float:
        b, a = item_parameters(question)
        # Primary term: how close the item sits to the RL-chosen target.
        proximity = 1.0 / (1.0 + abs(b - target_b))
        # Secondary: raw information at the *estimated* ability (not the target),
        # so we never pick an item that tells us nothing about this student.
        information = item_information(adjusted_theta, b, a)
        topic_boost = 1.0 + priority.get(str(question.get("topic", "")), 0.0)
        return (0.65 * proximity + 0.35 * information) * topic_boost

    chosen = max(available, key=score)
    b, a = item_parameters(chosen)
    p_correct = probability_correct(theta, b, a)
    information = item_information(theta, b, a)
    latency_ms = (time.perf_counter() - started) * 1000.0

    explanation = (
        f"{describe_action(action)} — targeting difficulty {b_to_difficulty(target_b)} "
        f"at an estimated {round(p_correct * 100)}% success chance."
    )

    return AdaptiveDecision(
        question=chosen,
        action=action,
        action_source=source,
        theta=theta,
        theta_standard_error=theta_standard_error,
        effective_theta=adjusted_theta,
        target_b=target_b,
        success_probability=p_correct,
        information=information,
        state_key=state_key,
        action_distribution=distribution,
        latency_ms=latency_ms,
        explanation=explanation,
    )


def should_stop(
    *,
    questions_answered: int,
    min_questions: int,
    max_questions: int,
    theta_standard_error: float,
    target_precision: float,
    candidates_remaining: int,
) -> tuple[bool, str]:
    """Adaptive stopping rule.

    Ends the exam once the ability estimate is precise enough, rather than
    after a fixed count — the whole point of adaptive testing is that a
    consistent student can be measured in fewer items.
    """
    if candidates_remaining <= 0:
        return True, "No further questions available."
    if questions_answered >= max_questions:
        return True, "Maximum question count reached."
    if questions_answered < min_questions:
        return False, ""
    if theta_standard_error <= target_precision:
        return True, (
            f"Ability estimated to the target precision "
            f"(SE {theta_standard_error:.2f} ≤ {target_precision:.2f})."
        )
    return False, ""


# ── Topic scoring (retained API, extended output) ────────────────────────────

def compute_topic_scores(responses: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    """Per-topic performance summary.

    Accepts response dicts with ``topic``, ``is_correct``, ``marks``,
    ``marks_awarded`` and, optionally, ``confidence``.
    """
    topic_data: Dict[str, Dict[str, Any]] = {}
    for response in responses:
        topic = response.get("topic") or "Unknown"
        bucket = topic_data.setdefault(
            topic,
            {"correct": 0, "total": 0, "marks": 0.0, "max_marks": 0.0, "confidence": []},
        )
        bucket["total"] += 1
        bucket["max_marks"] += float(response.get("marks", 5) or 5)
        if response.get("is_correct"):
            bucket["correct"] += 1
            bucket["marks"] += float(response.get("marks_awarded", 0) or 0)
        confidence = response.get("confidence")
        if confidence is not None:
            bucket["confidence"].append(float(confidence))

    result: Dict[str, Dict[str, Any]] = {}
    for topic, data in topic_data.items():
        score = (data["marks"] / data["max_marks"] * 100.0) if data["max_marks"] > 0 else 0.0
        accuracy = (data["correct"] / data["total"] * 100.0) if data["total"] else 0.0
        mean_confidence = (
            sum(data["confidence"]) / len(data["confidence"]) if data["confidence"] else None
        )
        result[topic] = {
            "score": round(score, 1),
            "accuracy": round(accuracy, 1),
            "correct": data["correct"],
            "total": data["total"],
            "confidence": round(mean_confidence, 1) if mean_confidence is not None else None,
            "status": "strong" if score >= 65 else "weak",
        }
    return result


def get_recommendations(topic_scores: Dict[str, Dict[str, Any]]) -> List[str]:
    """Textual study recommendations, weakest topic first."""
    weak = sorted(
        (
            (topic, data)
            for topic, data in topic_scores.items()
            if data.get("status") == "weak"
        ),
        key=lambda kv: kv[1].get("score", 0.0),
    )
    if not weak:
        return [
            "Excellent performance across all topics — try an Advanced-difficulty exam next."
        ]

    recommendations: List[str] = []
    for topic, data in weak[:3]:
        confidence = data.get("confidence")
        if confidence is not None and confidence < 40:
            qualifier = " Your typing pattern suggests real uncertainty here, not a slip."
        elif confidence is not None and confidence >= 70 and data.get("score", 0) < 50:
            qualifier = (
                " You answered confidently but incorrectly — worth re-checking your "
                "understanding of the fundamentals."
            )
        else:
            qualifier = ""
        recommendations.append(
            f"Review {topic} (scored {data.get('score', 0)}%).{qualifier}"
        )
    return recommendations


def select_next_question(
    theta: float,
    answered_ids: Sequence[str],
    questions: Sequence[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """Pure-IRT selection, retained for callers that have no RL context."""
    available = [q for q in questions if q.get("id") not in set(answered_ids)]
    if not available:
        return None
    return max(
        available,
        key=lambda q: item_information(theta, *item_parameters(q)),
    )
