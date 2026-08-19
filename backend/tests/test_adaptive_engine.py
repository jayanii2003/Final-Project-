"""
Unit tests for the adaptive engine, RL agent, grading, and typing analyzer.
"""

from __future__ import annotations

import math

import pytest

from ai.adaptive_engine import (
    calibrate_item,
    effective_ability,
    estimate_theta_mle,
    item_information,
    probability_correct,
    select_next_item,
    should_stop,
)
from ai.grading import grade_answer, normalise
from ai.rl_agent import (
    ACTIONS,
    AdaptiveRLAgent,
    AdaptiveState,
    compute_reward,
)
from ai.typing_analyzer import analyze_keystrokes, analyze_response


# ── IRT ──────────────────────────────────────────────────────────────────────

def test_probability_correct_is_monotonic_in_ability() -> None:
    probabilities = [probability_correct(theta, 0.0) for theta in (-3, -1, 0, 1, 3)]
    assert probabilities == sorted(probabilities)
    assert probability_correct(0.0, 0.0) == pytest.approx(0.5)


def test_probability_correct_does_not_overflow() -> None:
    """A mis-calibrated item could otherwise raise OverflowError in math.exp."""
    assert probability_correct(-3.0, 999.0) == pytest.approx(0.0, abs=1e-9)
    assert probability_correct(3.0, -999.0) == pytest.approx(1.0, abs=1e-9)


def test_information_peaks_where_difficulty_matches_ability() -> None:
    on_target = item_information(0.5, 0.5)
    off_target = item_information(0.5, 2.5)
    assert on_target > off_target
    assert on_target == pytest.approx(0.25, abs=1e-9)


def test_theta_estimation_handles_all_correct_and_all_wrong() -> None:
    """A pure MLE diverges to +/-infinity on these patterns; the MAP prior does not."""
    all_correct, se_correct = estimate_theta_mle(
        [{"is_correct": True, "difficulty": "Advanced"}] * 5
    )
    all_wrong, se_wrong = estimate_theta_mle(
        [{"is_correct": False, "difficulty": "Beginner"}] * 5
    )
    assert math.isfinite(all_correct) and math.isfinite(all_wrong)
    assert -3.0 <= all_wrong < all_correct <= 3.0
    assert 0.0 < se_correct < 1.0 and 0.0 < se_wrong < 1.0


def test_theta_precision_improves_with_more_responses() -> None:
    _, se_few = estimate_theta_mle([{"is_correct": True, "difficulty": "Intermediate"}])
    _, se_many = estimate_theta_mle(
        [{"is_correct": i % 2 == 0, "difficulty": "Intermediate"} for i in range(20)]
    )
    assert se_many < se_few


def test_empty_response_set_returns_the_prior() -> None:
    theta, se = estimate_theta_mle([])
    assert theta == 0.0 and se == 1.0


def test_item_calibration_ignores_thin_evidence() -> None:
    assert calibrate_item(3, 1, 0.5) == 0.5  # too few exposures to move
    hard = calibrate_item(60, 6, 0.0)        # 10% pass rate -> harder
    easy = calibrate_item(60, 54, 0.0)       # 90% pass rate -> easier
    assert hard > easy


# ── Biometric fusion ─────────────────────────────────────────────────────────

def test_confidence_raises_and_hesitation_lowers_effective_ability() -> None:
    base = 0.0
    confident = effective_ability(base, confidence=95, hesitation=5, sample_quality="high")
    hesitant = effective_ability(base, confidence=10, hesitation=90, sample_quality="high")
    assert confident > base > hesitant


def test_unusable_keystroke_sample_does_not_shift_ability() -> None:
    """Multiple-choice answers produce almost no typing; the biometric term must
    not inject noise there."""
    assert effective_ability(
        0.7, confidence=99, hesitation=0, sample_quality="none"
    ) == 0.7


# ── Reinforcement learning ───────────────────────────────────────────────────

