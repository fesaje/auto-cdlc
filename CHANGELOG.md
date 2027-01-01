# Changelog

**English** | [Español](CHANGELOG.es.md)

Up to 0.2.9.1 the project was called **cdlc-bajo** and its versions were numbered 1.x and 2.x (2.9.1 is
0.2.9.1). The git history keeps the code of versions 0.1.0, 0.1.1, 0.1.1.1, 0.1.3.1, 0.2.3, 0.2.3.2, 0.2.4,
0.2.5, 0.2.5.1, 0.2.5.2, 0.2.7, 0.2.8.1, 0.2.9 and 0.2.9.1. Those before 0.2.9.1 only contain the text
files: code, configuration, README and installers.

- **Unreleased** (roadmap D1, R1, S1 and Q1 to Q34, 29-12-2026 to 1-1-2027).
  - MuScriptor's bass is now **only an option**: `bass_notes = auto` means `own` (auto-cdlc's notes), also on the songs with the
    MuScriptor guitar, which took its bass in 1.0.3 and 1.0.4. It scores better on average on the bench, but it can leave long
    stretches without a single note. To have it as before, `bass_notes = with_guitar` (`config.txt` or Settings). Songs already
    made don't change.
  - **Viewer: go to a time** (roadmap Q3). **t**, then the time as the game shows it (`2:14`), and the cursor goes to the
    nearest bar. The silence at the start is counted. The top line shows the time of the cursor's bar.
  - The author of the `.psarc` files is now `auto-cdlc` (it was the program's old name), also on the songs already made, when they
    are regenerated (roadmap Q7). And a **regenerated** `.psarc` **keeps its date**, so retouching songs doesn't shuffle a folder
    sorted by date. New songs, and those processed again, have their own.
  - **Retouch several songs at once** (roadmap Q2). In Songs, **Space** ticks a song and **d** its whole album; with songs ticked,
    **e** applies the same changes to all of them. What you don't touch stays as each one has it, one that fails doesn't stop
    the rest, and there is a summary at the end.
  - **The second best tuning, one click away** (roadmap Q8): when more than one was in the running, Retouch has a button with the
    one that came second, for the songs where the first one is wrong.
  - **Fewer notes** (Q6), in Retouch, in the batch retouch and as `--regenerate --fewer-notes yes|no|count`: joins the notes in a row with
    the same pitch and no gap between them. It says first how many it would join, it is off by default, and turning it off gives back
    exactly the tab there was. New songs keep which notes come from splitting a long one, and only those are joined.
  - **From the mp3 to the game** (Q5): with `psarc_folder` empty, if Rocksmith's dlc folder is found after a batch, the interface offers to use
    it and to copy the songs it doesn't have. It always asks, checks each copy's size, and never overwrites, moves or deletes anything.
    `--find-rocksmith` offers the copy too.
  - Bench (development only): `muscriptor --stage d1` measures another transcriber, Dettato 2.0.1, on the guitar of six development
    songs, with the gates written before the data. On its own it scores 53.3 at best against MuScriptor's 58.5, and its agreement
    doesn't tell right notes from wrong ones well enough (AUC 0.68, with a gate of 0.80). Closed. Nothing changes in the program.
  - Bench (development only): `muscriptor --stage r1` measures Riley's guitar model (hf_midi_transcription) in the same way as
    Dettato. On its own it scores 37.8 against MuScriptor's 58.5, and as a second opinion it reaches an AUC of 0.65, with a gate of
    0.80. Closed. Nothing changes in the program.
  - Bench (development only): `muscriptor --stage s1` measures a guitar with only the notes that MuScriptor and Riley agree on, on
    the other 14 development songs. 66 of each 100 notes written are right, instead of 48, but the chords fall by half (`ch_f` 0.50
    to 0.24) and 29 % of the official notes are left in a gap. It doesn't pass. Nothing changes in the program.
  - Bench (development only): `muscriptor --stage q1` measures MuScriptor's bass with our notes where it goes quiet for 4 s or more, with the
    gate written before the data. It passes on the development songs (+0.9 points) but validation doesn't confirm it: only 30 of each 100
    notes put there are right, with a gate of 50. Closed. Nothing changes in the program.
  - Bench (development only): `learn --stage q9` compares the pick the program detects with the official arrangements'. It doesn't tell a pick from
    fingers (AUC 0.44, with a gate of 0.80; right in 23 of 45 songs). Nothing changes in the program.
  - Bench (development only): `learn --stage q31` learns from the official charts which of our bass notes are right. **It passes**: leaving out the
    doubtful ones, the bass score goes up 2.8 points in the 45 songs that decide and in the 71 that confirm, with artists never seen while
    learning. Three in ten notes go, some good repeated ones among them. Nothing changes in the program yet.
  - Bench (development only): `learn --stage q32`, `q33` and `q34` learn the costs of the hand, the tuning and the pick from the same charts. None
    passes: string and fret +0.029 (gate 0.03), 3 tunings put right but 1 spoiled (gate: none), pick AUC 0.27 (gate 0.80). Closed.
  - Bench (development only): `muscriptor --stage q15` asks FiloBass, on the bass stem, about our bass notes. It doesn't pass, by little (AUC 0.789,
    gate 0.80): closed. MuScriptor medium (Q17) wasn't measured: its licence has to be accepted first.
  - Bench (development only): `muscriptor --stage q16` lets Guitab choose the string and fret of MuScriptor's guitar notes. It doesn't pass: 66.0 % in
    place against 68.9 % with the program's own fingering (gate 72 %). Closed.

