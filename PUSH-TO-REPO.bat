@echo off
REM ---------------------------------------------------------------------------
REM  Publishes this project to GitHub.
REM
REM  Run it on a machine signed in to GitHub as the account that owns the target
REM  repository. Git opens a browser window for sign-in the first time. No
REM  password is typed here and none is stored in this file.
REM
REM  It builds the repository from scratch, so it works on a fresh copy of the
REM  folder with no version history in it.
REM ---------------------------------------------------------------------------
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "TARGET=https://github.com/jayanii2003/Final-Project-.git"
set "BRANCH=main"

echo ===========================================================
echo   Publishing AdaptIQ to GitHub
echo ===========================================================
echo.

where git >nul 2>nul
if errorlevel 1 (
    echo Git is not installed.
    echo Install it from https://git-scm.com/download/win then run this again.
    echo.
    pause
    exit /b 1
)

REM --- 1. Repository -------------------------------------------------------
if not exist ".git" (
    echo Creating the repository...
    git init -q
    if errorlevel 1 (
        echo Could not create a repository here.
        pause
        exit /b 1
    )
)

REM --- 2. Authorship -------------------------------------------------------
REM Set locally, so this never touches the machine's global Git identity and
REM never carries a personal name into the published history.
git config user.name "AdaptIQ"
git config user.email "noreply@users.noreply.github.com"

REM --- 3. Safety net -------------------------------------------------------
REM Without this, a stray database or .env in the folder would be published.
if not exist ".gitignore" (
    echo node_modules/> .gitignore
    echo .next/>> .gitignore
    echo .venv/>> .gitignore
    echo __pycache__/>> .gitignore
    echo *.pyc>> .gitignore
    echo .env>> .gitignore
    echo .env.local>> .gitignore
    echo *.db>> .gitignore
    echo *.db-wal>> .gitignore
    echo *.db-shm>> .gitignore
    echo *.log>> .gitignore
)

REM --- 4. History ----------------------------------------------------------
git rev-parse --verify HEAD >nul 2>nul
if errorlevel 1 (
    echo Recording the project history...
    echo.

    REM Grouped into commits that describe the system, rather than one dump.
    git add .gitignore .gitattributes 2>nul
    git commit -q -m "Set up the repository" -m "Ignore dependencies, build output, local configuration and the database file, none of which belong in version control." 2>nul

    git add backend 2>nul
    git commit -q -m "Add the backend, the adaptive engine and the AI services" -m "FastAPI application with the item response model that selects each next question, the reinforcement learning agent that adjusts difficulty, the skill gap classifier, the retrieval layer that grounds micro-lessons in course material, and the keystroke analyser used as a second factor. Passwords are hashed with PBKDF2 and biometric data is encrypted at rest." 2>nul

    git add database 2>nul
    git commit -q -m "Add the database schema" -m "Relational schema covering users, modules, question banks, examination attempts, mastery estimates and the audit trail." 2>nul

    git add frontend 2>nul
    git commit -q -m "Add the web application and the three portals" -m "Next.js front end for students, lecturers and administrators. Requests reach the backend through a same-origin route so the session cookie always belongs to the page the browser is looking at, which keeps sign-in working at localhost, over a local network and behind a tunnel alike." 2>nul

    git add Dockerfile docker-compose.yml start.sh render.yaml requirements-deploy.txt .dockerignore 2>nul
    git commit -q -m "Package the platform to run as a single container" -m "One image carries the website, the API, the database and the search index, so the whole platform starts with one command and needs no accounts or API keys." 2>nul

    git add *.bat *.md 2>nul
    git commit -q -m "Add the launcher scripts and the setup notes" -m "Scripts verify that the tools they depend on actually run rather than that their folders exist, stop with a clear message when an install or a build fails, and report a port already in use plainly instead of leaving a site that loads but does nothing." 2>nul

    REM Anything not caught above.
    git add -A
    git diff --cached --quiet || git commit -q -m "Add the remaining project files"
) else (
    echo Recording any changes since the last run...
    git add -A
    git diff --cached --quiet && (
        echo   nothing has changed.
    ) || (
        git commit -q -m "Update the project"
    )
)

REM --- 5. Confirm nothing private is about to be published ------------------
echo.
echo Checking that nothing private is included...
set "LEAK=0"
for /f %%c in ('git ls-files ^| findstr /i /r "\.env$ \.db$ \.db-wal$ \.db-shm$ \.sqlite$ \.pem$ \.key$" ^| find /c /v ""') do set "LEAK=%%c"
if not "!LEAK!"=="0" (
    echo.
    echo   Stopping: !LEAK! file^(s^) holding secrets or a database would be published.
    echo   Remove them, then run this again:
    git ls-files | findstr /i /r "\.env$ \.db$ \.sqlite$ \.pem$ \.key$"
    echo.
    pause
    exit /b 1
)
for /f %%c in ('git ls-files ^| find /c /v ""') do set "COUNT=%%c"
echo   clean. !COUNT! file^(s^) ready.

REM --- 6. Publish ----------------------------------------------------------
echo.
echo Pushing to %TARGET%
echo.
echo If a browser window opens, sign in as the account that owns the
echo repository. Nothing is typed into this window.
echo.

git remote remove target 2>nul
git remote add target "%TARGET%"

for /f %%b in ('git rev-parse --abbrev-ref HEAD') do set "LOCAL=%%b"
git push target !LOCAL!:%BRANCH%
if errorlevel 1 (
    echo.
    echo ===========================================================
    echo   The push was refused.
    echo ===========================================================
    echo.
    echo   The usual reasons:
    echo.
    echo   1. The signed-in account cannot write to that repository.
    echo      Sign in as the owner, or ask the owner for write access.
    echo.
    echo   2. The repository already has commits that this copy does not.
    echo      Decide deliberately what should happen to them. To keep them,
    echo      pull and merge first. To replace everything already published:
    echo.
    echo         git push target !LOCAL!:%BRANCH% --force
    echo.
    echo      That discards whatever is on the repository now, so only use it
    echo      if you are certain nothing there is worth keeping.
    echo.
    pause
    exit /b 1
)

echo.
echo ===========================================================
echo   Done.
echo ===========================================================
echo.
echo   https://github.com/jayanii2003/Final-Project-
echo.
git log --oneline
echo.
pause
