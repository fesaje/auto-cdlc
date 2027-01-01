@echo off
rem Banco de pruebas: Q33, la afinacion del bajo con una puntuacion lineal aprendida. Lee lo guardado. Sin pausas.
rem Uso / usage: aprender_q33.bat. Deja q33-decide.txt y, solo si pasa, q33-confirm.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (Q33)
uv run --frozen python desarrollo\banco\banco.py learn --stage q33 --group decide > q33-decide.txt 2>&1
uv run --frozen python desarrollo\banco\banco.py learn --stage q33 --group confirm > q33-confirm.txt 2>&1
echo.
echo Hecho  ^|  Done
