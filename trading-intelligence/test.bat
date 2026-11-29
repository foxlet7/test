@echo off
REM Run the automated tests. They use a separate throwaway database, so your data is never touched.
cd /d "%~dp0"
docker compose exec -T api python -m pytest -q
pause
