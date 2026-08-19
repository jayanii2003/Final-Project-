"""
Grounded micro-lesson generation — the "G" in RAG.

Three generators behind one interface, chosen by which credentials exist:

``anthropic``   Claude via the official ``anthropic`` SDK, using structured
                outputs so the lesson comes back as schema-valid JSON rather
                than prose we have to parse.
``openai``      GPT via the official ``openai`` SDK (the stack the original
                project targeted), using its json_schema response format.
``extractive``  A fully offline generator that assembles the lesson from the
                retrieved chunks themselves.

The extractive path is not a stub — it is the **default** when no API key is
configured, and it produces a genuinely useful lesson because the retrieved
chunks are already the relevant course material. It sacrifices fluency, not
substance, and it can never hallucinate: every sentence it emits came verbatim
from an instructor-uploaded document.

Grounding
---------
Every generator receives the same numbered context built by the retriever and
is instructed to use only that context. The returned lesson carries the chunk
citations, so an instructor can audit exactly which material taught a student
what. ``grounded`` is set only when retrieval actually supplied context.
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from ai.rag.retriever import RetrievalResult
from core.config import settings

logger = logging.getLogger(__name__)

MAX_CONTEXT_CHARS = 6000

# ── Structured-output schema ─────────────────────────────────────────────────
# Deliberately limited to constructs both providers' structured-output modes
# support: no minLength/maxLength, no numeric bounds, additionalProperties
# false on every object.
LESSON_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "Short lesson title."},
        "summary": {
            "type": "string",
            "description": "One or two sentences naming the specific misunderstanding.",
        },
        "content": {
            "type": "string",
            "description": (
                "The explanation, 150-300 words, in Markdown. Teach the concept "
                "the student got wrong, grounded in the supplied context."
            ),
        },
        "key_points": {
            "type": "array",
            "description": "Three to five takeaways.",
            "items": {"type": "string"},
        },
        "worked_example": {
            "type": "string",
            "description": "A concrete worked example applying the concept.",
        },
        "common_mistakes": {
            "type": "array",
            "description": "Two or three specific mistakes learners make here.",
            "items": {"type": "string"},
        },
        "practice_questions": {
            "type": "array",
            "description": "Two or three multiple-choice practice questions.",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "options": {"type": "array", "items": {"type": "string"}},
                    "correct_answer": {
                        "type": "string",
                        "description": "Must exactly match one entry in options.",
                    },
                    "explanation": {"type": "string"},
                },
                "required": ["text", "options", "correct_answer", "explanation"],
                "additionalProperties": False,
            },
        },
        "estimated_minutes": {
            "type": "integer",
            "description": "Realistic study time, between 3 and 15.",
        },
    },
    "required": [
        "title",
        "summary",
        "content",
        "key_points",
        "worked_example",
        "common_mistakes",
        "practice_questions",
        "estimated_minutes",
    ],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You write targeted micro-lessons for university students who \
just got specific exam questions wrong.

Ground every explanation in the COURSE MATERIAL provided in the user message. \
That material is the authoritative source: prefer its terminology, notation and \
definitions over your own phrasing so the lesson matches what the student was \
taught. If the material does not cover something the lesson needs, you may fill \
the gap from general knowledge, but never contradict the material.

Address the student's specific error rather than lecturing the whole topic. When \
you are told the student answered confidently but incorrectly, name the \
plausible-but-wrong intuition explicitly — that misconception is the lesson's \
real subject. When you are told they hesitated, assume shaky fundamentals and \
rebuild from the definition.

Write to the student in second person, plainly and without preamble. Practice \
questions must be answerable from the lesson, and each correct_answer must \
exactly match one of that question's options."""


