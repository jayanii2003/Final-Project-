"""
Tests for the RAG pipeline, skill-gap analyzer, and the end-to-end adaptive flow.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from ai.rag.chunker import chunk_text, count_tokens
from ai.rag.embeddings import (
    cosine_similarity,
    deserialize_vector,
    embed_text,
    serialize_vector,
)
from ai.skill_gap import analyse_attempt, summarise, topic_priorities
from core.config import settings
from tests.conftest import fluent_keystrokes


# ── Chunking ─────────────────────────────────────────────────────────────────

def test_chunker_respects_the_token_budget_with_overlap() -> None:
    text = " ".join(f"Sentence number {i} explains a concept in detail." for i in range(120))
    chunks = chunk_text(text, max_tokens=60, overlap_tokens=15)
    assert len(chunks) > 1
    # Allow modest overshoot: a chunk is only cut on a sentence boundary.
    assert all(chunk.token_count <= 90 for chunk in chunks)
    # Consecutive chunks must share content, or a definition split across a
    # boundary would retrieve from neither side.
    first_words = set(chunks[0].content.split())
    second_words = set(chunks[1].content.split())
    assert first_words & second_words


def test_chunker_handles_degenerate_input() -> None:
    assert chunk_text("") == []
    assert chunk_text("   \n\n  ") == []
    single = chunk_text("One short sentence about databases and normalization forms.")
    assert len(single) == 1


def test_chunker_captures_headings() -> None:
    text = (
        "Third Normal Form\n\n"
        "A relation is in third normal form when no non-key attribute is "
        "transitively dependent on the primary key of that relation.\n\n"
        "Boyce-Codd Normal Form\n\n"
        "BCNF requires every determinant in the relation to be a candidate key."
    )
    chunks = chunk_text(text, max_tokens=40, overlap_tokens=5)
    assert any(chunk.heading for chunk in chunks)


def test_oversized_single_sentence_is_split() -> None:
    monster = "word " * 500
    chunks = chunk_text(monster, max_tokens=50, overlap_tokens=10)
    assert len(chunks) > 1
    assert all(count_tokens(chunk.content) <= 55 for chunk in chunks)


# ── Embeddings ───────────────────────────────────────────────────────────────

def test_embeddings_are_deterministic_and_normalised() -> None:
    first = embed_text("database normalization and transitive dependencies")
    second = embed_text("database normalization and transitive dependencies")
    assert first == second
    assert cosine_similarity(first, second) == pytest.approx(1.0, abs=1e-6)


def test_related_text_scores_higher_than_unrelated_text() -> None:
    query = embed_text("which normal form removes transitive dependencies")
    related = embed_text(
        "Third normal form eliminates transitive dependencies between non-key attributes."
    )
    unrelated = embed_text(
        "Breadth-first search uses a queue to explore a graph level by level."
    )
    assert cosine_similarity(query, related) > cosine_similarity(query, unrelated)


def test_character_ngrams_survive_inflection() -> None:
    """Lexical-only matching would miss 'normalisation' for 'normalization'."""
    a = embed_text("normalization of relational schemas")
    b = embed_text("normalisation of relational schemas")
    assert cosine_similarity(a, b) > 0.75


def test_empty_text_embeds_to_a_zero_vector() -> None:
    vector = embed_text("")
    assert len(vector) == settings.RAG_EMBEDDING_DIM
    assert not any(vector)
    assert cosine_similarity(vector, embed_text("anything")) == 0.0


def test_vector_serialisation_round_trips() -> None:
    original = embed_text("transaction isolation levels and phantom reads")
    restored = deserialize_vector(serialize_vector(original))
    assert len(restored) == len(original)
    assert cosine_similarity(original, restored) == pytest.approx(1.0, abs=1e-5)
    assert deserialize_vector(None) == []
    assert deserialize_vector("not base64 %%%") == []


# ── Skill-gap analyzer ───────────────────────────────────────────────────────

def _response(topic, correct, confidence, difficulty="Intermediate"):
    return {
        "topic": topic,
        "is_correct": correct,
        "difficulty": difficulty,
        "confidence": confidence,
    }


def test_gap_types_map_to_the_accuracy_confidence_quadrants() -> None:
    gaps = analyse_attempt(
        [
            # Confidently wrong -> a misconception, not ignorance.
            _response("Normalization", False, 88),
            _response("Normalization", False, 85),
            # Hesitant and wrong -> shaky fundamentals.
            _response("SQL", False, 20),
            _response("SQL", True, 25),
            # Right but unsure -> needs confirmation, not re-teaching.
            _response("Transactions", True, 22),
            _response("Transactions", True, 28),
        ]
    )
    by_topic = {gap.topic: gap.gap_type for gap in gaps}
    assert by_topic["Normalization"] == "knowledge"
    assert by_topic["SQL"] == "fluency"
    assert by_topic["Transactions"] == "confidence"


def test_a_mastered_topic_is_not_reported_as_a_gap() -> None:
    """The mastery posterior is shrunk toward a pessimistic prior, so gating on
    it alone reported a gap for every perfectly-answered short topic."""
    gaps = analyse_attempt(
        [
            _response("Indexing", True, 90, "Advanced"),
            _response("SQL", True, 88),
            _response("SQL", True, 91, "Advanced"),
        ]
    )
    assert gaps == []


def test_thin_evidence_is_never_escalated_to_critical() -> None:
    gaps = analyse_attempt([_response("Deadlocks", False, 50, "Advanced")])
    assert len(gaps) == 1
    assert gaps[0].severity == "minor"
    assert gaps[0].evidence_strength < 0.5


def test_repeated_failure_escalates_severity() -> None:
    gaps = analyse_attempt([_response("Normalization", False, 80) for _ in range(10)])
    assert gaps[0].severity == "critical"
    assert gaps[0].evidence_strength > 0.5


def test_harder_items_carry_more_evidential_weight() -> None:
    easy = analyse_attempt([_response("A", True, 50, "Beginner")] * 4)
    hard = analyse_attempt([_response("A", True, 50, "Advanced")] * 4)
    easy_mastery = easy[0].mastery if easy else 1.0
    hard_mastery = hard[0].mastery if hard else 1.0
    assert hard_mastery >= easy_mastery


def test_gaps_are_ordered_worst_first_and_summarised() -> None:
    gaps = analyse_attempt(
        [
            _response("Severe", False, 85),
            _response("Severe", False, 82),
            _response("Severe", False, 80),
            _response("Mild", True, 30),
            _response("Mild", True, 32),
        ]
    )
    assert gaps[0].topic == "Severe"
    summary = summarise(gaps)
    assert summary["weakestTopic"] == "Severe"
    assert summary["gapCount"] == len(gaps)
    assert sum(summary["byType"].values()) == len(gaps)

    priorities = topic_priorities(gaps)
    assert priorities["Severe"] > priorities["Mild"]


def test_summarise_handles_no_gaps() -> None:
    summary = summarise([])
    assert summary["gapCount"] == 0 and summary["weakestTopic"] is None


# ── Corpus + retrieval through the API ───────────────────────────────────────

def test_corpus_is_seeded_and_consistent(
    client: TestClient, lecturer_headers: dict
) -> None:
    stats = client.get("/api/corpus/stats", headers=lecturer_headers).json()
    assert stats["totalChunks"] > 0
    assert stats["needsRebuild"] is False
    # All three source families should be represented.
    assert {"material", "question", "outcome"} <= set(stats["bySourceType"])


def test_hybrid_retrieval_finds_the_relevant_passage(
    client: TestClient, lecturer_headers: dict
) -> None:
    response = client.post(
        "/api/corpus/search",
        headers=lecturer_headers,
        json={
            "query": "which normal form eliminates transitive dependencies",
            "module_code": "CS303",
            "top_k": 5,
        },
    )
    assert response.status_code == 200
    body = response.json()
    assert body["denseUsed"] and body["lexicalUsed"], "both retrievers should fire"
    assert body["results"], "retrieval returned nothing"
    joined = " ".join(hit["content"].lower() for hit in body["results"])
    assert "transitive" in joined
    # Retrieval must be fast — it runs inside the lesson-generation path.
    assert body["latencyMs"] < 500


def test_retrieval_falls_back_when_a_topic_has_no_material(
    client: TestClient, lecturer_headers: dict
) -> None:
    """An unknown topic must widen to the module rather than return nothing."""
    response = client.post(
        "/api/corpus/search",
        headers=lecturer_headers,
        json={"query": "quantum entanglement", "module_code": "CS303", "topic": "Nonexistent"},
    )
    assert response.status_code == 200
    assert response.json()["candidateCount"] > 0


# ── End-to-end adaptive flow ─────────────────────────────────────────────────

WRONG_ON_NORMALIZATION = {
    "Q1025": "2NF",
    "Q1026": "No partial dependencies",
    "Q1027": "It has a transitive dependency",
    "Q1028": "DROP",
    "Q1029": "LEFT OUTER JOIN",
    "Q1030": "Atomicity, Consistency, Isolation, Durability",
    "Q1031": "Read Committed",
    "Q1032": "B+ tree index",
}


def test_full_adaptive_exam_grades_scores_diagnoses_and_remediates(
    client: TestClient, student_headers: dict
) -> None:
    """The whole feedback loop, in one pass."""
    start = client.post(
        "/api/adaptive/exam-001/start", headers=student_headers, json={"resume": False}
    )
    assert start.status_code == 201, start.text
    session = start.json()
    session_id = session["sessionId"]
    question = session["question"]

    # Nothing that reveals the answer may appear in a served question.
    assert "correctAnswer" not in question and "explanation" not in question

    # Answering an item we were not served must be refused.
    assert (
        client.post(
            f"/api/adaptive/session/{session_id}/answer",
            headers=student_headers,
            json={"question_id": "Q9999", "student_answer": "x"},
        ).status_code
        == 409
    )

    latencies: list[float] = []
    answered = 0
    outcomes: list[bool] = []
    served_ids: set[str] = set()

    while question is not None and answered < 30:
        assert question["id"] not in served_ids, "an item was served twice"
        served_ids.add(question["id"])

        response = client.post(
            f"/api/adaptive/session/{session_id}/answer",
            headers=student_headers,
            json={
                "question_id": question["id"],
                "student_answer": WRONG_ON_NORMALIZATION.get(question["id"], "unknown"),
                "time_taken_seconds": 20,
                "first_keystroke_delay_ms": 600,
                "keystrokes": fluent_keystrokes(45),
            },
        )
        assert response.status_code == 200, response.text
        data = response.json()
        answered += 1
        latencies.append(data["latencyMs"])
        outcomes.append(data["feedback"]["isCorrect"])

        # Feedback is only revealed after the answer is committed.
        assert data["feedback"]["correctAnswer"] is not None
        assert data["ability"]["thetaStandardError"] > 0
        assert data["withinBudget"] is True

        if data["isComplete"]:
            assert data["stopReason"]
            break
        question = data["nextQuestion"]

    assert answered >= 5
    assert any(outcomes) and not all(outcomes), "grading produced a uniform result"
    assert max(latencies) < settings.ADAPTIVE_LATENCY_BUDGET_MS

    # ── Finish ───────────────────────────────────────────────────────────────
    finish = client.post(
        f"/api/adaptive/session/{session_id}/finish", headers=student_headers
    )
    assert finish.status_code == 200, finish.text
    report = finish.json()

    # The original always returned 0 because the client hardcoded is_correct.
    assert report["score"] > 0
    assert report["correctCount"] == sum(outcomes)
    assert report["questionsAnswered"] == answered
    assert report["latencyMs"] < settings.ADAPTIVE_LATENCY_BUDGET_MS
    assert report["typingMetrics"]["confidenceScore"] > 0

    # ── Diagnosis ────────────────────────────────────────────────────────────
    gaps = {gap["topic"]: gap for gap in report["skillGaps"]}
    assert "Normalization" in gaps
    assert gaps["Normalization"]["gapType"] == "knowledge", (
        "confident-but-wrong should read as a misconception"
    )
    assert report["reinforcementLearning"]["steps"] == answered

    # ── Remediation ──────────────────────────────────────────────────────────
    gap_id = report["skillGapIds"][0]
    lesson_response = client.get(
        f"/api/micro-lesson/gap/{gap_id}", headers=student_headers
    )
    assert lesson_response.status_code == 200, lesson_response.text
    lesson = lesson_response.json()["lesson"]
    assert lesson_response.json()["cached"] is False
    assert lesson["grounded"] is True
    assert lesson["citations"], "a grounded lesson must cite its sources"
    assert lesson["content"].strip()
    assert lesson["practiceQuestions"]
    # Practice answers must not ship with the question.
    for practice in lesson["practiceQuestions"]:
        assert "correctAnswer" not in practice and "correct_answer" not in practice

    # Second read is served from cache, not regenerated.
    assert (
        client.get(f"/api/micro-lesson/gap/{gap_id}", headers=student_headers).json()[
            "cached"
        ]
        is True
    )


def test_finishing_twice_is_idempotent(
    client: TestClient, student_headers: dict
) -> None:
    start = client.post(
        "/api/adaptive/exam-003/start", headers=student_headers, json={"resume": False}
    ).json()
    session_id = start["sessionId"]
    question = start["question"]

    while question is not None:
        data = client.post(
            f"/api/adaptive/session/{session_id}/answer",
            headers=student_headers,
            json={
                "question_id": question["id"],
                "student_answer": "Singleton",
                "time_taken_seconds": 10,
                "keystrokes": fluent_keystrokes(20),
            },
        ).json()
        if data["isComplete"]:
            break
        question = data["nextQuestion"]

    first = client.post(
        f"/api/adaptive/session/{session_id}/finish", headers=student_headers
    )
    second = client.post(
        f"/api/adaptive/session/{session_id}/finish", headers=student_headers
    )
    assert first.status_code == second.status_code == 200
    assert first.json()["attemptId"] == second.json()["attemptId"]
    assert first.json()["score"] == second.json()["score"]


def test_session_can_be_resumed(client: TestClient, student_headers: dict) -> None:
    start = client.post(
        "/api/adaptive/exam-002/start", headers=student_headers, json={"resume": False}
    ).json()
    session_id = start["sessionId"]

    state = client.get(
        f"/api/adaptive/session/{session_id}/state", headers=student_headers
    )
    assert state.status_code == 200
    assert state.json()["question"]["id"] == start["question"]["id"]

    resumed = client.post(
        "/api/adaptive/exam-002/start", headers=student_headers, json={"resume": True}
    ).json()
    assert resumed["resumed"] is True
    assert resumed["sessionId"] == session_id


def test_another_student_cannot_drive_someone_elses_session(
    client: TestClient, student_headers: dict, admin_headers: dict
) -> None:
    start = client.post(
        "/api/adaptive/exam-001/start", headers=student_headers, json={"resume": True}
    ).json()
    # An admin is not a student and must be refused by the student-only guard.
    response = client.post(
        f"/api/adaptive/session/{start['sessionId']}/answer",
        headers=admin_headers,
        json={"question_id": start["question"]["id"], "student_answer": "x"},
    )
    assert response.status_code == 403
