@echo off
rem Banco de pruebas: L4, Basic Pitch y la energia de la pista de guitarra, distinguen las notas buenas de MuScriptor?
rem Usa lo guardado por muscriptor.bat y las pistas g6s de datos\stems: no vuelve a ejecutar MuScriptor. Sin pausas.
rem Uso / usage: muscriptor_l4.bat. Deja l4-dev.txt y l4-val.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (L4)
echo [1/2] Desarrollo  ^|  Development
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage l4 --set dev --model small --label l4 > l4-dev.txt 2>&1
echo [2/2] Validacion  ^|  Validation
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage l4 --set validation --model small --label l4 > l4-val.txt 2>&1
echo.
echo Hecho: l4-dev.txt y l4-val.txt  ^|  Done: l4-dev.txt and l4-val.txt
