<div align="center">

# 🎸 auto-cdlc

**Creador automático de CDLC para Rocksmith 2014: convierte tus mp3 en canciones personalizadas de bajo (`.psarc`), en tu PC y gratis.**

[![Última versión](https://img.shields.io/github/v/release/fesaje/auto-cdlc?label=versi%C3%B3n&color=2ea44f)](https://github.com/fesaje/auto-cdlc/releases/latest)
[![Descargas](https://img.shields.io/github/downloads/fesaje/auto-cdlc/total?label=descargas&color=blue)](https://github.com/fesaje/auto-cdlc/releases)
[![Windows · Linux · macOS (beta)](https://img.shields.io/badge/Windows%20%C2%B7%20Linux%20%C2%B7%20macOS%20(beta)-0078D6)](docs/es/instalacion.md)
[![Licencia: MIT](https://img.shields.io/badge/licencia-MIT-lightgrey)](LICENSE)

[English](README.md) · **Español**

[**⬇ Descarga la última versión**](https://github.com/fesaje/auto-cdlc/releases/latest) ·
[Instalación](docs/es/instalacion.md) · [Preguntas frecuentes](docs/es/preguntas-frecuentes.md) · [Cambios](CHANGELOG.es.md)

https://github.com/user-attachments/assets/0573e3b3-61a2-43c2-81b5-324dd98d6650

<img src="docs/img/songs-es.png" alt="Interfaz de auto-cdlc: las canciones procesadas, por artista y álbum, con el informe de la seleccionada" width="900">

</div>

Crea tus propios **CDLC de Rocksmith** con las canciones que ya tienes: metes tus mp3 en una carpeta, lo
ejecutas y sales con canciones personalizadas `.psarc` listas para tocar el bajo en Rocksmith 2014
Remastered, con tablatura, dificultad dinámica, tono, letra y carátula. Todo se calcula en local con modelos de código abierto: sin cuentas, sin pagar
por canción y sin subir tu música a ningún sitio.

## ✨ Qué te da

|  |  |
|---|---|
| 🎼 **Tablatura de bajo** con **dificultad dinámica**, hasta 10 niveles por frase, como las oficiales | 🐢 Un **arreglo simplificado** ("Alt. Bass") para calentar: una nota por compás, medio compás, pulso o corchea |
| 🎛️ El **tono del ampli**: el oficial si el artista tiene DLC, o el que elijas para cada disco | 🎤 **Letra en pantalla**, **carátula**, álbum y año, cuando se encuentran |
| 🎚️ La **afinación** (E, Eb, Drop D, D… hasta BEAD, también para bajos de 5 cuerdas) y una **digitación** que mueve la mano lo mínimo | 📦 El **`.psarc`** listo, sin abrir DLC Builder, directo a la carpeta `dlc` de Rocksmith |
| ✏️ Un **visor de la tablatura** que suena con la canción: **corrige** notas y compases y **pon nombre a las secciones** en segundos | 🗺️ Un **mapa compás a compás** de dónde puede fallar la tablatura, y lo exigente de cada frase |
| 🖥️ Una **interfaz de texto** para ver tus canciones, lanzar tandas, cambiar ajustes y **retocar** tono, púa, velocidad o dificultad sin volver a analizar | 🔇 Una **versión sin bajo** opcional de cada canción, para tocar la línea de bajo con el grupo |
| ✅ Un **semáforo de fiabilidad** para cada canción (para ordenar y filtrar, y si quieres marcado en el título del juego), y las que conviene revisar aparte | 🔄 **Se actualiza solo**, en español e inglés |
| 🎸 Una **guitarra de acompañamiento** opcional y experimental (acordes de la mezcla, camino Rítmica) en el mismo `.psarc`, para que un guitarrista toque contigo — no es una transcripción de la guitarra de la canción; o, más lenta, la guitarra transcrita por MuScriptor (`guitar_accompaniment = muscriptor`) | |

## 🚀 Para empezar

1. **Instala Wwise** (de la 2019 a la 2023: convierte el audio) y el **CDLC Enabler** (deja que el juego
   cargue canciones personalizadas). [Paso a paso](docs/es/instalacion.md).
2. **Descarga** `auto-cdlc-…-windows.zip` de la [última versión](https://github.com/fesaje/auto-cdlc/releases/latest),
   descomprímelo y ejecuta **`install.bat`** (en Linux: el `-linux.zip` y `./install.sh`; en Mac, en beta:
   el `-mac.zip` e `install.command`, mira [Linux y macOS](docs/es/instalacion.md#linux)). Busca tus instalaciones de Rocksmith y te pregunta dónde
   dejar las canciones.
3. **Mete tus mp3** en `input` y ejecuta **`auto-cdlc.bat`** (la interfaz) o **`process.bat`** (directo,
   con unas pocas preguntas). Además de `.mp3` acepta `.flac`, `.wav`, `.ogg`, `.opus`, `.m4a`, `.aac` y `.wma`.

## 🔁 Del mp3 a tocar

1. **Procesa una tanda.** Marca tus canciones en la pestaña **Tanda** y pulsa Empezar. Las agrupa por
   artista y disco, pregunta solo lo necesario y después va sola, de noche si quieres: unos **3–4 minutos
   por canción** en un PC normal, sin tarjeta gráfica.

   <div align="center">
   <img src="docs/img/batch-es.png" alt="La pantalla de Tanda: canciones agrupadas por artista y disco con casillas, opciones de la tanda y resumen" width="900">
   </div>

2. **Mira qué conviene revisar.** En la pestaña **Canciones** cada canción tiene su semáforo de fiabilidad
   (`■■■` alta, `■■□` media, `■□□` baja; ordena por él, o pulsa **f** para ver solo las que conviene revisar) y
   un mapa de sus compases: verde bien, amarillo o rojo para echar un vistazo (la captura de arriba). Si quieres,
   también lo dice el título en el juego: `Canción [?]` o `Canción [??]`.
3. **Escucha y corrige en el visor.** Pulsa **v** sobre una canción para ver su tablatura compás a compás.
   **Espacio** toca la canción desde cualquier compás con el bajo de la tablatura encima, y el cursor va
   siguiendo la nota que suena. Una nota en otra octava, en la cuerda equivocada o que sobra, un compás una
   semicorchea adelantado o atrasado: una tecla cada cosa. Pon nombre a las secciones (estrofa,
   estribillo…) para que Riff Repeater tenga sentido, y marca con **m** los compases que no sepas arreglar.

   <div align="center">
   <img src="docs/img/viewer-es.png" alt="El visor de la tablatura: la tablatura de bajo compás a compás con secciones con nombre, una nota corregida, un compás marcado como mal y el compás que suena" width="900">
   </div>

4. **Pulsa g y a tocar.** El `.psarc` se rehace en segundos con tus correcciones, sin volver a analizar el
   audio, y va directo a la carpeta `dlc` de Rocksmith.

## ⚙️ Cómo funciona

```mermaid
flowchart LR
    A[mp3] --> B[Separar el bajo<br/>MDX / Demucs]
    A --> C[Pulso, tiempo 1<br/>y compases<br/>madmom + Beat This!]
    B --> D[Notas<br/>pYIN + CREPE]
    C --> E[Cuadrar las notas<br/>en la rejilla]
    D --> E
    E --> F[Afinación, digitación<br/>y niveles de dificultad]
    F --> G[.psarc<br/>cdlc-pack]
    A -.-> H[Letra, carátula,<br/>tono oficial]
    H -.-> G
    G --> V[Visor de la tablatura<br/>escuchar y corregir]
    V -- correcciones --> F
```

El detalle, para curiosos y para quien quiera colaborar, en [Cómo funciona](docs/es/funcionamiento.md).

## 🛠️ Ir más allá a mano

Para lo que el visor no hace, cada canción tiene su carpeta en `output` con todo lo que se usó para crearla:
`_AB.mp3` (con cascos, el bajo real por la izquierda y la tablatura por la derecha), `_clics.mp3` (un clic en
cada pulso, más agudo en el 1), un `.gp5`, un `.svl`, los XML de los arreglos y un proyecto de DLC Builder.
Ábrelos en Guitar Pro, TuxGuitar, Editor on Fire o DLC Builder y después vuelve a crear el `.psarc` sin
reanalizar: `process.bat --rebuild "output\Artista - Título"`. Es un buen **punto de partida para chartear
una canción a mano**: el mapa de pulsos y las notas ya están.

## 📚 Documentación

| | |
|---|---|
| **[Instalación](docs/es/instalacion.md)** | Requisitos, Wwise, CDLC Enabler, instalador y primera prueba |
| **[Preguntas frecuentes](docs/es/preguntas-frecuentes.md)** | Uso, revisar una canción, editar y recompilar, problemas habituales |
| **[Uso](docs/es/uso.md)** | La interfaz, las preguntas de la tanda, lo que sale, cada opción de `config.txt` |
| **[Cómo funciona](docs/es/funcionamiento.md)** | El proceso en detalle |
| **[Cambios](CHANGELOG.es.md)** · **[Software de terceros](TERCEROS.md)** | |

## ⚠️ Limitaciones

- **Windows** 10/11, **Linux** (x86_64, Rocksmith con Proton) y **macOS** en beta (Apple Silicon). Solo
  **bajo de 4 cuerdas**.
- **¿Qué tal sale?** Cada cambio se mide contra los arreglos de bajo oficiales de 67 canciones del disco del
  juego (20 para ajustar y 47 apartadas para comprobar): alrededor de **6 de cada 10 notas** salen exactamente
  como en el arreglo oficial (mismo ataque y mismo tono), unas **7 de cada 10** en la misma cuerda y traste, y
  **8 de cada 10** líneas de compás en su sitio. Solo se activa lo que gana ahí.
- Es una **transcripción automática**: las líneas de bajo claras salen muy tocables; las muy cargadas,
  sincopadas o con mezcla turbia tendrán notas de más, de menos o fuera de sitio, casi todas rápidas de
  arreglar en el visor. El swing y los compases compuestos (6/8, 12/8) todavía no se llevan bien.
- No detecta técnicas: slides, hammer-ons, slap o armónicos salen como notas normales.

## 💡 Por qué

Toco el bajo con Rocksmith y en las webs habituales de CDLC encontraba muy pocas canciones en español, así
que hice una herramienta para chartear las que nadie ha charteado. Está pensada para **practicar a nivel
personal**.

## 🤝 Ayudar a mejorarlo

Al procesar una tanda puedes enviar un **informe anónimo** de cada canción: el diagnóstico y la tablatura
generada, nunca el audio, la letra ni tus carpetas. Es opcional (`send_results = no` lo desactiva) y es
como mejora la transcripción. Lo más útil que puedes mandar: los compases que **marcas como mal** en el
visor, junto con tus correcciones (también anónimo, se envía al aplicarlas), y una **valoración de 1 a 5**
después de tocar una canción (tecla **p**). **Guitarristas**: probad la guitarra de acompañamiento experimental
y valoradla; yo no toco la guitarra y no sé juzgarla de oído.

¿Un fallo o una canción que sale mal? Abre una [incidencia](https://github.com/fesaje/auto-cdlc/issues) y
adjunta el **registro de la tanda** (`output\log_….txt`). En español o en inglés, como prefieras.

## 🙏 Hecho con

[Rocksmith2014.NET / DLC Builder](https://github.com/iminashi/Rocksmith2014.NET) ·
[audio-separator](https://github.com/nomadkaraoke/python-audio-separator) ·
[Demucs](https://github.com/facebookresearch/demucs) ·
[madmom](https://github.com/CPJKU/madmom) ·
[Beat This!](https://github.com/CPJKU/beat_this) ·
[librosa](https://github.com/librosa/librosa) ·
[torchcrepe](https://github.com/maxrmorrison/torchcrepe) ·
[LRCLIB](https://lrclib.net) ·
[Textual](https://github.com/Textualize/textual). Lista completa y licencias en [TERCEROS.md](TERCEROS.md).

<sub>Si buscabas: crear CDLC para Rocksmith 2014 · hacer tus propios CDLC · canciones personalizadas desde
mp3 · tablatura de bajo automática · psarc · CDLC en español · alternativa gratuita a los generadores de
CDLC de pago.</sub>

## ⚖️ Aviso legal y licencia

auto-cdlc no incluye ni descarga música. Está pensado para crear CDLC **de uso personal** a partir de
canciones que ya tienes. No subas tal cual a webs de CDLC lo que genera, ni compartas CDLC de canciones con
derechos sin permiso, sobre todo si existen como DLC oficial.

Rocksmith es una marca de Ubisoft. Este proyecto no tiene relación con Ubisoft ni con CustomsForge.

Código con licencia [MIT](LICENSE). Los modelos de madmom tienen licencia CC BY-NC-SA, así que el programa en
conjunto solo puede usarse **sin fines comerciales**. El software de terceros mantiene sus licencias.
