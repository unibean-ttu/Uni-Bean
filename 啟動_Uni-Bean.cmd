@echo off
setlocal
cd /d "%~dp0"
for /d %%D in ("%~dp011_*") do (
    powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%%~fD\start.ps1"
    goto :end
)
echo Startup folder 11_* was not found.
:end
pause
