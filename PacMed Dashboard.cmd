@echo off
setlocal
cd /d "%~dp0"
powershell -ExecutionPolicy Bypass -File ".\scripts\start_pacmed_desktop.ps1" -UseTauriDev
