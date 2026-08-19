@echo off
REM ---------------------------------------------------------------------------
REM  AdaptIQ backend. No accounts, no API keys, no internet required.
REM  Reuses an existing environment if one is present, otherwise builds one.
REM ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0backend"

netstat -ano | findstr /r /c:"LISTENING" | findstr /c:":8000 " >nul 2>nul
if not errorlevel 1 (
    echo.
    echo Something is already using port 8000, most likely a backend that is
    echo still running from an earlier start. Close that window and try again.
    echo.
    pause
    exit /b 1
)

set "PYEXE="
if exist ".venv313\Scripts\python.exe" set "PYEXE=.venv313\Scripts\python.exe"
if not defined PYEXE if exist ".venv\Scripts\python.exe" set "PYEXE=.venv\Scripts\python.exe"

if not defined PYEXE (
    where py >nul 2>nul
    if errorlevel 1 (
        where python >nul 2>nul
        if errorlevel 1 (
            echo.
            echo Python is not installed, or it is not on your PATH.
            echo Install Python 3.11 or newer from https://www.python.org/downloads/
            echo and tick "Add python.exe to PATH" during setup.
            echo.
            pause
            exit /b 1
        )
    )
    echo Creating the Python environment. This happens once and takes a minute.
    py -3 -m venv .venv 2>nul || python -m venv .venv
    if not exist ".venv\Scripts\python.exe" (
        echo.
        echo Could not create the environment. Install Python 3.11 or newer from
        echo https://www.python.org/downloads/ and tick "Add python.exe to PATH".
        echo.
        pause
        exit /b 1
    )
    set "PYEXE=.venv\Scripts\python.exe"
)

REM An environment can exist and still be missing its packages, so check that the
REM server itself imports rather than trusting the folder to be complete.
"%PYEXE%" -c "import uvicorn, fastapi" >nul 2>nul
if errorlevel 1 (
    echo Installing dependencies. This takes a few minutes the first time.
    "%PYEXE%" -m pip install --upgrade pip --quiet
    "%PYEXE%" -m pip install -r requirements.txt --quiet
    "%PYEXE%" -c "import uvicorn, fastapi" >nul 2>nul
    if errorlevel 1 (
        echo.
        echo Dependencies did not install correctly. Check your internet
        echo connection, then delete the backend\.venv folder and try again.
        echo.
        pause
        exit /b 1
    )
)

echo.
echo Starting the AdaptIQ backend on http://127.0.0.1:8000
echo First start builds the database and the search index, about a minute.
echo Leave this window open. Press Ctrl+C to stop.
echo.
"%PYEXE%" -m uvicorn main:app --host 127.0.0.1 --port 8000
pause
