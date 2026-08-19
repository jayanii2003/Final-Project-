"""
Reinforcement-learning policy for adaptive difficulty control.

The agent decides, after every answered question, whether the next item should
be **easier**, the **same**, or **harder**. Unlike a pure IRT selector — which
only ever targets maximum information — the RL agent optimises a reward that
also accounts for how the learner *behaved* while answering, so a student who
is technically scoring well but showing stress and hesitation gets a different
trajectory from one who is answering fluently.

State
-----
A four-factor discretisation, chosen because it keeps the table small enough
(5 × 3 × 3 × 3 = 135 states × 3 actions) to converge from the few hundred
transitions a real cohort produces, rather than the millions a neural policy
would need:

    ability   θ bucket            5 levels
    confidence typing composite   3 levels
    hesitation pause behaviour    3 levels
    momentum   answer streak      3 levels

Reward
------
Four terms, blended (see :func:`compute_reward`):

``challenge_fit``
    Peaks when the served item's success probability sits at
    :data:`TARGET_SUCCESS_PROBABILITY` (0.75) — the zone of proximal
    development. Too easy and too hard are both penalised.

``information_gain``
    Fisher information ``p(1-p)``, normalised. Rewards items that actually
    sharpen the ability estimate.

``affect``
    Rewards confident, unhesitant engagement and penalises stress. This is the
    term that makes the policy behavioural rather than purely psychometric.

``progress``
    Reduction in the standard error of θ — did we learn something about the
    student by asking this?

Algorithms
----------
Both are *tabular*, which is a deliberate choice for this data regime.

``qlearning``
    Off-policy TD control with ε-greedy exploration and decaying ε.

``ppo``
    Proximal Policy Optimization with a clipped surrogate objective, a tabular
    softmax policy, a learned value baseline, and an entropy bonus. Tabular
    parameterisation keeps PPO's stability guarantees while remaining
    sample-efficient enough to be trained on live exam traffic.

``hybrid`` (default)
    Averages the two normalised action distributions. Q-learning converges fast
    on the frequently-visited states; PPO's entropy bonus keeps the rarely-hit
    states from collapsing onto a single action prematurely.
"""

from __future__ import annotations

import json
import logging
import math
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple

from core.config import settings

logger = logging.getLogger(__name__)

# ── Action space ─────────────────────────────────────────────────────────────
ACTION_EASIER = "easier"
ACTION_SAME = "same"
ACTION_HARDER = "harder"
ACTIONS: Tuple[str, ...] = (ACTION_EASIER, ACTION_SAME, ACTION_HARDER)

# Difficulty adjustment, in θ units, applied to the item-selection target.
ACTION_DELTA: Dict[str, float] = {
    ACTION_EASIER: -0.75,
    ACTION_SAME: 0.0,
    ACTION_HARDER: 0.75,
}

# The success probability the policy is rewarded for hitting.
TARGET_SUCCESS_PROBABILITY = 0.75

# Below this episode length, advantages are scaled but not mean-centred.
# See the note in ``PPOPolicy.update_trajectory``.
_MIN_STEPS_FOR_ADVANTAGE_CENTERING = 8

# Reward blend weights (sum to 1.0).
REWARD_WEIGHTS = {
    "challenge_fit": 0.40,
    "information_gain": 0.20,
    "affect": 0.25,
    "progress": 0.15,
}


# ── State ────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class AdaptiveState:
    """Discretised learner state used as the RL table key."""

    ability: int      # 0-4
    confidence: int   # 0-2
    hesitation: int   # 0-2
    momentum: int     # 0-2

    def key(self) -> str:
        return f"a{self.ability}c{self.confidence}h{self.hesitation}m{self.momentum}"

    @staticmethod
    def from_signals(
        theta: float,
        confidence: float,
        hesitation: float,
        correct_streak: int,
        incorrect_streak: int,
    ) -> "AdaptiveState":
        """Bucket continuous signals into the discrete state."""
        # θ ∈ [-3, 3] → 5 buckets.
        ability = min(4, max(0, int((max(-3.0, min(3.0, theta)) + 3.0) / 6.0 * 5.0)))
        # Confidence / hesitation ∈ [0, 100] → 3 buckets at 40 and 70.
        conf_bucket = 0 if confidence < 40 else (1 if confidence < 70 else 2)
        hes_bucket = 0 if hesitation < 30 else (1 if hesitation < 60 else 2)
        # Momentum: losing / neutral / winning.
        if correct_streak >= 2:
            momentum = 2
        elif incorrect_streak >= 2:
            momentum = 0
        else:
            momentum = 1
        return AdaptiveState(ability, conf_bucket, hes_bucket, momentum)


