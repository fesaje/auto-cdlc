# Uso

[English](../en/usage.md) | **Español**

## Procesar canciones

Los menús, las preguntas y los informes salen en el idioma elegido al instalar (`language = es` o `en` en
`config.txt`).

Desde la 0.5, las carpetas, los archivos, las opciones y las claves de `config.txt` van en inglés para todo
el mundo. Si vienes de la 0.4 o anterior, la primera vez se renombran tus carpetas (`entrada` → `input`,
`salida` → `output`…) y tu `configuracion.txt` se convierte en `config.txt` (queda una copia en
`configuracion.txt.bak`). Los nombres antiguos (`procesar.bat`, `--forzar`, claves y valores en español)
siguen funcionando.

**Actualizaciones**: al empezar, el programa mira si hay una versión nueva publicada. Si la hay, enseña
las novedades y pregunta si actualizar. La actualización:

- no toca tu configuración, tus canciones ni los modelos descargados;
- añade a `config.txt` las opciones nuevas, si las hay;
- vuelve a lanzar el programa con la versión nueva.

Si la tanda va desatendida, no se actualiza. Se desactiva con `check_updates = no` o
`--no-update`.

- **Por lotes:** mete las canciones (mp3, flac, wav, ogg, m4a…) en la carpeta **`input`** y haz doble
  clic en **`process.bat`**. Puedes ir dejando canciones ahí: las ya procesadas se saltan.
- **Sueltas:** arrastra canciones o una carpeta encima de `process.bat`.

### Antes de empezar: las preguntas de la tanda

1. **Revisa lo pendiente.** Compara `input` con `output` y te dice cuántas hay, cuántas están hechas y
   cuántas faltan.
2. **Agrupa por artista > disco**, con las etiquetas del mp3 (artista del disco y álbum). Si una canción
   no trae disco, lo busca en internet por artista y título. Si tampoco aparece, va a "(sin disco)". Si un
   archivo no trae artista ni en las etiquetas ni en el nombre (`Seaside Rendezvous.mp3`), al procesarlo se
   busca el artista en internet por título y duración (±3 s); solo se usa si un artista gana con claridad, y el
   informe avisa de que se ha buscado. Si no, queda "Desconocido". La respuesta se guarda en
   `artists_found.json`.
3. **Fallidas de tandas anteriores**: si hay canciones que dieron error, las enseña y pregunta si
   reintentarlas (por defecto, no). Las que no se reintentan salen de la tanda y no se pregunta nada sobre
   ellas. Las que no tenían bajo (interludios, intros) se saltan sin preguntar.
4. **Preguntas de la tanda**: dificultad inicial, arreglo simplificado, **separación del bajo**
   (`completa`, con MDX y Demucs, o `rapida`, solo MDX y la mitad de tiempo; solo se pregunta con
   `separation_model = auto`, el valor por defecto) y si quieres **enviar los resultados** para ayudar a
   mejorar auto-cdlc (ver más abajo).
5. **Preguntas de cada disco**: tono del bajo y púa (`auto`, `pua` o `dedos`).
6. **Resumen**: ajustes, discos, número de canciones y tiempo estimado. Al final, "¿Empezar? (s/n)".

En todas las preguntas, **Intro** deja lo que hay entre corchetes. Es lo de `config.txt`, o lo que
elegiste la última vez para ese disco (se guarda en `output\album_settings.json`).

Si nadie contesta en 60 segundos (`question_timeout`), se usan los valores por defecto en todo y la tanda
arranca sola: puedes lanzarla y marcharte. Con `--no-questions` no pregunta nada.

Cada canción tarda unos 3-4 minutos, según el ordenador. Al final, el resumen lista las canciones que
conviene revisar (fiabilidad baja), las que se quedaron sin `.psarc` y las que no tenían bajo, y ofrece sacar
los archivos de la tanda de `input` (a `input\processed` y `input\discarded`).

### Qué sale

- Los **`.psarc`** van a la carpeta `psarc`, o a la que pongas en `psarc_folder` (lo práctico es la
  `dlc` de Rocksmith).