- **1.0.4** (roadmap K0, K1, G2, J4, J7, L2 to L4, M0 to M5, N1 to N5, P1 to P3, B2 and G2, 23 to 28-12-2026; L1, 01-01-2027).
  - **Choose the tuning yourself** when the one detected is wrong: **e** (Retouch) > Tuning, or `--regenerate … --tuning E`
    (`Eb`, `"Drop D"`, `D`…). It takes seconds: the same notes go to other strings and frets, and those that don't fit go up
    an octave. `auto` gives back exactly the tab there was. Viewer corrections are kept.
  - **Your own lyrics**: a synced `.lrc` file next to the song, with the same name, is used instead of LRCLIB's, also offline.
    For songs already processed, **e** (Retouch) > Lyrics or `--regenerate … --lyrics own|online|no`.
  - Fixed: the game sorted bands with "The" under T. Now The Waterboys are under W. Songs already made get it with any
    `--regenerate` (`--regenerate all` does them all); their `.psarc` keeps its name, so none is repeated.
  - If Wwise is missing, the interface says so when you press Start, and lets you cancel or go on without a `.psarc`; the
    console says it again right before "Start?". It used to appear only on opening the program, and some people analysed
    songs they couldn't play.
  - Fixed: a WAV renamed to `.mp3` with an ID3 tag in front couldn't be opened ("invalid start code ID3 in RIFF header").
    The tag is now skipped, and the artist and title are read from it.
  - New option `long_lead_in` (`config.txt`, Settings and `--long-lead-in`; `yes` by default): if the first bass note
    comes before second 8, silence is added so that it comes at second 10. The notes stay in time with the music. Only for
    songs processed from then on. With `no` they start as soon as before.
  - MuScriptor guitar: new option `guitar_join_anchors` (`config.txt` and Settings; experimental, `yes` by default). With
    `yes` the hand stays where it is while the frets played fit under four frets, instead of moving with almost every
    chord. On the bench there are 62 % fewer hand moves (52 % on the validation songs) with the same notes, chords and
    score. Songs that already have that guitar take it when they are regenerated. If you play guitar, tell
    us whether it feels better; `no` leaves it as before.
  - Fixed: the same song could come out with a few different notes depending on what had been processed before it (the
    random noise CREPE adds had no seed of its own). Now it always gives the same notes.
  - Fixed: where the bass is silent (above all in songs that start with silence) there could be a long note that nobody
    plays. The attack detector heard an attack in the faint noise the separation leaves, and the silence up to the next
    real note passed as one note. On the bench, 124 notes fewer in 67 songs, 11 of them at the time of an official one;
    the score stays the same. Only for songs processed from then on.
  - Bench (development only): `run --songs` measures only some songs. Processing again from the kept stems, without
    separating, was measured too: half the time, but not the same notes (F 0.93 to 0.98, with a gate of 0.99), so it
    isn't in the program.
  - Bench (development only): `muscriptor --stage l4` (`muscriptor_l4.bat`, about 10 minutes; MuScriptor isn't run again)
    checks whether Basic Pitch, or the loudness of the guitar stem, tells MuScriptor's right guitar notes from its wrong
    ones, with the gate written before the data. Measured: neither does (0.66 and 0.53 in development, 0.70 and 0.50 in
    validation, with a gate of 0.80), closed. Nothing changes in the program.
  - Bench (development only): `muscriptor --stage m0`, `m2` and `m5` (`muscriptor_m.bat`, a few minutes, from the caches)
    measure the MuScriptor guitar as the program writes it: 63 % of the official notes it has are on the same string and
    fret (38 % on the validation songs), and 13 % of the right notes heard are lost when written (19 %). Tried with the gate
    written before the data, and none passes: choosing chord shapes by the notes heard, long notes by MuScriptor's lengths,
    lowering the 6th string alone, and telling palm mutes by the sound of the guitar stem. Neither does telling MuScriptor
    which instruments there are, or giving it only the guitar stem (six songs). Nothing changes in the program.
  - Bench (development only): `muscriptor --stage n1` and `n3` (`muscriptor_n.bat`, about a minute, from the caches) say where
    that guitar goes wrong. The notes on another string or fret are mostly in chords, which the official chart plays higher on
    the neck, and in songs with another tuning. No step takes away more right notes than false ones in both sets. Playing the
    major and minor chords of an electric guitar with barres takes the right places from 63 to 70 %, under its gate of 72 %.
    Nothing changes in the program.
  - Bench (development only): `muscriptor --stage n5` says why the tuning isn't the official one on 16 of the 66 songs: the
    bass's is wrong too, half of the times because its lowest notes aren't used. With the right tuning, the notes in the right
    place would go from 38 to 50 % on the validation songs. Nothing changes in the program.
  - Bench (development only): `muscriptor --stage j4` (`muscriptor_j4.bat`, a couple of minutes, from the caches) measures
    that option, with the gate written before the data. It passes in development and in validation.
  - Documentation: the usage guide and the FAQ now say that the MuScriptor guitar works best on songs with a single
    guitar (several at once get mixed in one arrangement) and that it doesn't write bends or other techniques.
  - Bench (development only): `muscriptor --stage k1` (`muscriptor_k1.bat`; MuScriptor isn't run again) splits the guitar
    stem in Lead and Rhythm with Listra92, an open separator, on CPU, and checks which track each guitar note sounds in.
    It also checks whether chords that don't fit one hand are the ones that mix both guitars. Gates written before the
    data. Listra92 is downloaded from its author's page and checked; it isn't in the downloads. Measured: it doesn't
    tell them apart (0.64 in development and 0.72 in validation, with a gate of 0.80), and neither do those chords; closed.
    Nothing changes in the program.
  - Bench (development only): `muscriptor --stage j6b` (`muscriptor_j6b.bat`, minutes; MuScriptor isn't run again) checks
    whether the place of a guitar note in the stereo image, or its register among the other guitar notes, tells Lead notes
    from Rhythm ones, with the criterion written before the data. Measured: nothing separates in development, closed.
    Nothing changes in the program.
  - Bench (development only): `tuning` says how often the bass's tuning isn't the official one and where the right one gets lost, now
    also with 49 songs of the game's `rs1compatibilitydisc_p.psarc`. It is wrong on 28 of 116 songs, for different reasons: none
    explains half of the failures, so no fix is tried. Nothing changes in the program.
  - Bench (development only): `muscriptor --stage b2`, `g1` and `g2` (about a minute each, from the caches), with the gates written
    before the data. Letting MuScriptor's bass choose the tuning too puts 1 of the 3 wrong ones right on the development songs,
    with a gate of 2. A simple guitar, only with the chords on the strong beats, is right as often as the one there is (47 of
    each 100 notes, with a gate of 60). Neither passes. Nothing changes in the program.
  - The README now lists the audio formats it takes: `.mp3`, `.flac`, `.wav`, `.ogg`, `.opus`, `.m4a`, `.aac` and `.wma`.
    Nothing changes in the program.

- **1.0.3** (roadmap J5b and J5c, 22-12-2026).
  - Bass notes from MuScriptor (experimental). Songs made with the MuScriptor guitar now take its bass too, with no
    extra time; the rest keep auto-cdlc's. `bass_notes` in `config.txt` (`auto` = `with_guitar`, `own`, `muscriptor`;
    also in Settings, Batch, Retouch and `--bass-notes`, with `--regenerate` too) changes it. It puts MuScriptor's bass in the tab
    instead of auto-cdlc's, on auto-cdlc's beats, bars and tuning. On songs that already have the MuScriptor guitar it
    takes seconds. On the bench the bass score goes from 73 to 78 (68 to 78 on the validation songs). auto-cdlc's notes
    are kept and `own` gives them back, with the viewer's corrections made on them.
  - Bench (development only): `muscriptor --stage j5b` (`muscriptor_j5b.bat`, minutes, from the MuScriptor caches already
    kept; no audio opened) tries MuScriptor's bass as a third opinion on our bass notes, in four variants (dropping or
    correcting the notes it doesn't agree with, or using its bass instead of ours), written by the program's own fingering
    and XML code and scored against the official bass, with the gate and the winner's rule written before the data.
    Nothing changes in the program.

- **1.0.2** (maintenance and roadmap F1, 21 and 22-12-2026).
  - MuScriptor set-up: logging in to Hugging Face now goes through the browser, with no token to create or paste. On
    Windows, the login window of 1.0.1 hid everything Hugging Face's tool wrote (an unquoted `>` in its `.bat`), and that
    tool now starts with a menu where a pasted token is lost, so the set-up kept saying "You're not logged in to Hugging
    Face on this PC". The login window, the wizard, the console and the guide now explain the steps
    you see, and the tool's version is recent enough to always show that menu.
  - Bench (development only), roadmap F1: `muscriptor --stage f1` (`muscriptor_f1.bat`, minutes, from the MuScriptor
    caches already kept; no audio processed) runs two diagnostics written before the data. J5: MuScriptor's bass notes
    scored against the official bass next to ours, and whether MuScriptor agreeing with a note of ours tells our right
    notes from our wrong ones (all of them and those of unreliable pitch). J6: on songs with official Lead and Rhythm,
    whether the instrument MuScriptor gives each guitar note tells Lead notes from Rhythm ones. Nothing changes in the
    program.

- **1.0.1** (roadmap G5, phases E0 and E1, and G4: the MuScriptor guitar; maintenance; 17 to 21-12-2026).
  - Guitar accompaniment (experimental): it now says "experimental" in the game too, as its tone's name
    ("Accompaniment (experimental)"); the arrangement order, the DLC key and the `.psarc` name don't change. Songs
    already made get it with any `--regenerate` (`--regenerate all` too). The usage guide, the FAQ, `config.txt` and
    the report now say where it works (strummed open chords) and where it fails (songs built on riffs and power
    chords, and the chord can change on every beat).
  - Bench (development only): two new guitar columns, chord changes per bar and strums per bar, ours against the
    official arrangement, in `guitar`, `chords` and `chordrules`, with their line in the totals.
  - Guitar accompaniment, phase E1 (nothing changes yet: the three rules are off until the bench measures them): the
    bass note on the strong beat can guide the chord's root (H7), doubtful chords can become power chords (H6) and
    chords can change only at the start of a bar or half bar (H1). Bench (development only): `chordrules` tries them
    (H7, H7+H6, H7+H6+H1 and some variants as data), says which pass phase E1's gate and which one wins, and works with
    `--set validation`. The bench now reads `measure="-1"` beats as inside a bar, as Rocksmith does.
  - Bench (development only), guitar models, G4 stage 1: `chords` can now separate the guitar from the mix
    (htdemucs_6s or BS-Roformer SW, both already in auto-cdlc's audio-separator) and recognize chords with BTC (large
    vocabulary, downloaded once and checked), and says which combination beats madmom on the mix by a criterion
    written before the data. All on CPU; nothing changes in the program. Measured: no winner. Stage 2, `muscriptor`
    (`muscriptor.bat`): MuScriptor's guitar notes from the whole song, run apart with uvx on CPU, scored the same way.
    Stage 2b, `muscriptor --hybrid` (`muscriptor_hibrido.bat`, minutes, from what stages 1 and 2 kept): where
    MuScriptor loses chords against madmom, and MuScriptor + madmom mixed two ways (madmom's chord where MuScriptor is
    silent, madmom's root where they differ, and both), with the decision written before the data. Stage 2c, `muscriptor --stage 2c`
    (`muscriptor_2c.bat`, minutes, the same caches): two diagnostics, whether MuScriptor's single notes on official
    chords are notes of the chord (if so, arpeggios become hand shapes) and whether something that doesn't read the
    official chart tells when MuScriptor or madmom is right (if so, a selector between them), with the new gate (`ch_f`
    not below madmom's) written before the data.
  - Guitar (experimental, roadmap G4): a second guitar option, `guitar_accompaniment = muscriptor` (also `--guitar
    muscriptor`, the Guitar choice of the Batch tab, Settings and Retouch): the guitar transcribed by MuScriptor
    (chords with real shapes and single notes fingered on six strings) instead of madmom's chords. On the bench it scores
    49 against the accompaniment's 28 (43 against 16 on the validation songs), but it takes about 15 minutes more per
    song on the CPU, and its weights are for non-commercial use: the first time, `process.bat` asks you to accept their
    licence on Hugging Face and log in there (your token stays on your PC). Off by default. Easier to follow: two notes
    picked at once are written as a single note instead of a two-note chord, very short chord shapes join their
    neighbour, and no chord asks for a barre over a string that rings lower. Bench (development only):
    `muscriptor --stage i8` checks, from the caches, that what the program writes keeps what MuScriptor gives.
  - Clearer batch choice and one-window MuScriptor set-up (interface): The Batch tab starts with **What to make** (Bass only /
    Bass + guitar) and, with the guitar, **Guitar** (MuScriptor / Accompaniment); the summary and the console say what
    each song gets. **Settings > Set up MuScriptor…** checks uv, the Hugging Face session, the licence and a 10-second
    test, marks each step ✓ or ✗ with what to do, opens the pages and Hugging Face's own login window (your token never
    goes through auto-cdlc), and fixes a wrong account or an expired token with **Switch account**.
  - Maintenance: an ffmpeg message with characters from the Windows console's code page (an accented file name or
    tag) no longer breaks the thread that reads it (seen in the bench with `PYTHONUTF8=1`).
  - README: the reliability traffic light in "From mp3 to playing", how good the transcription is on the official
    charts of the game's disc (in Limitations), and the 1 to 5 rating and the call to guitarists in "Helping improve
    it"; screenshots with 1.0, and the 44-second demo video at the top.
  - The game now shows the name of every tuning (D standard, Eb standard, Drop C#…) and groups the songs by it. Until
    now only E standard and Drop D had a name: the bass tuning was written with strings 5 and 6 at E, and Rocksmith
    matches all six against its list, so the song info showed TUNING with nothing next to it (the tuner still asked
    for the right notes). Songs already made get it with `process.bat --regenerate "output\Artist - Title"`, with no
    other option (it changes nothing else and rebuilds the `.psarc` in seconds), or all of them with
    `process.bat --regenerate all`.
  - `--regenerate all` (or `todas`) regenerates every song in `output` with the options given, in one go: a song that
    fails is listed and the others go on, and it ends with how many went fine.

- **1.0.0** (roadmap 1.0, phase C3: the reliability traffic light; 14-12-2026).
  - Each song's reliability (high, medium, low) now shows at a glance, with colour and with bars that read without it:
    `■■■ high`, `■■□ medium`, `■□□ low` (`?` for songs from very old versions). In the **Songs** tab, the **Rel.** column
    sorts the ones worth checking first, and **f** (or the **Rel.** button next to the filter) shows all / medium and low
    / low only / high only; the text filter takes `fiab:baja` or `rel:low` too. In the **Batch** tab, processed songs carry
    the same bars (the batch's own songs get them when they finish), and **f** filters the tree the same way. The song's
    panel says it in words. All read from each song's folder, without analysing again.
  - New `config.txt` key `reliability_mark` (no by default; also in Settings, and `--reliability-mark yes|no` for one
    batch): the songs of medium or low reliability get a short tag at the end of their title in the game, `Title [?]` or
    `Title [??]`. The game still sorts them by the plain title, so they keep their place in the list; the DLC key and the
    `.psarc` name don't change. For songs already processed, in seconds and without analysing again: **Retouch** (key e)
    or `process.bat --regenerate "output\Artist - Title" --reliability-mark yes|no`. The no-bass version never has it.
  - The rating window now opens in the middle of the screen.
  - For the maintainer (`desarrollo/`, not in the downloads): `capturas.py` makes screenshots of the interface with
    invented songs (Songs with the traffic light, Batch, progress, viewer, Retouch, rating), for the documentation and
    the demo video; one more automatic test (`marca_de_fiabilidad`).

- **0.9.5** (roadmap 1.0, phase C2: rate each song from 1 to 5; 14-12-2026).
  - After each song you can rate each arrangement from 1 (bad) to 5 (very good) — the bass and, if the song has one,
    the guitar accompaniment — with a short optional comment. In `process.bat` it is asked after each song of the batch
    (Enter skips, `no` stops asking; with no answer within `question_timeout`, 60 s at most, the batch goes on and
    stops asking); in the interface, a small window opens when each song of the batch finishes (switch **Ask for a
    rating after each song** in the Batch tab), and key **p** in Songs rates a song later. Without a rating nothing
    changes.
  - The rating is kept in the song's folder (`valoracion.json`; processing the song again removes it) and the Songs
    panel shows it. It travels with the song's anonymous results when `send_results` allows it (queued in
    `pending_uploads` if the server can't be reached); a rating given later is sent on its own.
  - The anonymous results of a song with a guitar now carry its guitar tab too, and say whether the guitar
    accompaniment was on.
  - For the maintainer (`desarrollo/`, not in the downloads): the upload server's Telegram notice shows the rating and
    marks the songs with a guitar; `descargar_envios.py` prints a summary of what it downloads (uploads by kind,
    version and installation, failures, reliability, separator, versions that aren't ours, and the ratings).

- **0.9.5** (roadmap 1.0, phase C1: the guitar becomes an experimental *guitar accompaniment*; 13-12-2026).
  - What `--guitar chords` wrote (madmom's chords of the mix, one down strum per beat, real shapes in the song's tuning)
    is now offered as a **guitar accompaniment**, not as a transcription of the song's guitar: on the bench its chord
    root is right on 82 % of the beats but root and kind only on 42 %. Names, messages, report and documentation say so.
  - New `config.txt` key `guitar_accompaniment` (no by default; also in Settings): when on, every song of a batch gets
    it in its `.psarc` (Combo, Rhythm path), about a minute more per song; if madmom fails the song goes on without it.
    `--guitar accompaniment|no`, or the **Guitar accompaniment** switch in the Batch tab (its time is counted in the
    estimate), does the same for one batch. A song that already has a guitar keeps it when processed
    again with `--force`.
  - With `--regenerate`: `--guitar accompaniment` adds it (`chords` still works as its old name), `no` removes it,
    `test` puts G0's test part. Also in the Retouch window (**e**), and the song's panel says when it has one.
  - New report line GUITAR ACCOMPANIMENT, `guitarra` in `diagnostico.json`, and its seconds in TIME PER PHASE (inside
    "rest"). The bass doesn't change.

- **0.9.4** (maintenance: one Tuning Pitch per album; 13-12-2026).
  - Each song's Tuning Pitch was decided on its own: in an album recorded about 30 cents flat, songs measuring -27 or -29
    stayed at 440 and the rest got -30, so the game asked you to retune between songs of the same album. Now the songs of an
    album that measure within 10 cents of its median all get the same one: the median if it reaches `cents_threshold`, 440
    if not. A song that measures unlike its album keeps its own. The notes don't change (each song's own measure was
    already used to recognise them).
  - Applied after each batch (also to the album's songs from earlier batches) and when retouching a song. `process.bat
    --album-cents` evens out everything already in `output` at once (or only the folders given): it rewrites only the Tuning
    Pitch, without analysing, rebuilds those songs' `.psarc` and says which songs it changed. New `config.txt` key
    `album_cents` (yes by default; also in Settings). New automatic check `cents_del_disco`.

- **0.9.4** (roadmap 1.0, phase B3: maintenance D8, tuning visible and sortable; 13-12-2026). Interface only: the
  detection doesn't change.
  - Songs tab: the **Tuning** column uses the game's short names (E, Eb, Drop D, D, Drop C#, C#, BEAD…) with the cents when
    the recording is out of tune (`E +35¢`), and clicking its header sorts by pitch, from the highest tuning to the lowest,
    with each tuning together (it used to sort the names alphabetically). The filter finds it, and the song's panel starts
    with its tuning in words. Songs without the value ("?") now stay at the end of the list in both directions, in every
    column.
  - Batch tab: processed songs show their tuning in the tree (the batch's own songs as they finish), the summary says how
    many different tunings the ticked songs have (tunings 10 cents or less apart count as one, shown as `E -30 to -38¢`),
    and **By tuning** (key a) groups the tree by tuning, runs the batch in
    that order and makes **Show in Songs** sort by tuning, so the songs that share a tuning can be played one after another.
  - The tuning is read from what each song's folder already has (`analisis.json`, else the bass XML, else
    `diagnostico.json`), without analysing anything; songs with none of them show "?". New automatic check
    `afinacion_de_la_carpeta`.

- **0.9.4** (roadmap 1.0, phase B2: B15 diagnostic, long notes split in two; 13-12-2026). Developer tools only: nothing
  changes in the program.
  - New bench command `splits` (`partidas.bat`): committee rule 5's diagnostic before joining notes. On the bass and drums
    stems a run kept (nothing separated again), it labels every pair of our notes in a row with the same pitch with the
    official chart (an extra second half, or a real repeated pluck), gives the share of our notes that are an extra half
    and the ceiling of joining them, and measures whether the rise of the bass at the second onset (alone or against the
    drums) tells them apart. The criteria were written before any data. Measured on 13-12-2026: the split pairs are many
    (15 % of our notes; joining them all would raise notes F from 0.655 to 0.710), but no measure tells them from real
    plucks well enough (the best key one, the rise of the bass, AUC 0.21; validation the same), so B15 closes without code
    (rule 5); the command stays.

- **0.9.4** (roadmap 1.0, phase B1: Basic Pitch diagnostic; 13-12-2026). Developer tools only: nothing changes in
  the program.
  - New bench command `basicpitch` (`basic_pitch.bat`): committee rule 5's diagnostic of Basic Pitch (Spotify, Apache-2.0)
    on the bass stems a run kept, without separating again. It takes Basic Pitch's code and ONNX model out of its published
    wheel (no TensorFlow) and measures, against the official notes: Basic Pitch alone, whether it tells our right notes
    from our wrong ones, who is right when its pitch differs from ours, and whether the notes only it has are real. What
    each result would build was written before any data. Measured on 13-12-2026: nothing passes (Basic Pitch alone notes
    F 0.46 against our 0.66; the best AUC 0.67), so Basic Pitch does not go into the program (rule 5); the command stays.

- **0.9.4** (roadmap 1.0, phase A: A2 Demucs seed and automatic checks, A3 Banco 2; 12-12-2026):
  - **Demucs gives the same result every time.** Demucs moves the song by a random amount before each of its two passes,
    so processing the same song twice gave a slightly different bass (notes F 0.77–0.79 between two runs). It now runs
    with a fixed seed (`DEMUCS_SEMILLA`, 2014): measured in the session, two runs of the same song give identical stems
    and identical notes (without the seed, a 20 s clip already differed by −27 dB and F 0.95). The report says so on its
    new line BASS SEPARATION (which separator the song kept and whether Demucs used the seed). The environment variable
    `AUTO_CDLC_DEMUCS_SEED` (a number, or `off`) changes it, to measure.
  - New option `--keep-stems`: every stem of every separation (MDX's bass and no-bass, Demucs' bass, drums, other and
    vocals) is kept as Ogg Vorbis in the song's `stems` folder (about 30 MB a song). The bench uses it.
  - **Automatic checks** on every push to main (GitHub Action `pruebas`, about a minute, no models downloaded):
    `desarrollo/pruebas/automaticas.py` checks that the bass XML written again from a synthetic song's analysis is
    unchanged with the options off, that the G0 test guitar is identical, that the guitar bench gives 100 to an
    arrangement against itself, that every chord shape offered in seven tunings reads back as the chord it was meant to
    be, that the difficulty levels are nested with `notes`, `hand` and `riff`, that the Demucs seed repeats, that the
    validation set only shows totals, and that cdlc-pack builds the song (bass, Alt. Bass and guitar) without Wwise.
  - **Banco 2, the validation set** (committee rule 6). `preparar.bat` now also takes out every other song with bass of
    the game's `songs.psarc` (about 50, with their guitars) into `datos/validation`, without touching the 20
    development songs. `medir.bat --set dev|validation|both` measures either set or both into the same run folder,
    keeps each song's stems (`--no-stems` to skip) and can go on with a run that stopped (`--resume`). `evaluate` gives
    the validation total and its difference with development, with the band of normal differences written before any
    data. The commands that try variants (`dd`, `durations`, `mutes`, `chordrules`, `chords`, `techniques`,
    `sections`, `fingering`, `guitar`) take `--set` too and show the validation set only as totals, on screen and in
    their result files, unless `--show-validation`. `chords` and `chordrules --source other` use the stems the run kept
    instead of separating again. New command `same` compares two runs of the same songs (stems and notes).
    After the first measurement (13-12-2026): the validation result keeps its number of songs, and each song's result
    records the Demucs seed.

- **0.9.4** (roadmap 1.0, G1 step 1: chords; 12-12-2026):
  - G1: **guitar chords**, experimental and only on request: `--regenerate "output\…" --guitar chords` writes the
    chords of the song's guitar as the Combo arrangement in the same `.psarc` (instead of the G0 test part). madmom's
    chord recognizer on the mix (kept in `acordes.json`), one chord per beat of the song's grid, with real **chord
    shapes** in the song's tuning (open, barre on the 6th or
    5th string, power chords) with fingers, chosen with a Viterbi over the chord runs, one hand shape per run. cdlc-pack
    builds it without warnings from DLC Builder's checks. Two rules on top (a **fifth** when the mix is distorted and
    the third is weak; beats that sound like **single notes** left empty) were written with their criteria before any
    bench data, measured on the bench and are **off**: both made the chords worse.
  - New bench command `chordrules` (`reglas_acordes.bat`): the chords as `--guitar chords` writes them, rewritten
    without processing audio from the madmom segments `chords` saved, with the rules as they are and 19 variants,
    scored with `guitar` against madmom as it is and against the 1.0 → 1.x gate, the two keep-or-drop decisions
    worked out, and a diagnostic of whether each measure separates what it should (AUC; decides nothing).
  - `desarrollo/pruebas/acordes.py all --fast` also runs the rules (`chordrules`).

- **0.9.4** (roadmap 1.0, guitar bench before G1; 11-12-2026). Developer tools only: nothing changes in the
  program.
  - **Guitar bench.** The guitar can't be judged by playing it, so it is measured against the official guitar
    arrangements of the bench songs. cdlc-pack `--extraer` (and `--listar`) also takes out each song's guitar
    arrangements: lead, rhythm and combo (the main one of each kind, with every difficulty level, chord templates and
    hand shapes; the others are listed in `guitar.json`); `--solo-guitarra` takes out only those. `preparar.bat` puts
    them next to the bass in `datos/extracted/<key>/`; on a bench prepared before, running it again adds them and
    leaves the bass, the audio and the references as they are.
  - New bench command `guitar` (`guitarra.bat`): a guitar transcription (a Rocksmith guitar XML) against the official
    arrangements, per beat: chords (root, kind — major, minor, fifth, other — with and without the inversion) and the
    single notes of the parts without chords (F of the notes, as for the bass). One number per song and a total.
  - New bench command `chords` (`acordes.bat`): the baseline before G1, with no new transcription code: madmom's chord
    recognizer on the mix and on Demucs' "other" stem, placed on the beat grid of a bench run and scored with `guitar`.
    The rule that decides whether G1 starts from it was written in the roadmap before any data.
  - Synthetic chord case `desarrollo/pruebas/acordes.py` (strummed open chords, distorted power chords, an inversion,
    sus chords and single notes).

- **0.9.3** (roadmap 0.9, G0; 11-12-2026):
  - G0: **guitar arrangements in the same `.psarc` as the bass**, for testing: `--regenerate "output\…" --guitar test`
    adds a hand-made guitar test part (Combo arrangement on the Rhythm path, tuned like the bass, clean tone) on the
    song's own bars: chords repeated inside one hand shape, an arpeggio and a single-note line, with chord templates
    and fingers; DLC Builder's generator makes its difficulty levels. It stays through other regenerations, and in
    the no-bass version; `--guitar no` removes it. It is not a transcription of the guitar (that comes with G1 and
    G2): it is there to check in the game that guitar arrangements load and play. Checked in the game: it loads next
    to the bass and draws the chord shapes, repeats, arpeggio and difficulty levels as expected.
  - cdlc-pack: runs DLC Builder's arrangement checks (InstrumentalChecker) before building and prints them as
    warnings (`AVISO` lines), and its check of the built package counts chords, hand shapes, arpeggios and chord
    templates.

- **0.9.2** (roadmap 0.9, B3 and B14 as options that are off, A5 measured first; 11-12-2026):
  - A5 measured: on a laptop's integrated GPU (DirectML) only the MDX separation gets faster and a song saves 1 %
    (the beats take as long), and Demucs doesn't run there; with CUDA (GTX 1050 Ti) Demucs is 81 % faster and a song
    31 %. No GPU option for now: noted in the roadmap.
  - A5: **time per phase**. The report (TIME PER PHASE line) and `diagnostico.json` (`fases_s`) say how long the MDX
    separation, the Demucs separation, the beats (and how much of their time adds up, as they run alongside the
    separation), the transcription and the rest took. The bench prints their mean and median over its songs, and a
    `times` command (`tiempos.bat`) does it on any run already made, without audio (older runs are estimated from
    their steps), and compares two runs.
  - A5, developer only: `desarrollo/gpu/comparar_gpu.bat` separates one song on the CPU and on the GPU (DirectML or
    CUDA, MDX and Demucs) in an environment of its own, without touching the installation, and compares time, GPU
    memory and result (stem difference and notes) against the CPU, with the criterion written before the data.
  - B14: **note durations**, measured first. The bench gets its own columns (`du.L`, `du+`): the end of our notes
    (onset + sustain) against the official ones in the complete arrangement, on the matched notes, in ms and in
    beats, with its sign, for the official long notes (with sustain) and short ones, and how many notes have a
    sustain the official one doesn't (and the other way round). A `durations` command (`duraciones.bat`) measures it
    on a run already made, as it came out and under several thresholds, without audio. The criterion to close B14
    without code was written before seeing any data (long notes: median end error ≤ ⅛ beat and 90th percentile
    ≤ ½ beat; sustain on ≤ 10 % of the official short notes).
  - B14, for testing: with `durations = on` (or `--durations on`, also in Settings) each note ends where the
    separated bass's loudness falls (20 dB under the note's own peak, or 45 dB under the song's loud bass), notes
    shorter than a beat get no tail, and the easy levels' lengthening no longer reaches a phrase's complete version.
    Measured on the bench it hardly changes anything (median end error of the official long notes 0.29 → 0.29
    beats; tails on the official short notes 19 % → 18 %), so `auto` stays `off` and the option is not recommended.
    Each song keeps where its notes' loudness falls in
    `duraciones.json` (a few KB): `--regenerate "output\…" --durations on` (also in the Retouch window) switches it
    without analysing again. The report has a NOTE DURATIONS line. With `durations = off` the XML and the `.gp5` are
    the same as before.
  - Viewer: each note's tail (its sustain in the game) is a green thick line, also in the level view, and the status
    line says how long the cursor's note is held; the viewer's audio follows the cut notes.
  - Synthetic note-length cases (long, staccato and cut notes): `desarrollo/pruebas/duraciones.py`.
  - B3: **dead notes** (fret-hand mutes), for testing: with `mutes = on` (or `--mutes on`, also in Settings) a hit
    in the separated bass with a clear attack, no pitch that pYIN or CREPE trust and an energy that falls at once
    is written as a dead note: an **x** in the game and in the `.gp5`. Hits that come with the kick or the snare
    of the rest of the mix (drums leaking into the bass) are left out, except off the beat with a soft drum hit
    (funk ghost notes). Dead notes are fingered where the hand already is, only come into the difficulty levels
    from the eighth-note step and never into Alt. Bass. Measured on the bench it got 1 right out of 22 marked
    (5 %), so `auto` stays `off` and the option is not recommended. The report has a DEAD NOTES line; with `off` it says
    how many `on` would mark.
  - Each song keeps its dead-note candidates in `muertas.json` (a few KB): `--regenerate "output\…" --mutes on`
    (also in the Retouch window) marks or unmarks them without analysing again, for songs processed with this
    version or later.
  - Viewer: dead notes show as an **x**, and the **d** key makes a note a dead note or a plucked one again (it
    is a correction like the others: **g** applies it). A removed note now shows as a grey dot. In the viewer's
    audio a dead note is a short thud.
  - Bench: dead-note columns (`mu.P`, `mu.R` and `mu.ref`: precision and coverage against the official dead
    notes, onset within 50 ms) in `evaluate`, and a `mutes` command (`muertas.bat`) that measures them on a run
    already made under several thresholds, without audio; it also works on older runs made with techniques
    (from their `contorno.npz`). Synthetic dead-note cases in rock, funk and reggae (`desarrollo/pruebas/muertas.py`).

- **0.9.1** (roadmap 0.9, B11b on by default, and maintenance; 08-12-2026):
  - B11b: **difficulty levels graded by the hand**, by default: with `dd = hand` (or `--dd hand`, also in
    Settings) each step of the dynamic difficulty (half bar, beat, eighth) only adds the notes that don't make
    the hand jump, cross strings or come too fast for that level; those wait for the harder levels, and the easy
    ones keep the strong beats with the hand still. Each step's limit is a share of the playability index's
    thresholds (B11a) and the hand's work comes from the fingering's hand model (B6). It is meant to work for
    chords too (one strum per bar in the easy levels of a guitar arrangement). `auto` is now `hand`: in the bench,
    measuring how far the hand opens in each level, it is a little closer to the official arrangements than
    `notes` (81.0 against 80.2; 11 songs closer, 1 further), and it plays well. Songs already made keep `notes` when
    regenerated; to change one without analysing it again: `--regenerate "output\…" --dd hand` (and `--dd notes`
    to go back). The report has a DIFFICULTY LEVELS line.
  - B11b, second way, for testing: with `dd = riff`, the easy levels keep the rhythm that repeats in the riff
    (also off the beat, not only on the strong beat) and each level takes its notes along a density curve like
    the official arrangements' (20, 40 and 70 % of the notes at 25, 50 and 75 % of the levels). In the bench it stays below `notes` (76.0
    against 80.2): it picks notes the official charts don't have. It stays as an option that is off.
  - Viewer: the **l** key shows the tab of one difficulty level as the game will have it (with the
    corrections); **+**/**-** change the level and **Space** plays it. Nothing can be corrected in that view.
  - Bench: `dd` column (official levels against ours at 25, 50 and 75 % of each phrase's hardest level: notes
    kept, density and how far the hand opens, measured from the notes, not the anchors) in `evaluate`, and a `dd` command (`dificultad.bat`) that measures it on a run
    already made with `notes`, `hand` and variants, without audio.
  - The Retouch window can switch the difficulty levels (notes / hand / riff) and scrolls when it doesn't fit.
  - Maintenance (D9): with the hand fingering, a hand position where the pinky stretches one fret further is
    5 frets wide, so the game shows the stretch instead of a jump.
  - README reorganised around the viewer: a 4-step walkthrough from mp3 to playing (batch, bars worth
    checking, listen and fix in the viewer, **g**), with new viewer screenshots; editing in Guitar Pro or Editor
    on Fire moves to "Going further by hand".
  - The corrections summary says "1 note changed" instead of "1 notes changed".
- **0.9.0** (roadmap 0.9, A2+A3, done, and A12, closed as an option; 06-12-2026):
  - A2+A3: **tab viewer** in the interface (key **v** or Enter in Songs). It shows the tab bar by bar with
    the sections and the bars worth checking, and plays the song from any bar with the tab's bass on top
    while the cursor follows the note that's playing (with the system's player, no new dependencies).
    Corrections: a note an octave up or down, on another string or removed; a whole bar a sixteenth earlier
    or later; a bar marked "this is wrong"; and the sections named by hand (the idea noted after closing A12:
    the phrases and the preview use A12's code). They are saved in `analisis.json` without touching the
    analysed tab (everything can be undone) and **g** rewrites the arrangement, the `.gp5` and the `.psarc` in
    seconds. `--regenerate` and retouches apply any pending ones too. When applying, the corrections and the
    marked bars can be sent anonymously with the original tab (never the audio), as data to improve the
    detection.
  - A12: with `sections = named` (or `--sections named`, also in Settings) the sections in Riff Repeater and
    Learn a Song have names (intro, verse, prechorus, chorus, bridge, solo, riff, outro) instead of all being
    "riff", one every 8 bars. They come from the parts that repeat in the mix (harmony, timbre and loudness per
    bar) and from LRCLIB's synced lyrics: the lines that are sung again are the chorus. Without lyrics only
    intro, riff and outro are written. Names come only from the list the game knows, numbered per name
    (Verse 1, Verse 2...). Only one part of the song can be the chorus: the one that comes back most, at least
    twice (first bench measure: in rock the verses repeat lines too and came out as choruses); the prechorus
    has to be shorter than the chorus.
  - Phrases start where each section starts and then every 4 bars inside it, so the dynamic difficulty and
    Riff Repeater follow the song's shape. The game's preview starts 2 s before the first chorus (without a
    chorus, at the loudest part, as before). The report has a SECTIONS line; `analisis.json` keeps the sections
    for `--regenerate`.
  - **Off by default and not recommended** (`auto` = `fixed`). On the bench (20 official charts, 17 with lyrics
    on LRCLIB) the boundaries are no better than fixed ones (F within 2 bars 0.645 vs 0.639), only 37 % of the
    bars it calls chorus are one (24 % of the official ones found) and the preview lands in a chorus as often as
    the loudest part (17 %). No threshold tried goes past 47 %. It stays for testing.
  - Bench: section columns (not in the score): boundaries within 1 and 2 bars (`sec_f1`, `sec_f2`), names bar
    by bar (`sec_names`), chorus bars right (`chorus_p`, `chorus_r`) and preview in a chorus
    (`preview_chorus`), against the sections of the official charts (read from the XML `preparar.bat` took
    out, without running it again). `banco.py sections` (`secciones.bat`) tries in minutes the fixed layout,
    the named one with and without lyrics and several thresholds on any run already made, without processing
    audio (the lyrics are downloaded from LRCLIB once). `run --sections named` measures a full batch with names.
  - Fixes from the submitted reports: when Wwise isn't installed, each song without `.psarc` now says so and
    what to do (install Wwise 2019, 2021, 2022 or 2023 and run `process.bat --rebuild`), in the log, the report
    and the interface. Before, the reason shown was the last line of cdlc-pack ("Convirtiendo audio con Wwise:
    …"), because its message says "Could not locate Wwise" and only "Could not find" was recognised. Other
    cdlc-pack failures show their `ERROR` line instead of the last line of output.
  - A song could fail at the start with "deadlock detected by _ModuleLock('scipy.linalg.cython_lapack')": the
    beats thread and the bass separation imported scipy at the same time. Those modules are now loaded before
    the thread starts.

- **0.8.8** (roadmap 0.8, B2, closed as an option; 04-12-2026):
  - B2: `techniques = safe` or `all` (or `--techniques`, also in Settings) reads techniques from how the pitch
    of each note moves and writes them in the Rocksmith arrangement: slides (`slideTo`, with the note they
    arrive at linked by `linkNext`), hammer-ons and pull-offs (`hopo`), bends with their curve (`bend` and
    `bendValues`, in quarter tones), and with `all` also vibrato and slides to nowhere at the end of a note.
    The flags of `arrangementProperties` are set to match, and the report has a TECHNIQUES line.
  - How: CREPE and pYIN give each note's pitch; the change from one note to the next is then measured with
    the fine pitch of the bass (the phase of the band around the two notes, one value per millisecond, with
    the second harmonic when the fundamental is weak): a slide goes fret after fret (55 ms or more), a
    hammer-on or pull-off jumps at once (45 ms or less) without the loudness rising, a bend rises smoothly.
    A note the onset detector cut at the start of a slide now starts when the slide arrives, and the
    fingering keeps a slide or legato on one string and off open strings. In the easy levels of the dynamic
    difficulty a technique stays only if its partner note and its sustain do.
  - `safe` also asks both pitch trackers to agree and uses stricter thresholds. On synthetic lines with
    known techniques (`desarrollo/pruebas/tecnicas.py`, 3 cases): slides 100 % precise (16 of 16) and 89 %
    found, legato 100 % and 92 %, bends 100 % and 58 %. **But on real songs it doesn't work**: on the bench
    (20 official charts) only 6–7 % of the slides it marks are right, 4–7 % of the legato and 1–4 % of the
    bends, and no threshold setting gets past 10 %. In a bass separated from a real mix a pluck hardly gets
    louder (0.77 dB on average), so plucked notes and techniques look alike. **Off by default and not
    recommended**; it stays for testing, and techniques will only come back with a detector trained on
    labelled recordings (roadmap B4).
  - DLC Builder's technique checks (linked notes, sustains, bend values, legato) are now part of the
    project check.
  - Bench: own columns for slides, legato and bends (precision and coverage, `sl.P` / `sl.R` in the table,
    totals adding up every song), slide target checked too; `run --techniques` (`medir_tecnicas.bat`), which
    keeps each song's `contorno.npz`; and `techniques` (`tecnicas.bat`), which tries several thresholds on
    those files in minutes, without the audio. `synthetic` keeps the techniques of the truth.
- **0.8.7** (roadmap 0.8, B7 and B8):
  - B8: `separation_model = auto` (or `--separation auto`, also in Settings) separates and transcribes with
    MDX and then Demucs, and each song keeps one: Demucs, unless it loses the pitch (under 5 % reliable
    pitch) or finds 1.45 times MDX's notes or more (bleed on slow songs and long notes); Demucs whenever MDX
    has under 7 % reliable pitch. Takes about twice as long. **On by default**: on the bench (0.8.6-auto, 20
    songs) it scores 72.85 against 69.65 with MDX alone (notes F 0.594 → 0.652); The Trooper +7.7, Heart
    Shaped Box +6.5, Knights of Cydonia +6.1, Cemetery Gates +5.4, Satch Boogie +4.3; Walk This Way drops
    6.7 (Demucs is picked and adds notes the selector can't spot). Simulated beforehand: 70.27 on the 0.8.4
    runs.
  - The fast way stays one answer away: `process.bat` asks before each batch "Separation (full / fast)"
    (Enter = full; fast = MDX only, as before), the Batch tab of the interface has a **Bass separation**
    option, `separation_model = mdx` is the fast way without asking, and `--separation` chooses for one batch
    without asking. The batch summary says which one is used, and the estimated time counts it (earlier
    batches are told apart in the log by an `[auto]` tag).
  - A `config.txt` with the old default untouched (`separation_model = mdx` under the comment that called it
    the default) switches to `auto` when updating; a value you changed is kept.
  - Bench: the results file keeps which separator each song used (`modelo_separacion`, `separacion_auto`).
  - `quantize = soft` (or `--quantize soft`, also in Settings): in Rocksmith each note moves 60 % of the way to
    the grid instead of all of it, and sections where the bass plays a shuffle or triplets (decided from the
    bass notes, a few beats each side) use the triplet grid. The `.gp5` keeps the sixteenth grid. Off by
    default (`auto` = `hard`) until the bench measures it: `medir_suave.bat` (`banco.py run --quantize soft`,
    label `<version>-soft`). Synthetic test, onsets within 50 ms: shuffle at 96 BPM 0.34 → 0.65, shuffle at
    120 BPM 0.69 → 0.71 (mean error 20 → 11 ms), straight song unchanged (0.65).
  - Bench (0.8.6-soft against 0.8.6): 69.64 against 69.65. Knights of Cydonia +2.2, Satch Boogie +1.0,
    Heart Shaped Box −1.8, You Really Got Me −1.9. No gain, so it stays off.
  - Test cases with a shuffle in `desarrollo/pruebas/sintetico.py`.
- **0.8.6** (roadmap 0.8, step 0 and B6, plus maintenance):
  - `--separation mdx|demucs` chooses the separator for one batch. Bench: `banco.py run --separation demucs`
    and `medir_demucs.bat` (result labelled `<version>-demucs`), for the separator experiment (B8).
  - B6: `fingering = hand` (or `--fingering hand`, also in Settings) chooses strings and frets by following the
    hand position, one finger per fret: moving the hand costs, stretching beyond four frets costs, open
    strings are free in low positions. The anchors come from the same hand positions. Off by default
    (`auto` = `classic`) until the bench compares it with 0.8.5. Bench (0.8.6-hand): string/fret 0.611 →
    0.583, too many open strings; it stays off. `banco.py fingering` (`digitacion.bat`) fingers a run's notes
    again under many hand costs in minutes, and the open string in low positions gets its own cost
    (`MANO_AIRE`). Costs calibrated on IDMT-SMT-Bass-Single-Track: string/fret 0.77 classic → 0.90 hand
    (open string 1.0, string crossing 0.3); still off until the bench confirms it on the official charts.
    `banco.py idmt` takes the folder of the Zenodo zip as it comes and finds its audio for `--notes`.
  - B6 on by default: on the bench's official charts (the 0.8.4 notes fingered again) string/fret goes from
    0.612 to 0.744, better in 17 of 20 songs. `fingering = auto` now means `hand`; `classic` keeps the old one.
  - Maintenance (review of Deluxe – Gigante): CREPE raised some very low notes an octave (44 G1 written as
    G2, on the open G string instead of the 3rd fret of the E string). New option `crepe_octave = pyin` (or
    `--crepe-octave pyin`, also in Settings): when CREPE and pYIN disagree by exactly one octave, pYIN's is
    kept. In Gigante, notes matching the real bass pitch: 82 % → 89 %. Off by default (`auto` = `crepe`)
    until it is measured on the bench (`banco.py run --crepe-octave pyin`).
- **0.8.5**: tuning. Drop C# is preferred over C# standard when they are close: in the
  bench, C# standard won narrowly in Stone and Heart Shaped Box, both charted in Drop C# in the game
  (Hypnotize still gets C# standard: there it wins by a wide margin).
- **0.8.4**: tuning. pYIN hardly hears the lowest notes, so songs in Drop C# were
  given Eb or Drop D and a lot of their notes were moved up an octave (Stone: 333 of 721 in the bench). Now,
  if the final notes have at least 3 % below the repeated low note, the tunings that reach them compete too.
  The diagnostics also keep how much louder the low end is on one channel (`graves_izq_menos_der_db`), to learn
  from the bench whether it tells apart old mixes with the bass on one side.
- **0.8.3**:
  - Installer: if it finds a single Rocksmith `dlc` folder, pressing Enter chooses it, so the songs show up
    straight in the game (0 = auto-cdlc's `psarc` folder). With several, Enter still keeps the `psarc` folder.
  - Files with no artist in their tags or their name (`Seaside Rendezvous.mp3`) came out as "Unknown": the
    artist is now looked up online by title and length (±3 s) when the song is processed, and used only when one
    artist clearly wins (Queen for Seaside Rendezvous; Good Company stays "Unknown": too many covers of the
    same length). The report says it was looked up; the answer is kept in `artists_found.json`.
  - Songs that came out as "no bass" with a bass you can hear (the Ramones' Blitzkrieg Bop in the bench):
    before giving up, each stereo channel is separated on its own and the louder bass is kept. Only songs that
    would be skipped take this extra time.
- **0.8.2**: the interface no longer looks stuck while it starts.
  - `auto-cdlc.bat` (and `.sh`) says what it is doing before the window opens: checking for a new version,
    then opening.
  - The window shows up at once; processed songs and the `input` folder are read in the background, with a
    line at the bottom that says what is being read and how far it has got (e.g. "Reading the processed
    songs… 191/301"). It disappears when the lists are complete.
  - Bench: the results file keeps each song's diagnostics (tuning candidates, onsets, levels, reliability).
- **0.8.1**: tuning and bench.
  - BEAD is again used only when the song's lowest note is B (or with `five_string = yes`), as in 0.6. Since
    0.7 it competed whenever a song went below E, and in the bench it won in three songs whose official
    charts are in Drop C# or Eb (Stone, Hypnotize, Say It Ain't So), so their string and fret were all wrong.
  - Bench: string and fret are compared by the position that gives the same sound, with each side's tuning
    and cent offset (a recording a semitone flat is charted one fret apart). If auto-cdlc processes no song,
    `medir.bat` says so; `puntuar.bat` skips runs that left an empty folder.
- **0.8.0**: repeated notes.
  - Notes plucked again while the string still rings (A-A-A-A) were coming out as one long note: in the bench,
    Paint It, Black had 186 notes where the game has 701. madmom's onset network can now split them, on top of the
    energy check. It only splits notes already found, so it doesn't add notes in silences. On the synthetic
    test songs, onset F1 goes from 0.72–0.86 to 0.93–0.99, and from 0.53–0.57 to 0.84–0.91 when the bass is played
    legato (bass alone; on separated synthetic stems it ties with librosa). New `onset_detector` key and
    `--onset-detector` option: `auto` (default, for now librosa as before), `mixed` or `neural`. It will be
    on by default once the bench shows it is better on real songs.
  - Bench: `medir.bat` measures with `mixed`; new `repeat` column, the share of the official repeated notes
    that we found.
  - Synthetic test songs: three new cases with legato repeated notes and a compressed bass.
  - Also includes the bench changes of 0.7.2, which was not published:
- **0.7.2**: evaluation bench.
  - Pitches are compared as they sound (each side's note plus its cent offset): a recording a little off
    A440 can be written a semitone apart and still be right.
  - The score table shows the tuning of each song when it differs from the official one, and says why a song
    has no result (from the batch log).
  - `puntuar.bat` scores the latest run again in a minute, without processing anything.
- **0.7.1**: fixes for the evaluation bench.
  - Rocksmith installs in a folder named "Rocksmith 2014" (with a space) are found too (installer, **Find
    Rocksmith…** and the bench).
  - Bench: it now sees every song of the game disc (they have no DLC key, and only one of them was being
    read), checks every `songs.psarc` it finds and uses the one with the bench songs, takes a `songs.psarc`
    dropped onto `preparar.bat`, and saves the list of songs it found. cdlc-pack for Windows now carries the
    audio tools needed to take songs out (`ww2ogg`, `revorb`).
- **0.7.0**: 0.7 roadmap (measure and quick wins).
  - BEAD tuning (B standard): it now competes with the drop and lowered tunings whenever a song goes below E,
    and the fingering decides. New `five_string` key: with `yes`, those songs always come out in BEAD, which
    a 5-string bass plays on its four low strings without retuning. Notes that have to be moved an octave
    to fit now count against a tuning.
  - Playability index in `informe.txt` and `diagnostico.json`: notes per second and hand position changes
    per second in each phrase, the demanding phrases, and a suggestion to use the simplified arrangement
    when there are many. It also says how many of their notes come from splitting repeated notes.
  - Per-bar confidence map: the reliability warnings, bar by bar (unsure beat, doubtful downbeat, odd bar,
    notes off the grid, unclear pitch), listed in `informe.txt` with their minute and shown in the
    interface as a coloured map, one square per bar.
  - No-bass version: with `no_bass_version = yes` (or `--no-bass-version yes`), each song also gets a
    second `.psarc`, "Title (no bass)", with the same tab over the song without its bass, to play along
    with the band. For songs already processed, `--regenerate … --no-bass-version yes|no` (or **e** in the
    interface) adds it (separating the audio again) or removes it.
  - Evaluation bench for development (`desarrollo/banco`, `preparar.bat` and `medir.bat`): it takes 20 songs
    that come with Rocksmith 2014 out of the game's `songs.psarc`, with their official bass arrangement and
    audio, processes them and scores a version against those arrangements (notes, string and fret,
    techniques, bars), one number per song and a total. Everything stays on your computer. cdlc-pack can now
    list and extract the bass arrangements of a `.psarc` (`--listar`, `--extraer`).
- **0.6.0**: Linux and macOS (beta).
  - Linux (x86_64, Rocksmith through Steam/Proton, Wwise through Wine) and macOS in beta (Apple Silicon,
    macOS 14+, Mac `.psarc`): `install.sh` / `process.sh` / `auto-cdlc.sh` (`.command` on Mac), Steam
    libraries and Wwise found in their usual places, self-updating like on Windows. One zip per system in
    each release; cdlc-pack is built for each system automatically.
  - Installation report: at the end of the install (or if it fails) you can send an anonymous report with
    the system, versions and what was found, so install problems on other PCs can be fixed. A batch that goes
    wrong as a whole (no .psarc at all, every song failed, a crash) sends one too, with the same consent as
    the song results.
  - `--rebuild` works without Wwise for songs whose audio is already converted.
  - cdlc-pack is only downloaded again when it actually changes.
- **0.5.6**: Batch screen: a filter box (key `/`) and an **Only ticked** view (key `m`); All / None / Only
  new / Invert act on the songs shown, and while a batch runs only its songs are listed.
- **0.5.5**: new Batch screen in the interface: songs from `input` and its subfolders grouped by artist and
  album, tick boxes (one song, a whole album or artist; all, none, only new, invert), a summary of what will
  be processed, and live progress with how each song ended. Ticking a processed song redoes it (the
  "redo" switch is gone).
- **0.5.4**: from the reports sent in the last few days.
  - Steadier beat: when the beat tracker drops to half the tempo for a stretch (a half-time breakdown, a
    fade-out) or jumps to double, the missing beats are added or the extra ones removed, so the bars and
    the 16th-note grid stay the same through the song.
  - Better names from YouTube downloads: channel names ("… Official YouTube channel", "VEVO"), the artist
    repeated at the start of the title, quotes, "Official Video" without brackets, "(MP3_320K)" and an
    "album" that is just the video title are cleaned up, so lyrics and album art are found more often.
  - Titles with characters that the .gp5 format can't store (Polish, Japanese…) no longer make the song fail.
  - In English, songs without an artist are filed under "Unknown" instead of "Desconocido".
- **0.5.3**: `auto-cdlc.bat` also checks for a new version before opening the interface (until now only
  `process.bat` did).
- **0.5.2**: sorting and filtering, choosing the Rocksmith folder, and fixes.
  - The songs list in the interface has Artist, Album and Song columns: click a header to sort by it
    (again to reverse) and type in the filter box (key `/`).
  - Finds every Rocksmith 2014 install on the PC (Steam libraries and a quick look through the local
    drives) and lets you choose which dlc folder gets the .psarc files, or Enter for auto-cdlc's own psarc
    folder. It runs on install, from **Find Rocksmith…** in the interface's settings, or with
    `process.bat --find-rocksmith`.
  - Two recordings of the same song (studio and live, a re-recording) no longer step on each other: the
    second gets its album added to the title, the DLC key now includes a hash of artist, album and title,
    and an mp3 is recognised as already processed by its name and size, not just its name. Songs from
    earlier versions that share a key are listed at the start of each batch; regenerating one fixes it.
  - Wwise 2024 and later are detected and skipped (Rocksmith's tools only accept 2019 to 2023): with
    several installed, a valid one is used; with only a newer one, a clear message says to add 2023.1.
  - `--rebuild` with no folders builds the .psarc of every song that was left without one.
  - Invisible characters in the tags (a BOM at the start of the title, zero-width spaces) are removed;
    they made a song fail with "'charmap' codec can't encode character". The console output can no
    longer make a song fail either.
- **0.5.1**: a text interface and retouching without analysing again.
  - `auto-cdlc.bat` opens an interface in the style of Midnight Commander with three tabs: processed
    songs (report, retouch, rebuild, open folder, play clicks and A/B), batch (pick songs from `input`,
    choose the settings and launch it) and settings (`config.txt`).
  - `--regenerate` changes tone, pick, scroll speed, simplified arrangement or starting difficulty of a
    processed song in seconds. Each song now saves its analysis in `analisis.json`; songs from earlier
    versions can only change tone, pick and speed.
  - Batch options that skip the questions: `--tone`, `--pick`, `--scroll`, `--simple`,
    `--start-difficulty`, `--send`.
  - New `separation_model` option: `demucs` as an alternative to the default bass separator, for songs
    whose rhythm comes out wrong.
  - Tone presets are named in English (`clean`, `clean_pick`, `overdrive`, `distortion`, `fuzz`).
- **0.5.0**: user-facing names in English, with the old ones still understood.
  - Folders `input`, `output`, `models`, `tools`, `pending_uploads`; `process.bat` and `install.bat`;
    `config.txt` with English keys and values; options `--force`, `--no-questions`, `--no-update`,
    `--no-psarc`, `--offline`, `--rebuild`, `--output`; script `auto_cdlc.py`; batch logs `log_*.txt`.
  - Existing installs are converted on the first run: folders renamed (contents merged), `configuracion.txt`
    turned into `config.txt` (copy kept as `configuracion.txt.bak`), obsolete files removed.
  - `procesar.bat` and `instalar.bat` remain as shortcuts; Spanish keys, values and options keep working.
  - `install.bat` asks for the language and leaves the configuration, Wwise check and Rocksmith's `dlc`
    folder to the program itself.
  - Comments in English for the configuration, batch, packaging, upload and update code.
- **0.4.3**: the update download retries, and if GitHub's code server can't be reached it
  falls back to the Windows package attached to the release. Results that can't be sent (e.g. Cloudflare
  IPs blocked in Spain during football matches) are saved in `envios_pendientes` and sent in the next batch.
  New `--rebuild` (`--reempaquetar`): rebuilds the `.psarc` of processed songs after hand-editing their XMLs,
  without analysing the audio again.
- **0.4.2**:
  - The time estimate before starting is shown in hours, minutes and seconds (e.g. "about 20 min 48 s
    (5 min 12 s per song)").
  - Wwise is found on any drive: through `WWISEROOT` even if the folder name has no year, and the `wwise`
    key accepts the Wwise folder as well as `WwiseConsole.exe`. If it's missing, it warns before starting.
  - Songs that end without a `.psarc` are counted and listed apart in the final summary, with the reason,
    instead of looking like a normal "OK".
  - Beats are detected while the bass is being separated, at the same time: on the results received, that
    was about a quarter of the time per song.
  - Each song gets a reliability level (high, medium, low) with the reasons (unsteady beat, doubtful downbeat,
    many odd bars, notes off the grid, unclear bass pitch). They show in its line and in a "worth checking"
    list at the end.
  - Songs with no bass are no longer an error: they're marked "no bass" and skipped in later batches (unless
    `--forzar`).
  - File names like "Artist - Album - 08 - Title" (no tags) give title "Title" and album "Album"; a leading
    track number and suffixes like "(Official Video)" or a YouTube id are removed.
  - The diagnostics record where notes fall inside each beat, to study swing and triplets.
  - When the downbeat is doubtful, the bars are moved to start on the beat where the bass changes note most
    often (it usually changes with the chord, on beat 1).
  - At the end of a batch it offers to move its files out of `entrada`: processed ones to
    `entrada\procesadas`, errors and songs with no bass to `entrada\descartadas`. Nothing is deleted
    and the default is no.
- **0.4.1**:
  - In the question about sending results, Enter means "yes". If nobody answers (unattended batch),
    nothing is sent.
  - Developer tools (results server, download script and test bench) move to `desarrollo/`: still in the
    repository but no longer in the package or in updates.
  - Results server: optional Telegram notification for each song received. The download script asks for
    the token without showing it, because typed on the command line it broke with `&` or `%`.
- **0.4.0**:
  - English and Spanish interface: `instalar.bat` asks for the language (`idioma` in
    `configuracion.txt`) and menus, questions, warnings, reports and logs use it. `configuracion.en.txt`
    is the template with English comments.
  - Updates: when it starts it checks for a new version and offers to install it without going to
    GitHub. It doesn't touch the configuration, songs or models; it adds new options to
    `configuracion.txt` and relaunches the program. `buscar_actualizaciones`, `--sin-actualizar`.
  - Voluntary sending of results (diagnostics, report and tab; never audio or lyrics; no personal paths)
    to a dedicated Cloudflare Workers + R2 server. Asked in every batch (`enviar_resultados`). Server code
    and download script in `desarrollo/` (repository only).
- **0.3.0**: first public release, now as **auto-cdlc**.
  - New documentation in English and Spanish: README, installation guide, usage guide, how it works and
    third-party licences.
  - The installer downloads `cdlc-pack` if it's missing, checks for Wwise and offers to save the `.psarc`
    files in Rocksmith's `dlc` folder.
  - `cdlc-pack` becomes a single executable published in the *releases*.
  - The synthetic test bench is in `pruebas/`.
  - MIT licence.
- **0.2.9.1**: the question about retrying songs that failed comes first; if you say no, their albums are
  no longer asked about or shown in the summary.
- **0.2.9**: before starting, it checks what's pending in `entrada` against `salida` and groups it by
  artist > album (tags; if missing, an online lookup). It asks for the batch's starting difficulty and
  simplified arrangement, whether to retry earlier failures, and each album's tone and pick (Enter = the
  value in configuracion.txt or the one chosen last time for that album, saved in
  `salida/ajustes_discos.json`). Summary with estimated time and confirmation. If nobody answers within
  `espera_preguntas` seconds (60), it starts on its own with the defaults. `--sin-preguntas` to ask
  nothing.
- **0.2.8.1**: `velocidad_scroll = auto 1.3` adapts note speed to each song's tempo (1.3 at 120 BPM,
  proportional, between 0.9 and 2.2). The report shows the value used.
- **0.2.8**: triple metre: if a song is in 3 (3/4, 6/8, zambas, waltzes) it's written in 3/4 throughout
  instead of 4/4 with dozens of "odd" bars, and in those songs Beat This! is used even when it counts
  double. Second, simplified arrangement ('Alt. Bass', option `arreglo_simple`, one note per beat by
  default, with its own DD). On-screen lyrics from LRCLIB when the length matches (option `letra`,
  line-synced). New option `velocidad_scroll`. Beat This! replaces madmom from 3 % unstable beats
  (previously 5 %). cdlc-pack rebuilt to also verify the lyrics.
- **0.2.7**: in-game bass sound (amp and pedals) per song. New option `tono_bajo` in configuracion.txt:
  `auto` uses the official Rocksmith tone if the song or the artist has official DLC (database of 1,611
  bass tones from DLC Builder, downloaded on first use), otherwise clean (or bright clean with a pick).
  `limpio`, `limpio_pua`, `saturado`, `distorsion`, `fuzz` or an official tone name can also be set. Each
  song's report says which tone it has. Automatic distortion detection isn't applied yet: its measurements
  are logged in the diagnostics for calibration.
- **0.2.6**: steadier, faster beat tracking. Gaps where the beat tracker went silent (causing 6/4 bars or
  absurd tempos) are filled in, and doubled beats removed. If madmom jumps between tempos and Beat This!
  agrees on the tempo, Beat This!'s beats are used. madmom's bar network only runs when needed (the beat
  stage drops from ~160 s to ~50 s). Phrases no longer always start at bar 1: shifts of 0–3 bars are tried
  and the one finding the most repetitions is kept (more progress shared between choruses).
- **0.2.5.2**: if the tags include the album, the album art and year come from THAT album (artist + album
  search) and the album name is the one in your tags. Only if it isn't found is the song looked up.
- **0.2.5.1**: more accurate rhythm: each note is placed from the peak of its attack instead of the
  "backtracked" onset, which sometimes landed far too early and moved the note one sixteenth ahead (onto
  the "a" of the previous beat). In "Mi furia paranoica" misplaced notes drop from 19 % to 7 %. Pitch ties
  are settled with the notes the song itself uses (respects modes such as mixolydian).
- **0.2.5**: DD closer to official songs: up to 10 levels per phrase, starting with one note every two
  bars. Each rhythmic step comes in first in the phrase's odd bars and then in all of them (like the
  community's DDC). `dificultad_inicial` removes the easiest levels.
- **0.2.4.2**: fixed 0.2.4's repeated-note splitting, which invented notes in silences (the tail of a
  fading note was taken for a new hit; in "Rostro de actriz" there were ~130 ghost notes, almost all on
  the D and G strings). When CREPE and pYIN disagree by a semitone, the note in the song's key wins (the
  key is estimated automatically).
- **0.2.4.1**: Beat This! runs only once per song (it used to run twice, doubling the bar stage). When Beat
  This! counts at half tempo its downbeat is also used, and if madmom jumps between tempos its beats are
  used. Songs without bass (the separated track is almost silent) are skipped with a warning instead of
  inventing a tab. Repeated phrases are recognised with a one-sixteenth margin.
- **0.2.4**: three new engines. (1) Repeated notes (A-A-A-A) that came out as one held note are split
  where the bass is plucked again (`partir_repetidas`, `umbral_reataque_db`). (2) Each note's pitch comes
  from CREPE (`tono_crepe`). (3) The downbeat comes from Beat This! when it counts the same beat as madmom;
  its model (81 MB) is downloaded to `modelos\` on first use with a checksum, or you can copy
  `beat_this-final0.ckpt` there.
- **0.2.3.2**: album art, album and year always come from the same album (previously the original album's
  cover could appear with the name and year of the compilation in the tags).
- **0.2.3.1**: `dificultad_inicial` in `configuracion.txt`: the custom DD starts with that % of each
  phrase's notes (for example 60) and rises in five steps to the full phrase.
- **0.2.3**: fixed a one-sixteenth shift of the whole tab in some songs (notes on the beat and on the "and"
  landed on the "e" and the "a"). Repeated phrases are recognised even if the transcription isn't
  identical, so they really share progress. Tags from YouTube downloads ("ArtistVEVO", "(Videoclip)")
  cleaned up; double spaces in titles; the album takes the store's spelling.
- **0.2.2.1**: fixed the custom DD: each phrase's reference levels were missing, so the game showed 100 %
  mastery and scored only on the easiest level's notes.
- **0.2.2**: custom dynamic difficulty (`dificultad = propia`): five levels, the same across the song (one
  note per bar, per half bar, per beat, per eighth and complete), 4-bar phrases, and repeated phrases share
  progress. You can switch back to DLC Builder's or turn it off (`dlcbuilder`, `ninguna`).
- **0.2.1.1**: artist and title from the mp3's ID3 tags (when valid); the output folder is named
  `Artist - Title` even if the file is called "01 - track.mp3".
- **0.2.1**: full diagnostics for each song (`diagnostico.json` in its folder and a DIAGNÓSTICO section at
  the end of the log, also for errors); the builder checks the freshly made psarc (DD levels, phrases,
  notes). Fixed: false odd bars at the end, garbled accented text ("EdiciÃ³n"), accents lost in the psarc
  name, and album art from "EP" or "Imprescindibles" releases.
- **0.2.0.2**: the *Tuning Pitch* only changes for deviations of 30 cents or more (`umbral_cents`).
- **0.2.0.1**: album art, album and year come from the original album, not from compilations or live
  albums.
- **0.2.0**: automatic build to `.psarc` (without opening DLC Builder) into its own folder, configurable
  in `configuracion.txt`. Album art, album and year from iTunes/Deezer.
- **0.1.3.2**: general log for each batch.
- **0.1.3.1**: minute of each odd bar in the report; texts updated.
- **0.1.3**: arrangement XML and DLC Builder project generated directly; EOF no longer needed.
- **0.1.2**: odd bars detected bar by bar.
- **0.1.1.x**: automatic tuning, tuning reference in cents, pick index (7 dB threshold) and fixes (fast
  tempos, false Eb/B, songs starting mid-bar).
- **0.1.0**: first version.
