@echo off
setlocal
cd /d "%~dp0"

echo ============================================
echo   Interview Transcriber - Launcher
echo ============================================
echo.

REM Start the Python server in its own window
start "Transcriber Server" cmd /k "title Transcriber Server && echo Starting server... && python server.py"

REM Give the server a moment to bind to port 8000
timeout /t 3 /nobreak >nul

REM Start cloudflared tunnel — gives a fresh https URL each run, no warning page
if exist "cloudflared.exe" (
  start "Tunnel cloudflared" cmd /k "title Tunnel cloudflared && cloudflared.exe tunnel --url http://localhost:8000"
) else (
  echo ERROR: cloudflared.exe not found in this folder.
  pause
  exit /b 1
)

echo.
echo Both processes launched in separate windows.
echo.
echo   Local host page:    http://localhost:8000/host
echo   Public URL:         shown in the "Tunnel cloudflared" window
echo                       ^(look for a line ending in trycloudflare.com^)
echo.
echo Open the public URL + /host in Chrome, click Start, copy the
echo viewer link, send it to the interviewer.
echo.
echo Close this window when done. Closing the Server or Tunnel
echo windows will stop those processes.
echo.
pause
