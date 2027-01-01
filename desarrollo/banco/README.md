# Evaluation bench (roadmap B1)

**English** | [Español](#español)

`banco.py` gives one number per song, and a total, for a version of auto-cdlc. No detection change is
switched on by default without this number (roadmap rule 2), and the 0.7 → 0.8 gate is that the bench gives
a number per song for 0.7 (the baseline).

The references are the **bass arrangements of the songs that come with Rocksmith 2014**: transcriptions made
by Ubisoft's transcribers, with techniques (slides, hammer-ons…), in sync with the game's own audio. Nobody
has to correct anything by hand. They are taken out of the game's `songs.psarc` (or any `.psarc`, such as a
CDLC) together with their audio, and stay on your computer: `desarrollo/banco/datos/` is ignored by git and
nothing is sent anywhere. This folder ships with the program since 0.7.

## Use (Windows)

1. Close Rocksmith.
2. Double-click **`preparar.bat`**. It finds `songs.psarc`, takes out the 20 bench songs (bass arrangement, guitar
   arrangements and audio) and writes their references. Once is enough. If it doesn't find the game, drag the `songs.psarc`
   file (in the game's folder) onto `preparar.bat`. The songs it found are listed in `datos/songs_found.txt`.
3. Double-click **`medir.bat`**. It processes the 20 songs with the installed version (without building any
   `.psarc` and without sending anything: about 3–4 minutes per song) and prints the score table. The result
   is saved in `datos/results/<version>.json`. Since 0.8.2 that file also keeps, for each song, what the program
   saw (tuning candidates, onsets, levels, reliability), so it is all that needs sending to study a bad song.
4. **`puntuar.bat`** scores the latest run again without processing anything (a minute): for a new version of
   the bench itself.
5. To compare two versions: `uv run python desarrollo/banco/banco.py compare datos/results/0.7.0.json
   datos/results/0.7.1.json`.

On Linux or macOS, the same from the program's folder: `uv run python desarrollo/banco/banco.py prepare` and
`... banco.py run`.

| Command | What it does |
|---|---|
| `prepare [FILE] [--all] [--again]` | References and audio from `songs.psarc` (every one found next to a `dlc` folder; it uses the one with the bench songs) or the given `.psarc`; `--all`: every song with bass, not only the 20 |
| `run [--label NAME]` | Processes the bench audio with this version and scores it |
| `run --separation demucs` (`medir_demucs.bat`) | The same with the Demucs separator; the result is labelled `<version>-demucs` |
| `run --fingering hand` | The same with the hand-position fingering (B6); the result is labelled `<version>-hand` |
| `fingering [OUTPUT]` (`digitacion.bat`) | B6 calibration in minutes: fingers the notes of a run again with the classic cost and with the hand fingering under many costs, and gives string/fret for each (no audio processed) |
| `run --crepe-octave pyin` | The same keeping pYIN's octave when CREPE says one octave higher or lower; the result is labelled `<version>-pyin` |
| `run --quantize soft` (`medir_suave.bat`) | The same with soft quantization and the triplet grid in shuffle sections (B7); the result is labelled `<version>-soft` |
| `run --techniques all` (`medir_tecnicas.bat`) | The same with techniques (B2); the result is labelled `<version>-all` and each song keeps `contorno.npz` (pitch contour and notes, about 1 MB) for `techniques`. The table gets slide precision and coverage (`sl.P`, `sl.R`) and the total prints precision and coverage of slides, legato and bends, adding up the counts of every song |
| `techniques [OUTPUT]` (`tecnicas.bat`) | B2 calibration in minutes: from the `contorno.npz` of a run made with techniques, does techniques, quantization, fingering and XML again under several thresholds (`VARIANTES_TECNICAS`) and gives score, notes F and precision/coverage of slides, legato and bends for each, and per song where the marks are (no audio processed) |
| `sections [OUTPUT]` (`secciones.bat`) | A12 in minutes, on any run: finds the sections again with the fixed layout, the named one with and without lyrics and several thresholds (`VARIANTES_SECCIONES`), writes the XML as auto-cdlc does and scores its sections against the official ones (no audio processed). The lyrics come from LRCLIB (needs internet the first time) and stay in `datos/lyrics`; `--offline` uses only those, `--no-lyrics` none |
| `run --sections named` | The same with named sections; the result is labelled `<version>-named`. It runs offline, so without lyrics: for the lyrics use `sections` on the run |
| `dd [OUTPUT] [--only]` (`dificultad.bat`) | B11b in seconds, on any run: writes the XML again with the levels graded by the beat (`notes`, as up to 0.9.0) and by the hand (`hand`) under several limits (`VARIANTES_DD`), and by the riff (`riff`, with variants of its weights and density curve) and compares its difficulty levels with the official ones (no audio processed). Needs `datos/extracted`, which `prepare` leaves. `--only`: just `notes` and `hand` as they are |
| `run --dd hand` | The same with the levels graded by the hand; the result is labelled `<version>-ddhand` |
| `mutes [OUTPUT] [--only]` (`muertas.bat`) | B3 in seconds, on any run: the official dead notes (and palm mutes) of each song, the dead notes in our XML as it came out and, from each song's dead-note candidates, the ones marked with `MUERTAS_PARAMS` and with several other thresholds (`VARIANTES_MUERTAS`), scored against the official ones (no audio processed). The candidates come from each song's `muertas.json` (every run made with 0.9.2 or later keeps it, whatever `mutes` was) or, for a run made before with techniques (`medir_tecnicas.bat`), from its `contorno.npz` and `.ogg`. It prints whether the gate proposed before the data is met (precision ≥ 80 % with ≥ 30 marks, no song with ≥ 5 marks under 50 %). `--only`: just the thresholds as they are. Result in `datos/results/mutes-<run>.json` |
| `run --mutes on` | The same with dead notes in the tab; the result is labelled `<version>-mutes` (to see their effect on `score` and `notes_f`) |
| `durations [OUTPUT] [--only]` (`duraciones.bat`) | B14 in seconds, on any run: the end of our notes against the official ones in the XML as it came out, and in the XML written again from `analisis.json` with `durations` off and on under several thresholds (`VARIANTES_DURACIONES`: cut 9–30 dB under the note, silence 40–50 dB, sustain from ½ or 2 beats, the easy levels' lengthening in the complete version...), no audio processed. The note ends come from each song's `duraciones.json` (every run made with 0.9.2 or later keeps it, whatever `durations` was) or, for a run made before with techniques (`medir_tecnicas.bat`), from its `contorno.npz`; without them only the variants that don't cut notes mean anything. It prints whether the criterion written before the data is met (close B14 without code) and, for `on`, whether the rule to turn it on holds. Needs `datos/extracted`. `--only`: just off and on as they are. Result in `datos/results/durations-<run>.json` |
| `run --durations on` | The same with the notes cut by the bass loudness; the result is labelled `<version>-durations` |
| `times OUTPUT [OTHER]` (`tiempos.bat`) | A5, no audio: seconds per phase of each song (MDX separation, Demucs separation, waiting for the beats, transcription, rest) with their mean and median, from a run folder or a result (`datos/results/<label>.json`, or just the label). Runs made with 0.9.2 or later save the phases (`fases_s`); older ones are estimated from their steps (MDX then includes the wait for the beats, and Demucs' transcription is taken to cost what MDX's did; marked `~`). It says how much faster a song could get at most if MDX or Demucs took no time. With a second run, it compares their means (CPU against GPU, say). `evaluate` also prints the TIME PER PHASE line |
| `guitar OUTPUT [--file PATTERN] [--ref lead\|rhythm\|combo]` (`guitarra.bat`) | G1/G2, no audio: scores a guitar transcription (a Rocksmith guitar XML in each song folder; by default `*_guitar_RS2.xml`, the one auto-cdlc writes) against the official guitar arrangements: chords per beat and single notes (see "Guitar" below). Result in `datos/results/guitar-<folder>.json` |
| `chordrules [OUTPUT] [--source mix\|other] [--only]` (`reglas_acordes.bat`) | G1, no audio processing: the guitar chords as `--guitar chords` writes them (madmom on the run's grid, fifths, beats left to single notes, real shapes), rewritten from the madmom segments `chords` saved in `datos/guitar/chords-<run>` with the G1 rules as they are and 19 variants, and phase E1's rules (H7, H7+H6, H7+H6+H1 and 9 more variants as data, see below); the rules' measures (chroma of the mix per beat, its distortion) are read from the bench audio once (seconds per song) and kept as `<source>-g1.json`. Prints the per-song table, the pooled table over the gate songs against madmom as it is and against the 1.0 → 1.x gate, whether each rule stays on by the criterion written before the data, and a diagnostic (decides nothing): how well each measure separates official fifths from triads and official chords from beats without a chord (quartiles and AUC), and the mix distortion of songs with and without official fifths. Both rules are off in the program since the measure of 12-12-2026. Result in `datos/results/chordrules-<run>.json` |
| `chords [OUTPUT] [--source mix,other,g6s,gsw] [--recognizer cnn,deepchroma,btc]` (`acordes.bat`) | The chord baseline before G1, no new transcription code: madmom's chord recognizer (CNN and deep chroma, both with madmom) on the mix and on Demucs' "other" stem of each song, and since G4 stage 1 on the guitar stem (`g6s` htdemucs_6s, `gsw` BS-Roformer SW) and with BTC (`btc`, large vocabulary; see "G4, stage 1" below), placed on the beat grid of a run (default: the latest) and scored like `guitar`, also at the recognizer's own times (`raw`) to see what the grid costs. Demucs takes 3–4 minutes per song the first time; the stems stay in `datos/stems`. Result in `datos/results/chords-<run>.json` |
| `run --separation auto` (`medir_auto.bat`) | The same with automatic separation: MDX and Demucs, one kept per song (B8); the result is labelled `<version>-auto`. Takes about twice as long |
| `evaluate [OUTPUT] [--label NAME]` | Scores an output folder that is already processed (default: the latest run) |
| `compare A.json B.json` | Song by song, the difference between two results |
| `reference FOLDER corrected.gp5 [--no-bars]` | A hand-corrected `.gp5` as a reference (keep its bars as auto-cdlc wrote them) |
| `synthetic FOLDER` | References from the synthetic cases of `desarrollo/pruebas/sintetico.py` |
| `idmt FOLDER [--notes]` | Fingering (and transcription) on IDMT-SMT-Bass-Single-Track; gives `fingering_ok` (classic) and `fingering_ok_hand` (B6) |

`prepare` needs a cdlc-pack that can extract songs with their guitar arrangements (`--solo-guitarra`, since the guitar
bench of 11-12-2026). If the installed one can't, it downloads the latest build into `datos/cdlc-pack`. Since the
guitar bench, `prepare` also takes out each song's guitar arrangements (below); on a bench prepared before, running
`preparar.bat` again adds them and leaves the bass, the audio and the references as they are.

## Banco 2: the validation set (roadmap A3, 12-12-2026)

The 20 songs above are the **development** set: every default is chosen on them. Since 12-12-2026 the bench also has a
**validation** set: every other song with bass of the game's `songs.psarc` (about 50, with their guitar arrangements),
taken out apart into `datos/validation/`. Committee rule 6: what is switched on by default is decided on the development
set and **confirmed** on the validation set, which is never looked at to choose thresholds or variants. So:

- `preparar.bat` takes out both sets (`--set dev` only the 20). The 20 development songs are not touched: a bench
  prepared before keeps its references, audio and results; running `preparar.bat` again adds the validation set.
- `medir.bat --set dev|validation|both` processes the development songs (default), the validation ones or both, into
  the same run folder (`datos/outputs/<label>`), so a long run can be split: one night `--set validation`, another
  `--set dev`, with the same `--label`. Every run keeps each song's stems (MDX bass and no-bass; Demucs bass, drums,
  other and vocals) as Ogg Vorbis in `<song>/stems` (about 30 MB a song; `--no-stems` to skip). `--resume` goes on with
  a run that stopped (laptop asleep, window closed) without redoing the songs already done.
- `evaluate` (and `run` at the end) scores development song by song as always and, if the run has validation songs,
  prints the **validation total** (and which songs are missing, by name only) and the **difference with development**
  for each column, with its band of 2 standard errors. The rule for the score was written before any validation data
  (`DIFERENCIA_ESPERADA` in `banco.py`): about 12 points of spread between songs and 20 against ~50 songs give a standard
  error of the difference of about 3 points; the 20 songs were also used to tune defaults, which may make them look 1–2
  points better. Validation within 2 standard errors of −1.5 points of development is normal; below that band, probable
  overfitting to the development songs; above it, the development songs are harder than the rest of the disc (they were
  chosen for hard cases). The validation result is `datos/results/<label>-validation.json`, with totals only.
- The commands that try variants (`dd`, `durations`, `mutes`, `chordrules`, `chords`, `techniques`, `sections`,
  `fingering`, `guitar`) take `--set dev|validation|both` too (default `dev`). The validation set comes after a banner,
  **totals only**: every line that names a validation song is left out (the count is printed) and its result file
  (`…-validation.json`) keeps no song. `--show-validation` shows everything; use it only to understand a failure after a
  decision, never to choose.
- `chords` and `chordrules --source other` use the Demucs "other" stem the run kept, instead of separating again (when
  the run has no stems, as before: once, into `datos/stems`).
- `same A B`: two runs of the same songs against each other (two run folders, or two song folders): which separation
  each kept, whether Demucs used the seed, the stems (identical or how many dB apart) and the notes (F). With the Demucs
  seed (since 12-12-2026, roadmap A2) two runs should be identical.

| Command | What it does |
|---|---|
| `prepare [--set dev\|validation\|both]` | Takes out the development set, the validation set or both (default) |
| `run --songs "a,b"` | Only the songs whose name has one of those texts; the label gets `-some` |
| `run --long-lead-in yes` | The same with more silence in front of an early first note (L2); the label gets `-leadin`. `same` compares it with another run, that silence aside |
| `run --set dev\|validation\|both [--resume] [--no-stems]` | Processes one set or both into the same run folder; keeps the stems; `--resume` goes on with a run that stopped |
| `evaluate [OUTPUT] [--set …] [--show-validation]` | Development song by song; validation total and its difference with development |
| `same A B` | Two runs of the same songs: separation, seed, stems and notes against each other |

## Basic Pitch (roadmap B5, phase B1, 13-12-2026)

`basic_pitch.bat` (`banco.py basicpitch [RUN] [--set …] [--force]`) is rule 5's diagnostic before any Basic Pitch code goes
into the program: does Basic Pitch (Spotify, Apache-2.0) hear what pYIN and CREPE miss? It runs Basic Pitch on the bass stem
each song kept in a run with saved stems (by default the latest; since Banco 2 every run keeps them), so nothing is
separated again: about 10–30 s per song the first time, then read from `basicpitch.npz` in the song's folder. The first time
it downloads Basic Pitch 0.4.0 from PyPI (its published wheel, checked against its checksum) into `datos/basic-pitch` and
uses only its code and its ONNX model (230 KB) with the onnxruntime auto-cdlc already has: no TensorFlow, nothing installed.

It gives, against the official notes, four things and what each one would build, by criteria written before any data
(`PUERTA_BP`): (1) Basic Pitch alone, one note at a time, against our notes F (another transcriber if it wins by 0.03); (2)
whether its activation at our pitch tells our right notes from our wrong ones (AUC ≥ 0.80: drop or fix notes); (3) where it
hears another pitch at an official onset, who is right (Basic Pitch at least twice as often, on ≥ 2 % of our notes: take its
pitch); (4) whether the strength of the notes only it has tells official ones from extra ones (AUC ≥ 0.80: add them). If
nothing passes, B5 closes without code. Result in `datos/results/basicpitch-<run>.json`.

## Long notes split in two (roadmap B15, phase B2, 13-12-2026)

`partidas.bat` (`banco.py splits [RUN] [--set …]`) is rule 5's diagnostic before any code that joins notes: B14 found official
long notes that come out short in our charts, probably because the transcription cuts them in two (a kick bleeding into the
bass, or a swell of the string, read as a new pluck). It reads the bass and drums stems a run kept (by default the latest), so
nothing is separated or transcribed again: a few seconds per song.

It takes every pair of notes of ours in a row with the same pitch (at most 1 s apart) and labels it with the official chart:
**split** (no official note at the second one's onset: an extra note; "inside an official sustain" when the official note
rings past it) or **real** (the second one is an official note). It gives how many of our notes are the extra half of a split
pair, the ceiling of joining all of them (notes F), and how well each measure tells split from real (AUC): the two key ones,
the rise of the bass at the second onset and that rise minus the rise of the drums (a kick bleeding in rises in both), and as
data the drums' rise, the decay of the first note, the gap and the first note in beats and the place in the bar. Criteria
written before any data (`PUERTA_B15`): B15 is built only if the split pairs are ≥ 2 % of our notes, the ceiling is ≥ +0.01
notes F and a key measure has AUC ≥ 0.80 (or ≤ 0.20); otherwise it closes without code. Result in
`datos/results/splits-<run>.json`.

## The 20 songs

All from the Rocksmith 2014 disc, chosen to cover different cases:

| Song | What it tests |
|---|---|
| The Police – Every Breath You Take | Steady repeated eighths: the easy case |
| The Rolling Stones – Paint It, Black | Fast, repeated notes |
| Foo Fighters – Everlong | Fast picked eighths |
| Iron Maiden – The Trooper | Gallop: note density |
| Rush – The Spirit Of Radio | Busy line, section changes |
| Queen – We Are The Champions | 6/8: ternary grid |
| Joe Satriani – Satch Boogie | Shuffle |
| Aerosmith – Walk This Way | Syncopated funk |
| System Of A Down – Hypnotize | Low tuning |
| Bob Dylan – Knockin' On Heaven's Door | Slow and sparse |
| R.E.M. – Losing My Religion | Melodic line, position changes |
| The Kinks – You Really Got Me | 1960s recording |
| Muse – Knights Of Cydonia | Gallop with overdrive |
| Weezer – Say It Ain't So | Tuned down |
| Pantera – Cemetery Gates | Tuned down, clean and heavy parts, tempo changes |
| Oasis – Don't Look Back In Anger | Simple roots |
| Radiohead – Paranoid Android | Odd bars, changes of feel |
| Nirvana – Heart Shaped Box | Slow and heavy |
| Ramones – Blitzkrieg Bop | Fast punk eighths |
| Alice In Chains – Stone | Low, sludgy riff |

## Metrics

| Metric | What it measures |
|---|---|
| `notes_f` | F-measure of notes: onset within 50 ms and the same pitch |
| `onsets_f` | The same, ignoring pitch |
| `string_fret` | Matched notes on the same string and fret |
| `techniques` | Precision of the technique marks; 1.0 while nothing is marked (a missing technique costs nothing, a wrong one does) |
| `bars_f` | F-measure of bar starts within 70 ms |
| `repeated_recall` (`repeat` in the table) | Share of the official notes that repeat the one before (same pitch, at most 0.5 s later) that we found; not part of the score |
| `sec_f1`, `sec_f2` (`sec` in the table: 2 bars) | F-measure of the section boundaries within 1 and 2 bars, without the first section of each side (it always starts the song); not part of the score (A12) |
| `sec_names` | Share of the official bars whose section has our name (`modverse` counts as `verse`, `modchorus` as `chorus`) |
| `chorus_p`, `chorus_r` (`chor`: coverage) | Of the bars we call chorus, how many are an official chorus; of the official chorus bars, how many we find. The totals add up the bars of every song |
| `preview_chorus` | The preview (2.5 s in, after its fade-in) falls in an official chorus |
| `dd` | Dynamic difficulty (B11b; not part of the score): the official levels (every level is in the XML that `prepare` took out) against ours, at 25, 50 and 75 % of each phrase's hardest level, inside each official phrase that has levels. For each one: `keep` (of the official notes of that level that we play at all, the share we keep), `prec` (of our notes of that level that the official chart has, the share in its level), `dens` (how alike the share of each phrase's notes in the level is), `hand` (how alike the hand opening is: mean frets between the lowest and highest pressed within 0.5 s of each note, from the notes themselves, with a tolerance of one fret), `jumps` (anchor moves per minute; data only since 07-12-2026) and, as data, `share_*`, `moves_*` and `beat_*` (notes on a beat). `dd` = 100 × the mean of keep/prec F, `dens` and `hand` (the first measure, 67.6 for `notes`, used `jumps`). Columns `dd25_keep`, `dd50_dens`... in the results file |
| `dead_p`, `dead_r` (`mu.P`, `mu.R`; `mu.ref`: official dead notes) | Dead notes (B3; not part of the score): of our dead notes, how many fall on an official dead note (onset within 50 ms, pitch left aside), and of the official ones, how many we mark. The total adds up the counts of every song and also gives our wrong ones that fall on an official plucked note or on a palm mute, and the official palm mutes (counted only). A dead note against an official dead note at the same time counts as the same note in `notes_f`, whatever its fret, and is left out of `string_fret` |
| `dur_*` (`du.L`: official long notes, median \|end error\| in beats; `du+`: share of the official short notes we give a sustain) | Note durations (B14; not part of the score): the end of our note (onset + sustain; a note without sustain ends at its onset) against the official one, in the complete arrangement (each phrase's hardest level), on the notes matched by onset within 50 ms and pitch, dead notes left out. Error = ours − official (+ = ours lasts too long). For the official long notes (with sustain) and short ones: median and 90th percentile of \|error\| in ms and in beats (of the official beat), signed median and how many end more than ½ beat late; `dur_extra` / `dur_missing`: notes with a sustain the official one doesn't have, and the other way round. The total pools every note of every song and checks the criterion written on 09-12-2026, before the data: B14 closes without code if long median ≤ ⅛ beat, long p90 ≤ ½ beat and sustain too many ≤ 10 % of the short ones. The sustains are read from the official XML in `datos/extracted` |
| `score` | 100 × (0.55 notes + 0.2 string/fret + 0.2 bars + 0.05 techniques), spreading the weight of what a reference lacks |

The reference is the complete arrangement: for each phrase, its hardest level (what the game plays at
100 %); double stops count as one note per string. Pitches are compared as they sound: each side's note plus
its cent offset. When the tuning differs from the official one, `string_fret` is close to 0 and the table
says so. Only the stretch the reference covers counts (from its
first note to its last, one second either side).

## Guitar (roadmap G1 and G2)

The guitar can't be judged by playing it (the author has no guitar), so it is measured here, against the official
guitar arrangements of the same songs. `prepare` takes them out next to the bass, in `datos/extracted/<key>/`:
`lead_RS2.xml`, `rhythm_RS2.xml` and `combo_RS2.xml` (the main one of each kind the song has, with every difficulty
level, chord templates and hand shapes) and `guitar.json` (what was taken out, and the arrangements left out: a
song with two of the same kind keeps the main one, `represent`, and lists the rest).

`guitar` and `chords` read the complete arrangement (each phrase's hardest level) of both sides, with each note as
it sounds (tuning, capo: fret 0 with a capo is the capo's fret, cents), and score per beat of the official grid:

| Column | What it measures |
|---|---|
| chord beats (`chord`) | Beats where the official chord arrangement (rhythm, else combo, else lead) holds a chord: a hand shape (its chord template, arpeggios too) or, outside hand shapes, a chord ringing (its sustain or until the next event, at most 2 s). Each beat takes what most of it holds (8 points per beat) |
| chord label | From the sounding notes: root, kind (major, minor, fifth = root and fifth only, other = sus, octaves, clusters, with the bass note as root) and bass note. Added notes don't change a triad (Am7 is A minor: the triad on the bass note wins) |
| `ch_root` | Share of the chord beats where ours holds a chord with the same root |
| `ch_compat` | Same root and not major against minor (a fifth or an "other" takes either) |
| `ch_type` | Same root and kind, the inversion left aside |
| `ch_inv` | Same root, kind and bass note (the inversion counts) |
| `ch_prec` | Of the beats where ours holds a chord, the share where the official holds that chord (root and kind) |
| `mono_f` | F-measure of the single notes (onset within 50 ms and the same sounding pitch, as `notes_f` of the bass) against the official lead arrangement (else combo, else rhythm), only on the beats where the chord reference holds no chord; `mono_pc` the same with the octave left aside |
| `score` | 100 × (chord beats × F of `ch_type` and `ch_prec` + single-note beats × `mono_f`) / (both); a part with no official notes (or fewer than 10 single notes) is left out |
| `chg/bar` (`chg_bar`, `_ref`, `_sim`) | H2 (roadmap G5, phase E0, 18-12-2026; written before the data): chord changes per bar, ours / official, each side on its own and on the official bars. On the beats that hold a chord, in order, a beat whose root or kind differs from the previous chord beat's is a change (the bass note aside; beats with no chord or a single note in between are skipped). Changes / bars with at least one chord beat. `_sim` = 100 × (1 − \|ours − official\| / (ours + official)): 100 when they match, 0 when ours has none. Doesn't enter the score |
| `strum/bar` (`strum_bar`, `_ref`, `_sim`) | H2: strums per bar, ours / official: chord events (every chord the game shows, repeats inside a hand shape too; arpeggio notes are single notes) between the first and the last beat, divided by the bars with at least one. Doesn't enter the score |

The total gives the mean score, the chord columns pooled over every chord beat of the bench, their medians per song
and, for the 1.0 → 1.x gate, how many songs with chords on 20 % or more of their beats pass 80 % (`ch_type` and
`ch_compat`). Below it, the H2 line: over those same songs, the median per song of ours and of the official for chord
changes and strums per bar, their ratio, the median similarity and how many songs are within ±30 % (phase E1's gate reads
the chord changes: the median of ours within ±30 % of the official's). `chordrules` gives it per variant; its `madmom`
variant is the 1.0 baseline (the accompaniment as `--guitar accompaniment` writes it). `desarrollo/pruebas/acordes.py all FOLDER` checks it all on a synthetic case with a known answer (the
official combo against itself gives 100).

**G4, stage 1 (18-12-2026; document «Modelos para la guitarra de auto-cdlc»; everything on CPU).** Models instead of
hand-written rules, chosen by the bench:
- Sources: `g6s`, the guitar stem of Demucs htdemucs_6s (MIT; with auto-cdlc's Demucs seed), and `gsw`, the guitar stem
  of BS-Roformer SW (community weights, licence not stated, ~700 MB, several times slower). Both come with auto-cdlc's
  audio-separator; separated once and kept in `datos/stems/<song>_guitar-<source>.flac`.
- Recognizer `btc`: BTC (Park et al., ISMIR 2019), 170 classes. Code MIT, weights non-commercial (as madmom's).
  Downloaded once from the official repository at a fixed commit, only the inference files, each checked against its
  SHA-256 (`datos/btc`). 7ths and 6ths are written as their triad; sus2, sus4, dim and aug get their own shapes.
- Decision, written before the data (`PUERTA_G4_1`): a `*-grid` variant wins against `mix-cnn-grid` if, pooled over the
  gate songs, `ch_prec` rises 10 points or `ch_type` 5, and `ch_compat` loses at most 1. Validation must move the same
  way. Silence where the guitar is quiet only if the guitar stem's level separates official chord beats from the rest
  with AUC ≥ 0.80 (rule 5). `chords` prints the table, the level diagnostic and the winners; `g4_stage1` in its JSON.
- `modelos_guitarra.bat [run]` (default `0.9.3-b2`) runs both measures one after the other (development with `mix,g6s,gsw`,
  validation with `mix,g6s`, both with `cnn,btc`) and leaves `g4-dev.txt` and `g4-val.txt` in the auto-cdlc folder.
- **Measured 20-12-2026: no winner** (development: BTC on the mix +4.4 compat, +3.6 type, +2.6 precision; the guitar
  stems don't help; the guitar's level doesn't separate, AUC 0.59 and 0.58, because most beats with no official chord
  hold a single note: riffs, not silence).

**G4, stage 2 (written before the data; CPU).** `muscriptor [--model small] [--source mix,g6s,gsw]` (`muscriptor.bat`):
MuScriptor (Kyutai x Mirelo, 2026; code MIT, weights CC-BY-NC 4.0 on Hugging Face after accepting them) transcribes
each bench song into notes with their instrument. It runs apart from auto-cdlc with `uvx` (version pinned, its own
environment) and keeps each song's event stream in `datos/guitar/muscriptor-<model>/`. Its guitar notes become our guitar
part with no rule on top (notes within 40 ms are one event; a chord with 2+ pitches), scored like `guitar` (chords and
single notes). Decision (`PUERTA_G4_2`): mean score +10 over madmom on the mix (from the `chords` result `g4-e1`) or single
notes F ≥ 0.30, and in both cases `ch_compat` down 1 point at most; validation the same way. `muscriptor.bat` asks for the
Hugging Face login once if needed (the token stays on the PC) and runs development and validation.

**G4, stage 2b (written before the data; CPU, caches only).** `muscriptor --hybrid [--run 0.9.3-b2]`
(`muscriptor_hibrido.bat`, minutes): runs neither MuScriptor nor madmom again; it reads MuScriptor's event streams
(`datos/guitar/muscriptor-<model>/<song>/mix.json`) and madmom's CNN segments on the mix that `chords` kept
(`datos/guitar/chords-<run>/<song>/mix-cnn.json`), on the run's beat grid; a song without both is left out and said.
1. Diagnostic (rule 5, decides nothing): on the official chord beats of the gate songs, what MuScriptor holds (compatible
   chord, another root, same root but major against minor, single note, nothing), whether madmom is compatible there, and
   the ceiling of each fix in points of `ch_compat` (with the official chart: not a measure). Per song only in development.
2. Hybrids: **H-a** fill (madmom's chord on our beats where MuScriptor holds nothing), **H-b** madmom's root (MuScriptor's
   chords whose root differs from madmom's take madmom's root: a fifth or "other" keeps its shape, major or minor becomes
   madmom's) and **H-a+H-b**; MuScriptor and madmom as they are only as data (they must give stage 2 and `mix-cnn-grid`
   of `g4-e1`). Gate `PUERTA_G4_2` against `mix-cnn-grid`; winner: the most `ch_compat` of those that pass (within 0.5
   points, the simplest: H-a, H-b, H-a+H-b); the validation set must confirm it (the same gate). Block "G4 stage 2b",
   JSON `g4_stage2b` in `datos/results/g4-hib.json` (and `-validation.json`). Rules written above `HIB_DECIDEN` in
   `banco.py`. Nothing changes in the program.

**G4, stage 2c (written before the data; CPU, caches only).** `muscriptor --stage 2c [--run 0.9.3-b2]`
(`muscriptor_2c.bat`, minutes; the same caches as stage 2b, a song missing one is left out and said). Two rule-5
diagnostics, and a variant only for the one that passes:
1. **I1**, MuScriptor's single notes on official chords: on the official chord beats of the gate songs where MuScriptor
   holds a single note, the share of its notes there whose pitch class is in the official chord, split by what holds the
   official beat (a hand shape written as arpeggio, another hand shape, a chord event). **≥ 80 % in development → I3 is
   built**: in each half bar of our grid with no MuScriptor chord, 3+ single notes whose pitch classes are exactly a
   triad or a root and its fifth get a hand shape of that chord (as the game draws an arpeggio), keeping their notes.
   As data, the same on official single-note beats.
2. **I2**, who is right where MuScriptor and madmom disagree on our grid (other roots; or MuScriptor a single note or
   nothing against a chord of madmom): measures that don't read the official chart (MuScriptor's pitch classes inside
   madmom's chord in the beat and in the half bar, MuScriptor's notes in the beat, length of madmom's segment, madmom
   changing chord inside the beat, MuScriptor's instrument), AUC between "MuScriptor right" and "only madmom right"
   (judged with the official chart on our beats, as `ch_compat`). **A measure with AUC ≥ 0.80 or ≤ 0.20 in development
   → H-c is built**: on those beats, madmom's chord where the measure says so, with the Youden threshold of the
   development beats, kept in the development result and used as it is in validation.
3. Gate `PUERTA_G4_2C` (the user's decision I7): score +10 or single notes F ≥ 0.30 over madmom on the mix, and `ch_f`
   pooled over the gate songs not below madmom's. Winner: the most `ch_f` of I3, H-c and I3+H-c built and passing
   (within 0.5 points, the simplest). MuScriptor and madmom as they are only as data (they must give stage 2b). In
   validation the development decisions are used as they are, only totals are shown, and it says whether the development
   winner is confirmed. Block "G4 stage 2c", JSON `g4_stage2c` in `datos/results/g4-2c.json` (and `-validation.json`);
   `--tables` also prints the per-song tables of MuScriptor and madmom. Everything written above `PUERTA_G4_2C` in
   `banco.py`. Nothing changes in the program.

**G4, I8 (written before the data; CPU, caches only).** `muscriptor --stage i8 [--run 0.9.3-b2]` (`muscriptor_i8.bat`,
minutes): MuScriptor's guitar as the program writes it with `--guitar muscriptor` (real chord shapes, single notes
fingered in the song's tuning, between the first phrase and END), from MuScriptor's cache moved into the run's
arrangement time, against MuScriptor as it is and madmom on the mix. Criterion: score at most 2 points and `ch_f` at
most 0.02 below MuScriptor as it is, and still passing `PUERTA_G4_2C` against madmom; development decides, validation
must agree. It only says whether the option can be offered as it is: it stays off by default. JSON `g4_i8` in
`datos/results/g4-i8.json`. Written above `I8_PUERTA` in `banco.py`. Since 21-12-2026 it also writes the part without
the playability switches (`MUSC_TOCABLE`: two-note chords that are not fifths or octaves as single notes, very short
one-strum hand shapes joined to a neighbour) and counts, per minute, hand shapes, those shorter than 0.25 s, anchors,
anchor jumps of 5+ frets and impossible barres; the switches stay on only if they keep the I8 criterion and give 30 %+
fewer short hand shapes (`I8_TOCABLE`).

**F1, J5 and J6 (roadmap F1, 21-12-2026; written before the data; CPU, caches only).** `muscriptor --stage f1 [--run
0.9.3-b2]` (`muscriptor_f1.bat`, minutes; leaves `f1-dev.txt` and `f1-val.txt`): two diagnostics of rule 5 from the
MuScriptor caches the bench already has (`datos/guitar/muscriptor-small/<song>/mix.json`) and the run's bass XMLs; no
audio is processed. **J5, MuScriptor's bass as a third opinion:** MuScriptor's bass notes, on the run's grid (nearest
sixteenth) and in song time, with their notes F against the official bass next to ours (raw onsets and one note at a time
as data); then, for our notes labelled right or wrong against the official chart, whether MuScriptor agreeing (same pitch
within 50 ms) tells them apart with AUC >= 0.80 or <= 0.20, on all our notes and on those of unreliable pitch (the
candidates of the song's `muertas.json`). If it separates, the vote "MuScriptor as third opinion" is proposed with its
gate (+1 bass score point in development, not lower in validation), not built. **J6, lead or rhythm guitar:** on the
songs with official Lead and Rhythm, each MuScriptor guitar note is labelled Lead or Rhythm by the one it matches (50 ms,
same pitch); does the instrument MuScriptor gives it separate them (AUC of its instrument's Lead share in the other songs,
leave-one-out)? If it separates, two guitar arrangements are proposed; if not, J6 and G2 close. Validation only in totals
(rule 6) and must go the same way. JSON `f1` in `datos/results/f1.json`. Everything written above `F1_AUC` in `banco.py`.
Nothing changes in the program.

**J6b, lead or rhythm guitar by stereo image and register (roadmap G2, 23-12-2026; written before the data; CPU).**
`muscriptor --stage j6b` (`muscriptor_j6b.bat`, minutes; leaves `j6b-dev.txt` and `j6b-val.txt`): J6 again with other
measures, on the songs with official Lead and Rhythm. MuScriptor isn't run again; the bench's audio is opened only to see
where each note sits in the stereo image. Measures of each guitar note, a higher value meaning Lead: `center` (mid against
side energy at the note's harmonics), `height` (pitch), `alone` (fewer guitar notes sounding with it), `line` (on the top
line and moving by small steps), `register` (the last three together) and `all`. AUC inside each song, averaged over the
songs with 10+ notes of each label (4+ songs); as data, only the notes that overlap another one, and the pooled AUC. One
that reaches 0.80 in development and again in validation (totals only, rule 6) -> two guitar arrangements are proposed,
not built; if none, J6b and G2 close. JSON `j6b` in `datos/results/j6b.json`. Everything written above `J6B_MEDIDAS` in
`banco.py`. Nothing changes in the program.
**Measured on 23-12-2026: nothing separates in development** (best, `height`: 0.769; `center` 0.533), so J6b and G2 close
without code. In validation `height` gives 0.851 and `center` 0.445; validation only confirms, so it doesn't reopen it.

**K1, lead or rhythm guitar with an open separator (roadmap K1, K4 and K5, 23-12-2026; written before the data; CPU).**
`muscriptor --stage k1` (`muscriptor_k1.bat`; leaves `k1-dev.txt` and `k1-val.txt`): the audio is split before looking at
the notes. The song's guitar stem (htdemucs_6s, `g6s`; the ones in `datos/stems` are used, only missing ones are separated)
goes through **Listra92**, which predicts Lead; Rhythm is the rest. Both tracks stay in `datos/stems`
(`<song>_guitar-g6s_listra92-lead.flac` and `-rhythm.flac`) for K2. MuScriptor isn't run again. `--plan` only says what is
missing and about how long it would take (the `.bat` shows it first and waits for a key); it can be stopped and run again.
- **K1**, `listra`: the share of each guitar note's energy, at its harmonics, that is in the Lead track. J6's labels and
  J6b's rules: AUC inside each song, averaged over the songs with 10+ notes of each label (4+ songs). Gate: 0.80 in
  development and in validation (totals only, rule 6) -> K2 (MuScriptor on each track) is proposed, not built.
- **K4**, the impossible hand, with its own gate (0.80 in both sets): do the chords that don't fit one hand (the program's
  own fingering finds no shape in either official tuning) tell those that mix Lead and Rhythm notes from the rest?
- **K5**, `center` on the guitar stem: data only, it decides nothing.
- **Stop rule:** if K1 doesn't pass, the line closes and no other measure is tried on these songs. If a song's separation
  fails, nothing is decided until it is run again.
- **Listra92** ([listra92/MyModels](https://huggingface.co/listra92/MyModels), 337 MB): downloaded once from its author's
  page to `datos/listra92`, at a fixed revision, checked by SHA-256 and loaded with `weights_only=True`; it needs nothing
  auto-cdlc doesn't install. Its page says OpenRAIL++ but has no licence text, and a public question about
  redistributing it is unanswered: it is never in the repository or the downloads.

JSON `k1` in `datos/results/k1.json`. Everything written above `K1_AUC` in `banco.py`. Nothing changes in the program.

**Measured on 26-12-2026: nothing passes in development, nor in validation.** K1 0.638 (6 songs, 2 of them at 0.80 or more)
and 0.720 in validation (9 songs, 4); K4 0.677 and 0.685; K5 (data) 0.604 and 0.602. By the stop rule the Lead/Rhythm line
closes, and G2 with it: K2 (MuScriptor on each track) and K3 (two arrangements) aren't built.

**J4, joining the anchors the hand doesn't need (roadmap J4, 26-12-2026; written before the data; caches only).**
`muscriptor --stage j4 [--run 0.9.3-b2]` (`muscriptor_j4.bat`, a couple of minutes; leaves `j4-dev.txt` and `j4-val.txt`):
the MuScriptor guitar moves the hand almost once per hand shape. One rule, no variants (`juntar_anclas` in `auto_cdlc.py`):
an anchor joins the one before while all the frets they hold fit under one hand of four frets; open strings ask for no
position. Notes, chords and fingers don't change. Gate: anchors per minute 30 % fewer or more, score at most 0.5 points
and `ch_f` at most 0.005 lower, in development and again in validation (totals only, rule 6). Score and `ch_f` don't read
anchors, so they only check that nothing else moves; the fretted notes outside their anchor are counted as data. JSON `j4`
in `datos/results/j4.json`. Everything written above `J4_PUERTA` in `banco.py`.
**Measured on 26-12-2026: it passes and is confirmed.** Anchors per minute 46.0 -> 17.3 in development (-62 %) and 50.2 ->
24.3 in validation (-52 %); score and `ch_f` identical in both; notes outside their anchor 2087 -> 1488 and 3777 -> 2999.
On in the program since 27-12-2026 (the user saw fewer moves in the game); `guitar_join_anchors = no` in `config.txt` turns
it off. Whether it feels better to play is for guitarists to say.

**L4, right and wrong guitar notes of MuScriptor (roadmap L4, 26-12-2026; written before the data; MuScriptor isn't run
again).** `muscriptor --stage l4` (`muscriptor_l4.bat`, about 10 minutes, no pauses; leaves `l4-dev.txt` and
`l4-val.txt`): does one of two signals tell MuScriptor's right guitar notes (same pitch and onset within 50 ms as a note
of any official guitar arrangement of the song) from its wrong ones? `bp`, Basic Pitch's activation at that pitch from
-50 to +100 ms of the onset, on the guitar stem (`g6s`); and `energy`, that stem's level at the onset against the song's
loud part. Gate: mean AUC inside each song >= 0.80 (songs with 10+ right and 10+ wrong notes, 4+ songs), in development
and in validation (totals only, rule 6). If it passes, no rule is built: it is only noted. JSON `l4` in
`datos/results/l4.json`. Everything written above `L4_AUC` in `banco.py`.
**Measured on 26-12-2026: neither passes, closed.** Basic Pitch 0.658 in development (20 songs, 1 of them at 0.80 or
more) and 0.695 in validation (46 songs, 8); energy 0.530 and 0.501, no better than chance.

**M0 to M5, the guitar roadmap of 27-12-2026 (written before the data; from the caches).** `muscriptor --stage m0`, `m2` and
`m5` (`muscriptor_m.bat`, a few minutes; leaves `m0-dev.txt`, `m0-val.txt` and so on): the guitar the program writes from
MuScriptor small, against every official guitar arrangement of the song. Criteria and definitions, above `M0_PARTIDA` in
`banco.py`; JSON `m0`, `m2`, `m5` in `datos/results`. **Measured on 27-12-2026** (20 development songs, 46 of validation):
- **M0, measure.** Of the official notes we have, on the same string and fret: 63.2 % (validation 37.9 %). Right notes
  MuScriptor heard and lost when written: 13.0 % (19.4 %). Long notes: none written, 1762 official ones (4811). It
  reproduces the loose analysis it comes from (63 % and 13 %).
- **M1, chord shapes by the notes heard: doesn't pass, closed.** Position 63.2 -> 61.7 % in development, with a gate of 72 %;
  notes lost 13.0 -> 11.8 %, score 50.88 -> 51.10. The shapes do get closer to what was heard, but that doesn't say where
  on the neck it is played. Not measured in validation. Code in the branch `m1-m3-guitarra`.
- **M2, long notes: doesn't separate, closed.** MuScriptor's length in beats: AUC 0.630 and 0.618, with a gate of 0.80.
- **M3, lowered 6th string: not confirmed.** In development it puts Everlong right and spoils none (score +0.28); in
  validation it puts one right and spoils one (score +0.49), and the gate was none spoiled. Code in the same branch.
- **M4, helping MuScriptor: the pilot doesn't win, closed.** Six development songs, with a gate of 1 point or more: 58.45
  now; 57.63 with the mix and the list of instruments (A); 49.35 with the kept guitar stem (B). The other 14 songs
  weren't run. Code (`--stage m4`) in the branch `m4-instrumentos`.
- **M5, palm mute: not confirmed.** Brightness 0.779 in development and 0.852 in validation, with a gate of 0.80 in both;
  decay 0.476 and 0.540. Nothing is built.
- **How sure M3 and M5 are (28-12-2026; 95 % intervals over the songs).** M3 changed 6 tunings in both sets: 2 ended right and
  1 was spoiled. M5's brightness: 0.779 [0.678, 0.862] over 7 songs and 0.852 [0.795, 0.905] over 19, so the gate falls inside
  both. M1 to M5 stay closed: no gate is changed with the songs that gave the result.

**N1 to N4, where the MuScriptor guitar goes wrong (28-12-2026; written before the data; from the caches).** `muscriptor --stage
n1` and `n3` (`muscriptor_n.bat`, about a minute). Criteria above `N1_CAUSAS` in `banco.py`. Intervals: 95 %, over the songs.
- **N1, why the position differs: the chords.** Share of the notes in another place, and what the position would gain with all
  of them right:

  | Cause | Development | Validation |
  | --- | --- | --- |
  | Chord | 53.0 %, +19.5 [8.5, 35.7] | 46.7 %, +29.0 [19.0, 39.1] |
  | Tuning that isn't the official one | 25.8 %, +9.5 [0.0, 25.9] | 44.0 %, +27.3 [14.6, 41.5] |
  | Single note | 19.1 %, +7.0 [2.6, 14.6] | 8.0 %, +5.0 [2.8, 7.8] |
  | Another official arrangement (the measure's fault) | 2.1 %, +0.8 | 1.3 %, +0.8 |

  In the chords, the official one is on a higher fret 91 % of the times (97 % in validation).
- **N2, barres for the electric guitar: doesn't pass, closed.** Major and minor chords heard mostly from an electric guitar take
  no open shape. Development: position 63.2 -> 70.1 % [53.5, 82.0] with a gate of 72 %, jumps per minute 3.44 -> 4.14 with a
  limit of 10 % more; score, chords and barres the same or fine. 8 songs better and 2 worse; Ramones, 2.8 -> 71.6 %, weighs a
  lot. Not measured in validation. Code (`--stage n2`), off, in the branch `n2-cejilla-electrica`.
- **N3, where the notes heard get lost: no candidate.** Right notes lost and false ones removed, by step:

  | Step | Development | Validation |
  | --- | --- | --- |
  | Chord heard changed for a shape | 2854 / 5070 | 6597 / 12220 |
  | Chord with no shape | 670 / 1348 | 2512 / 4974 |
  | Stroke of two notes left as one | 344 / 738 | 844 / 1139 |
  | Short chord joined to its neighbour | 297 / 409 | 904 / 1255 |
  | Moved by octaves | 26 / 66 | 370 / 130 |
  | Other | 22 / 177 | 62 / 1044 |

  As data: the shapes add notes that weren't heard, 1274 right and 8668 false (1700 and 22219 in validation).
- **N4, new songs to measure palm mute again: none** outside both sets, with a need of 20. M5 stays closed.
- **N5, why the tuning isn't the official one: we don't use the low notes of the bass.** `muscriptor --stage n5` (under a minute;
  leaves `n5-dev.txt` and `n5-val.txt`); criteria above `N5_CAUSAS`. Our guitar copies the bass, and in the 16 songs (2 of 20 and
  14 of 46) the bass's tuning is wrong too. In none is it only the cents, or a guitar tuned unlike its bass.

  | Cause | Development | Validation |
  | --- | --- | --- |
  | Too high, and the official bass goes under our lowest string | 1 | 7 |
  | Too high, but the official bass hardly goes under it | 0 | 1 |
  | Too low | 0 | 3 |
  | The lowest string is right, the others aren't | 1 | 3 |

  In 7 of the 8 songs of the first cause MuScriptor's guitar does go under our 6th string (M3's rule), and in none of the other
  8. Ceiling, with the official tuning written: position 63.2 -> 66.4 % (+3.1 [0.0, 8.6]) and 37.9 -> 49.9 % (+11.9 [5.5, 19.6]),
  so it is worth working on (5 or more in validation). N1's ceiling for this cause, 27.3, was too high: with the right tuning many
  chords are still in another place. Nothing is built; M3 stays closed.

**P1 to P4, the bass's tuning (28-12-2026): no single cause, so no change is tried.** N5 blames the bass's tuning, and development
has too few wrong ones. 49 new songs, those of the game's `rs1compatibilitydisc_p.psarc`, go to a bench of their own, `datos/rs1`:
`prepare --psarc <file> --all --set dev` and `run --set dev --label p2 --separation auto` with `AUTO_CDLC_BANCO` there, and
`tuning --stage p1` (without it) splits them at random. Then `tuning --stage p2 --group decide|confirm` and `tuning --stage p3`
(seconds, no audio). Criteria above `P1_SEMILLA` in `banco.py`.

| P2, wrong bass tunings | Songs | Wrong | Not in E standard | Wrong among these |
| --- | --- | --- | --- | --- |
| Deciding, old and new | 20 + 25 | 3 + 5 | 6 + 5 | 3 + 4 |
| Confirming, old and new (totals only) | 47 + 24 | 15 + 5 | 16 + 4 | 12 + 4 |

- P3, where the right tuning gets lost in the 8 deciding songs: it competes and loses 3; the low notes are heard but it doesn't get to
  compete 3; it isn't in the program's list 1; other 1. A cause needed half of them (4): **P4 isn't built**.
- As data, seen afterwards and not measured: on Everlong and Slither the final notes have plenty under E1 (106 and 426), but
  `elegir_afinacion` only looks at them when pYIN already goes under E1.

**B2, G1 and G2, MuScriptor's bass choosing its tuning and a simple guitar (28-12-2026; written before the data; from the
caches): neither passes in development, so validation wasn't measured.** `muscriptor --stage b2`, `g1` and `g2` (about a minute each).
Criteria and exact definitions above `B2_PUERTA` in `banco.py`. 20 development songs; intervals: 95 %, over the songs.
- **B2, the tuning chosen from the notes MuScriptor's bass writes: doesn't pass, closed.** The same rule as always
  (`elegir_afinacion`), reading those notes instead of pYIN's, against J5b's V4 as it is. It puts 1 of the 3 wrong tunings right
  (Everlong) with a gate of 2, and spoils none; bass score 78.22 -> 78.36 (+0.15 [0.00, 0.45]). The other two stay as they were:
  Hypnotize, still in C# standard and not Drop C#, and You Really Got Me, which officially sounds a semitone over E standard, a
  tuning that isn't in the program's list.
- **G1, that tuning in the guitar: not measured**, because it needed B2.
- **G2, only the chords on the strong beats: doesn't pass, closed.**

  | Development | Now | G2 | Change | Gate |
  | --- | --- | --- | --- | --- |
  | Right, of the notes written | 47.4 % | 46.9 % | -0.5 [-4.6, +2.7] | 60 % or more |
  | `ch_f` | 0.5485 | 0.5061 | -0.042 [-0.069, -0.017] | -0.02 at most |
  | Jumps of 5+ frets per minute | 3.44 | 1.01 | -2.43 | not higher |
  | Notes written | 59723 | 13395 | | |
  | Official notes we have | 28344 | 6282 | 22062 no longer played | |

  The chords on the strong beats are right as often as the rest: better in 10 songs and worse in 10. The program's side of it is, off,
  in the branch `g2-guitarra-sencilla`.

**Q1, the bass with two ears (1-1-2027; written before the data): passes in development, NOT confirmed in validation, closed.**
`muscriptor --stage q1` (`bajo_q1.bat`; a minute and a half in development, three in validation; caches only). MuScriptor's bass (V4) and, where it
goes quiet for 4 s or more, our notes. Criteria above `Q1_JUEZ` in `banco.py`.

  | | Development (20 songs) | Validation (46) | Gate |
  | --- | --- | --- | --- |
  | Official notes in a gap with MuScriptor's bass | 4.3 % [1.5, 7.5] | 1.4 % [0.5, 2.6] | 1 % or more, to be able to judge |
  | Of those, recovered | 52.6 % [29.7, 70.4] | 56.4 % [43.7, 75.2] | 50 % or more |
  | Filling notes that are right | 58.7 % [42.4, 74.0] | **29.7 %** [16.7, 45.1] | 50 % or more |
  | Bass score against V4 | +0.89 [+0.15, +1.99] | -0.02 [-0.27, +0.27] | -0.3 at most |

  In validation MuScriptor is mostly quiet where the official bass is quiet too: seven of every ten notes we would put there are wrong.
  Nothing was built.

**Q9, today's pick index (1-1-2027; written before the data): doesn't pass, closed.** `learn --stage q9` (`pua_q9.bat`, seconds). The
`indice_pua` each song keeps against `bassPick` of the official bass, on P1's groups (45 songs decide, 71 confirm). Criteria above
`Q9_MIN` in `banco.py`. Picked and not picked: 23 and 22 songs to decide, 33 and 38 to confirm, so it can be decided. AUC **0.435**
[0.271, 0.603], with a gate of 0.80: the index doesn't tell a pick from fingers. Today's threshold (7 dB) is right in 23 of 45 songs and saying
always "fingers" in 22. "confirm" wasn't measured.

**Q31, which of our notes are right (1-1-2027; written before the data): PASSES, in both groups.** `learn --stage q31`
(`aprender_q31.bat`, three minutes a group; caches only). Learned from the official charts of the 45 songs of "decide", in five parts by
artist: no figure comes from a song by an artist seen while learning. Fifteen measures of each note, and the ones with a low probability
of being right go. Criteria above `Q31_SEMILLA` in `banco.py`.

  | | Decide (45 songs) | Confirm (71) | Gate |
  | --- | --- | --- | --- |
  | AUC, right notes against wrong ones | 0.849 (trees; logistic 0.830) | 0.854 | 0.80 or more in "decide" |
  | Bass score | 69.33 → 72.10: **+2.76** [1.85, 3.58], up in 38, down in 7 | 68.55 → 71.35: **+2.80** [2.04, 3.47], up in 61, down in 9 | +1 or more in "decide", not lower in "confirm" |
  | Notes F | 0.601 → 0.652 | 0.600 → 0.650 | |
  | Onsets F | 0.727 → 0.760 | 0.740 → 0.767 | |
  | String and fret | 0.722 → 0.721 | 0.687 → 0.690 | |
  | Repeated notes recalled | 0.765 → **0.692** | 0.797 → **0.704** | |
  | Notes per song | 740 → 537 | 795 → 554 | |

  Probability under 0.4: the note goes. The price is in two rows: three in ten notes go, and with them some good repeated ones. What says
  the most is how much the bass stem rises at the note (+), its place in the beat (off the beat, worse), its loudness and whether pYIN and
  CREPE agree with its pitch. Nothing was built: whether and how is to be decided.

**Q32, the costs of the hand learned from the official lines (1-1-2027; written before the data): doesn't pass, closed.** `learn --stage
q32` (`aprender_q32.bat`, three minutes). 200 combinations at random of `MANO_*`. On our notes of "decide", the official string and fret go
from 0.722 to 0.750: **+0.029** [-0.006, +0.073], with a gate of +0.03, up in 18 songs and down in 18, and no other column lower. On the
official lines themselves, 0.751 with today's costs and 0.014 more out of each part. "confirm" wasn't measured.

**Q33, the tuning by a learned linear score (1-1-2027; written before the data): doesn't pass, closed.** `learn --stage q33`
(`aprender_q33.bat`, seconds). In "decide" it puts right **3** of the 8 songs that are wrong today (the 3 the gate asked for) but **spoils 1**
(the gate: none). "confirm" wasn't measured.

**Q34, the pick by four measures (1-1-2027; written before the data): doesn't pass, closed.** `learn --stage q34` (`aprender_q34.bat`, a
minute). Measured because Q9 failed for its AUC. AUC **0.271** [0.128, 0.423] in "decide", with a gate of 0.80, and worse than the index alone
(0.435). Each measure on its own is between 0.43 and 0.50: none of them tells a pick from fingers. "confirm" wasn't measured.

**Q15, FiloBass as a second opinion on our bass (1-1-2027; written before the data): doesn't pass, closed.** `muscriptor --stage q15 --set dev`
(`filobass_q15.bat`; leaves `q15-dev.txt`; 17 minutes on CPU). `filobass_20000_iterations.pth` of hf_midi_transcription (MIT), in R1's environment,
on the kept bass stem of D1's six songs. Its network is the one in github.com/xavriley/piano_transcription_inference: PyPI's package of the
same name downloads another model over a file this small. Criteria above `FILOBASS_SHA256` in `banco.py`.

  | Six songs | | Gate |
  | --- | --- | --- |
  | AUC, our right notes against the wrong ones by its agreement | **0.789** (3 songs of 6 at 0.80 or over) | 0.80 or more |
  | Our notes that are right | 61.0 % of 5394 | |
  | Of the ones it agrees with | 86.4 % of 2735 | |
  | Right ones it doesn't agree with | 28.2 % | |

**Q17, MuScriptor medium (1-1-2027): not measured.** Its weights ask for the licence to be accepted on Hugging Face with an account, and that
wasn't done.

**Q16, Guitab for the guitar's string and fret (1-1-2027; written before the data): doesn't pass, closed.** `muscriptor --stage q16 --set dev`
(`guitab_q16.bat`; leaves `q16-dev.txt`; 11 minutes on CPU). Guitab (E25, non-commercial weights) hears nothing new here: it only chooses the
string and fret of the notes the program already writes from MuScriptor, in the 15 development songs in standard E, on the kept guitar stem.
Criteria above `Q16_PUERTA` in `banco.py`.

  | 15 songs, 23,434 notes | The program's fingering | Guitab's | Gate |
  | --- | --- | --- | --- |
  | On the official string and fret | 68.9 % [47.0, 83.3] | **66.0 %** [47.1, 78.6] | 72 % or more |
  | `ch_f` | 0.5371 | 0.5371 | not lower |

  It is better in 7 songs, worse in 7 and the same in one.

**L2, more time before the first note (26-12-2026).** Gate: the same notes and the same timing as without the option,
the added silence aside. **Passes** on R.E.M. (the only development song that starts before second 8): its first note
goes from 2.900 to 10.000 s, F 1.000, same strings, frets and techniques, times within 1.0 ms and bars within 0.0 ms. **Correction (27-12-2026):** that first note
was a false one, in the silence the recording starts with (fixed since), so R.E.M. didn't need the option. Checked again
on a song whose bass does start at once (354 notes, first one from 3.058 to 10.001 s, same strings and frets, times
within 1.0 ms, beats and audio within 0.0 ms) and tried in the game: on by default since then. The scores don't change
with it: every time is compared with the lead-in silence taken off.

**J7 and L3, processing again from the kept stems (26 and 27-12-2026).** Gate, written before the data: the same notes
as separating again (L3: F >= 0.99 on at least 5 development songs). **Measured: doesn't pass, not in the program.** F
0.979, 0.969, 0.960, 0.979 and 0.929 (Queen, R.E.M., Ramones, Hypnotize, Kinks), with 229 s a song instead of 451. The
stems are kept as Ogg Vorbis, which loses quality; two runs from the same stems, or separating twice, do give identical
notes. The code is in the branch `j7-l3-stems-guardados`. Measuring it uncovered that CREPE's noise depended on what
had run before it; it now has its own seed (`CREPE_SEMILLA`).

**J5b, MuScriptor's bass as a third opinion (roadmap J5b, 22-12-2026; written before the data; CPU, caches only).**
`muscriptor --stage j5b [--run 0.9.3-b2]` (`muscriptor_j5b.bat`, minutes; leaves `j5b-dev.txt` and `j5b-val.txt`)
rewrites our bass notes with MuScriptor's and scores the result like `evaluate`. Each variant changes the notes in a
temporary copy of the song's folder; the program's own code fingers them again (on the tuning the song already had) and
writes the XML and its levels, as `--regenerate` does. No audio is opened, the run isn't touched, and the reference is our
bass rewritten the same way with its notes untouched (which must score as the run did; it says so if not). "Agreement":
a MuScriptor bass note on our grid within 50 ms with the same pitch. Only `acoustic_bass`, `electric_bass` and
`contrabass` count as bass (not `bassoon`).
- **V1**: our notes of unreliable pitch (candidates of `muertas.json`) without agreement are dropped.
- **V2**: those notes take MuScriptor's pitch if it has a note within 50 ms; with none, they are dropped.
- **V3**: as V2, on all our notes.
- **V4**: MuScriptor's bass instead of ours, on our grid, one note at a time.

Gate: +1 bass score point or more in development and not lower in validation. The winner is chosen in development only
(the highest score; of those less than 0.5 below it, the simplest) and validation confirms that one or nothing goes in.
Notes F, string/fret and repeat are shown too; song by song in development only (rule 6). JSON `j5b` in
`datos/results/j5b.json`. Everything written above `J5B_VARIANTES` in `banco.py`. Nothing changes in the program.

**Phase E1 (roadmap G5, 18-12-2026; rules, gate and winner written before the data, above `G1_PARAMS` in
`auto_cdlc.py`; all off in the program).** Strong beats: the first beat of each bar and, in bars of an even number of 4
or more beats, the middle one; a half bar is a strong beat and the beats up to the next one.
- **H7** (`bajo`), the bass guides the root: the bass note of a beat is our note attacked on it (within an eighth of a
  beat), else the one still sounding across it, from the run's `analisis.json`. On each half bar, if madmom's chord on
  the strong beat has a bass note that is not its root, third or fifth, the root becomes the bass note on the beats of
  that half bar with that chord, major or minor by the chroma. Nothing changes with no chord, with no bass note on the
  strong beat, or with the bass on a chord tone (C/E stays C).
- **H6** (`quinta_dudosa`), on top of H7: a run of the same chord whose third is weak (as rule 1, no distortion
  condition) or whose two thirds are within 75 % of each other becomes a fifth. Judged with `ch_compat`.
- **H1** (`ritmo_armonico`), only measured: each half bar takes its majority label, one-beat chords join the neighbour.
- **Gate:** median per song of chord changes per bar within ±30 % of the official and pooled `ch_compat` at most 1 point
  below madmom's (`d.compat` and `E1` columns). **Winner:** of H7 and H7+H6 passing, the higher `ch_compat`; to be
  confirmed in validation in the same direction (rule 6). The result file keeps it as `e1_winner`.
- Data only: `H6`, `H1`, `H7 every beat`, `H7 attack only`, `H7 kind madmom`, `H7 root only`, `H7+H6 pair 0.6/0.9`,
  `H7+H1`.
- Validation: the run must have `chords`' madmom segments for its validation songs: `chords RUN --set validation --source
  mix --recognizer cnn` (about a minute per song), then `chordrules RUN --set validation`.

## IDMT-SMT-Bass-Single-Track

[IDMT-SMT-Bass-Single-Track](https://zenodo.org/records/7544099) has 17 bass lines with string and fret
annotated. `idmt` passes their notes, in order, through auto-cdlc's fingering and gives the share on the
annotated string and fret (the measure for roadmap B6). The annotation reader takes XML (one element per
note with onset, offset, pitch, string and fret) or a text table `onset offset pitch string fret`. It has not
been tried on the real files yet.

---

## Español

[English](#evaluation-bench-roadmap-b1) | **Español**

`banco.py` da un número por canción, y un total, para una versión de auto-cdlc. Ningún cambio de detección se
activa por defecto sin este número (regla 2 del roadmap), y la puerta de la 0.7 a la 0.8 es que el banco dé un
número por canción para la 0.7 (la línea base).

Las referencias son los **arreglos de bajo de las canciones que trae Rocksmith 2014**: transcripciones hechas
por los transcriptores de Ubisoft, con técnicas (slides, ligados…) y sincronizadas con el audio del propio
juego. Nadie tiene que corregir nada a mano. Se sacan del `songs.psarc` del juego (o de cualquier `.psarc`,
como un CDLC) junto con su audio, y se quedan en tu ordenador: git ignora `desarrollo/banco/datos/` y no se
envía nada a ninguna parte. Esta carpeta viene con el programa desde la 0.7.

### Uso (Windows)

1. Cierra Rocksmith.
2. Haz doble clic en **`preparar.bat`**. Busca el `songs.psarc`, saca las 20 canciones del banco (arreglo de
   bajo, arreglos de guitarra y audio) y escribe sus referencias. Basta con hacerlo una vez. Si no encuentra el juego, arrastra el
   archivo `songs.psarc` (está en la carpeta del juego) encima de `preparar.bat`. Las canciones que encontró
   quedan en `datos/songs_found.txt`.
3. Haz doble clic en **`medir.bat`**. Procesa las 20 canciones con la versión instalada (sin crear ningún
   `.psarc` y sin enviar nada: unos 3–4 minutos por canción) y saca la tabla de puntuaciones. El resultado se
   guarda en `datos/results/<versión>.json`. Desde la 0.8.2 ese archivo guarda también, de cada canción, lo que
   vio el programa (afinaciones candidatas, ataques, niveles, fiabilidad), así que basta con enviarlo para
   estudiar una canción que sale mal.
4. **`puntuar.bat`** vuelve a puntuar la última medida sin procesar nada (un minuto): para cuando cambia el
   propio banco.
5. Para comparar dos versiones: `uv run python desarrollo/banco/banco.py compare datos/results/0.7.0.json
   datos/results/0.7.1.json`.

En Linux o macOS, lo mismo desde la carpeta del programa: `uv run python desarrollo/banco/banco.py prepare` y
`... banco.py run`.

| Orden | Qué hace |
|---|---|
| `prepare [ARCHIVO] [--all] [--again]` | Referencias y audio desde `songs.psarc` (mira todos los que haya junto a una carpeta `dlc` y usa el que tiene las canciones del banco) o desde el `.psarc` indicado; `--all`: todas las canciones con bajo, no solo las 20 |
| `run [--label NOMBRE]` | Procesa el audio del banco con esta versión y lo puntúa |
| `run --separation demucs` (`medir_demucs.bat`) | Lo mismo con el separador Demucs; el resultado se llama `<versión>-demucs` |
| `run --fingering hand` | Lo mismo con la digitación por posición de la mano (B6); el resultado se llama `<versión>-hand` |
| `fingering [SALIDA]` (`digitacion.bat`) | Calibración de B6 en minutos: vuelve a digitar las notas de una medida con el coste clásico y con la digitación por mano con muchos costes, y da cuerda/traste de cada uno (sin procesar audio) |
| `run --crepe-octave pyin` | Lo mismo quedándose con la octava de pYIN cuando CREPE dice una octava más arriba o más abajo; el resultado se llama `<versión>-pyin` |
| `run --quantize soft` (`medir_suave.bat`) | Lo mismo con cuantización suave y rejilla de tresillos en las partes con shuffle (B7); el resultado se llama `<versión>-soft` |
| `run --techniques all` (`medir_tecnicas.bat`) | Lo mismo con técnicas (B2); el resultado se llama `<versión>-all` y cada canción guarda `contorno.npz` (contorno de tono y notas, 1 MB más o menos) para `techniques`. La tabla gana precisión y cobertura de slides (`sl.P`, `sl.R`) y el total da precisión y cobertura de slides, ligados y bends, sumando las cuentas de todas las canciones |
| `techniques [SALIDA]` (`tecnicas.bat`) | Calibración de B2 en minutos: con los `contorno.npz` de una medida con técnicas, repite técnicas, cuantización, digitación y XML con varios umbrales (`VARIANTES_TECNICAS`) y da score, notas F y precisión/cobertura de slides, ligados y bends de cada uno, y por canción dónde caen las marcas (sin procesar audio) |
| `sections [SALIDA]` (`secciones.bat`) | A12 en minutos, sobre cualquier medida: vuelve a buscar las secciones con el reparto fijo, con nombres con y sin letra y con varios umbrales (`VARIANTES_SECCIONES`), escribe el XML como auto-cdlc y puntúa sus secciones frente a las oficiales (sin procesar audio). La letra se baja de LRCLIB (hace falta internet la primera vez) y se guarda en `datos/lyrics`; `--offline` usa solo esa, `--no-lyrics` ninguna |
| `run --sections named` | Lo mismo con secciones con nombre; el resultado se llama `<versión>-named`. Va sin internet, así que sin letra: para la letra, `sections` sobre la medida |
| `dd [SALIDA] [--only]` (`dificultad.bat`) | B11b en segundos, sobre cualquier medida: vuelve a escribir el XML con los niveles graduados por el pulso (`notes`, como hasta la 0.9.0) y por la mano (`hand`) con varios límites (`VARIANTES_DD`), y por el riff (`riff`, con variantes de sus pesos y su curva de densidad) y compara sus niveles de dificultad con los oficiales (sin procesar audio). Necesita `datos/extracted`, que deja `prepare`. `--only`: solo `notes` y `hand` tal como están |
| `run --dd hand` | Lo mismo con los niveles graduados por la mano; el resultado se llama `<versión>-ddhand` |
| `mutes [SALIDA] [--only]` (`muertas.bat`) | B3 en segundos, sobre cualquier medida: las notas muertas oficiales (y los palm mutes) de cada canción, las notas muertas de nuestro XML tal como salió y, de las candidatas a nota muerta de cada canción, las que se marcan con `MUERTAS_PARAMS` y con otros umbrales (`VARIANTES_MUERTAS`), puntuadas frente a las oficiales (sin procesar audio). Las candidatas salen del `muertas.json` de cada canción (toda medida hecha con la 0.9.2 o posterior lo guarda, sea cual sea `mutes`) o, en una medida anterior con técnicas (`medir_tecnicas.bat`), de su `contorno.npz` y su `.ogg`. Dice si se cumple la puerta propuesta antes de ver los datos (precisión ≥ 80 % con ≥ 30 marcadas, ninguna canción con ≥ 5 marcadas por debajo del 50 %). `--only`: solo los umbrales tal como están. Resultado en `datos/results/mutes-<medida>.json` |
| `run --mutes on` | Lo mismo con notas muertas en la tablatura; el resultado se llama `<versión>-mutes` (para ver su efecto en `score` y `notes_f`) |
| `durations [SALIDA] [--only]` (`duraciones.bat`) | B14 en segundos, sobre cualquier medida: el final de nuestras notas frente al de las oficiales en el XML tal como salió y en el XML reescrito desde `analisis.json` con `durations` apagado y encendido con varios umbrales (`VARIANTES_DURACIONES`: corte de 9 a 30 dB bajo la nota, silencio de 40 a 50 dB, sustain desde ½ o 2 tiempos, el alargado de los niveles fáciles en la versión completa...), sin procesar audio. Los finales de nota salen del `duraciones.json` de cada canción (toda medida hecha con la 0.9.2 o posterior lo guarda, sea cual sea `durations`) o, en una medida anterior con técnicas (`medir_tecnicas.bat`), de su `contorno.npz`; sin ellos solo valen las variantes que no cortan notas. Dice si se cumple el criterio escrito antes de ver los datos (cerrar B14 sin código) y, para `on`, si se cumple la regla para activarlo. Necesita `datos/extracted`. `--only`: solo off y on tal como están. Resultado en `datos/results/durations-<medida>.json` |
| `run --durations on` | Lo mismo con las notas cortadas por la energía del bajo; el resultado se llama `<versión>-durations` |
| `times SALIDA [OTRA]` (`tiempos.bat`) | A5, sin audio: segundos de cada fase de cada canción (separación MDX, separación Demucs, espera del pulso, transcripción, resto) con su media y mediana, de una carpeta de medida o de un resultado (`datos/results/<etiqueta>.json`, o solo la etiqueta). Las medidas hechas con la 0.9.2 o posterior guardan las fases (`fases_s`); las anteriores se estiman con sus pasos (el MDX lleva entonces la espera del pulso, y la transcripción de Demucs se toma igual que la de MDX; salen marcadas con `~`). Dice cuánto más rápida podría ir una canción como mucho si el MDX o Demucs no tardaran nada. Con una segunda medida, compara sus medias (CPU frente a GPU, por ejemplo). `evaluate` también da la línea del tiempo por fase |
| `guitar SALIDA [--file PATRÓN] [--ref lead\|rhythm\|combo]` (`guitarra.bat`) | G1/G2, sin audio: puntúa una transcripción de guitarra (un XML de guitarra de Rocksmith en la carpeta de cada canción; por defecto `*_guitar_RS2.xml`, el que escribe auto-cdlc) frente a los arreglos de guitarra oficiales: acordes por pulso y notas sueltas (ver "Guitarra" abajo). Resultado en `datos/results/guitar-<carpeta>.json` |
| `chordrules [SALIDA] [--source mix\|other] [--only]` (`reglas_acordes.bat`) | G1, sin procesar audio: los acordes de guitarra tal como los escribe `--guitar chords` (madmom en la rejilla de la medida, quintas, pulsos que quedan para notas sueltas, formas de verdad), reescritos a partir de los segmentos de madmom que guardó `chords` en `datos/guitar/chords-<medida>` con las reglas de G1 tal cual y 19 variantes, y las reglas de la fase E1 (H7, H7+H6, H7+H6+H1 y 9 variantes más como dato, ver abajo); las medidas de las reglas (croma de la mezcla por pulso, su saturación) se leen del audio del banco una vez (segundos por canción) y se guardan como `<fuente>-g1.json`. Da la tabla por canción, la tabla sumada sobre las canciones de la puerta frente a madmom tal cual y frente a la puerta 1.0 → 1.x, si cada regla se queda según el criterio escrito antes de los datos, y un diagnóstico (no decide nada): cuánto separa cada medida las quintas oficiales de las tríadas y los acordes oficiales de los pulsos sin acorde (cuartiles y AUC), y la saturación de la mezcla de las canciones con y sin quintas oficiales. Las dos reglas están apagadas en el programa desde la medida del 12-12-2026. Resultado en `datos/results/chordrules-<medida>.json` |
| `chords [SALIDA] [--source mix,other,g6s,gsw] [--recognizer cnn,deepchroma,btc]` (`acordes.bat`) | La línea base de acordes antes de G1, sin código de transcripción nuevo: el reconocedor de acordes de madmom (CNN y deep chroma, los dos vienen con madmom) sobre la mezcla y sobre el stem "other" de Demucs de cada canción, y desde la etapa 1 de G4 sobre la pista de guitarra (`g6s` htdemucs_6s, `gsw` BS-Roformer SW) y con BTC (`btc`, vocabulario grande; ver «G4, etapa 1» abajo), colocado en la rejilla de pulsos de una medida (por defecto, la última) y puntuado como `guitar`, también en los tiempos del propio reconocedor (`raw`) para ver cuánto cuesta la rejilla. Demucs tarda 3–4 minutos por canción la primera vez; los stems se guardan en `datos/stems`. Resultado en `datos/results/chords-<medida>.json` |
| `run --separation auto` (`medir_auto.bat`) | Lo mismo con separación automática: MDX y Demucs, y cada canción se queda con uno (B8); el resultado se llama `<versión>-auto`. Tarda el doble más o menos |
| `evaluate [SALIDA] [--label NOMBRE]` | Puntúa una carpeta de salida ya procesada (por defecto, la última medida) |
| `compare A.json B.json` | Canción a canción, la diferencia entre dos resultados |
| `reference CARPETA corregida.gp5 [--no-bars]` | Un `.gp5` corregido a mano como referencia (con los compases tal como los escribió auto-cdlc) |
| `synthetic CARPETA` | Referencias desde los casos sintéticos de `desarrollo/pruebas/sintetico.py` |
| `idmt CARPETA [--notes]` | Digitación (y transcripción) con IDMT-SMT-Bass-Single-Track; da `fingering_ok` (classic) y `fingering_ok_hand` (B6) |

`prepare` necesita un cdlc-pack que sepa sacar canciones con sus arreglos de guitarra (`--solo-guitarra`, desde el
banco de guitarra del 11-12-2026). Si el instalado no sabe, descarga la última versión en `datos/cdlc-pack`. Desde el
banco de guitarra, `prepare` saca también los arreglos de guitarra de cada canción (abajo); en un banco preparado
antes, volver a ejecutar `preparar.bat` los añade y deja el bajo, el audio y las referencias como están.

### Banco 2: el conjunto de validación (roadmap A3, 12-12-2026)

Las 20 canciones de arriba son el conjunto de **desarrollo**: todo lo que va por defecto se elige con ellas. Desde el
12-12-2026 el banco tiene además un conjunto de **validación**: todas las demás canciones con bajo del `songs.psarc` del
juego (unas 50, con sus arreglos de guitarra), sacadas aparte en `datos/validation/`. Regla 6 del comité: lo que se activa
por defecto se decide en desarrollo y se **confirma** en validación, que nunca se mira para elegir umbrales ni variantes.
Así:

- `preparar.bat` saca los dos conjuntos (`--set dev` solo las 20). Las 20 de desarrollo no se tocan: un banco preparado
  antes conserva sus referencias, su audio y sus resultados; volver a ejecutar `preparar.bat` añade la validación.
- `medir.bat --set dev|validation|both` procesa las de desarrollo (por defecto), las de validación o las dos, en la
  misma carpeta de medida (`datos/outputs/<etiqueta>`), así que una medida larga se puede partir: una noche
  `--set validation` y otra `--set dev`, con la misma `--label`. Cada medida guarda los stems de cada canción (bajo y sin
  bajo del MDX; bajo, batería, otros y voz de Demucs) en Ogg Vorbis en `<canción>/stems` (unos 30 MB por canción;
  `--no-stems` para no guardarlos). `--resume` sigue una medida que se cortó (portátil dormido, ventana cerrada) sin
  repetir las canciones ya hechas.
- `evaluate` (y `run` al terminar) puntúa desarrollo canción a canción como siempre y, si la medida tiene canciones de
  validación, da el **total de validación** (y qué canciones faltan, solo el nombre) y la **diferencia con desarrollo** en
  cada columna, con su franja de 2 errores estándar. La regla para el score se escribió antes de ver datos de validación
  (`DIFERENCIA_ESPERADA` en `banco.py`): unos 12 puntos de dispersión entre canciones y 20 frente a ~50 canciones dan un
  error estándar de la diferencia de unos 3 puntos; las 20 se usaron además para ajustar valores por defecto, lo que puede
  hacerlas parecer 1–2 puntos mejores. Validación dentro de 2 errores estándar alrededor de −1,5 puntos de desarrollo es
  normal; por debajo de esa franja, probable sobreajuste a las canciones de desarrollo; por encima, las de desarrollo son
  más difíciles que el resto del disco (se eligieron por casos difíciles). El resultado de validación es
  `datos/results/<etiqueta>-validation.json`, solo con totales.
- Los comandos que prueban variantes (`dd`, `durations`, `mutes`, `chordrules`, `chords`, `techniques`, `sections`,
  `fingering`, `guitar`) aceptan también `--set dev|validation|both` (por defecto `dev`). La validación sale detrás de un
  aviso, **solo en totales**: se quitan las líneas que nombran una canción de validación (se dice cuántas) y su archivo de
  resultados (`…-validation.json`) no guarda ninguna canción. `--show-validation` lo enseña todo; úsalo solo para entender
  un fallo después de una decisión, nunca para elegir.
- `chords` y `chordrules --source other` usan el stem "other" de Demucs que guardó la medida, en vez de volver a separar
  (si la medida no tiene stems, como antes: una vez, en `datos/stems`).
- `same A B`: dos pasadas de las mismas canciones frente a frente (dos carpetas de medida, o dos carpetas de canción): qué
  separación se quedó cada una, si Demucs usó la semilla, los stems (idénticos o a cuántos dB) y las notas (F). Con la
  semilla de Demucs (desde el 12-12-2026, roadmap A2) dos pasadas deben salir idénticas.

| Orden | Qué hace |
|---|---|
| `prepare [--set dev\|validation\|both]` | Saca el conjunto de desarrollo, el de validación o los dos (por defecto) |
| `run --songs "a,b"` | Solo las canciones cuyo nombre lleva uno de esos textos; la etiqueta gana `-some` |
| `run --long-lead-in yes` | Lo mismo con más silencio si la primera nota llega pronto (L2); la etiqueta gana `-leadin`. `same` la compara con otra medida quitando ese silencio |
| `run --set dev\|validation\|both [--resume] [--no-stems]` | Procesa un conjunto o los dos en la misma carpeta de medida; guarda los stems; `--resume` sigue una medida que se cortó |
| `evaluate [SALIDA] [--set …] [--show-validation]` | Desarrollo canción a canción; total de validación y su diferencia con desarrollo |
| `same A B` | Dos pasadas de las mismas canciones: separación, semilla, stems y notas frente a frente |

### Basic Pitch (roadmap B5, fase B1, 13-12-2026)

`basic_pitch.bat` (`banco.py basicpitch [MEDIDA] [--set …] [--force]`) es el diagnóstico de la regla 5 antes de meter nada de
Basic Pitch en el programa: ¿oye Basic Pitch (Spotify, Apache-2.0) lo que pYIN y CREPE pierden? Pasa Basic Pitch por el stem de
bajo que se quedó cada canción en una medida con stems guardados (por defecto la última; desde el Banco 2 todas los guardan),
así que no se vuelve a separar nada: unos 10–30 s por canción la primera vez y luego se lee de `basicpitch.npz` en la carpeta de
la canción. La primera vez descarga Basic Pitch 0.4.0 de PyPI (su wheel publicado, comprobado con su suma) en
`datos/basic-pitch` y usa solo su código y su modelo ONNX (230 KB) con el onnxruntime que ya tiene auto-cdlc: sin TensorFlow y
sin instalar nada.

Da, frente a las notas oficiales, cuatro cosas y lo que construiría cada una, con criterios escritos antes de ver datos
(`PUERTA_BP`): (1) Basic Pitch solo, una nota cada vez, frente a la F de nuestras notas (otro transcriptor si gana por 0,03); (2)
si su activación en nuestro tono distingue nuestras notas buenas de las malas (AUC ≥ 0,80: quitar o corregir notas); (3) cuando
oye otro tono en un ataque oficial, quién acierta (Basic Pitch al menos el doble de veces, en ≥ 2 % de nuestras notas: usar su
tono); (4) si la fuerza de las notas que solo tiene él distingue las oficiales de las sobrantes (AUC ≥ 0,80: añadirlas). Si no
pasa nada, B5 se cierra sin código. Resultado en `datos/results/basicpitch-<medida>.json`.

### Notas largas partidas (roadmap B15, fase B2, 13-12-2026)

`partidas.bat` (`banco.py splits [MEDIDA] [--set …]`) es el diagnóstico de la regla 5 antes de escribir nada que una notas: B14
encontró notas largas oficiales que en nuestros arreglos salen cortas, probablemente porque la transcripción las parte en dos (un
bombo que se cuela en el bajo, o la cuerda que crece, leídos como un golpe nuevo). Lee los stems de bajo y de batería que guardó
una medida (por defecto la última), así que no se vuelve a separar ni a transcribir nada: unos segundos por canción.

Toma cada par de notas nuestras seguidas con el mismo tono (a 1 s como mucho) y lo etiqueta con el arreglo oficial: **partida**
(no hay nota oficial en el ataque de la segunda: es una nota de más; «dentro de un sustain oficial» si la nota oficial sigue
sonando por encima) o **de verdad** (la segunda es una nota oficial). Da cuántas de nuestras notas son la mitad sobrante de un
par partido, el techo de unirlas todas (notas F) y cuánto separa cada medida las partidas de las de verdad (AUC): las dos clave,
la subida del bajo en el segundo ataque y esa subida menos la de la batería (un bombo que se cuela sube en los dos), y como dato
la subida de la batería, la caída de la primera nota, el hueco y la primera nota en tiempos y el sitio en el compás. Criterios
escritos antes de ver datos (`PUERTA_B15`): B15 se construye solo si los pares partidos son ≥ 2 % de nuestras notas, el techo es
≥ +0,01 de notas F y una medida clave da AUC ≥ 0,80 (o ≤ 0,20); si no, se cierra sin código. Resultado en
`datos/results/splits-<medida>.json`.

### Las 20 canciones

Todas del disco de Rocksmith 2014, elegidas para cubrir casos distintos:

| Canción | Qué pone a prueba |
|---|---|
| The Police – Every Breath You Take | Corcheas repetidas y regulares: el caso fácil |
| The Rolling Stones – Paint It, Black | Rápida, notas repetidas |
| Foo Fighters – Everlong | Corcheas rápidas con púa |
| Iron Maiden – The Trooper | Galope: densidad de notas |
| Rush – The Spirit Of Radio | Línea cargada, cambios de sección |
| Queen – We Are The Champions | 6/8: rejilla ternaria |
| Joe Satriani – Satch Boogie | Shuffle |
| Aerosmith – Walk This Way | Funk sincopado |
| System Of A Down – Hypnotize | Afinación grave |
| Bob Dylan – Knockin' On Heaven's Door | Lenta y con pocas notas |
| R.E.M. – Losing My Religion | Línea melódica, cambios de posición |
| The Kinks – You Really Got Me | Grabación de los 60 |
| Muse – Knights Of Cydonia | Galope con saturación |
| Weezer – Say It Ain't So | Afinación bajada |
| Pantera – Cemetery Gates | Afinación bajada, partes limpias y saturadas, cambios de tempo |
| Oasis – Don't Look Back In Anger | Fundamentales sencillas |
| Radiohead – Paranoid Android | Compases irregulares, cambios de aire |
| Nirvana – Heart Shaped Box | Lenta y pesada |
| Ramones – Blitzkrieg Bop | Corcheas punk rápidas |
| Alice In Chains – Stone | Riff grave y espeso |

### Métricas

| Métrica | Qué mide |
|---|---|
| `notes_f` | Medida F de las notas: ataque a menos de 50 ms y el mismo tono |
| `onsets_f` | Lo mismo, sin mirar el tono |
| `string_fret` | Notas emparejadas en la misma cuerda y traste |
| `techniques` | Precisión de las técnicas marcadas; 1,0 mientras no se marque ninguna (una técnica que falta no resta, una mal puesta sí) |
| `bars_f` | Medida F de los inicios de compás a menos de 70 ms |
| `repeated_recall` (`repeat` en la tabla) | Parte de las notas oficiales que repiten la anterior (mismo tono, como mucho 0,5 s después) que hemos encontrado; no cuenta en la puntuación |
| `sec_f1`, `sec_f2` (`sec` en la tabla: 2 compases) | Medida F de los límites de sección a 1 y a 2 compases, sin la primera sección de cada lado (siempre empieza la canción); no cuenta en la puntuación (A12) |
| `sec_names` | Parte de los compases oficiales cuya sección tiene nuestro nombre (`modverse` cuenta como `verse`, `modchorus` como `chorus`) |
| `chorus_p`, `chorus_r` (`chor`: cobertura) | De los compases que llamamos estribillo, cuántos lo son en el oficial; de los compases de estribillo oficiales, cuántos encontramos. Los totales suman los compases de todas las canciones |
| `preview_chorus` | La vista previa (a 2,5 s, pasado el fundido) cae en un estribillo oficial |
| `dd` | Dificultad dinámica (B11b; no cuenta en la puntuación): los niveles oficiales (el XML que sacó `prepare` los trae todos) frente a los nuestros, al 25, 50 y 75 % del nivel más difícil de cada frase, dentro de cada frase oficial con niveles. En cada uno: `keep` (de las notas oficiales de ese nivel que tocamos en algún nivel, la parte que conservamos), `prec` (de nuestras notas de ese nivel que el oficial tiene, la parte que está en su nivel), `dens` (cuánto se parece la parte de las notas de cada frase que tiene el nivel), `hand` (cuánto se parece lo que se abre la mano: trastes de media entre el más bajo y el más alto pisados a ±0,5 s de cada nota, sacado de las propias notas, con un traste de tolerancia), `jumps` (cambios de ancla por minuto; solo como dato desde el 07-12-2026) y, como dato, `share_*`, `moves_*` y `beat_*` (notas en un tiempo). `dd` = 100 × la media de la F de keep/prec, `dens` y `hand` (la primera medida, 67,6 con `notes`, usaba `jumps`). Columnas `dd25_keep`, `dd50_dens`... en el archivo de resultados |
| `dead_p`, `dead_r` (`mu.P`, `mu.R`; `mu.ref`: notas muertas oficiales) | Notas muertas (B3; no cuenta en la puntuación): de nuestras notas muertas, cuántas caen en una nota muerta oficial (ataque a menos de 50 ms, sin mirar el tono), y de las oficiales, cuántas marcamos. El total suma las cuentas de todas las canciones y da también las nuestras mal puestas que caen en una nota pulsada oficial o en un palm mute, y los palm mutes oficiales (solo se cuentan). Una nota muerta frente a una nota muerta oficial en el mismo sitio cuenta como la misma nota en `notes_f`, sea cual sea su traste, y no entra en `string_fret` |
| `dur_*` (`du.L`: notas largas oficiales, mediana del \|error del final\| en tiempos; `du+`: parte de las notas cortas oficiales a las que damos sustain) | Duración de las notas (B14; no cuenta en la puntuación): el final de nuestra nota (ataque + sustain; una nota sin sustain acaba en su ataque) frente al de la oficial, en el arreglo completo (el nivel más difícil de cada frase), en las notas emparejadas por ataque a 50 ms y tono, sin las notas muertas. Error = nuestro − oficial (+ = la nuestra dura de más). Para las notas largas oficiales (con sustain) y las cortas: mediana y percentil 90 del \|error\| en ms y en tiempos (del pulso oficial), mediana con signo y cuántas acaban más de ½ tiempo tarde; `dur_extra` / `dur_missing`: notas con un sustain que la oficial no tiene, y al revés. El total junta todas las notas de todas las canciones y mira el criterio escrito el 09-12-2026, antes de ver los datos: B14 se cierra sin código si la mediana de las largas ≤ ⅛ de tiempo, su percentil 90 ≤ ½ tiempo y las de sustain de más ≤ 10 % de las cortas. Los sustains se leen del XML oficial de `datos/extracted` |
| `score` | 100 × (0,55 notas + 0,2 cuerda/traste + 0,2 compases + 0,05 técnicas), repartiendo el peso de lo que una referencia no tenga |

La referencia es el arreglo completo: de cada frase, su nivel más difícil (lo que el juego toca al 100 %);
las dobles cuerdas cuentan como una nota por cuerda. Los tonos se comparan como suenan: la nota de cada lado
más su desvío en cents. Cuando la afinación no es la oficial, `string_fret` sale cerca de 0 y la tabla lo
dice. Solo cuenta el tramo que cubre la referencia (de su
primera nota a la última, con un segundo de margen).

### Guitarra (roadmap G1 y G2)

La guitarra no se puede juzgar tocando (el autor no tiene guitarra), así que se mide aquí, frente a los arreglos de
guitarra oficiales de las mismas canciones. `prepare` los saca junto al bajo, en `datos/extracted/<clave>/`:
`lead_RS2.xml`, `rhythm_RS2.xml` y `combo_RS2.xml` (el principal de cada tipo que tenga la canción, con todos sus
niveles de dificultad, plantillas de acorde y formas de mano) y `guitar.json` (lo que se sacó y los arreglos que se
quedaron fuera: una canción con dos del mismo tipo se queda con el principal, `represent`, y apunta los demás).

`guitar` y `chords` leen el arreglo completo (el nivel más difícil de cada frase) de los dos lados, con cada nota como
suena (afinación, cejilla: el traste 0 con cejilla es el traste de la cejilla, cents), y puntúan por pulso de la
rejilla oficial:

| Columna | Qué mide |
|---|---|
| pulsos de acorde (`chord`) | Pulsos en los que el arreglo de acordes oficial (rhythm; si no hay, combo; si no, lead) tiene un acorde: una forma de mano (su plantilla, también los arpegios) o, fuera de las formas, un acorde que suena (su sustain o hasta el evento siguiente, 2 s como mucho). Cada pulso se queda con lo que suena en la mayor parte (8 puntos por pulso) |
| etiqueta del acorde | Sale de las notas que suenan: fundamental, tipo (mayor, menor, quinta = solo fundamental y quinta, otros = sus, octavas, racimos, con el bajo como fundamental) y nota del bajo. Las notas añadidas no cambian una tríada (Am7 es La menor: gana la tríada sobre el bajo) |
| `ch_root` | Parte de los pulsos de acorde en los que el nuestro tiene un acorde con la misma fundamental |
| `ch_compat` | Misma fundamental y no mayor contra menor (una quinta u "otros" valen con cualquiera) |
| `ch_type` | Misma fundamental y mismo tipo, sin tener en cuenta la inversión |
| `ch_inv` | Misma fundamental, tipo y bajo (cuenta la inversión) |
| `ch_prec` | De los pulsos en los que el nuestro tiene un acorde, la parte en la que el oficial tiene ese acorde (fundamental y tipo) |
| `mono_f` | F de las notas sueltas (ataque a 50 ms y el mismo tono como suena, como `notes_f` del bajo) frente al arreglo lead oficial (si no hay, combo; si no, rhythm), solo en los pulsos en los que la referencia de acordes no tiene acorde; `mono_pc` lo mismo sin la octava |
| `score` | 100 × (pulsos de acorde × F de `ch_type` y `ch_prec` + pulsos de notas sueltas × `mono_f`) / (los dos); la parte sin notas oficiales (o con menos de 10 notas sueltas) se deja fuera |
| `chg/bar` (`chg_bar`, `_ref`, `_sim`) | H2 (roadmap G5, fase E0, 18-12-2026; escrita antes de los datos): cambios de acorde por compás, nuestros / oficiales, cada lado por su cuenta y sobre los compases oficiales. En los pulsos con acorde, en orden, un pulso cuya fundamental o tipo no es el del pulso de acorde anterior es un cambio (sin mirar el bajo; los pulsos sin acorde o con nota suelta en medio se saltan). Cambios / compases con al menos un pulso de acorde. `_sim` = 100 × (1 − \|nuestro − oficial\| / (nuestro + oficial)): 100 si coinciden, 0 si el nuestro no tiene ninguno. No entra en el score |
| `strum/bar` (`strum_bar`, `_ref`, `_sim`) | H2: rasgueos por compás, nuestros / oficiales: acordes del arreglo (cada acorde que enseña el juego, también las repeticiones dentro de una forma; las notas de un arpegio son notas sueltas) entre el primer y el último pulso, entre los compases que tienen alguno. No entra en el score |

El total da la media del score, las columnas de acordes sumando todos los pulsos de acorde del banco, sus medianas por
canción y, para la puerta 1.0 → 1.x, cuántas canciones con acordes en el 20 % o más de sus pulsos pasan del 80 %
(`ch_type` y `ch_compat`). Debajo, la línea de H2: sobre esas mismas canciones, la mediana por canción nuestra y oficial
de los cambios de acorde y de los rasgueos por compás, su razón, la mediana del parecido y cuántas canciones quedan a
±30 % (la puerta de la fase E1 mira los cambios: la mediana nuestra a ±30 % de la oficial). `chordrules` la da por
variante; su variante `madmom` es la línea base de la 1.0 (el acompañamiento tal como lo escribe `--guitar
accompaniment`). `desarrollo/pruebas/acordes.py all CARPETA` lo comprueba todo con un caso sintético de
respuesta conocida (el combo oficial frente a sí mismo da 100).

**G4, etapa 1 (18-12-2026; documento «Modelos para la guitarra de auto-cdlc»; todo en CPU).** Modelos en vez de
reglas escritas a mano, y elige el banco:
- Fuentes: `g6s`, la pista de guitarra de Demucs htdemucs_6s (MIT; con la semilla de Demucs de auto-cdlc), y `gsw`, la de
  BS-Roformer SW (pesos de la comunidad, licencia no declarada, ~700 MB, varias veces más lento). Las dos vienen con el
  audio-separator de auto-cdlc; se separan una vez y se guardan en `datos/stems/<canción>_guitar-<fuente>.flac`.
- Reconocedor `btc`: BTC (Park y otros, ISMIR 2019), 170 clases. Código MIT, pesos no comerciales (como los de madmom).
  Se baja una vez del repositorio oficial en un commit fijo, solo los archivos de inferencia, cada uno comprobado con su
  SHA-256 (`datos/btc`). Las séptimas y sextas se escriben como su tríada; sus2, sus4, dim y aug llevan forma propia.
- Decisión, escrita antes de los datos (`PUERTA_G4_1`): una variante `*-grid` gana a `mix-cnn-grid` si, sumado sobre las
  canciones de la puerta, `ch_prec` sube 10 puntos o `ch_type` 5, y `ch_compat` no pierde más de 1. La validación tiene
  que ir en el mismo sentido. Silencio donde la guitarra calla solo si el nivel de la pista de guitarra separa los
  pulsos con acorde oficial del resto con AUC ≥ 0,80 (regla 5). `chords` da la tabla, el diagnóstico del nivel y las
  ganadoras; `g4_stage1` en su JSON.
- `modelos_guitarra.bat [medida]` (por defecto `0.9.3-b2`) hace las dos medidas una detrás de otra (desarrollo con
  `mix,g6s,gsw`, validación con `mix,g6s`, las dos con `cnn,btc`) y deja `g4-dev.txt` y `g4-val.txt` en la carpeta de
  auto-cdlc.
- **Medida el 20-12-2026: sin ganadora** (desarrollo: BTC sobre la mezcla +4,4 de compat, +3,6 de tipo, +2,6 de precisión;
  las pistas de guitarra no ayudan; el nivel de la guitarra no separa, AUC 0,59 y 0,58, porque casi todos los pulsos sin
  acorde oficial tienen una nota suelta: son riffs, no silencio).

**G4, etapa 2 (escrita antes de los datos; CPU).** `muscriptor [--model small] [--source mix,g6s,gsw]` (`muscriptor.bat`):
MuScriptor (Kyutai x Mirelo, 2026; código MIT, pesos CC-BY-NC 4.0 en Hugging Face tras aceptarlos) transcribe cada canción
del banco en notas con su instrumento. Corre aparte de auto-cdlc con `uvx` (versión fijada, entorno propio) y guarda el
flujo de eventos de cada canción en `datos/guitar/muscriptor-<modelo>/`. Sus notas de guitarra son nuestra guitarra sin
reglas encima (notas a menos de 40 ms son un evento; acorde si tiene 2 o más alturas), puntuada como `guitar` (acordes y
notas sueltas). Decisión (`PUERTA_G4_2`): score medio +10 sobre madmom en la mezcla (del resultado `g4-e1` de `chords`) o
notas sueltas con F ≥ 0,30, y en los dos casos `ch_compat` sin bajar más de 1 punto; validación en el mismo sentido.
`muscriptor.bat` pide una vez el inicio de sesión de Hugging Face si hace falta (el token se queda en el PC) y hace
desarrollo y validación.

**G4, etapa 2b (escrita antes de los datos; CPU, solo cachés).** `muscriptor --hybrid [--run 0.9.3-b2]`
(`muscriptor_hibrido.bat`, minutos): no vuelve a ejecutar MuScriptor ni madmom; lee los flujos de eventos de MuScriptor
(`datos/guitar/muscriptor-<modelo>/<canción>/mix.json`) y los segmentos de madmom CNN sobre la mezcla que guardó `chords`
(`datos/guitar/chords-<medida>/<canción>/mix-cnn.json`), en la rejilla de pulsos de la medida; una canción sin los dos se
salta y se dice.
1. Diagnóstico (regla 5, no decide nada): en los pulsos con acorde oficial de las canciones de la puerta, qué da MuScriptor
   (acorde compatible, otra fundamental, misma fundamental pero mayor contra menor, nota suelta, nada), si madmom es
   compatible ahí y el techo de cada arreglo en puntos de `ch_compat` (con el arreglo oficial: no es una medida). Por
   canción solo en desarrollo.
2. Híbridas: **H-a** rellenar (el acorde de madmom en nuestros pulsos donde MuScriptor no da nada), **H-b** fundamental de
   madmom (los acordes de MuScriptor con otra fundamental que madmom toman la de madmom: una quinta u «otros» conserva su
   forma, mayor o menor pasa a ser el de madmom) y **H-a+H-b**; MuScriptor y madmom tal cual solo como dato (deben dar la
   etapa 2 y `mix-cnn-grid` de `g4-e1`). Puerta `PUERTA_G4_2` frente a `mix-cnn-grid`; ganadora: la de más `ch_compat` de
   las que pasan (a menos de 0,5 puntos, la más simple: H-a, H-b, H-a+H-b); la validación la tiene que confirmar (la misma
   puerta). Bloque «G4 stage 2b», JSON `g4_stage2b` en `datos/results/g4-hib.json` (y `-validation.json`). Reglas escritas
   encima de `HIB_DECIDEN` en `banco.py`. No cambia nada en el programa.

**G4, etapa 2c (escrita antes de los datos; CPU, solo cachés).** `muscriptor --stage 2c [--run 0.9.3-b2]`
(`muscriptor_2c.bat`, minutos; las mismas cachés que la etapa 2b, una canción a la que le falte una se salta y se dice).
Dos diagnósticos de la regla 5, y una variante solo para el que pase:
1. **I1**, notas sueltas de MuScriptor sobre acorde oficial: en los pulsos con acorde oficial de las canciones de la puerta
   donde MuScriptor da nota suelta, qué parte de sus notas ahí tiene una clase de nota del acorde oficial, repartido por lo
   que sujeta el pulso oficial (forma de mano escrita como arpegio, otra forma de mano, acorde fuera de formas). **≥ 80 %
   en desarrollo → se construye I3**: en cada medio compás de nuestra rejilla sin acorde de MuScriptor, 3 o más notas
   sueltas cuyas clases de nota son justo una tríada o una fundamental con su quinta pasan a una forma de mano con ese
   acorde (como dibuja el juego un arpegio) y conservan sus notas. Como dato, lo mismo en los pulsos oficiales de nota
   suelta.
2. **I2**, quién acierta donde MuScriptor y madmom no coinciden en nuestra rejilla (otra fundamental; o nota suelta o nada
   de MuScriptor frente a un acorde de madmom): medidas que no leen el arreglo oficial (clases de nota de MuScriptor dentro
   del acorde de madmom en el pulso y en el medio compás, notas de MuScriptor en el pulso, duración del segmento de madmom,
   si madmom cambia de acorde dentro del pulso, instrumento de MuScriptor), AUC entre «acierta MuScriptor» y «acierta solo
   madmom» (juzgado con el arreglo oficial en nuestros pulsos, como `ch_compat`). **Una medida con AUC ≥ 0,80 o ≤ 0,20 en
   desarrollo → se construye H-c**: en esos pulsos, el acorde de madmom donde lo diga la medida, con el umbral de Youden de
   los pulsos de desarrollo, guardado en el resultado de desarrollo y usado tal cual en validación.
3. Puerta `PUERTA_G4_2C` (decisión I7 del usuario): score +10 o notas sueltas F ≥ 0,30 sobre madmom en la mezcla, y `ch_f`
   sumado sobre las canciones de la puerta no por debajo del de madmom. Ganadora: la de más `ch_f` de I3, H-c e I3+H-c
   construidas que pasen (a menos de 0,5 puntos, la más simple). MuScriptor y madmom tal cual solo como dato (deben dar la
   etapa 2b). En validación se usan tal cual las decisiones de desarrollo, solo se ven totales y dice si confirma la
   ganadora de desarrollo. Bloque «G4 stage 2c», JSON `g4_stage2c` en `datos/results/g4-2c.json` (y `-validation.json`);
   `--tables` enseña también las tablas por canción de MuScriptor y madmom. Todo escrito encima de `PUERTA_G4_2C` en
   `banco.py`. No cambia nada en el programa.

**G4, I8 (escrito antes de los datos; CPU, solo cachés).** `muscriptor --stage i8 [--run 0.9.3-b2]` (`muscriptor_i8.bat`,
minutos): la guitarra de MuScriptor tal como la escribe el programa con `--guitar muscriptor` (formas de acorde de verdad,
notas sueltas digitadas en la afinación de la canción, entre la primera frase y END), desde la caché de MuScriptor pasada
al tiempo del arreglo de la medida, frente a MuScriptor tal cual y madmom sobre la mezcla. Criterio: score como mucho 2
puntos y `ch_f` como mucho 0,02 por debajo de MuScriptor tal cual, y seguir pasando `PUERTA_G4_2C` frente a madmom;
decide desarrollo y validación tiene que coincidir. Solo dice si la opción se puede ofrecer tal cual: sigue apagada por
defecto. JSON `g4_i8` en `datos/results/g4-i8.json`. Escrito encima de `I8_PUERTA` en `banco.py`. Desde el 21-12-2026
escribe también la guitarra sin los interruptores de tocabilidad (`MUSC_TOCABLE`: los «acordes» de dos notas que no son
quintas ni octavas como notas sueltas, y las formas de un solo rasgueo muy cortas unidas a una vecina) y cuenta, por
minuto, formas de mano, las de menos de 0,25 s, anclas, saltos de ancla de 5 trastes o más y cejillas imposibles; los
interruptores se quedan encendidos solo si cumplen el criterio de I8 y dan un 30 % menos de formas cortas o más
(`I8_TOCABLE`).

**F1, J5 y J6 (roadmap F1, 21-12-2026; escrito antes de los datos; CPU, solo cachés).** `muscriptor --stage f1 [--run
0.9.3-b2]` (`muscriptor_f1.bat`, minutos; deja `f1-dev.txt` y `f1-val.txt`): dos diagnósticos de la regla 5 con las
cachés de MuScriptor que ya tiene el banco (`datos/guitar/muscriptor-small/<canción>/mix.json`) y los XML de bajo de la
medida; no se procesa audio. **J5, el bajo de MuScriptor como tercera opinión:** las notas de bajo de MuScriptor, en la
rejilla de la medida (la semicorchea más cercana) y en el tiempo de la canción, con su F de notas frente al bajo oficial al
lado de la nuestra (ataques sin rejilla y una nota a la vez como dato); después, en nuestras notas etiquetadas como buenas
o malas frente al oficial, si el acuerdo de MuScriptor (mismo tono a ±50 ms) las separa con AUC ≥ 0,80 o ≤ 0,20, en todas
y en las de tono poco fiable (las candidatas del `muertas.json` de la canción). Si separa, se propone el voto «tercera
opinión» con su puerta (+1 punto de score del bajo en desarrollo y que no baje en validación), sin construirlo. **J6,
guitarra solista o rítmica:** en las canciones con Lead y Rhythm oficiales, cada nota de guitarra de MuScriptor se
etiqueta Lead o Rhythm según con cuál coincide (±50 ms, mismo tono); ¿el instrumento que le da MuScriptor las separa (AUC
de la proporción de Lead de su instrumento en las demás canciones, dejando fuera la propia)? Si separa, se proponen dos
arreglos de guitarra; si no, se cierran J6 y G2. Validación solo en totales (regla 6), y tiene que ir en el mismo sentido.
JSON `f1` en `datos/results/f1.json`. Todo escrito encima de `F1_AUC` en `banco.py`. No cambia nada en el programa.

**J6b, guitarra solista o rítmica por el estéreo y el registro (roadmap G2, 23-12-2026; escrito antes de los datos;
CPU).** `muscriptor --stage j6b` (`muscriptor_j6b.bat`, minutos; deja `j6b-dev.txt` y `j6b-val.txt`): J6 otra vez con
otras medidas, en las canciones con Lead y Rhythm oficiales. MuScriptor no se vuelve a ejecutar; el audio del banco solo se
abre para ver en qué sitio del estéreo está cada nota. Medidas de cada nota de guitarra, más alto quiere decir Lead:
`center` (energía del centro frente a los lados en los armónicos de la nota), `height` (altura), `alone` (menos notas de
guitarra sonando con ella), `line` (en la línea de arriba y con saltos pequeños), `register` (las tres últimas juntas) y
`all`. AUC dentro de cada canción, media de las canciones con 10 o más notas de cada etiqueta (4 o más canciones); como
dato, solo las notas que coinciden con otra, y el AUC de todas juntas. Una que llegue a 0,80 en desarrollo y otra vez en
validación (solo totales, regla 6) -> se proponen dos arreglos de guitarra, sin construirlos; si ninguna, se cierran J6b y
G2. JSON `j6b` en `datos/results/j6b.json`. Todo escrito encima de `J6B_MEDIDAS` en `banco.py`. No cambia nada en el
programa.
**Medida el 23-12-2026: nada separa en desarrollo** (la mejor, `height`: 0,769; `center` 0,533), así que J6b y G2 se
cierran sin código. En validación `height` da 0,851 y `center` 0,445; la validación solo confirma, así que no la reabre.

**K1, guitarra solista o rítmica con un separador abierto (roadmap K1, K4 y K5, 23-12-2026; escrito antes de los datos;
CPU).** `muscriptor --stage k1` (`muscriptor_k1.bat`; deja `k1-dev.txt` y `k1-val.txt`): se parte el audio antes de mirar
las notas. La pista de guitarra de la canción (htdemucs_6s, `g6s`; se usan las de `datos/stems` y solo se separan las que
falten) pasa por **Listra92**, que predice Lead; Rhythm es el resto. Las dos pistas se quedan en `datos/stems`
(`<canción>_guitar-g6s_listra92-lead.flac` y `-rhythm.flac`) para K2. MuScriptor no se vuelve a ejecutar. `--plan` solo
dice qué falta y cuánto tardaría más o menos (el `.bat` lo enseña primero y espera una tecla); se puede cortar y repetir.
- **K1**, `listra`: qué parte de la energía de cada nota de guitarra, en sus armónicos, está en la pista Lead. Etiquetas de
  J6 y reglas de J6b: AUC dentro de cada canción, media de las canciones con 10 o más notas de cada etiqueta (4 o más
  canciones). Puerta: 0,80 en desarrollo y en validación (solo totales, regla 6) -> se propone K2 (MuScriptor en cada
  pista), sin construirlo.
- **K4**, la mano imposible, con su propia puerta (0,80 en los dos conjuntos): ¿los acordes que no caben en una mano (la
  digitación del programa no encuentra forma en ninguna de las dos afinaciones oficiales) distinguen los que mezclan notas
  de Lead y de Rhythm de los demás?
- **K5**, `center` en la pista de guitarra: solo como dato, no decide nada.
- **Regla de parada:** si K1 no pasa, la línea se cierra y no se prueban más medidas con estas canciones. Si falla la
  separación de alguna canción, no se decide nada hasta repetirla.
- **Listra92** ([listra92/MyModels](https://huggingface.co/listra92/MyModels), 337 MB): se baja una vez de la página de su
  autor a `datos/listra92`, con revisión fija, SHA-256 comprobado y `weights_only=True`; no necesita nada que auto-cdlc no
  instale. Su página dice OpenRAIL++ pero no trae el texto de la licencia, y una pregunta pública sobre redistribuirlo
  sigue sin respuesta: nunca va en el repositorio ni en las descargas.

JSON `k1` en `datos/results/k1.json`. Todo escrito encima de `K1_AUC` en `banco.py`. No cambia nada en el programa.

**Medida el 26-12-2026: nada pasa en desarrollo, ni en validación.** K1 0,638 (6 canciones, 2 de ellas en 0,80 o más) y
0,720 en validación (9 canciones, 4); K4 0,677 y 0,685; K5 (dato) 0,604 y 0,602. Por la regla de parada se cierra la línea
Lead/Rhythm, y G2 con ella: K2 (MuScriptor en cada pista) y K3 (dos arreglos) no se construyen.

**J4, juntar las anclas que la mano no necesita (roadmap J4, 26-12-2026; escrito antes de los datos; solo cachés).**
`muscriptor --stage j4 [--run 0.9.3-b2]` (`muscriptor_j4.bat`, un par de minutos; deja `j4-dev.txt` y `j4-val.txt`): la
guitarra de MuScriptor mueve la mano casi una vez por forma. Una sola regla, sin variantes (`juntar_anclas` en
`auto_cdlc.py`): un ancla se junta con la anterior mientras todos los trastes que sujetan caben en una mano de cuatro
trastes; las cuerdas al aire no piden posición. No cambian notas, acordes ni dedos. Puerta: un 30 % menos de anclas por
minuto o más, y como mucho 0,5 puntos menos de score y 0,005 menos de `ch_f`, en desarrollo y otra vez en validación (solo
totales, regla 6). Ni el score ni `ch_f` leen las anclas, así que solo comprueban que no se mueve nada más; las notas
pisadas fuera de su ancla se cuentan como dato. JSON `j4` en `datos/results/j4.json`. Todo escrito encima de `J4_PUERTA`
en `banco.py`.
**Medida el 26-12-2026: pasa y queda confirmada.** Anclas por minuto, de 46,0 a 17,3 en desarrollo (-62 %) y de 50,2 a
24,3 en validación (-52 %); score y `ch_f` idénticos en los dos; notas fuera de su ancla, de 2087 a 1488 y de 3777 a 2999.
Encendida en el programa desde el 27-12-2026 (el usuario vio menos saltos en el juego); se apaga con
`guitar_join_anchors = no` en `config.txt`. Si se toca mejor lo tienen que decir los guitarristas.

**L4, notas de guitarra de MuScriptor buenas y malas (roadmap L4, 26-12-2026; escrito antes de los datos; MuScriptor no se
vuelve a ejecutar).** `muscriptor --stage l4` (`muscriptor_l4.bat`, unos 10 minutos, sin pausas; deja `l4-dev.txt` y
`l4-val.txt`): ¿alguna de dos señales distingue las notas de guitarra buenas de MuScriptor (mismo tono y ataque, a 50 ms,
que una nota de algún arreglo de guitarra oficial de la canción) de las malas? `bp`, la activación de Basic Pitch en ese
tono de -50 a +100 ms del ataque, sobre la pista de guitarra (`g6s`); y `energy`, el nivel de esa pista en el ataque
frente a la parte fuerte de la canción. Puerta: AUC medio por canción >= 0,80 (canciones con 10 o más notas buenas y 10 o
más malas, mínimo 4), en desarrollo y en validación (solo totales, regla 6). Si pasa no se construye ninguna regla: solo
se anota. JSON `l4` en `datos/results/l4.json`. Todo escrito encima de `L4_AUC` en `banco.py`.
**Medida el 26-12-2026: no pasa ninguna, cerrada.** Basic Pitch 0,658 en desarrollo (20 canciones, 1 con 0,80 o más) y
0,695 en validación (46 canciones, 8); energía 0,530 y 0,501, como tirar una moneda.

**M0 a M5, el roadmap de guitarra del 27-12-2026 (escrito antes de los datos; con las cachés).** `muscriptor --stage m0`,
`m2` y `m5` (`muscriptor_m.bat`, unos minutos; deja `m0-dev.txt`, `m0-val.txt` y así): la guitarra que el programa escribe
con MuScriptor small, frente a todos los arreglos de guitarra oficiales de la canción. Criterios y definiciones, encima de
`M0_PARTIDA` en `banco.py`; JSON `m0`, `m2`, `m5` en `datos/results`. **Medidas el 27-12-2026** (20 canciones de
desarrollo, 46 de validación):
- **M0, medir.** De las notas oficiales que tenemos, en la misma cuerda y traste: 63,2 % (validación 37,9 %). Notas buenas
  que MuScriptor oyó y se pierden al escribir: 13,0 % (19,4 %). Notas largas: no se escribe ninguna y hay 1762 oficiales
  (4811). Reproduce el análisis suelto del que sale (63 % y 13 %).
- **M1, formas de acorde según las notas oídas: no pasa, cerrada.** Posición de 63,2 a 61,7 % en desarrollo, con la puerta
  en 72 %; notas perdidas de 13,0 a 11,8 %, score de 50,88 a 51,10. Las formas sí se acercan a lo que se oyó, pero eso no
  dice en qué parte del mástil se toca. Sin medir en validación. Código en la rama `m1-m3-guitarra`.
- **M2, notas largas: no separa, cerrada.** Duración de MuScriptor en tiempos: AUC 0,630 y 0,618, con la puerta en 0,80.
- **M3, sexta cuerda bajada: no se confirma.** En desarrollo arregla Everlong y no estropea ninguna (score +0,28); en
  validación arregla una y estropea otra (score +0,49), y la puerta era no estropear ninguna. Código en la misma rama.
- **M4, ayudar a MuScriptor: el piloto no gana, cerrada.** Seis canciones de desarrollo, con la puerta en 1 punto o más:
  58,45 ahora; 57,63 con la mezcla y la lista de instrumentos (A); 49,35 con la pista de guitarra guardada (B). Las otras
  14 canciones no se han hecho. Código (`--stage m4`) en la rama `m4-instrumentos`.
- **M5, palm mute: no se confirma.** Brillo 0,779 en desarrollo y 0,852 en validación, con la puerta en 0,80 en los dos;
  caída 0,476 y 0,540. No se construye nada.
- **Qué certeza tienen M3 y M5 (28-12-2026; intervalos del 95 % por canciones).** M3 cambió 6 afinaciones entre los dos
  grupos: 2 quedaron bien y 1 se estropeó. El brillo de M5: 0,779 [0,678, 0,862] con 7 canciones y 0,852 [0,795, 0,905] con
  19, así que la puerta cae dentro de los dos. M1 a M5 siguen cerradas: ninguna puerta se cambia con las canciones que dieron
  el resultado.

**N1 a N4, en qué falla la guitarra de MuScriptor (28-12-2026; escrito antes de los datos; con las cachés).** `muscriptor
--stage n1` y `n3` (`muscriptor_n.bat`, alrededor de un minuto). Criterios encima de `N1_CAUSAS` en `banco.py`. Intervalos: 95 %,
por canciones.
- **N1, por qué no coincide la posición: los acordes.** Parte de las notas que están en otro sitio, y lo que subiría la posición
  con todas ellas bien:

  | Causa | Desarrollo | Validación |
  | --- | --- | --- |
  | Acorde | 53,0 %, +19,5 [8,5, 35,7] | 46,7 %, +29,0 [19,0, 39,1] |
  | Afinación que no es la oficial | 25,8 %, +9,5 [0,0, 25,9] | 44,0 %, +27,3 [14,6, 41,5] |
  | Nota suelta | 19,1 %, +7,0 [2,6, 14,6] | 8,0 %, +5,0 [2,8, 7,8] |
  | Otro arreglo oficial (fallo de la medida) | 2,1 %, +0,8 | 1,3 %, +0,8 |

  En los acordes, el oficial está en un traste más alto el 91 % de las veces (97 % en validación).
- **N2, cejillas para la guitarra eléctrica: no pasa, cerrada.** Los acordes mayores y menores que suenan sobre todo a guitarra
  eléctrica no usan formas abiertas. Desarrollo: posición de 63,2 a 70,1 % [53,5, 82,0], con la puerta en 72 %; saltos por
  minuto de 3,44 a 4,14, con el límite en un 10 % más; score, acordes y cejillas, igual o bien. 8 canciones mejoran y 2
  empeoran; Ramones, de 2,8 a 71,6 %, pesa mucho. Sin medir en validación. Código (`--stage n2`), apagado, en la rama
  `n2-cejilla-electrica`.
- **N3, dónde se pierden las notas oídas: ningún candidato.** Notas buenas perdidas y falsas quitadas, por paso:

  | Paso | Desarrollo | Validación |
  | --- | --- | --- |
  | Acorde oído cambiado por una forma | 2854 / 5070 | 6597 / 12220 |
  | Acorde sin forma | 670 / 1348 | 2512 / 4974 |
  | Golpe de dos notas dejado en una | 344 / 738 | 844 / 1139 |
  | Acorde corto unido al vecino | 297 / 409 | 904 / 1255 |
  | Cambio de octava | 26 / 66 | 370 / 130 |
  | Otros | 22 / 177 | 62 / 1044 |

  Como dato: las formas añaden notas que no se oyeron, 1274 buenas y 8668 falsas (1700 y 22219 en validación).
- **N4, canciones nuevas para volver a medir el palm mute: ninguna** fuera de los dos grupos, y hacían falta 20. M5 sigue cerrada.
- **N5, por qué la afinación no es la oficial: no aprovechamos las notas graves del bajo.** `muscriptor --stage n5` (menos de un
  minuto; deja `n5-dev.txt` y `n5-val.txt`); criterios encima de `N5_CAUSAS`. Nuestra guitarra copia la del bajo, y en las 16
  canciones (2 de 20 y 14 de 46) la afinación del bajo también está mal. En ninguna son solo los cents, ni una guitarra afinada
  distinta que su bajo.

  | Causa | Desarrollo | Validación |
  | --- | --- | --- |
  | Demasiado alta, y el bajo oficial baja de nuestra cuerda más grave | 1 | 7 |
  | Demasiado alta, pero el bajo oficial casi no baja de ella | 0 | 1 |
  | Demasiado baja | 0 | 3 |
  | La cuerda más grave está bien y las otras no | 1 | 3 |

  En 7 de las 8 canciones de la primera causa, la guitarra de MuScriptor sí baja de nuestra sexta cuerda (regla de M3), y en
  ninguna de las otras 8. Techo, escribiendo la afinación oficial: posición de 63,2 a 66,4 % (+3,1 [0,0, 8,6]) y de 37,9 a 49,9 %
  (+11,9 [5,5, 19,6]), así que merece la pena (5 o más en validación). El techo de N1 para esta causa, 27,3, era demasiado alto:
  con la afinación buena, muchos acordes siguen en otro sitio. No se construye nada; M3 sigue cerrada.

**P1 a P4, la afinación del bajo (28-12-2026): no hay una causa única, así que no se prueba ningún cambio.** N5 culpa a la afinación
del bajo, y en desarrollo hay muy pocas mal. 49 canciones nuevas, las del `rs1compatibilitydisc_p.psarc` del juego, van a un banco
aparte, `datos/rs1`: `prepare --psarc <archivo> --all --set dev` y `run --set dev --label p2 --separation auto` con `AUTO_CDLC_BANCO`
ahí, y `tuning --stage p1` (sin él) las reparte al azar. Después, `tuning --stage p2 --group decide|confirm` y `tuning --stage p3`
(segundos, sin audio). Criterios encima de `P1_SEMILLA` en `banco.py`.

| P2, afinaciones del bajo mal | Canciones | Mal | Fuera de E estándar | Mal entre estas |
| --- | --- | --- | --- | --- |
| Decidir, antiguas y nuevas | 20 + 25 | 3 + 5 | 6 + 5 | 3 + 4 |
| Confirmar, antiguas y nuevas (solo totales) | 47 + 24 | 15 + 5 | 16 + 4 | 12 + 4 |

- P3, dónde se pierde la afinación buena en las 8 canciones de decidir: compite y pierde 3; las notas graves se oyen pero no llega a
  competir 3; no está en la lista del programa 1; otra cosa 1. Una causa necesitaba la mitad (4): **P4 no se construye**.
- Como dato, visto después y sin medir: en Everlong y Slither las notas finales tienen muchas por debajo de E1 (106 y 426), pero
  `elegir_afinacion` solo las mira cuando pYIN ya baja de E1.

**B2, G1 y G2, que el bajo de MuScriptor elija su afinación y una guitarra sencilla (28-12-2026; escrito antes de los datos; con las
cachés): ninguna pasa en desarrollo, así que validación no se ha medido.** `muscriptor --stage b2`, `g1` y `g2` (alrededor de un
minuto cada una). Criterios y definiciones exactas encima de `B2_PUERTA` en `banco.py`. 20 canciones de desarrollo; intervalos: 95 %,
sobre las canciones.
- **B2, la afinación elegida con las notas que escribe el bajo de MuScriptor: no pasa, cerrada.** La misma regla de siempre
  (`elegir_afinacion`), leyendo esas notas en vez de las de pYIN, contra la V4 de J5b tal como está. Arregla 1 de las 3 afinaciones
  mal (Everlong), con la puerta en 2, y no estropea ninguna; nota del bajo 78,22 -> 78,36 (+0,15 [0,00, 0,45]). Las otras dos se quedan
  igual: Hypnotize, que sigue en C# estándar y no en Drop C#, y You Really Got Me, que oficialmente suena un semitono por encima de E
  estándar, una afinación que no está en la lista del programa.
- **G1, esa afinación en la guitarra: no medida**, porque dependía de B2.
- **G2, solo los acordes en los tiempos fuertes: no pasa, cerrada.**

  | Desarrollo | Hoy | G2 | Cambio | Puerta |
  | --- | --- | --- | --- | --- |
  | Buenas, de las notas escritas | 47,4 % | 46,9 % | -0,5 [-4,6, +2,7] | 60 % o más |
  | `ch_f` | 0,5485 | 0,5061 | -0,042 [-0,069, -0,017] | -0,02 como mucho |
  | Saltos de 5 trastes o más por minuto | 3,44 | 1,01 | -2,43 | que no suban |
  | Notas escritas | 59723 | 13395 | | |
  | Notas oficiales que tenemos | 28344 | 6282 | 22062 se dejan de tocar | |

  Los acordes de los tiempos fuertes aciertan tanto como el resto: mejor en 10 canciones y peor en 10. Su parte del programa está,
  apagada, en la rama `g2-guitarra-sencilla`.

**D1, Dettato como otro oído para la guitarra (29-12-2026; escrito antes de los datos): no pasa ni solo ni como segunda opinión,
cerrado.** `muscriptor --stage d1 --set dev` (`dettato_d1.bat`; deja `d1-dev.txt`; unas 4 horas, y si se corta sigue donde iba).
Dettato 2.0.1 en su propio entorno, contra MuScriptor small, en las seis canciones de M4. A: la mezcla, con sus pistas de
guitarra. B: el stem de guitarra guardado, con todas sus notas. Criterios encima de `D1_PUERTA` en `banco.py`.

  | Seis canciones | MuScriptor | A | B | Puerta |
  | --- | --- | --- | --- | --- |
  | Nota de guitarra | 58,45 | 39,96 | 53,30 | 61,45 o más |
  | `ch_f` | 0,6623 | 0,4773 | 0,5557 | 0,6523 o más |
  | Buenas, de las notas oídas | 49,8 % | 59,7 % | 48,0 % | |
  | Notas oficiales oídas | 70,8 % | 42,3 % | 70,4 % | |
  | Segunda opinión, AUC | | 0,676 | 0,679 | 0,80 o más |

  Con B, las notas de MuScriptor en que coinciden los dos aciertan el 65,4 % en vez del 49,8 %, pero se pierde el 19,8 % de las
  buenas. Ninguna de las seis canciones llega a la puerta del AUC. Las otras 14 no se miden.

**R1, el modelo de guitarra de Riley como otro oído (1-1-2027; escrito antes de los datos): no pasa ni solo ni como segunda opinión,
cerrado.** `muscriptor --stage r1 --set dev` (`riley_r1.bat`; deja `r1-dev.txt`; unos 20 minutos). El piloto de D1 con las mismas
canciones y puertas, y una sola variante: `guitar-gaps.pth` de hf_midi_transcription, en su propio entorno, sobre el stem de guitarra
guardado. Criterios encima de `R1_VARIANTES` en `banco.py`.

  | Seis canciones | MuScriptor | Riley | Puerta |
  | --- | --- | --- | --- |
  | Nota de guitarra | 58,45 | 37,77 | 61,45 o más |
  | `ch_f` | 0,6623 | 0,3258 | 0,6523 o más |
  | Buenas, de las notas oídas | 49,8 % | 55,6 % | |
  | Notas oficiales oídas | 70,8 % | 38,8 % | |
  | Segunda opinión, AUC | | 0,650 | 0,80 o más |

  Las notas de MuScriptor en que coinciden los dos aciertan el 74,1 % en vez del 49,8 %, pero se pierde el 52,6 % de las buenas.

**S1, una guitarra segura: solo las notas en que coinciden MuScriptor y Riley (1-1-2027; escrito antes de los datos): no pasa en
desarrollo, cerrada; validación no se ha medido.** `muscriptor --stage s1 --set dev` (`segura_s1.bat`; deja `s1-dev.txt`; unos 40
minutos). La idea sale de las seis canciones de R1, así que se mide en las otras 14, con la puerta de G2. Criterios encima de
`S1_HUECO_S` en `banco.py`.

  | 14 canciones | Hoy | S1 | Cambio | Puerta |
  | --- | --- | --- | --- | --- |
  | Buenas, de las notas escritas | 48,4 % | 65,5 % | +17,2 [+7,1, +26,9] | 60 % o más |
  | `ch_f` | 0,5048 | 0,2438 | -0,261 [-0,416, -0,145] | -0,02 como mucho |
  | Saltos de 5 trastes o más por minuto | 3,92 | 1,57 | -2,35 | que no suban |
  | Nota de guitarra | 47,63 | 26,11 | -21,5 | |
  | Notas escritas | 39683 | 13010 | | |
  | Notas oficiales que tenemos | 19249 | 8525 | 10724 se dejan de tocar | |
  | Notas oficiales en un hueco | 1,3 % | 28,7 % | | |

  Como dato, visto después: Riley casi no oye nada en Don't Look Back in Anger (44 notas) ni en You Really Got Me (53), con el stem
  a un volumen normal y los dos oídos a tiempo.

**Q1, el bajo a dos oídos (1-1-2027; escrito antes de los datos): pasa en desarrollo, NO se confirma en validación, cerrada.**
`muscriptor --stage q1` (`bajo_q1.bat`; minuto y medio en desarrollo y tres en validación; solo cachés). El bajo de MuScriptor (V4) y, donde calla 4 s
o más, nuestras notas. Criterios encima de `Q1_JUEZ` en `banco.py`.

  | | Desarrollo (20 canciones) | Validación (46) | Puerta |
  | --- | --- | --- | --- |
  | Notas oficiales en un hueco con el bajo de MuScriptor | 4,3 % [1,5, 7,5] | 1,4 % [0,5, 2,6] | 1 % o más, para poder juzgar |
  | De esas, recuperadas | 52,6 % [29,7, 70,4] | 56,4 % [43,7, 75,2] | 50 % o más |
  | Notas de relleno buenas | 58,7 % [42,4, 74,0] | **29,7 %** [16,7, 45,1] | 50 % o más |
  | Nota del bajo frente a V4 | +0,89 [+0,15, +1,99] | -0,02 [-0,27, +0,27] | -0,3 como mucho |

  En validación, MuScriptor calla sobre todo donde el bajo oficial también calla: siete de cada diez notas que pondríamos ahí están mal.
  No se ha construido nada.

**Q9, el índice de púa de hoy (1-1-2027; escrito antes de los datos): no pasa, cerrada.** `learn --stage q9` (`pua_q9.bat`, segundos). El
`indice_pua` que guarda cada canción frente a `bassPick` del bajo oficial, con los grupos de P1 (45 canciones deciden y 71 confirman).
Criterios encima de `Q9_MIN` en `banco.py`. Con púa y sin ella: 23 y 22 canciones para decidir, 33 y 38 para confirmar, así que se puede
decidir. AUC **0,435** [0,271, 0,603], con la puerta en 0,80: el índice no distingue la púa de los dedos. El umbral de hoy (7 dB) acierta en 23 de
45 canciones y decir siempre «dedos», en 22. "confirm" no se ha medido.

**Q31, cuáles de nuestras notas son buenas (1-1-2027; escrito antes de los datos): PASA, en los dos grupos.** `learn --stage q31`
(`aprender_q31.bat`, tres minutos por grupo; solo cachés). Aprende de los arreglos oficiales de las 45 canciones de "decide", en cinco partes
por artista: ninguna cifra sale de una canción de un artista visto al aprender. Quince medidas de cada nota, y se van las que tienen poca
probabilidad de ser buenas. Criterios encima de `Q31_SEMILLA` en `banco.py`.

  | | Decide (45 canciones) | Confirma (71) | Puerta |
  | --- | --- | --- | --- |
  | AUC, notas buenas frente a malas | 0,849 (árboles; logística 0,830) | 0,854 | 0,80 o más en "decide" |
  | Nota del bajo | 69,33 → 72,10: **+2,76** [1,85, 3,58], sube en 38, baja en 7 | 68,55 → 71,35: **+2,80** [2,04, 3,47], sube en 61, baja en 9 | +1 o más en "decide", que no baje en "confirma" |
  | F de las notas | 0,601 → 0,652 | 0,600 → 0,650 | |
  | F de los ataques | 0,727 → 0,760 | 0,740 → 0,767 | |
  | Cuerda y traste | 0,722 → 0,721 | 0,687 → 0,690 | |
  | Notas repetidas recuperadas | 0,765 → **0,692** | 0,797 → **0,704** | |
  | Notas por canción | 740 → 537 | 795 → 554 | |

  Con probabilidad por debajo de 0,4, la nota se va. El precio está en dos filas: se van tres de cada diez notas, y con ellas algunas
  repetidas buenas. Lo que más dice es cuánto sube el stem de bajo en la nota (+), su sitio en el pulso (fuera de él, peor), su volumen y si
  pYIN y CREPE están de acuerdo con su tono. No se ha construido nada: falta decidir si se hace y cómo.

**Q32, los costes de la mano aprendidos de las líneas oficiales (1-1-2027; escrito antes de los datos): no pasa, cerrada.** `learn --stage
q32` (`aprender_q32.bat`, tres minutos). 200 combinaciones al azar de `MANO_*`. En nuestras notas de "decide", la cuerda y el traste oficiales
pasan de 0,722 a 0,750: **+0,029** [-0,006, +0,073], con la puerta en +0,03; sube en 18 canciones y baja en 18, y no baja ninguna otra columna.
En las propias líneas oficiales, 0,751 con los costes de hoy y 0,014 más fuera de cada parte. "confirma" no se ha medido.

**Q33, la afinación con una puntuación lineal aprendida (1-1-2027; escrito antes de los datos): no pasa, cerrada.** `learn --stage q33`
(`aprender_q33.bat`, segundos). En "decide" arregla **3** de las 8 canciones que hoy están mal (las 3 que pedía la puerta), pero **estropea 1** (la
puerta: ninguna). "confirma" no se ha medido.

**Q34, la púa con cuatro medidas (1-1-2027; escrito antes de los datos): no pasa, cerrada.** `learn --stage q34` (`aprender_q34.bat`, un
minuto). Se midió porque Q9 falló por su AUC. AUC **0,271** [0,128, 0,423] en "decide", con la puerta en 0,80, y peor que el índice solo (0,435).
Cada medida por su cuenta queda entre 0,43 y 0,50: ninguna distingue la púa de los dedos. "confirma" no se ha medido.

**Q15, FiloBass como segunda opinión de nuestro bajo (1-1-2027; escrito antes de los datos): no pasa, cerrado.** `muscriptor --stage q15 --set dev`
(`filobass_q15.bat`; deja `q15-dev.txt`; 17 minutos en CPU). `filobass_20000_iterations.pth` de hf_midi_transcription (MIT), con el entorno de
R1, sobre el stem de bajo guardado de las seis canciones de D1. Su red es la de github.com/xavriley/piano_transcription_inference: el paquete
de PyPI con el mismo nombre descarga otro modelo encima de un archivo tan pequeño. Criterios encima de `FILOBASS_SHA256` en `banco.py`.

  | Seis canciones | | Puerta |
  | --- | --- | --- |
  | AUC, nuestras notas buenas contra las malas según coincida | **0,789** (3 canciones de 6 en 0,80 o más) | 0,80 o más |
  | Nuestras notas buenas | 61,0 % de 5394 | |
  | De las notas en que coincide | 86,4 % de 2735 | |
  | Buenas en las que no coincide | 28,2 % | |

**Q17, MuScriptor mediano (1-1-2027): sin medir.** Sus pesos piden aceptar la licencia en Hugging Face con una cuenta, y no se había hecho.

**Q16, Guitab para la cuerda y el traste de la guitarra (1-1-2027; escrito antes de los datos): no pasa, cerrado.** `muscriptor --stage q16 --set dev`
(`guitab_q16.bat`; deja `q16-dev.txt`; 11 minutos en CPU). Aquí Guitab (E25, pesos no comerciales) no añade nada que oiga: solo elige la cuerda
y el traste de las notas que el programa ya escribe de MuScriptor, en las 15 canciones de desarrollo en Mi estándar, sobre el stem de guitarra
guardado. Criterios encima de `Q16_PUERTA` en `banco.py`.

  | 15 canciones, 23.434 notas | La digitación del programa | La de Guitab | Puerta |
  | --- | --- | --- | --- |
  | En la cuerda y el traste oficiales | 68,9 % [47,0, 83,3] | **66,0 %** [47,1, 78,6] | 72 % o más |
  | `ch_f` | 0,5371 | 0,5371 | que no baje |

  Mejora en 7 canciones, empeora en 7 y en una queda igual.

**L2, más tiempo antes de la primera nota (26-12-2026).** Puerta: las mismas notas y la misma sincronía que sin la
opción, quitando el silencio añadido. **Pasa** en R.E.M. (la única canción de desarrollo que empieza antes del segundo
8): su primera nota pasa de 2,900 a 10,000 s, F 1,000, mismas cuerdas, trastes y técnicas, tiempos a 1,0 ms como mucho y
compases a 0,0 ms. **Corrección (27-12-2026):** esa primera nota era falsa, en el silencio con que empieza la grabación
(ya corregido), así que R.E.M. no necesitaba la opción. Comprobada otra vez en una canción en la que el bajo sí entra al
momento (354 notas, la primera de 3,058 a 10,001 s, mismas cuerdas y trastes, tiempos a 1,0 ms como mucho, pulsos y
audio a 0,0 ms) y probada en el juego: encendida por defecto desde entonces. La puntuación no cambia con ella: todos los
tiempos se comparan quitando el silencio inicial.

**J7 y L3, volver a procesar con los stems guardados (26 y 27-12-2026).** Puerta, escrita antes de los datos: las mismas
notas que separando de nuevo (L3: F >= 0,99 en al menos 5 canciones de desarrollo). **Medido: no pasa, no está en el
programa.** F 0,979, 0,969, 0,960, 0,979 y 0,929 (Queen, R.E.M., Ramones, Hypnotize, Kinks), con 229 s por canción en
lugar de 451. Los stems se guardan en Ogg Vorbis, que pierde calidad; dos medidas con los mismos stems, o separando dos
veces, sí dan notas idénticas. El código está en la rama `j7-l3-stems-guardados`. Al medirlo salió que el ruido de CREPE
dependía de lo que se hubiera ejecutado antes; ahora tiene su propia semilla (`CREPE_SEMILLA`).

**J5b, el bajo de MuScriptor como tercera opinión (roadmap J5b, 22-12-2026; escrito antes de los datos; CPU, solo
cachés).** `muscriptor --stage j5b [--run 0.9.3-b2]` (`muscriptor_j5b.bat`, minutos; deja `j5b-dev.txt` y `j5b-val.txt`)
reescribe nuestras notas de bajo con las de MuScriptor y puntúa el resultado como `evaluate`. Cada variante cambia las
notas en una copia temporal de la carpeta de la canción; el propio código del programa las vuelve a digitar (en la
afinación que ya tenía la canción) y escribe el XML y sus niveles, como `--regenerate`. No se abre ningún audio, la medida
no se toca, y la referencia es nuestro bajo reescrito igual sin cambiar sus notas (tiene que puntuar como la medida; si
no, lo dice). «Acuerdo»: una nota de bajo de MuScriptor en nuestra rejilla a ±50 ms con el mismo tono. Solo cuentan como
bajo `acoustic_bass`, `electric_bass` y `contrabass` (no `bassoon`, el fagot).
- **V1**: se quitan nuestras notas de tono poco fiable (candidatas de `muertas.json`) sin acuerdo.
- **V2**: esas notas toman el tono de MuScriptor si tiene una nota a ±50 ms; si no, se quitan.
- **V3**: como V2, en todas nuestras notas.
- **V4**: el bajo de MuScriptor en lugar del nuestro, en nuestra rejilla, una nota a la vez.

Puerta: +1 punto de score del bajo o más en desarrollo y que no baje en validación. La ganadora se elige solo en
desarrollo (la de más score; entre las que quedan a menos de 0,5 de ella, la más simple) y validación confirma esa o no
entra ninguna. También se enseñan F de notas, cuerda/traste y repeat; por canción solo en desarrollo (regla 6). JSON
`j5b` en `datos/results/j5b.json`. Todo escrito encima de `J5B_VARIANTES` en `banco.py`. No cambia nada en el programa.

**Fase E1 (roadmap G5, 18-12-2026; reglas, puerta y ganadora escritas antes de los datos, encima de `G1_PARAMS` en
`auto_cdlc.py`; todo apagado en el programa).** Tiempos fuertes: el primero de cada compás y, en compases de un número par
de 4 o más pulsos, el del medio; un medio compás es un tiempo fuerte y los pulsos hasta el siguiente.
- **H7** (`bajo`), el bajo manda la fundamental: la nota del bajo de un pulso es nuestra nota atacada en él (a menos de
  un octavo de pulso) o, si no, la que sigue sonando a través de él, sacada del `analisis.json` de la medida. En cada
  medio compás, si el acorde de madmom en el tiempo fuerte tiene debajo una nota que no es su fundamental, su tercera ni
  su quinta, la fundamental pasa a ser la del bajo en los pulsos de ese medio compás con ese acorde, mayor o menor según
  el croma. No cambia nada sin acorde, sin nota del bajo en el tiempo fuerte o con el bajo en una nota del acorde (C/E
  sigue siendo C).
- **H6** (`quinta_dudosa`), encima de H7: un tramo del mismo acorde con la tercera débil (como la regla 1, sin la
  condición de saturación) o con las dos terceras a menos del 75 % una de otra pasa a quinta. Se juzga con `ch_compat`.
- **H1** (`ritmo_armonico`), solo para medir: cada medio compás toma la etiqueta de la mayoría y los acordes de un pulso
  se unen al vecino.
- **Puerta:** mediana por canción de cambios de acorde por compás a ±30 % de la oficial y `ch_compat` sumado como mucho 1
  punto por debajo del de madmom (columnas `d.compat` y `E1`). **Ganadora:** de H7 y H7+H6 que pasen, la de más
  `ch_compat`; se confirma en validación en el mismo sentido (regla 6). El archivo de resultado la guarda en `e1_winner`.
- Solo dato: `H6`, `H1`, `H7 every beat`, `H7 attack only`, `H7 kind madmom`, `H7 root only`, `H7+H6 pair 0.6/0.9`,
  `H7+H1`.
- Validación: la medida necesita los segmentos de madmom de `chords` para sus canciones de validación: `chords MEDIDA
  --set validation --source mix --recognizer cnn` (alrededor de un minuto por canción) y después `chordrules MEDIDA --set
  validation`.

### IDMT-SMT-Bass-Single-Track

[IDMT-SMT-Bass-Single-Track](https://zenodo.org/records/7544099) tiene 17 líneas de bajo con cuerda y traste
anotados. `idmt` pasa sus notas, en orden, por la digitación de auto-cdlc y da la parte que cae en la cuerda y
el traste anotados (la medida del roadmap B6). El lector acepta XML (un elemento por nota con ataque, final,
tono, cuerda y traste) o una tabla de texto `ataque final tono cuerda traste`. Aún no se ha probado con los
archivos reales.
