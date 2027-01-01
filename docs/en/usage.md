# Usage

**English** | [Español](../es/uso.md)

With `language = en` the program's menus, questions and reports are in English. Folders, files,
options and `config.txt` keys are in English for everyone since 0.5. If you come from 0.4 or earlier, the
first run renames your folders (`entrada` → `input`, `salida` → `output`…) and converts your
`configuracion.txt` into `config.txt` (a copy is kept as `configuracion.txt.bak`). The old names
(`procesar.bat`, `--forzar`, Spanish keys and values) still work.

## Processing songs

Menus, questions and reports use the language chosen at install time (`language = es` or `en` in
`config.txt`).

**Updates**: when it starts, the program checks whether a new version has been published. If so, it shows
what's new and asks whether to update. The update:

- doesn't touch your configuration, your songs or the downloaded models;
- adds any new options to `config.txt`;
- relaunches the program with the new version.

Unattended batches don't update. Turn it off with `check_updates = no` or `--no-update`.

- **In batches:** put your songs (mp3, flac, wav, ogg, m4a…) in the **`input`** folder and double-click
  **`process.bat`**. You can keep adding songs there: the ones already processed are skipped.
- **One by one:** drag songs or a folder onto `process.bat`.

### Before starting: the batch questions

1. **Checks what's pending.** It compares `input` with `output` and tells you how many songs there are,
   how many are done and how many are left.
2. **Groups by artist > album**, using the mp3 tags (album artist and album). If a song has no album, it
   looks it up online by artist and title. If that fails too, it goes under "(sin disco)". If a file has no
   artist in its tags or its name (`Seaside Rendezvous.mp3`), when it is processed the artist is looked up
   online by title and length (±3 s); it is only used when one artist clearly wins, and the report says it was
   looked up. Otherwise it stays "Unknown". The answer is kept in `artists_found.json`.
3. **Songs that failed before**: if any songs gave an error in earlier batches, it lists them and asks
   whether to retry (the default is no). Songs with no bass (interludes, intros) are skipped without asking. Songs you don't retry are
   left out of the batch and nothing is asked about them.
4. **Batch questions**: starting difficulty, simplified arrangement, **bass separation** (`full`, with MDX
   and Demucs, or `fast`, MDX only and half the time; only asked with `separation_model = auto`, the
   default) and whether you want to **send the results** to help improve auto-cdlc (see below).
5. **Album questions**: bass tone and pick (`auto`, `pick` or `fingers`).
6. **Summary**: settings, albums, number of songs and estimated time. At the end, "Start? (y/n)".

In every question, **Enter** keeps the value in brackets. That's the value in `config.txt`, or
whatever you chose last time for that album (saved in `output\album_settings.json`).

If nobody answers within 60 seconds (`question_timeout`), the defaults are used for everything and the
batch starts on its own, so you can launch it and walk away. With `--no-questions` nothing is asked.

Each song takes about 3–4 minutes, depending on the computer. At the end, the summary lists the songs worth
checking (low reliability), the ones left without `.psarc` and the ones with no bass, and offers to move the
batch's files out of `input` (to `input\processed` and `input\discarded`).

### Output

- The **`.psarc`** files go to the `psarc` folder, or to the folder set in `psarc_folder` (Rocksmith's
  `dlc` folder is the handy choice).
