@echo off
rem Banco de pruebas: D1, Dettato como otro oido para la guitarra (seis canciones de desarrollo). Sin pausas.
rem Necesita Dettato 2.0.1 en su carpeta, "dettato" al lado de la de auto-cdlc (.venv y modelos). Unas 3 horas en CPU; si se
rem corta, el mismo archivo sigue por donde iba.
rem Uso / usage: dettato_d1.bat. Deja d1-dev.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (D1)
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage d1 --set dev --model small --label d1 > d1-dev.txt 2>&1
echo.
echo Hecho  ^|  Done
