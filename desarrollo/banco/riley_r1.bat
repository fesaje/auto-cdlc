@echo off
rem Banco de pruebas: R1, el modelo de guitarra de Riley como otro oido (seis canciones de desarrollo). Sin pausas.
rem Necesita la carpeta "riley" al lado de la de auto-cdlc (.venv con piano-transcription-inference y audioread, y
rem modelos\guitar-gaps.pth). Minutos en CPU; si se corta, el mismo archivo sigue por donde iba.
rem Uso / usage: riley_r1.bat. Deja r1-dev.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (R1)
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage r1 --set dev --model small --label r1 > r1-dev.txt 2>&1
echo.
echo Hecho  ^|  Done
