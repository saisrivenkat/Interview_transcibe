@echo off
echo Stopping transcriber...
taskkill /F /FI "WINDOWTITLE eq Transcriber Server*" >nul 2>&1
taskkill /F /FI "WINDOWTITLE eq Tunnel*" >nul 2>&1
taskkill /F /IM cloudflared.exe >nul 2>&1
taskkill /F /IM ngrok.exe >nul 2>&1
echo Done.
timeout /t 2 /nobreak >nul
