@echo off
REM ---------------------------------------------------------------------------
REM  Runs the whole platform in one container. Requires Docker Desktop.
REM ---------------------------------------------------------------------------
cd /d "%~dp0"
where docker >nul 2>nul
if errorlevel 1 (
    echo Docker is not installed. Either install Docker Desktop from
    echo https://www.docker.com/products/docker-desktop/ and run this again,
    echo or use START-HERE.bat instead, which needs no Docker.
    pause
    exit /b 1
)
echo Building and starting AdaptIQ. The first run takes a few minutes.
echo.
docker compose up --build -d
if errorlevel 1 (
    echo.
    echo Could not start. Make sure Docker Desktop is running, then try again.
    pause
    exit /b 1
)
echo.
echo Waiting for the site to come up...
for /l %%i in (1,1,90) do (
    curl -s -o nul -w "" http://localhost:3000/student/login >nul 2>nul && goto ready
    timeout /t 2 /nobreak >nul
)
:ready
start http://localhost:3000
echo.
echo AdaptIQ is running at http://localhost:3000
echo   Student   jane.smith@student.edu      password123
echo   Lecturer  john.smith@university.edu   password123
echo   Admin     admin@university.edu        admin123
echo.
echo To stop it:  docker compose down
echo.
pause
