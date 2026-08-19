# Setup Guide

Two commands per service and you have a running system. Nothing below requires
an API key, a payment method, or an account with any third party.

---

## 1. Prerequisites

| Requirement | Version | Check with |
|---|---|---|
| Python | 3.11+ (3.13 tested) | `python --version` |
| Node.js | 20.9+ (Next.js 16 minimum) | `node --version` |
| PostgreSQL | *optional* — SQLite is the default | `psql --version` |

---

## 2. Backend

```bash
cd backend

# Create an isolated environment
python -m venv .venv
.venv\Scripts\activate          # Windows
# source .venv/bin/activate      # macOS / Linux

pip install -r requirements.txt

# Configuration
copy .env.example .env           # Windows
# cp .env.example .env            # macOS / Linux
```

Generate the two secrets and paste them into `.env`:

```bash
python -c "import secrets;print('JWT_SECRET_KEY=' + secrets.token_urlsafe(48))"
python -c "import base64,os;print('BIOMETRIC_ENCRYPTION_KEY=' + base64.urlsafe_b64encode(os.urandom(32)).decode())"
```

Run it:

```bash
uvicorn main:app --reload --port 8000
```

First start creates the schema, seeds demo data (6 users, 3 modules, 20
questions, 3 adaptive exams), and builds the retrieval corpus. Interactive API
documentation is at <http://localhost:8000/docs>.

Confirm everything is healthy — this endpoint reports which provider is live for
each subsystem, so you always know the real assurance level:

```bash
curl http://localhost:8000/health
```

---

## 3. Frontend

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>.

> `frontend/.env.local` already contains `NEXT_PUBLIC_API_URL=http://localhost:8000/api`.
> Change it only if you move the backend.

---

## 4. Demo accounts

| Portal | Email | Password |
|---|---|---|
| Student | `jane.smith@student.edu` | `password123` |
| Instructor | `john.smith@university.edu` | `password123` |
| Administrator | `admin@university.edu` | `admin123` |

Each login page has a **click-to-fill** button for its demo account.

Two accounts (`sarah.connor@`, `alan.turing@`) are seeded as **Pending** on
purpose, so the admin approval queue has something real to act on.

---

## 5. Run the tests

```bash
cd backend
python -m pytest -q          # 83 tests
```

```bash
cd frontend
npx tsc --noEmit             # type check
npm run build                # production build
```

---

## Optional integrations

Everything above works with no keys. These upgrade specific subsystems; each has
a working fallback and the system tells you which one is active.

### Semantic embeddings — free, no key, no account

Already installed if you followed step 2. Gives the retrieval engine true dense
semantic embeddings (`all-MiniLM-L6-v2`, runs locally) instead of the built-in
feature-hashing encoder.

```bash
pip install sentence-transformers
```

First use downloads ~90MB of model weights and will look like a pause. Vectors
from different models are not comparable, so **switching backends invalidates the
existing corpus** — the app detects this on startup and re-embeds automatically.
To force it by hand:

```bash
curl -X POST http://localhost:8000/api/corpus/ingest \
  -H "Content-Type: application/json" \
  -d '{"rebuild": true}'
```

To skip the download entirely, set `RAG_EMBEDDING_BACKEND=hashing`.

| | Hashing (default) | sentence-transformers |
|---|---|---|
| API key | none | none |
| First-run cost | instant | ~90MB download |
| Latency | <1ms | ~10ms |
| Exact terminology (`3NF`, `ACID`) | strong | strong |
| Paraphrase, synonyms | weak | strong |

### TypingDNA — free tier, ~2 minutes

Replaces the built-in keystroke matcher with the commercial service. The
built-in matcher is a genuine z-score comparison of dwell/flight distributions
(it separated a legitimate user from an impostor **100 vs 56** in testing) — but
it is not TypingDNA, and the API labels every response with which provider
acted.

1. Sign up at <https://www.typingdna.com> (free tier includes ~1,000
   verifications/month).
2. Dashboard → copy the **API key** and **API secret**.
3. Put them in `backend/.env`:
   ```
   TYPINGDNA_API_KEY=your_key
   TYPINGDNA_API_SECRET=your_secret
   ```
4. Restart the backend. `/health` now reports
   `typingBiometrics.activeProvider: "typingdna"`.

For the official browser SDK (which produces the pattern strings TypingDNA's API
expects), download `typingdna.js` from the dashboard and save it to
`frontend/public/typingdna/typingdna.js`. Without it the frontend sends raw
keystroke timings and the backend uses the local matcher — the app detects this
and does not fail.

### Firebase Authentication — free Spark tier, ~5 minutes

Adds Firebase as an identity provider alongside the built-in JWT auth. Local
auth is deliberately kept so the platform does not become unavailable whenever
an external IdP is.

1. Create a project at <https://console.firebase.google.com> (Spark tier, no
   card required).
2. **Authentication → Sign-in method** → enable Email/Password (and Google, if
   wanted).
3. **Project settings → Service accounts → Generate new private key** →
   downloads a JSON file.