# ── Reward ───────────────────────────────────────────────────────────────────

def compute_reward(
    *,
    was_correct: bool,
    success_probability: float,
    confidence: float,
    hesitation: float,
    stress: float,
    theta_se_before: float,
    theta_se_after: float,
) -> Tuple[float, Dict[str, float]]:
    """Reward for one (state, action) step.

    Returns the scalar reward in ``[-1, 1]`` and the component breakdown, which
    is persisted so an instructor can see *why* the engine made a choice.
    """
    p = max(1e-6, min(1.0 - 1e-6, success_probability))

    # ── Challenge fit: 1.0 at the target, falling off either side ────────────
    # Normalised by the larger side so the penalty is symmetric in *proportion*
    # rather than in absolute probability.
    distance = abs(p - TARGET_SUCCESS_PROBABILITY)
    max_distance = max(TARGET_SUCCESS_PROBABILITY, 1.0 - TARGET_SUCCESS_PROBABILITY)
    challenge_fit = 1.0 - (distance / max_distance)

    # ── Information gain: Fisher information, normalised to its 0.25 maximum ─
    information_gain = (p * (1.0 - p)) / 0.25

    # ── Affect: confident, unhesitant, unstressed engagement ─────────────────
    affect = (
        0.45 * (confidence / 100.0)
        + 0.30 * (1.0 - hesitation / 100.0)
        + 0.25 * (1.0 - stress / 100.0)
    )
    # Centre on zero so a neutral affective state neither rewards nor punishes.
    affect = (affect - 0.5) * 2.0

    # ── Progress: how much the ability estimate sharpened ────────────────────
    se_reduction = max(0.0, theta_se_before - theta_se_after)
    progress = min(1.0, se_reduction / 0.25)

    reward = (
        REWARD_WEIGHTS["challenge_fit"] * challenge_fit
        + REWARD_WEIGHTS["information_gain"] * information_gain
        + REWARD_WEIGHTS["affect"] * affect
        + REWARD_WEIGHTS["progress"] * progress
    )

    # A correct answer on an item that was well-targeted is the ideal outcome;
    # nudge slightly so the policy prefers achievable challenge over pure
    # information-maximisation at p = 0.5.
    if was_correct and challenge_fit > 0.6:
        reward += 0.05
    elif not was_correct and p > 0.85:
        # Failing an item we were confident they'd pass means θ was overestimated.
        reward -= 0.10

    components = {
        "challengeFit": round(challenge_fit, 4),
        "informationGain": round(information_gain, 4),
        "affect": round(affect, 4),
        "progress": round(progress, 4),
    }
    return max(-1.0, min(1.0, reward)), components


# ── Policies ─────────────────────────────────────────────────────────────────

def _softmax(values: Sequence[float]) -> List[float]:
    """Numerically stable softmax."""
    if not values:
        return []
    peak = max(values)
    exps = [math.exp(v - peak) for v in values]
    total = sum(exps) or 1.0
    return [e / total for e in exps]


