@echo off
REM Start AI Trading Intelligence on this laptop. Double-click to run.
cd /d "%~dp0"

docker info >nul 2>&1
if errorlevel 1 (
  echo Docker Desktop is not running. Start Docker Desktop, wait until it says "running", then try again.
  pause
  exit /b 1
)

if not exist .env (
  echo First start: creating .env with a random database password...
  for /f %%p in ('powershell -NoProfile -Command "[guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N')"') do set PW=%%p
  powershell -NoProfile -Command "(Get-Content .env.example) -replace 'change-me-to-a-long-random-password','%PW%' | Set-Content .env"
)

echo Starting... the first start downloads and builds everything and can take several minutes.
docker compose up -d --build
if errorlevel 1 (
  echo Start failed. See the messages above.
  pause
  exit /b 1
)

echo Waiting for the system to report healthy...
for /l %%i in (1,1,60) do (
  powershell -NoProfile -Command "try { if ((Invoke-WebRequest -UseBasicParsing http://127.0.0.1:8000/health).StatusCode -eq 200) { exit 0 } else { exit 1 } } catch { exit 1 }"
  if not errorlevel 1 goto healthy
  timeout /t 2 /nobreak >nul
)
echo The system did not become healthy. Run "docker compose logs" in this folder to see why.
pause
exit /b 1

:healthy
echo.
echo Running. Status page: http://127.0.0.1:8000/health
start "" http://127.0.0.1:8000/docs