- En **`output\Artista - Título\`** queda todo lo demás:

| Archivo | Para qué |
|---|---|
| `informe.txt` | **Léelo primero**: afinación, púa, compás, tono, letra, arreglo simplificado, avisos. |
| `diagnostico.json` | Todas las medidas internas. Solo para depurar. |
| `*.rs2dlc` | Proyecto de DLC Builder, por si quieres recompilar o retocar a mano. |
| `*_bass_RS2.xml`, `*_bass2_RS2.xml`, `*_vocals_RS2.xml` | Arreglo de bajo, arreglo simplificado y letra en formato Rocksmith. |
| `*.ogg`, `*_preview.ogg` | Audio con silencio inicial para el compás de cuenta, y vista previa. |
| `*_nobass.ogg`, `*_nobass.rs2dlc` | Con `no_bass_version = yes`: la canción sin bajo y su proyecto. |
| `portada.png` | Carátula. |
| `*_AB.mp3` | **Con cascos**: izquierda = bajo real, derecha = tablatura sintetizada. |
| `*_clics.mp3` | La canción con un clic en cada pulso, más agudo en el tiempo 1. |
| `*.gp5`, `*.svl`, `*.mid` | Tablatura (Guitar Pro), mapa de pulsos y MIDI, para Editor on Fire. |

- En `output` queda además el **registro de cada tanda** (`log_AAAA-MM-DD_HH-MM.txt`): una línea
  por canción, los informes y el diagnóstico completo. Es el archivo que hay que adjuntar si algo falla.

## `config.txt`

| Clave | Valores | Para qué |
|---|---|---|
| `psarc_folder` | ruta | Dónde dejar los `.psarc`. Vacío: carpeta `psarc` del programa. |
| `build_psarc` | `yes` / `no` | Con `no` solo se genera el proyecto `.rs2dlc`. |
| `online` | `yes` / `no` | Con `no` no se conecta a internet: sin carátulas, tonos oficiales, letra ni actualizaciones. |
| `wwise` | ruta | Carpeta de Wwise o ruta de `WwiseConsole.exe`, solo si no lo encuentra solo (mira Program Files y `WWISEROOT`). |
| `cents_threshold` | número (30) | Desvío mínimo de la grabación respecto a La = 440 para cambiar el *Tuning Pitch*. |
| `album_cents` | `yes` / `no` | Mismo *Tuning Pitch* para las canciones de un disco que miden parecido (a 10 cents o menos de su mediana). |
| `difficulty` | `own` (propia) / `dlcbuilder` / `none` (ninguna) | Tipo de dificultad dinámica (ver abajo). |
| `start_difficulty` | 0–95 | % de notas con que empieza cada frase. Se pregunta en cada tanda. |
| `dd` | `auto` / `notes` / `hand` / `riff` | Cómo se gradúan los niveles de `difficulty = own`. `auto` (por defecto): `hand` desde la 0.9.1. `notes`: solo por el pulso, como hasta la 0.9.0. `hand`: los mismos pasos, pero las notas que hacen saltar la mano, cambiar de cuerda o van rápidas esperan a los niveles difíciles; los fáciles se quedan con los tiempos fuertes y la mano quieta. `riff` (en pruebas, desde la 0.9.1): los niveles fáciles se quedan con el ritmo que se repite en el riff, también fuera de tiempo, y cada nivel tiene más o menos las notas de las canciones oficiales. Las canciones hechas antes de la 0.9.1 siguen con `notes` al regenerarlas; para cambiar una sin volver a analizarla: `process.bat --regenerate "output\Artista - Título" --dd hand` (y `--dd notes` para volver). La tecla **l** del visor enseña cada nivel. También `--dd`. |
| `split_repeated`, `reattack_threshold_db` | `yes` / `no`, dB (3) | Cortar las notas repetidas que salen como una larga. |
| `fingering` | `auto` / `classic` / `hand` | Cómo se elige la cuerda y el traste de cada nota. `auto` (por defecto): la recomendada, `hand` desde la 0.8.6 (`classic` es la de hasta la 0.8.5). `hand`: sigue la posición de la mano (un dedo por traste), evita cuerdas al aire y saltos, y las anclas cuadran con la digitación. También `--fingering`. |
| `onset_detector` | `auto` / `mixed` / `neural` / `librosa` | Cómo se encuentran los ataques. `auto` (por defecto): el recomendado, de momento `librosa` como antes de la 0.8. `mixed`: librosa más la red de ataques de madmom para partir las notas que se vuelven a pulsar (en medida en el banco). `neural`: solo la red. También `--onset-detector`. |
| `crepe_pitch` | `yes` / `no` | Tono de cada nota con la red CREPE. |
| `quantize` | `auto` / `hard` / `soft` | Cómo se colocan las notas en el pulso en Rocksmith. `auto` (por defecto): la recomendada, de momento `hard` como hasta la 0.8.6. `hard`: cada nota justo en la rejilla de semicorcheas. `soft`: cada nota recorre el 60 % del camino hasta la rejilla, conservando algo del aire, y las partes en las que el bajo toca con shuffle o en tresillos usan la rejilla de tresillos (en medida en el banco). El `.gp5` sigue en semicorcheas. También `--quantize`. |
| `techniques` | `auto` / `off` / `safe` / `all` | Técnicas en la tablatura, leídas de cómo se mueve el tono de cada nota: slides (con la nota a la que llegan, enlazada), ligados (hammer-on y pull-off) y bends con su curva. `auto` (por defecto): `off`. **No recomendado**: en canciones reales solo acierta el 6–7 % de los slides que marca (banco, 0.8.8), así que se queda para pruebas. `safe`: solo las que los dos detectores de tono ven claras (mejor una técnica de menos que una mal puesta). `all`: también las dudosas, el vibrato y los slides al aire al final de una nota. El informe dice cuántas ha puesto. Solo en el arreglo principal, no en Alt. Bass ni en el `.gp5`. También `--techniques`. |
| `mutes` | `auto` / `off` / `on` | Notas muertas (fret-hand mutes, desde la 0.9.2): un golpe con ataque claro pero sin tono que se corta enseguida, escrito con una **x** en el juego y en el `.gp5`. Los golpes que van con el bombo o la caja (batería que se cuela en el bajo separado) se descartan, salvo a contratiempo con un golpe de batería flojo (notas fantasma del funk). Solo salen en los niveles altos de dificultad y nunca en Alt. Bass. `auto` (por defecto): `off`. **No recomendada**: en el banco (51 notas muertas oficiales en 20 canciones) marcó 22 y acertó 1, y la mitad de las mal puestas cayeron en notas normales, así que queda como opción de prueba. `on`: se marcan. El informe tiene una línea NOTAS MUERTAS (con `off` dice cuántas marcaría `on`). Las canciones procesadas con la 0.9.2 o posterior lo cambian sin volver a analizar: `--regenerate "output\Artista - Título" --mutes on` (también en la ventana de Retocar); la tecla **d** del visor pone o quita una a mano. También `--mutes`. |
| `durations` | `auto` / `off` / `on` | Duración de las notas (desde la 0.9.2): `off`, como antes: cada nota dura hasta la siguiente y lleva cola (sustain) si dura un tiempo o más. `on`: cada nota acaba donde cae la energía del bajo separado, y las notas de menos de un tiempo van sin cola, para que una nota corta no te haga mantenerla. `auto` (por defecto): `off`. **No recomendada**: en el banco, cortar por la energía casi no cambia nada (el error mediano del final de las notas largas oficiales se queda en 0,29 tiempos; cola en el 18 % de las notas cortas oficiales en vez del 19 %), porque en los stems reales el bajo sigue sonando hasta la nota siguiente, así que queda como opción de prueba. El informe tiene una línea DURACIÓN DE LAS NOTAS y el visor de tablatura dibuja la cola de cada nota. Las canciones procesadas con la 0.9.2 o posterior lo cambian sin volver a analizar: `--regenerate "output\Artista - Título" --durations on` (también en la ventana de Retocar). También `--durations`. |
| `sections` | `auto` / `fixed` / `named` | Secciones con nombre en Riff Repeater y Learn a Song (intro, estrofa, preestribillo, estribillo, puente, solo, riff, final) en vez de un "riff" cada 8 compases. Salen de las partes que se repiten en la canción y de la letra sincronizada de LRCLIB: las líneas que vuelven a cantarse son el estribillo. Las frases empiezan donde empieza cada sección y la vista previa del juego, 2 s antes del primer estribillo. Sin letra en LRCLIB solo pone intro, riff y final (mejor un nombre genérico que uno mal puesto). `auto` (por defecto): `fixed`, como hasta la 0.8.8. **No recomendado**: en el banco (20 arreglos oficiales) solo el 37 % de lo que llama estribillo lo es y los límites no mejoran a los fijos, así que se queda para pruebas. El informe tiene una línea SECCIONES. Para las canciones ya procesadas hay que volver a procesarlas. También `--sections`. |
| `crepe_octave` | `auto` / `crepe` / `pyin` | Quién decide la octava cuando CREPE y pYIN no coinciden por una octava justa. `auto` (por defecto): la recomendada, de momento `crepe` como hasta la 0.8.5. `pyin`: se queda la de pYIN, porque CREPE a veces sube una octava las notas más graves (en medida en el banco). También `--crepe-octave`. |
| `five_string` | `yes` / `no` (`no`) | Bajo de 5 cuerdas: las canciones que bajan de Mi van en BEAD y no hay que reafinar. |
| `bass_tone` | `auto`, `clean`, `clean_pick`, `overdrive`, `distortion`, `fuzz` o un tono oficial | Sonido del bajo. Es el valor por defecto de la pregunta de cada disco. |
| `scroll_speed` | 0.5–5, o `auto 1.3` | Velocidad de las notas por el mástil (ver abajo). |
| `simple_arrangement` | `beat`, `half`, `bar`, `eighth`, `no` | Segundo arreglo simplificado. Se pregunta en cada tanda. |
| `no_bass_version` | `yes` / `no` (`no`) | Crear también un `.psarc` con la canción sin bajo (ver abajo). |
| `guitar_accompaniment` | `yes` / `no` / `muscriptor` (`no`) | Experimental: una guitarra rítmica (acordes de la mezcla, un rasgueo por tiempo) en el `.psarc` de cada canción, en el camino Rítmica. No es una transcripción de la guitarra de la canción (ver abajo). Un minuto más por canción. `muscriptor`: en su lugar, la guitarra transcrita por MuScriptor (unos 15 minutos más por canción; ver abajo). También `--guitar accompaniment\|muscriptor\|no`. |
| `bass_notes` | `auto` / `own` / `with_guitar` / `muscriptor` | De quién son las notas del bajo (experimental): de auto-cdlc (`own`), de MuScriptor en las canciones con la guitarra de MuScriptor (`with_guitar`) o siempre (`muscriptor`, unos 15 minutos más por canción sin esa guitarra). `auto` = la recomendada (`own` desde la 1.0.5). Ver *Las notas de bajo de MuScriptor* |
| `guitar_join_anchors` | `yes` / `no` (`yes`) | Experimental, solo para la guitarra de MuScriptor: la mano se queda quieta mientras los trastes que se tocan caben en cuatro (en el banco, la mitad de cambios de mano o menos; mismas notas y acordes). Las canciones que ya la llevan lo toman al regenerarlas. `no` = como antes. |
| `long_lead_in` | `yes` / `no` (`yes`) | Si la primera nota del bajo cae antes del segundo 8, añadir silencio para que caiga en el 10 (las notas siguen a tiempo con la música). Solo al procesar: para cambiar una canción que ya tienes, vuelve a procesarla. Mira las notas de bajo de auto-cdlc, así que una guitarra, o el bajo de MuScriptor, pueden empezar antes. También `--long-lead-in yes\|no`. |
| `reliability_mark` | `yes` / `no` (`no`) | Marcar en el título del juego las canciones cuya tablatura puede no ser fiable: `Título [?]` (media) o `Título [??]` (baja); la fiabilidad alta no lleva marca. No cambian de sitio en la lista alfabética del juego. También `--reliability-mark yes\|no`, y por canción con Retocar (ver "El semáforo de fiabilidad"). |
| `lyrics` | `yes` / `no` | Letra en pantalla: la de tu archivo `.lrc` si lo hay (ver *Letra*) o la de LRCLIB. |
| `question_timeout` | segundos (60) | Tiempo sin respuesta antes de arrancar con los valores por defecto. |
| `language` | `es` / `en` | Idioma de menús, preguntas e informes. Lo pregunta `install.bat`. |
| `check_updates` | `yes` / `no` | Buscar versiones nuevas al empezar y ofrecer instalarlas. |
| `send_results` | `ask` / `yes` / `no` | Envío voluntario de resultados (por defecto se pregunta en cada tanda). |

Opciones de la línea de comandos (para `process.bat` o `uv run auto_cdlc.py`): `--force` (repite canciones
ya hechas), `--no-questions`, `--no-update`, `--no-psarc`, `--offline`, `--rebuild` (ver abajo),
`--psarc CARPETA`, `--wwise RUTA`, `--output CARPETA` y `--keep-stems` (guarda cada stem separado en `.ogg` en la
carpeta `stems` de la canción, unos 30 MB por canción; lo usa el banco de pruebas). `--help` las lista todas.

### Dificultad dinámica

Con `difficulty = own`, cada frase de 4 compases empieza con muy pocas notas y va sumando por pasos
rítmicos: una nota por compás, por medio compás, por tiempo, por corchea y todas. Cada paso entra
primero en los compases impares de la frase y luego en todos, hasta 10 niveles. Las frases que se repiten
(estribillos, estrofas) comparten progreso.

`start_difficulty` quita los niveles más fáciles. Con 50, cada frase empieza ya con la mitad de sus
notas.

### Tono del bajo

- `auto`: si la canción o el artista tienen DLC oficial, usa su tono. Para eso consulta una base de
  1.611 tonos de bajo oficiales, la misma que usa DLC Builder. Si no, usa el limpio, o el limpio
  brillante si se detecta púa.
- `clean` (limpio), `clean_pick` (limpio con púa), `overdrive` (saturado), `distortion`, `fuzz`: tonos de canciones oficiales elegidos como
  referencia para cada tipo de sonido.
- También vale el nombre de cualquier tono oficial, por ejemplo `RageKilling_bassdist`.

No hay detección automática de distorsión: con lo que deja el separador no se distingue bien. Por eso se
pregunta por disco.

### Velocidad de scroll

Es lo rápido que vienen las notas hacia ti:

- **Más baja:** las ves con más antelación, pero más juntas.
- **Más alta:** más separadas, pero con menos margen para leerlas.

Con `auto 1.3` se ajusta al tempo de cada canción: 1.3 a 120 BPM, la mitad a 60, vez y media a 180,
siempre entre 0.9 y 2.2.

### Arreglo simplificado

En el juego aparece como **"Alt. Bass"**, junto al bajo normal. Solo lleva las notas de los puntos fuertes
del ritmo:

- `beat`: una por tiempo (por defecto);
- `half`: una por medio compás;
- `bar`: una por compás;
- `eighth`: una por corchea.

Cada nota se mantiene hasta la siguiente. Tiene su propia dificultad dinámica y su propio porcentaje.

### Modelo de separación del bajo

`separation_model = auto` (por defecto desde la 0.8.7) separa y transcribe con MDX y con Demucs y en cada
canción se queda con uno: Demucs, salvo que pierda el tono (menos del 5 % de la canción con tono fiable) o
encuentre 1,45 veces las notas de MDX o más (en canciones lentas y notas largas oye notas que no están); y
Demucs siempre que MDX casi no tenga tono (menos del 7 %). En el banco de pruebas acierta más notas (72,85
puntos frente a 69,65 con MDX solo), pero tarda el doble más o menos. El registro dice con cuál se ha quedado
cada canción y por qué.

`process.bat` pregunta antes de cada tanda si quieres la vía rápida (`rapida`: solo MDX) y en la pestaña
Tanda de la interfaz está la opción **Separación del bajo**. `mdx` es esa vía rápida siempre, sin preguntar,
y da el tono de las notas más estable. `demucs` coloca las notas más exactas en el tiempo en mezclas limpias,
pero en las densas puede perder el tono, y tarda 1,5 veces más que MDX. Con un bajo de sintetizador Demucs
puede no encontrar bajo; para esas, usa `mdx`. Solo para una tanda: `--separation mdx|demucs|auto` (así no se
pregunta).

Demucs usa una semilla fija, así que la misma canción procesada dos veces da exactamente el mismo resultado (antes,
dos pasadas salían un poco distintas: Demucs desplaza la canción al azar). La línea SEPARACIÓN DEL BAJO del informe
dice qué separador se quedó la canción y que se usó la semilla.

Si tu `config.txt` tenía `separation_model = mdx` sin tocar (el valor por defecto de antes), al actualizar
pasa a `auto`. Si lo habías cambiado tú, se respeta.

### Letra

Se busca en [LRCLIB](https://lrclib.net) y solo se usa si la duración coincide con la de tu archivo
(±2 s). LRCLIB da el momento en que empieza cada línea: las palabras de la línea se reparten de forma
aproximada.

**Tu propia letra** (desde la 1.0.4): pon un archivo `.lrc` sincronizado junto a la canción en `input`, con el mismo
nombre (`Cancion.mp3` y `Cancion.lrc`). Se usa en lugar de la de LRCLIB, también sin internet, y no se comprueba la
duración: sus tiempos tienen que ser los de tu archivo de audio. Necesita un tiempo en cada línea, como `[01:23.45]La
línea`; si no los tiene no se usa, y `informe.txt` lo dice. Los tiempos palabra por palabra no se tienen en cuenta (solo
los de las líneas).

En una canción ya procesada, pon el `.lrc` ahí o en la carpeta de la canción en `output` (ahí, con cualquier nombre) y usa
la **e** (Retocar) > **Letra**, o `--regenerate "output\Artista - Título" --lyrics own`. `--lyrics online` vuelve a buscarla
en LRCLIB y `--lyrics no` la quita.

### Envío de resultados

Es voluntario: en cada tanda se pregunta. Intro equivale a "sí", pero si nadie contesta (tanda
desatendida) no se envía nada. Si dices que sí, al acabar cada canción se envía:

- el diagnóstico, el informe y la tablatura (los XML del bajo, y el de la guitarra si la canción lleva guitarra de
  acompañamiento);
- tu valoración de la canción, si la has dado (ver abajo);
- la versión, el sistema y la configuración usada;
- un identificador anónimo de la instalación.

Nunca se envían el audio ni la letra, y las rutas de tu ordenador se quitan antes de enviar. Son unos
10 KB por canción. Sirve para encontrar los casos en los que falla y mejorar el programa. Si el servidor no
responde (los días de partido en España se bloquean algunas de sus direcciones), los resultados se guardan en
`pending_uploads` y se mandan con la siguiente tanda.

### Valorar una canción (de 1 a 5)

Después de cada canción puedes puntuar cómo ha salido, de **1** (mal) a **5** (muy bien), cada arreglo: el bajo y,
si la canción la tiene, la guitarra de acompañamiento, con un comentario corto si quieres ("el estribillo va
adelantado", "los acordes de la guitarra fallan en el puente"). Es opcional: sin valoración todo funciona igual.

- En `process.bat`, al acabar cada canción de la tanda: escribe el número y pulsa Intro (Intro solo la salta, `no`
  deja de preguntar en el resto de la tanda). Las teclas pulsadas mientras se procesaba la canción no cuentan. Si
  nadie contesta en `question_timeout` segundos (60 como mucho), la tanda sigue y deja de preguntar, así que una
  tanda que dejas de noche no espera a nadie.
- En la interfaz: el interruptor **Pedir valoración al terminar cada canción** de la pestaña Tanda (encendido por
  defecto) abre una ventana pequeña al acabar cada canción; mientras, la tanda sigue. **Sin valorar** (o Esc) la cierra.
- Más tarde, después de tocarla: tecla **p** en la pestaña Canciones. El panel de la canción enseña su valoración y si
  se ha enviado.

La valoración se guarda en la carpeta de la canción (`valoracion.json`; al volver a procesarla con `--force` se borra,
porque era de la tablatura anterior) y viaja con los resultados anónimos de esa canción si `send_results` lo permite.
Una valoración dada después de enviar los resultados de la canción (desde Canciones o desde la tanda de la interfaz) se
envía sola, con la tablatura y el diagnóstico de la canción, si dejas encendido **Enviarla**. Con `send_results = no`
solo se guarda en la carpeta.

## Lo que detecta solo

- **Afinación**: E estándar, Eb, Drop D, D, Drop C#, C#, Drop C, C, Drop B o BEAD (B estándar). Se queda en E
  estándar salvo que haya notas graves que no quepan. Cuando la canción baja de Mi, compiten las
  afinaciones drop y las bajadas que llegan a su nota más grave y decide la digitación; BEAD, solo si esa nota
  es Si. El afinador de Rocksmith te pide la correcta. Si se equivoca, elígela tú: ver *Elegir la afinación a mano*.
- **Bajo de 5 cuerdas**: con `five_string = yes`, toda canción que baje de Mi sale en BEAD, que tocas en tus
  cuerdas B, E, A y D sin reafinar.
- **Referencia de afinación de la grabación**: muchos discos no están a La = 440 Hz. Si el desvío es
  grande (`cents_threshold`), se pone como *Tuning Pitch*. Las canciones de un mismo disco que miden parecido
  (a 10 cents o menos de la mediana del disco) llevan todas el mismo: la mediana del disco si llega al umbral y
  440 si no, para no reafinar entre canciones del mismo disco (`album_cents = yes`, por defecto). Se aplica al
  terminar cada tanda, también a las canciones del disco hechas antes, y al retocar una canción. Para igualar de
  una vez lo que ya tienes: `process.bat --album-cents` (solo reescribe el Tuning Pitch y vuelve a crear el
  `.psarc` de las que cambian, sin analizar; dice qué canciones cambia). Si tenías el `.psarc` antiguo en la
  carpeta `dlc` del juego, se sustituye por el nuevo, que se llama igual.
- **Púa o dedos**, por el "clic" del ataque. Se puede fijar por disco.
- **Compás**: 4/4 o 3/4 (también 6/8), con compases sueltos de 2 a 6 tiempos. El informe da el minuto
  de cada compás irregular.
- **Canciones sin bajo** (interludios, intros): se saltan con un aviso en vez de inventar una
  tablatura.

## Revisar el resultado

`informe.txt` tiene dos bloques que te dicen dónde mirar (desde la 0.7):

- **Jugabilidad**: notas por segundo y cambios de posición de la mano por segundo en cada frase (4
  compases), con las frases exigentes (desde 6 notas/s o 1 cambio de posición/s). Cuando lo es una cuarta
  parte de las frases o más, sugiere el arreglo simplificado. Si muchas notas de esas frases salen de partir
  notas repetidas, lo dice: si en el disco suena una nota larga, prueba `split_repeated = no` o sube
  `reattack_threshold_db`.
- **Fiabilidad** de toda la canción: alta, media o baja, con los motivos (ver "El semáforo de fiabilidad", más
  abajo).
- **Compases que conviene revisar**: los compases donde algo no cuadra, con su minuto en la canción
  original: pulso dudoso (irregular, o rellenado porque el detector se calló), tiempo 1 dudoso (otro tiempo
  del compás pesa más), compás irregular, notas fuera de la rejilla (la mayoría entre dos semicorcheas,
  típico del swing y los tresillos) y tono del bajo poco claro (la mayoría de las notas con un tono que ni
  pYIN ni CREPE pudieron medir). La interfaz enseña lo mismo como un mapa de colores, un cuadro por compás.

1. Escucha `_clics.mp3`: los clics deben ir con la batería y el agudo caer en el tiempo 1. Si el
   informe dice "tiempo 1 dudoso", empieza por aquí.
2. Escucha `_AB.mp3` con cascos:
   - suena solo la izquierda → **falta** una nota;
   - suena solo la derecha → **sobra** una nota;
   - suenan las dos pero desafinan → nota equivocada o en otra octava.

### El semáforo de fiabilidad

Cada canción lleva una fiabilidad que sale de los avisos de su análisis (pulso inestable, tiempo 1 dudoso, muchos
compases irregulares, notas fuera de la rejilla, tono del bajo poco claro): **alta** sin ninguno, **media** con
uno, **baja** con dos o más. Desde la fase C3 del roadmap se ve de un vistazo:

- En la pestaña **Canciones**, la columna **Fiab.**: tres barras y la palabra, en color — `■■■ alta` (verde),
  `■■□ media` (amarillo), `■□□ baja` (rojo), `?` en canciones de versiones muy antiguas. Las barras se entienden
  también sin color. Pulsando la cabecera salen primero las que conviene revisar (otra vez, al revés; `?` siempre
  al final). **f** (o el botón **Fiab.** junto al filtro) va pasando por *todas* → *media y baja* → *solo baja* →
  *solo alta*. El filtro de texto acepta también `fiab:baja` / `rel:low` (y los otros niveles).
- En la pestaña **Tanda**, las canciones procesadas llevan al lado las mismas barras, y las de la tanda las toman
  al terminar; **f** (o el botón **Fiab.**) filtra el árbol igual.
- **En el juego**, si quieres: con `reliability_mark = yes` (Ajustes, o `--reliability-mark yes` para una tanda) las
  canciones de fiabilidad media o baja llevan una marca corta al final del título: `Cerca del mar [?]` o `Cerca del
  mar [??]`. Solo cambia el título que se ve: el juego las sigue ordenando por el título sin marca, así que no
  cambian de sitio en la lista, y la clave DLC y el nombre del `.psarc` no cambian (se sustituye el anterior).
  Canciones ya procesadas: **Retocar** (tecla e, *Marca de fiabilidad en el título del juego*) o `process.bat
  --regenerate "output\Artista - Título" --reliability-mark yes|no`, en segundos, sin volver a analizar. La marca
  sigue el nivel de la canción si una versión posterior lo mide otra vez, y la versión sin bajo no la lleva nunca.

## En Rocksmith

- Elige la canción en *Learn a Song*. Si tiene arreglo simplificado, verás **Bass** y **Alt. Bass**.
- La dificultad dinámica sube sola según aciertas. Para tocarla entera desde el principio: **Riff
  Repeater** → selecciona toda la canción → *Set Difficulty* al 100 %.

## La interfaz (`auto-cdlc.bat`)

Desde la 0.5.1 hay también una interfaz de texto, al estilo de Midnight Commander: ejecuta
**`auto-cdlc.bat`**. Se maneja con ratón o teclado y tiene tres pestañas. Mientras arranca, la ventana dice qué
está haciendo (buscar versión nueva, abrir), y ya abierta, una línea abajo enseña lo que aún está leyendo
(canciones procesadas, la carpeta `input`) hasta que las listas están completas.

- **Canciones**: todas las procesadas por artista, álbum y título (pulsa una cabecera para ordenar por esa
  columna, **/** para filtrar), con fiabilidad (barras de color, ver "El semáforo de fiabilidad"; **f** filtra por
  ella), BPM, afinación, tono, púa, velocidad de scroll y
  arreglo. La columna **Afinación** usa los nombres cortos del juego (E, Eb, Drop D, D, Drop C#, C#, BEAD…) y
  lleva los cents cuando la grabación está desafinada (`E +35¢`: el Tuning Pitch que pide el juego); pulsando su
  cabecera se ordenan de la más aguda a la más grave, con las de la misma afinación juntas (otra vez, al revés). El
  filtro también la busca (`drop`, `eb`). Al seleccionar una ves su afinación, su informe y un mapa de sus
  compases (verde bien, amarillo o rojo para revisar). La afinación se lee de lo que ya hay en la carpeta de la
  canción (`analisis.json`, el XML o `diagnostico.json`), sin volver a analizar; las canciones de versiones muy
  antiguas sin ese dato salen con **?** (siempre al final de la lista). Teclas: **v** (o Intro) ver la tablatura y corregirla (ver abajo), **e** retocar
  (tono, púa, velocidad… ver abajo), **p** valorarla de 1 a 5 (ver "Valorar una canción"), **b** volver a compilar el `.psarc`, **o** abrir su carpeta, **c** oír
  los clics, **a** oír el A/B, **r** recargar.
- **Tanda**: las canciones de `input` y sus subcarpetas, agrupadas por artista y álbum (de las etiquetas),
  cada una como nueva, procesada, falló antes o sin bajo. Las nuevas salen marcadas. **Espacio** marca la
  línea del cursor (un disco o un artista entero de una vez); **Todas**, **Ninguna**, **Solo nuevas** e
  **Invertir** (teclas t, n, v, i) actúan sobre las que se ven. El filtro (tecla /) reduce la lista por
  artista, álbum o título, y **Solo marcadas** (tecla m) esconde las no marcadas; mientras corre una tanda
  solo se ven las suyas. Una canción ya procesada que marques se repite. La primera opción de la tanda, **Qué
  generar**, dice qué lleva el `.psarc` de cada canción: **Solo bajo**, o **Bajo + guitarra (experimental)**; con
  guitarra, **Guitarra** elige **MuScriptor** (acordes y notas transcritos, unos 15 minutos más por canción) o
  **Acompañamiento** (acordes de madmom, un minuto más). El resumen de abajo lo repite (`se genera: bajo + guitarra de
  MuScriptor`). Si MuScriptor no está configurado todavía, la línea de debajo lo dice y **Empezar** abre antes la
  configuración (ver "Guitarra de MuScriptor"). Las ya procesadas llevan su
  afinación al lado (la toman al terminar las que hace la tanda), y el resumen de abajo dice cuántas
  afinaciones distintas hay entre las marcadas (`3 afinaciones distintas: E 4, Drop D 2, Eb 1`); las que solo se
  separan 10 cents o menos cuentan como una (`E -30 a -38¢`), porque no se reafina por tan poco. **Por
  afinación** (tecla a) agrupa la lista por afinación (de la más aguda a la más grave; las nuevas, sin
  afinación todavía, en **?**), la tanda se procesa en ese orden y **Ver en Canciones** las ordena igual: así
  tocas seguidas las de la misma afinación sin reafinar entre canciones. Las canciones procesadas llevan también
  sus barras de fiabilidad, y **f** filtra el árbol por fiabilidad.
  Elige las opciones de la derecha, mira el resumen de abajo y pulsa **Empezar**: a la derecha sale el
  progreso, y cada canción acaba como hecha (fiable o para revisar), error o sin bajo. **Ver en Canciones**
  abre la pestaña Canciones solo con esa tanda. Es lo mismo que `process.bat`, sin las preguntas (la
  separación completa o rápida se elige en **Separación del bajo**, y el tiempo estimado la tiene en cuenta).
- **Ajustes**: todas las opciones de `config.txt` con una explicación corta. **Guardar** las escribe en el
  archivo.

`process.bat` sigue funcionando como siempre. Los dos buscan versión nueva al arrancar.

**Dónde van los .psarc.** Si tienes varias instalaciones de Rocksmith en el PC (otras bibliotecas de Steam,
una copia en otro disco), **Buscar Rocksmith…**, junto a `psarc_folder` en Ajustes, las lista todas con
cuántos .psarc tiene cada carpeta dlc; elige una, o la primera opción para la carpeta `psarc` de auto-cdlc,
y pulsa Guardar. Lo mismo desde la línea de comandos: `process.bat --find-rocksmith`. El instalador también
lo pregunta.

**Del mp3 al juego** (desde la 1.0.5). Con `psarc_folder` vacío las canciones se quedan en la carpeta `psarc` de auto-cdlc, donde el juego
no las ve. Si al acabar una tanda se encuentra la carpeta dlc de Rocksmith, la interfaz pregunta (una vez cada vez que la abres) si
quieres usarla desde entonces y **copiar** allí las canciones que le falten; `process.bat --find-rocksmith` también lo pregunta. Siempre
pregunta antes y comprueba el tamaño de cada copia. Nunca sobrescribe, mueve ni borra: una canción que ya está con otro tamaño no se
toca, y lo dice.

## Ver la tablatura y corregirla

Desde la 0.9.0, **v** (o Intro) sobre una canción de la pestaña Canciones abre el **visor**: la tablatura de
bajo compás a compás, con el número de cada compás, su sección y un cuadro amarillo o rojo en los que conviene
revisar (los del mapa de colores). El cursor va de nota en nota.

- **Oír**: **Espacio** toca la canción desde el compás del cursor con el bajo de la tablatura encima (un
  sonido de bajo sencillo, como el del A/B), y el cursor sigue la nota que suena. **Espacio** otra vez para.
  **a** cambia lo que se oye: canción y tablatura juntas, A/B (canción a la izquierda, tablatura a la
  derecha) o solo la canción. Usa el reproductor del sistema (en Linux hace falta `paplay`, `pw-play`,
  `aplay` o `ffplay`).
- **Moverse**: flechas **← →** nota a nota (un compás sin notas también es una parada), **↑ ↓** una fila
  arriba o abajo, **n** y **p** el siguiente o anterior compás para revisar, **Inicio** y **Fin**. **t** va
  a un tiempo: escríbelo como sale en el juego (`2:14`) y el cursor va al compás más cercano; el silencio del
  principio ya está contado, y la línea de arriba dice el tiempo del compás del cursor. **w** estrecha o ensancha
  el dibujo.
- **Corregir**: **+** y **-** suben o bajan la nota una octava (en la cuerda donde está la mano);
  **Mayús + ↑ ↓** (o **k** y **j**) la pasan a la cuerda de arriba o de abajo con el mismo sonido; **x** (o
  Supr) la quita (sale como un punto gris; **x** otra vez la recupera); **d** la convierte en nota muerta (una
  **x**, un golpe sin tono; desde la 0.9.2) o la devuelve a nota pulsada; **Mayús + ← →** (o **<** y **>**) mueven
  todo el compás una semicorchea antes o después; **m** marca el compás como "esto está mal" aunque no sepas
  arreglarlo; **s** pone nombre a la sección que empieza en ese compás (intro, estrofa, preestribillo,
  estribillo, puente, solo, riff, final) o la quita. **r** deshace lo de la nota y el compás del cursor y
  **z** deshace el último cambio. Las notas cambiadas salen en azul claro y las de un compás movido en
  morado.
- **Aplicar**: cada corrección se guarda al momento en `analisis.json` (la tablatura analizada no se toca,
  así que todo se puede deshacer). **g** reescribe el arreglo, el `.gp5` y el `.psarc` con ellas en unos
  segundos, sin volver a analizar el audio. Si pusiste nombre a un estribillo, la vista previa del juego
  empieza en el primero. Si sales sin aplicar, la pestaña Canciones lo avisa, y cualquier retoque (**e**,
  **b** o `--regenerate`) las aplica también.
- **Ver un nivel de dificultad**: **l** enseña la tablatura del nivel más fácil como la tendrá el juego (con
  las correcciones, aplicadas o no) y **+** y **-** suben y bajan de nivel; **Espacio** toca ese nivel. En esa
  vista no se puede corregir nada: **l** o **Esc** vuelven a la tablatura completa. Sirve para comparar
  `dd = notes` y `dd = hand` antes de tocarlos. Las notas muertas también salen ahí con una **x**, desde el nivel
  en que entran.
- **Duración de las notas** (desde la 0.9.2): una línea gruesa verde detrás de una nota es su cola (sustain) en el
  juego, hasta donde la mantendrás; una nota sin ella es corta. La línea de estado dice cuánto se mantiene la nota
  del cursor. En la vista de nivel las colas son las de ese nivel (los niveles fáciles mantienen algunas notas
  hasta la siguiente).
- **Enviarlas**: al aplicar puedes mandar, de forma anónima, los compases marcados y tus correcciones junto
  con la tablatura original (nunca el audio). Son ejemplos de dónde se equivoca la detección, para
  mejorarla. Sale solo si `send_results` no es `no`.

Con las secciones a mano, las frases de Riff Repeater y de la dificultad dinámica empiezan donde empieza
cada sección y luego cada 4 compases dentro de ella (lo que antes de la primera sección quede sin nombre va
como "riff").

## Retocar una canción sin volver a analizarla

Tono, púa, velocidad de scroll, arreglo simplificado, dificultad inicial, la versión sin bajo, la guitarra de
acompañamiento, la afinación, la letra y la marca de fiabilidad en el título del juego se pueden cambiar después en unos segundos, sin volver a analizar el audio. Desde la interfaz (**e** sobre la
canción) o desde la línea de comandos:

```
process.bat --regenerate "output\Artista - Título" --tone fuzz --pick yes --scroll 1.6
```

`all` (o `todas`) en vez de las carpetas lo hace con todas las canciones de `output` (las que fallen salen en la
lista y las demás siguen); sin más opciones solo pone al día las canciones viejas, como el nombre de la afinación en el
juego o los grupos con «The», que se ordenan por la palabra siguiente:

```
process.bat --regenerate all
```

Opciones: `--tone` (`auto`, `clean`, `clean_pick`, `overdrive`, `distortion`, `fuzz` o el nombre de un tono
oficial), `--pick yes|no`, `--scroll` (0,5–5), `--simple no|bar|half|beat|eighth`, `--start-difficulty`
(%), `--dd notes|hand` (cómo se gradúan los niveles de dificultad, desde la 0.9.1), `--mutes on|off` (notas muertas,
desde la 0.9.2: solo canciones procesadas con la 0.9.2 o posterior; las notas se quedan en su cuerda y traste),
`--durations on|off` (duración de las notas, desde la 0.9.2: solo canciones procesadas con la 0.9.2 o posterior),
`--no-bass-version yes|no`, `--guitar accompaniment|no` (la guitarra de acompañamiento, ver abajo) y `--bass-notes
own|with_guitar|muscriptor` (de quién son las notas del bajo, ver *Las notas de bajo de MuScriptor*), `--tuning` y `--lyrics own|online|no` (las dos desde la 1.0.4; ver abajo y *Letra*). Lo que no pases se queda como está. Reescribe los XML y el proyecto de DLC Builder y vuelve a compilar
el `.psarc`, que conserva su fecha; el cambio queda apuntado al final de `informe.txt`. `--reliability-mark yes|no` pone o quita la marca
de fiabilidad en el título del juego (ver "El semáforo de fiabilidad"). Si la canción tiene correcciones del visor
sin aplicar, `--regenerate` sin más opciones las aplica.

Las canciones procesadas antes de la 0.5.1 no tienen el análisis guardado (`analisis.json`), así que en
ellas solo se pueden cambiar tono, púa y velocidad.

Las mismas opciones sin `--regenerate` valen para toda una tanda y se saltan esas preguntas:
`process.bat --tone overdrive --pick no --simple bar`. También `--send yes|no`. `--tuning` y `--lyrics` solo valen con
`--regenerate`.

### Varias canciones a la vez

En la pestaña Canciones, **Espacio** marca la canción del cursor y **d** su disco entero (también las que esconde el filtro);
**t** marca las que se ven y **n** ninguna. Con canciones marcadas, **e** abre una sola ventana para todas: todo empieza en
**(no cambiar)**, así que lo que no toques se queda como está en cada una. Se hacen una detrás de otra, y las que ya están así
no se vuelven a crear. Si una falla, las demás siguen; al final, el registro dice cuántas se han hecho y cuáles han fallado, y
esas se quedan marcadas. Si cierras la ventana, para al acabar la que esté haciendo.

### Elegir la afinación a mano

Cuando la afinación detectada no es la de la canción (casi siempre por unas pocas notas graves que no existen), elígela
en la **e** (Retocar) > **Afinación**, o desde la línea de comandos, en unos segundos:

```
process.bat --regenerate "output\Artista - Título" --tuning E
```

Vale `E`, `Eb`, `"Drop D"`, `D`, `"Drop C#"`, `C#`, `"Drop C"`, `C`, `"Drop B"` o `BEAD`; con `auto` vuelve la detectada, con
la tablatura exacta que había.