class QLearningPolicy:
    """Tabular off-policy TD control."""

    algorithm = "qlearning"

    def __init__(
        self,
        weights: Optional[Dict[str, Dict[str, float]]] = None,
        epsilon: Optional[float] = None,
    ) -> None:
        self.q: Dict[str, Dict[str, float]] = weights or {}
        self.epsilon = settings.RL_EPSILON if epsilon is None else epsilon
        self.alpha = settings.RL_LEARNING_RATE
        self.gamma = settings.RL_DISCOUNT

    def _row(self, state_key: str) -> Dict[str, float]:
        if state_key not in self.q:
            self.q[state_key] = {action: 0.0 for action in ACTIONS}
        row = self.q[state_key]
        for action in ACTIONS:
            row.setdefault(action, 0.0)
        return row

    def action_values(self, state_key: str) -> Dict[str, float]:
        return dict(self._row(state_key))

    def distribution(self, state_key: str) -> Dict[str, float]:
        """Softmax over Q-values, for blending with PPO."""
        row = self._row(state_key)
        probs = _softmax([row[a] for a in ACTIONS])
        return dict(zip(ACTIONS, probs))

    def select(self, state_key: str, *, explore: bool = True) -> Tuple[str, str]:
        """ε-greedy action selection. Returns ``(action, source)``."""
        if explore and random.random() < self.epsilon:
            return random.choice(ACTIONS), "explore"
        row = self._row(state_key)
        # An all-zero row means this state is unvisited. ``max`` would silently
        # return whichever action happens to be first in the tuple, dressing an
        # arbitrary choice up as a decision. Fall back to ACTION_SAME instead,
        # which leaves item selection to pure IRT targeting — the correct
        # behaviour before the policy has learned anything.
        if all(abs(row[a]) < 1e-9 for a in ACTIONS):
            return ACTION_SAME, "untrained"
        return max(ACTIONS, key=lambda a: row[a]), "policy"

    def update(
        self, state_key: str, action: str, reward: float, next_state_key: Optional[str],
        *, terminal: bool = False,
    ) -> float:
        """One TD(0) backup. Returns the TD error."""
        row = self._row(state_key)
        current = row.get(action, 0.0)
        if terminal or not next_state_key:
            target = reward
        else:
            next_row = self._row(next_state_key)
            target = reward + self.gamma * max(next_row[a] for a in ACTIONS)
        td_error = target - current
        row[action] = current + self.alpha * td_error
        return td_error

    def decay_epsilon(self) -> None:
        self.epsilon = max(
            settings.RL_EPSILON_MIN, self.epsilon * settings.RL_EPSILON_DECAY
        )

    def export(self) -> Dict[str, Dict[str, float]]:
        return self.q


