@echo off
rem Banco de pruebas: J4, juntar las anclas cercanas de la guitarra de MuScriptor, en desarrollo y en validacion.
rem Lee lo guardado por muscriptor.bat y la medida 0.9.3-b2: no vuelve a ejecutar MuScriptor (un par de minutos).
rem Uso / usage: muscriptor_j4.bat. Deja j4-dev.txt y j4-val.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (J4)
echo [1/2] Desarrollo  ^|  Development
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage j4 --set dev --model small --label j4 > j4-dev.txt 2>&1
echo [2/2] Validacion  ^|  Validation
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage j4 --set validation --model small --label j4 > j4-val.txt 2>&1
echo.
echo Hecho: j4-dev.txt y j4-val.txt  ^|  Done: j4-dev.txt and j4-val.txt
pause
