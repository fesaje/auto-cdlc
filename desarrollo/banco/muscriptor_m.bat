@echo off
rem Banco de pruebas: M0, M2 y M5, la guitarra de MuScriptor (cuerda y traste, notas largas, palm mute). Sin pausas.
rem Usa lo guardado por muscriptor.bat, la medida 0.9.3-b2 y las pistas g6s de datos\stems: no ejecuta MuScriptor.
rem Uso / usage: muscriptor_m.bat. Deja m0-dev.txt, m0-val.txt, m2-... y m5-... en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (M0, M2, M5)
for %%s in (m0 m2 m5) do (
  echo %%s
  uv run --frozen python desarrollo\banco\banco.py muscriptor --stage %%s --set dev --model small --label %%s > %%s-dev.txt 2>&1
  uv run --frozen python desarrollo\banco\banco.py muscriptor --stage %%s --set validation --model small --label %%s > %%s-val.txt 2>&1
)
echo.
echo Hecho  ^|  Done
