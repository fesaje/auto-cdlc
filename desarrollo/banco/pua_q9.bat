@echo off
rem Banco de pruebas: Q9, el indice de pua de hoy frente a la pua de los arreglos oficiales. Solo lee lo guardado. Sin pausas.
rem Uso / usage: pua_q9.bat. Deja q9-decide.txt y, solo si pasa, q9-confirm.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (Q9)
uv run --frozen python desarrollo\banco\banco.py learn --stage q9 --group decide > q9-decide.txt 2>&1
uv run --frozen python desarrollo\banco\banco.py learn --stage q9 --group confirm > q9-confirm.txt 2>&1
echo.
echo Hecho  ^|  Done