def test_reward_peaks_at_the_target_success_probability() -> None:
    kwargs = dict(
        was_correct=True, confidence=70, hesitation=20, stress=20,
        theta_se_before=0.9, theta_se_after=0.8,
    )
    on_target, _ = compute_reward(success_probability=0.75, **kwargs)
    too_easy, _ = compute_reward(success_probability=0.99, **kwargs)
    too_hard, _ = compute_reward(success_probability=0.05, **kwargs)
    assert on_target > too_easy and on_target > too_hard


def test_reward_accounts_for_behaviour_not_just_correctness() -> None:
    kwargs = dict(
        was_correct=True, success_probability=0.75,
        theta_se_before=0.9, theta_se_after=0.8,
    )
    calm, _ = compute_reward(confidence=90, hesitation=10, stress=10, **kwargs)
    stressed, _ = compute_reward(confidence=20, hesitation=85, stress=90, **kwargs)
    assert calm > stressed


def test_reward_is_bounded() -> None:
    for probability in (0.001, 0.5, 0.999):
        for correct in (True, False):
            reward, _ = compute_reward(
                was_correct=correct,
                success_probability=probability,
                confidence=100 if correct else 0,
                hesitation=0 if correct else 100,
                stress=0 if correct else 100,
                theta_se_before=1.0,
                theta_se_after=0.1,
            )
            assert -1.0 <= reward <= 1.0


def test_state_discretisation_is_stable_and_bounded() -> None:
    for theta in (-5.0, -3.0, 0.0, 3.0, 5.0):
        state = AdaptiveState.from_signals(theta, 50, 50, 0, 0)
        assert 0 <= state.ability <= 4
    winning = AdaptiveState.from_signals(0.0, 50, 50, 3, 0)
    losing = AdaptiveState.from_signals(0.0, 50, 50, 0, 3)
    assert winning.momentum == 2 and losing.momentum == 0
    assert AdaptiveState.from_signals(0.0, 50, 50, 0, 0).key() == "a2c1h1m1"


def test_untrained_policy_defers_to_irt() -> None:
    """An unvisited state must not dress an arbitrary argmax up as a decision."""
    agent = AdaptiveRLAgent()
    action, source, _ = agent.select_action("a2c1h1m1", explore=False)
    assert source == "untrained"
    assert action == "same"


def test_q_learning_reinforces_rewarded_actions() -> None:
    agent = AdaptiveRLAgent(algorithm="qlearning")
    state = "a2c1h1m1"
    before = agent.q_policy.action_values(state)["harder"]
    for _ in range(20):
        agent.observe(state, "harder", 0.9, state)
    after = agent.q_policy.action_values(state)["harder"]
    assert after > before
    action, source, _ = agent.select_action(state, explore=False)
    assert action == "harder" and source == "policy"


def test_ppo_increases_probability_of_rewarded_action_on_short_episodes() -> None:
    """Mean-centring advantages over a short all-positive episode forced half the
    steps negative and pushed the policy *away* from rewarded actions."""
    agent = AdaptiveRLAgent(algorithm="ppo")
    state = "a3c2h0m2"
    trajectory = [
        {"state_key": state, "action": "harder", "reward": 0.9},
        {"state_key": state, "action": "harder", "reward": 0.8},
    ]
    before = agent.ppo_policy.distribution(state)["harder"]
    for _ in range(5):
        agent.finish_episode(trajectory)
    after = agent.ppo_policy.distribution(state)["harder"]
    assert after > before


def test_ppo_distribution_stays_normalised() -> None:
    agent = AdaptiveRLAgent(algorithm="ppo")
    state = "a1c0h2m0"
    for _ in range(30):
        agent.finish_episode(
            [{"state_key": state, "action": "easier", "reward": 1.0}] * 3
        )
    distribution = agent.ppo_policy.distribution(state)
    assert sum(distribution.values()) == pytest.approx(1.0)
    assert all(0.0 <= p <= 1.0 for p in distribution.values())


def test_epsilon_decays_but_never_reaches_zero() -> None:
    agent = AdaptiveRLAgent()
    for _ in range(5000):
        agent.q_policy.decay_epsilon()
    assert 0.0 < agent.epsilon <= 0.02 + 1e-9


