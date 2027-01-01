# Cómo funciona por dentro

[English](../en/how-it-works.md) | **Español**

Todo el proceso está en `auto_cdlc.py`. Las cifras de este documento son las de la versión 0.3.

## 1. Preparación de la tanda

Se compara `input` con `output`: una canción está hecha si su carpeta tiene el `.gp5`. Las pendientes
se agrupan por artista del disco y álbum, sacados de las etiquetas, o de una búsqueda en iTunes si no hay
álbum.

Los registros anteriores dicen qué canciones fallaron y cuánto tarda de media una canción. Las respuestas
de cada disco se guardan en `output/album_settings.json`.

## 2. Separación del bajo

Modelo MDX-Net **kuielab_b_bass**, que se ejecuta con
[audio-separator](https://github.com/nomadkaraoke/python-audio-separator) (ONNX en CPU). Con
`separation_model = auto` (por defecto desde la 0.8.7), después de transcribir con MDX se separa y transcribe
también con Demucs (`hdemucs_mmi`) y cada canción se queda con uno: Demucs, salvo que tenga menos del 5 % de
tono fiable o 1,45 veces las notas de MDX o más; Demucs siempre que MDX tenga menos del 7 %. La vía rápida
(`mdx`, o `rapida` en la pregunta de `process.bat`) se queda solo con MDX. Si lo separado
queda 35 dB o más por debajo de la mezcla, antes se separa cada canal por su lado (las mezclas estéreo antiguas llevan el bajo a un solo lado) y se queda el bajo más fuerte; si tampoco sale, la canción no tiene bajo y se salta. Con `no_bass_version = yes`
se guarda el resto de la mezcla (el stem "No Bass" de MDX, o la suma de los demás stems de Demucs), con el
mismo silencio inicial que el audio del juego, para la versión sin bajo: un segundo proyecto con los mismos
arreglos y su propio título y clave DLC.

Cuánto tarda cada fase (desde la 0.9.2; roadmap A5) está en el informe (línea TIEMPO POR FASE) y en
`diagnostico.json` (`fases_s`): separación MDX, separación Demucs, el pulso (va a la vez que la separación MDX,
así que al total solo suma la espera), la transcripción (la de MDX y, con `auto`, la de Demucs) y el resto
(decodificar, cuantizar, archivos, `.psarc`). El banco las resume en sus 20 canciones (`banco.py times`).

## 3. Pulso, tiempo 1 y compás

- **Pulsos**: red recurrente de [madmom](https://github.com/CPJKU/madmom) + modelo DBN, con tempo entre
  60 y 180 BPM. En `vendor/` va una versión de madmom 100 % Python, verificada contra la original, para
  no tener que compilar nada en Windows.
- **Tiempo 1**: [Beat This!](https://github.com/CPJKU/beat_this) (CPJKU). Se usa siempre que cuente el
  mismo pulso que madmom, o la mitad.
  - En canciones ternarias, Beat This! cuenta corcheas y su tiempo 1 también vale.
  - Si no hay ninguna de estas coincidencias, se usa la red de compases de madmom.
  - Si madmom salta de tempo (más del 3 % de pulsos fuera de sitio), se usan los pulsos de Beat This!.
- **Reparación**: los huecos de 2–4 pulsos se rellenan y los pulsos dobles se quitan.
- **Compás**: un Viterbi compás a compás con compás de base 4/4 o 3/4. Se queda el de mayor
  verosimilitud y admite compases sueltos de 2 a 6 tiempos con probabilidad baja. Los últimos compases
  se fuerzan al compás de base, porque en los finales los pulsos son poco fiables.

## 4. Notas

- **Ataques**: `librosa`. Para el ritmo se usa el pico del ataque menos el retroceso típico de la canción,
  no el inicio "retrocedido", que a veces cae muy atrás.
- **Altura**: primero pYIN, y en las dudas una CQT con suma de armónicos. Después
  [CREPE](https://github.com/maxrmorrison/torchcrepe) (modelo *tiny*):
  - el audio se le pasa una octava más alto, porque CREPE falla en los graves del bajo;
  - cuando CREPE y pYIN discrepan uno o dos semitonos, gana la nota que pertenece a la escala de la
    propia canción (así se respetan los modos).
- **Notas repetidas**: la cuerda sigue sonando, así que dos golpes seguidos a la misma nota parecen uno.
  Las parten dos cosas: la red de ataques de madmom (RNN), que oye cuando se vuelve a pulsar una cuerda que
  aún suena, y las subidas rápidas de energía por debajo de 400 Hz que vienen tras una caída y están cerca
  del pico de la nota. La red solo parte notas que librosa ya ha encontrado, así que no añade notas en los
  silencios. La red se usa con `onset_detector = mixed` (o `neural`, solo la red para todos los ataques);
  `auto`, el valor por defecto, sigue siendo solo `librosa` hasta que el banco demuestre que la red es mejor
  en canciones reales.

## 5. Cuantización, afinación y digitación

- **Cuantización**: a semicorcheas. El desfase entre ataque y pulso se busca puntuando la alineación con
  semicorcheas, corcheas y negras, en una ventana física acotada.
- **Afinación**: se elige la que da cabida a las notas graves repetidas (E estándar hasta BEAD, incluidas
  las Drop). Entre las candidatas gana la de digitación más barata (cada afinación lleva una pequeña
  penalización previa, y las notas que hay que mover de octava para que quepan cuentan en contra). BEAD se usa
  cuando la nota más grave es Si (ninguna otra llega); con `five_string = yes` es la única candidata siempre
  que la canción baja de Mi. Como pYIN apenas oye las notas más graves (Do# grave son 35 Hz), si las notas
  finales tienen muchas (al menos un 3 %) por debajo de la nota grave repetida, compiten también las
  afinaciones que llegan a ellas. Después se puede cambiar a mano (`--tuning`): las mismas notas se vuelven a digitar en
  las cuerdas nuevas.
- **Digitación**: programación dinámica sobre cuerda y traste que minimiza los saltos de mano.
  Después se calculan las posiciones de mano (anclas). Desde la 0.9.1, con `fingering = hand`, un ancla cuyas
  notas necesitan el meñique un traste más allá de la mano mide 5 trastes en vez de 4, así el juego enseña un
  estiramiento y no un salto.

- **Notas muertas** (`mutes = on`, desde la 0.9.2, apagadas por defecto; roadmap B3): una nota se escribe como
  nota muerta (una x, `mute` en el XML y nota muerta en el `.gp5`) cuando, en el bajo separado, tiene un ataque
  claro (el volumen sube al menos 9 dB sobre los 50 ms anteriores), ni pYIN ni CREPE se fían de un tono en sus
  primeras tramas y su energía cae enseguida (15 dB en los 80 ms siguientes al pico, antes de la nota
  siguiente). Los golpes que coinciden a menos de 15 ms con un ataque grave (por debajo de 300 Hz: bombo,
  cuerpo de la caja) del resto de la mezcla son batería que se ha colado en el bajo y se descartan, salvo que
  vayan a contratiempo y ese golpe de batería sea flojo (notas fantasma del funk), o que el bajo suene ahí
  claramente más fuerte que el resto. La nota muerta se digita donde ya está la mano (la cuerda y el traste de la
  nota pulsada más cercana). En la dificultad dinámica una nota muerta nunca representa a su compás, medio compás
  o tiempo: solo entra desde el paso de corcheas, y nunca en Alt. Bass. Cada canción guarda sus candidatas y sus
  medidas en `muertas.json` (unos KB), para que el banco (`banco.py mutes`) pruebe otros umbrales y
  `--regenerate --mutes on|off` las cambie sin el audio. Medido en el banco (08-12-2026): 1 bien de 22 marcadas (5 %), y ningún otro umbral
  se acerca, así que se queda apagada: en stems reales, las notas cortas sin un tono claro se parecen demasiado a las muertas.
- **Duración de las notas** (`durations`, desde la 0.9.2, apagada por defecto; roadmap B14): el final de cada nota
  sale de la transcripción (el ataque siguiente, salvo que la energía caiga 30 dB antes) y en Rocksmith lleva
  sustain (la cola que hay que mantener) si dura un tiempo o más. Con `durations = on` cada nota acaba donde la
  energía del bajo separado cae 20 dB por debajo del pico de la propia nota, o 45 dB por debajo del bajo fuerte de
  la canción (lo que llegue antes; nunca más tarde que antes), las notas de menos de un tiempo van sin cola y el
  alargado de los niveles fáciles (una nota que se mantiene hasta la siguiente, como mucho medio compás) ya no llega
  a la versión completa de una frase (con `off` llegaba en las frases con pocos niveles). Cada canción guarda dónde
  cae la energía de sus notas en `duraciones.json` (unos KB), para que el banco (`banco.py durations`) pruebe otros
  umbrales y `--regenerate --durations on|off` lo cambie sin el audio. Solo cambia el arreglo principal (no Alt. Bass
  ni el `.gp5`). Medido en el banco (09-12-2026): con la separación por defecto, las notas largas oficiales acaban a
  0,33 tiempos (mediana; tendemos a acabar antes y el 37 % se queda sin cola), las cortas oficiales llevan cola en
  el 9 % de los casos, y cortar por la energía casi no cambia nada (0,29 → 0,29 tiempos, 19 % → 18 %), así que se
  queda apagada: en los stems reales el bajo suena hasta la nota siguiente, y que una nota lleve cola es decisión
  del transcriptor, no de dónde se apaga el sonido. Las notas largas sin cola probablemente son notas largas que la
  transcripción parte en dos.

## 6. Dificultad dinámica

Cada nota recibe un nivel rítmico: 0 si es la primera del compás, 1 si es la de medio compás, 2 la del
tiempo, 3 la de la corchea y 4 el resto.

Las frases son de 4 compases (8 si la canción es muy larga). El corte de las frases se desplaza de 0 a 3
compases para encontrar más repeticiones. Con `sections = named` (ver abajo) las frases empiezan donde empieza
cada sección y luego cada 4 compases dentro de ella.

Para cada frase se generan versiones de más fácil a completa. Cada paso rítmico entra primero en los
compases impares y luego en todos, como en el DDC de la comunidad, hasta 10 niveles.

### Niveles por la mano (`dd = hand`, por defecto desde la 0.9.1)

Con `dd = notes` (por defecto hasta la 0.9.0) los niveles solo siguen el pulso. Con `hand` (desde la 0.9.1, roadmap B11b) la
nota del primer tiempo de cada compás se queda igual, pero desde el paso de medio compás las notas nuevas de
cada paso entran compás a compás solo mientras el compás siga siendo fácil para la mano: pocas notas por
segundo, pocos cambios de posición por segundo (las dos cosas, una parte de los umbrales del índice de
jugabilidad que crece en cada paso) y ninguna nota demasiado pegada a otra. Si no, la nota que más cuesta espera
al paso siguiente: primero la que llega demasiado rápido y luego la que más trabajo de mano ahorra al quitarla
(mover la mano, más trastes, cambiar de cuerda, con el modelo de mano de la digitación sobre las notas del
propio nivel), y a igualdad, la que cae lejos del tiempo fuerte. Así los niveles fáciles se quedan con los
tiempos fuertes y la mano quieta, y los saltos y las notas rápidas llegan después. Está hecho sobre eventos con
su posición de mano y sus cuerdas para que valga para acordes (un rasgueo por compás en los niveles más
fáciles de un arreglo de guitarra). En el banco (`banco.py dd`) se parece algo más a los arreglos
oficiales que `notes` (81,0 frente a 80,2; 11 canciones más cerca y 1 más lejos), midiendo cuánto se abre la mano en
cada nivel; contando cambios de ancla perdía, porque los arreglos oficiales ponen anclas mucho más a menudo.

### Niveles por el riff (`dd = riff`, en pruebas)

Cada nota recibe una puntuación: sobre todo, cuántos de los compases vecinos tienen una nota en el mismo sitio del
compás (el ritmo que repite el riff, también fuera de tiempo), y además el pulso, lo que dura la nota, si cambia de
tono y si llega tras un silencio. Cada nivel de una frase coge sus notas de más puntuación siguiendo una curva de
densidad (más o menos el 20, el 40 y el 70 % de las notas a un cuarto, la mitad y tres cuartos de los niveles,
como en los arreglos oficiales), y el primer nivel conserva la mejor nota de cada compás. Queda apagado hasta que
lo diga el banco.

Las frases repetidas se reconocen con una semicorchea de margen y comparten nombre, así Rocksmith suma su
progreso. Cada repetición lleva sus *heroLevels* (fácil, medio y difícil), sin los que el juego daría el
100 % desde el principio.

### Secciones con nombre (`sections = named`)

Rocksmith enseña el nombre de la sección en Riff Repeater y en Learn a Song. Con `fixed` (por defecto) todas
se llaman "riff", una cada 8 compases. Con `named`:

1. Por compás se miden la armonía (croma de cada cuarto del compás), el timbre (MFCC) y el volumen de la
   mezcla, y se compara cada compás con todos los demás, también a lo largo de 4 compases seguidos (un
   pasaje que se repite se ve como una diagonal).
2. Los límites salen donde la canción cambia de golpe (novedad de Foote) y donde la letra pasa de líneas
   nuevas a líneas que se repiten. Cada sección dura al menos 4 compases y, si puede, un múltiplo de 4.
3. Las secciones que suenan igual a lo largo de sus compases son la misma parte. Si una es más larga que otra
   de su parte y lo que le sobra suena como lo que va detrás de la otra (un preestribillo pegado a su
   estribillo), se parte ahí.
4. Nombres, solo de la lista que reconoce el juego: con letra, una sección cantada cuyas líneas vuelven a
   cantarse es el estribillo y las demás son estrofas. Solo una parte puede ser el estribillo, la que más
   vuelve (al menos dos veces), porque en rock las estrofas también repiten líneas (una corta que va siempre justo antes del estribillo,
   preestribillo; una que aparece una sola vez después de un estribillo, puente). Sin voz: intro antes de la
   primera voz, final después de la última, solo si es larga y única, riff si no. Sin letra en LRCLIB solo
   intro, riff y final.

La vista previa empieza 2 s antes del primer estribillo (lo que dura el fundido de entrada); sin estribillo,
en los 28 s con más energía, como antes.

## 7. Tono, letra y arreglo simplificado

- **Tono**: base de tonos oficiales de DLC Builder ([iminashi/tones](https://github.com/iminashi/tones)).
  Se busca primero la canción, luego el artista y si no, uno de los tonos de referencia.
- **Letra**: tu archivo `.lrc` si lo hay; si no, [LRCLIB](https://lrclib.net), solo con la misma duración (±2 s). Las palabras se reparten
  dentro de cada línea y los caracteres que no tiene la fuente de Rocksmith se sustituyen por otros
  parecidos.
- **Arreglo simplificado**: las notas hasta el nivel rítmico elegido, mantenidas hasta la siguiente, y
  con su propia dificultad dinámica. Va marcado como arreglo alternativo.

## 8. Fiabilidad, jugabilidad y mapa de compases

- **Fiabilidad** de la canción entera (alta, media o baja) por los avisos del diagnóstico: pulso
  inestable, tiempo 1 dudoso, 5 o más compases irregulares, notas que no encajan en la rejilla, tono apenas
  medible. Ninguno: alta; uno: media; dos o más: baja. La interfaz la enseña como un semáforo (`■■■`, `■■□`,
  `■□□`, leído de `diagnostico.json` → `fiabilidad`) y, con `reliability_mark`, el título del juego lleva `[?]` o
  `[??]` al final: solo cambia el `Title.Value` del proyecto; su `SortValue` (el orden del juego y el nombre del
  `.psarc`), la clave DLC y los arreglos no cambian. `analisis.json` → `marca_fiabilidad` guarda lo elegido para
  la canción en las regeneraciones siguientes.
- **Mapa de compases** (`compases_dudosos` en `diagnostico.json`): los mismos avisos, compás a compás. Pulso
  dudoso: un intervalo entre beats que se aparta más de un 20 % del de alrededor, beats añadidos para
  rellenar un hueco, o notas donde no se detectó ningún beat. Tiempo 1 dudoso: la activación de tiempo 1
  de otro tiempo del compás es mayor (no se mira si los compases se corrieron por el bajo). Notas fuera de la
  rejilla: al menos 3 notas y el 60 % a más de 0,35 semicorcheas de ella. Tono poco claro: la mitad de las
  notas (al menos 2) sin tono de pYIN ni tono seguro de CREPE (su tono sale del respaldo CQT).
- **Jugabilidad** (`jugabilidad`): notas por segundo y cambios de ancla (posición de la mano) por segundo
  en cada frase del arreglo, y qué parte de las notas salió de partir notas repetidas. Una frase es
  exigente desde 6 notas/s o 1 cambio/s; si lo es una cuarta parte de las frases, el informe sugiere el
  arreglo simplificado.

## 9. Proyecto y compilación

Se escribe:

- el XML de cada arreglo en formato Rocksmith;
- el proyecto `.rs2dlc` de DLC Builder, sobre el que se repiten las comprobaciones de DLC Builder.

Lo compila **cdlc-pack** (`tools/cdlc-pack/codigo`), una pequeña aplicación de consola hecha con
las librerías de DLC Builder, [Rocksmith2014.NET](https://github.com/iminashi/Rocksmith2014.NET) de
iminashi (licencia MIT):

1. convierte el audio con Wwise;
2. empaqueta el `.psarc` con los mismos ajustes que el *Build Release* de DLC Builder;
3. reabre el paquete para verificar lo que ha quedado dentro (niveles, frases, notas, letra).

### Guitarra de acompañamiento (`guitar_accompaniment`, experimental, roadmap G1 y C1)

Con `guitar_accompaniment = yes` (o `--guitar accompaniment`, en una tanda o con `--regenerate`) va un arreglo de
guitarra Combo (camino Rítmica) en el mismo `.psarc`, montado sobre los pulsos, compases y frases del XML del bajo.
Desde el 13-12-2026 (roadmap C1) se presenta como **acompañamiento**, no como transcripción de la guitarra de la
canción, porque en el banco acierta la fundamental del acorde en el 82 % de los pulsos pero fundamental y tipo solo en
el 42 %:

1. El reconocedor de acordes de madmom (rasgos CNN y un CRF; mayor, menor o sin acorde) sobre la mezcla de la canción,
   una vez por canción (`acordes.json`); cada pulso se queda con el acorde que ocupa la mayor parte de él.
Los pasos 2 y 3 están en el código pero **apagados** desde la medida del banco del 12-12-2026 (los dos empeoraban los
acordes; ver el roadmap, G1):

2. **Quinta o tríada.** La saturación de la mezcla se mide como la del tono del bajo (`rasgos_saturacion`: agudos frente
   a graves en toda la mezcla). Si está saturada, cada tramo del mismo acorde cuya tercera es débil en el croma del
   registro de la guitarra (Do3–Do7) pasa a quinta.
3. **Acorde o notas sueltas.** En cada pulso, cuánto de ese croma cae en las notas del acorde y cuánto cambia dentro
   del pulso, cada cosa como la mediana del compás: poco ajuste o mucho cambio es notas sueltas, y el pulso se deja
   vacío (las notas sueltas llegan con G2).
4. **Formas.** Para cada acorde, las formas que lo hacen sonar en la afinación de la canción (formas abiertas, cejillas
   con forma de Mi y de La, quintas en la 6.ª o en la 5.ª; comprobadas leyendo las notas que suenan), con sus dedos;
   un Viterbi sobre los tramos de acordes las elige para que la mano quede abajo y se mueva poco. Una forma de mano y
   un ancla por tramo, un rasgueo hacia abajo en cada pulso. El generador de DLC Builder hace los niveles.

Los umbrales y lo que deja activada cada regla se escribieron antes de mirar el banco (`G1_PARAMS`); `banco.py
chordrules` los mide frente a los arreglos de guitarra oficiales y dice además si cada medida separa lo que tiene que
separar (un diagnóstico que no decide nada).

## Banco de pruebas

En `desarrollo/pruebas/` (en el repositorio, no en el paquete de descarga) hay un generador de canciones sintéticas con la solución conocida y un evaluador. El
generador hace bajo, batería y acompañamiento, con compases irregulares, síncopas, notas repetidas y
compases de 3/4. El evaluador mide, frente a esa solución:

- F1 de ataques;
- notas repetidas recuperadas;
- notas con la altura correcta;
- F1 de pulsos y de tiempos 1.

```
uv run python desarrollo/pruebas/sintetico.py CARPETA        # genera los casos
uv run python desarrollo/pruebas/evaluar.py CARPETA todo      # los evalúa
uv run python desarrollo/pruebas/muertas.py all CARPETA      # notas muertas (B3): casos de rock, funk y reggae
uv run python desarrollo/pruebas/duraciones.py all CARPETA   # duración de las notas (B14): largas, staccato y cortadas
uv run python desarrollo/pruebas/acordes.py all CARPETA      # acordes de guitarra (G1): rasgueos, quintas, sus y notas sueltas
```

Desde la 0.7 está además el **banco de evaluación** de `desarrollo/banco/` (roadmap B1, va en la descarga):
saca del `songs.psarc` del juego 20 canciones que trae Rocksmith 2014, con su arreglo de bajo oficial y su
audio, las procesa y puntúa el resultado contra el arreglo oficial (notas, cuerda y traste, técnicas,
compases), con un número por canción y un total. Todo se queda en tu ordenador. También mide la digitación con
el conjunto IDMT-SMT-Bass-Single-Track. Mira `desarrollo/banco/README.md`. Desde el 11-12-2026 saca también los
arreglos de guitarra oficiales (lead, rhythm, combo) y puntúa una transcripción de guitarra frente a ellos: acordes
por pulso (fundamental y tipo, con y sin la inversión) y notas sueltas (`banco.py guitar`), con el reconocedor de
acordes de madmom como línea base antes de la transcripción de guitarra (`banco.py chords`);
`desarrollo/pruebas/acordes.py` es su caso sintético.
