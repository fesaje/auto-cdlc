@echo off
rem auto-cdlc, roadmap A5: separa una cancion en la CPU y en la GPU, en un entorno aparte (no toca la instalacion).
rem Separates one song on the CPU and on the GPU, in an environment of its own (the installation is not touched).
rem Uso / usage:  comparar_gpu.bat directml^|directml-demucs^|cuda^|cuda-demucs "cancion.mp3" ["output\Artista - Cancion"]
rem               comparar_gpu.bat borrar      (borra los entornos de prueba / deletes the test environments)
chcp 65001 >nul
setlocal
set "PATH=%USERPROFILE%\.local\bin;%PATH%"
set PYTHONUTF8=1
set "AQUI=%~dp0"
set "AUTO=%AQUI%..\.."
set "BASE=%LOCALAPPDATA%\auto-cdlc-gpu"
set "MODO=%~1"
set "CANCION=%~2"
set "SALIDA=%~3"
where uv >nul 2>nul || (echo No encuentro uv: instala auto-cdlc primero  ^|  uv not found: install auto-cdlc first & pause & exit /b 1)
if not exist "%AUTO%\auto_cdlc.py" (echo Pon esta carpeta en auto-cdlc\desarrollo\gpu  ^|  Put this folder in auto-cdlc\desarrollo\gpu & pause & exit /b 1)
if /i "%MODO%"=="borrar" (rd /s /q "%BASE%" & echo Borrado / deleted: %BASE% & exit /b 0)
if "%CANCION%"=="" (echo Uso / usage: comparar_gpu.bat directml^|directml-demucs^|cuda^|cuda-demucs "cancion.mp3" ["output\Artista - Cancion"] & pause & exit /b 1)
if not exist "%CANCION%" (echo No encuentro / not found: %CANCION% & pause & exit /b 1)

rem MDX through ONNX Runtime DirectML (only the ONNX package changes; torch stays on the CPU)
if /i "%MODO%"=="directml" (set "PY=3.13" & set "SEP=directml" & set "MODELOS=mdx" & set "TORCHIDX=" & set "PAQ=audio-separator==0.48.0 onnxruntime-directml==1.24.4 soundfile audioread imageio-ffmpeg")
rem Demucs through torch-directml: needs torch 2.4.1 and Python 3.12 (auto-cdlc uses torch 2.15 and Python 3.13)
if /i "%MODO%"=="directml-demucs" (set "PY=3.12" & set "SEP=directml" & set "MODELOS=demucs" & set "TORCHIDX=" & set "PAQ=audio-separator==0.48.0 torch-directml onnxruntime-directml==1.24.4 soundfile audioread imageio-ffmpeg")
rem MDX through ONNX Runtime CUDA: 1.26 is the last one built with CUDA 12 (1.27 and later: CUDA 13, no Pascal)
if /i "%MODO%"=="cuda" (set "PY=3.13" & set "SEP=cuda" & set "MODELOS=mdx" & set "TORCHIDX=" & set "PAQ=audio-separator==0.48.0 onnxruntime-gpu[cuda,cudnn]==1.26.0 soundfile audioread imageio-ffmpeg")
rem Demucs through PyTorch CUDA: 2.14 is the last with CUDA 12.6 wheels, the only ones with Pascal (sm_61)
if /i "%MODO%"=="cuda-demucs" (set "PY=3.13" & set "SEP=cuda" & set "MODELOS=demucs" & set "TORCHIDX=https://download.pytorch.org/whl/cu126" & set "PAQ=audio-separator==0.48.0 onnxruntime soundfile audioread imageio-ffmpeg")
if not defined SEP (echo Modo desconocido / unknown mode: %MODO% & pause & exit /b 1)

set "ENTORNO=%BASE%\%MODO%"
if not exist "%ENTORNO%\Scripts\python.exe" (
    echo Creando el entorno de prueba en %ENTORNO% ^(una sola vez^)...  ^|  Making the test environment ^(only once^)...
    uv venv --python %PY% "%ENTORNO%" || (echo No he podido crear el entorno / could not make the environment & pause & exit /b 1)
    if defined TORCHIDX (
        uv pip install --python "%ENTORNO%\Scripts\python.exe" --index-url %TORCHIDX% "torch>=2.13,<2.15" || (echo Fallo al instalar torch / torch install failed & rd /s /q "%ENTORNO%" & pause & exit /b 1)
    )
)
rem every time: quick when everything is there, and it adds what a newer version of this script needs
uv pip install --python "%ENTORNO%\Scripts\python.exe" %PAQ% || (echo Fallo al instalar / install failed & pause & exit /b 1)
"%ENTORNO%\Scripts\python.exe" "%AQUI%comparar_gpu.py" separate "%CANCION%" --mode %SEP% --env %MODO% --models %MODELOS% --auto-cdlc "%AUTO%" --out "%AQUI%resultados"
echo.
echo Comparando con la CPU (con el auto-cdlc instalado, solo lee)...  ^|  Comparing with the CPU (installed auto-cdlc, read only)...
cd /d "%AUTO%"
if "%SALIDA%"=="" (uv run --frozen python "%AQUI%comparar_gpu.py" compare "%AQUI%resultados") else (uv run --frozen python "%AQUI%comparar_gpu.py" compare "%AQUI%resultados" --song "%SALIDA%")
echo.
echo Resultados / results: %AQUI%resultados
pause
