# Running AdaptIQ

The whole platform runs on your own machine. It needs **no accounts, no API keys,
no email address and no internet connection**. Nothing is sent anywhere.

---

## Quickest way, Windows

Double-click **`START-HERE.bat`**.

It opens two windows (the backend and the website), waits for them to come up,
then opens the site in your browser.

The first run takes a few minutes because it creates the Python environment,
installs dependencies, builds the website, then creates the database and the
search index. After that it starts in a couple of seconds.

When it is ready, go to **http://localhost:3000**

---

## Sign in

| Portal | Email | Password |
| --- | --- | --- |
| Student | `jane.smith@student.edu` | `password123` |
| Lecturer | `john.smith@university.edu` | `password123` |
| Administrator | `admin@university.edu` | `admin123` |

A second student, `john.doe@student.edu` / `password123`, is also seeded.

**About the typing check.** The platform learns your typing rhythm as a second
factor. On your first three sign-ins it shows a short phrase and asks you to type
it at your natural pace; those samples build your profile. From the fourth
sign-in onward it asks for the same phrase and compares the rhythm.

Type it the way you normally would. Your own pace varies a little from visit to
visit and that is expected; the check allows for it. Somebody else typing the
same password will not match and is refused.

If you ever lock yourself out, delete `backend/database/aeg_database.db` and
start again with fresh demo data.

---

## Doing it by hand

Two terminals.

**Backend**

```
cd backend
python -m venv .venv
.venv\Scripts\activate          (Windows)
source .venv/bin/activate       (macOS or Linux)
pip install -r requirements.txt
uvicorn main:app --host 127.0.0.1 --port 8000
```

**Website**

```
cd frontend
npm install
npm run build
npx next start -p 3000
```

Then open **http://localhost:3000**.

---

## Either address works

`http://localhost:3000` and `http://127.0.0.1:3000` both work, and so does your
machine's network address if you want to open the site from a phone on the same
wifi.

The website talks to the backend through its own address rather than calling it
directly, so your session cookie always belongs to the page you are looking at.
An earlier arrangement had the page on one address and the backend on another,
which meant the browser stored a cookie the page could not read and you appeared
signed out straight after signing in.

---

## Showing it to someone else

Run **`share-online.bat`** while AdaptIQ is running. It prints a public
`https://...trycloudflare.com` address that anyone can open.

It needs no account. Keep in mind:

- the address changes every time you run it
- it works only while that window and the two AdaptIQ windows stay open
- anyone with the address can sign in with the demo accounts, so share it only
  while you are demonstrating

For anything permanent you would need a hosting account, which this project
deliberately does not require.

---

## What runs where

| Piece | Address | Notes |
| --- | --- | --- |
| Website | http://localhost:3000 | Next.js |
| Backend | http://127.0.0.1:8000 | FastAPI |
| API documentation | http://localhost:8000/docs | Interactive, lists every endpoint |

The database is a single SQLite file at `backend/database/aeg_database.db`. It is
created automatically. Delete it if you want to start over with fresh demo data.

---

## Optional extras

Everything below is **off by default and not needed**. The platform is fully
functional without any of it.

| Feature | Default behaviour | To enable |
| --- | --- | --- |
| Typing biometrics | Built-in matcher, works offline | Put the TypingDNA script at `frontend/public/typingdna/typingdna.js`, set `NEXT_PUBLIC_TYPINGDNA_SDK=1`, and set `TYPINGDNA_API_KEY` / `TYPINGDNA_API_SECRET` in `backend/.env` |
| Federated sign-in | Local accounts and JWT sessions | Set `FIREBASE_PROJECT_ID` and credentials in `backend/.env` |
| Lesson wording | Grounded extraction from your own course material | Set `ANTHROPIC_API_KEY` or `OPENAI_API_KEY` in `backend/.env` |
| Semantic search | Uses a local model if present, otherwise a built-in encoder | Nothing to do; both work offline |
| Database | SQLite file | Set `DATABASE_URL` to a PostgreSQL connection string |

---

## If something does not start

**"python is not recognised"** — install Python 3.11 or newer from
python.org and tick *Add python.exe to PATH* during setup.

**"npm is not recognised"** — install Node.js 20 or newer from nodejs.org.

**Port already in use** — something else is on 8000 or 3000. Close it, or change
the port in the start script and in `frontend/.env.local`.

**The page loads but nothing appears** — the backend is probably still starting.
Wait for it to print *Application startup complete*, then refresh.

**Sign-in is refused after several successful ones** — the typing factor has
enrolled. Type the phrase it shows at your normal pace. To reset it, delete
`backend/database/aeg_database.db` and start again.
