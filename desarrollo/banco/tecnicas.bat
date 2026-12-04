@echo off
rem Banco de pruebas: umbrales de tecnicas (B2) sobre una medida de medir_tecnicas.bat, sin procesar audio. Technique thresholds, no audio.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (umbrales de tecnicas)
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
uv run --frozen python desarrollo\banco\banco.py techniques %*
echo.
pause
