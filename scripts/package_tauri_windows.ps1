param(
    [switch]$Install,
    [switch]$Clean
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$WebDir = Join-Path $Root "web"

Set-Location $Root

powershell -ExecutionPolicy Bypass -File .\scripts\generate_tauri_icons.ps1

Push-Location $WebDir
try {
    if ($Clean) {
        Remove-Item -LiteralPath ".\src-tauri\target" -Recurse -Force -ErrorAction SilentlyContinue
    }

    if ($Install -or -not (Test-Path ".\node_modules\@tauri-apps\cli")) {
        npm.cmd install
    }

    npm.cmd run tauri:build
} finally {
    Pop-Location
}

Write-Host "Build Tauri listo en: $WebDir\src-tauri\target\release"
