param(
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
Set-Location $Root

if ($Clean) {
    Remove-Item -LiteralPath (Join-Path $Root "build") -Recurse -Force -ErrorAction SilentlyContinue
    Remove-Item -LiteralPath (Join-Path $Root "dist") -Recurse -Force -ErrorAction SilentlyContinue
}

if (-not (Test-Path ".\.venv\Scripts\python.exe")) {
    python -m venv .venv
}

.\.venv\Scripts\python.exe -m pip install -U pip
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m pip install -U pyinstaller

.\.venv\Scripts\python.exe -m PyInstaller `
    --noconfirm `
    --clean `
    --windowed `
    --name PacMed `
    --icon assets\pacmed.ico `
    --add-data "sql\schema.sql;sql" `
    --add-data "assets\pacmed.ico;assets" `
    --add-data "docker-compose.yml;." `
    --add-data "scripts\create_desktop_shortcut.ps1;scripts" `
    pacmed_gui_entry.py

if ($LASTEXITCODE -ne 0) {
    throw "PyInstaller fallo con codigo $LASTEXITCODE"
}

Write-Host "Build listo: $Root\dist\PacMed\PacMed.exe"

$ReleaseDir = Join-Path $Root "release"
$ZipPath = Join-Path $ReleaseDir "PacMed-Windows.zip"
if (-not (Test-Path $ReleaseDir)) {
    New-Item -ItemType Directory -Path $ReleaseDir | Out-Null
}
if (Test-Path $ZipPath) {
    Remove-Item -LiteralPath $ZipPath -Force
}
Compress-Archive -LiteralPath (Join-Path $Root "dist\PacMed") -DestinationPath $ZipPath -Force
Write-Host "ZIP listo: $ZipPath"