- Everything else goes to **`output\Artist - Title\`**:

| File | What for |
|---|---|
| `informe.txt` | **Read this first**: tuning, pick, time signature, tone, lyrics, simplified arrangement, warnings. |
| `diagnostico.json` | All internal measurements. Only for debugging. |
| `*.rs2dlc` | DLC Builder project, in case you want to rebuild or edit by hand. |
| `*_bass_RS2.xml`, `*_bass2_RS2.xml`, `*_vocals_RS2.xml` | Bass arrangement, simplified arrangement and lyrics in Rocksmith format. |
| `*.ogg`, `*_preview.ogg` | Audio with a silent lead-in for the count-in bar, and the preview. |
| `*_nobass.ogg`, `*_nobass.rs2dlc` | With `no_bass_version = yes`: the song without bass and its project. |
| `portada.png` | Album art. |
| `*_AB.mp3` | **With headphones**: left = real bass, right = synthesised tab. |
| `*_clics.mp3` | The song with a click on every beat, higher-pitched on the downbeat. |
| `*.gp5`, `*.svl`, `*.mid` | Tab (Guitar Pro), beat map and MIDI, for Editor on Fire. |

- `output` also gets a **log for each batch** (`log_YYYY-MM-DD_HH-MM.txt`): one line per song, the
  reports and the full diagnostics. This is the file to attach if something goes wrong.

## `config.txt`

| Key | Values | What for |
|---|---|---|
| `psarc_folder` | path | Where to save the `.psarc` files. Empty: the program's `psarc` folder. |
| `build_psarc` | `yes` / `no` | With `no`, only the `.rs2dlc` project is created. |
| `online` | `yes` / `no` | With `no` it never goes online: no album art, official tones, lyrics or updates. |
| `wwise` | path | Wwise folder or path to `WwiseConsole.exe`, only if it isn't found automatically (it checks Program Files and `WWISEROOT`). |
| `cents_threshold` | number (30) | Minimum deviation of the recording from A = 440 before the *Tuning Pitch* is changed. |
| `album_cents` | `yes` / `no` | Same *Tuning Pitch* for the songs of an album that measure alike (within 10 cents of its median). |
| `difficulty` | `own` / `dlcbuilder` / `none` | Type of dynamic difficulty (see below). |
| `start_difficulty` | 0–95 | % of notes each phrase starts with. Asked for each batch. |
| `dd` | `auto` / `notes` / `hand` / `riff` | How the levels of `difficulty = own` are graded. `auto` (default): `hand` since 0.9.1. `notes`: by the beat only, as up to 0.9.0. `hand`: the same steps, but the notes that make the hand jump, cross strings or come fast wait for the harder levels, so the easy ones keep the strong beats with the hand still. `riff` (being tested, since 0.9.1): the easy levels keep the rhythm that repeats in the riff, also off the beat, and each level has about as many notes as the official songs. Songs made before 0.9.1 keep `notes` when regenerated; to change one without analysing it again: `process.bat --regenerate "output\Artist - Title" --dd hand` (and `--dd notes` to go back). The viewer's **l** key shows each level. Also `--dd`. |
| `split_repeated`, `reattack_threshold_db` | `yes` / `no`, dB (3) | Split repeated notes that come out as one long note. |
| `fingering` | `auto` / `classic` / `hand` | How the string and fret of each note are chosen. `auto` (default): the recommended one, `hand` since 0.8.6 (`classic` is the one up to 0.8.5). `hand`: follows the hand position (one finger per fret), avoids open strings and jumps, and the anchors match the fingering. Also `--fingering`. |
| `onset_detector` | `auto` / `mixed` / `neural` / `librosa` | How note attacks are found. `auto` (default): the recommended one, for now `librosa` as before 0.8. `mixed`: librosa plus madmom's onset network to split re-plucked notes (being measured on the bench). `neural`: only the network. Also `--onset-detector`. |
| `crepe_pitch` | `yes` / `no` | Pitch of each note with the CREPE network. |
| `quantize` | `auto` / `hard` / `soft` | How notes are placed on the beat in Rocksmith. `auto` (default): the recommended one, for now `hard` as up to 0.8.6. `hard`: every note exactly on the sixteenth grid. `soft`: each note moves 60 % of the way to the grid, keeping some of the feel, and sections where the bass plays a shuffle or triplets use the triplet grid (being measured on the bench). The `.gp5` keeps the sixteenth grid. Also `--quantize`. |
| `techniques` | `auto` / `off` / `safe` / `all` | Techniques in the tab, read from how the pitch of each note moves: slides (with the note they arrive at, linked), hammer-ons and pull-offs, and bends with their curve. `auto` (default): `off`. **Not recommended**: on real songs only 6–7 % of the slides it marks are right (bench, 0.8.8), so it stays for testing. `safe`: only the ones both pitch trackers see clearly (a missing technique is better than a wrong one). `all`: also the doubtful ones, vibrato and slides to nowhere at the end of a note. The report says how many went in. Only in the main arrangement, not in Alt. Bass or the `.gp5`. Also `--techniques`. |
| `mutes` | `auto` / `off` / `on` | Dead notes (fret-hand mutes, since 0.9.2): a hit with a clear attack but no pitch that stops at once, written as an **x** in the game and in the `.gp5`. Hits that come with the kick or the snare (drums that leak into the separated bass) are left out, except off the beat with a soft drum (ghost notes in funk). They only appear in the harder difficulty levels and never in Alt. Bass. `auto` (default): `off`. **Not recommended**: on the bench (51 official dead notes in 20 songs) it marked 22 and got 1 right, and half of the wrong ones fell on plain notes, so it stays as a test option. `on`: marked. The report has a DEAD NOTES line (with `off` it says how many `on` would mark). Songs processed with 0.9.2 or later can switch it without analysing again: `--regenerate "output\Artist - Title" --mutes on` (also in the Retouch window); the viewer's **d** key sets or removes one by hand. Also `--mutes`. |
| `durations` | `auto` / `off` / `on` | Note durations (since 0.9.2): `off`, as before: each note lasts up to the next one and gets a tail (sustain) when it lasts a beat or more. `on`: each note ends where the separated bass's loudness falls, and notes shorter than a beat get no tail, so a short note doesn't make you hold it. `auto` (default): `off`. **Not recommended**: on the bench, cutting by the loudness hardly changes anything (the median end error of the official long notes stays at 0.29 beats; tails on 18 % of the official short notes instead of 19 %), because in real stems the bass keeps ringing up to the next note, so it stays as a test option. The report has a NOTE DURATIONS line, and the tab viewer draws each note's tail. Songs processed with 0.9.2 or later can switch it without analysing again: `--regenerate "output\Artist - Title" --durations on` (also in the Retouch window). Also `--durations`. |
| `sections` | `auto` / `fixed` / `named` | Named sections in Riff Repeater and Learn a Song (intro, verse, prechorus, chorus, bridge, solo, riff, outro) instead of a "riff" every 8 bars. They come from the parts that repeat in the song and from LRCLIB's synced lyrics: the lines that are sung again are the chorus. Phrases start where each section starts and the game's preview 2 s before the first chorus. Without lyrics on LRCLIB it only writes intro, riff and outro (better a plain name than a wrong one). `auto` (default): `fixed`, as up to 0.8.8. **Not recommended**: on the bench (20 official charts) only 37 % of what it calls chorus is one and the boundaries are no better than fixed ones, so it stays for testing. The report has a SECTIONS line. Songs already processed have to be processed again. Also `--sections`. |
| `crepe_octave` | `auto` / `crepe` / `pyin` | Who decides the octave when CREPE and pYIN disagree by exactly one octave. `auto` (default): the recommended one, for now `crepe` as up to 0.8.5. `pyin`: pYIN's octave is kept, because CREPE sometimes raises the lowest notes an octave (being measured on the bench). Also `--crepe-octave`. |
| `five_string` | `yes` / `no` (`no`) | 5-string bass: songs that go below E use BEAD, so you don't retune. |
| `bass_tone` | `auto`, `clean`, `clean_pick`, `overdrive`, `distortion`, `fuzz` or an official tone | Bass tone. It's the default for each album's question. |
| `scroll_speed` | 0.5–5, or `auto 1.3` | How fast notes travel down the highway (see below). |
| `simple_arrangement` | `beat`, `half`, `bar`, `eighth`, `no` | Simplified second arrangement. Asked for each batch. |
| `no_bass_version` | `yes` / `no` (`no`) | Also build a `.psarc` with the song without bass (see below). |
| `guitar_accompaniment` | `yes` / `no` / `muscriptor` (`no`) | Experimental: a rhythm guitar part (chords of the mix, one strum per beat) in each song's `.psarc`, on the Rhythm path. Not a transcription of the song's guitar (see below). About a minute more per song. `muscriptor`: the guitar transcribed by MuScriptor instead (about 15 minutes more per song; see below). Also `--guitar accompaniment\|muscriptor\|no`. |
| `bass_notes` | `auto` / `own` / `with_guitar` / `muscriptor` | Whose bass notes (experimental): auto-cdlc's (`own`), MuScriptor's on the songs with the MuScriptor guitar (`with_guitar`) or always (`muscriptor`, about 15 minutes more per song without that guitar). `auto` = the recommended one (`own` since 1.0.5). See *MuScriptor's bass notes* |
| `guitar_join_anchors` | `yes` / `no` (`yes`) | Experimental, only for the MuScriptor guitar: the hand stays put while the frets played fit under four frets (on the bench, half the hand moves or fewer; same notes and chords). Songs that already have it take it when they are regenerated. `no` = as before. |
| `long_lead_in` | `yes` / `no` (`yes`) | If the first bass note comes before second 8, add silence so that it comes at second 10 (the notes stay in time with the music). Only when a song is processed: to change one you already have, process it again. It looks at auto-cdlc's bass notes, so a guitar part, or MuScriptor's bass, may still start earlier. Also `--long-lead-in yes\|no`. |
| `reliability_mark` | `yes` / `no` (`no`) | Tag in the game's title the songs whose tab may be unreliable: `Title [?]` (medium) or `Title [??]` (low); high reliability gets no tag. Their place in the game's alphabetical list doesn't change. Also `--reliability-mark yes\|no`, and per song with Retouch (see "The reliability traffic light"). |
| `lyrics` | `yes` / `no` | On-screen lyrics: from your own `.lrc` file if there is one (see *Lyrics*), or from LRCLIB. |
| `question_timeout` | seconds (60) | Time without an answer before starting with the defaults. |
| `language` | `es` / `en` | Language of menus, questions and reports. Asked by `install.bat`. |
| `check_updates` | `yes` / `no` | Check for new versions when starting and offer to install them. |
| `send_results` | `ask` / `yes` / `no` | Voluntary sending of results (asked in every batch by default). |

Command-line options (for `process.bat` or `uv run auto_cdlc.py`): `--force` (redo songs already processed),
`--no-questions`, `--no-update`, `--no-psarc`, `--offline`, `--rebuild` (see below), `--psarc FOLDER`,
`--wwise PATH`, `--output FOLDER` and `--keep-stems` (keeps every separated stem as `.ogg` in the song's `stems`
folder, about 30 MB a song; the test bench uses it). `--help` lists them all.

### Dynamic difficulty

With `difficulty = own`, each 4-bar phrase starts with very few notes and adds more in rhythmic steps:
one note per bar, per half bar, per beat, per eighth note, and all of them. Each step is added first in
the odd bars of the phrase and then in all of them, up to 10 levels. Phrases that repeat (choruses,
verses) share progress.

`start_difficulty` removes the easiest levels. With 50, every phrase already starts with half of its
notes.

### Bass tone

- `auto`: if the song or the artist has official DLC, its tone is used. For that it checks a database of
  1,611 official bass tones, the same one DLC Builder uses. Otherwise it uses the clean tone, or the
  bright clean one if a pick is detected.
- `clean`, `clean_pick` (bright clean, for pick), `overdrive`, `distortion`, `fuzz`: tones from official
  songs chosen as references for each kind of sound.
- Any official tone name also works, for example `RageKilling_bassdist`.

There is no automatic distortion detection: it can't be told apart reliably from what the separator
leaves. That's why it's asked per album.

### Scroll speed

How fast the notes come towards you:

- **Lower:** you see them further ahead, but closer together.
- **Higher:** further apart, but with less time to read them.

With `auto 1.3` it follows each song's tempo: 1.3 at 120 BPM, half at 60, one and a half times at 180,
always between 0.9 and 2.2.

### Simplified arrangement

It shows up in the game as **"Alt. Bass"**, next to the normal bass. It only has the notes on the strong
points of the rhythm:

- `beat`: one per beat (default);
- `half`: one per half bar;
- `bar`: one per bar;
- `eighth`: one per eighth note.

Each note is held until the next one. It has its own dynamic difficulty and its own percentage.

### Bass separation model

`separation_model = auto` (the default since 0.8.7) separates and transcribes with MDX and with Demucs and
keeps one per song: Demucs, unless it loses the pitch (under 5 % of the song with a reliable pitch) or finds
1.45 times MDX's notes or more (on slow songs and long notes it hears notes that aren't there); and Demucs
whenever MDX has almost no pitch (under 7 %). On the test bench it gets more notes right (72.85 points
against 69.65 with MDX alone), but it takes about twice as long. The log says which one each song kept and
why.

`process.bat` asks before each batch whether you want the fast way (`fast`: MDX only), and the Batch tab of
the interface has a **Bass separation** option. `mdx` is that fast way every time, without asking, and gives
the steadiest note pitch. `demucs` puts the notes on the beat more precisely on clean mixes, but on dense
ones it can lose the pitch, and it takes about 1.5 times longer than MDX. With a synth bass Demucs may find no
bass at all; use `mdx` for those. For one batch only: `--separation mdx|demucs|auto` (then nothing is asked).

Demucs runs with a fixed seed, so the same song processed twice gives exactly the same result (before, two runs
differed a little: Demucs shifts the song at random). The report's BASS SEPARATION line says which separator the
song kept and that the seed was used.

If your `config.txt` still had the untouched `separation_model = mdx` (the old default), updating switches
it to `auto`. If you had changed it yourself, it is left as it is.

### Lyrics

They're looked up on [LRCLIB](https://lrclib.net) and only used if the length matches your file
(±2 s). LRCLIB gives the start time of each line: the words within the line are spread out
approximately.

**Your own lyrics** (since 1.0.4): put a synced `.lrc` file next to the song in `input`, with the same name
(`Song.mp3` and `Song.lrc`). It is used instead of LRCLIB's, also offline, and its length isn't checked: its times
have to be those of your audio file. It needs a time on each line, such as `[01:23.45]The line`; a file without them
isn't used, and `informe.txt` says so. Word-by-word times are ignored (only the lines' count).

For a song already processed, put the `.lrc` there or in the song's folder in `output` (there, with any name) and use
**e** (Retouch) > **Lyrics**, or `--regenerate "output\Artist - Title" --lyrics own`. `--lyrics online` looks them up on
LRCLIB again and `--lyrics no` removes them.

### Sending results

It's voluntary: you're asked in every batch. Enter means "yes", but if nobody answers (unattended batch)
nothing is sent. If you say yes, after each song this is sent:

- the diagnostics, the report and the tab (the bass XML files, and the guitar one if the song has a guitar
  accompaniment);
- your rating of the song, if you gave one (see below);
- the version, the system and the settings used;
- an anonymous installation ID.

The audio and the lyrics are never sent, and paths on your computer are removed before sending. It's
about 10 KB per song. It helps find the cases where the program fails and improve it. If the server can't be
reached (on football match days in Spain some of its addresses are blocked), the results are kept in
`pending_uploads` and sent with the next batch.

### Rating a song (1 to 5)

After each song you can rate how it turned out, from **1** (bad) to **5** (very good), for each arrangement:
the bass and, if the song has one, the guitar accompaniment, with a short comment if you like ("the chorus is
early", "the guitar chords are wrong in the bridge"). It's optional: without a rating everything works the
same.

- In `process.bat`, after each song of the batch: type the number and Enter (Enter alone skips it, `no` stops
  asking for the rest of the batch). Keys pressed while the song was being processed are ignored. If nobody
  answers within `question_timeout` seconds (60 at most), the batch goes on and stops asking, so a batch left
  running at night doesn't wait for anyone.
- In the interface: the **Ask for a rating after each song** switch in the Batch tab (on by default) opens a
  small window when each song finishes; the batch keeps going meanwhile. **Skip** (or Esc) closes it.
- Later, after playing it: key **p** in the Songs tab. The song's panel shows its rating and whether it was sent.

The rating is saved in the song's folder (`valoracion.json`; processing the song again with `--force` removes
it, because it was for the old tab) and travels with that song's anonymous results if `send_results` allows it.
A rating given after the song's results were sent (from Songs or from the interface's batch) goes on its own,
with the song's tab and diagnostics, when you leave **Send it** on. With `send_results = no` it is only kept in
the folder.

## What it detects on its own

- **Tuning**: E standard, Eb, Drop D, D, Drop C#, C#, Drop C, C, Drop B or BEAD (B standard). It stays in E
  standard unless there are low notes that don't fit. When the song goes below E, the drop and lowered
  tunings that reach its lowest note compete and the fingering decides; BEAD only when that note is B. Rocksmith's tuner asks for the right one.
  If it gets it wrong, choose it yourself: see *Choosing the tuning yourself*.
- **5-string bass**: with `five_string = yes`, every song that goes below E comes out in BEAD, which you play
  on your B, E, A and D strings without retuning.
- **Recording's tuning reference**: many records aren't at A = 440 Hz. If the deviation is large
  (`cents_threshold`), it's set as the *Tuning Pitch*. The songs of one album that measure alike (within 10
  cents of the album's median) all get the same one: the album's median if it reaches the threshold, and 440 if
  not, so you don't retune between songs of the same album (`album_cents = yes`, the default). It's applied after
  each batch, also to the album's songs done earlier, and when you retouch a song. To even out what you already
  have in one go: `process.bat --album-cents` (it only rewrites the Tuning Pitch and builds the `.psarc` again
  for the songs that change, without analysing; it says which songs it changes). The new `.psarc` has the same
  name as the old one, so it replaces it in the game's `dlc` folder.
- **Pick or fingers**, from the "click" of the attack. It can be set per album.
- **Time signature**: 4/4 or 3/4 (also 6/8), with odd bars of 2 to 6 beats. The report gives the
  minute of each odd bar.
- **Songs without bass** (interludes, intros): skipped with a warning instead of inventing a tab.

## Checking the result

`informe.txt` has two blocks that tell you where to look (since 0.7):

- **Playability**: notes per second and hand position changes per second in each phrase (4 bars), with the
  phrases that are demanding (from 6 notes/s or 1 position change/s). When a quarter of the phrases or more
  are, it suggests the simplified arrangement. If many notes of those phrases come from splitting repeated
  notes, it says so: if the record has one long note there, try `split_repeated = no` or a higher
  `reattack_threshold_db`.
- **Reliability** of the whole song: high, medium or low, with the reasons (see "The reliability traffic light"
  below).
- **Bars worth checking**: the bars where something looks wrong, with their minute in the original song:
  unsure beat (uneven, or filled in because the beat tracker went quiet), doubtful downbeat (another beat of
  the bar is stronger), odd bar, notes off the grid (most halfway between two 16ths, typical of swing and
  triplets) and unclear bass pitch (most notes with a pitch neither pYIN nor CREPE could measure). The
  interface shows the same as a coloured map, one square per bar.

1. Listen to `_clics.mp3`: the clicks should follow the drums and the high click should land on the
   downbeat. If the report says "tiempo 1 dudoso" (doubtful downbeat), start here.
2. Listen to `_AB.mp3` with headphones:
   - only the left side sounds → a note is **missing**;
   - only the right side sounds → there's an **extra** note;
   - both sound but clash → wrong note or wrong octave.

### The reliability traffic light

Every song gets a reliability level from the warnings of its analysis (unsteady beat, doubtful downbeat, many
odd bars, notes off the grid, unclear bass pitch): **high** with none, **medium** with one, **low** with two or
more. Since roadmap phase C3 it shows at a glance:

- In the **Songs** tab, the **Rel.** column: three bars and the word, in colour — `■■■ high` (green), `■■□
  medium` (yellow), `■□□ low` (red), `?` for songs from very old versions. The bars read without colour too.
  Clicking the header sorts the ones worth checking first (again, the other way; `?` always last). **f** (or the
  **Rel.** button next to the filter) cycles through *all* → *medium and low* → *low only* → *high only*. The
  text filter also takes `fiab:baja` / `rel:low` (and the other levels).
- In the **Batch** tab, processed songs carry the same bars next to them, and the batch's own songs get theirs
  when they finish; **f** (or the **Rel.** button) filters the tree the same way.
- **In the game**, if you want: with `reliability_mark = yes` (Settings, or `--reliability-mark yes` for one
  batch) the songs of medium or low reliability get a short tag at the end of their title: `Cerca del mar [?]`
  or `Cerca del mar [??]`. Only the shown title changes: the game still sorts them by the plain title, so they
  keep their place in the list, and the DLC key and the `.psarc` file name don't change (the old one is
  replaced). Songs already processed: **Retouch** (key e, *Reliability tag in the game's title*) or
  `process.bat --regenerate "output\Artist - Title" --reliability-mark yes|no`, in seconds, without analysing
  again. The tag follows the song's level if a later version measures it again, and the no-bass version never
  has it.

## In Rocksmith

- Pick the song in *Learn a Song*. If it has a simplified arrangement, you'll see **Bass** and **Alt.
  Bass**.
- Dynamic difficulty goes up by itself as you play well. To play everything from the start: **Riff
  Repeater** → select the whole song → *Set Difficulty* to 100 %.

## The interface (`auto-cdlc.bat`)

Since 0.5.1 there is also a text interface, in the style of Midnight Commander: run **`auto-cdlc.bat`**.
It works with the mouse or the keyboard and has three tabs. While it starts, the window says what it is
doing (checking for a new version, opening), and once open a line at the bottom shows what is still being read
(processed songs, the `input` folder) until the lists are complete.

- **Songs**: every processed song by artist, album and title (click a column header to sort by it, press
  **/** to filter) with its reliability (coloured bars, see "The reliability traffic light"; **f** filters by
  it), BPM, tuning, tone, pick, scroll speed and
  arrangement. The **Tuning** column uses the game's short names (E, Eb, Drop D, D, Drop C#, C#, BEAD…) and
  carries the cents when the recording is out of tune (`E +35¢`: the Tuning Pitch the game asks for); clicking
  its header sorts them from the highest tuning to the lowest, with each tuning together (again, the other
  way). The filter finds it too (`drop`, `eb`). Select a song to see its tuning, its report and a map of its
  bars (green fine, yellow or red worth checking). The tuning is read from what the song's folder already has
  (`analisis.json`, the XML or `diagnostico.json`), without analysing again; songs from very old versions
  without it show **?** (always at the end of the list). Keys: **v** (or Enter) view the tab and correct it (see below), **e** retouch (tone, pick,
  speed… see below), **p** rate it from 1 to 5 (see "Rating a song"), **b** build the `.psarc` again, **o** open its folder, **c** play the clicks, **a** play
  the A/B, **r** refresh.
- **Batch**: the songs in `input` and its subfolders, grouped by artist and album (from the tags), each
  marked new, processed, failed before or no bass. New ones come ticked. **Space** ticks the line under the
  cursor (a whole album or artist at once); **All**, **None**, **Only new** and **Invert** (keys t, n, v,
  i) act on the songs shown. The filter box (key /) narrows the list by artist, album or title, and
  **Only ticked** (key m) hides the unticked ones; while a batch runs, only its songs are shown. A ticked song that was already processed is done again.
  The first batch option, **What to make**, says what each song's `.psarc` gets: **Bass only**, or **Bass + guitar
  (experimental)**; with the guitar, **Guitar** picks **MuScriptor** (transcribed chords and notes, about 15 minutes
  more per song) or **Accompaniment** (madmom's chords, about a minute more). The summary at the bottom repeats it
  (`makes: bass + MuScriptor guitar`). If MuScriptor isn't set up yet, the line under it says so and **Start** opens
  the set-up first (see "MuScriptor guitar").
  Processed songs show their tuning next to them (the batch's own songs get it when they finish), and the
  summary at the bottom says how many different tunings the ticked songs have (`3 different tunings: E 4,
  Drop D 2, Eb 1`); tunings only 10 cents or less apart count as one (`E -30 to -38¢`), since nobody retunes for
  so little. **By tuning** (key a) groups the list by tuning (highest first; new songs, with no tuning
  yet, under **?**), the batch runs in that order and **Show in Songs** sorts them the same way: so you play the
  songs that share a tuning one after another without retuning. Processed songs also show their reliability
  bars, and **f** filters the tree by reliability. Choose the options on the
  right, check the summary at the bottom and press **Start**: the right side then shows the progress, and
  each song ends as done (reliable or worth checking), error or no bass. **Show in Songs** opens the
  Songs tab with just that batch. It's the same as `process.bat`, without the questions (full or fast
  separation is chosen in **Bass separation**, and the estimated time takes it into account).
- **Settings**: every option in `config.txt`, with a short explanation. **Save** writes them to the file.

`process.bat` keeps working as always. Both check for a new version when they start.

**Where the .psarc files go.** With several Rocksmith installs on the PC (other Steam libraries, a copy on
another drive), **Find Rocksmith…** next to `psarc_folder` in Settings lists them all with how many .psarc
each dlc folder has; pick one, or the first option for auto-cdlc's own `psarc` folder, and press Save. The
same from the command line: `process.bat --find-rocksmith`. The installer asks this too.

**From the mp3 to the game** (since 1.0.5). With `psarc_folder` empty the songs stay in auto-cdlc's `psarc` folder, where the game
doesn't see them. If Rocksmith's dlc folder is found at the end of a batch, the interface asks (once each time you open it) whether to use
it from then on and **copy** there the songs it doesn't have; `process.bat --find-rocksmith` asks too. It always asks first and checks the
size of each copy. It never overwrites, moves or deletes: a song that is there with another size is left alone, and it says so.

## Viewing the tab and correcting it

Since 0.9.0, **v** (or Enter) on a song in the Songs tab opens the **viewer**: the bass tab bar by bar, with
each bar's number, its section and a yellow or red square on the bars worth checking (the ones on the colour
map). The cursor moves from note to note.

- **Listen**: **Space** plays the song from the cursor's bar with the tab's bass on top (a plain bass sound,
  like the A/B's), and the cursor follows the note that's playing. **Space** again stops. **a** changes what
  you hear: song and tab together, A/B (song on the left, tab on the right) or the song only. It uses the
  system's player (on Linux it needs `paplay`, `pw-play`, `aplay` or `ffplay`).
- **Move around**: **← →** note by note (a bar without notes is a stop too), **↑ ↓** one row up or down,
  **n** and **p** the next or previous bar worth checking, **Home** and **End**. **t** goes to a time: type it
  as the game shows it (`2:14`) and the cursor goes to the nearest bar; the silence at the start is counted, and
  the top line shows the time of the cursor's bar. **w** makes the drawing narrower or wider.
- **Correct**: **+** and **-** move the note an octave up or down (on the string where the hand is);
  **Shift + ↑ ↓** (or **k** and **j**) move it to the string above or below with the same pitch; **x** (or
  Delete) removes it (it shows as a grey dot; **x** again brings it back); **d** makes it a dead note (an **x**,
  a hit with no pitch; since 0.9.2) or a plucked one again; **Shift + ← →** (or **<** and **>**)
  move the whole bar a sixteenth earlier or later; **m** marks the bar as "this is wrong" even if you don't
  know how to fix it; **s** names the section that starts at that bar (intro, verse, pre-chorus, chorus,
  bridge, solo, riff, outro) or removes it. **r** undoes what was done to the cursor's note and bar and **z**
  undoes the last change. Changed notes show in light blue and the notes of a moved bar in purple.
- **Apply**: each correction is saved at once in `analisis.json` (the analysed tab isn't touched, so
  everything can be undone). **g** rewrites the arrangement, the `.gp5` and the `.psarc` with them in a few
  seconds, without analysing the audio again. If you named a chorus, the game's preview starts at the first
  one. If you leave without applying, the Songs tab says so, and any retouch (**e**, **b** or `--regenerate`)
  applies them too.
- **See a difficulty level**: **l** shows the tab of the easiest level as the game will have it (with the
  corrections, applied or not) and **+** and **-** go up and down the levels; **Space** plays that level.
  Nothing can be corrected in that view: **l** or **Esc** goes back to the complete tab. Handy to compare
  `dd = notes` and `dd = hand` before playing them. Dead notes show as **x** there too, from the level where
  they come in.
- **Note durations** (since 0.9.2): a green thick line after a note is its tail (sustain) in the game, as far as
  you'll hold it; a note without one is short. The status line says how long the cursor's note is held. In the
  level view the tails are that level's (the easy levels hold some notes up to the next one).
- **Send them**: when applying you can send, anonymously, the marked bars and your corrections along with
  the original tab (never the audio). They are examples of where the detection goes wrong, to improve it.
  Only offered if `send_results` isn't `no`.

With hand-named sections, the Riff Repeater and dynamic difficulty phrases start where each section starts
and then every 4 bars inside it (whatever comes before the first section without a name goes as "riff").

## Retouching a song without analysing it again

Tone, pick, scroll speed, simplified arrangement, starting difficulty, the no-bass version, the guitar
accompaniment, the tuning, the lyrics and the reliability tag in the game's title can be changed
afterwards in a few seconds, without analysing the audio again. From the interface (**e** on the song) or
from the command line:

```
process.bat --regenerate "output\Artist - Title" --tone fuzz --pick yes --scroll 1.6
```

`all` instead of the folders does it to every song in `output` (the songs that fail are listed and the rest go on);
with no other option it only brings old songs up to date, such as the tuning's name in the game or bands with "The"
sorted by the next word:

```
process.bat --regenerate all
```

Options: `--tone` (`auto`, `clean`, `clean_pick`, `overdrive`, `distortion`, `fuzz` or an official tone
name), `--pick yes|no`, `--scroll` (0.5–5), `--simple no|bar|half|beat|eighth`, `--start-difficulty`
(%), `--dd notes|hand` (how the difficulty levels are graded, since 0.9.1), `--mutes on|off` (dead notes, since
0.9.2: only songs processed with 0.9.2 or later; the notes keep their string and fret), `--durations on|off` (note
durations, since 0.9.2: only songs processed with 0.9.2 or later), `--no-bass-version yes|no` and `--guitar
accompaniment|no` (the guitar accompaniment, see below) and `--bass-notes own|with_guitar|muscriptor` (whose bass notes,
see *MuScriptor's bass notes*), `--tuning` and `--lyrics own|online|no` (both since 1.0.4; see below and *Lyrics*). Whatever you don't pass is kept. It rewrites the XMLs and the DLC Builder project and builds the
`.psarc` again, which keeps the date it had; the change is noted at the end of `informe.txt`. `--reliability-mark yes|no` puts or removes the
reliability tag in the game's title (see "The reliability traffic light"). If the song has viewer corrections not applied
yet, `--regenerate` with no other options applies them.

Songs processed before 0.5.1 don't have the saved analysis (`analisis.json`), so for those only tone, pick
and speed can be changed.

The same options without `--regenerate` apply to a whole batch and skip those questions:
`process.bat --tone overdrive --pick no --simple bar`. `--send yes|no` too. `--tuning` and `--lyrics` only work with
`--regenerate`.

### Several songs at once

In the Songs tab, **Space** ticks the cursor's song and **d** its whole album (also the songs hidden by the filter); **t**
ticks the ones in sight and **n** none. With songs ticked, **e** opens one window for all of them: everything starts as
**(keep)**, so what you don't touch stays as each song has it. They are done one after another, and the ones that are already
like that aren't built again. If one fails the rest go on; at the end the log says how many were done and which failed, and
those stay ticked. Closing the window stops after the song in hand.

### Choosing the tuning yourself

When the tuning detected isn't the song's (usually because of a few low notes that aren't there), choose it in **e**
(Retouch) > **Tuning**, or from the command line, in seconds:

```
process.bat --regenerate "output\Artist - Title" --tuning E
```

It takes `E`, `Eb`, `"Drop D"`, `D`, `"Drop C#"`, `C#`, `"Drop C"`, `C`, `"Drop B"` or `BEAD`; `auto` goes back to the one
detected, with exactly the tab there was.

