@echo off
REM Start AI Trading Intelligence on this laptop. Double-click to run.
cd /d "%~dp0"

docker info >nul 2>&1
if errorlevel 1 (
  echo Docker Desktop is not running. Start Docker Desktop, wait until it says "running", then try again.
  pause
  exit /b 1
)

REM Create .env on first start, and give it a random database password if it has none.
REM Done in one PowerShell command, so no cmd variables are involved.
powershell -NoProfile -Command "if (-not (Test-Path .env)) { Copy-Item .env.example .env }; $c = Get-Content .env; if ($c -match '^POSTGRES_PASSWORD=(change-me.*)?\s*$') { $pw = [guid]::NewGuid().ToString('N') + [guid]::NewGuid().ToString('N'); $c -replace '^POSTGRES_PASSWORD=.*$', ('POSTGRES_PASSWORD=' + $pw) | Set-Content .env; Write-Host 'Created a random database password in .env' }"
findstr /b /c:"POSTGRES_PASSWORD=" .env >nul
if errorlevel 1 (
  echo Could not set up the .env file. Please send this message to Claude.
  pause
  exit /b 1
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
