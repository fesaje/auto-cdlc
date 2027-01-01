# How it works

**English** | [Español](../es/funcionamiento.md)

The whole pipeline is in `auto_cdlc.py`. The figures in this document are those of version 0.3.

## 1. Preparing the batch

`input` is compared with `output`: a song is done if its folder has the `.gp5`. Pending songs are
grouped by album artist and album, taken from the tags, or from an iTunes search if there's no album.

Earlier logs tell which songs failed and how long a song takes on average. Each album's answers are saved
in `output/album_settings.json`.

## 2. Bass separation

MDX-Net model **kuielab_b_bass**, run with
[audio-separator](https://github.com/nomadkaraoke/python-audio-separator) (ONNX on CPU). With
`separation_model = auto` (the default since 0.8.7), after transcribing with MDX the song is separated and
transcribed with Demucs (`hdemucs_mmi`) too, and each song keeps one: Demucs, unless it has under 5 % of
reliable pitch or 1.45 times MDX's notes or more; Demucs whenever MDX has under 7 %. The fast way (`mdx`, or
`fast` in the `process.bat` question) keeps MDX only. If the separated
bass is 35 dB or more below the mix, each channel is first separated on its own (old stereo mixes put the bass on one side only) and the louder bass is kept; if that fails too, the song has no bass and is skipped. With `no_bass_version = yes`,
the rest of the mix (MDX's "No Bass" stem, or the sum of the other Demucs stems) is kept, with the same
lead-in silence as the game audio, for the no-bass version: a second project with the same arrangements,
its own title and DLC key.

How long each phase takes (since 0.9.2; roadmap A5) is in the report (TIME PER PHASE line) and in
`diagnostico.json` (`fases_s`): MDX separation, Demucs separation, the beats (they run alongside the MDX
separation, so only the wait for them adds to the total), transcription (MDX's and, with `auto`, Demucs') and the
rest (decoding, quantising, files, `.psarc`). The bench sums them up over its 20 songs (`banco.py times`).

## 3. Beat, downbeat and time signature

- **Beats**: [madmom](https://github.com/CPJKU/madmom)'s recurrent network + DBN model, with tempo between
  60 and 180 BPM. `vendor/` ships a pure-Python build of madmom, checked against the original, so nothing
  has to be compiled on Windows.
- **Downbeat**: [Beat This!](https://github.com/CPJKU/beat_this) (CPJKU). It's used whenever it counts the
  same beat as madmom, or half of it.
  - In triple-time songs, Beat This! counts eighth notes and its downbeat is also valid.
  - If none of these matches, madmom's bar network is used.
  - If madmom jumps between tempos (more than 3 % of beats out of place), Beat This!'s beats are used.
- **Repair**: gaps of 2–4 beats are filled in and doubled beats are removed.
- **Time signature**: a bar-by-bar Viterbi with a base of 4/4 or 3/4. The more likely one wins, and odd
  bars of 2 to 6 beats are allowed with low probability. The last bars are forced to the base metre,
  because beats are unreliable in endings.

## 4. Notes

- **Onsets**: `librosa`. For rhythm it uses the attack's peak minus the song's typical backtrack, not the
  "backtracked" onset, which sometimes lands far too early.
- **Pitch**: first pYIN, and a CQT with harmonic summation when it's unsure. Then
  [CREPE](https://github.com/maxrmorrison/torchcrepe) (*tiny* model):
  - the audio is fed to it one octave higher, because CREPE fails on low bass notes;
  - when CREPE and pYIN disagree by one or two semitones, the note in the song's own scale wins (so modes
    are respected).
- **Repeated notes**: the string keeps ringing, so two hits on the same note look like one. Two things split
  them: madmom's onset network (RNN), which hears a string plucked again while it still rings, and fast
  energy rises below 400 Hz that come after a dip and are close to the note's peak. The network only splits
  notes librosa already found, so it doesn't add notes in silences. The network is used with
  `onset_detector = mixed` (or `neural`, only the network for every onset); `auto`, the default, is still
  `librosa` alone until the bench shows the network is better on real songs.

## 5. Quantisation, tuning and fingering

- **Quantisation**: to sixteenth notes. The offset between onset and beat is found by scoring alignment
  with sixteenths, eighths and quarters, within a bounded physical window.
- **Tuning**: the one that fits the repeated low notes is chosen (E standard down to BEAD, including Drop
  tunings). Among the candidates, the one whose fingering costs least wins (each tuning has a small prior
  penalty, and notes that have to be moved an octave to fit count against it). BEAD is used when the lowest
  note is B (nothing else reaches it); with `five_string = yes` it is the only candidate whenever the song
  goes below E. As pYIN hardly hears the lowest notes (low C# is 35 Hz), if the final notes have plenty (at least 3 %)
  below the repeated low note, the tunings that reach them compete too. It can be changed by hand afterwards (`--tuning`): the same notes are
  fingered again on the new strings.
- **Fingering**: dynamic programming over string and fret that minimises hand jumps. Hand positions
  (anchors) are computed afterwards. Since 0.9.1, with `fingering = hand`, an anchor whose notes need the
  pinky one fret beyond the hand is 5 frets wide instead of 4, so the game shows a stretch and not a jump.

- **Dead notes** (`mutes = on`, since 0.9.2, off by default; roadmap B3): a note is written as a dead note (an
  x, `mute` in the XML and a dead note in the `.gp5`) when, in the separated bass, it has a clear attack (the
  loudness jumps at least 9 dB over the 50 ms before), neither pYIN nor CREPE trust a pitch in its first frames,
  and its energy falls at once (15 dB within 80 ms of the peak, before the next note). Hits that come with a low
  attack (under 300 Hz: kick, snare body) of the rest of the mix within 15 ms are drums that leaked into the
  stem and are left out, unless they are off the beat and that drum hit is soft (ghost notes in funk), or the
  bass is clearly louder than the rest there. A dead note is fingered where the hand already is (the string and
  fret of the nearest plucked note). In the dynamic difficulty a dead note never stands for its bar, half bar or
  beat: it only comes in from the eighth-note step, and never in Alt. Bass. Every song keeps its candidates and
  their measures in `muertas.json` (a few KB), so the bench (`banco.py mutes`) can try other thresholds and
  `--regenerate --mutes on|off` can switch them without the audio. Measured on the bench (08-12-2026): 1 right out of 22 marked (5 %), and no other threshold
  comes close, so it stays off: in real stems, short plain notes without a clear pitch look just like dead notes.
- **Note durations** (`durations`, since 0.9.2, off by default; roadmap B14): a note's end comes from the
  transcription (the next attack, unless the loudness fell 30 dB before) and, in Rocksmith, it gets a sustain (the
  tail you hold) when it lasts a beat or more. With `durations = on` each note ends where the separated bass's
  loudness falls 20 dB under the note's own peak, or 45 dB under the song's loud bass (whichever comes first; never
  later than before), notes shorter than a beat get no tail, and the easy levels' lengthening (a note held up to
  the next, at most half a bar) no longer reaches a phrase's complete version (with `off` it did in phrases with
  few levels). Each song keeps where its notes' loudness falls in `duraciones.json` (a few KB), so the bench
  (`banco.py durations`) can try other thresholds and `--regenerate --durations on|off` can switch it without the
  audio. Only the main arrangement changes (not Alt. Bass nor the `.gp5`). Measured on the bench (09-12-2026): with
  the default separation the official long notes end 0.33 beats off (median; we tend to end early and 37 % get no
  tail), the official short ones get a tail in 9 % of cases, and cutting by the loudness hardly changes anything
  (0.29 → 0.29 beats, 19 % → 18 %), so it stays off: in real stems the bass rings up to the next note, and whether
  a note gets a tail is the transcriber's call, not where the sound stops. The long notes without a tail probably
  come from long notes split in two by the transcription.

## 6. Dynamic difficulty

Each note gets a rhythmic level: 0 if it's the first of the bar, 1 the half-bar one, 2 the beat, 3 the
eighth and 4 the rest.

Phrases are 4 bars long (8 for very long songs). The phrase boundaries are shifted by 0 to 3 bars to find
more repetitions. With `sections = named` (see below) phrases start where each section starts and then every
4 bars inside it.

For each phrase, versions from easiest to complete are generated. Each rhythmic step is added first in the
odd bars and then in all of them, like the community's DDC, up to 10 levels.

### Levels by the hand (`dd = hand`, the default since 0.9.1)

With `dd = notes` (the default up to 0.9.0) the levels only follow the beat. With `hand` (since 0.9.1, roadmap B11b) the
note on the first beat of each bar stays as it is, but from the half-bar step up each step's new notes join
bar by bar only while the bar stays easy for the hand: few enough notes per second, few enough hand moves
per second (both a share of the thresholds of the playability index, which grows with each step) and no two
notes too close together. Otherwise the note that costs most waits for the next step: first one that comes
too fast, then the one whose removal saves most hand work (a move of the hand, more frets, crossing
strings, worked out with the fingering's hand model on the level's own notes), with being off the strong beat
as a tie-break. So the easy levels keep the strong beats with the hand still and the jumps and fast notes
come later. It is built on events with their hand position and strings so that chords can use it (one strum
per bar in the easiest levels of a guitar arrangement). In the bench (`banco.py dd`) it is a little closer to the
official arrangements than `notes` (81.0 against 80.2; 11 songs closer, 1 further), measuring how far the hand opens
in each level; counting anchor moves it lost, because the official charts place anchors far more often.

### Levels by the riff (`dd = riff`, being tested)

Each note gets a score: mostly how many of the neighbouring bars have a note at the same place in the bar (the
rhythm the riff repeats, also off the beat), and also the beat, how long the note lasts, whether it changes pitch
and whether it comes after a rest. Each level of a phrase takes its best-scored notes along a density curve
(about 20, 40 and 70 % of the notes at a quarter, half and three quarters of the levels, as in the official
arrangements), and the first level keeps the best note of every bar. It stays off until the bench says so.

Repeated phrases are recognised with a one-sixteenth margin and share a name, so Rocksmith adds up their
progress. Each repetition gets its *heroLevels* (easy, medium and hard); without them the game would show
100 % from the start.

### Named sections (`sections = named`)

Rocksmith shows the section's name in Riff Repeater and Learn a Song. With `fixed` (the default) they're all
called "riff", one every 8 bars. With `named`:

1. For each bar, the mix's harmony (chroma of each quarter of the bar), timbre (MFCC) and loudness are
   measured, and every bar is compared with every other, also along 4 bars in a row (a passage that repeats
   shows as a diagonal).
2. Boundaries go where the song changes sharply (Foote novelty) and where the lyrics go from new lines to
   lines that repeat. Each section is at least 4 bars long and, where it can be, a multiple of 4.
3. Sections that sound alike along their bars are the same part. If one is longer than another of its part
   and its extra bars sound like what comes after the other one (a prechorus run into its chorus), it's split
   there.
4. Names, only from the list the game knows: with lyrics, a sung section whose lines are sung again is the
   chorus and the others are verses. Only one part can be the chorus, the one that comes back most (at least
   twice), because in rock the verses repeat lines too (a short one always right before the chorus, prechorus; one that comes
   once, after a chorus, bridge). Unsung: intro before the first vocals, outro after the last, solo if long
   and unique, riff otherwise. Without lyrics on LRCLIB, only intro, riff and outro.

The preview starts 2 s before the first chorus (the length of its fade-in); without a chorus, at the loudest
28 s, as before.

## 7. Tone, lyrics and simplified arrangement

- **Tone**: DLC Builder's database of official tones ([iminashi/tones](https://github.com/iminashi/tones)).
  It looks for the song first, then the artist and otherwise uses one of the reference tones.
- **Lyrics**: your own `.lrc` file if there is one; if not, [LRCLIB](https://lrclib.net), only with the same length (±2 s). Words are spread within each
  line, and characters missing from Rocksmith's font are replaced with similar ones.
- **Simplified arrangement**: the notes up to the chosen rhythmic level, held until the next one, with its
  own dynamic difficulty. It's marked as an alternative arrangement.

## 8. Reliability, playability and the bar map

- **Reliability** of the whole song (high, medium or low) from the warnings in the diagnostics: unsteady
  beat, doubtful downbeat, 5 or more odd bars, notes that don't fit the grid, barely measurable pitch. None:
  high; one: medium; two or more: low. The interface shows it as a traffic light (`■■■`, `■■□`, `■□□`, read
  from `diagnostico.json` → `fiabilidad`) and, with `reliability_mark`, the game's title carries `[?]` or `[??]`
  at its end: only the project's `Title.Value` changes; its `SortValue` (the game's sort order and the `.psarc`
  name), the DLC key and the arrangements stay the same. `analisis.json` → `marca_fiabilidad` keeps the song's
  choice for later regenerations.
- **Bar map** (`compases_dudosos` in `diagnostico.json`): the same warnings bar by bar. Unsure beat: a beat
  interval more than 20 % off the local one, beats added to fill a gap, or notes where no beat was
  detected. Doubtful downbeat: the downbeat activation of another beat of the bar is higher (not checked
  when the bars were shifted by the bass). Notes off the grid: at least 3 notes and 60 % of them more than
  0.35 of a 16th away from it. Unclear pitch: half of the notes (at least 2) with no pYIN pitch and no
  confident CREPE pitch (their pitch comes from the CQT fallback).
- **Playability** (`jugabilidad`): notes per second and anchor (hand position) changes per second in each
  phrase of the arrangement, and the share of notes that came from splitting repeated notes. A phrase is
  demanding from 6 notes/s or 1 change/s; with a quarter of the phrases demanding, the report suggests the
  simplified arrangement.

## 9. Project and build

The program writes:

- each arrangement's XML in Rocksmith format;
- the DLC Builder `.rs2dlc` project, on which DLC Builder's own checks are repeated.

It's built by **cdlc-pack** (`tools/cdlc-pack/codigo`), a small console application based on DLC
Builder's libraries, [Rocksmith2014.NET](https://github.com/iminashi/Rocksmith2014.NET) by iminashi (MIT
licence):

1. it converts the audio with Wwise;
2. it packages the `.psarc` with the same settings as DLC Builder's *Build Release*;
3. it reopens the package to check what ended up inside (levels, phrases, notes, lyrics).

### Guitar accompaniment (`guitar_accompaniment`, experimental, roadmap G1 and C1)

With `guitar_accompaniment = yes` (or `--guitar accompaniment`, in a batch or with `--regenerate`) a Combo guitar
arrangement (Rhythm path) goes into the same `.psarc`, built on the bass XML's beats, bars and phrases. Since
13-12-2026 (roadmap C1) it is presented as an **accompaniment**, not as a transcription of the song's guitar, because
the bench gets the chord's root right on 82 % of the beats but root and kind only on 42 %:

1. madmom's chord recognizer (CNN features and a CRF; major, minor or no chord) on the song's mix, once per song
   (`acordes.json`); each beat gets the chord that covers most of it.
Steps 2 and 3 are in the code but **off** since the bench measure of 12-12-2026 (both made the chords worse; see the
roadmap, G1):

2. **Fifth or triad.** The mix's distortion is measured like the bass tone's (`rasgos_saturacion`: highs against lows
   over the whole mix). If it is distorted, each run of the same chord whose third is weak in the chroma of the guitar
   register (C3–C7) becomes a fifth.
3. **Chord or single notes.** For each beat, how much of that chroma falls on the chord's notes and how much it
   changes inside the beat, each as the median of the bar: little fit or a lot of change means single notes, and the
   beat is left empty (single notes come with G2).
4. **Shapes.** For each chord, the shapes that sound it in the song's tuning (open shapes, E- and A-shape barres, power
   chords on the 6th or 5th string; checked by reading back the notes they sound), with fingers; a Viterbi over the
   runs of chords picks them so that the hand stays low and moves little. One hand shape and one anchor per run, a
   down strum on each beat. DLC Builder's generator makes the difficulty levels.

