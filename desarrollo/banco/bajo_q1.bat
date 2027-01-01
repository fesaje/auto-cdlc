@echo off
rem Banco de pruebas: Q1, el bajo de MuScriptor con nuestras notas donde calla. Solo lee lo guardado. Sin pausas.
rem Uso / usage: bajo_q1.bat. Deja q1-dev.txt y, solo si desarrollo pasa, q1-val.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (Q1)
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage q1 --set dev --model small --label q1 --output output > q1-dev.txt 2>&1
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage q1 --set validation --model small --label q1 > q1-val.txt 2>&1
echo.
echo Hecho  ^|  Done