**Menos notas** (desde la 1.0.5): un bajo que repite deprisa la misma nota se puede unir en notas largas, sin volver a analizar. En
Retocar, *Menos notas* dice cuántas uniría; desde la consola:

```
process.bat --regenerate "output\Artista - Título" --fewer-notes count
process.bat --regenerate "output\Artista - Título" --fewer-notes yes
```

Solo se unen notas seguidas del mismo tono y sin hueco entre ellas; las notas muertas y las que llevan técnica se quedan. Las canciones
procesadas con la 1.0.5 o posterior saben qué notas salen de partir una larga (`split_repeated`) y solo se unen esas; en las anteriores,
y con las notas de MuScriptor, se unen todas las repetidas, así que mira antes la cuenta: puede ser media canción. Está apagado por
defecto, y `no` devuelve exactamente la tablatura de antes, con tus correcciones. El visor enseña las notas como están en el juego.

Si al analizar la canción hubo más de una afinación posible, Retocar enseña además un botón con la **segunda mejor**: púlsalo y
luego **Aplicar**. En casi todas hubo solo una, y entonces sale la lista de siempre.

- Las notas oídas son las mismas: solo cambian de cuerda y traste. Las que quedan por debajo de la cuerda más grave
  suben una octava, y el cambio dice cuántas son; si son muchas, seguramente la afinación detectada era la buena.
