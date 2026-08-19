@echo off
REM ---------------------------------------------------------------------------
REM  Starts both halves of AdaptIQ and opens the site once it is actually up.
REM ---------------------------------------------------------------------------
echo Starting AdaptIQ...
echo.
echo Two windows will open. The first run installs everything and builds the
echo website, which takes a few minutes. Leave both windows open.
echo.

start "AdaptIQ backend"  cmd /k "%~dp0start-backend.bat"
timeout /t 3 /nobreak >nul
start "AdaptIQ website"  cmd /k "%~dp0start-frontend.bat"

echo Waiting for the website to come up. This can take several minutes the
echo first time, and a few seconds after that.
echo.

REM Poll rather than guess at a fixed delay: a first run that has to install and
REM build takes far longer than a later one, and opening the browser early just
REM shows an error page.
set /a tries=0
:wait
set /a tries+=1
curl -s -o nul --max-time 2 http://localhost:3000/ >nul 2>nul
if not errorlevel 1 goto ready
if %tries% geq 300 goto toolong
timeout /t 2 /nobreak >nul
goto wait

:ready
echo The website is up.
start http://localhost:3000
goto creds

:toolong
echo.
echo The website has not come up yet. Check the two windows that opened for a
echo message explaining what stopped, then try http://localhost:3000 manually.
echo.

:creds
echo.
echo Open http://localhost:3000 and sign in with:
echo.
echo    Student     jane.smith@student.edu      password123
echo    Lecturer    john.smith@university.edu   password123
echo    Admin       admin@university.edu        admin123
echo.
echo To stop AdaptIQ, close the two windows that opened.
echo.
pause