4. Save it outside version control and reference it:
   ```
   FIREBASE_PROJECT_ID=your-project-id
   FIREBASE_CREDENTIALS_PATH=C:\secure\firebase-service-account.json
   ```
5. Restart. `GET /api/auth/firebase/status` reports `configured: true`.

> Firebase accounts are provisioned just-in-time on first sign-in. `Admin` is
> never self-assignable — a Firebase user requesting it is provisioned as a
> **Pending Lecturer** and must be promoted by an existing admin.

### LLM micro-lesson generation — paid

The only integration with no free option. Without a key, lessons are produced by
the grounded extractive generator: it assembles the lesson from retrieved course
material, cites every passage, and **cannot hallucinate** because every sentence
came verbatim from an instructor-uploaded document. A key buys fluency, not
correctness.

```
ANTHROPIC_API_KEY=sk-ant-...      # then: pip install anthropic
# or
OPENAI_API_KEY=sk-...             # then: pip install openai
```

`LLM_PROVIDER=auto` picks whichever key is present. Generation failures fall
back to the extractive path rather than erroring, so a rate limit never blocks a
student's lesson.

---

## PostgreSQL

SQLite is the default and needs no setup. To use PostgreSQL:

```bash
createdb aeg_db
psql -d aeg_db -f database/schema.sql      # optional — see note below
```

```
DATABASE_URL=postgresql+psycopg://postgres:password@localhost:5432/aeg_db
```

Percent-encode special characters in the password (`#` → `%23`, `$` → `%24`,
`@` → `%40`), or the URL parser silently truncates the credentials.

Running `schema.sql` is optional — the application creates its own tables on
startup. Use it when you want the PostgreSQL-specific partial indexes and
reporting views, or when the app runs without DDL privileges.

### Upgrading an existing installation

Two things are handled automatically, both of which caused real failures during
development:

**Schema drift.** See below — missing columns are added on startup.

**Legacy password hashes.** Databases created by the original implementation
store passlib `sha256_crypt` digests (`$5$rounds=535000$…`). Those accounts sign
in normally: the hash is verified via passlib, then transparently re-hashed to
PBKDF2 on that first successful login. No password resets are needed. Once no
legacy hash remains, `passlib` can be dropped from `requirements.txt`.

> The repository no longer tracks a `.db` file. A committed SQLite database is
> build output pretending to be source, and the one previously shipped predated
> the biometric/Firebase/adaptive columns — so it booted straight into
> `no such column: users.firebase_uid`, and its seed rows collided with newer
> seed IDs. The schema is created on first run instead.

### Schema changes on an existing database

`backend/database/migrate.py` reconciles the live schema against the models on
every startup: it creates missing tables and adds missing columns, reporting
exactly what it changed. This matters because the repository ships a populated
`aeg_database.db` created before the biometric, Firebase and adaptive columns
existed — a plain `create_all` adds missing *tables* but never missing
*columns*, so that database would boot straight into
`no such column: users.firebase_uid`.

It is additive only. It never drops, renames, or retypes a column, and it
refuses to add a `NOT NULL` column with no default to a populated table
(impossible to satisfy for existing rows) — reporting it instead.

---

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| `email-validator is not installed` | `pip install -r requirements.txt` — `EmailStr` needs the extra |
| Login returns 401 with correct credentials | Account is `Pending`. Approve it in the admin portal, or use a demo account |
| Frontend loads but every request 401s | Backend not running, or the frontend origin is missing from `CORS_ORIGINS` |
| `no such column: users.…` | Startup migration was bypassed. Run via `uvicorn main:app` so the lifespan hook executes |
| Retrieval returns nothing | Corpus is empty. `POST /api/corpus/ingest {"rebuild": true}` |
| Lessons cite nothing / are generic | No material text indexed. Add `content_text` when creating material, or `POST /api/corpus/material/{id}/text` |
| Backend logs `BIOMETRIC_ENCRYPTION_KEY is not set` | Expected in development (a key is derived from the JWT secret). Set one explicitly before deploying |
| Build fails on `useSearchParams` | The reading component needs a `<Suspense>` boundary — see `components/LoginForm.tsx` for the pattern |
| First request after enabling sentence-transformers hangs | Downloading model weights. Wait, or set `RAG_EMBEDDING_BACKEND=hashing` |

---

## Production checklist

- [ ] `ENVIRONMENT=production` — the app then refuses to start without the two
      secrets and will not seed demo accounts
- [ ] `JWT_SECRET_KEY` and `BIOMETRIC_ENCRYPTION_KEY` set to freshly generated
      values, stored in a secret manager and never committed
- [ ] `DATABASE_URL` pointed at PostgreSQL
- [ ] `CORS_ORIGINS` limited to your real frontend origin
- [ ] HTTPS terminated in front of the API — session cookies are set `secure`
      in production and will not be sent over plain HTTP
- [ ] Demo accounts deleted or their passwords rotated
- [ ] `BIOMETRIC_RETENTION_DAYS` set to your retention policy, and the purge
      endpoint scheduled
