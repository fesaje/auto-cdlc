# Historial de cambios

[English](CHANGELOG.md) | **Español**

Hasta la 0.2.9.1 el proyecto se llamaba **cdlc-bajo** y sus versiones iban numeradas como 1.x y 2.x
(la 2.9.1 es la 0.2.9.1). El historial de git guarda el código de las versiones 0.1.0, 0.1.1, 0.1.1.1,
0.1.3.1, 0.2.3, 0.2.3.2, 0.2.4, 0.2.5, 0.2.5.1, 0.2.5.2, 0.2.7, 0.2.8.1, 0.2.9 y 0.2.9.1. Las de antes de la
0.2.9.1 solo tienen los archivos de texto: código, configuración, LEEME e instaladores.

- **Sin publicar** (roadmap D1, R1, S1 y Q1 a Q34, del 29-12-2026 al 1-1-2027).
  - El bajo de MuScriptor pasa a ser **solo una opción**: `bass_notes = auto` significa ahora `own` (las notas de auto-cdlc),
    también en las canciones con la guitarra de MuScriptor, que en la 1.0.3 y la 1.0.4 llevaban su bajo. En el banco puntúa
    mejor de media, pero puede dejar tramos largos sin ninguna nota. Para tenerlo como antes, `bass_notes = with_guitar`
    (`config.txt` o Ajustes). Las canciones ya hechas no cambian.
  - **Visor: ir a un tiempo** (hoja de ruta Q3). **t** y el tiempo como sale en el juego (`2:14`), y el cursor va al compás más
    cercano. El silencio del principio ya está contado. La línea de arriba dice el tiempo del compás del cursor.
  - El autor de los `.psarc` es ahora `auto-cdlc` (era el nombre antiguo del programa), también en las canciones ya hechas, al
    regenerarlas (hoja de ruta Q7). Y un `.psarc` **regenerado conserva su fecha**, así que retocar canciones no descoloca una
    carpeta ordenada por fecha. Las nuevas, y las que se vuelven a procesar, llevan la suya.
  - **Retocar varias canciones a la vez** (hoja de ruta Q2). En Canciones, **Espacio** marca una canción y **d** su disco entero;
    con canciones marcadas, **e** aplica los mismos cambios a todas. Lo que no toques se queda como está en cada una, si una
    falla las demás siguen, y al final hay un resumen.
  - **La segunda mejor afinación, a un clic** (hoja de ruta Q8): si hubo más de una posible, Retocar enseña un botón con la que
    quedó segunda, para las canciones en las que la primera no es la buena.
  - **Menos notas** (Q6), en Retocar, en el retoque de varias y como `--regenerate --fewer-notes yes|no|count`: une las notas seguidas del
    mismo tono sin hueco entre ellas. Dice antes cuántas uniría, está apagado por defecto y al quitarlo vuelve exactamente la tablatura de
    antes. Las canciones nuevas guardan qué notas salen de partir una larga, y solo se unen esas.
  - **Del mp3 al juego** (Q5): con `psarc_folder` vacío, si al acabar una tanda se encuentra la carpeta dlc de Rocksmith, la interfaz ofrece
    usarla y copiar las canciones que le falten. Siempre pregunta, comprueba el tamaño de cada copia y nunca sobrescribe, mueve ni borra
    nada. `--find-rocksmith` también ofrece la copia.
  - Banco (solo desarrollo): `muscriptor --stage d1` mide otro transcriptor, Dettato 2.0.1, en la guitarra de seis canciones de
    desarrollo, con las puertas escritas antes de los datos. Solo, saca como mucho 53,3 frente a los 58,5 de MuScriptor, y su
    acuerdo no distingue bastante bien las notas buenas de las malas (AUC 0,68, con la puerta en 0,80). Cerrado. No cambia nada
    en el programa.
  - Banco (solo desarrollo): `muscriptor --stage r1` mide el modelo de guitarra de Riley (hf_midi_transcription) igual que Dettato.
    Solo, saca 37,8 frente a los 58,5 de MuScriptor, y como segunda opinión llega a un AUC de 0,65, con la puerta en 0,80.
    Cerrado. No cambia nada en el programa.
  - Banco (solo desarrollo): `muscriptor --stage s1` mide una guitarra con solo las notas en que coinciden MuScriptor y Riley, en las
    otras 14 canciones de desarrollo. Aciertan 66 de cada 100 notas escritas, en lugar de 48, pero los acordes caen a la mitad
    (`ch_f` de 0,50 a 0,24) y el 29 % de las notas oficiales se queda en un hueco. No pasa. No cambia nada en el programa.
  - Banco (solo desarrollo): `muscriptor --stage q1` mide el bajo de MuScriptor con nuestras notas donde calla 4 s o más, con la puerta
    escrita antes de los datos. Pasa en las canciones de desarrollo (+0,9 puntos), pero validación no lo confirma: solo 30 de cada 100
    notas puestas ahí son buenas, con la puerta en 50. Cerrado. No cambia nada en el programa.
  - Banco (solo desarrollo): `learn --stage q9` compara la púa que detecta el programa con la de los arreglos oficiales. No distingue la púa
    de los dedos (AUC 0,44, con la puerta en 0,80; acierta en 23 de 45 canciones). No cambia nada en el programa.
  - Banco (solo desarrollo): `learn --stage q31` aprende de los arreglos oficiales cuáles de nuestras notas de bajo son buenas. **Pasa**: quitando las
    dudosas, la nota del bajo sube 2,8 puntos en las 45 canciones que deciden y en las 71 que confirman, con artistas que no ha visto al
    aprender. Se van tres de cada diez notas, entre ellas algunas repetidas buenas. Todavía no cambia nada en el programa.
  - Banco (solo desarrollo): `learn --stage q32`, `q33` y `q34` aprenden de los mismos arreglos los costes de la mano, la afinación y la púa. Ninguna
    pasa: cuerda y traste +0,029 (puerta 0,03), 3 afinaciones arregladas pero 1 estropeada (puerta: ninguna), AUC de la púa 0,27 (puerta 0,80).
    Cerradas.
  - Banco (solo desarrollo): `muscriptor --stage q15` pregunta a FiloBass, sobre el stem de bajo, por nuestras notas. No pasa, por poco (AUC 0,789,
    puerta 0,80): cerrado. MuScriptor mediano (Q17) no se ha medido: antes hay que aceptar su licencia.
  - Banco (solo desarrollo): `muscriptor --stage q16` deja que Guitab elija la cuerda y el traste de las notas de guitarra de MuScriptor. No pasa: 66,0 %
    en su sitio contra el 68,9 % de la digitación del programa (puerta 72 %). Cerrado.

