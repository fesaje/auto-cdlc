@echo off
rem Banco de pruebas: Q34, la pua con cuatro medidas del stem de bajo. Lee lo guardado. Sin pausas.
rem Uso / usage: aprender_q34.bat. Deja q34-decide.txt y, solo si pasa, q34-confirm.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (Q34)
uv run --frozen python desarrollo\banco\banco.py learn --stage q34 --group decide > q34-decide.txt 2>&1
uv run --frozen python desarrollo\banco\banco.py learn --stage q34 --group confirm > q34-confirm.txt 2>&1
echo.
echo Hecho  ^|  Done
