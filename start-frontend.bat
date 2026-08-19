@echo off
REM ---------------------------------------------------------------------------
REM  AdaptIQ website. Talks to the backend on 127.0.0.1:8000.
REM ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0frontend"

REM Node has to be here before anything else is worth trying.
where node >nul 2>nul
if errorlevel 1 (
    echo.
    echo Node.js is not installed, or it is not on your PATH.
    echo Install Node.js 20 or newer from https://nodejs.org/ then run this again.
    echo.
    pause
    exit /b 1
)

REM Something already on 3000 would make the site look broken in confusing ways,
REM so say so plainly instead of starting a second copy that cannot bind.
netstat -ano | findstr /r /c:"LISTENING" | findstr /c:":3000 " >nul 2>nul
if not errorlevel 1 (
    echo.
    echo Something is already using port 3000.
    echo Close that program, or open http://localhost:3000 which may already be
    echo the site running from an earlier start.
    echo.
    pause
    exit /b 1
)

REM A node_modules folder can exist and still be unusable, so check for the tool
REM itself rather than the folder around it.
if not exist "node_modules\.bin\next.cmd" (
    echo Installing website dependencies. This happens once and takes a few minutes.
    call npm install
    if not exist "node_modules\.bin\next.cmd" (
        echo.
        echo Dependencies did not install correctly.
        echo Delete the frontend\node_modules folder, check your internet
        echo connection, and run this again.
        echo.
        pause
        exit /b 1
    )
)

if not exist ".next\BUILD_ID" (
    echo Building the website. This happens once and takes a few minutes.
    call npm run build
    if not exist ".next\BUILD_ID" (
        echo.
        echo The build did not finish, so there is nothing to serve yet.
        echo Scroll up in this window to see what went wrong, then run this again.
        echo.
        pause
        exit /b 1
    )
)

echo.
echo Starting the AdaptIQ website on http://localhost:3000
echo Leave this window open. Press Ctrl+C to stop.
echo.
REM Call the local binary directly. Going through npx would offer to download a
REM second copy of Next and then start it against a build that is not there.
call "node_modules\.bin\next.cmd" start -p 3000
pause