- **1.0.4** (roadmap K0, K1, G2, J4, J7, L2 a L4, M0 a M5, N1 a N5, P1 a P3, B2 y G2, 23 a 28-12-2026; L1, 01-01-2027).
  - **Elegir la afinación a mano** cuando la detectada no es la buena: la **e** (Retocar) > Afinación, o `--regenerate …
    --tuning E` (`Eb`, `"Drop D"`, `D`…). Tarda segundos: las mismas notas pasan a otras cuerdas y trastes, y las que no caben
    suben una octava. `auto` devuelve exactamente la tablatura que había. Se conservan las correcciones del visor.
  - **Tu propia letra**: un archivo `.lrc` sincronizado junto a la canción, con el mismo nombre, se usa en lugar de la de
    LRCLIB, también sin internet. En las canciones ya procesadas, la **e** (Retocar) > Letra o `--regenerate … --lyrics
    own|online|no`.
  - Corregido: el juego ponía en la T los grupos con «The». Ahora The Waterboys sale en la W. Las canciones ya hechas lo toman
    con cualquier `--regenerate` (`--regenerate all` las hace todas); su `.psarc` conserva el nombre y no se repite ninguna.
  - Si falta Wwise, la interfaz lo avisa al pulsar Empezar y deja cancelar o seguir sin `.psarc`; en la consola sale otra vez
    justo antes de «¿Empezar?». Antes solo salía al abrir el programa y había quien analizaba canciones que no podía jugar.
  - Corregido: un WAV renombrado a `.mp3` con una etiqueta ID3 delante no se podía abrir ("invalid start code ID3 in RIFF
    header"). Ahora se salta la etiqueta y se leen de ella el artista y el título.
  - Opción nueva `long_lead_in` (`config.txt`, Ajustes y `--long-lead-in`; `yes` por defecto): si la primera nota del bajo
    cae antes del segundo 8, se añade silencio para que caiga en el 10. Las notas siguen a tiempo con la música. Solo en
    las canciones que se procesen desde entonces. Con `no` empiezan tan pronto como antes.
  - Guitarra de MuScriptor: opción nueva `guitar_join_anchors` (`config.txt` y Ajustes; experimental, `yes` por defecto).
    Con `yes` la mano se queda donde está mientras los trastes que se tocan caben en cuatro, en lugar de moverse casi con
    cada acorde. En el banco hay un 62 % menos de cambios de mano (52 % en las canciones de validación) con las mismas
    notas, acordes y score. Las canciones que ya llevan esa guitarra la toman al regenerarlas. Si tocas la
    guitarra, dinos si se toca mejor; con `no` queda como antes.
  - Corregido: la misma canción podía salir con alguna nota distinta según lo que se hubiera procesado antes (el ruido
    aleatorio que añade CREPE no tenía semilla propia). Ahora da siempre las mismas notas.
  - Corregido: donde el bajo está en silencio (sobre todo en canciones que empiezan en silencio) podía haber una nota
    larga que nadie toca. El detector oía un ataque en el ruido mínimo que deja la separación, y el silencio hasta la
    siguiente nota real pasaba por una nota. En el banco, 124 notas menos en 67 canciones, 11 de ellas a la vez que una
    oficial; el score queda igual. Solo en las canciones que se procesen desde entonces.
  - Banco (solo desarrollo): `run --songs` mide solo algunas canciones. También se midió volver a procesar con los stems
    guardados, sin separar: la mitad de tiempo, pero no las mismas notas (F de 0,93 a 0,98, con la puerta en 0,99), así
    que no está en el programa.
  - Banco (solo desarrollo): `muscriptor --stage l4` (`muscriptor_l4.bat`, unos 10 minutos; MuScriptor no se vuelve a
    ejecutar) comprueba si Basic Pitch, o el volumen de la pista de guitarra, distingue las notas de guitarra buenas de
    MuScriptor de las malas, con la puerta escrita antes de los datos. Medido: no (0,66 y 0,53 en desarrollo, 0,70 y 0,50
    en validación, con la puerta en 0,80), cerrado. No cambia nada en el programa.
  - Banco (solo desarrollo): `muscriptor --stage m0`, `m2` y `m5` (`muscriptor_m.bat`, unos minutos, con las cachés) miden
    la guitarra de MuScriptor tal como la escribe el programa: el 63 % de las notas oficiales que tiene están en la misma
    cuerda y traste (38 % en las canciones de validación), y el 13 % de las notas buenas oídas se pierde al escribir (19 %).
    Probado con la puerta escrita antes de los datos, y no pasa nada: elegir la forma del acorde según las notas oídas, notas
    largas según la duración de MuScriptor, bajar solo la sexta cuerda, y reconocer el palm mute por el sonido de la pista de
    guitarra. Tampoco pasa decirle a MuScriptor qué instrumentos hay, ni darle solo la pista de guitarra (seis canciones).
    No cambia nada en el programa.
  - Banco (solo desarrollo): `muscriptor --stage n1` y `n3` (`muscriptor_n.bat`, alrededor de un minuto, con las cachés) dicen
    en qué falla esa guitarra. Las notas en otra cuerda o traste están sobre todo en los acordes, que la oficial toca más
    arriba en el mástil, y en canciones con otra afinación. Ningún paso quita más notas buenas que falsas en los dos grupos. Tocar
    con cejilla los acordes mayores y menores de una guitarra eléctrica sube los sitios acertados del 63 al 70 %, por debajo
    de su puerta del 72 %. No cambia nada en el programa.
  - Banco (solo desarrollo): `muscriptor --stage n5` dice por qué la afinación no es la oficial en 16 de las 66 canciones: la
    del bajo también está mal, la mitad de las veces porque no se aprovechan sus notas más graves. Con la afinación buena, las
    notas en su sitio pasarían del 38 al 50 % en las canciones de validación. No cambia nada en el programa.
  - Banco (solo desarrollo): `muscriptor --stage j4` (`muscriptor_j4.bat`, un par de minutos, con las cachés) mide esa
    opción, con la puerta escrita antes de los datos. Pasa en desarrollo y en validación.
  - Documentación: la guía de uso y las preguntas frecuentes avisan de que la guitarra de MuScriptor funciona mejor en
    canciones con una sola guitarra (varias a la vez se mezclan en un solo arreglo) y de que no escribe bends ni otras
    técnicas.
  - Banco (solo desarrollo): `muscriptor --stage k1` (`muscriptor_k1.bat`; MuScriptor no se vuelve a ejecutar) parte la
    pista de guitarra en Lead y Rhythm con Listra92, un separador abierto, en CPU, y comprueba en qué pista suena cada nota
    de guitarra. También mira si los acordes que no caben en una mano son los que mezclan las dos guitarras. Puertas
    escritas antes de los datos. Listra92 se baja de la página de su autor y se comprueba; no va en las descargas.
    Medido: no las distingue (0,64 en desarrollo y 0,72 en validación, con la puerta en 0,80) y esos acordes tampoco;
    cerrado. No cambia nada en el programa.
  - Banco (solo desarrollo): `muscriptor --stage j6b` (`muscriptor_j6b.bat`, minutos; MuScriptor no se vuelve a ejecutar)
    comprueba si el sitio de una nota de guitarra en el estéreo, o su registro entre las demás notas de guitarra, distingue
    las de Lead de las de Rhythm, con el criterio escrito antes de los datos. Medido: nada separa en desarrollo, cerrado. No
    cambia nada en el programa.
  - Banco (solo desarrollo): `tuning` dice cuántas veces la afinación del bajo no es la oficial y dónde se pierde la buena, ahora
    también con 49 canciones del `rs1compatibilitydisc_p.psarc` del juego. Está mal en 28 de 116 canciones, por motivos distintos:
    ninguno explica la mitad de los fallos, así que no se prueba ningún arreglo. No cambia nada en el programa.
  - Banco (solo desarrollo): `muscriptor --stage b2`, `g1` y `g2` (alrededor de un minuto cada una, con las cachés), con las
    puertas escritas antes de los datos. Que el bajo de MuScriptor elija también la afinación arregla 1 de las 3 que están mal en
    las canciones de desarrollo, con la puerta en 2. Una guitarra sencilla, solo con los acordes en los tiempos fuertes, acierta
    lo mismo que la que hay (47 de cada 100 notas, con la puerta en 60). Ninguna pasa. No cambia nada en el programa.
  - El README dice ahora qué formatos de audio acepta: `.mp3`, `.flac`, `.wav`, `.ogg`, `.opus`, `.m4a`, `.aac` y `.wma`.
    No cambia nada en el programa.

- **1.0.3** (roadmap J5b y J5c, 22-12-2026).
  - Notas de bajo de MuScriptor (experimental). Las canciones hechas con la guitarra de MuScriptor llevan ahora también
    su bajo, sin tiempo extra; las demás siguen con el de auto-cdlc. Se cambia con `bass_notes` en `config.txt` (`auto` =
    `with_guitar`, `own`, `muscriptor`; también en Ajustes, Tanda, Retocar y `--bass-notes`, y con `--regenerate`). Pone en la tablatura el bajo de
    MuScriptor en lugar del de auto-cdlc, sobre el pulso, los compases y la afinación de auto-cdlc. En las canciones que ya
    llevan la guitarra de MuScriptor tarda segundos. En el banco, el score del bajo pasa de 73 a 78 (de 68 a 78 en las
    canciones de validación). Las notas de auto-cdlc se guardan y `own` las devuelve, con las correcciones del visor
    hechas sobre ellas.
  - Banco (solo desarrollo): `muscriptor --stage j5b` (`muscriptor_j5b.bat`, minutos, con las cachés de MuScriptor ya
    guardadas; no abre audio) prueba el bajo de MuScriptor como tercera opinión sobre nuestras notas, en cuatro variantes
    (quitar o corregir las notas en las que no está de acuerdo, o usar su bajo en lugar del nuestro), escritas con la
    digitación y el XML del propio programa y puntuadas frente al bajo oficial, con la puerta y la regla de la ganadora
    escritas antes de los datos. No cambia nada en el programa.

- **1.0.2** (mantenimiento y roadmap F1, 21 y 22-12-2026).
  - Configurar MuScriptor: ahora se entra en Hugging Face con el navegador, sin crear ni pegar ningún token. En
    Windows, la ventana de entrada de la 1.0.1 escondía todo lo que escribía la herramienta de Hugging Face (un `>` sin
    comillas en su `.bat`), y esa herramienta empieza ahora con un menú donde el token que se pega se pierde, así que el
    asistente seguía diciendo «No has entrado en Hugging Face en este PC». La ventana de entrada, el asistente, la consola
    y la guía explican ahora los pasos que se ven, y la versión de la herramienta es lo bastante nueva para enseñar
    siempre ese menú.
  - Banco (solo desarrollo), roadmap F1: `muscriptor --stage f1` (`muscriptor_f1.bat`, minutos, con las cachés de
    MuScriptor ya guardadas; no procesa audio) hace dos diagnósticos escritos antes de los datos. J5: las notas de bajo de
    MuScriptor puntuadas frente al bajo oficial al lado de las nuestras, y si el acuerdo de MuScriptor con una nota
    nuestra separa nuestras notas buenas de las malas (en todas y en las de tono poco fiable). J6: en las canciones con
    Lead y Rhythm oficiales, si el instrumento que da MuScriptor a cada nota de guitarra separa las del Lead de las del
    Rhythm. No cambia nada en el programa.

- **1.0.1** (roadmap G5, fases E0 y E1, y G4: la guitarra de MuScriptor; mantenimiento; 17 a 21-12-2026).
  - Guitarra de acompañamiento (experimental): ahora dice «experimental» también dentro del juego, en el nombre de su
    tono («Acompañamiento (experimental)»); no cambian el orden de los arreglos, la clave DLC ni el nombre del `.psarc`.
    Las canciones ya hechas lo toman con cualquier `--regenerate` (también `--regenerate all`). La guía de uso, las
    preguntas frecuentes, `config.txt` y el informe dicen ahora dónde va (acordes abiertos rasgueados) y dónde falla
    (canciones de riffs y quintas, y el acorde puede cambiar en cada tiempo).
  - Banco (solo desarrollo): dos columnas nuevas de guitarra, cambios de acorde por compás y rasgueos por compás,
    nuestros frente al arreglo oficial, en `guitar`, `chords` y `chordrules`, con su línea en el total.
  - Guitarra de acompañamiento, fase E1 (todavía no cambia nada: las tres reglas están apagadas hasta medirlas en el
    banco): la nota del bajo en el tiempo fuerte puede mandar la fundamental del acorde (H7), los acordes dudosos
    pueden pasar a quinta (H6) y los acordes pueden cambiar solo al empezar un compás o medio compás (H1). Banco (solo
    desarrollo): `chordrules` las prueba (H7, H7+H6, H7+H6+H1 y algunas variantes como dato), dice cuáles pasan la
    puerta de la fase E1 y cuál gana, y funciona con `--set validation`. El banco lee ahora los pulsos con
    `measure="-1"` como dentro del compás, igual que Rocksmith.
  - Banco (solo desarrollo), modelos de guitarra, etapa 1 de G4: `chords` puede separar la guitarra de la mezcla
    (htdemucs_6s o BS-Roformer SW, los dos ya en el audio-separator de auto-cdlc) y reconocer acordes con BTC
    (vocabulario grande, se baja una vez y se comprueba), y dice qué combinación gana a madmom sobre la mezcla con un
    criterio escrito antes de los datos. Todo en CPU; no cambia nada en el programa. Medido: sin ganadora. Etapa 2,
    `muscriptor` (`muscriptor.bat`): las notas de guitarra de MuScriptor sacadas de la canción entera, aparte con uvx en
    CPU, puntuadas igual. Etapa 2b, `muscriptor --hybrid` (`muscriptor_hibrido.bat`, minutos, con lo que guardaron las
    etapas 1 y 2): dónde pierde acordes MuScriptor frente a madmom, y MuScriptor + madmom mezclados de dos formas (el
    acorde de madmom donde MuScriptor calla, la fundamental de madmom donde no coinciden, y las dos), con la decisión
    escrita antes de los datos. Etapa 2c, `muscriptor --stage 2c` (`muscriptor_2c.bat`, minutos, las mismas cachés): dos
    diagnósticos, si las notas sueltas de MuScriptor sobre acorde oficial son notas del acorde (si lo son, los arpegios
    pasan a formas de mano) y si algo que no lee el arreglo oficial dice cuándo acierta MuScriptor y cuándo madmom (si lo
    dice, un selector entre los dos), con la puerta nueva (`ch_f` no por debajo del de madmom) escrita antes de los datos.
  - Guitarra (experimental, roadmap G4): una segunda opción de guitarra, `guitar_accompaniment = muscriptor` (también
    `--guitar muscriptor`, la opción Guitarra de la pestaña Tanda, Ajustes y Retocar): la guitarra transcrita por
    MuScriptor (acordes con formas de verdad y notas sueltas digitadas en seis cuerdas) en lugar de los acordes de
    madmom. En el banco puntúa 49 frente a 28 del acompañamiento (43 frente a 16 en las canciones de validación), pero
    tarda unos 15 minutos más por canción en la CPU, y sus pesos son de uso no comercial: la primera vez, `process.bat`
    pide aceptar su licencia en Hugging Face y entrar allí (el token se queda en tu PC). Apagada por defecto. Más fácil de
    seguir: dos notas punteadas a la vez se escriben como una nota suelta en lugar de un «acorde» de dos notas, las formas
    de acorde muy cortas se unen a su vecina y ningún acorde pide una cejilla sobre una cuerda que suena más grave. Banco (solo
    desarrollo): `muscriptor --stage i8` comprueba, con las cachés, que lo que escribe el programa conserva lo que da
    MuScriptor.
  - Elección más clara en la tanda y MuScriptor configurado en una ventana (interfaz): La pestaña Tanda empieza con **Qué
    generar** (Solo bajo / Bajo + guitarra) y, con guitarra, **Guitarra** (MuScriptor / Acompañamiento); el resumen y la
    consola dicen qué lleva cada canción. **Ajustes > Configurar MuScriptor…** comprueba uv, la sesión de Hugging Face, la
    licencia y una prueba de 10 segundos, marca cada paso con ✓ o ✗ y qué hacer, abre las páginas y la ventana de entrada
    de Hugging Face (tu token nunca pasa por auto-cdlc) y arregla una cuenta equivocada o un token caducado con
    **Cambiar de cuenta**.
  - Mantenimiento: un mensaje de ffmpeg con caracteres de la página de códigos de la consola de Windows (un nombre de
    archivo o una etiqueta con acentos) ya no rompe el hilo que lo lee (visto en el banco con `PYTHONUTF8=1`).
  - README: el semáforo de fiabilidad en «Del mp3 a tocar», qué tal sale la transcripción con los arreglos oficiales
    del disco del juego (en Limitaciones), y la valoración de 1 a 5 y la llamada a guitarristas en «Ayudar a
    mejorarlo»; capturas con la 1.0, y el vídeo de demostración de 44 s arriba del todo.
  - El juego enseña ya el nombre de todas las afinaciones (D estándar, Mi bemol, Drop C#…) y agrupa las canciones por
    ella. Hasta ahora solo tenían nombre Mi estándar y Drop D: la afinación del bajo se escribía con las cuerdas 5 y 6
    en Mi, y Rocksmith compara las seis con su lista, así que la ficha de la canción decía AFINACIÓN sin nada al lado
    (el afinador sí pedía las notas buenas). Las canciones ya hechas lo arreglan con
    `process.bat --regenerate "output\Artista - Título"`, sin más opciones (no cambia nada más y rehace el `.psarc`
    en segundos), o todas con `process.bat --regenerate all`.
  - `--regenerate all` (o `todas`) regenera todas las canciones de `output` con las opciones que pases, de una vez: la
    que falle sale en la lista y las demás siguen, y al final dice cuántas han ido bien.

- **1.0.0** (roadmap 1.0, fase C3: el semáforo de fiabilidad; 14-12-2026).
  - La fiabilidad de cada canción (alta, media, baja) se ve ahora de un vistazo, con color y con unas barras que se
    entienden sin él: `■■■ alta`, `■■□ media`, `■□□ baja` (`?` en canciones de versiones muy antiguas). En la pestaña
    **Canciones**, la columna **Fiab.** pone primero las que conviene revisar, y **f** (o el botón **Fiab.** junto al
    filtro) enseña todas / media y baja / solo baja / solo alta; el filtro de texto acepta también `fiab:baja` o
    `rel:low`. En la pestaña **Tanda**, las canciones procesadas llevan las mismas barras (las de la tanda, al terminar),
    y **f** filtra el árbol igual. El panel de la canción lo dice en palabras. Todo se lee de la carpeta de cada canción,
    sin volver a analizar.
  - Clave nueva de `config.txt` `reliability_mark` (no por defecto; también en Ajustes, y `--reliability-mark yes|no`
    para una tanda): las canciones de fiabilidad media o baja llevan una marca corta al final de su título en el juego,
    `Título [?]` o `Título [??]`. El juego las sigue ordenando por el título sin marca, así que no cambian de sitio en la
    lista; la clave DLC y el nombre del `.psarc` no cambian. Para las ya procesadas, en segundos y sin volver a
    analizar: **Retocar** (tecla e) o `process.bat --regenerate "output\Artista - Título" --reliability-mark yes|no`.
    La versión sin bajo no la lleva nunca.
  - La ventana de valorar sale ahora en el centro de la pantalla.
  - Para el mantenedor (`desarrollo/`, no va en las descargas): `capturas.py` hace capturas de la interfaz con canciones
    inventadas (Canciones con el semáforo, Tanda, progreso, visor, Retocar, valoración), para la documentación y el vídeo
    de demostración; una prueba automática más (`marca_de_fiabilidad`).

- **0.9.5** (roadmap 1.0, fase C2: valorar cada canción de 1 a 5; 14-12-2026).
  - Después de cada canción puedes puntuar cada arreglo de 1 (mal) a 5 (muy bien) — el bajo y, si la canción la tiene,
    la guitarra de acompañamiento — con un comentario corto opcional. En `process.bat` se pregunta al acabar cada
    canción de la tanda (Intro la salta, `no` deja de preguntar; si nadie contesta en `question_timeout`, 60 s como
    mucho, la tanda sigue y deja de preguntar); en la interfaz se abre una ventana pequeña al terminar cada canción de
    la tanda (interruptor **Pedir valoración al terminar cada canción** de la pestaña Tanda), y la tecla **p** de
    Canciones valora una canción más tarde. Sin valoración no cambia nada.
  - La valoración se guarda en la carpeta de la canción (`valoracion.json`; al volver a procesarla se borra) y el
    panel de Canciones la enseña. Viaja con los resultados anónimos de la canción si `send_results` lo permite (a
    `pending_uploads` si el servidor no responde); una valoración dada más tarde se envía sola.
  - Los resultados anónimos de una canción con guitarra llevan también su tablatura de guitarra, y dicen si la guitarra
    de acompañamiento estaba activada.
  - Para quien mantiene el programa (`desarrollo/`, no va en las descargas): el aviso de Telegram del servidor de envíos
    enseña la valoración y marca las canciones con guitarra; `descargar_envios.py` escribe un resumen de lo que
    descarga (envíos por tipo, versión e instalación, fallos, fiabilidad, separador, versiones que no son nuestras y
    las valoraciones).

- **0.9.5** (roadmap 1.0, fase C1: la guitarra pasa a ser una *guitarra de acompañamiento* experimental; 13-12-2026).
  - Lo que escribía `--guitar chords` (los acordes de madmom sobre la mezcla, un rasgueo hacia abajo por tiempo, formas
    de verdad en la afinación de la canción) se ofrece ahora como **guitarra de acompañamiento**, no como transcripción
    de la guitarra de la canción: en el banco acierta la fundamental del acorde en el 82 % de los pulsos, pero
    fundamental y tipo solo en el 42 %. Nombres, mensajes, informe y documentación lo dicen así.
  - Clave nueva de `config.txt` `guitar_accompaniment` (no por defecto; también en Ajustes): activada, cada canción de la
    tanda la lleva en su `.psarc` (Combo, camino Rítmica), alrededor de un minuto más por canción; si madmom falla, la
    canción sigue sin ella. `--guitar accompaniment|no`, o el interruptor **Guitarra de acompañamiento** de la pestaña Tanda (su tiempo cuenta en la
    estimación), hace lo mismo para una tanda. Una canción que ya tiene guitarra
    la conserva al volver a procesarla con `--force`.
  - Con `--regenerate`: `--guitar accompaniment` la añade (`chords` sigue valiendo como nombre antiguo), `no` la quita y
    `test` pone la parte de prueba de G0. También en la ventana de Retocar (**e**), y el panel de la canción dice si la
    tiene.
  - Línea nueva del informe GUITARRA DE ACOMPAÑAMIENTO, `guitarra` en `diagnostico.json` y sus segundos en TIEMPO POR FASE
    (dentro de "resto"). El bajo no cambia.

- **0.9.4** (mantenimiento: un Tuning Pitch por disco; 13-12-2026).
  - El Tuning Pitch de cada canción se decidía por separado: en un disco grabado unos 30 cents bajo, las que medían -27 o -29
    se quedaban en 440 y las demás en -30, así que el juego te hacía reafinar entre canciones del mismo disco. Ahora las
    canciones de un disco que miden a 10 cents o menos de su mediana llevan todas el mismo: la mediana si llega a
    `cents_threshold` y 440 si no. Una canción que mide distinto que su disco se queda con el suyo. Las notas no cambian (ya
    se reconocieron con lo que medía cada canción).
  - Se aplica al terminar cada tanda (también a las canciones del disco de tandas anteriores) y al retocar una canción.
    `process.bat --album-cents` iguala de una vez todo lo que ya hay en `output` (o solo las carpetas que se le pasen): solo
    reescribe el Tuning Pitch, sin analizar, vuelve a crear el `.psarc` de esas canciones y dice cuáles ha cambiado. Clave
    nueva de `config.txt` `album_cents` (yes por defecto; también en Ajustes). Prueba automática nueva `cents_del_disco`.

- **0.9.4** (roadmap 1.0, fase B3: mantenimiento D8, afinación visible y ordenable; 13-12-2026). Solo la interfaz:
  la detección no cambia.
  - Pestaña Canciones: la columna **Afinación** usa los nombres cortos del juego (E, Eb, Drop D, D, Drop C#, C#, BEAD…) con
    los cents cuando la grabación está desafinada (`E +35¢`), y pulsando su cabecera se ordena por altura, de la afinación más
    aguda a la más grave, con las de la misma afinación juntas (antes ordenaba los nombres por orden alfabético). El filtro la
    busca y el panel de la canción empieza con su afinación en palabras. Las canciones sin el dato ("?") quedan ahora al final
    de la lista en los dos sentidos, en cualquier columna.
  - Pestaña Tanda: las canciones procesadas llevan su afinación en el árbol (las de la propia tanda, al terminar), el resumen
    dice cuántas afinaciones distintas tienen las marcadas (las que se separan 10 cents o menos cuentan como una, `E -30 a
    -38¢`), y **Por afinación** (tecla a) agrupa el árbol por afinación,
    procesa la tanda en ese orden y hace que **Ver en Canciones** ordene por afinación, para tocar seguidas las que la
    comparten.
  - La afinación se lee de lo que ya hay en la carpeta de cada canción (`analisis.json`, si no el XML del bajo, si no
    `diagnostico.json`), sin analizar nada; las que no tienen ninguno salen con "?". Prueba automática nueva
    `afinacion_de_la_carpeta`.

- **0.9.4** (roadmap 1.0, fase B2: diagnóstico de B15, notas largas partidas; 13-12-2026). Solo herramientas de
  desarrollo: el programa no cambia.
  - Comando nuevo del banco `splits` (`partidas.bat`): el diagnóstico de la regla 5 del comité antes de unir notas. Sobre los
    stems de bajo y de batería que guardó una medida (sin volver a separar), etiqueta con el arreglo oficial cada par de notas
    nuestras seguidas con el mismo tono (una segunda mitad de más o un golpe repetido de verdad), da qué parte de nuestras
    notas son una mitad de más y el techo de unirlas, y mide si la subida del bajo en el segundo ataque (sola o frente a la
    batería) las distingue. Los criterios se escribieron antes de ver datos. Medido el 13-12-2026: los pares partidos son
    muchos (15 % de nuestras notas; unirlos todos subiría las notas F de 0,655 a 0,710), pero ninguna medida los distingue lo
    bastante de los golpes de verdad (la mejor clave, la subida del bajo, AUC 0,21; validación igual), así que B15 se cierra
    sin código (regla 5); el comando se queda.

- **0.9.4** (roadmap 1.0, fase B1: diagnóstico de Basic Pitch; 13-12-2026). Solo herramientas de desarrollo: el
  programa no cambia.
  - Comando nuevo del banco `basicpitch` (`basic_pitch.bat`): el diagnóstico de la regla 5 del comité para Basic Pitch
    (Spotify, Apache-2.0) sobre los stems de bajo que guardó una medida, sin volver a separar. Saca el código y el modelo
    ONNX de Basic Pitch de su wheel publicado (sin TensorFlow) y mide, frente a las notas oficiales: Basic Pitch solo, si
    distingue nuestras notas buenas de las malas, quién acierta cuando su tono no es el nuestro y si las notas que solo
    tiene él son de verdad. Lo que construiría cada resultado se escribió antes de ver datos. Medido el 13-12-2026: no pasa
    nada (Basic Pitch solo, notas F 0,46 frente a nuestro 0,66; el mejor AUC 0,67), así que Basic Pitch no entra en el
    programa (regla 5); el comando se queda.

- **0.9.4** (roadmap 1.0, fase A: A2 semilla de Demucs y pruebas automáticas, A3 Banco 2; 12-12-2026):
  - **Demucs da siempre el mismo resultado.** Demucs mueve la canción al azar antes de cada una de sus dos pasadas, así
    que procesar la misma canción dos veces daba un bajo algo distinto (notas F 0,77–0,79 entre dos pasadas). Ahora usa
    una semilla fija (`DEMUCS_SEMILLA`, 2014): medido en la sesión, dos pasadas de la misma canción dan stems idénticos y
    las mismas notas (sin la semilla, un fragmento de 20 s ya difería en −27 dB y F 0,95). El informe lo dice en su línea
    nueva SEPARACIÓN DEL BAJO (qué separador se quedó la canción y si Demucs usó la semilla). La variable de entorno
    `AUTO_CDLC_DEMUCS_SEED` (un número u `off`) la cambia, para medir.
  - Opción nueva `--keep-stems`: guarda cada stem de cada separación (bajo y sin bajo del MDX; bajo, batería, otros y voz
    de Demucs) en Ogg Vorbis en la carpeta `stems` de la canción (unos 30 MB por canción). La usa el banco.
  - **Pruebas automáticas** en cada subida a main (Action `pruebas` de GitHub, un minuto, sin bajar modelos):
    `desarrollo/pruebas/automaticas.py` comprueba que el XML de bajo reescrito desde el análisis de una canción
    sintética no cambia con las opciones apagadas, que la guitarra de prueba de G0 sale idéntica, que el banco de guitarra
    da 100 a un arreglo contra sí mismo, que cada forma de acorde que se ofrece en siete afinaciones se lee como el acorde
    que se quería, que los niveles de dificultad están anidados con `notes`, `hand` y `riff`, que la semilla de Demucs se
    repite, que el conjunto de validación solo enseña totales y que cdlc-pack compila la canción (bajo, Alt. Bass y
    guitarra) sin Wwise.
  - **Banco 2, el conjunto de validación** (regla 6 del comité). `preparar.bat` saca también todas las demás canciones
    con bajo del `songs.psarc` del juego (unas 50, con sus guitarras) a `datos/validation`, sin tocar las 20 de
    desarrollo. `medir.bat --set dev|validation|both` mide uno de los dos o los dos en la misma carpeta de medida, guarda
    los stems de cada canción (`--no-stems` para no guardarlos) y puede seguir una medida que se cortó (`--resume`).
    `evaluate` da el total de validación y su diferencia con desarrollo, con la franja de diferencias normales escrita
    antes de ver datos. Los comandos que prueban variantes (`dd`, `durations`, `mutes`, `chordrules`, `chords`,
    `techniques`, `sections`, `fingering`, `guitar`) aceptan también `--set` y enseñan la validación solo en totales, en
    pantalla y en sus archivos de resultados, salvo con `--show-validation`. `chords` y `chordrules --source other` usan
    los stems que guardó la medida en vez de volver a separar. Comando nuevo `same`: compara dos pasadas de las mismas
    canciones (stems y notas). Tras la primera medida (13-12-2026): el resultado de validación conserva su número de
    canciones, y el resultado de cada canción guarda la semilla de Demucs.

- **0.9.4** (roadmap 1.0, G1 paso 1: acordes; 12-12-2026):
  - G1: **acordes de la guitarra**, experimental y solo si se pide: `--regenerate "output\…" --guitar chords` escribe los
    acordes de la guitarra de la canción como el arreglo Combo del mismo `.psarc` (en vez de la parte de prueba de G0).
    El reconocedor de acordes de madmom sobre la mezcla (guardado en `acordes.json`), un acorde por pulso de la rejilla
    de la canción, con **formas de acorde** de verdad en la afinación de la canción (abierta, cejilla en la 6.ª o en la 5.ª, quintas) con sus dedos, elegidas con
    un Viterbi sobre los tramos de acordes, una forma de mano por tramo. cdlc-pack la compila sin avisos del comprobador
    de DLC Builder. Dos reglas encima (**quinta** cuando la mezcla suena saturada y la tercera es débil; dejar vacíos los
    pulsos que suenan a **notas sueltas**) se escribieron con sus criterios antes de ver datos del banco, se midieron y
    están **apagadas**: las dos empeoraban los acordes.
  - Orden nueva del banco `chordrules` (`reglas_acordes.bat`): los acordes tal como los escribe `--guitar chords`,
    reescritos sin procesar audio a partir de los segmentos de madmom que guardó `chords`, con las reglas tal cual y 19
    variantes, puntuados con `guitar` frente a madmom tal cual y frente a la puerta 1.0 → 1.x, con las dos decisiones
    (se queda o se apaga) calculadas y un diagnóstico de si cada medida separa lo que tiene que separar (AUC; no decide
    nada).
  - `desarrollo/pruebas/acordes.py all --fast` también pasa las reglas (`chordrules`).

- **0.9.4** (roadmap 1.0, banco de guitarra antes de G1; 11-12-2026). Solo herramientas de desarrollo: el
  programa no cambia.
  - **Banco de guitarra.** La guitarra no se puede juzgar tocando, así que se mide frente a los arreglos de guitarra
    oficiales de las canciones del banco. `--extraer` (y `--listar`) de cdlc-pack saca también los arreglos de guitarra
    de cada canción: lead, rhythm y combo (el principal de cada tipo, con todos sus niveles de dificultad, plantillas
    de acorde y formas de mano; los demás quedan apuntados en `guitar.json`); `--solo-guitarra` saca solo esos.
    `preparar.bat` los deja junto al bajo en `datos/extracted/<clave>/`; en un banco preparado antes, volver a
    ejecutarlo los añade y deja como están el bajo, el audio y las referencias.
  - Orden nueva del banco `guitar` (`guitarra.bat`): una transcripción de guitarra (un XML de guitarra de Rocksmith)
    frente a los arreglos oficiales, por pulso: acordes (fundamental, tipo — mayor, menor, quinta, otros — con y sin la
    inversión) y las notas sueltas de las partes sin acordes (F de las notas, como en el bajo). Un número por canción y
    un total.
  - Orden nueva del banco `chords` (`acordes.bat`): la línea base antes de G1, sin código de transcripción nuevo: el
    reconocedor de acordes de madmom sobre la mezcla y sobre el stem "other" de Demucs, colocado en la rejilla de pulsos
    de una medida del banco y puntuado con `guitar`. La regla que decide si G1 empieza por ahí se escribió en el
    roadmap antes de ver datos.
  - Caso sintético de acordes `desarrollo/pruebas/acordes.py` (acordes abiertos rasgueados, quintas saturadas, una
    inversión, acordes sus y notas sueltas).

- **0.9.3** (roadmap 0.9, G0; 11-12-2026):
  - G0: **arreglos de guitarra en el mismo `.psarc` que el bajo**, para probar: `--regenerate "output\…" --guitar test`
    añade una guitarra de prueba hecha a mano (arreglo Combo en el camino Rhythm, afinada como el bajo, tono limpio)
    sobre los compases de la propia canción: acordes repetidos dentro de una forma, un arpegio y una línea de notas,
    con plantillas de acorde y dedos; el generador de DLC Builder hace sus niveles de dificultad. Se queda al
    regenerar con otras opciones y en la versión sin bajo; `--guitar no` la quita. No es una transcripción de la
    guitarra (eso llega con G1 y G2): sirve para comprobar en el juego que los arreglos de guitarra cargan y se tocan.
    Comprobado en el juego: carga junto al bajo y dibuja las formas de los acordes, las repeticiones, el arpegio y los
    niveles de dificultad como se esperaba.
  - cdlc-pack: pasa las comprobaciones de arreglos de DLC Builder (InstrumentalChecker) antes de compilar y las
    escribe como avisos (líneas `AVISO`), y su comprobación del paquete compilado cuenta acordes, formas, arpegios y
    plantillas de acorde.

- **0.9.2** (roadmap 0.9, B3 y B14 como opciones apagadas, A5 medida primero; 11-12-2026):
  - A5 medida: en la gráfica integrada de un portátil (DirectML) solo se acelera la separación MDX y la canción ahorra
    un 1 % (el pulso tarda lo mismo), y Demucs no funciona ahí; con CUDA (GTX 1050 Ti) Demucs va un 81 % más rápido y
    la canción un 31 %. Sin opción de GPU por ahora: anotado en el roadmap.
  - A5: **tiempo por fase**. El informe (línea TIEMPO POR FASE) y `diagnostico.json` (`fases_s`) dicen cuánto tardaron
    la separación MDX, la separación Demucs, el pulso (y cuánto de su tiempo suma, porque va a la vez que la
    separación), la transcripción y el resto. El banco da su media y mediana en sus canciones, y un comando `times`
    (`tiempos.bat`) lo hace sobre cualquier medida ya hecha, sin audio (las anteriores se estiman con sus pasos), y
    compara dos medidas.
  - A5, solo para desarrollo: `desarrollo/gpu/comparar_gpu.bat` separa una canción en la CPU y en la GPU (DirectML o
    CUDA, MDX y Demucs) en un entorno aparte, sin tocar la instalación, y compara tiempo, memoria de la gráfica y
    resultado (diferencia del stem y notas) con la CPU, con el criterio escrito antes de ver los datos.
  - B14: **duración de las notas**, medida primero. El banco tiene columnas propias (`du.L`, `du+`): el final de
    nuestras notas (ataque + sustain) frente al de las oficiales en el arreglo completo, en las notas emparejadas,
    en ms y en tiempos, con su signo, para las notas largas oficiales (con sustain) y las cortas, y cuántas notas
    llevan un sustain que la oficial no lleva (y al revés). El comando `durations` (`duraciones.bat`) lo mide sobre
    una medida ya hecha, tal como salió y con varios umbrales, sin audio. El criterio para cerrar B14 sin código se
    escribió antes de ver ningún dato (notas largas: error mediano del final ≤ ⅛ de tiempo y percentil 90 ≤ ½
    tiempo; sustain en ≤ 10 % de las notas cortas oficiales).
  - B14, para pruebas: con `durations = on` (o `--durations on`, también en Ajustes) cada nota acaba donde cae la
    energía del bajo separado (20 dB por debajo del pico de la propia nota, o 45 dB por debajo del bajo fuerte de la
    canción), las notas de menos de un tiempo van sin cola y el alargado de los niveles fáciles ya no llega a la
    versión completa de una frase. Medida en el banco casi no cambia nada (error mediano del final de las notas
    largas oficiales 0,29 → 0,29 tiempos; cola en las cortas oficiales 19 % → 18 %), así que `auto` sigue en `off` y
    la opción no se recomienda. Cada canción guarda dónde
    cae la energía de sus notas en `duraciones.json` (unos KB): `--regenerate "output\…" --durations on` (también
    en la ventana de Retocar) lo cambia sin volver a analizar. El informe tiene una línea DURACIÓN DE LAS NOTAS. Con
    `durations = off` el XML y el `.gp5` son los de antes.
  - Visor: la cola de cada nota (su sustain en el juego) es una línea gruesa verde, también en la vista de nivel, y
    la línea de estado dice cuánto se mantiene la nota del cursor; el audio del visor sigue a las notas cortadas.
  - Casos sintéticos de duración (notas largas, staccato y cortadas): `desarrollo/pruebas/duraciones.py`.
  - B3: **notas muertas** (fret-hand mutes), para pruebas: con `mutes = on` (o `--mutes on`, también en Ajustes)
    un golpe del bajo separado con ataque claro, sin un tono del que se fíen pYIN o CREPE y cuya energía cae
    enseguida se escribe como nota muerta: una **x** en el juego y en el `.gp5`. Los golpes que coinciden con el
    bombo o la caja del resto de la mezcla (batería que se cuela en el bajo) se descartan, salvo a contratiempo
    con un golpe de batería flojo (notas fantasma del funk). Las notas muertas se digitan donde ya está la mano,
    solo entran en los niveles de dificultad desde el paso de corcheas y nunca en Alt. Bass. Medida en el banco:
    acertó 1 de 22 marcadas (5 %), así que `auto` sigue en `off` y la opción no se recomienda. El informe tiene
    una línea NOTAS MUERTAS; con `off` dice cuántas marcaría `on`.
  - Cada canción guarda sus candidatas a nota muerta en `muertas.json` (unos KB): `--regenerate "output\…"
    --mutes on` (también en la ventana de Retocar) las pone o las quita sin volver a analizar, en las canciones
    procesadas con esta versión o posterior.
  - Visor: las notas muertas salen con una **x**, y la tecla **d** convierte una nota en nota muerta o la
    devuelve a pulsada (es una corrección más: **g** la aplica). Una nota quitada sale ahora como un punto
    gris. En el audio del visor una nota muerta es un golpe corto.
  - Banco: columnas de notas muertas (`mu.P`, `mu.R` y `mu.ref`: precisión y cobertura frente a las notas
    muertas oficiales, ataque a 50 ms) en `evaluate`, y comando `mutes` (`muertas.bat`) que las mide sobre una
    medida ya hecha con varios umbrales, sin audio; también vale con medidas anteriores hechas con técnicas (a
    partir de su `contorno.npz`). Casos sintéticos con notas muertas de rock, funk y reggae
    (`desarrollo/pruebas/muertas.py`).

- **0.9.1** (roadmap 0.9, B11b activada por defecto, y mantenimiento; 08-12-2026):
  - B11b: **niveles de dificultad graduados por la mano**, por defecto: con `dd = hand` (o `--dd hand`, también
    en Ajustes) cada paso de la dificultad dinámica (medio compás, tiempo, corchea) solo añade las notas que no
    hacen saltar la mano, cambiar de cuerda ni van demasiado rápidas para ese nivel; esas esperan a los niveles
    difíciles, y los fáciles se quedan con los tiempos fuertes y la mano quieta. El límite de cada paso es una
    parte de los umbrales del índice de jugabilidad (B11a) y el trabajo de la mano sale del modelo de la
    digitación (B6). Está pensado para servir también para acordes (un rasgueo por compás en los niveles
    fáciles de la guitarra). `auto` es ahora `hand`: en el banco, midiendo cuánto se abre la mano en cada
    nivel, se parece algo más a los arreglos oficiales que `notes` (81,0 frente a 80,2; 11 canciones más cerca y
    1 más lejos), y tocándola se acepta. Las canciones ya hechas siguen con `notes` al regenerarlas; para
    cambiarlas sin reanalizar: `--regenerate "output\…" --dd hand` (y `--dd notes` para volver). El informe tiene una línea NIVELES DE DIFICULTAD.
  - B11b, segunda vía, de prueba: con `dd = riff`, los niveles fáciles se quedan con el ritmo que se repite en el
    riff (también fuera de tiempo, no solo en el tiempo fuerte) y cada nivel coge las notas siguiendo una curva de
    densidad parecida a la de los arreglos oficiales (20, 40 y 70 % de las notas al 25, 50 y 75 % de los niveles).
    En el banco queda por debajo de `notes` (76,0 frente a 80,2): elige notas que los oficiales no tienen. Queda
    como opción apagada.
  - Visor: la tecla **l** enseña la tablatura de un nivel de dificultad como la tendrá el juego (con las
    correcciones); **+**/**-** cambian de nivel y **Espacio** lo toca. En esa vista no se corrige nada.
  - Banco: columna `dd` (niveles oficiales frente a los nuestros al 25, 50 y 75 % del nivel más difícil de cada
    frase: notas que conservamos, densidad y cuánto se abre la mano, medido con las notas y no con las anclas) en `evaluate`, y comando `dd`
    (`dificultad.bat`) que la mide sobre una medida ya hecha con `notes`, `hand` y variantes, sin audio.
  - La ventana de Retocar puede cambiar los niveles de dificultad (notes / hand / riff) y se desplaza si no cabe.
  - Mantenimiento (D9): con la digitación por mano, la posición de mano en la que el meñique se estira un
    traste más allá es de ancho 5, así el juego enseña el estiramiento en vez de un salto.
  - README reorganizado alrededor del visor: un recorrido en 4 pasos del mp3 a tocar (tanda, compases que
    revisar, escuchar y corregir en el visor, **g**), con capturas nuevas del visor; la edición con Guitar Pro o
    Editor on Fire pasa a "Ir más allá a mano".
  - El resumen de correcciones dice "1 nota cambiada" en vez de "1 notas cambiadas".
- **0.9.0** (roadmap 0.9, A2+A3, hecha, y A12, cerrada como opción; 06-12-2026):
  - A2+A3: **visor de la tablatura** en la interfaz (tecla **v** o Intro en Canciones). Enseña la tablatura
    compás a compás con las secciones y los compases que conviene revisar, y toca la canción desde cualquier
    compás con el bajo de la tablatura encima mientras el cursor sigue la nota que suena (con el reproductor
    del sistema, sin dependencias nuevas). Correcciones: nota una octava arriba o abajo, a otra cuerda o
    quitada; compás entero una semicorchea antes o después; compás marcado como "está mal"; y nombre de las
    secciones a mano (la idea apuntada tras cerrar A12: las frases y la vista previa usan el código de A12).
    Se guardan en `analisis.json` sin tocar la tablatura analizada (todo se puede deshacer) y **g** reescribe
    el arreglo, el `.gp5` y el `.psarc` en segundos. `--regenerate` y los retoques aplican también las que
    estén pendientes. Al aplicar se pueden enviar, anónimas, las correcciones y los compases marcados con la
    tablatura original (nunca el audio), como datos para mejorar la detección.
  - A12: con `sections = named` (o `--sections named`, también en Ajustes) las secciones de Riff Repeater y
    Learn a Song tienen nombre (intro, estrofa, preestribillo, estribillo, puente, solo, riff, final) en vez de
    ser todas "riff", una cada 8 compases. Salen de las partes que se repiten en la mezcla (armonía, timbre y
    volumen por compás) y de la letra sincronizada de LRCLIB: las líneas que vuelven a cantarse son el
    estribillo. Sin letra solo se ponen intro, riff y final. Los nombres son solo de la lista que reconoce el
    juego, numerados por nombre (Verse 1, Verse 2...). Solo una parte de la canción puede ser el estribillo:
    la que más vuelve, al menos dos veces (primera medida del banco: en rock las estrofas también repiten
    líneas y salían como estribillo); el preestribillo tiene que ser más corto que el estribillo.
  - Las frases empiezan donde empieza cada sección y luego cada 4 compases dentro de ella, así la dificultad
    dinámica y Riff Repeater siguen la forma de la canción. La vista previa del juego empieza 2 s antes del
    primer estribillo (sin estribillo, en el tramo con más energía, como antes). El informe tiene una línea
    SECCIONES; `analisis.json` guarda las secciones para `--regenerate`.
  - **Desactivado por defecto y no recomendado** (`auto` = `fixed`). En el banco (20 arreglos oficiales, 17
    con letra en LRCLIB) los límites no mejoran a los fijos (medida F a 2 compases 0,645 frente a 0,639), solo
    el 37 % de los compases que llama estribillo lo son (24 % de los oficiales encontrados) y la vista previa
    cae en un estribillo tan a menudo como la del tramo con más volumen (17 %). Ningún ajuste de umbrales pasa
    del 47 %. Se queda para pruebas.
  - Banco: columnas de secciones (no cuentan en la puntuación): límites a 1 y 2 compases (`sec_f1`, `sec_f2`),
    nombres por compás (`sec_names`), compases de estribillo bien (`chorus_p`, `chorus_r`) y vista previa en
    un estribillo (`preview_chorus`), frente a las secciones de los arreglos oficiales (se leen del XML que sacó
    `preparar.bat`, sin repetirlo). `banco.py sections` (`secciones.bat`) prueba en minutos el reparto fijo, el
    de nombres con y sin letra y varios umbrales sobre cualquier medida ya hecha, sin procesar audio (la letra
    se baja de LRCLIB una vez). `run --sections named` mide una tanda completa con nombres.
  - Arreglos sacados de los informes enviados: si Wwise no está instalado, cada canción sin `.psarc` lo dice
    ahora, con lo que hay que hacer (instalar Wwise 2019, 2021, 2022 o 2023 y ejecutar `process.bat --rebuild`),
    en el registro, el informe y la interfaz. Antes salía como motivo la última línea de cdlc-pack ("Convirtiendo
    audio con Wwise: …"), porque su mensaje dice "Could not locate Wwise" y solo se reconocía "Could not find".
    Los demás fallos de cdlc-pack enseñan su línea `ERROR` en vez de la última línea de la salida.
  - Una canción podía fallar al empezar con "deadlock detected by _ModuleLock('scipy.linalg.cython_lapack')": el
    hilo de los beats y la separación del bajo importaban scipy a la vez. Ahora esos módulos se cargan antes de
    arrancar el hilo.

- **0.8.8** (roadmap 0.8, B2, cerrada como opción; 04-12-2026):
  - B2: `techniques = safe` o `all` (o `--techniques`, también en Ajustes) lee las técnicas de cómo se mueve
    el tono de cada nota y las escribe en el arreglo de Rocksmith: slides (`slideTo`, con la nota a la que
    llegan enlazada con `linkNext`), ligados (`hopo`: hammer-on y pull-off), bends con su curva (`bend` y
    `bendValues`, en cuartos de tono) y, con `all`, también vibrato y slides al aire al final de una nota.
    Los indicadores de `arrangementProperties` se ponen a juego, y el informe tiene una línea TÉCNICAS.
  - Cómo: CREPE y pYIN dan el tono de cada nota; el cambio de una nota a la siguiente se mide luego con el
    tono fino del bajo (la fase de la banda que rodea las dos notas, un valor por milisegundo, con el segundo
    armónico si la fundamental es débil): un slide va traste a traste (55 ms o más), un hammer-on o pull-off
    salta de golpe (45 ms o menos) sin que suba el volumen, un bend sube suave. Una nota que el detector de
    ataques cortaba al empezar un slide empieza ahora cuando el slide llega, y la digitación deja el slide o
    el ligado en una sola cuerda y fuera de las cuerdas al aire. En los niveles fáciles de la dificultad
    dinámica una técnica solo se queda si siguen su nota pareja y su sustain.
  - `safe` pide además que los dos detectores de tono coincidan y usa umbrales más estrictos. En líneas
    sintéticas con técnicas conocidas (`desarrollo/pruebas/tecnicas.py`, 3 casos): slides 100 % de precisión
    (16 de 16) y 89 % encontrados, ligados 100 % y 92 %, bends 100 % y 58 %. **Pero en canciones reales no
    funciona**: en el banco (20 arreglos oficiales) solo acierta el 6–7 % de los slides que marca, el 4–7 % de
    los ligados y el 1–4 % de los bends, y ningún ajuste de umbrales pasa del 10 %. En el bajo separado de
    una mezcla real, una nota pulsada apenas sube de volumen (0,77 dB de mediana), así que pulsadas y técnicas
    se parecen. **Desactivado por defecto y no recomendado**; se queda para pruebas, y las técnicas solo
    volverán con un detector entrenado con grabaciones etiquetadas (roadmap B4).
  - Las comprobaciones de técnicas de DLC Builder (notas enlazadas, sustains, valores de bend, ligados)
    entran en la comprobación del proyecto.
  - Banco: columnas propias de slides, ligados y bends (precisión y cobertura, `sl.P` / `sl.R` en la tabla,
    totales sumando todas las canciones), también si el slide llega al mismo traste; `run --techniques`
    (`medir_tecnicas.bat`), que guarda el `contorno.npz` de cada canción; y `techniques` (`tecnicas.bat`), que
    prueba varios umbrales sobre esos archivos en minutos, sin el audio. `synthetic` conserva las técnicas de
    la verdad.
- **0.8.7** (roadmap 0.8, B7 y B8):
  - B8: `separation_model = auto` (o `--separation auto`, también en Ajustes) separa y transcribe con MDX y
    luego con Demucs, y cada canción se queda con uno: Demucs, salvo que pierda el tono (menos del 5 % de
    tono fiable) o encuentre 1,45 veces las notas de MDX o más (sangrado en canciones lentas y notas
    largas); Demucs siempre que MDX tenga menos del 7 % de tono fiable. Tarda el doble más o menos.
    **Activado por defecto**: en el banco (0.8.6-auto, 20 canciones) saca 72,85 frente a 69,65 con MDX solo
    (notas F 0,594 → 0,652); The Trooper +7,7, Heart Shaped Box +6,5, Knights of Cydonia +6,1, Cemetery Gates
    +5,4, Satch Boogie +4,3; Walk This Way baja 6,7 (se elige Demucs y mete notas que el selector no puede
    ver). Simulado antes: 70,27 con las medidas de la 0.8.4.
  - La vía rápida sigue a una respuesta: `process.bat` pregunta antes de cada tanda "Separación (completa /
    rapida)" (Intro = completa; rapida = solo MDX, como antes), la pestaña Tanda de la interfaz tiene la
    opción **Separación del bajo**, `separation_model = mdx` es la vía rápida sin preguntar y `--separation`
    elige para una tanda sin preguntar. El resumen de la tanda dice cuál se usa, y el tiempo estimado la
    tiene en cuenta (las tandas anteriores se distinguen en el registro con la marca `[auto]`).
  - Un `config.txt` con el valor por defecto de antes sin tocar (`separation_model = mdx` bajo el comentario
    que lo llamaba por defecto) pasa a `auto` al actualizar; si lo habías cambiado tú, se respeta.
  - Banco: el archivo de resultados guarda qué separador usó cada canción (`modelo_separacion`,
    `separacion_auto`).
  - `quantize = soft` (o `--quantize soft`, también en Ajustes): en Rocksmith cada nota recorre el 60 % del
    camino hasta la rejilla en vez de todo, y las partes en las que el bajo toca con shuffle o en tresillos
    (se decide con las notas del bajo, unos tiempos a cada lado) usan la rejilla de tresillos. El `.gp5` sigue
    en semicorcheas. Apagado por defecto (`auto` = `hard`) hasta medirlo en el banco: `medir_suave.bat`
    (`banco.py run --quantize soft`, etiqueta `<versión>-soft`). Prueba sintética, ataques a menos de 50 ms:
    shuffle a 96 BPM 0,34 → 0,65, shuffle a 120 BPM 0,69 → 0,71 (error medio 20 → 11 ms), canción recta igual
    (0,65).
  - Banco (0.8.6-soft frente a 0.8.6): 69,64 frente a 69,65. Knights of Cydonia +2,2, Satch Boogie +1,0,
    Heart Shaped Box −1,8, You Really Got Me −1,9. Sin ganancia: sigue apagado.
  - Casos de prueba con shuffle en `desarrollo/pruebas/sintetico.py`.
- **0.8.6** (roadmap 0.8, paso 0 y B6, más mantenimiento):
  - `--separation mdx|demucs` elige el separador para una tanda. Banco: `banco.py run --separation demucs` y
    `medir_demucs.bat` (resultado con la etiqueta `<versión>-demucs`), para el experimento del separador (B8).
  - B6: `fingering = hand` (o `--fingering hand`, también en Ajustes) elige cuerda y traste siguiendo la
    posición de la mano, un dedo por traste: mover la mano cuesta, estirar más de cuatro trastes cuesta y las
    cuerdas al aire son gratis en posiciones bajas. Las anclas salen de las mismas posiciones de mano.
    Apagado por defecto (`auto` = `classic`) hasta compararlo en el banco con la 0.8.5. Banco (0.8.6-hand):
    cuerda/traste 0,611 → 0,583, con demasiadas cuerdas al aire; sigue apagado. `banco.py fingering`
    (`digitacion.bat`) vuelve a digitar las notas de una medida con muchos costes de mano en minutos, y la
    cuerda al aire en posiciones bajas tiene su propio coste (`MANO_AIRE`). Costes calibrados con
    IDMT-SMT-Bass-Single-Track: cuerda/traste 0,77 clásica → 0,90 por mano (cuerda al aire 1,0, cruce de
    cuerdas 0,3); sigue apagado hasta que el banco lo confirme con los arreglos oficiales. `banco.py idmt`
    acepta la carpeta del zip de Zenodo tal cual y encuentra su audio para `--notes`.
  - B6 activado por defecto: con los arreglos oficiales del banco (las notas de la 0.8.4 digitadas de nuevo)
    cuerda/traste pasa de 0,612 a 0,744 y mejora en 17 de 20 canciones. `fingering = auto` es ahora `hand`;
    `classic` mantiene la de antes.
  - Mantenimiento (revisión de Deluxe – Gigante): CREPE subía una octava algunas notas muy graves (44 Sol1
    escritos como Sol2, en la cuerda Sol al aire en vez del traste 3 de la Mi). Nueva opción
    `crepe_octave = pyin` (o `--crepe-octave pyin`, también en Ajustes): si CREPE y pYIN no coinciden por una
    octava justa, se queda la de pYIN. En Gigante, notas con el tono del bajo real: 82 % → 89 %. Apagada por
    defecto (`auto` = `crepe`) hasta medirla en el banco (`banco.py run --crepe-octave pyin`).
- **0.8.5**: afinación. Drop C# se prefiere a C# estándar cuando están cerca: en el
  banco, C# estándar ganaba por poco en Stone y Heart Shaped Box, las dos en Drop C# en el juego (Hypnotize
  sigue saliendo en C# estándar: ahí gana con mucha diferencia).
- **0.8.4**: afinación. pYIN apenas oye las notas más graves, así que canciones en
  Drop C# salían en Eb o Drop D con muchas notas subidas de octava (Stone: 333 de 721 en el banco). Ahora, si
  las notas finales tienen al menos un 3 % por debajo de la nota grave repetida, compiten también las
  afinaciones que llegan a ellas. El diagnóstico guarda además cuánto más fuertes son los graves en un canal
  (`graves_izq_menos_der_db`), para ver con el banco si distingue las mezclas antiguas con el bajo a un lado.
- **0.8.3**:
  - Instalador: si encuentra una sola carpeta `dlc` de Rocksmith, al pulsar Intro la elige, así las canciones
    salen directamente en el juego (0 = carpeta `psarc` de auto-cdlc). Si hay varias, Intro sigue dejando la
    carpeta `psarc`.
  - Los archivos sin artista en las etiquetas ni en el nombre (`Seaside Rendezvous.mp3`) salían como
    "Desconocido": ahora el artista se busca en internet por título y duración (±3 s) al procesar la canción, y
    solo se usa si un artista gana con claridad (Queen en Seaside Rendezvous; Good Company sigue como
    "Desconocido": hay demasiadas versiones de la misma duración). El informe avisa de que se ha buscado; la
    respuesta se guarda en `artists_found.json`.
  - Canciones que salían "sin bajo" aunque se oye (Blitzkrieg Bop de los Ramones en el banco): antes de
    rendirse se separa cada canal estéreo por su lado y se queda el bajo más fuerte. Solo tardan más las
    canciones que se iban a saltar.
- **0.8.2**: la interfaz ya no parece colgada mientras arranca.
  - `auto-cdlc.bat` (y `.sh`) dice qué está haciendo antes de abrir la ventana: comprobar si hay versión
    nueva y luego abrir.
  - La ventana aparece enseguida; las canciones procesadas y la carpeta `input` se leen por detrás, con una
    línea abajo que dice qué está leyendo y por dónde va (p. ej. "Leyendo las canciones procesadas…
    191/301"). Desaparece cuando las listas están completas.
  - Banco: el archivo de resultados guarda el diagnóstico de cada canción (afinaciones candidatas, ataques,
    niveles, fiabilidad).
- **0.8.1**: afinación y banco.
  - BEAD vuelve a usarse solo cuando la nota más grave de la canción es Si (o con `five_string = yes`), como
    en la 0.6. Desde la 0.7 competía siempre que una canción bajaba de Mi, y en el banco ganó en tres
    canciones cuyos arreglos oficiales van en Drop C# o Eb (Stone, Hypnotize, Say It Ain't So), así que su
    cuerda y traste salían todos mal.
  - Banco: cuerda y traste se comparan por la posición que da el mismo sonido, con la afinación y el desvío
    en cents de cada lado (una grabación un semitono baja se escribe un traste más allá). Si auto-cdlc no
    procesa ninguna canción, `medir.bat` lo dice; `puntuar.bat` se salta las medidas que dejaron la carpeta
    vacía.
- **0.8.0**: notas repetidas.
  - Las notas que se vuelven a pulsar mientras la cuerda aún suena (La-La-La-La) salían como una sola nota
    larga: en el banco, Paint It, Black tenía 186 notas donde el juego tiene 701. Ahora las puede partir la red de
    ataques de madmom, además de la comprobación de energía. Solo parte notas ya encontradas, así que no añade
    notas en los silencios. En las canciones sintéticas de prueba, la F1 de ataques pasa de 0,72–0,86 a
    0,93–0,99, y de 0,53–0,57 a 0,84–0,91 cuando el bajo toca ligado (bajo solo; en stems sintéticos separados
    empata con librosa). Clave nueva `onset_detector` y opción `--onset-detector`: `auto` (por defecto, de
    momento librosa como antes), `mixed` o `neural`. Se activará por defecto cuando el banco demuestre que es
    mejor en canciones reales.
  - Banco: `medir.bat` mide con `mixed`; columna nueva `repeat`, la parte de las notas repetidas oficiales
    que hemos encontrado.
  - Canciones sintéticas de prueba: tres casos nuevos con notas repetidas ligadas y el bajo comprimido.
  - Incluye también los cambios del banco de la 0.7.2, que no se publicó:
- **0.7.2**: banco de evaluación.
  - Los tonos se comparan como suenan (la nota de cada lado más su desvío en cents): una grabación algo
    desafinada respecto a A440 puede quedar escrita a un semitono en cada lado y estar bien.
  - La tabla de puntuaciones enseña la afinación de cada canción cuando no es la oficial, y dice por qué una
    canción no tiene resultado (sacado del registro de la tanda).
  - `puntuar.bat` vuelve a puntuar la última medida en un minuto, sin procesar nada.
- **0.7.1**: arreglos del banco de evaluación.
  - Se encuentran también las instalaciones de Rocksmith en una carpeta llamada "Rocksmith 2014" (con espacio)
    (instalador, **Buscar Rocksmith…** y el banco).
  - Banco: ahora ve todas las canciones del disco del juego (no tienen clave DLC y solo se leía una de ellas),
    mira todos los `songs.psarc` que encuentra y usa el que tiene las canciones del banco, acepta un
    `songs.psarc` arrastrado encima de `preparar.bat` y guarda la lista de canciones encontradas. El cdlc-pack
    de Windows trae ahora las herramientas de audio que hacen falta para sacar canciones (`ww2ogg`, `revorb`).
- **0.7.0**: roadmap de la 0.7 (medir y ganancias rápidas).
  - Afinación BEAD (B estándar): ahora compite con las afinaciones drop y las bajadas siempre que la canción
    baja de Mi, y decide la digitación. Clave nueva `five_string`: con `yes`, esas canciones salen siempre en
    BEAD, que un bajo de 5 cuerdas toca en sus cuatro cuerdas graves sin reafinar. Las notas que hay que
    mover de octava para que quepan cuentan ahora en contra de una afinación.
  - Índice de jugabilidad en `informe.txt` y `diagnostico.json`: notas por segundo y cambios de posición de
    la mano por segundo en cada frase, las frases exigentes y una sugerencia de usar el arreglo
    simplificado cuando hay muchas. Dice también cuántas de sus notas salen de partir notas repetidas.
  - Mapa de confianza por compás: los avisos de fiabilidad compás a compás (pulso dudoso, tiempo 1 dudoso,
    compás irregular, notas fuera de la rejilla, tono poco claro), en la lista de `informe.txt` con su minuto
    y en la interfaz como un mapa de colores, un cuadro por compás.
  - Versión sin bajo: con `no_bass_version = yes` (o `--no-bass-version yes`), cada canción trae además un
    segundo `.psarc`, "Título (sin bajo)", con la misma tablatura sobre la canción sin su bajo, para tocar
    con el grupo. Para canciones ya procesadas, `--regenerate … --no-bass-version yes|no` (o la **e** de la
    interfaz) la añade (volviendo a separar el audio) o la quita.
  - Banco de evaluación para el desarrollo (`desarrollo/banco`, `preparar.bat` y `medir.bat`): saca del
    `songs.psarc` del juego 20 canciones que trae Rocksmith 2014, con su arreglo de bajo oficial y su audio,
    las procesa y puntúa una versión contra esos arreglos (notas, cuerda y traste, técnicas, compases), con un
    número por canción y un total. Todo se queda en tu ordenador. cdlc-pack sabe ahora listar y sacar los
    arreglos de bajo de un `.psarc` (`--listar`, `--extraer`).
- **0.6.0**: Linux y macOS (beta).
  - Linux (x86_64, Rocksmith con Steam/Proton, Wwise con Wine) y macOS en beta (Apple Silicon, macOS 14+,
    `.psarc` de Mac): `install.sh` / `process.sh` / `auto-cdlc.sh` (`.command` en Mac), bibliotecas de Steam
    y Wwise encontrados en sus sitios habituales, y actualización automática como en Windows. Un zip por
    sistema en cada versión; cdlc-pack se compila solo para cada sistema.
  - Informe de instalación: al terminar la instalación (o si falla) puedes enviar un informe anónimo con el
    sistema, las versiones y lo que se ha encontrado, para arreglar problemas de instalación en otros PCs.
    Una tanda que sale mal entera (ningún .psarc, todas las canciones con error, un cierre inesperado)
    también lo envía, con el mismo permiso que los resultados de las canciones.
  - `--rebuild` funciona sin Wwise en canciones con el audio ya convertido.
  - cdlc-pack solo se vuelve a descargar cuando cambia de verdad.
- **0.5.6**: pantalla de Tanda: un filtro (tecla `/`) y una vista **Solo marcadas** (tecla `m`); Todas /
  Ninguna / Solo nuevas / Invertir actúan sobre las que se ven, y mientras corre una tanda solo salen sus
  canciones.
- **0.5.5**: pantalla de Tanda nueva en la interfaz: canciones de `input` y sus subcarpetas agrupadas por
  artista y álbum, casillas (una canción, un disco o un artista entero; todas, ninguna, solo nuevas,
  invertir), resumen de lo que se va a procesar y progreso en directo con cómo acaba cada canción. Marcar
  una ya procesada la repite (desaparece el interruptor de repetir).
- **0.5.4**: a partir de los resultados enviados estos días.
  - Pulso más estable: cuando el detector de pulso baja a la mitad de tempo en un tramo (un "half-time",
    un final que se apaga) o sube al doble, se añaden o se quitan los beats que sobran o faltan, para que
    los compases y la rejilla de semicorcheas sean los mismos en toda la canción.
  - Mejores nombres en descargas de YouTube: nombres de canal ("… Official YouTube channel", "VEVO"), el
    artista repetido al principio del título, comillas, "Official Video" sin paréntesis, "(MP3_320K)" y un
    "álbum" que solo es el título del vídeo; así se encuentran más a menudo la letra y la portada.
  - Los títulos con caracteres que el formato .gp5 no admite (polaco, japonés…) ya no hacen fallar la canción.
  - En inglés, las canciones sin artista van como "Unknown" en vez de "Desconocido".
- **0.5.3**: `auto-cdlc.bat` también busca versión nueva antes de abrir la interfaz (hasta ahora solo lo
  hacía `process.bat`).
- **0.5.2**: ordenar y filtrar, elegir la carpeta de Rocksmith y arreglos.
  - La lista de canciones de la interfaz tiene columnas Artista, Álbum y Canción: pulsa una cabecera
    para ordenar por ella (otra vez para invertir) y escribe en el filtro (tecla `/`).
  - Busca todas las instalaciones de Rocksmith 2014 del PC (bibliotecas de Steam y un repaso rápido de los
    discos locales) y deja elegir a qué carpeta dlc van los .psarc, o Intro para la carpeta psarc de
    auto-cdlc. Se hace al instalar, con **Buscar Rocksmith…** en los ajustes de la interfaz o con
    `process.bat --find-rocksmith`.
  - Dos grabaciones de la misma canción (estudio y directo, una regrabación) ya no se pisan: la segunda
    lleva el álbum en el título, la clave del DLC incluye un resumen de artista, álbum y título, y un mp3
    se da por procesado por su nombre y tamaño, no solo por el nombre. Las canciones de versiones
    anteriores que comparten clave salen al empezar cada tanda; regenerar una lo arregla.
  - Wwise 2024 y posteriores se detectan y se saltan (las herramientas de Rocksmith solo aceptan de la
    2019 a la 2023): si hay varias, se usa una válida; si solo hay una nueva, un mensaje claro dice que
    se instale la 2023.1.
  - `--rebuild` sin carpetas crea los .psarc de todas las canciones que se quedaron sin él.
  - Se quitan los caracteres invisibles de las etiquetas (una marca BOM al principio del título, espacios
    de ancho cero), que hacían fallar la canción con "'charmap' codec can't encode character". Lo que se
    muestra en la consola ya tampoco puede hacer fallar una canción.
- **0.5.1**: interfaz de texto y retoques sin volver a analizar.
  - `auto-cdlc.bat` abre una interfaz al estilo de Midnight Commander con tres pestañas: canciones
    procesadas (informe, retocar, recompilar, abrir carpeta, oír clics y A/B), tanda (elegir canciones de
    `input`, ajustes y lanzarla) y ajustes (`config.txt`).
  - `--regenerate` cambia tono, púa, velocidad de scroll, arreglo simplificado o dificultad inicial de una
    canción procesada en segundos. Cada canción guarda ahora su análisis en `analisis.json`; las de
    versiones anteriores solo pueden cambiar tono, púa y velocidad.
  - Opciones de tanda que se saltan las preguntas: `--tone`, `--pick`, `--scroll`, `--simple`,
    `--start-difficulty`, `--send`.
  - Nueva opción `separation_model`: `demucs` como alternativa al separador del bajo de siempre, para
    canciones con el ritmo mal.
  - Los tonos predefinidos se llaman en inglés (`clean`, `clean_pick`, `overdrive`, `distortion`, `fuzz`).
- **0.5.0**: los nombres que ve el usuario pasan al inglés, y los antiguos se siguen entendiendo.
  - Carpetas `input`, `output`, `models`, `tools`, `pending_uploads`; `process.bat` e `install.bat`;
    `config.txt` con claves y valores en inglés; opciones `--force`, `--no-questions`, `--no-update`,
    `--no-psarc`, `--offline`, `--rebuild`, `--output`; script `auto_cdlc.py`; registros `log_*.txt`.
  - Las instalaciones existentes se convierten la primera vez: se renombran las carpetas (juntando su
    contenido), `configuracion.txt` pasa a `config.txt` (queda copia en `configuracion.txt.bak`) y se borran
    los archivos que ya no se usan.
  - `procesar.bat` e `instalar.bat` se quedan como atajos; las claves, valores y opciones en español siguen
    funcionando.
  - `install.bat` pregunta el idioma y deja la configuración, la comprobación de Wwise y la carpeta `dlc` de
    Rocksmith al propio programa.
  - Comentarios en inglés en el código de configuración, tandas, empaquetado, envíos y actualizaciones.
- **0.4.3**: la descarga de la actualización reintenta y, si no llega al servidor de código
  de GitHub, usa el paquete para Windows adjunto a la release. Los resultados que no se pueden enviar (p. ej.
  por los bloqueos de IPs de Cloudflare en España en días de fútbol) se guardan en `envios_pendientes` y se
  mandan en la siguiente tanda. Nueva opción `--reempaquetar` (`--rebuild`): vuelve a crear el `.psarc` de
  canciones ya procesadas tras retocar sus XML a mano, sin analizar otra vez el audio.
- **0.4.2**:
  - La estimación de tiempo antes de empezar se muestra en horas, minutos y segundos (por ejemplo,
    "unos 20 min 48 s (5 min 12 s por canción)").
  - Wwise se encuentra en cualquier unidad: por `WWISEROOT` aunque la carpeta no lleve el año, y la clave
    `wwise` acepta la carpeta de Wwise además de `WwiseConsole.exe`. Si falta, avisa antes de empezar.
  - Las canciones que terminan sin `.psarc` se cuentan y se listan aparte en el resumen final, con el
    motivo, en vez de parecer un "OK" normal.
  - Los beats se detectan mientras se separa el bajo, a la vez: en los resultados recibidos era más o menos
    un cuarto del tiempo de cada canción.
  - Cada canción lleva una fiabilidad (alta, media, baja) con los motivos (pulso inestable, tiempo 1 dudoso,
    muchos compases irregulares, notas fuera de la rejilla, tono del bajo poco claro). Sale en su línea y en
    una lista de "conviene revisar" al final.
  - Las canciones sin bajo ya no son un error: se marcan "sin bajo" y se saltan en las tandas siguientes
    (salvo con `--forzar`).
  - Los nombres de archivo tipo "Artista - Disco - 08 - Título" (sin etiquetas) dan título "Título" y disco
    "Disco"; se quitan el número de pista inicial y coletillas como "(Official Video)" o el id de YouTube.
  - El diagnóstico guarda dónde caen las notas dentro de cada tiempo, para estudiar swing y tresillos.
  - Cuando el tiempo 1 es dudoso, los compases se corren para empezar en el tiempo en el que más cambia de
    nota el bajo (suele cambiar con el acorde, en el 1).
  - Al final de cada tanda ofrece sacar sus archivos de `entrada`: los procesados a `entrada\procesadas` y
    los que dieron error o no tenían bajo a `entrada\descartadas`. No se borra nada y por defecto es que no.
- **0.4.1**:
  - En la pregunta de enviar resultados, Intro equivale a "sí". Si nadie contesta (tanda desatendida),
    no se envía nada.
  - Las herramientas de desarrollo (servidor de envíos, script de descarga y banco de pruebas) pasan a
    `desarrollo/`: siguen en el repositorio pero ya no van en el paquete ni en las actualizaciones.
  - Servidor de envíos: aviso opcional por Telegram de cada canción recibida. El script de descarga pide
    el token sin mostrarlo, porque escrito en la línea de comandos se rompía con `&` o `%`.
- **0.4.0**:
  - Interfaz en español e inglés: `instalar.bat` pregunta el idioma (`idioma` en `configuracion.txt`) y
    menús, preguntas, avisos, informes y registro salen en ese idioma. `configuracion.en.txt` es la
    plantilla con los comentarios en inglés.
  - Actualizaciones: al empezar busca si hay una versión nueva y ofrece instalarla sin pasar por GitHub.
    No toca la configuración, las canciones ni los modelos; añade las opciones nuevas a
    `configuracion.txt` y vuelve a lanzar el programa. `buscar_actualizaciones`, `--sin-actualizar`.
  - Envío voluntario de resultados (diagnóstico, informe y tablatura; nunca audio ni letra; sin rutas
    personales) a un servidor propio en Cloudflare Workers + R2. Se pregunta en cada tanda
    (`enviar_resultados`). Código del servidor y script de descarga en `desarrollo/` (solo en el repositorio).
- **0.3.0**: primera versión publicada, ahora como **auto-cdlc**.
  - Documentación nueva en inglés y español: README, guía de instalación, guía de uso, funcionamiento por dentro y licencias
    de terceros.
  - El instalador descarga `cdlc-pack` si no está, comprueba Wwise y ofrece dejar los `.psarc` en la
    carpeta `dlc` de Rocksmith.
  - `cdlc-pack` pasa a ser un único ejecutable que se publica en las *releases*.
  - El banco de pruebas sintético va en `pruebas/`.
  - Licencia MIT.
- **0.2.9.1**: la pregunta de reintentar las que fallaron va primero; si dices que no, sus discos ya no
  se preguntan ni salen en el resumen.
- **0.2.9**: antes de empezar mira qué hay pendiente en `entrada` frente a `salida` y lo agrupa por
  artista > disco (etiquetas; si no hay, consulta en internet). Pregunta la dificultad inicial y el arreglo
  simplificado de la tanda, si reintentar las que fallaron antes, y el tono y la púa de cada disco (Intro = lo
  de configuracion.txt o lo elegido la última vez para ese disco, guardado en `salida/ajustes_discos.json`).
  Resumen con tiempo estimado y confirmación. Si nadie contesta en `espera_preguntas` segundos (60) arranca
  sola con los valores por defecto. `--sin-preguntas` para no preguntar nada.
- **0.2.8.1**: `velocidad_scroll = auto 1.3` ajusta la velocidad de las notas al tempo de cada canción (1.3 a
  120 BPM, proporcional, entre 0.9 y 2.2). El informe dice la que se ha usado.
- **0.2.8**: compases ternarios: si la canción va en 3 (3/4, 6/8, zambas, valses) se escribe entera en 3/4
  en vez de 4/4 con decenas de compases "irregulares", y en esas canciones se aprovecha Beat This! aunque cuente
  al doble. Segundo arreglo simplificado ('Alt. Bass', opción `arreglo_simple`, por defecto una nota por tiempo,
  con su propia DD). Letra en pantalla desde LRCLIB si está con la misma duración (opción `letra`, sincronizada
  por líneas). Nueva opción `velocidad_scroll`. Beat This! sustituye a madmom a partir de un 3 % de pulsos
  inestables (antes 5 %). cdlc-pack recompilado para verificar también la letra.
- **0.2.7**: sonido del bajo en el juego (ampli y pedales) según la canción. Nueva opción `tono_bajo` en
  configuracion.txt: `auto` usa el tono oficial de Rocksmith si la canción o el artista tienen DLC oficial (base de
  1.611 tonos de bajo de DLC Builder, se baja sola la primera vez) y si no, limpio (o limpio brillante con púa).
  También se puede fijar `limpio`, `limpio_pua`, `saturado`, `distorsion`, `fuzz` o el nombre de un tono oficial.
  El informe de cada canción dice qué tono lleva. La detección automática de distorsión en el audio aún no se aplica:
  sus medidas se guardan en el diagnóstico para calibrarla.
- **0.2.6**: pulso más estable y más rápido. Los huecos donde el detector de beats se callaba (y salían compases de 6/4 o tempos
  absurdos) se rellenan, y los beats dobles se quitan. Si madmom salta de tempo y Beat This! cuenta igual, se usan los beats
  de Beat This!. La red de compases de madmom solo se calcula cuando hace falta (la fase de pulso pasa de ~160 s a ~50 s).
  Las frases ya no empiezan siempre en el compás 1: se prueba a desplazarlas 0-3 compases y se elige el corte que más
  repeticiones encuentra (más progreso compartido entre estribillos).
- **0.2.5.2**: si las etiquetas traen el álbum, la carátula y el año salen de ESE disco (búsqueda artista +
  álbum) y el nombre del disco es el de tus etiquetas. Solo si no se encuentra se busca por la canción.
- **0.2.5.1**: ritmo más fiel: cada nota se coloca desde el pico de su ataque y no desde el inicio
  "retrocedido", que a veces caía muy atrás y adelantaba la nota una semicorchea (al "a" del tiempo
  anterior). En "Mi furia paranoica" las notas fuera de su sitio bajan del 19 % al 7 %. Los empates de tono
  se resuelven con las notas que usa la propia canción (respeta modos como el mixolidio).
- **0.2.5**: DD más parecida a la de las canciones oficiales: hasta 10 niveles por frase, empezando con
  una nota cada dos compases. Cada paso rítmico entra primero en los compases impares de la frase y luego
  en todos (como el DDC de la comunidad). Con `dificultad_inicial` se quitan los niveles más fáciles.
- **0.2.4.2**: arreglado el corte de notas repetidas de la 0.2.4, que inventaba notas en los silencios (la
  cola de una nota apagándose se tomaba por un golpe nuevo; en "Rostro de actriz" eran ~130 notas
  fantasma, casi todas en las cuerdas Re y Sol). Cuando CREPE y pYIN discrepan en un semitono, gana la
  nota que está en la tonalidad de la canción (se estima sola).
- **0.2.4.1**: Beat This! se ejecuta una sola vez por canción (antes dos: el paso de compases tardaba el
  doble). Cuando Beat This! cuenta a mitad de tempo también se usa su tiempo 1, y si madmom salta entre
  tempos se usan sus beats. Las canciones sin bajo (lo separado es casi silencio) se saltan con un aviso
  en vez de inventar una tablatura. Las frases repetidas se reconocen con una semicorchea de margen.
- **0.2.4**: tres motores nuevos. (1) Las notas repetidas (La-La-La-La) que salían como una sola nota
  mantenida se cortan donde el bajo vuelve a pulsar (`partir_repetidas`, `umbral_reataque_db`).
  (2) El tono de cada nota sale de CREPE (`tono_crepe`). (3) El tiempo 1 sale de Beat This! cuando
  cuenta el mismo pulso que madmom; su modelo (81 MB) se descarga solo la primera vez a `modelos\`
  con comprobación de huella, o puedes copiar ahí `beat_this-final0.ckpt`.
- **0.2.3.2**: carátula, álbum y año salen siempre del mismo disco (antes podía salir la portada del
  disco original con el nombre y el año del recopilatorio que traían las etiquetas).
- **0.2.3.1**: `dificultad_inicial` en `configuracion.txt`: la DD propia empieza con ese % de notas de cada
  frase (por ejemplo 60) y sube en cinco escalones hasta la completa.
- **0.2.3**: arreglado un corrimiento de toda la tablatura una semicorchea en algunas canciones (las notas
  del tiempo y del "y" caían en la "e" y la "a"). Las frases repetidas se reconocen aunque la
  transcripción no salga idéntica, así comparten progreso de verdad. Etiquetas de descargas de YouTube
  ("ArtistaVEVO", "(Videoclip)") limpiadas; espacios dobles en títulos; el álbum toma la grafía de la tienda.
- **0.2.2.1**: arreglada la DD propia: faltaban los niveles de referencia de cada frase, y el juego daba
  100 % de dominio y puntuaba solo sobre las notas del nivel más fácil.
- **0.2.2**: dificultad dinámica propia (`dificultad = propia`): cinco niveles iguales en toda la canción
  (una nota por compás, por medio compás, por tiempo, por corchea y completa), frases de 4 compases y
  las repetidas comparten progreso. Se puede volver a la de DLC Builder o quitarla (`dlcbuilder`, `ninguna`).
- **0.2.1.1**: artista y título desde las etiquetas ID3 del mp3 (si son válidas); la carpeta de salida
  se llama `Artista - Título` aunque el archivo se llame "01 - pista.mp3".
- **0.2.1**: diagnóstico completo de cada canción (`diagnostico.json` en su carpeta y una sección
  DIAGNÓSTICO al final del registro, también en los errores); el compilador comprueba el psarc
  recién hecho (niveles de DD, frases, notas). Arreglados: compases irregulares falsos al final,
  textos con acentos rotos ("EdiciÃ³n"), acentos perdidos en el nombre del psarc y carátulas de "EP"
  o "Imprescindibles".
- **0.2.0.2**: el *Tuning Pitch* solo cambia con desvíos de 30 cents o más (`umbral_cents`).
- **0.2.0.1**: la carátula, el álbum y el año salen del disco original y no de recopilatorios ni directos.
- **0.2.0**: compilación automática a `.psarc` (sin abrir DLC Builder) a una carpeta propia, configurable
  en `configuracion.txt`. Carátula, álbum y año desde iTunes/Deezer.
- **0.1.3.2**: registro general de cada tanda.
- **0.1.3.1**: minuto de cada compás irregular en el informe; textos al día.
- **0.1.3**: XML del arreglo y proyecto de DLC Builder generados directamente; ya no hace falta EOF.
- **0.1.2**: compases irregulares detectados compás a compás.
- **0.1.1.x**: afinación automática, referencia en cents, índice de púa (umbral 7 dB) y correcciones
  (tempos rápidos, falsos Eb/B, canciones que empiezan a mitad de compás).
- **0.1.0**: primera versión.
