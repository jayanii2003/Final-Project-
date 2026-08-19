"""
Server-side answer grading.

This module exists because the original implementation trusted the client:
``submit_exam`` read ``is_correct`` and ``marks_awarded`` straight out of the
request body. That is both a correctness bug (the frontend hardcoded
``is_correct: false``, so every exam scored zero) and an integrity hole (any
student could POST full marks). Grading now happens only here, against the
question record, and the client is never told the correct answer until its
answer is final.

Grading strategies by question type
-----------------------------------
``MCQ`` / ``Multiple Choice`` / ``True/False``
    Exact match after normalisation. Also accepts an option *index* or letter
    ("B", "2"), because different frontends submit different things and a
    correct answer should not be marked wrong over transport format.

``Short Answer``
    Normalised comparison against the expected answer and any ``|``-separated
    accepted alternatives, then a token-overlap fallback so trivial wording
    differences ("a queue" vs "queue") are not penalised.

``Descriptive``
    Keyword-coverage scoring against the reference answer, awarding partial
    marks. Genuinely open questions are flagged ``needs_review`` so an
    instructor can override rather than having a keyword heuristic quietly
    decide a long-form grade.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

_PUNCTUATION = re.compile(r"[^\w\s]")
_WHITESPACE = re.compile(r"\s+")
_ARTICLES = frozenset({"a", "an", "the"})

# Short-answer token overlap needed to count as correct.
SHORT_ANSWER_THRESHOLD = 0.75
# Descriptive keyword coverage needed for full marks.
DESCRIPTIVE_FULL_CREDIT = 0.8
# Coverage below which no credit is awarded. Set deliberately low: keyword
# coverage of a long reference answer understates a correct-but-concise response
# (naming two of four ACID properties covers only ~a third of the reference's
# key terms), and every descriptive grade is flagged for human review anyway. A
# false zero is worse than a generous partial an instructor then adjusts down.
DESCRIPTIVE_PASS = 0.30

_MCQ_TYPES = {"mcq", "multiple choice", "multiple-choice", "true/false", "truefalse"}
_SHORT_TYPES = {"short answer", "short-answer", "fill in the blank", "one word"}
_LONG_TYPES = {"descriptive", "essay", "long answer", "structured"}


def normalise(text: Optional[str]) -> str:
    """Casefold, strip accents and punctuation, and collapse whitespace."""
    if text is None:
        return ""
    decomposed = unicodedata.normalize("NFKD", str(text))
    stripped = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    cleaned = _PUNCTUATION.sub(" ", stripped.casefold())
    return _WHITESPACE.sub(" ", cleaned).strip()


def _content_tokens(text: Optional[str]) -> List[str]:
    """Normalised tokens with articles removed."""
    return [t for t in normalise(text).split() if t not in _ARTICLES]


def _token_overlap(given: str, expected: str) -> float:
    """Symmetric token overlap in ``[0, 1]``.

    Uses the *smaller* token set as the denominator so a correct short answer
    embedded in a longer sentence still scores highly, while an answer that
    merely shares a word or two with a long reference does not.
    """
    given_tokens = set(_content_tokens(given))
    expected_tokens = set(_content_tokens(expected))
    if not given_tokens or not expected_tokens:
        return 0.0
    intersection = len(given_tokens & expected_tokens)
    return intersection / min(len(given_tokens), len(expected_tokens))


def _accepted_answers(correct_answer: Optional[str]) -> List[str]:
    """Split an answer field into accepted alternatives.

    Authors write ``"Queue|FIFO queue"`` to accept either form.
    """
    if not correct_answer:
        return []
    return [part.strip() for part in str(correct_answer).split("|") if part.strip()]


def _resolve_indexed_answer(answer: str, options: Sequence[str]) -> Optional[str]:
    """Map an index ("2") or letter ("B") answer onto the option it selects."""
    if not options:
        return None
    candidate = answer.strip()

    if candidate.isdigit():
        index = int(candidate)
        # Accept both 0-based and 1-based indices; 1-based is far more common in
        # UI payloads, so it wins when the value is ambiguous.
        if 1 <= index <= len(options):
            return options[index - 1]
        if 0 <= index < len(options):
            return options[index]
        return None

    if len(candidate) == 1 and candidate.isalpha():
        position = ord(candidate.upper()) - ord("A")
        if 0 <= position < len(options):
            return options[position]
    return None


@dataclass
class GradeResult:
    """The outcome of grading one answer."""

    is_correct: bool
    marks_awarded: float
    max_marks: float
    strategy: str
    similarity: float = 0.0
    needs_review: bool = False
    feedback: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "isCorrect": self.is_correct,
            "marksAwarded": round(self.marks_awarded, 2),
            "maxMarks": self.max_marks,
            "strategy": self.strategy,
            "similarity": round(self.similarity, 3),
            "needsReview": self.needs_review,
            "feedback": self.feedback,
        }


def _question_family(question_type: Optional[str]) -> str:
    kind = normalise(question_type)
    if kind in _MCQ_TYPES or "choice" in kind:
        return "mcq"
    if kind in _SHORT_TYPES:
        return "short"
    if kind in _LONG_TYPES:
        return "long"
    # An unknown type is graded as short answer: exact-ish matching is the
    # safest default, and it never silently awards marks for a wrong answer.
    return "short"


def grade_answer(
    *,
    student_answer: Optional[str],
    correct_answer: Optional[str],
    question_type: Optional[str] = "MCQ",
    marks: float = 5.0,
    options: Optional[Sequence[str]] = None,
) -> GradeResult:
    """Grade one answer against the authoritative question record."""
    max_marks = float(marks or 0.0)
    options = list(options or [])
    given = (student_answer or "").strip()

    if not given:
        return GradeResult(
            is_correct=False,
            marks_awarded=0.0,
            max_marks=max_marks,
            strategy="unanswered",
            feedback="No answer was submitted.",
        )

    accepted = _accepted_answers(correct_answer)
    if not accepted:
        # No reference answer on file — never guess. Flag for instructor review
        # rather than marking a possibly-correct answer wrong.
        return GradeResult(
            is_correct=False,
            marks_awarded=0.0,
            max_marks=max_marks,
            strategy="no-reference",
            needs_review=True,
            feedback="This question has no reference answer and needs manual marking.",
        )

    family = _question_family(question_type)

    # ── Multiple choice ──────────────────────────────────────────────────────
    if family == "mcq":
        resolved = _resolve_indexed_answer(given, options) or given
        normalised_given = normalise(resolved)
        for candidate in accepted:
            if normalised_given == normalise(candidate):
                return GradeResult(
                    is_correct=True,
                    marks_awarded=max_marks,
                    max_marks=max_marks,
                    strategy="mcq-exact",
                    similarity=1.0,
                    feedback="Correct.",
                )
        return GradeResult(
            is_correct=False,
            marks_awarded=0.0,
            max_marks=max_marks,
            strategy="mcq-exact",
            feedback=f"Incorrect — the correct answer is {accepted[0]}.",
        )

    # ── Short answer ─────────────────────────────────────────────────────────
    if family == "short":
        normalised_given = normalise(given)
        best = 0.0
        for candidate in accepted:
            if normalised_given == normalise(candidate):
                return GradeResult(
                    is_correct=True,
                    marks_awarded=max_marks,
                    max_marks=max_marks,
                    strategy="short-exact",
                    similarity=1.0,
                    feedback="Correct.",
                )
            best = max(best, _token_overlap(given, candidate))

        if best >= SHORT_ANSWER_THRESHOLD:
            return GradeResult(
                is_correct=True,
                marks_awarded=max_marks,
                max_marks=max_marks,
                strategy="short-overlap",
                similarity=best,
                feedback="Correct.",
            )
        # Close but not conclusive: award nothing automatically, but surface it
        # for review so a near-miss phrasing isn't silently lost.
        return GradeResult(
            is_correct=False,
            marks_awarded=0.0,
            max_marks=max_marks,
            strategy="short-overlap",
            similarity=best,
            needs_review=best >= 0.5,
            feedback=f"Incorrect — the expected answer is {accepted[0]}.",
        )

    # ── Descriptive ──────────────────────────────────────────────────────────
    reference_tokens = [t for t in set(_content_tokens(accepted[0])) if len(t) > 3]
    given_tokens = set(_content_tokens(given))
    if not reference_tokens:
        return GradeResult(
            is_correct=False,
            marks_awarded=0.0,
            max_marks=max_marks,
            strategy="descriptive",
            needs_review=True,
            feedback="This answer needs manual marking.",
        )

    coverage = len(given_tokens & set(reference_tokens)) / len(reference_tokens)

    if coverage >= DESCRIPTIVE_FULL_CREDIT:
        awarded, correct = max_marks, True
        feedback = "Correct — your answer covers the key points."
    elif coverage >= DESCRIPTIVE_PASS:
        # Partial credit, scaled across the pass..full band.
        span = DESCRIPTIVE_FULL_CREDIT - DESCRIPTIVE_PASS
        fraction = 0.5 + 0.5 * ((coverage - DESCRIPTIVE_PASS) / span)
        awarded, correct = round(max_marks * fraction, 2), False
        feedback = "Partially correct — some key points are missing."
    else:
        awarded, correct = 0.0, False
        feedback = "Incorrect — your answer misses the key points."

    return GradeResult(
        is_correct=correct,
        marks_awarded=awarded,
        max_marks=max_marks,
        strategy="descriptive-keyword",
        similarity=coverage,
        # Every long-form answer is reviewable: a keyword heuristic should
        # inform an instructor's grade, not replace it.
        needs_review=True,
        feedback=feedback,
    )


def grade_question_row(question: Any, student_answer: Optional[str]) -> GradeResult:
    """Grade against a ``QuestionDB`` row."""
    from api.deps import parse_options

    return grade_answer(
        student_answer=student_answer,
        correct_answer=question.correct_answer,
        question_type=question.type,
        marks=float(question.marks or 0),
        options=parse_options(question.options),
    )
