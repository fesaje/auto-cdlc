# Instalación

[English](../en/installation.md) | **Español**

Se hace una sola vez y lleva unos 15 minutos, casi todo descargas.

## Requisitos

- **Windows 10 u 11 de 64 bits**, con unos 3 GB libres. También en **Linux** y **macOS (beta)**: mira
  [Linux](#linux) y [macOS](#macos-beta) más abajo.
- **Rocksmith 2014 Remastered** (PC, Steam) y un cable de Rocksmith para el bajo.
- Conexión a internet durante la instalación. Después solo hace falta para carátulas, tonos oficiales y
  letras.

No hace falta instalar Python, ffmpeg ni .NET: el instalador se encarga de todo.

## 1. Programas que necesita el juego y el compilador

### CDLC Enabler (para que Rocksmith cargue canciones propias)

Sin él, el juego ignora los `.psarc` que no son oficiales.

1. Descárgalo de CustomsForge: <https://ignition4.customsforge.com/tools/cdlcenabler>
2. Ejecuta el instalador como administrador y pulsa la opción para desbloquear CDLC.

Instala un archivo `D3DX9_42.dll` en la carpeta de Rocksmith. Si el antivirus lo borra, añade una
excepción para esa carpeta.

### Wwise (convierte el audio al formato de Rocksmith)

Es el mismo que usa DLC Builder.

1. Descarga el instalador desde <https://ignition4.customsforge.com/tools/wwise>
2. Instala la versión 2019, 2021, 2022 o 2023, con las opciones por defecto.

auto-cdlc lo busca solo en `Archivos de programa\Audiokinetic` y en la variable `WWISEROOT` (la crea el
instalador de Wwise). Si aun así no lo encuentra, pon la carpeta de Wwise o la ruta de `WwiseConsole.exe`
en `config.txt` (clave `wwise`).

## 2. auto-cdlc

1. Descarga **`auto-cdlc-<versión>-windows.zip`** de la
   [última versión](https://github.com/fesaje/auto-cdlc/releases/latest).
2. Descomprímelo en una carpeta tuya, por ejemplo `Documentos\auto-cdlc`. Mejor que no sea
   `Archivos de programa`, porque el programa escribe en su propia carpeta.
3. Haz doble clic en **`install.bat`**. Primero pregunta el idioma (español o inglés) y después hace
   cuatro cosas:
   1. instala `uv`, un gestor de Python que no toca el Python de tu sistema;
   2. prepara Python 3.13 y las librerías (alrededor de 1 GB la primera vez);
   3. comprueba que está `cdlc-pack`, el compilador de `.psarc`, y lo descarga si falta;
   4. comprueba si está Wwise. Si encuentra la carpeta `dlc` de Rocksmith en Steam, te ofrece dejar ahí
      los `.psarc` directamente.

> Si clonas el repositorio con git en vez de bajar el zip, `install.bat` descarga `cdlc-pack` de la
> última versión publicada.

> **¿Vienes de la 0.4 o anterior?** Ejecuta `process.bat` (o el antiguo `procesar.bat`) y acepta la
> actualización. La primera vez tus carpetas y tu configuración pasan solas a los nombres nuevos en inglés.

## 3. Primera prueba

1. Copia un mp3 en la carpeta `input`.
2. Haz doble clic en **`process.bat`**, contesta a las preguntas (Intro deja el valor por defecto) y
   espera.
3. La primera canción tarda más, porque descarga:
   - el modelo de separación del bajo (unos 30 MB);
   - el de pulso, Beat This! (unos 80 MB);
   - la base de tonos oficiales (unos 8 MB).
4. Cuando acabe, el `.psarc` estará en la carpeta `psarc`, o en la `dlc` de Rocksmith si lo
   configuraste. Abre Rocksmith y búscala en *Learn a Song*.

## Linux

auto-cdlc funciona en Linux de 64 bits (x86_64), para Rocksmith 2014 jugado desde Steam con Proton.

1. **Rocksmith y el CDLC Enabler.** Descarga el CDLC Enabler de CustomsForge
   (<https://ignition4.customsforge.com/tools/cdlcenabler>), copia su `D3DX9_42.dll` en la carpeta del juego
   (Steam → Rocksmith 2014 → Administrar → Ver archivos locales) y pon estas opciones de lanzamiento en
   Steam (Propiedades → General): `WINEDLLOVERRIDES="D3DX9_42=n,b" %command%`
2. **Wine y Wwise.** En Linux, Wwise funciona con Wine, igual que en DLC Builder. Instala Wine con el gestor
   de paquetes (por ejemplo `sudo apt install wine`) y luego la versión **de Windows** de Wwise 2019, 2021,
   2022 o 2023 dentro del prefijo de Wine por defecto (`~/.wine`), ejecutando su instalador con `wine`. Con
   otro prefijo, define `WINEPREFIX` o pon la ruta de `WwiseConsole.exe` en `config.txt` (clave `wwise`).
3. **auto-cdlc.** Descarga `auto-cdlc-…-linux.zip` de la
   [última versión](https://github.com/fesaje/auto-cdlc/releases/latest), descomprímelo y, en un terminal en
   esa carpeta, ejecuta `./install.sh`. Encuentra tus bibliotecas de Steam (normal, Flatpak o Snap) y te
   pregunta dónde dejar las canciones.
4. Mete tus mp3 en `input` y ejecuta `./auto-cdlc.sh` (la interfaz) o `./process.sh`.

Necesita unos **8 GB** libres: PyTorch para Linux trae las librerías de NVIDIA aunque no las uses (unos 4 GB).

## macOS (beta)

La versión de Mac es nueva y está menos probada: si algo falla, acepta enviar el informe anónimo de la
instalación y abre una [incidencia](https://github.com/fesaje/auto-cdlc/issues).

- Necesita un Mac con **Apple Silicon** (M1 o posterior) y **macOS 14** o posterior. Los Mac con Intel no
  sirven: las librerías que usa (PyTorch) ya no existen para ellos.
- **Rocksmith 2014 Remastered para Mac** (Steam) con el parche de CDLC para Mac de CustomsForge.
- **Wwise** 2019, 2021, 2022 o 2023 para Mac, instalado con el Audiokinetic Launcher: tiene que quedar en
  `/Applications/Audiokinetic`.
- Descarga `auto-cdlc-…-mac.zip` de la [última versión](https://github.com/fesaje/auto-cdlc/releases/latest),
  descomprímelo y abre **`install.command`**. La primera vez macOS puede bloquearlo porque no está firmado:
  clic derecho → Abrir → Abrir. Después usa **`auto-cdlc.command`** o **`process.command`**.
- Crea los `.psarc` de Mac (`_m.psarc`) y te ofrece la carpeta `dlc` del juego en tu biblioteca de Steam.

## Problemas frecuentes

| Síntoma | Solución |
|---|---|
| `install.bat` falla al instalar uv | Instálalo a mano desde <https://docs.astral.sh/uv/> y vuelve a ejecutar `install.bat`. |
| "No encuentro uv" al procesar | Cierra la ventana y vuelve a abrir `process.bat`. Si sigue, ejecuta otra vez `install.bat`. |
| El informe dice "sin psarc … Wwise" | No encuentra Wwise: instálalo o pon su ruta en `config.txt`. Mientras, puedes compilar a mano con DLC Builder (ver [uso](uso.md#compilar-o-retocar-a-mano)). |
| La canción no aparece en el juego | Comprueba que el `.psarc` está en la carpeta `dlc` de Rocksmith y que el CDLC Enabler está instalado. |
| El antivirus avisa | Suele ser por el CDLC Enabler o por `cdlc-pack.exe` (un ejecutable sin firmar). Añade una excepción para esas carpetas. |

Si nada de esto lo arregla, abre una [incidencia](https://github.com/fesaje/auto-cdlc/issues) con una
captura de la ventana.
