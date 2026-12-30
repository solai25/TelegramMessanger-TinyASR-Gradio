# Install Playwright Chromium into cache/playwright (project-local) for the browser e2e test.
# Network is used here only; the e2e run itself blocks every non-loopback request.
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
$browsers = Join-Path $root "cache\playwright"

if (-not (Test-Path $python)) {
    Write-Error "Missing .venv - run setup.bat first."
    exit 1
}

New-Item -ItemType Directory -Force -Path $browsers | Out-Null
$env:PLAYWRIGHT_BROWSERS_PATH = $browsers
Write-Host "Installing Playwright Chromium into $browsers ..."
& $python -m playwright install chromium
if ($LASTEXITCODE -ne 0) { Write-Error "playwright install failed"; exit 1 }
Write-Host "Playwright Chromium ready under $browsers"
exit 0