- Se conservan tus correcciones del visor. También la guitarra, que se afina otra vez como el bajo.
- Las canciones procesadas desde la 1.0.4 recuerdan las notas que se habían cambiado de octava porque no cabían, y las
  devuelven a su sitio si la afinación nueva llega. En las anteriores, si eliges una más grave, procésalas antes otra vez
  (`--force`).

### Guitarra de acompañamiento (experimental)

Con `guitar_accompaniment = yes` en `config.txt` (o en **Ajustes**; para una tanda, **Qué generar: Bajo + guitarra** y
**Guitarra: Acompañamiento** en la pestaña Tanda, o `--guitar accompaniment`), el
`.psarc` de cada canción lleva además una **guitarra rítmica**: un arreglo Combo, en el camino **Rítmica** del juego,
junto al bajo. Un guitarrista puede tocar contigo, o el modo de dos jugadores puede elegir bajo y guitarra. Para una
canción ya procesada: `--regenerate "output\Artista - Título" --guitar accompaniment`, o **e** (Retocar) en la interfaz.

Es un **acompañamiento, no una transcripción** de la guitarra de la canción:

- El reconocedor de acordes de madmom escucha la mezcla entera y cada pulso se queda con el acorde que ocupa la mayor
  parte de él. Solo conoce acordes mayores y menores: las quintas (power chords), los sus y los riffs salen como
  acordes mayores o menores, y pone acorde en casi todos los pulsos, también donde la guitarra toca un riff de notas
  sueltas.