class PPOPolicy:
    """Tabular PPO with a clipped surrogate objective and value baseline.

    State/action preferences are stored as logits; ``advantage`` is computed
    against a learned tabular value function. The clip keeps a single unlucky
    exam from swinging the policy, which matters because episodes here are
    short (5-20 steps) and noisy.
    """

    algorithm = "ppo"

    def __init__(self, weights: Optional[Dict[str, Dict[str, float]]] = None) -> None:
        weights = weights or {}
        self.logits: Dict[str, Dict[str, float]] = weights.get("logits", {})
        self.values: Dict[str, float] = weights.get("values", {})
        self.lr = settings.PPO_LR
        self.clip = settings.PPO_CLIP
        self.gamma = settings.RL_DISCOUNT
        self.entropy_coef = settings.PPO_ENTROPY_COEF

    def _row(self, state_key: str) -> Dict[str, float]:
        if state_key not in self.logits:
            self.logits[state_key] = {action: 0.0 for action in ACTIONS}
        row = self.logits[state_key]
        for action in ACTIONS:
            row.setdefault(action, 0.0)
        return row

    def distribution(self, state_key: str) -> Dict[str, float]:
        row = self._row(state_key)
        probs = _softmax([row[a] for a in ACTIONS])
        return dict(zip(ACTIONS, probs))

    def value(self, state_key: str) -> float:
        return self.values.get(state_key, 0.0)

    def select(self, state_key: str, *, explore: bool = True) -> Tuple[str, str]:
        """Sample from the policy (on-policy) or take the mode (greedy)."""
        probs = self.distribution(state_key)
        if not explore:
            return max(ACTIONS, key=lambda a: probs[a]), "policy"
        roll = random.random()
        cumulative = 0.0
        for action in ACTIONS:
            cumulative += probs[action]
            if roll <= cumulative:
                return action, "policy"
        return ACTIONS[-1], "policy"

    def update_trajectory(
        self, trajectory: Sequence[Dict[str, object]], *, epochs: int = 4
    ) -> Dict[str, float]:
        """Run the clipped PPO update over one episode.

        ``trajectory`` entries need ``state_key``, ``action``, ``reward`` and
        optionally ``next_state_key``.
        """
        if not trajectory:
            return {"steps": 0, "meanAdvantage": 0.0, "policyLoss": 0.0}

        # ── Discounted returns ───────────────────────────────────────────────
        returns: List[float] = []
        running = 0.0
        for step in reversed(trajectory):
            running = float(step.get("reward", 0.0)) + self.gamma * running
            returns.append(running)
        returns.reverse()

        # ── Advantages against the value baseline ────────────────────────────
        advantages: List[float] = []
        for step, ret in zip(trajectory, returns):
            state_key = str(step["state_key"])
            advantages.append(ret - self.value(state_key))

        # Advantage scaling.
        #
        # Textbook PPO mean-centres and divides by the batch standard deviation.
        # That is only valid for a *large* batch. An exam episode is 5-20 steps,
        # and mean-centring such a short all-positive-advantage episode forces
        # half the steps negative — actively pushing the policy *away* from
        # actions that were rewarded. So we only centre once the episode is long
        # enough for the batch mean to be meaningful; below that we merely bound
        # the magnitude and rely on the learned value baseline (which is centred
        # across episodes) to supply the zero point.
        if len(advantages) >= _MIN_STEPS_FOR_ADVANTAGE_CENTERING:
            mean_adv = sum(advantages) / len(advantages)
            var = sum((a - mean_adv) ** 2 for a in advantages) / len(advantages)
            std = math.sqrt(var) or 1.0
            advantages = [(a - mean_adv) / std for a in advantages]
        else:
            scale = max(1.0, max(abs(a) for a in advantages))
            advantages = [a / scale for a in advantages]

        # ── Old action probabilities, fixed for the whole update ─────────────
        old_probs: List[float] = []
        for step in trajectory:
            dist = self.distribution(str(step["state_key"]))
            old_probs.append(max(1e-8, dist[str(step["action"])]))

        policy_loss_total = 0.0
        for _ in range(epochs):
            for step, advantage, old_prob in zip(trajectory, advantages, old_probs):
                state_key = str(step["state_key"])
                action = str(step["action"])
                row = self._row(state_key)
                dist = self.distribution(state_key)
                new_prob = max(1e-8, dist[action])

                ratio = new_prob / old_prob
                clipped_ratio = max(1.0 - self.clip, min(1.0 + self.clip, ratio))
                # The surrogate objective is the min of the two terms; the
                # gradient vanishes when the clipped branch is selected.
                unclipped_obj = ratio * advantage
                clipped_obj = clipped_ratio * advantage
                policy_loss_total += -min(unclipped_obj, clipped_obj)

                if unclipped_obj <= clipped_obj:
                    # Softmax gradient: ∂log π(a|s)/∂logit_j = 1{j=a} − π(j|s)
                    scale = self.lr * advantage * ratio
                    for candidate in ACTIONS:
                        indicator = 1.0 if candidate == action else 0.0
                        row[candidate] += scale * (indicator - dist[candidate])

                # Entropy bonus keeps rarely-visited states exploratory.
                # ∂H/∂z_i = -p_i (log p_i + H), for H = -Σ p log p. Ascending
                # this gradient pushes the distribution toward uniform.
                entropy = -sum(
                    dist[c] * math.log(max(dist[c], 1e-8)) for c in ACTIONS
                )
                for candidate in ACTIONS:
                    prob = dist[candidate]
                    row[candidate] += (
                        self.entropy_coef
                        * self.lr
                        * (-prob * (math.log(max(prob, 1e-8)) + entropy))
                    )

                # Keep logits bounded so softmax cannot saturate to a hard argmax.
                for candidate in ACTIONS:
                    row[candidate] = max(-8.0, min(8.0, row[candidate]))

        # ── Value-function regression toward observed returns ────────────────
        for step, ret in zip(trajectory, returns):
            state_key = str(step["state_key"])
            current = self.value(state_key)
            self.values[state_key] = current + self.lr * (ret - current)

        steps = len(trajectory)
        return {
            "steps": steps,
            "meanAdvantage": round(sum(advantages) / steps, 4),
            "policyLoss": round(policy_loss_total / max(1, steps * epochs), 4),
        }

    def export(self) -> Dict[str, object]:
        return {"logits": self.logits, "values": self.values}


