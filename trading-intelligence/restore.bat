@echo off
REM Restore the database from a backup file. This REPLACES all current data.
REM Usage: restore.bat backups\trading-YYYYMMDD-HHMM.dump
cd /d "%~dp0"
if "%~1"=="" (
  echo Usage: restore.bat backups\trading-YYYYMMDD-HHMM.dump
  pause
  exit /b 1
)
if not exist "%~1" (
  echo File not found: %~1
  pause
  exit /b 1
)
echo WARNING: this replaces ALL current data with the backup "%~1".
set /p OK=Type YES to continue: 
if /i not "%OK%"=="YES" ( echo Cancelled. & pause & exit /b 1 )

docker compose stop api
docker compose cp "%~1" db:/tmp/restore.dump
docker compose exec -T db sh -c "psql -U $POSTGRES_USER -d postgres -qc \"DROP DATABASE IF EXISTS $POSTGRES_DB WITH (FORCE)\" -c \"CREATE DATABASE $POSTGRES_DB\" && psql -U $POSTGRES_USER -d $POSTGRES_DB -qc 'SELECT timescaledb_pre_restore()' >/dev/null && pg_restore -U $POSTGRES_USER -d $POSTGRES_DB --no-owner /tmp/restore.dump; psql -U $POSTGRES_USER -d $POSTGRES_DB -qc 'SELECT timescaledb_post_restore()' >/dev/null"
docker compose start api
echo Restore finished. Check http://127.0.0.1:8000/health
pause