@dataclass
class GeneratedLesson:
    """A generated lesson plus provenance."""

    title: str
    summary: str
    content: str
    key_points: List[str] = field(default_factory=list)
    worked_example: str = ""
    common_mistakes: List[str] = field(default_factory=list)
    practice_questions: List[Dict[str, Any]] = field(default_factory=list)
    estimated_minutes: int = 5
    generator: str = "extractive"
    grounded: bool = False
    citations: List[Dict[str, Any]] = field(default_factory=list)
    retrieval_score: float = 0.0
    generation_ms: float = 0.0
    warning: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "summary": self.summary,
            "content": self.content,
            "keyPoints": self.key_points,
            "workedExample": self.worked_example,
            "commonMistakes": self.common_mistakes,
            "practiceQuestions": self.practice_questions,
            "estimatedMinutes": self.estimated_minutes,
            "generator": self.generator,
            "grounded": self.grounded,
            "citations": self.citations,
            "retrievalScore": round(self.retrieval_score, 4),
            "generationMs": round(self.generation_ms, 2),
            "warning": self.warning,
        }


def _build_user_prompt(
    *,
    topic: str,
    module_name: Optional[str],
    context: str,
    gap_summary: Optional[str],
    missed_questions: Sequence[Dict[str, Any]],
) -> str:
    """Assemble the grounded user message."""
    parts: List[str] = []
    parts.append(f"TOPIC: {topic}")
    if module_name:
        parts.append(f"MODULE: {module_name}")
    if gap_summary:
        parts.append(f"\nDIAGNOSIS: {gap_summary}")

    if missed_questions:
        parts.append("\nQUESTIONS THE STUDENT GOT WRONG:")
        for index, question in enumerate(missed_questions[:5], start=1):
            text = str(question.get("question_text") or question.get("text") or "").strip()
            given = question.get("student_answer")
            correct = question.get("correct_answer")
            line = f"{index}. {text}"
            if given:
                line += f"\n   They answered: {given}"
            if correct:
                line += f"\n   Correct answer: {correct}"
            confidence = question.get("confidence")
            if confidence is not None:
                line += f"\n   Behavioural confidence while answering: {round(float(confidence))}/100"
            parts.append(line)

    if context:
        parts.append("\nCOURSE MATERIAL (numbered excerpts):\n" + context)
    else:
        parts.append(
            "\nCOURSE MATERIAL: none available — rely on general knowledge and say so "
            "if a detail is course-specific."
        )

    parts.append(
        "\nWrite the micro-lesson now, targeting the specific errors above."
    )
    return "\n".join(parts)


# ── Anthropic ────────────────────────────────────────────────────────────────

def _generate_anthropic(system: str, user: str) -> tuple[Dict[str, Any], Optional[str]]:
    """Generate via Claude using structured outputs.

    Returns ``(payload, warning)``. Raises on unrecoverable failure so the
    caller can fall through to the extractive generator.
    """
    import anthropic

    client = anthropic.Anthropic(
        api_key=settings.ANTHROPIC_API_KEY,
        timeout=settings.LLM_TIMEOUT_SECONDS,
    )
    try:
        response = client.messages.create(
            model=settings.ANTHROPIC_MODEL,
            max_tokens=settings.LLM_MAX_TOKENS,
            system=system,
            messages=[{"role": "user", "content": user}],
            output_config={"format": {"type": "json_schema", "schema": LESSON_SCHEMA}},
        )
    except anthropic.NotFoundError as exc:
        raise RuntimeError(
            f"Unknown Anthropic model {settings.ANTHROPIC_MODEL!r}: {exc}"
        ) from exc
    except anthropic.AuthenticationError as exc:
        raise RuntimeError("Anthropic API key is invalid.") from exc
    except anthropic.RateLimitError as exc:
        raise RuntimeError("Anthropic rate limit reached; try again shortly.") from exc
    except anthropic.APIStatusError as exc:
        raise RuntimeError(f"Anthropic API error {exc.status_code}: {exc.message}") from exc
    except anthropic.APIConnectionError as exc:
        raise RuntimeError("Could not reach the Anthropic API.") from exc

    # A safety classifier can decline the request: HTTP 200, empty content.
    # Reading content[0] unconditionally would raise IndexError here.
    if response.stop_reason == "refusal":
        raise RuntimeError(
            "Claude declined to generate this lesson (safety classifier)."
        )

    warning = None
    if response.stop_reason == "max_tokens":
        warning = "The lesson was truncated by the output token limit."

    text = next((b.text for b in response.content if b.type == "text"), "")
    if not text.strip():
        raise RuntimeError("Claude returned an empty response.")
    return json.loads(text), warning


