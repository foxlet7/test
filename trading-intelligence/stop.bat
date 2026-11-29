@echo off
REM Stop AI Trading Intelligence. Your data is kept.
cd /d "%~dp0"
docker compose stop
echo Stopped. Your data is kept. Run start.bat to start again.
pause
