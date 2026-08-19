# Setting AdaptIQ up on another machine

Two ways. Pick whichever suits the machine you are on. Both need **no accounts,
no API keys and no email address**.

---

## Option 1, one command (needs Docker Desktop)

```
docker compose up
```

Then open **http://localhost:3000**

Or double-click **`RUN-WITH-DOCKER.bat`**, which does the same and opens the
browser for you.

The first run takes a few minutes while it builds. After that it starts in
seconds. Everything lives inside the container: website, API, database and
search index.

To stop it: `docker compose down`
To wipe the data and start fresh: `docker compose down -v`

---

## Option 2, two commands (no Docker)

Needs **Python 3.11+** and **Node.js 20+**.

Double-click **`START-HERE.bat`**, or run these in two terminals:

```
cd backend  && python -m venv .venv && .venv\Scripts\pip install -r requirements.txt && .venv\Scripts\python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

```
cd frontend && npm install && npm run build && npx next start -p 3000
```

Then open **http://localhost:3000**

---

## Signing in

| Portal | Email | Password |
| --- | --- | --- |
| Student | `jane.smith@student.edu` | `password123` |
| Lecturer | `john.smith@university.edu` | `password123` |
| Administrator | `admin@university.edu` | `admin123` |

The first three sign-ins ask you to type a short phrase at your natural pace;
that builds your typing profile. From the fourth sign-in it asks for the same
phrase and checks the rhythm matches. Somebody else typing the same password
will not match.

Locked out? Delete `backend/database/aeg_database.db` (or run
`docker compose down -v`) and start again.

---

## Showing it to someone not on your network

Run **`share-online.bat`** while it is running. It prints a temporary public
`https://...trycloudflare.com` address, no account needed. The address changes
each time and works only while the windows stay open.

---

## Putting it on the internet permanently

This needs a hosting account, which is the one thing that cannot be done for
you. Everything else is already prepared:

- `Dockerfile` builds the whole platform into a single image, verified working
- `docker-compose.yml` runs it locally with one command
- `render.yaml` describes the hosted service, free tier, ready to deploy
- `requirements-deploy.txt` is the slim dependency set that fits a free instance

To deploy on Render, which signs in with GitHub so there is no new account to
create:

1. Push this folder to a GitHub repository
2. Go to <https://render.com>, choose **New → Blueprint**, and point it at that
   repository
3. Render reads `render.yaml` and gives you a permanent `https://` address

The repository can be **private**; Render still deploys it, and nothing about
the project becomes publicly searchable. Visitors to the finished site see only
the site.

---

## What it needs, and what it does not

| Needs | Does not need |
| --- | --- |
| Python 3.11+ and Node 20+, or Docker | Any account or signup |
| About 2 GB of disk | An email address |
| Nothing else | An internet connection after setup |

The platform runs entirely offline. Firebase, TypingDNA and any language model
are optional extras that are switched off by default; the built-in
keystroke matcher and the built-in text encoder do the work instead.
