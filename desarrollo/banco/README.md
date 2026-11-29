# Evaluation bench (roadmap B1)

**English** | [Español](#español)

`banco.py` gives one number per song, and a total, for a version of auto-cdlc, measured against tabs
corrected by hand. No detection change is switched on by default without this number (roadmap rule 2), and
the 0.7 → 0.8 gate is that the bench gives a number per song for 0.7 (the baseline).

The references and the audio don't go in the public repository: they live in `desarrollo/banco/datos/`
(ignored by git) or in the folder set in the `AUTO_CDLC_BANCO` variable. Only the script is published.

## Building the bench

1. Pick about 20 songs: the 5 with swing or triplets (Giraluna, Todo el mundo arde, Hace tiempo, Another,
   Montreal), 2 or 3 by Sidonie and the rest varied (tempos, tunings, pick and fingers, busy and simple
   lines).
2. Process them with a version (say 0.7.0) and keep that `output` folder.
3. Correct each song's `.gp5` by hand (Guitar Pro, TuxGuitar): notes, strings and frets, techniques. **Keep
   the bars as they are** (number of bars and time signatures): the reference is placed in time with that
   run's beat map. If that run's bars are wrong (shifted downbeat), make the reference with `--no-bars`.
4. Freeze each one as a reference:

   ```
   uv run python desarrollo/banco/banco.py reference "output/Artist - Title" "Artist - Title (corrected).gp5"
   ```

   It writes `datos/references/Artist - Title.json`: the notes in seconds of the original song, with pitch,
   string, fret and techniques, and the bar starts.

## Measuring a version

Process the same audio files with the version to measure (into any folder) and run:

```
uv run python desarrollo/banco/banco.py evaluate output_0.7.1 --label 0.7.1
uv run python desarrollo/banco/banco.py compare datos/results/0.7.0.json datos/results/0.7.1.json
```

Each song is found by the fingerprint of its input file (or by its folder name). The result goes to
`datos/results/<label>.json`.

| Metric | What it measures |
|---|---|
| `notes_f` | F-measure of notes: onset within 50 ms and the same pitch |
| `onsets_f` | The same, ignoring pitch |
| `string_fret` | Matched notes on the same string and fret |
| `techniques` | Precision of the technique marks; 1.0 while nothing is marked (a missing technique costs nothing, a wrong one does) |
| `bars_f` | F-measure of bar starts within 70 ms |
| `score` | 100 × (0.55 notes + 0.2 string/fret + 0.2 bars + 0.05 techniques), spreading the weight of what a reference lacks |

Only the stretch the reference covers counts (from its first note to its last, one second either side).

## Synthetic cases

`synthetic` turns the cases of `desarrollo/pruebas/sintetico.py` into references (known notes and bars, no
strings): process each `mezcla.wav` naming it like its reference (`synthetic-caso0_118bpm`, for example).

## Fingering: IDMT-SMT-Bass-Single-Track

[IDMT-SMT-Bass-Single-Track](https://zenodo.org/records/7544099) has 17 bass lines with string and fret
annotated. `idmt` passes their notes, in order, through auto-cdlc's fingering and gives the share on the
annotated string and fret (the measure for roadmap B6); with `--notes` it also transcribes each track's
audio:

```
uv run python desarrollo/banco/banco.py idmt IDMT-SMT-BASS-SINGLE-TRACK --notes
```

The annotation reader takes XML (one element per note with onset, offset, pitch, string and fret
fields) or a text table `onset offset pitch string fret`. The string is worked out from pitch − fret
whenever that gives an open string of E standard (or a low B). It has not been tried on the real files
yet: check the first run.

---

## Español

[English](#evaluation-bench-roadmap-b1) | **Español**

`banco.py` da un número por canción, y un total, para una versión de auto-cdlc, medido contra tablaturas
corregidas a mano. Ningún cambio de detección se activa por defecto sin este número (regla 2 del roadmap), y
la puerta de la 0.7 a la 0.8 es que el banco dé un número por canción para la 0.7 (la línea base).

Las referencias y el audio no van al repositorio público: viven en `desarrollo/banco/datos/` (git lo
ignora) o en la carpeta de la variable `AUTO_CDLC_BANCO`. Solo se publica el script.

### Montar el banco

1. Elige unas 20 canciones: las 5 de swing o tresillos (Giraluna, Todo el mundo arde, Hace tiempo, Another,
   Montreal), 2 o 3 de Sidonie y el resto variado (tempos, afinaciones, púa y dedos, líneas cargadas y
   sencillas).
2. Procésalas con una versión (por ejemplo la 0.7.0) y guarda esa carpeta `output`.
3. Corrige a mano el `.gp5` de cada una (Guitar Pro, TuxGuitar): notas, cuerdas y trastes, técnicas.
   **Deja los compases como están** (número de compases y compás de cada uno): la referencia se coloca en
   el tiempo con el mapa de pulsos de esa pasada. Si los compases de esa pasada están mal (tiempo 1
   corrido), crea la referencia con `--no-bars`.
4. Congela cada una como referencia:

   ```
   uv run python desarrollo/banco/banco.py reference "output/Artista - Título" "Artista - Título (corregida).gp5"
   ```

   Escribe `datos/references/Artista - Título.json`: las notas en segundos de la canción original, con
   tono, cuerda, traste y técnicas, y los inicios de compás.

### Medir una versión

Procesa los mismos archivos de audio con la versión que quieras medir (en cualquier carpeta) y ejecuta:

```
uv run python desarrollo/banco/banco.py evaluate output_0.7.1 --label 0.7.1
uv run python desarrollo/banco/banco.py compare datos/results/0.7.0.json datos/results/0.7.1.json
```

Cada canción se encuentra por la huella de su archivo de entrada (o por el nombre de su carpeta). El
resultado va a `datos/results/<etiqueta>.json`.

| Métrica | Qué mide |
|---|---|
| `notes_f` | Medida F de las notas: ataque a menos de 50 ms y el mismo tono |
| `onsets_f` | Lo mismo, sin mirar el tono |
| `string_fret` | Notas emparejadas en la misma cuerda y traste |
| `techniques` | Precisión de las técnicas marcadas; 1,0 mientras no se marque ninguna (una técnica que falta no resta, una mal puesta sí) |
| `bars_f` | Medida F de los inicios de compás a menos de 70 ms |
| `score` | 100 × (0,55 notas + 0,2 cuerda/traste + 0,2 compases + 0,05 técnicas), repartiendo el peso de lo que una referencia no tenga |

Solo cuenta el tramo que cubre la referencia (de su primera nota a la última, con un segundo de margen).

### Casos sintéticos

`synthetic` convierte en referencias los casos de `desarrollo/pruebas/sintetico.py` (notas y compases
conocidos, sin cuerdas): procesa cada `mezcla.wav` con el nombre de su referencia (por ejemplo
`synthetic-caso0_118bpm`).

### Digitación: IDMT-SMT-Bass-Single-Track

[IDMT-SMT-Bass-Single-Track](https://zenodo.org/records/7544099) tiene 17 líneas de bajo con cuerda y traste
anotados. `idmt` pasa sus notas, en orden, por la digitación de auto-cdlc y da la parte que cae en la cuerda y
el traste anotados (la medida del roadmap B6); con `--notes` además transcribe el audio de cada pista:

```
uv run python desarrollo/banco/banco.py idmt IDMT-SMT-BASS-SINGLE-TRACK --notes
```

El lector de anotaciones acepta XML (un elemento por nota con campos de ataque, final, tono, cuerda y
traste) o una tabla de texto `ataque final tono cuerda traste`. La cuerda sale de tono − traste siempre que
eso dé una cuerda al aire de E estándar (o un Si grave). Aún no se ha probado con los archivos reales:
revisa la primera pasada.
