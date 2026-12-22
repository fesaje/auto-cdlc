@echo off
rem Banco de pruebas: roadmap J5b, el bajo de MuScriptor como tercera opinion (variantes V1 a V4), en desarrollo y en validacion.
rem Solo lee lo guardado por muscriptor.bat y la medida del bajo: no vuelve a ejecutar MuScriptor ni procesa audio (minutos).
rem Uso / usage: muscriptor_j5b.bat [medida]   (por defecto 0.9.3-b2). Deja j5b-dev.txt y j5b-val.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (J5b: el bajo de MuScriptor)
set "MEDIDA=%~1"
if "%MEDIDA%"=="" set "MEDIDA=0.9.3-b2"
echo [1/2] Desarrollo  ^|  Development
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage j5b --run "%MEDIDA%" --set dev --model small --label j5b > j5b-dev.txt 2>&1
echo [2/2] Validacion  ^|  Validation
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage j5b --run "%MEDIDA%" --set validation --model small --label j5b > j5b-val.txt 2>&1
echo.
echo Hecho: j5b-dev.txt y j5b-val.txt  ^|  Done: j5b-dev.txt and j5b-val.txt
pause
