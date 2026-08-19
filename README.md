# Adaptive Exam Generator

An examination platform that adapts to *how* a student answers, not just
*whether* they answer correctly.

Traditional adaptive testing uses one signal: right or wrong. This system adds
keystroke dynamics — typing rhythm, hesitation before answering, and correction
behaviour — and feeds them into a reinforcement-learning policy that chooses each
next question. After the exam, a retrieval-augmented generation pipeline turns
the diagnosed weaknesses into micro-lessons grounded in the module's own
teaching material.

The result is a distinction a score alone cannot make: a student who answers
*confidently and wrongly* has a misconception, while one who answers *hesitantly
and correctly* needs reassurance. Those two need opposite interventions.

**Setup instructions: [SETUP.md](SETUP.md)** · **API docs: `/docs` once running**

---

## Table of contents

- [What it does](#what-it-does)
- [Architecture](#architecture)
- [The three engines](#the-three-engines)
- [Security](#security)
- [Running it](#running-it)
- [Project layout](#project-layout)
- [Testing](#testing)
- [Non-functional requirements](#non-functional-requirements)
- [Design decisions](#design-decisions)
- [What runs without API keys](#what-runs-without-api-keys)

---

## What it does

The full loop, per student:

```
sign in ──► adaptive exam ──► results ──► skill-gap diagnosis ──► micro-lesson ──► practice
   │            │                                                                     │
   │            └── each answer re-estimates ability and picks the next question       │
   │                                                                                  │
   └── password + typing-rhythm second factor              gap closes when practice ──┘
                                                            is answered correctly
```

Concretely, on each answered question the server:

1. **Grades** the answer against the question record — the client never sees the
   correct answer until its answer is committed.
2. **Analyses keystroke timings** into confidence, hesitation and stress scores.
3. **Re-estimates ability** (θ) by maximum *a posteriori* estimation over every
   response so far.
4. **Rewards the RL agent** for the item it chose, then asks it whether to go
   easier, stay, or go harder.
5. **Selects the next item** by fusing that decision with Fisher information and
   the behavioural signal.
6. **Checks the stopping rule** — the exam ends when θ is precise enough, not
   after a fixed count.

Median decision latency is **~9ms** against a 3-second requirement.

---

## Architecture

```
┌─────────────────────────── Frontend (Next.js 16, React 19, TS) ──────────────┐
│  Student portal          Instructor portal         Admin portal              │
│  ├ adaptive runner       ├ question bank           ├ user management         │
│  ├ results + gaps        ├ cohort analytics        ├ approval queue          │
│  ├ micro-lessons         ├ item analysis           ├ system health           │
│  └ exam history          └ CSV exports             └ audit trail             │
│                                                                             │
│  lib/keystroke.ts — captures dwell/flight timings (content never recorded)   │
│  lib/typingdna.ts — optional TypingDNA SDK bridge                            │
│  proxy.ts         — route guards (UX layer; the API is the real boundary)     │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │ JSON over HTTPS, httpOnly session cookie
┌─────────────────────────────────────┴───────────────────────────────────────┐
│                        Backend (FastAPI, Python 3.11+)                      │
│                                                                             │
│  api/          adaptive · auth · micro_lesson · analytics · corpus ·         │
│                questions · exams · modules · admin · reports                 │
│                                                                             │
│  ai/           adaptive_engine  IRT (2PL) + biometric fusion                 │
│                rl_agent         Q-learning + PPO                            │
│                grading          server-side marking                          │
│                typing_analyzer  keystroke → confidence/hesitation/stress     │
│                typingdna        TypingDNA client + local matcher            │
│                skill_gap        Bayesian mastery + gap typing               │
│                rag/             chunker · embeddings · vector store ·        │
│                                 retriever · generator · ingest              │
│                                                                             │
│  core/         config · crypto (AES-256-GCM at rest)                        │
│  auth/         passwords (PBKDF2) · security (JWT + RBAC) · firebase        │
│  database/     session · migrate (schema reconciliation)                     │
└─────────────────────────────────────┬───────────────────────────────────────┘
                                      │
                    ┌─────────────────┴─────────────────┐
                    │  SQLite (default) or PostgreSQL   │
                    │  18 tables · biometric columns    │
                    │  encrypted by ORM column type     │
                    └───────────────────────────────────┘
```

---

## The three engines

### 1. Adaptive engine — `ai/adaptive_engine.py`, `ai/rl_agent.py`

Three signals are fused, where a conventional system uses one.

**Item Response Theory (2PL).** Ability θ is estimated by MAP with a Normal
prior:

```
P(correct | θ) = 1 / (1 + exp(−a(θ − b)))
```

A 2-parameter model (difficulty `b` *and* discrimination `a`) rather than the
Rasch model, because real question banks contain items that separate strong from
weak students sharply and items that barely separate them at all. Carrying `a`
lets a well-calibrated item dominate selection, and lets `b` be **learned from
observed pass rates** instead of being fixed at three authored tiers forever.

The prior matters: a pure MLE diverges to ±∞ on all-correct or all-incorrect
response patterns — which is exactly what the first few items of an adaptive exam
produce.

**Reinforcement learning.** The agent chooses `easier` / `same` / `harder` from a
discretised state (ability × confidence × hesitation × momentum = 135 states).
The reward blends four terms:

| Term | Weight | Rewards |
|---|---|---|
| `challenge_fit` | 0.40 | success probability near 0.75 — the zone of proximal development |
| `information_gain` | 0.20 | Fisher information: items that actually sharpen the estimate |
| `affect` | 0.25 | confident, unhesitant engagement; penalises stress |
| `progress` | 0.15 | reduction in the standard error of θ |

Both **Q-learning** (off-policy TD control, ε-greedy with decay) and **PPO**
(clipped surrogate objective, learned value baseline, entropy bonus) are
implemented, with `hybrid` averaging their action distributions.

Both are *tabular*, deliberately. A cohort produces hundreds of transitions, not
millions; a neural policy would not converge on that, while a 135×3 table does.

**Biometric fusion.** The typing-derived confidence adjusts the *effective*
ability used for item targeting, scaled by sample quality — so a five-keystroke
multiple-choice answer cannot inject noise, while a sustained free-text answer
carries real weight.

**Stopping rule.** The exam ends when `SE(θ) ≤ target_precision`, bounded by
`min_questions`/`max_questions`. A consistent student is measured in fewer items,
which is the entire point of adaptive testing.

### 2. Skill-gap analyzer — `ai/skill_gap.py`

Mastery per topic is a **Beta-Binomial posterior**, not a raw ratio:

```
mastery = (correct + α) / (attempted + α + β)      α = 1, β = 1.5
```

Raw accuracy over three questions is a poor estimate — 0/1 reads as 0% and 1/1 as
100%, neither credible. The posterior shrinks small samples toward the prior, and
its *variance* quantifies confidence in the estimate itself, which is what
prevents a single unlucky item from being escalated to "critical". Item
difficulty weights the evidence: a correct Advanced answer counts for more.

Combining accuracy with behavioural confidence separates three failure modes that
identical scores hide:

| Accuracy | Confidence | Gap type | Intervention |
|---|---|---|---|
| low | **high** | `knowledge` | Name and correct the misconception |
| low | low | `fluency` | Drill the fundamentals |
| high | low | `confidence` | Reassure and confirm |
| high | high | *no gap* | Advance |

Diagnosed gaps feed back into item selection, so a later exam preferentially
probes known-weak topics — closing the loop.

### 3. RAG remediation — `ai/rag/`

```
material · questions · outcomes
        │
        ▼  chunker (recursive split, sentence-packed, overlapping)
   embeddings ── sentence-transformers (semantic) or hashing (offline)
        │
        ▼  hybrid retrieval
   ┌────────────┬─────────────┐
   │  cosine    │   BM25      │      fused with Reciprocal Rank Fusion
   └─────┬──────┴──────┬──────┘      (ranks, not scores — the scales differ)
         └──────┬───────┘
                ▼  diversify (cap chunks per source)
           generator ── Claude / GPT / grounded extractive
                ▼
        micro-lesson + practice questions + citations
```

**Why hybrid.** The two retrievers fail differently. BM25 nails exact
terminology (`3NF`, `ACID`) that any embedding blurs; the dense scorer handles
paraphrase. Fusing *ranks* rather than scores sidesteps the fact that cosine is
bounded in [0,1] while BM25 is unbounded and corpus-dependent.

**Grounding is verifiable.** Every lesson carries citations back to the chunks
that produced it, surfaced in the UI. An instructor can audit exactly what the
system taught and from which lecture.

**No vector database.** For a course corpus (hundreds to low tens of thousands of
chunks, filtered by module and topic before scoring), an exact in-process scan is
fast enough *and* exact. An ANN index would trade accuracy for a speedup that is
not needed, plus a second copy of the data to keep consistent.

---

## Security

| Concern | Implementation |
|---|---|
| Password storage | PBKDF2-HMAC-SHA256, 600k iterations, per-password salt, constant-time compare; legacy `sha256_crypt` hashes verify once and are re-hashed automatically |
| Sessions | Signed JWT in an `httpOnly` `SameSite=Lax` cookie (`Secure` in production) |
| Multi-factor | Password → typing biometric. A passing password yields only a short-lived `mfa_pending` token that **cannot** reach any protected route |
| Biometrics at rest | AES-256-GCM via SQLAlchemy `TypeDecorator` — the column type *cannot* hold plaintext |
| Authorisation | Role dependencies declared in each route signature; ownership checks on every student-scoped resource |
| Grading integrity | Marking happens only server-side, against the question record |
| Answer-key exposure | Whitelist projection — a new column on `questions` cannot leak by default |
| Brute force | 5 failures → 15-minute lockout, counted on the user row so it survives restarts and IP rotation |
| Account enumeration | Unknown email and wrong password return an identical response |
| Audit | Append-only log of every auth event and administrative action |
| Uploads | Server-generated filenames, content-type allowlist, size cap, resolved-path containment check |
| Data protection | Users can delete their own biometric profile; raw vectors purgeable on a retention schedule while academic records persist |

**Keystroke privacy.** Only *timing* is captured. Printable characters are
recorded as a placeholder (`"c"`), so the buffer cannot reconstruct what was
typed — the biometric signal is in the rhythm, not the content.

---

## Running it

```bash
# Backend
cd backend
python -m venv .venv && .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env          # then paste in the two generated secrets
uvicorn main:app --reload --port 8000

# Frontend
cd frontend
npm install
npm run dev
```

<http://localhost:3000> · API docs at <http://localhost:8000/docs>

| Portal | Email | Password |
|---|---|---|
| Student | `jane.smith@student.edu` | `password123` |
| Instructor | `john.smith@university.edu` | `password123` |
| Administrator | `admin@university.edu` | `admin123` |

Full instructions, optional integrations, and troubleshooting: **[SETUP.md](SETUP.md)**.

---

## Project layout

```
AdaptiveExamGenerator/
├── backend/
│   ├── main.py                  app wiring, lifespan, health endpoint
│   ├── seed.py                  demo data + corpus bootstrap
│   ├── core/
│   │   ├── config.py            env-driven settings
│   │   └── crypto.py            AES-256-GCM column types
│   ├── auth/
│   │   ├── passwords.py         PBKDF2 (stdlib)
│   │   ├── security.py          JWT, token classes, RBAC
│   │   └── firebase.py          Firebase Admin verification
│   ├── ai/
│   │   ├── adaptive_engine.py   IRT + fusion + selection + stopping
│   │   ├── rl_agent.py          Q-learning + PPO + reward
│   │   ├── grading.py           server-side marking
│   │   ├── typing_analyzer.py   keystroke → behavioural signals
│   │   ├── typingdna.py         cloud client + local matcher
│   │   ├── skill_gap.py         Bayesian mastery + gap typing
│   │   └── rag/                 chunker, embeddings, store, retriever,
│   │                            generator, ingest
│   ├── api/                     10 routers
│   ├── database/
│   │   ├── session.py           engine, SQLite pragmas, pooling
│   │   └── migrate.py           schema reconciliation
│   ├── models/domain.py         18 tables
│   └── tests/                   83 tests
├── frontend/
│   ├── app/                     student · lecturer · admin portals
│   ├── components/              Button, Card, Badge, Meter, Markdown,
│   │                            LoginForm, PortalShell
│   ├── lib/                     api, keystroke, typingdna, auth-context
│   └── proxy.ts                 route guards
├── database/schema.sql          PostgreSQL DDL + reporting views
├── README.md
└── SETUP.md
```

---

## Testing

```bash
cd backend && python -m pytest -q          # 83 passing
cd frontend && npx tsc --noEmit && npm run build
```

The suite is organised around behaviour that is easy to get wrong:

- **`test_security.py`** — every test pins a specific vulnerability: forged
  tokens, MFA-token escalation, cross-student data access, answer-key exposure,
  account enumeration, path traversal, and a test that reads the raw database
  column to prove biometric data is *physically* ciphertext.
- **`test_adaptive_engine.py`** — IRT convergence on degenerate response
  patterns, overflow safety, that Q-learning and PPO actually increase the
  probability of rewarded actions, reward bounds, and selection latency against
  the requirement.
- **`test_rag_and_flow.py`** — chunking, embedding determinism, retrieval
  precision, all four gap-type quadrants, and the complete
  exam → diagnosis → lesson → practice loop.

Tests are hermetic: `RAG_EMBEDDING_BACKEND` is pinned to the deterministic
encoder so the suite never depends on a model download.

---

## Non-functional requirements

| Requirement | Measured |
|---|---|
| Adaptive response < 3s | **~9ms mean, 14ms max** (`GET /api/adaptive/policy/stats` reports live percentiles and breach counts) |
| Biometric data encrypted | AES-256-GCM at the ORM column type; asserted against the raw column in tests |
| Multi-factor authentication | Password + typing biometric, with no window in which a password alone grants access |
| Role-based dashboards | Three portals, authorisation enforced per route and per record |
| Modular monolith | Layered `api → ai → core/auth/database`; no reverse dependencies |

---

## Design decisions

Choices worth explaining, because the obvious alternative was rejected for a
reason:

**Tabular RL, not neural.** The data regime is hundreds of transitions per
cohort. A 135×3 table converges; a network does not.

**2PL IRT, not Rasch.** Discrimination varies genuinely between items, and
carrying `a` lets difficulty be learned from data rather than frozen at authored
tiers.

**MAP with a prior, not MLE.** All-correct and all-incorrect response patterns
are common early in an adaptive exam and have no finite MLE.

**Beta-Binomial mastery, not accuracy.** Raw ratios are not credible at n=1–3,
and the posterior variance is what makes severity trustworthy.

**Rank fusion, not score fusion.** Cosine and BM25 are on incomparable scales;
RRF is scale-free and needs no per-corpus tuning.

**No vector database.** At course-corpus scale an exact scan is faster to operate
and strictly more accurate than an ANN index.

**Lazy lesson generation.** Lessons are synthesised on first open and cached, so
a slow LLM never blocks the exam-submission path and unread lessons cost nothing.

**Encryption in the column type, not at call sites.** A `TypeDecorator` cannot be
forgotten; a helper function can.

**PBKDF2 from the standard library, not passlib.** Keeping the authentication
path dependency-free matters more than the convenience: PBKDF2-HMAC-SHA256 via
`hashlib` has nothing to break on a Python upgrade and embeds its work factor so
it can be raised later. passlib is retained as an *optional* dependency used only
to verify `sha256_crypt` hashes from the original implementation — those accounts
sign in once and are transparently re-hashed to PBKDF2.

**Local auth retained alongside Firebase.** Depending solely on an external IdP
makes the whole platform unavailable whenever that IdP is.

---

## What runs without API keys

The system is fully functional with zero third-party credentials. Nothing is
stubbed; the fallbacks are real implementations, and `/health` always reports
which provider is active so the assurance level is never overstated.

| Subsystem | Without a key | With a key |
|---|---|---|
| Keystroke biometrics | z-score matcher over dwell/flight distributions — **100** for the enrolled user vs **7** for a genuinely different typist (see limitation below) | TypingDNA (free tier ≈1k checks/month) |
| Authentication | JWT + PBKDF2 + typing MFA | Firebase as an additional provider |
| Embeddings | feature-hashing encoder (instant, deterministic, strong on terminology) | sentence-transformers — **also free, no key**, adds paraphrase matching |
| Micro-lessons | grounded extractive — assembles from retrieved material, cites every source, **cannot hallucinate** | Claude / GPT for fluency |
| Database | SQLite, no server | PostgreSQL |

Two honest trade-offs:

**Lesson prose.** The extractive generator produces lessons with correct substance
but plainer prose than an LLM would write. It cannot invent a fact, because every
sentence it emits came verbatim from an instructor-uploaded document.

**Biometric discrimination.** The built-in matcher compares timing
*distributions*, so it separates typists whose rhythm genuinely differs (measured:
100 for the enrolled user, 7 for a slower deliberate typist) but is blind to the
*order* in which keystrokes occur — two samples drawn from the same dwell/flight
ranges in a different sequence score ~99, i.e. as the same person. Telling those
apart needs per-digraph comparison of a known phrase, which is what TypingDNA's
same-text mode adds. For coursework-grade confidence signalling the local matcher
is appropriate; for high-stakes identity assurance, configure TypingDNA.
