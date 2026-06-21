param(
    [string]$ShortcutName = "PacMed",
    [string]$Target = "",
    [string]$Arguments = "",
    [string]$WorkingDirectory = "",
    [string]$Icon = ""
)

$ErrorActionPreference = "Stop"
$Root = Resolve-Path (Join-Path $PSScriptRoot "..")

if ([string]::IsNullOrWhiteSpace($Target)) {
    $DesktopLauncher = Join-Path $Root "scripts\start_pacmed_desktop.ps1"
    $PackagedExe = Join-Path $Root "dist\PacMed\PacMed.exe"
    $BundledExe = Join-Path (Split-Path $Root -Parent) "PacMed.exe"
    $Pythonw = Join-Path $Root ".venv\Scripts\pythonw.exe"
    if (Test-Path $DesktopLauncher) {
        $Target = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
        $Arguments = "-ExecutionPolicy Bypass -File `"$DesktopLauncher`""
        $WorkingDirectory = $Root
    } elseif (Test-Path $PackagedExe) {
        $Target = $PackagedExe
        $Arguments = ""
        $WorkingDirectory = Split-Path $PackagedExe -Parent
    } elseif (Test-Path $BundledExe) {
        $Target = $BundledExe
        $Arguments = ""
        $WorkingDirectory = Split-Path $BundledExe -Parent
    } elseif (Test-Path $Pythonw) {
        $Target = $Pythonw
        $Arguments = "-m pacmed.gui"
        $WorkingDirectory = $Root
    } else {
        throw "No se encontro PacMed.exe ni pythonw.exe"
    }
}

if ([string]::IsNullOrWhiteSpace($WorkingDirectory)) {
    $WorkingDirectory = Split-Path $Target -Parent
}

if ([string]::IsNullOrWhiteSpace($Icon)) {
    $TauriIcon = Join-Path $Root "web\src-tauri\icons\icon.ico"
    $PackagedIcon = Join-Path $Root "dist\PacMed\assets\pacmed.ico"
    $BundledIcon = Join-Path $Root "assets\pacmed.ico"
    $SourceIcon = Join-Path $Root "assets\pacmed.ico"
    if (Test-Path $TauriIcon) {
        $Icon = $TauriIcon
    } elseif (Test-Path $PackagedIcon) {
        $Icon = $PackagedIcon
    } elseif (Test-Path $BundledIcon) {
        $Icon = $BundledIcon
    } elseif (Test-Path $SourceIcon) {
        $Icon = $SourceIcon
    } else {
        $Icon = $Target
    }
}

$Desktop = [Environment]::GetFolderPath("Desktop")
$ShortcutPath = Join-Path $Desktop "$ShortcutName.lnk"

$Shell = New-Object -ComObject WScript.Shell
$Shortcut = $Shell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $Target
$Shortcut.Arguments = $Arguments
$Shortcut.WorkingDirectory = $WorkingDirectory
$Shortcut.IconLocation = $Icon
$Shortcut.Description = "PacMed - mineria local de documentos medicos"
$Shortcut.Save()

Write-Host "Acceso directo creado: $ShortcutPath"
