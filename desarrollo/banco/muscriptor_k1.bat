@echo off
rem Banco de pruebas: K1, guitarra solista o ritmica con el separador Listra92 (con K4 y K5), en desarrollo y en validacion.
rem Lee lo guardado por muscriptor.bat y modelos_guitarra.bat: no vuelve a ejecutar MuScriptor. Baja Listra92 (337 MB) una vez.
rem Uso / usage: muscriptor_k1.bat. Deja k1-dev.txt y k1-val.txt en la carpeta de auto-cdlc. Se puede cortar y repetir.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (K1)
echo Lo que falta por separar y cuanto tardara  ^|  What is missing and how long it will take
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage k1 --plan --set both --model small
echo.
echo Pulsa una tecla para empezar, o cierra la ventana  ^|  Press a key to start, or close the window
pause >nul
echo [1/2] Desarrollo (el avance, en k1-dev.txt)  ^|  Development (progress in k1-dev.txt)
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage k1 --set dev --model small --label k1 > k1-dev.txt 2>&1
echo [2/2] Validacion  ^|  Validation
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage k1 --set validation --model small --label k1 > k1-val.txt 2>&1
echo.
echo Terminado: k1-dev.txt y k1-val.txt  ^|  Finished: k1-dev.txt and k1-val.txt
pause