def test_policy_round_trips_through_serialisation() -> None:
    from ai.rl_agent import load_weights

    agent = AdaptiveRLAgent()
    agent.observe("a2c1h1m1", "harder", 0.75, "a3c1h1m1")
    restored = AdaptiveRLAgent(
        q_weights=load_weights(agent.export_q()),
        ppo_weights=load_weights(agent.export_ppo()),
    )
    assert restored.q_policy.action_values("a2c1h1m1")["harder"] == pytest.approx(
        agent.q_policy.action_values("a2c1h1m1")["harder"]
    )


# ── Item selection ───────────────────────────────────────────────────────────

BANK = [
    {"id": "easy", "difficulty": "Beginner", "topic": "T"},
    {"id": "medium", "difficulty": "Intermediate", "topic": "T"},
    {"id": "hard", "difficulty": "Advanced", "topic": "T"},
]


def test_selection_never_repeats_an_answered_item() -> None:
    agent = AdaptiveRLAgent()
    decision = select_next_item(
        agent=agent,
        theta=0.0,
        theta_standard_error=1.0,
        candidates=BANK,
        answered_ids=["easy", "medium"],
        explore=False,
    )
    assert decision.question["id"] == "hard"


def test_selection_reports_exhaustion_rather_than_raising() -> None:
    decision = select_next_item(
        agent=AdaptiveRLAgent(),
        theta=0.0,
        theta_standard_error=1.0,
        candidates=BANK,
        answered_ids=[q["id"] for q in BANK],
        explore=False,
    )
    assert decision.question is None and decision.exhausted is True


def test_selection_is_fast_enough_for_the_latency_budget() -> None:
    agent = AdaptiveRLAgent()
    big_bank = [
        {"id": f"q{i}", "difficulty": ["Beginner", "Intermediate", "Advanced"][i % 3],
         "topic": f"T{i % 12}"}
        for i in range(2000)
    ]
    decision = select_next_item(
        agent=agent,
        theta=0.4,
        theta_standard_error=0.7,
        candidates=big_bank,
        answered_ids=[],
        explore=False,
    )
    assert decision.question is not None
    # Two orders of magnitude of headroom against the 3s requirement.
    assert decision.latency_ms < 250


def test_topic_priority_biases_selection_toward_weak_areas() -> None:
    bank = [
        {"id": "strong", "difficulty": "Intermediate", "topic": "Strong"},
        {"id": "weak", "difficulty": "Intermediate", "topic": "Weak"},
    ]
    decision = select_next_item(
        agent=AdaptiveRLAgent(),
        theta=0.0,
        theta_standard_error=1.0,
        candidates=bank,
        answered_ids=[],
        explore=False,
        topic_priority={"Weak": 0.9},
    )
    assert decision.question["id"] == "weak"


# ── Stopping rule ────────────────────────────────────────────────────────────

def test_stopping_respects_the_minimum_question_count() -> None:
    stop, _ = should_stop(
        questions_answered=2, min_questions=5, max_questions=20,
        theta_standard_error=0.01, target_precision=0.35, candidates_remaining=10,
    )
    assert stop is False


def test_stopping_triggers_on_precision_and_on_exhaustion() -> None:
    precise, reason = should_stop(
        questions_answered=8, min_questions=5, max_questions=20,
        theta_standard_error=0.20, target_precision=0.35, candidates_remaining=10,
    )
    assert precise and "precision" in reason.lower()

    exhausted, reason = should_stop(
        questions_answered=3, min_questions=5, max_questions=20,
        theta_standard_error=0.9, target_precision=0.35, candidates_remaining=0,
    )
    assert exhausted and "further questions" in reason.lower()

    capped, reason = should_stop(
        questions_answered=20, min_questions=5, max_questions=20,
        theta_standard_error=0.9, target_precision=0.35, candidates_remaining=5,
    )
    assert capped and "maximum" in reason.lower()


# ── Grading ──────────────────────────────────────────────────────────────────

