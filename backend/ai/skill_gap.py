"""
Skill-Gap Analyzer.

Turns an exam attempt into a ranked list of diagnosed weaknesses, each with a
*type* as well as a severity — because "got 40% on Normalization" is not
actionable on its own, whereas "answered Normalization confidently but wrongly,
so a specific misconception is in play" tells an instructor what to do.

Mastery estimation
------------------
Raw accuracy over three questions is a terrible mastery estimate: 0/1 reads as
0% and 1/1 as 100%, neither of which is credible. Instead each topic gets a
Beta-Binomial posterior:

    mastery = (correct + α) / (attempted + α + β)

with a weakly-informative prior (α=1, β=1.5, i.e. a prior mean of 0.4 — slightly
pessimistic, since a topic is only being scored because it appeared on an exam).
Two things fall out of this that a raw ratio cannot give:

* it shrinks small samples toward the prior, so a single lucky guess does not
  read as mastery;
* the posterior *variance* quantifies confidence in the estimate itself, which
  is what ``evidence_strength`` reports.

Question difficulty is folded in as a weight: getting an Advanced item right is
stronger evidence of mastery than getting a Beginner item right.

Gap typing
----------
Combining accuracy with keystroke-derived confidence separates three failure
modes that identical scores would otherwise hide:

============  ==========  ==========  =====================================
accuracy      confidence  gap_type    interpretation
============  ==========  ==========  =====================================
low           high        knowledge   Confidently wrong — a real misconception
low           low         fluency     Knows it is shaky; needs practice
high          low         confidence  Correct but unsure — guessing or anxious
high          high        (no gap)    Mastered
============  ==========  ==========  =====================================

The distinction matters for remediation: a *knowledge* gap needs the
misconception named and corrected, a *fluency* gap needs drilling, and a
*confidence* gap needs reassurance plus a couple of confirming reps — not a
re-teach of material the student already knows.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from sqlalchemy.orm import Session

from models.domain import SkillGapDB, timestamp_str

# ── Beta-Binomial prior ──────────────────────────────────────────────────────
PRIOR_ALPHA = 1.0
PRIOR_BETA = 1.5

# Evidence weight per difficulty: harder items are stronger evidence.
DIFFICULTY_WEIGHT = {"Beginner": 0.7, "Intermediate": 1.0, "Advanced": 1.4}

# Thresholds.
MASTERY_GAP_THRESHOLD = 0.65        # below this, the topic is a gap
CRITICAL_MASTERY = 0.35
MINOR_MASTERY = 0.55
CONFIDENT_THRESHOLD = 60.0          # behavioural confidence considered "high"
UNCERTAIN_THRESHOLD = 40.0

GAP_KNOWLEDGE = "knowledge"
GAP_FLUENCY = "fluency"
GAP_CONFIDENCE = "confidence"


@dataclass
class SkillGap:
    """One diagnosed weakness."""

    topic: str
    module_code: Optional[str]
    mastery: float
    accuracy: float
    confidence: float
    severity: str
    gap_type: str
    questions_seen: int
    questions_correct: int
    evidence_strength: float
    missed_questions: List[Dict[str, Any]] = field(default_factory=list)
    rationale: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "topic": self.topic,
            "moduleCode": self.module_code,
            "mastery": round(self.mastery, 3),
            "accuracy": round(self.accuracy, 1),
            "confidence": round(self.confidence, 1),
            "severity": self.severity,
            "gapType": self.gap_type,
            "questionsSeen": self.questions_seen,
            "questionsCorrect": self.questions_correct,
            "evidenceStrength": round(self.evidence_strength, 3),
            "rationale": self.rationale,
            "missedQuestions": self.missed_questions,
        }

    def evidence_json(self) -> str:
        return json.dumps(
            {
                "accuracy": round(self.accuracy, 1),
                "confidence": round(self.confidence, 1),
                "questionsSeen": self.questions_seen,
                "questionsCorrect": self.questions_correct,
                "evidenceStrength": round(self.evidence_strength, 3),
                "missedQuestionIds": [
                    q.get("question_id") for q in self.missed_questions if q.get("question_id")
                ],
            },
            separators=(",", ":"),
        )


def _classify_gap_type(accuracy: float, confidence: float) -> str:
    """Map the accuracy/confidence quadrant onto a gap type."""
    low_accuracy = accuracy < 60.0
    if low_accuracy and confidence >= CONFIDENT_THRESHOLD:
        return GAP_KNOWLEDGE
    if low_accuracy:
        return GAP_FLUENCY
    return GAP_CONFIDENCE


def _severity_for(mastery: float, evidence_strength: float) -> str:
    """Severity, tempered by how much evidence supports the estimate.

    A very low mastery estimate built on one question is not yet "critical" —
    saying so would send a student to remediation on the strength of a single
    unlucky item.
    """
    if evidence_strength < 0.35:
        return "minor"
    if mastery < CRITICAL_MASTERY:
        return "critical"
    if mastery < MINOR_MASTERY:
        return "moderate"
    return "minor"


def _rationale_for(gap: str, accuracy: float, confidence: float, seen: int) -> str:
    """Plain-language explanation shown to both student and instructor."""
    if gap == GAP_KNOWLEDGE:
        return (
            f"You answered {round(accuracy)}% of these {seen} question(s) correctly, "
            f"but your typing pattern was confident (score {round(confidence)}/100). "
            f"Answering confidently but incorrectly usually means a specific "
            f"misconception rather than a knowledge gap — the lesson targets it directly."
        )
    if gap == GAP_FLUENCY:
        return (
            f"You answered {round(accuracy)}% of these {seen} question(s) correctly, "
            f"and your typing showed hesitation (confidence {round(confidence)}/100). "
            f"You know this area is shaky, so the fastest route is practice on the "
            f"fundamentals rather than new material."
        )
    return (
        f"You answered {round(accuracy)}% of these {seen} question(s) correctly, but "
        f"hesitantly (confidence {round(confidence)}/100). Your understanding is "
        f"better than it feels — a couple of confirming questions should settle it."
    )


def analyse_attempt(
    responses: Sequence[Dict[str, Any]],
    *,
    module_code: Optional[str] = None,
) -> List[SkillGap]:
    """Diagnose skill gaps from an attempt's responses.

    Each response should carry ``topic``, ``is_correct``, ``difficulty``, and
    optionally ``confidence``, ``question_id``, ``question_text``,
    ``student_answer``, ``correct_answer``, ``options``, ``explanation``.
    """
    buckets: Dict[str, Dict[str, Any]] = {}

    for response in responses:
        topic = (response.get("topic") or "Unknown").strip() or "Unknown"
        bucket = buckets.setdefault(
            topic,
            {
                "seen": 0,
                "correct": 0,
                "weighted_attempts": 0.0,
                "weighted_correct": 0.0,
                "confidences": [],
                "missed": [],
                "module_code": response.get("module_code") or module_code,
            },
        )
        weight = DIFFICULTY_WEIGHT.get(response.get("difficulty") or "Intermediate", 1.0)
        is_correct = bool(response.get("is_correct"))

        bucket["seen"] += 1
        bucket["weighted_attempts"] += weight
        if is_correct:
            bucket["correct"] += 1
            bucket["weighted_correct"] += weight
        else:
            bucket["missed"].append(
                {
                    "question_id": response.get("question_id"),
                    "question_text": response.get("question_text"),
                    "student_answer": response.get("student_answer"),
                    "correct_answer": response.get("correct_answer"),
                    "options": response.get("options"),
                    "explanation": response.get("explanation"),
                    "confidence": response.get("confidence"),
                    "difficulty": response.get("difficulty"),
                }
            )

        confidence = response.get("confidence")
        if confidence is not None:
            bucket["confidences"].append(float(confidence))

    gaps: List[SkillGap] = []
    for topic, data in buckets.items():
        seen = data["seen"]
        if seen == 0:
            continue

        # Beta-Binomial posterior mean, weighted by item difficulty.
        alpha = data["weighted_correct"] + PRIOR_ALPHA
        beta = (data["weighted_attempts"] - data["weighted_correct"]) + PRIOR_BETA
        mastery = alpha / (alpha + beta)

        # Posterior standard deviation → evidence strength in [0, 1].
        total = alpha + beta
        variance = (alpha * beta) / ((total ** 2) * (total + 1.0))
        # A flat Beta(1, 1) prior has sd ≈ 0.289; scale against that so a
        # no-data estimate scores ~0 and a tight posterior approaches 1.
        evidence_strength = max(0.0, min(1.0, 1.0 - (variance ** 0.5) / 0.289))

        accuracy = data["correct"] / seen * 100.0
        confidence = (
            sum(data["confidences"]) / len(data["confidences"])
            if data["confidences"]
            else 50.0
        )

        # ── Is this actually a gap? ──────────────────────────────────────────
        # Gate on *observed* accuracy and confidence, not on the mastery
        # posterior. Mastery is deliberately shrunk toward a pessimistic prior,
        # so on one or two items it cannot reach MASTERY_GAP_THRESHOLD even at
        # 100% accuracy — gating on it reported a gap for every topic a student
        # had answered perfectly but briefly.
        low_accuracy = accuracy < 60.0
        low_confidence = confidence < UNCERTAIN_THRESHOLD
        if not low_accuracy and not low_confidence:
            continue  # answering correctly and comfortably — not a gap

        # Borderline accuracy with adequate confidence is only a gap once there
        # is enough evidence to believe the estimate.
        if (
            not low_accuracy
            and mastery >= MASTERY_GAP_THRESHOLD
            and not low_confidence
        ):
            continue

        gap_type = _classify_gap_type(accuracy, confidence)
        gaps.append(
            SkillGap(
                topic=topic,
                module_code=data["module_code"],
                mastery=mastery,
                accuracy=accuracy,
                confidence=confidence,
                severity=_severity_for(mastery, evidence_strength),
                gap_type=gap_type,
                questions_seen=seen,
                questions_correct=data["correct"],
                evidence_strength=evidence_strength,
                missed_questions=data["missed"],
                rationale=_rationale_for(gap_type, accuracy, confidence, seen),
            )
        )

    # Worst and best-evidenced first, so remediation effort goes where it counts.
    gaps.sort(key=lambda g: (g.mastery, -g.evidence_strength))
    return gaps


def persist_gaps(
    db: Session,
    gaps: Sequence[SkillGap],
    *,
    student_id: str,
    attempt_id: Optional[str] = None,
) -> List[SkillGapDB]:
    """Store diagnosed gaps, superseding any still-open gap on the same topic.

    Without the supersede step a student who fails Normalization three times
    accumulates three open gaps for one weakness, and every dashboard count is
    inflated.
    """
    stored: List[SkillGapDB] = []
    now = timestamp_str()

    for gap in gaps:
        existing = (
            db.query(SkillGapDB)
            .filter(
                SkillGapDB.student_id == student_id,
                SkillGapDB.topic == gap.topic,
                SkillGapDB.status == "open",
            )
            .all()
        )
        for row in existing:
            row.status = "closed"
            row.closed_at = now

        record = SkillGapDB(
            id=f"gap-{uuid.uuid4().hex[:10]}",
            student_id=student_id,
            attempt_id=attempt_id,
            module_code=gap.module_code,
            topic=gap.topic,
            mastery=round(gap.mastery, 4),
            accuracy=round(gap.accuracy, 2),
            confidence=round(gap.confidence, 2),
            severity=gap.severity,
            gap_type=gap.gap_type,
            questions_seen=gap.questions_seen,
            evidence=gap.evidence_json(),
            status="open",
            detected_at=now,
        )
        db.add(record)
        stored.append(record)

    return stored


def topic_priorities(gaps: Sequence[SkillGap]) -> Dict[str, float]:
    """Selection weights for the adaptive engine.

    Feeds ``select_next_item(topic_priority=...)`` so a later exam preferentially
    probes topics the student is known to be weak in, turning the gap analysis
    into a closed feedback loop rather than a one-off report.
    """
    priority: Dict[str, float] = {}
    for gap in gaps:
        boost = {"critical": 0.5, "moderate": 0.3, "minor": 0.15}.get(gap.severity, 0.2)
        # Scale by evidence so a shaky diagnosis doesn't dominate item selection.
        priority[gap.topic] = round(boost * (0.5 + 0.5 * gap.evidence_strength), 4)
    return priority


def summarise(gaps: Sequence[SkillGap]) -> Dict[str, Any]:
    """Aggregate view for dashboards."""
    if not gaps:
        return {
            "gapCount": 0,
            "critical": 0,
            "moderate": 0,
            "minor": 0,
            "byType": {},
            "weakestTopic": None,
            "meanMastery": None,
        }

    by_type: Dict[str, int] = {}
    for gap in gaps:
        by_type[gap.gap_type] = by_type.get(gap.gap_type, 0) + 1

    return {
        "gapCount": len(gaps),
        "critical": sum(1 for g in gaps if g.severity == "critical"),
        "moderate": sum(1 for g in gaps if g.severity == "moderate"),
        "minor": sum(1 for g in gaps if g.severity == "minor"),
        "byType": by_type,
        "weakestTopic": gaps[0].topic,
        "meanMastery": round(sum(g.mastery for g in gaps) / len(gaps), 3),
    }
