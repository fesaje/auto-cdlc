@echo off
rem Banco de pruebas: G4 etapa 2, notas de guitarra con MuScriptor (modelo pequeno, CPU) en desarrollo y en validacion. G4 stage 2, MuScriptor guitar notes (small model, CPU).
rem Antes, una vez: aceptar la licencia en https://huggingface.co/MuScriptor/muscriptor-small (con tu cuenta de Hugging Face).
rem Deja g4-musc-dev.txt y g4-musc-val.txt en la carpeta de auto-cdlc. Se puede cortar y repetir: lo hecho se guarda.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (MuScriptor)
uvx --from huggingface_hub hf auth whoami >nul 2>&1
if errorlevel 1 (
    echo Hace falta iniciar sesion en Hugging Face una vez. No pegues nada: pulsa Intro y abre el enlace en el navegador.
    echo Hugging Face login needed once. Do not paste anything: press Enter and open the link in your browser.
    uvx --from huggingface_hub hf auth login
)
echo Cuenta de Hugging Face  ^|  Hugging Face account
uvx --from huggingface_hub hf auth whoami > g4-musc-dev.txt 2>&1
type g4-musc-dev.txt
echo [1/2] Desarrollo: MuScriptor small sobre la mezcla  ^|  Development: MuScriptor small on the mix
uv run --frozen python desarrollo\banco\banco.py muscriptor --set dev --model small --source mix >> g4-musc-dev.txt 2>&1
echo [2/2] Validacion  ^|  Validation
uv run --frozen python desarrollo\banco\banco.py muscriptor --set validation --model small --source mix > g4-musc-val.txt 2>&1
echo.
echo Hecho: g4-musc-dev.txt y g4-musc-val.txt  ^|  Done: g4-musc-dev.txt and g4-musc-val.txt
pause
