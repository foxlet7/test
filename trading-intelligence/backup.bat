@echo off
REM Save a full database backup into the backups folder.
REM Copy that folder to an external drive or a cloud folder (OneDrive / Google Drive) regularly.
cd /d "%~dp0"
if not exist backups mkdir backups
for /f %%t in ('powershell -NoProfile -Command "Get-Date -Format yyyyMMdd-HHmm"') do set TS=%%t
docker compose exec -T db sh -c "pg_dump -U $POSTGRES_USER -d $POSTGRES_DB -Fc -f /tmp/backup.dump 2>/dev/null"
if errorlevel 1 (
  echo Backup failed. Is the system running? Start it with start.bat first.
  pause
  exit /b 1
)
docker compose cp db:/tmp/backup.dump "backups\trading-%TS%.dump"
echo Backup saved: backups\trading-%TS%.dump
pause