- Cada acorde lleva una forma de verdad en la afinación de la canción — abierta, cejilla en la 6.ª o en la 5.ª — con sus
  dedos, elegida para que la mano se mueva poco, y una forma de mano por cada tramo del mismo acorde. Un rasgueo hacia
  abajo en cada tiempo. El generador de DLC Builder hace los niveles de dificultad.
- En el banco (arreglos de guitarra oficiales de 17 canciones con acordes, 12-12-2026) la fundamental del acorde acierta
  en el 82 % de los pulsos, pero fundamental y tipo (mayor, menor, quinta…) solo en el 42 %. Dos reglas para distinguir
  quintas de tríadas y acordes de notas sueltas empeoraban el resultado y están apagadas. Por eso se llama
  acompañamiento.
- **Dónde va y dónde falla.** Va bien en canciones de acordes abiertos rasgueados (en el banco: Knockin' on Heaven's
  Door, Losing My Religion, Blitzkrieg Bop, Paint It, Black, Don't Look Back in Anger: el acorde bien en el 80–99 % de
  los pulsos). Falla en las canciones de **quintas** (power chords: Walk This Way, The Trooper, Hypnotize, Everlong,
  Heart Shaped Box: la fundamental bien, el tipo mal) y en las de **riffs** de notas sueltas (Stone, Satch Boogie,
  Knights of Cydonia: acordes donde la guitarra toca un riff). Además el acorde puede cambiar en cada tiempo, y el
  rasgueo es uno hacia abajo por tiempo sea cual sea el ritmo de la canción: por eso puede sonar a acordes al azar que no
  van con el ritmo. Arreglarlo es lo siguiente en la guitarra (roadmap G5).
