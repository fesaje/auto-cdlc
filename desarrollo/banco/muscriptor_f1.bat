@echo off
rem Banco de pruebas: roadmap F1, diagnosticos J5 (el bajo de MuScriptor como tercera opinion) y J6 (guitarra solista o ritmica), en desarrollo y en validacion. Roadmap F1.
rem Solo lee lo guardado por muscriptor.bat y la medida del bajo: no vuelve a ejecutar MuScriptor ni procesa audio (minutos).
rem Uso / usage: muscriptor_f1.bat [medida]   (por defecto 0.9.3-b2). Deja f1-dev.txt y f1-val.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (F1: J5 y J6)
set "MEDIDA=%~1"
if "%MEDIDA%"=="" set "MEDIDA=0.9.3-b2"
echo [1/2] Desarrollo  ^|  Development
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage f1 --run "%MEDIDA%" --set dev --model small --label f1 > f1-dev.txt 2>&1
echo [2/2] Validacion  ^|  Validation
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage f1 --run "%MEDIDA%" --set validation --model small --label f1 > f1-val.txt 2>&1
echo.
echo Hecho: f1-dev.txt y f1-val.txt  ^|  Done: f1-dev.txt and f1-val.txt
pause
