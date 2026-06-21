param(
    [switch]$NoDocker,
    [switch]$UseTauriDev,
    [int]$TimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$WebDir = Join-Path $Root "web"

function Wait-PacMedHttp {
    param(
        [string]$Uri,
        [int]$TimeoutSeconds
    )

    $Limit = (Get-Date).AddSeconds($TimeoutSeconds)
    do {
        try {
            $Response = Invoke-WebRequest -Uri $Uri -UseBasicParsing -TimeoutSec 4
            if ($Response.StatusCode -ge 200 -and $Response.StatusCode -lt 500) {
                return
            }
        } catch {
            Start-Sleep -Seconds 2
        }
    } while ((Get-Date) -lt $Limit)

    throw "No se pudo conectar a $Uri dentro de $TimeoutSeconds segundos."
}

Set-Location $Root

if (-not $NoDocker) {
    docker compose up -d postgres api web
}

Wait-PacMedHttp -Uri "http://127.0.0.1:18000/health" -TimeoutSeconds $TimeoutSeconds
Wait-PacMedHttp -Uri "http://127.0.0.1:13000" -TimeoutSeconds $TimeoutSeconds

$TauriCandidates = @(
    (Join-Path $WebDir "src-tauri\target\release\PacMed.exe"),
    (Join-Path $WebDir "src-tauri\target\release\pacmed_desktop.exe"),
    (Join-Path $WebDir "src-tauri\target\release\pacmed-desktop.exe")
)

$TauriExe = $TauriCandidates | Where-Object { Test-Path $_ } | Select-Object -First 1
if ($TauriExe) {
    Start-Process -FilePath $TauriExe -WorkingDirectory (Split-Path $TauriExe -Parent)
    return
}

if ($UseTauriDev) {
    $TauriCmd = Join-Path $WebDir "node_modules\.bin\tauri.cmd"
    if (-not (Test-Path $TauriCmd)) {
        throw "No se encontro Tauri CLI. Ejecuta: cd web; npm.cmd install"
    }

    Push-Location $WebDir
    try {
        npm.cmd run tauri:dev
    } finally {
        Pop-Location
    }
    return
}

Start-Process "http://127.0.0.1:13000"
