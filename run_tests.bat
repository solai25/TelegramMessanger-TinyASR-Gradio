@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.bat first.
  exit /b 1
)
set "PY=.venv\Scripts\python.exe"

echo [1/4] Offline audit
"%PY%" scripts\check_offline.py
if errorlevel 1 exit /b 1

echo [2/4] Environment check
"%PY%" scripts\check_env.py
if errorlevel 1 exit /b 1

echo [3/4] Ruff lint
"%PY%" -m ruff check app scripts tests
if errorlevel 1 exit /b 1

echo [4/4] Pytest ^(unit + integration + e2e when Chromium is installed^)
"%PY%" -m pytest
exit /b %errorlevel%
