@echo off
rem Banco de pruebas: G4 etapa 2b, diagnostico de MuScriptor y mezcla MuScriptor + madmom, en desarrollo y en validacion. G4 stage 2b, MuScriptor diagnostic and MuScriptor + madmom hybrids.
rem Solo lee lo guardado por muscriptor.bat y modelos_guitarra.bat: no vuelve a ejecutar MuScriptor ni madmom (minutos).
rem Uso / usage: muscriptor_hibrido.bat [medida]   (por defecto 0.9.3-b2). Deja g4-hib-dev.txt y g4-hib-val.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (MuScriptor + madmom)
set "MEDIDA=%~1"
if "%MEDIDA%"=="" set "MEDIDA=0.9.3-b2"
echo [1/2] Desarrollo  ^|  Development
uv run --frozen python desarrollo\banco\banco.py muscriptor --hybrid --run "%MEDIDA%" --set dev --model small --label g4-hib > g4-hib-dev.txt 2>&1
echo [2/2] Validacion  ^|  Validation
uv run --frozen python desarrollo\banco\banco.py muscriptor --hybrid --run "%MEDIDA%" --set validation --model small --label g4-hib > g4-hib-val.txt 2>&1
echo.
echo Hecho: g4-hib-dev.txt y g4-hib-val.txt  ^|  Done: g4-hib-dev.txt and g4-hib-val.txt
pause
