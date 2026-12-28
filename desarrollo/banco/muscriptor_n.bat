@echo off
rem Banco de pruebas: N1 y N3, en que falla la guitarra de MuScriptor (posicion y notas perdidas). Sin pausas.
rem Usa lo guardado por muscriptor.bat y la medida 0.9.3-b2: no ejecuta MuScriptor.
rem Uso / usage: muscriptor_n.bat. Deja n1-dev.txt, n1-val.txt y n3-... en la carpeta de auto-cdlc.
chcp 65001 >nul
setlocal
cd /d "%~dp0..\.."
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
title auto-cdlc - banco (N1, N3)
for %%s in (n1 n3) do (
  echo %%s
  uv run --frozen python desarrollo\banco\banco.py muscriptor --stage %%s --set dev --model small --label %%s > %%s-dev.txt 2>&1
  uv run --frozen python desarrollo\banco\banco.py muscriptor --stage %%s --set validation --model small --label %%s > %%s-val.txt 2>&1
)
echo.
echo Hecho  ^|  Done