**Fewer notes** (since 1.0.5): a bass that repeats the same note fast can be joined into long notes, without analysing again. In
Retouch, *Fewer notes* says how many it would join; from the console:

```
process.bat --regenerate "output\Artist - Title" --fewer-notes count
process.bat --regenerate "output\Artist - Title" --fewer-notes yes
```

Only notes in a row with the same pitch and no gap between them are joined; dead notes and notes with a technique stay. Songs
processed with 1.0.5 or later know which notes come from splitting a long one (`split_repeated`), and only those are joined; in older
songs, and with MuScriptor's notes, every repeated note is, so look at the count first: it can be half the song. It is off by default,
and `no` gives back exactly the tab there was, your corrections included. The viewer shows the notes as the game has them.

If more than one tuning was in the running when the song was analysed, Retouch also has a button with the **second best**: press
it and then **Apply**. Most songs had only one, and then there is only the list.

- The notes heard are the same: only their strings and frets change. Those below the new lowest string go up an octave,
  and the change says how many; if there are many, the tuning detected was probably right.
- Your corrections from the viewer are kept. So is the guitar, which is tuned again like the bass.
- Songs processed since 1.0.4 remember the notes that had been moved an octave because they didn't fit, and put them
  back if the new tuning reaches them. For older songs, process them again (`--force`) first if you choose a lower tuning.

