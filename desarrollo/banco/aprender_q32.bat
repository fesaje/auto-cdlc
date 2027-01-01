@echo off
rem Banco de pruebas: Q32, aprender de los bajos oficiales los costes de la mano (cuerda y traste). Lee lo guardado. Sin pausas.
rem Uso / usage: aprender_q32.bat. Deja q32-decide.txt y, solo si pasa, q32-confirm.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (Q32)
uv run --frozen python desarrollo\banco\banco.py learn --stage q32 --group decide > q32-decide.txt 2>&1
uv run --frozen python desarrollo\banco\banco.py learn --stage q32 --group confirm > q32-confirm.txt 2>&1
echo.
echo Hecho  ^|  Done
