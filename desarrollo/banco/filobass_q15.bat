@echo off
rem Banco de pruebas: Q15, FiloBass como segunda opinion de nuestro bajo (seis canciones de desarrollo). Sin pausas.
rem Necesita la carpeta "riley" al lado de la de auto-cdlc, como riley_r1.bat, con modelos\filobass_20000_iterations.pth
rem (huggingface.co/xavriley/midi-transcription-models, MIT). Minutos en CPU; si se corta, el mismo archivo sigue por donde iba.
rem Uso / usage: filobass_q15.bat. Deja q15-dev.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (Q15)
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage q15 --set dev --model small --label q15 > q15-dev.txt 2>&1
echo.
echo Hecho  ^|  Done