The thresholds and what keeps each rule on were written before looking at the bench (`G1_PARAMS`); `banco.py
chordrules` measures them against the official guitar arrangements, and also says whether each measure separates what
it should at all (a diagnostic that decides nothing).

## Test bench

`desarrollo/pruebas/` (in the repository, not in the download package) contains a generator of synthetic songs with a known answer, and an evaluator. The generator
makes bass, drums and accompaniment, with odd bars, syncopation, repeated notes and 3/4 bars. The
evaluator measures, against that answer:

- onset F1;
- repeated notes recovered;
- notes with the right pitch;
- beat and downbeat F1.

```
uv run python desarrollo/pruebas/sintetico.py FOLDER        # generates the cases
uv run python desarrollo/pruebas/evaluar.py FOLDER todo      # evaluates them
uv run python desarrollo/pruebas/muertas.py all FOLDER       # dead notes (B3): rock, funk and reggae cases
uv run python desarrollo/pruebas/duraciones.py all FOLDER    # note durations (B14): long, staccato and cut notes
uv run python desarrollo/pruebas/acordes.py all FOLDER       # guitar chords (G1): strummed, power and sus chords, single notes
```

Since 0.7 there is also the **evaluation bench** in `desarrollo/banco/` (roadmap B1, included in the
download): it takes 20 songs that come with Rocksmith 2014, with their official bass arrangement and their
audio, out of the game's `songs.psarc`, processes them and scores the result against the official
arrangement (notes, string and fret, techniques, bars), with one number per song and a total. Everything
stays on your computer. It also measures the fingering on the IDMT-SMT-Bass-Single-Track dataset. See
`desarrollo/banco/README.md`. Since 11-12-2026 it also takes out the official guitar arrangements (lead, rhythm,
combo) and scores a guitar transcription against them: chords per beat (root and kind, with and without the
inversion) and single notes (`banco.py guitar`), with madmom's chord recognizer as the baseline before the guitar
transcription (`banco.py chords`); `desarrollo/pruebas/acordes.py` is its synthetic case.