### Guitar accompaniment (experimental)

With `guitar_accompaniment = yes` in `config.txt` (or **Settings**; for one batch, **What to make: Bass + guitar** and **Guitar:
Accompaniment** in the Batch tab, or `--guitar accompaniment`), each
song's `.psarc` also gets a **rhythm guitar part**: a Combo arrangement, on the game's **Rhythm** path, next to the
bass. A guitarist can play along with you, or the game's two-player mode can pick bass and guitar. For a song already
processed: `--regenerate "output\Artist - Title" --guitar accompaniment`, or **e** (Retouch) in the interface.

It is an **accompaniment, not a transcription** of the song's guitar:

- madmom's chord recognizer listens to the whole mix and every beat gets the chord that covers most of it. It only
  knows major and minor chords: power chords, sus chords and riffs come out as plain major or minor chords, and it
  puts a chord on almost every beat, also where the guitar plays a riff of single notes.
- Each chord gets a real shape in the song's tuning — open, barre on the 6th string or on the 5th — with its fingers,
  chosen so the hand moves little, and one hand shape for each run of the same chord. One down strum on each beat.
  DLC Builder's generator makes the difficulty levels.
- On the bench (official guitar arrangements of 17 songs with chords, 12-12-2026) the chord's root is right on 82 % of
  the beats, but root and kind (major, minor, power chord…) only on 42 %. Two rules to tell power chords from triads
  and chords from single notes made it worse and are off. That is why it is called an accompaniment.
