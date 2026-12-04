@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run.ps1"
if errorlevel 1 (
    echo.
    echo Ocurrio un error al iniciar Contabilidad PCGE.
    pause
)
