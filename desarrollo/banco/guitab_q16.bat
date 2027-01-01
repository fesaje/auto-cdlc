@echo off
rem Banco de pruebas: Q16, cuerda y traste de Guitab en las notas de la guitarra de MuScriptor (desarrollo, Mi estandar). Sin pausas.
rem Necesita la carpeta "guitab" al lado de la de auto-cdlc: .venv (torch, librosa, soundfile, safetensors), src (el codigo de
rem github.com/DanieleMorotti/guitab) y modelos\guitab_e25.safetensors (huggingface.co/danmor/guitab, no comercial).
rem Uso / usage: guitab_q16.bat. Deja q16-dev.txt en la carpeta de auto-cdlc; si se corta, el mismo archivo sigue.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (Q16)
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage q16 --set dev --model small --label q16 > q16-dev.txt 2>&1
echo.
echo Hecho  ^|  Done