def test_mcq_grading_is_exact_but_tolerant_of_transport_format() -> None:
    options = ["1NF", "2NF", "3NF", "BCNF"]
    for answer in ("3NF", "3nf", " 3NF ", "C", "3"):
        result = grade_answer(
            student_answer=answer, correct_answer="3NF",
            question_type="MCQ", marks=5, options=options,
        )
        assert result.is_correct, answer
        assert result.marks_awarded == 5

    wrong = grade_answer(
        student_answer="2NF", correct_answer="3NF",
        question_type="MCQ", marks=5, options=options,
    )
    assert not wrong.is_correct and wrong.marks_awarded == 0


def test_unanswered_and_missing_reference_are_handled_distinctly() -> None:
    blank = grade_answer(student_answer="", correct_answer="3NF", marks=5)
    assert not blank.is_correct and blank.strategy == "unanswered"

    unmarkable = grade_answer(student_answer="anything", correct_answer=None, marks=5)
    assert not unmarkable.is_correct and unmarkable.needs_review


def test_short_answer_accepts_alternatives_and_minor_wording() -> None:
    result = grade_answer(
        student_answer="a queue", correct_answer="Queue|FIFO queue",
        question_type="Short Answer", marks=3,
    )
    assert result.is_correct and result.marks_awarded == 3

    wrong = grade_answer(
        student_answer="a stack", correct_answer="Queue|FIFO queue",
        question_type="Short Answer", marks=3,
    )
    assert not wrong.is_correct


def test_descriptive_grading_awards_partial_credit_and_flags_review() -> None:
    reference = (
        "Atomicity guarantees all-or-nothing execution, consistency preserves "
        "invariants, isolation hides concurrent intermediate state, durability "
        "survives failure."
    )
    full = grade_answer(
        student_answer=reference, correct_answer=reference,
        question_type="Descriptive", marks=10,
    )
    assert full.marks_awarded == 10 and full.needs_review

    partial = grade_answer(
        student_answer="Atomicity means all-or-nothing and durability survives failure.",
        correct_answer=reference, question_type="Descriptive", marks=10,
    )
    assert 0 < partial.marks_awarded < 10

    empty = grade_answer(
        student_answer="I am not sure about this at all.",
        correct_answer=reference, question_type="Descriptive", marks=10,
    )
    assert empty.marks_awarded == 0


def test_normalise_strips_accents_and_punctuation() -> None:
    assert normalise("  Café's  Menu! ") == "cafe s menu"


# ── Typing analysis ──────────────────────────────────────────────────────────

def test_flight_time_is_computed_from_raw_timestamps() -> None:
    """The frontend's derivation reduced algebraically to zero for every key, so
    a core biometric signal was always 0."""
    events = [
        {"key": "a", "down_ms": 0, "up_ms": 90},
        {"key": "b", "down_ms": 200, "up_ms": 290},
        {"key": "c", "down_ms": 400, "up_ms": 500},
    ]
    metrics = analyze_keystrokes(events, total_chars=3, time_seconds=1)
    assert metrics["avg_flight_ms"] > 0
    # Gaps are (200 - 90) and (400 - 290); the first key has no predecessor.
    assert metrics["avg_flight_ms"] == pytest.approx(110.0, abs=0.5)
    # Dwells are 90, 90, 100.
    assert metrics["avg_dwell_ms"] == pytest.approx(93.3, abs=0.5)


def test_empty_telemetry_yields_a_neutral_profile() -> None:
    metrics = analyze_keystrokes([], total_chars=0, time_seconds=0)
    assert metrics["confidence_score"] == 50.0
    assert metrics["sample_quality"] == "none"


def test_fluent_typing_scores_more_confident_than_hesitant_typing() -> None:
    from tests.conftest import fluent_keystrokes, hesitant_keystrokes

    fluent = analyze_keystrokes(fluent_keystrokes(60), total_chars=60, time_seconds=12)
    hesitant = analyze_keystrokes(
        hesitant_keystrokes(60), total_chars=48, time_seconds=40
    )
    assert fluent["confidence_score"] > hesitant["confidence_score"]
    assert fluent["hesitation_index"] < hesitant["hesitation_index"]
    assert fluent["stress_index"] < hesitant["stress_index"]


