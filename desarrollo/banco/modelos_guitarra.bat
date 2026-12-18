@echo off
rem Banco de pruebas: G4 etapa 1, modelos de guitarra (pista de guitarra separada y BTC) en desarrollo y en validacion, todo en CPU. G4 stage 1, guitar models on dev and validation, CPU only.
rem Uso / usage: modelos_guitarra.bat [medida]   (por defecto 0.9.3-b2). Deja g4-dev.txt y g4-val.txt en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (modelos de guitarra)
set "MEDIDA=%~1"
if "%MEDIDA%"=="" set "MEDIDA=0.9.3-b2"
set "M=desarrollo\banco\datos\outputs\%MEDIDA%"
if not exist "%M%" (
    echo No encuentro la medida %M%  ^|  Run not found: %M%
    pause
    exit /b 1
)
echo [1/2] Desarrollo: mezcla, htdemucs_6s y BS-Roformer SW, madmom y BTC (varias horas; se puede cortar y repetir)
echo       Development: mix, htdemucs_6s and BS-Roformer SW, madmom and BTC (some hours; stop and rerun any time)
uv run --frozen python desarrollo\banco\banco.py chords "%M%" --set dev --source mix,g6s,gsw --recognizer cnn,btc --quiet --label g4-e1 > g4-dev.txt 2>&1
echo [2/2] Validacion: mezcla y htdemucs_6s, madmom y BTC  ^|  Validation: mix and htdemucs_6s, madmom and BTC
uv run --frozen python desarrollo\banco\banco.py chords "%M%" --set validation --source mix,g6s --recognizer cnn,btc --quiet --label g4-e1 > g4-val.txt 2>&1
echo.
echo Hecho: g4-dev.txt y g4-val.txt  ^|  Done: g4-dev.txt and g4-val.txt
pause