- En el juego sale como el arreglo Combo del camino Rítmica, y su tono se llama **Acompañamiento (experimental)**
  (desde la 1.0.1; una canción hecha antes lo toma con cualquier `--regenerate`, también `--regenerate
  all`).
- Tarda alrededor de un minuto más por canción (madmom corre una vez y se guarda en `acordes.json`, así que los retoques
  siguientes tardan segundos). El informe tiene una línea GUITARRA DE ACOMPAÑAMIENTO.
- La guitarra se afina como el bajo: sus cuatro cuerdas graves bajan lo mismo que las cuatro del bajo, y el Si y el Mi
  agudo bajan lo mismo que la cuerda de Sol del bajo (también la guitarra de MuScriptor). Los cents (Tuning Pitch) son
  los mismos:

  | Bajo (4 cuerdas) | Guitarra (6 cuerdas) |
  | --- | --- |
  | E A D G (E estándar) | E A D G B E (E estándar) |
  | Eb Ab Db Gb (Eb estándar) | Eb Ab Db Gb Bb Eb (Eb estándar) |
  | D G C F (D estándar) | D G C F A D (D estándar) |
  | C# F# B E (C# estándar) | C# F# B E G# C# (C# estándar) |
  | C F Bb Eb (C estándar) | C F Bb Eb G C (C estándar) |
  | B E A D (BEAD / B estándar) | B E A D F# B (B estándar) |
  | D A D G (Drop D) | D A D G B E (Drop D) |
  | C# G# C# F# (Drop C#) | C# G# C# F# A# D# (Drop C#) |
  | C G C F (Drop C) | C G C F A D (Drop C) |
  | B F# B E (Drop B) | B F# B E G# C# (Drop B) |

