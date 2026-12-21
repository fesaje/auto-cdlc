@echo off
rem Banco de pruebas: G4 etapa 2c, diagnosticos I1 e I2 y sus variantes (I3, H-c) con la puerta I7, en desarrollo y en validacion. G4 stage 2c.
rem Solo lee lo guardado por muscriptor.bat y modelos_guitarra.bat: no vuelve a ejecutar MuScriptor ni madmom (minutos).
rem Uso / usage: muscriptor_2c.bat [medida]   (por defecto 0.9.3-b2). Deja g4-2c-dev.txt y g4-2c-val.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (G4 etapa 2c)
set "MEDIDA=%~1"
if "%MEDIDA%"=="" set "MEDIDA=0.9.3-b2"
echo [1/2] Desarrollo  ^|  Development
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage 2c --run "%MEDIDA%" --set dev --model small --label g4-2c > g4-2c-dev.txt 2>&1
echo [2/2] Validacion  ^|  Validation
uv run --frozen python desarrollo\banco\banco.py muscriptor --stage 2c --run "%MEDIDA%" --set validation --model small --label g4-2c > g4-2c-val.txt 2>&1
echo.
echo Hecho: g4-2c-dev.txt y g4-2c-val.txt  ^|  Done: g4-2c-dev.txt and g4-2c-val.txt
pause