- **Where it works and where it fails.** It is fine on songs of strummed open chords (on the bench: Knockin' on
  Heaven's Door, Losing My Religion, Blitzkrieg Bop, Paint It, Black, Don't Look Back in Anger: the right chord on 80–99 %
  of the beats). It fails on songs built on **power chords** (Walk This Way, The Trooper, Hypnotize, Everlong, Heart
  Shaped Box: right root, wrong kind) and on **riffs** of single notes (Stone, Satch Boogie, Knights of Cydonia: chords
  where the guitar plays a riff). The chord can also change on every beat, and the strum is one down stroke per beat
  whatever the song's rhythm: that is why it can sound like random chords off the beat. Fixing that is the next work
  on the guitar (roadmap G5).
- In the game it shows as the Combo arrangement on the Rhythm path, and its tone is called **Accompaniment
  (experimental)** (since 1.0.1; a song made before gets it with any `--regenerate`, `--regenerate all`
  too).
- It takes about a minute more per song (madmom runs once and is kept in `acordes.json`, so later retouches take
  seconds). The report has a GUITAR ACCOMPANIMENT line.
- The guitar is tuned like the bass: its four low strings go down as much as the bass's four, and its B and high E
  go down as much as the bass's G string (the MuScriptor guitar too). The cents (Tuning Pitch) are the same:

  | Bass (4 strings) | Guitar (6 strings) |
  | --- | --- |
  | E A D G (E standard) | E A D G B E (E standard) |
  | Eb Ab Db Gb (Eb standard) | Eb Ab Db Gb Bb Eb (Eb standard) |
  | D G C F (D standard) | D G C F A D (D standard) |
  | C# F# B E (C# standard) | C# F# B E G# C# (C# standard) |
  | C F Bb Eb (C standard) | C F Bb Eb G C (C standard) |
  | B E A D (BEAD / B standard) | B E A D F# B (B standard) |
  | D A D G (Drop D) | D A D G B E (Drop D) |
  | C# G# C# F# (Drop C#) | C# G# C# F# A# D# (Drop C#) |
  | C G C F (Drop C) | C G C F A D (Drop C) |
  | B F# B E (Drop B) | B F# B E G# C# (Drop B) |

