@echo off
rem Banco de pruebas: G4 I8, la guitarra de MuScriptor tal como la escribe el programa (--guitar muscriptor), en desarrollo y en validacion. G4 I8.
rem Solo lee lo guardado por muscriptor.bat y modelos_guitarra.bat: no vuelve a ejecutar MuScriptor ni madmom (minutos).
rem Uso / usage: muscriptor_i8.bat [medida]   (por defecto 0.9.3-b2). Deja g4-i8-dev.txt y g4-i8-val.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (G4 I8)
set "MEDIDA=%~1"
if "%MEDIDA%"=="" set "MEDIDA=0.9.3-b2"
echo [1/2] Desarrollo  ^|  Development
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage i8 --run "%MEDIDA%" --set dev --model small --label g4-i8 > g4-i8-dev.txt 2>&1
echo [2/2] Validacion  ^|  Validation
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage i8 --run "%MEDIDA%" --set validation --model small --label g4-i8 > g4-i8-val.txt 2>&1
echo.
echo Hecho: g4-i8-dev.txt y g4-i8-val.txt  ^|  Done: g4-i8-dev.txt and g4-i8-val.txt
pause
