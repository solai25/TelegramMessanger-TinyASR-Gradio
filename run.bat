@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Run setup.bat first.
  exit /b 1
)
if not defined TINYASR_PORT set "TINYASR_PORT=7860"
if not defined TINYASR_INBROWSER set "TINYASR_INBROWSER=1"
".venv\Scripts\python.exe" -m app.ui.gradio_app
exit /b %errorlevel%