- To get past the game's 6-string tuner with a bass, tune the bass for the song first; then the frets are the same in
  every tuning, because each guitar string sounds one octave above its bass string:

  | Guitar string | Play on the bass |
  | --- | --- |
  | 6th (lowest) | lowest string the song uses, 12th fret |
  | 5th | next string, 12th fret |
  | 4th | next string, 12th fret |
  | 3rd | highest string the song uses (G; D in BEAD), 12th fret |
  | 2nd (B) | that same highest string, 16th fret |
  | 1st (high E) | that same highest string, 21st fret |

It is experimental, and the opinions of guitarists who try it are very welcome: rate its guitar from 1 to 5 after
playing it (key **p** in Songs, or after each song of the batch; see "Rating a song"), or tell us on the GitHub issues
or the Reddit and CustomsForge posts. Once a song has it, it stays through other retouches (`--tone`, `--dd`…) and when the song is
processed again with `--force`; `--guitar no` (or "no" in Retouch) removes it. `--guitar chords` is the old name and
still works.

### MuScriptor guitar (experimental, roadmap G4)

With `guitar_accompaniment = muscriptor` (in **Settings**, **What to make: Bass + guitar** with **Guitar: MuScriptor** in the Batch tab, `--guitar
muscriptor` for a batch, or `--regenerate "output\Artist - Title" --guitar muscriptor`; also **e**, Retouch), the
guitar part is **transcribed by MuScriptor** (Kyutai and Mirelo) instead of madmom's chords: a model that listens to the
mix and writes the notes it hears, with their instrument. Its guitar notes become the Combo arrangement: its chords
with real shapes in the song's tuning (one hand shape per run of the same chord, a strum where MuScriptor hears one;
chords that are not major, minor or a power chord keep their own notes), and its single notes fingered on the six
strings by hand position, as the bass is.

