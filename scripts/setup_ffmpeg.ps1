# Put ffmpeg.exe inside tools/ffmpeg/bin so the app never depends on a system-wide install.
# 1) If tools/ffmpeg/bin/ffmpeg.exe already exists -> done.
# 2) Else copy the ffmpeg.exe found on PATH (no download needed).
# 3) Else download a Windows build from GitHub (network, setup time only).
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$binDir = Join-Path $root "tools\ffmpeg\bin"
$target = Join-Path $binDir "ffmpeg.exe"
New-Item -ItemType Directory -Force -Path $binDir | Out-Null

if (Test-Path $target) {
    Write-Host "ffmpeg already present: $target"
    exit 0
}

$cmd = Get-Command ffmpeg -ErrorAction SilentlyContinue
if ($cmd) {
    Copy-Item $cmd.Source $target -Force
    Write-Host ("Copied ffmpeg from " + $cmd.Source + " -> " + $target)
    & $target -hide_banner -version | Select-Object -First 1
    exit 0
}

# Fallback download stays inside the project (cache\ffmpeg_dl), never the user profile / system TEMP.
$dlDir = Join-Path $root "cache\ffmpeg_dl"
New-Item -ItemType Directory -Force -Path $dlDir | Out-Null
$zip = Join-Path $dlDir "tinyasr_ffmpeg.zip"
$extract = Join-Path $dlDir "extract"
Write-Host "ffmpeg not found on PATH; downloading a Windows build ..."
& curl.exe -s -S -L -m 900 -o $zip "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip"
if ($LASTEXITCODE -ne 0) { Write-Error "ffmpeg download failed"; exit 1 }
if (Test-Path $extract) { Remove-Item -Recurse -Force $extract }
Expand-Archive -Path $zip -DestinationPath $extract -Force
$found = Get-ChildItem -Path $extract -Recurse -Filter "ffmpeg.exe" | Select-Object -First 1
if (-not $found) { Write-Error "ffmpeg.exe not found in archive"; exit 1 }
Copy-Item $found.FullName $target -Force
& $target -hide_banner -version | Select-Object -First 1
Remove-Item -Recurse -Force $extract, $zip -ErrorAction SilentlyContinue
exit 0