- Para pasar el afinador de 6 cuerdas del juego con un bajo, afina antes el bajo para la canción; así los trastes son los
  mismos en todas las afinaciones, porque cada cuerda de la guitarra suena una octava por encima de su cuerda del bajo:

  | Cuerda de la guitarra | Qué tocar en el bajo |
  | --- | --- |
  | 6.ª (la más grave) | la cuerda más grave que usa la canción, traste 12 |
  | 5.ª | la siguiente, traste 12 |
  | 4.ª | la siguiente, traste 12 |
  | 3.ª | la más aguda que usa la canción (Sol; Re en BEAD), traste 12 |
  | 2.ª (Si) | esa misma cuerda aguda, traste 16 |
  | 1.ª (Mi agudo) | esa misma cuerda aguda, traste 21 |

Es experimental, y las opiniones de guitarristas que la prueben son muy bienvenidas: puntúa su guitarra de 1 a 5
después de tocarla (tecla **p** en Canciones, o al acabar cada canción de la tanda; ver "Valorar una canción"), o
cuéntanoslo en las issues de GitHub o en los posts de Reddit y CustomsForge. Cuando una canción la tiene, se queda al retocarla con otras opciones (`--tone`,
`--dd`…) y al volver a procesarla con `--force`; `--guitar no` (o "no" en Retocar) la quita. `--guitar chords` es el
nombre antiguo y sigue valiendo.

### Guitarra de MuScriptor (experimental, roadmap G4)

Con `guitar_accompaniment = muscriptor` (en **Ajustes**, con **Qué generar: Bajo + guitarra** y **Guitarra: MuScriptor** en la pestaña Tanda, con `--guitar
muscriptor` para una tanda o con `--regenerate "output\Artista - Título" --guitar muscriptor`; también con **e**,
Retocar), la guitarra la **transcribe MuScriptor** (Kyutai y Mirelo) en lugar de los acordes de madmom: un modelo que
escucha la mezcla y escribe las notas que oye, con su instrumento. Sus notas de guitarra pasan al arreglo Combo: sus
acordes con formas de verdad en la afinación de la canción (una forma de mano por cada tramo del mismo acorde, un
rasgueo donde MuScriptor oye uno; los acordes que no son mayores, menores ni quintas conservan sus notas) y sus notas
sueltas digitadas en las seis cuerdas por posición de la mano, como el bajo.

- En el banco (arreglos de guitarra oficiales, 21-12-2026) es claramente mejor que el acompañamiento: puntuación de
  guitarra 49 frente a 28 (43 frente a 16 en las canciones de validación), tipo de acorde bien en el 60 % de los pulsos
  de acorde frente al 42 %, y toca notas sueltas (F 0,34) donde el acompañamiento pone acordes. Su punto débil: en 1 de
  cada 4 pulsos de acorde oficial da una nota suelta u otra fundamental (fundamental bien en el 74 % frente al 82 %).
  Sigue siendo la transcripción de un modelo, sin revisar.
- **Funciona mejor en canciones con una sola guitarra.** Con varias a la vez, sus notas se mezclan en un solo arreglo:
  acordes que nadie toca o saltos de una parte a la otra. No escribe bends ni otras técnicas (slides, hammer-ons, palm
  mute…): solo qué nota suena y cuándo.
