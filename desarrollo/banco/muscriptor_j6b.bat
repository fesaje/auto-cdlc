@echo off
rem Banco de pruebas: J6b, guitarra solista o ritmica por el estereo y el registro, en desarrollo y en validacion.
rem Lee lo guardado por muscriptor.bat y el audio del banco: no vuelve a ejecutar MuScriptor (minutos).
rem Uso / usage: muscriptor_j6b.bat. Deja j6b-dev.txt y j6b-val.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (J6b)
echo [1/2] Desarrollo  ^|  Development
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage j6b --set dev --model small --label j6b > j6b-dev.txt 2>&1
echo [2/2] Validacion  ^|  Validation
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage j6b --set validation --model small --label j6b > j6b-val.txt 2>&1
echo.
echo Hecho: j6b-dev.txt y j6b-val.txt  ^|  Done: j6b-dev.txt and j6b-val.txt
pause