class AdaptiveRLAgent:
    """Facade combining both policies according to ``RL_ALGORITHM``."""

    def __init__(
        self,
        q_weights: Optional[Dict] = None,
        ppo_weights: Optional[Dict] = None,
        *,
        epsilon: Optional[float] = None,
        algorithm: Optional[str] = None,
    ) -> None:
        self.algorithm = (algorithm or settings.RL_ALGORITHM).lower()
        self.q_policy = QLearningPolicy(q_weights, epsilon=epsilon)
        self.ppo_policy = PPOPolicy(ppo_weights)

    def distribution(self, state_key: str) -> Dict[str, float]:
        if self.algorithm == "qlearning":
            return self.q_policy.distribution(state_key)
        if self.algorithm == "ppo":
            return self.ppo_policy.distribution(state_key)
        q_dist = self.q_policy.distribution(state_key)
        ppo_dist = self.ppo_policy.distribution(state_key)
        return {a: 0.5 * q_dist[a] + 0.5 * ppo_dist[a] for a in ACTIONS}

    def select_action(self, state_key: str, *, explore: bool = True) -> Tuple[str, str, Dict[str, float]]:
        """Pick the next difficulty action.

        Returns ``(action, source, distribution)`` where ``source`` is one of
        ``policy`` / ``explore`` / ``untrained`` for decision provenance.
        """
        if self.algorithm == "qlearning":
            action, source = self.q_policy.select(state_key, explore=explore)
            return action, source, self.q_policy.distribution(state_key)
        if self.algorithm == "ppo":
            action, source = self.ppo_policy.select(state_key, explore=explore)
            return action, source, self.ppo_policy.distribution(state_key)

        # Hybrid: explore with the Q-policy's ε, otherwise take the blended mode.
        if explore and random.random() < self.q_policy.epsilon:
            return random.choice(ACTIONS), "explore", self.distribution(state_key)
        dist = self.distribution(state_key)
        q_row = self.q_policy.action_values(state_key)
        untrained = all(abs(v) < 1e-9 for v in q_row.values()) and all(
            abs(v) < 1e-9 for v in self.ppo_policy.logits.get(state_key, {}).values()
        )
        if untrained:
            # Defer to IRT rather than break a three-way tie arbitrarily.
            return ACTION_SAME, "untrained", dist
        return max(ACTIONS, key=lambda a: dist[a]), "policy", dist

    def observe(
        self,
        state_key: str,
        action: str,
        reward: float,
        next_state_key: Optional[str],
        *,
        terminal: bool = False,
    ) -> float:
        """Online Q-learning backup for a single transition."""
        return self.q_policy.update(
            state_key, action, reward, next_state_key, terminal=terminal
        )

    def finish_episode(self, trajectory: Sequence[Dict[str, object]]) -> Dict[str, float]:
        """End-of-exam PPO update plus ε decay."""
        stats = self.ppo_policy.update_trajectory(trajectory)
        self.q_policy.decay_epsilon()
        return stats

    # ── Serialisation ────────────────────────────────────────────────────────

    def export_q(self) -> str:
        return json.dumps(self.q_policy.export(), separators=(",", ":"))

    def export_ppo(self) -> str:
        return json.dumps(self.ppo_policy.export(), separators=(",", ":"))

    @property
    def epsilon(self) -> float:
        return self.q_policy.epsilon


def load_weights(raw: Optional[str]) -> Optional[Dict]:
    """Parse a persisted weight blob, tolerating corruption."""
    if not raw:
        return None
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        logger.warning("Could not parse persisted RL weights; starting fresh")
        return None
    return parsed if isinstance(parsed, dict) else None


def describe_action(action: str) -> str:
    """Student-facing explanation of an adaptive decision."""
    return {
        ACTION_EASIER: "Stepping back to consolidate the fundamentals",
        ACTION_SAME: "Staying at this level to confirm understanding",
        ACTION_HARDER: "Increasing the challenge",
    }.get(action, "Adjusting difficulty")
