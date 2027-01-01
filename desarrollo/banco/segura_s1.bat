@echo off
rem Banco de pruebas: S1, solo las notas en que coinciden MuScriptor y Riley (14 canciones de desarrollo). Sin pausas.
rem Necesita la carpeta "riley" al lado de la de auto-cdlc (.venv con piano-transcription-inference y audioread, y
rem modelos\guitar-gaps.pth). Una hora en CPU; si se corta, el mismo archivo sigue por donde iba.
rem Uso / usage: segura_s1.bat. Deja s1-dev.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (S1)
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage s1 --set dev --model small --label s1 > s1-dev.txt 2>&1
echo.
echo Hecho  ^|  Done
