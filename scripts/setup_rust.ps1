# Install a project-local Rust toolchain into tools/rust (RUSTUP_HOME + CARGO_HOME inside the project).
# Uses the x86_64-pc-windows-gnu host so no Visual Studio Build Tools are required.
# Network is used only here (first-time rustup-init.exe + toolchain download).
$ErrorActionPreference = "Stop"

$root = Split-Path -Parent $PSScriptRoot
$rustDir = Join-Path $root "tools\rust"
$rustupHome = Join-Path $rustDir "rustup"
$cargoHome = Join-Path $rustDir "cargo"
$cargoExe = Join-Path $cargoHome "bin\cargo.exe"
$rustcExe = Join-Path $cargoHome "bin\rustc.exe"
$initExe = Join-Path $rustDir "rustup-init.exe"

New-Item -ItemType Directory -Force -Path $rustDir, $rustupHome, $cargoHome | Out-Null

if (Test-Path $rustcExe) {
    $env:RUSTUP_HOME = $rustupHome
    $env:CARGO_HOME = $cargoHome
    Write-Host ("Rust already installed: " + (& $rustcExe --version))
    exit 0
}

if (-not (Test-Path $initExe)) {
    Write-Host "Downloading rustup-init.exe ..."
    & curl.exe -s -S -L -m 300 -o $initExe "https://win.rustup.rs/x86_64"
    if ($LASTEXITCODE -ne 0) { Write-Error "Failed to download rustup-init.exe"; exit 1 }
}

$env:RUSTUP_HOME = $rustupHome
$env:CARGO_HOME = $cargoHome
Write-Host "Installing Rust toolchain (x86_64-pc-windows-gnu) into $rustDir ..."
& $initExe -y --no-modify-path --profile minimal --default-host x86_64-pc-windows-gnu --default-toolchain stable
if ($LASTEXITCODE -ne 0) { Write-Error "rustup-init failed"; exit 1 }
& $rustcExe --version
if ($LASTEXITCODE -ne 0) { Write-Error "rustc not usable"; exit 1 }
exit 0