- **Es lenta**: unos 15 minutos con una canción de 4 minutos en la CPU (se guarda en `muscriptor.json`, así que los
  retoques siguientes tardan segundos). Corre aparte con uv (su propio entorno, que se baja la primera vez; no añade
  nada a la instalación).
- **Licencia**: su código es MIT y sus pesos CC-BY-NC 4.0 (uso no comercial, como los modelos de madmom). Hugging Face
  pide una cuenta (gratis) y aceptar esa licencia, una vez.
- **Configurarla (una vez)**: en la interfaz, **Ajustes > Configurar MuScriptor…** (o el botón de debajo de la opción
  Guitarra de la pestaña Tanda; **Empezar** también la abre si falta). Comprueba cuatro pasos y marca cada uno con ✓ o ✗
  y qué hacer:
  1. **uv** (lo instala auto-cdlc; si falta, vuelve a ejecutar install).
  2. **Sesión de Hugging Face en este PC**: **Crear cuenta** abre la página; **Entrar** abre el inicio de sesión de
     Hugging Face en una ventana aparte. Allí no pegues nada: deja marcado **Log in with your browser**, pulsa Intro,
     abre en el navegador el enlace que sale, entra en tu cuenta y autoriza. Al terminar, la ventana dice «Login
     successful». auto-cdlc no ve tu contraseña ni tu token. **Cambiar de cuenta** cierra antes la sesión: úsalo si la
     sesión guardada dejó de valer o es otra cuenta. (¿Prefieres un token? Crea uno de tipo Read, con cualquier nombre,
     en https://huggingface.co/settings/tokens, baja a **Paste an access token**, pulsa Intro, haz clic derecho una vez
     para pegarlo —no se ve nada, es normal— y pulsa Intro. Pegarlo en el propio menú no sirve.)
  3. **Licencia de los pesos**: **Abrir la licencia** y aceptarla con la misma cuenta.
  4. **Prueba de 10 segundos**: baja el entorno y los pesos de MuScriptor (varios minutos la primera vez) y transcribe
     un fragmento corto. Cuando dice **MuScriptor está listo**, ya está.

  La ventana vuelve a comprobar sola cada pocos segundos mientras haces los pasos, así que solo tienes que seguirlos;
  **Comprobar otra vez** y **Probar otra vez** repiten un paso al momento. Sin la interfaz, la primera canción de
  `process.bat` pide la licencia y la entrada en la consola.
- En el juego su tono se llama **Guitarra MuScriptor (experimental)**. El informe dice cuántos acordes y notas sueltas
  escribió. `--guitar no` la quita; `--guitar accompaniment` vuelve a los acordes de madmom.

### Las notas de bajo de MuScriptor (experimental)

MuScriptor oye todos los instrumentos de la mezcla, así que su bajo puede ocupar el sitio del de auto-cdlc en la
tablatura. En el banco (arreglos de bajo oficiales, 22-12-2026) es claramente mejor: score del bajo 78 frente a 73, y 78
frente a 68 en las canciones de validación, aunque sale peor en más o menos una canción de cada siete y a veces
deja tramos largos sin ninguna nota. Por eso **solo se usa si lo pides**: desde la 1.0.5 todas las canciones llevan el bajo
de auto-cdlc, también las que se hacen con la guitarra de MuScriptor (en la 1.0.3 y la 1.0.4, esas llevaban el de
MuScriptor). Las canciones ya hechas se quedan con el bajo que tienen.

- **En una canción ya procesada**: `--regenerate "output\Artista - Título" --bass-notes muscriptor`, o **e** (Retocar) >
  **Notas del bajo**. Segundos si la canción lleva la guitarra de MuScriptor; si no, MuScriptor se ejecuta una vez (unos 15
  minutos, y tiene que estar configurado: ver arriba). `--regenerate all --bass-notes with_guitar` cambia solo las
  canciones con esa guitarra.
- **En una tanda**: `with_guitar` (solo en las canciones con la guitarra de MuScriptor, sin tiempo extra: es la misma
  pasada) o `muscriptor` (siempre). Se elige con `bass_notes` en `config.txt` (o en **Ajustes**), **Notas del bajo** en la pestaña Tanda, o
  `--bass-notes`.
- **Para volver**: `--bass-notes own` (o Retocar). Las notas de auto-cdlc se guardan en la carpeta de la canción y vuelven
  exactamente como estaban.
- El pulso, los compases, la afinación, el Tuning Pitch, la púa y el tono siguen siendo de auto-cdlc. Si MuScriptor falla o
  casi no oye bajo, la canción se queda con las notas de auto-cdlc y `informe.txt` lo dice (línea **NOTAS DEL BAJO**).
- Las correcciones de notas y compases del visor van con las notas sobre las que se hicieron: al cambiar de bajo se
  guardan, y al volver, vuelven. `with_guitar` no toca las canciones que hayas corregido.
- Las notas muertas y la duración de las notas (`mutes`, `durations`) no valen para las notas de MuScriptor.

### Guitarra de prueba (roadmap G0, para probar)

`--regenerate "output\Artista - Título" --guitar test` pone en su lugar una parte de prueba hecha a mano sobre los
compases de la canción (desde la 0.9.3), para comprobar que los arreglos de guitarra cargan y se tocan en el juego. Cada
4 compases: un acorde de Sol rasgueado en cada tiempo (una sola forma: el juego dibuja la forma una vez y luego la
repite), lo mismo con Do, un arpegio de La menor en corcheas y una línea de pentatónica de La menor en el traste 5.
`--guitar accompaniment` vuelve al acompañamiento y `--guitar no` quita la guitarra.

### La versión sin bajo

Con `no_bass_version = yes` (o `--no-bass-version yes` para una tanda), cada canción trae además un segundo
`.psarc` con la misma tablatura sobre la canción **sin el bajo** (el resto de la mezcla que deja la
separación). En el juego sale como una canción aparte, "Título (sin bajo)", con sus propias puntuaciones,
para que toques la línea de bajo con el grupo y solo te oigas a ti. Tarda un poco más (Wwise convierte un
audio más) y el `.psarc` pesa más o menos como el de la canción.

Para una canción ya procesada, `--regenerate "output\Artista - Título" --no-bass-version yes` (o la **e** de
la interfaz) vuelve a separar su audio (tarda lo mismo que separar una canción nueva) y la crea;
`--no-bass-version no` la quita, junto con el `.psarc` que creó. Si después retocas la canción (tono, púa,
velocidad…), su versión sin bajo se actualiza también.

## Compilar o retocar a mano

- **DLC Builder**: abre el `.rs2dlc` (*Project → Open Project…*) y pulsa *Build*. Sirve si el `.psarc` no
  se generó o si quieres cambiar algo (tono, portada…).
- **Editor on Fire**: crea un proyecto con el `.ogg` e importa el `.svl` (*File → Import → Sonic
  Visualiser*). Después importa el `.gp5` (*File → Import → Guitar Pro*, pista *PART REAL_BASS*,
  aceptando los *time signatures*). Luego sustituye en DLC Builder el XML del arreglo por el que guarde
  EOF.
- **Reempaquetar con auto-cdlc**: después de retocar los XML del arreglo en la carpeta de la canción (o de
  guardar el XML de EOF encima de `..._bass_RS2.xml`), vuelve a crear el `.psarc` sin analizar el audio:

  ```
  process.bat --rebuild "output\Artista - Título"
  ```

  Se pueden pasar varias carpetas o archivos `.rs2dlc`. Usa el mismo Wwise y la misma carpeta `psarc`
  que el proceso normal. La dificultad dinámica solo se genera en los arreglos que tienen un solo nivel;
  si tu XML ya trae sus niveles, se respetan.
