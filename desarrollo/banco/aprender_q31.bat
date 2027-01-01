@echo off
rem Banco de pruebas: Q31, aprender de los arreglos oficiales que notas nuestras son buenas. Lee lo guardado. Sin pausas.
rem Uso / usage: aprender_q31.bat. Deja q31-decide.txt y, solo si pasa, q31-confirm.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (Q31)
uv run --frozen python desarrollo\banco\banco.py learn --stage q31 --group decide > q31-decide.txt 2>&1
uv run --frozen python desarrollo\banco\banco.py learn --stage q31 --group confirm > q31-confirm.txt 2>&1
echo.
echo Hecho  ^|  Done
