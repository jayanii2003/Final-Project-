@echo off
REM ---------------------------------------------------------------------------
REM  Publishes the running site on a temporary public web address.
REM  No account and no signup. The address changes each time and only works
REM  while this window and the two AdaptIQ windows stay open.
REM ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0"

if not exist "cloudflared.exe" (
    echo Downloading the tunnel tool, about 50 MB, one time only...
    powershell -Command "Invoke-WebRequest -Uri 'https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe' -OutFile 'cloudflared.exe'"
    if errorlevel 1 (
        echo Download failed. Check your internet connection.
        pause
        exit /b 1
    )
)

echo.
echo Make sure AdaptIQ is already running, START-HERE.bat, before continuing.
echo A public https address will appear below in a few seconds.
echo Anyone with that address can reach the site and sign in with the demo
echo accounts, so only share it while you are demonstrating.
echo.
cloudflared.exe tunnel --no-autoupdate --url http://127.0.0.1:3000
pause