# ── OpenAI ───────────────────────────────────────────────────────────────────

def _generate_openai(system: str, user: str) -> tuple[Dict[str, Any], Optional[str]]:
    """Generate via OpenAI using its json_schema response format."""
    from openai import (  # noqa: PLC0415
        APIConnectionError,
        APIStatusError,
        AuthenticationError,
        OpenAI,
        RateLimitError,
    )

    client = OpenAI(
        api_key=settings.OPENAI_API_KEY, timeout=settings.LLM_TIMEOUT_SECONDS
    )
    try:
        response = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            max_tokens=settings.LLM_MAX_TOKENS,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            response_format={
                "type": "json_schema",
                "json_schema": {
                    "name": "micro_lesson",
                    "strict": True,
                    "schema": LESSON_SCHEMA,
                },
            },
        )
    except AuthenticationError as exc:
        raise RuntimeError("OpenAI API key is invalid.") from exc
    except RateLimitError as exc:
        raise RuntimeError("OpenAI rate limit reached; try again shortly.") from exc
    except APIStatusError as exc:
        raise RuntimeError(f"OpenAI API error {exc.status_code}.") from exc
    except APIConnectionError as exc:
        raise RuntimeError("Could not reach the OpenAI API.") from exc

    choice = response.choices[0]
    warning = (
        "The lesson was truncated by the output token limit."
        if choice.finish_reason == "length"
        else None
    )
    content = choice.message.content or ""
    if not content.strip():
        raise RuntimeError("OpenAI returned an empty response.")
    return json.loads(content), warning


# ── Extractive (offline default) ─────────────────────────────────────────────

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(])")
_WHITESPACE_RUN = re.compile(r"\s+")


def _split_sentences(text: str) -> List[str]:
    """Split into sentences, collapsing internal whitespace.

    Chunks preserve the source document's line wrapping, so a sentence lifted
    straight out of one arrives with newlines mid-clause and renders badly.
    """
    return [
        _WHITESPACE_RUN.sub(" ", s).strip()
        for s in _SENTENCE_SPLIT.split(text or "")
        if s.strip()
    ]


