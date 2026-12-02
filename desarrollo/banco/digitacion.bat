@echo off
rem Banco de pruebas: prueba costes de la digitacion por mano (B6) con las notas de una medida, sin procesar audio. Double-click it.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (digitacion)
where uv >nul 2>nul
if errorlevel 1 (
    echo No encuentro uv: instala auto-cdlc primero con install.bat  ^|  uv not found: install auto-cdlc with install.bat first
    pause
    exit /b 1
)
uv run --frozen python desarrollo\banco\banco.py fingering %*
echo.
pause