def test_rhythm_consistency_is_scale_invariant() -> None:
    """A slow but metronomic typist must read as consistent, not erratic."""
    def metronome(interval: int, dwell: int) -> list[dict]:
        events, clock = [], 0
        for _ in range(40):
            events.append({"key": "a", "down_ms": clock, "up_ms": clock + dwell})
            clock += interval
        return events

    fast = analyze_keystrokes(metronome(120, 60), total_chars=40, time_seconds=5)
    slow = analyze_keystrokes(metronome(600, 300), total_chars=40, time_seconds=24)
    assert fast["rhythm_consistency"] > 95
    assert slow["rhythm_consistency"] > 95


def test_feature_vector_accepts_the_format_the_client_actually_sends() -> None:
    """The client sends raw ``down_ms``/``up_ms`` and lets the server derive
    timing. Reading ``dwell_ms``/``flight_ms`` directly yielded an all-zero
    vector for every real request, so biometric enrolment rejected every genuine
    sample as "not enough keystroke data" — the MFA feature was unusable
    end-to-end even though its unit tests passed on pre-derived events.
    """
    from ai.typingdna import extract_feature_vector

    raw = [
        {"key": "c", "down_ms": i * 150, "up_ms": i * 150 + 85} for i in range(30)
    ]
    vector = extract_feature_vector(raw)
    assert any(vector), "raw down/up events must produce a usable vector"
    assert vector[0] == pytest.approx(85.0, abs=1.0), "mean dwell"
    assert vector[3] > 0, "mean flight must be derived, not zero"

    # The pre-derived form must keep working too.
    derived = [{"key": "c", "dwell_ms": 85, "flight_ms": 65} for _ in range(30)]
    assert any(extract_feature_vector(derived))

    # Empty input stays a zero vector rather than raising.
    assert extract_feature_vector([]) == [0.0] * 10


def test_enrolment_and_verification_round_trip_on_client_format() -> None:
    """Same-rhythm verifies, different-rhythm does not — on client-shaped events."""
    import asyncio

    from ai.typingdna import enrol_sample, extract_feature_vector, verify_sample

    def rhythm(seed: int, n: int = 40) -> list[dict]:
        events, clock = [], 0.0
        for i in range(n):
            dwell = 70 + ((i * seed) % 25)
            events.append(
                {"key": "c", "down_ms": round(clock), "up_ms": round(clock + dwell)}
            )
            clock += dwell + 120 + ((i * seed * 3) % 40)
        return events

    enrolled = []
    for _ in range(3):
        result = asyncio.run(
            enrol_sample(
                "test-user",
                typing_pattern=None,
                keystroke_events=rhythm(7),
                existing_vectors=enrolled,
            )
        )
        assert result.success, result.message
        enrolled.append(result.raw["vector"])
    assert len(enrolled) == 3

    same = asyncio.run(
        verify_sample(
            "test-user",
            typing_pattern=None,
            keystroke_events=rhythm(7),
            existing_vectors=enrolled,
        )
    )
    assert same.success and same.verified, f"score={same.score} threshold={same.threshold}"

    different = asyncio.run(
        verify_sample(
            "test-user",
            typing_pattern=None,
            keystroke_events=[
                {"key": "c", "down_ms": i * 900, "up_ms": i * 900 + 400}
                for i in range(40)
            ],
            existing_vectors=enrolled,
        )
    )
    assert not different.verified, f"impostor scored {different.score}"
    assert same.score > different.score


def test_long_initial_pause_registers_as_hesitation() -> None:
    from tests.conftest import fluent_keystrokes

    instant = analyze_response(
        fluent_keystrokes(40), answer_text="a" * 40,
        time_taken_seconds=8, first_keystroke_delay_ms=300,
    )
    stalled = analyze_response(
        fluent_keystrokes(40), answer_text="a" * 40,
        time_taken_seconds=8, first_keystroke_delay_ms=14000,
    )
    assert stalled["hesitation_index"] > instant["hesitation_index"]
    assert stalled["confidence_score"] < instant["confidence_score"]
