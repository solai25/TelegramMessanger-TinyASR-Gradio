@echo off
setlocal
cd /d "%~dp0"
set "HF_HOME=%~dp0cache\hf"
set "HF_HUB_CACHE=%~dp0cache\hf\hub"
set "HF_XET_CACHE=%~dp0cache\hf\xet"
set "HF_HUB_DISABLE_TELEMETRY=1"

if not exist ".venv\Scripts\python.exe" (
  echo Run setup.bat first.
  exit /b 1
)

echo [1/2] Downloading TinyASR runtime models (pinned revision) into models\ ...
".venv\Scripts\python.exe" scripts\download_model.py --verify %*
if errorlevel 1 exit /b 1

echo [2/2] Downloading FLEURS test clips (Tamil + English) into samples\ ...
".venv\Scripts\python.exe" scripts\download_samples.py
if errorlevel 1 exit /b 1

echo.
echo Downloads complete. You can now run offline: run.bat
exit /b 0