- On the bench (official guitar arrangements, 21-12-2026) it is clearly better than the accompaniment: guitar score 49
  against 28 (43 against 16 on the validation songs), chord kind right on 60 % of the chord beats against 42 %, and it
  plays single notes (F 0.34) where the accompaniment puts chords. Its weak point: on 1 beat in 4 of an official chord
  it plays a single note or another root (the chord root right on 74 % against 82 %). It is still a model's
  transcription, not checked by anyone.
- **It works best on songs with a single guitar.** With several at once, their notes end up mixed in one arrangement:
  chords nobody plays, or jumps from one part to the other. It doesn't write bends or other techniques (slides,
  hammer-ons, palm mutes…): only which note sounds and when.
- **It is slow**: about 15 minutes for a 4-minute song on the CPU (it is kept in `muscriptor.json`, so later retouches
  take seconds). It runs apart with uv (its own environment, downloaded the first time; nothing is added to the
  install).
- **Licence**: its code is MIT and its weights CC-BY-NC 4.0 (non-commercial use, like madmom's models). Hugging Face
  asks for a (free) account and for accepting that licence, once.
- **Setting it up (once)**: in the interface, **Settings > Set up MuScriptor…** (or the button under the Guitar choice
  of the Batch tab; **Start** opens it too if it's missing). It checks four steps and marks each ✓ or ✗ with what to do:
  1. **uv** (auto-cdlc installs it; if it's missing, run install again).
  2. **A Hugging Face session on this PC**: **Create account** opens the page; **Log in** opens Hugging Face's own
     login in a window of its own. There, don't paste anything: leave **Log in with your browser** selected, press
     Enter, open the link it shows in your browser, log in and authorize. The window says "Login successful" when it's
     done. auto-cdlc never sees your password or token. **Switch account** logs out first: use it if the saved session
     stopped working or it's the wrong account. (Prefer a token? Create one of type Read, with any name, at
     https://huggingface.co/settings/tokens, move down to **Paste an access token**, press Enter, right-click once to
     paste — nothing shows, that's normal — and press Enter. Pasting it into the menu itself does nothing useful.)
  3. **The weights' licence**: **Open the licence**, and accept it with the same account.
  4. **A 10-second test**: it downloads MuScriptor's environment and weights (several minutes the first time) and
     transcribes a short clip. When it says **MuScriptor is ready**, you're done.

  The window checks again by itself every few seconds while you do the steps, so you only follow them; **Check
  again** and **Test again** repeat a step at once. Without the interface, the first song in `process.bat` asks for
  the licence and the login in the console.
- In the game its tone is called **MuScriptor guitar (experimental)**. The report says how many chords and single
  notes it wrote. `--guitar no` removes it; `--guitar accompaniment` goes back to madmom's chords.

### MuScriptor's bass notes (experimental)

MuScriptor hears every instrument of the mix, so its bass can take the place of auto-cdlc's in the tab. On the bench
(official bass charts, 22-12-2026) that is clearly better: bass score 78 against 73, and 78 against 68 on the validation
songs, though worse on about one song in seven, and it sometimes leaves long stretches without a single note. So it is
**only used if you ask for it**: since 1.0.5 every song gets auto-cdlc's bass, also those made with the MuScriptor guitar (in
1.0.3 and 1.0.4 those took MuScriptor's). Songs already made keep the bass they have.

- **On a song already processed**: `--regenerate "output\Artist - Title" --bass-notes muscriptor`, or **e** (Retouch) >
  **Bass notes**. Seconds if the song has the MuScriptor guitar; otherwise MuScriptor runs once (about 15 minutes, and it
  has to be set up: see above). `--regenerate all --bass-notes with_guitar` changes only the songs with that guitar.
- **In a batch**: `with_guitar` (only the songs with the MuScriptor guitar, no extra time: it is the same run) or
  `muscriptor` (always). Choose it with `bass_notes` in `config.txt` (or **Settings**), **Bass notes** in the Batch tab, or `--bass-notes`.
- **To go back**: `--bass-notes own` (or Retouch). auto-cdlc's notes are kept in the song's folder and come back exactly
  as they were.
- Beats, bars, tuning, Tuning Pitch, pick and tone are still auto-cdlc's. If MuScriptor fails or hardly hears any bass, the
  song keeps auto-cdlc's notes and `informe.txt` says so (line **BASS NOTES**).
- The viewer's corrections of notes and bars go with the notes they were made on: changing the bass puts them away, and
  changing back brings them back. `with_guitar` leaves alone the songs you have corrected.
- Dead notes and note durations (`mutes`, `durations`) don't apply to MuScriptor's notes.

### Guitar test part (roadmap G0, for testing)

`--regenerate "output\Artist - Title" --guitar test` puts instead a hand-made test part on the song's own bars (since
0.9.3), to check that guitar arrangements load and play in the game. Every 4 bars: a G chord strummed on each beat
(one hand shape: the game draws the shape once and then repeats it), the same with C, an A minor arpeggio in eighths
and an A minor pentatonic line at the 5th fret. `--guitar accompaniment` goes back to the accompaniment and `--guitar
no` removes the guitar.

### The no-bass version

With `no_bass_version = yes` (or `--no-bass-version yes` for one batch), each song also gets a second
`.psarc` with the same tab over the song **without the bass** (the rest of the mix the separation leaves).
It shows in the game as a song of its own, "Title (no bass)", with its own scores, so you can play the
bass line with the band and hear only yourself. It takes a little longer (Wwise converts one more audio
file) and the `.psarc` is about as big as the song's.

For a song already processed, `--regenerate "output\Artist - Title" --no-bass-version yes` (or **e** in the
interface) separates its audio again (about as long as separating a new song) and builds it;
`--no-bass-version no` removes it, along with the `.psarc` it built. Retouching the song afterwards
(tone, pick, speed…) also updates its no-bass version.

## Building or editing by hand

- **DLC Builder**: open the `.rs2dlc` (*Project → Open Project…*) and press *Build*. Useful if the
  `.psarc` wasn't built or if you want to change something (tone, album art…).
- **Editor on Fire**: create a project with the `.ogg` and import the `.svl` (*File → Import → Sonic
  Visualiser*). Then import the `.gp5` (*File → Import → Guitar Pro*, track *PART REAL_BASS*, accepting
  the *time signatures*). Afterwards, replace the arrangement XML in DLC Builder with the one EOF saves.
- **Rebuild with auto-cdlc**: after editing the arrangement XMLs in the song's folder (or saving the EOF
  XML over `..._bass_RS2.xml`), rebuild the `.psarc` without analysing the audio again:

  ```
  process.bat --rebuild "output\Artist - Title"
  ```

  You can pass several folders or `.rs2dlc` files. It uses the same Wwise and `psarc` folder as normal
  processing. Dynamic difficulty is only generated for arrangements that have a single level; if your
  XML already has its own levels, they are kept.