def _keyword_set(topic: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", topic.lower()) if len(w) > 2}


def _generate_extractive(
    *,
    topic: str,
    module_name: Optional[str],
    retrieval: RetrievalResult,
    gap_summary: Optional[str],
    missed_questions: Sequence[Dict[str, Any]],
) -> Dict[str, Any]:
    """Assemble a lesson from retrieved material without an LLM.

    Selects the sentences that overlap most with the topic and the missed
    questions, so the lesson leads with the material most likely to address the
    actual error rather than the first paragraph of the first chunk.
    """
    keywords = _keyword_set(topic)
    for question in missed_questions[:5]:
        keywords |= _keyword_set(str(question.get("question_text") or question.get("text") or ""))

    # Explanatory prose teaches; a question restated does not. Instructor
    # material outranks question chunks for the lesson *body*, even when the
    # question's wording overlaps the topic more densely — the missed questions
    # are already used verbatim as the practice set below.
    source_weight = {"material": 1.0, "manual": 1.0, "outcome": 0.85, "question": 0.5}

    # Score every sentence in the retrieved context by keyword overlap,
    # keeping retrieval order as the tie-break so higher-ranked chunks win.
    scored: List[tuple[float, int, str]] = []
    for rank, item in enumerate(retrieval.results):
        weight = source_weight.get(item.chunk.source_type, 0.8)
        for sentence in _split_sentences(item.chunk.content):
            if len(sentence) < 40:
                continue
            # A sentence that is itself a question is being asked, not taught.
            if sentence.rstrip().endswith("?"):
                continue
            words = _keyword_set(sentence)
            overlap = len(words & keywords)
            if overlap == 0:
                continue
            # Normalise by sentence length so a long sentence doesn't win purely
            # by containing more words.
            density = overlap / (len(words) ** 0.5 or 1.0)
            scored.append((density * weight - rank * 0.01, rank, sentence))

    scored.sort(key=lambda t: t[0], reverse=True)
    selected = [s for _score, _rank, s in scored[:6]]

    if not selected:
        # No keyword overlap: fall back to the leading sentences of the best chunk.
        if retrieval.results:
            selected = _split_sentences(retrieval.results[0].chunk.content)[:4]
        else:
            selected = []

    if selected:
        body = " ".join(selected)
        content = (
            f"Your responses on **{topic}** show a gap worth closing before you "
            f"move on. Here is what the course material says, drawn from "
            f"{len(retrieval.results)} relevant passage(s):\n\n{body}\n\n"
            f"Re-read the definitions above, then work through the practice "
            f"questions below without looking back."
        )
        key_points = selected[:4]
    else:
        content = (
            f"Your responses on **{topic}** show a gap worth closing. No indexed "
            f"course material covers this topic yet, so start from your lecture "
            f"notes: write out the core definition in your own words, then find "
            f"one worked example and one counter-example. Ask your lecturer to "
            f"upload material for this topic so future lessons can be more specific."
        )
        key_points = [
            f"Write out the definition of {topic} from memory, then check it.",
            f"Find one worked example of {topic} and one case where it does not apply.",
            "Redo the questions you missed without referring to your notes.",
        ]

    # Turn the missed questions into practice items — the student's actual
    # errors are the most relevant practice available.
    practice: List[Dict[str, Any]] = []
    for question in missed_questions[:3]:
        text = str(question.get("question_text") or question.get("text") or "").strip()
        if not text:
            continue
        correct = question.get("correct_answer")
        options = question.get("options") or []
        if isinstance(options, str):
            try:
                options = json.loads(options)
            except (json.JSONDecodeError, TypeError):
                options = []
        practice.append(
            {
                "text": text,
                "options": options if isinstance(options, list) else [],
                "correct_answer": correct,
                "explanation": (
                    question.get("explanation")
                    or f"Review the {topic} material above — this is the concept being tested."
                ),
            }
        )

    if not practice:
        practice = [
            {
                "text": f"In your own words, what is the core idea behind {topic}?",
                "options": [],
                "correct_answer": None,
                "explanation": "Compare your answer against the key points above.",
            }
        ]

    mistakes: List[str] = []
    for question in missed_questions[:2]:
        given = question.get("student_answer")
        correct = question.get("correct_answer")
        if given and correct and str(given) != str(correct):
            mistakes.append(f"Answering “{given}” where the answer is “{correct}”.")
    if not mistakes:
        mistakes = [
            f"Confusing {topic} with a superficially similar concept.",
            "Recalling the definition but not applying it to a new problem.",
        ]

    return {
        "title": f"Closing your gap in {topic}",
        "summary": gap_summary or f"A targeted review of {topic} based on your exam responses.",
        "content": content,
        "key_points": key_points,
        "worked_example": (
            selected[0]
            if selected
            else f"Work through one example of {topic} step by step, writing out every stage."
        ),
        "common_mistakes": mistakes,
        "practice_questions": practice,
        "estimated_minutes": max(3, min(15, 3 + len(selected))),
    }


# ── Normalisation ────────────────────────────────────────────────────────────

def _coerce_str_list(value: Any, limit: int = 8) -> List[str]:
    if isinstance(value, str):
        return [value] if value.strip() else []
    if not isinstance(value, list):
        return []
    return [str(item).strip() for item in value if str(item).strip()][:limit]


def _normalise_practice(value: Any) -> List[Dict[str, Any]]:
    """Validate practice questions, dropping ones whose answer isn't an option.

    A structured-output schema guarantees the *shape* but not that
    ``correct_answer`` actually appears in ``options`` — an item that fails that
    check would be unanswerable, so it is repaired or dropped.
    """
    if not isinstance(value, list):
        return []
    cleaned: List[Dict[str, Any]] = []
    for item in value[:5]:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", "")).strip()
        if not text:
            continue
        options = [str(o).strip() for o in (item.get("options") or []) if str(o).strip()]
        answer = item.get("correct_answer")
        answer = str(answer).strip() if answer is not None else None
        if options and answer and answer not in options:
            match = next((o for o in options if o.lower() == answer.lower()), None)
            if match:
                answer = match
            else:
                logger.warning(
                    "Dropping generated practice question: correct_answer %r not in options",
                    answer,
                )
                continue
        cleaned.append(
            {
                "text": text,
                "options": options,
                "correct_answer": answer,
                "explanation": str(item.get("explanation", "")).strip(),
            }
        )
    return cleaned


def generate_micro_lesson(
    *,
    topic: str,
    retrieval: RetrievalResult,
    module_name: Optional[str] = None,
    gap_summary: Optional[str] = None,
    missed_questions: Optional[Sequence[Dict[str, Any]]] = None,
    force_generator: Optional[str] = None,
) -> GeneratedLesson:
    """Produce a grounded micro-lesson for one skill gap.

    Falls back to the extractive generator whenever an LLM path is unavailable
    or fails, so lesson generation never hard-fails on the student's behalf.
    """
    started = time.perf_counter()
    missed = list(missed_questions or [])
    context = retrieval.context_text(max_chars=MAX_CONTEXT_CHARS)
    provider = (force_generator or settings.resolved_llm_provider()).lower()

    payload: Optional[Dict[str, Any]] = None
    warning: Optional[str] = None
    used = "extractive"

    if provider in {"anthropic", "openai"}:
        user_prompt = _build_user_prompt(
            topic=topic,
            module_name=module_name,
            context=context,
            gap_summary=gap_summary,
            missed_questions=missed,
        )
        try:
            if provider == "anthropic":
                payload, warning = _generate_anthropic(SYSTEM_PROMPT, user_prompt)
            else:
                payload, warning = _generate_openai(SYSTEM_PROMPT, user_prompt)
            used = provider
        except ImportError:
            logger.warning(
                "The %s SDK is not installed; using the extractive generator.", provider
            )
            warning = f"The {provider} SDK is not installed."
        except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
            logger.warning("Malformed %s response (%s); using extractive.", provider, exc)
            warning = f"{provider} returned an unusable response."
        except Exception as exc:  # noqa: BLE001 - never fail a student's lesson
            logger.warning("%s generation failed (%s); using extractive.", provider, exc)
            warning = str(exc)

    if payload is None:
        payload = _generate_extractive(
            topic=topic,
            module_name=module_name,
            retrieval=retrieval,
            gap_summary=gap_summary,
            missed_questions=missed,
        )
        used = "extractive"

    try:
        minutes = int(payload.get("estimated_minutes", 5) or 5)
    except (TypeError, ValueError):
        minutes = 5

    return GeneratedLesson(
        title=str(payload.get("title") or f"Reviewing {topic}").strip(),
        summary=str(payload.get("summary") or "").strip(),
        content=str(payload.get("content") or "").strip(),
        key_points=_coerce_str_list(payload.get("key_points")),
        worked_example=str(payload.get("worked_example") or "").strip(),
        common_mistakes=_coerce_str_list(payload.get("common_mistakes"), limit=5),
        practice_questions=_normalise_practice(payload.get("practice_questions")),
        estimated_minutes=max(3, min(15, minutes)),
        generator=used,
        grounded=bool(retrieval.results),
        citations=retrieval.citations(),
        retrieval_score=retrieval.top_score,
        generation_ms=(time.perf_counter() - started) * 1000.0,
        warning=warning,
    )


def generator_status() -> Dict[str, Any]:
    """Reported on the admin panel so the active generator is never implicit."""
    provider = settings.resolved_llm_provider()
    return {
        "provider": provider if provider != "none" else "extractive",
        "llmConfigured": provider != "none",
        "model": (
            settings.ANTHROPIC_MODEL
            if provider == "anthropic"
            else settings.OPENAI_MODEL if provider == "openai" else None
        ),
        "fallback": "extractive (offline, grounded in retrieved material)",
    }
