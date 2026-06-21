param(
    [switch]$NoDocker,
    [int]$TimeoutSeconds = 90
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")
$Args = @(
    "-ExecutionPolicy",
    "Bypass",
    "-File",
    (Join-Path $Root "scripts\start_pacmed_desktop.ps1"),
    "-UseTauriDev",
    "-TimeoutSeconds",
    $TimeoutSeconds
)

if ($NoDocker) {
    $Args += "-NoDocker"
}

powershell @Args
