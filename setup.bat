@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"
set "PIP_CACHE_DIR=%ROOT%\cache\pip"
set "HF_HOME=%ROOT%\cache\hf"
set "HF_HUB_CACHE=%ROOT%\cache\hf\hub"
set "GRADIO_TEMP_DIR=%ROOT%\cache\gradio"
set "PLAYWRIGHT_BROWSERS_PATH=%ROOT%\cache\playwright"
set "PYTHONUTF8=1"

if not exist "%ROOT%\.venv\Scripts\python.exe" (
  echo [1/5] Creating project-local virtual environment .venv ...
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3.12 -m venv "%ROOT%\.venv"
  ) else (
    python -m venv "%ROOT%\.venv"
  )
  if errorlevel 1 goto :fail
) else (
  echo [1/5] Using existing .venv
)
set "PY=%ROOT%\.venv\Scripts\python.exe"

echo [2/5] Installing pinned Python dependencies ^(network on first run^) ...
"%PY%" -m pip install --disable-pip-version-check -r "%ROOT%\requirements.txt" -r "%ROOT%\requirements-dev.txt"
if errorlevel 1 goto :fail

echo [3/5] Installing project-local Rust toolchain into tools\rust ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\setup_rust.ps1"
if errorlevel 1 goto :fail

echo [4/5] Building tools\native\tinyasr.dll ...
"%PY%" "%ROOT%\scripts\build_native.py"
if errorlevel 1 goto :fail

echo [5/5] Installing project-local ffmpeg into tools\ffmpeg\bin ...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\setup_ffmpeg.ps1"
if errorlevel 1 goto :fail

echo.
echo Setup OK. Next: run download_model.bat while online, then run.bat
exit /b 0

:fail
echo.
echo Setup FAILED. Read the messages above.
exit /b 1
