@echo off
rem Banco de pruebas: sacando las canciones de Rocksmith. Double-click it, or run it with options (see README.md).
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco
where uv >nul 2>nul
if errorlevel 1 (
    echo No encuentro uv: instala auto-cdlc primero con install.bat  ^|  uv not found: install auto-cdlc with install.bat first
    pause
    exit /b 1
)
if not exist auto_cdlc.py (
    echo Esta carpeta tiene que estar en auto-cdlc\desarrollo\banco  ^|  This folder must be auto-cdlc\desarrollo\banco
    pause
    exit /b 1
)
uv run --frozen python desarrollo\banco\banco.py prepare %*
echo.
pause
