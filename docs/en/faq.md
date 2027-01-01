# FAQ

**English** | [Español](../es/preguntas-frecuentes.md)

Short answers to the usual questions. The details are in [Installation](installation.md) and
[Usage](usage.md).

## Getting started

### What does it do, in one paragraph?
You give it audio files (mp3, flac, wav, ogg, m4a…) and it gives you a bass CDLC for Rocksmith 2014 for
each one. For every song it separates the bass from the mix, finds the beats and bars, transcribes the
notes into a tab, builds the difficulty levels (DD), adds lyrics and album art when it finds them, picks a
bass tone and packs the `.psarc`. Everything runs on your PC.

### How do I process songs?
1. Put the songs in the **`input`** folder (or drag them onto `process.bat`).
2. Double-click **`process.bat`**.
3. Answer the questions (or just press Enter: the values in brackets are sensible defaults).
4. Wait. The `.psarc` files end up in the `psarc` folder, or in the one set in `psarc_folder`.

You can keep adding songs to `input`: the ones already processed are skipped.

### What will it ask me?
Once per batch: starting difficulty, simplified arrangement and whether to send anonymous results. Once
per album: bass tone and pick or fingers. Then a summary with the estimated time and "Start?". If nobody
answers within 60 seconds, it uses the defaults and starts on its own, so you can launch it and walk away.

### How long does it take?
About 3–4 minutes per song on a normal PC. A 100-song batch is a night's work.

### Where do I put the `.psarc` so the game sees it?
In Rocksmith's `dlc` folder. The easiest way is to set `psarc_folder` in `config.txt` to that
folder (the installer offers to do it: if it finds a single `dlc` folder, pressing Enter chooses it). The game also needs the **CDLC Enabler**: see
[Installation](installation.md#cdlc-enabler-lets-rocksmith-load-custom-songs).

### Can I use it in English?
Yes: `language = en` in `config.txt`. The installer asks the first time.

## Quality

### How good are the tabs?
It's an automatic transcription. Clean, simple basslines come out very playable; busy, syncopated or muddy
basslines will have mistakes. Each song gets a **reliability** level (high, medium, low) with the reasons,
and at the end of the batch you get a "Worth checking" list. The interface shows it as a traffic light you can
sort and filter by (key **f**), and with `reliability_mark = yes` the game's title says it too: `Title [?]`
(medium) or `Title [??]` (low), without changing the song's place in the list.

### How do I check a song without playing it?
In its folder inside `output`:
- **`_AB.mp3`**, with headphones: the real bass on the left, the tab played back on the right. If they
  don't match, the tab is wrong there.
- **`_clics.mp3`**: the song with a click on every beat, higher on beat 1. If the high click doesn't fall at
  the start of the bar, the bars are shifted.
- **`informe.txt`**: tuning, time signature, tone, lyrics, warnings, playability and the bars worth checking.

### It's too hard to play
- Lower `start_difficulty` (or answer lower when it asks): the song starts with fewer notes and Rocksmith
  adds them as you play well.
- Use the **simplified arrangement** (second bass arrangement in the game): one note per beat, half bar or
  bar, depending on `simple_arrangement`.
- If the notes don't match what you hear, it's a transcription problem: tell me which song and where
  (see "How do I report a problem?").

### Can I play along with the song without its bass?
Yes: set `no_bass_version = yes` and each song also comes as "Title (no bass)", with the bass taken out
of the mix. For songs already processed: **e** in the interface, or
`process.bat --regenerate "output\Artist - Title" --no-bass-version yes`.

### Rocksmith asks me to retune
The program detected a tuning other than E standard because it found low notes below E. Sometimes a few
wrong notes are enough to fool it. If the band plays in E standard, choose it yourself, in seconds: **e** (Retouch) >
**Tuning** in the interface, or `process.bat --regenerate "output\Artist - Title" --tuning E` (since 1.0.4). And tell me
the song, so the detection can get better.
If you have a 5-string bass, set `five_string = yes`: songs that go below E then come out in BEAD, which
you play on your four low strings without retuning.

### The game shows no tuning name, or doesn't group the songs by tuning
Songs made with 1.0.0 or earlier in a tuning other than E standard or Drop D show TUNING with nothing next to it
(the tuner still asks for the right notes). Regenerate them with no other option and they get the name:
`process.bat --regenerate "output\Artist - Title"`, or every song in `output` at once with
`process.bat --regenerate all`. Songs made from now on already have it.

### The lyrics are wrong, or missing
Use your own synced `.lrc` file (since 1.0.4): next to the song in `input`, with the same name, before processing it. For a
song already processed, put it in its folder in `output` and choose **e** (Retouch) > **Lyrics**. See *Lyrics* in the
usage guide.

### A band with "The" is under T
Songs made with 1.0.3 or earlier. Run `process.bat --regenerate all` once and the game sorts The Waterboys under W.

### A song says "no bass"
The separated bass was almost silent: interludes, intros, acoustic songs… It's not an error. Those songs
are skipped in later batches; to try again, use `--force`.

## Editing by hand

### Can I fix the tab myself?
Yes. Each song's folder has everything you need: `.gp5` (Guitar Pro / TuxGuitar / EOF), `.svl` (beat map
for EOF), the arrangement XMLs and a DLC Builder project (`.rs2dlc`). See
[Building or editing by hand](usage.md#building-or-editing-by-hand).

### How do I rebuild the `.psarc` after editing?
```
process.bat --rebuild "output\Artist - Title"
```
It packs the song again from its project and XMLs, without analysing the audio again. You can pass
several folders.

### Can I upload the songs to CustomsForge / Ignition?
Not as they come out of the program: they're automatic charts and don't meet the quality the community
expects. If you use them as a base and polish a chart by hand into a proper CDLC, that's a different
story: follow CustomsForge's rules.

## Problems

### No `.psarc` is created
Almost always Wwise. The final summary lists songs "without .psarc" with the reason; "Wwise isn't installed"
means none was found at all (the `.rs2dlc` project is still made). It needs Wwise 2019,
2021, 2022 or 2023: **2024 and later don't work**, and the Audiokinetic Launcher installs the newest one by
default. Also install 2023.1 from the Launcher (they can live side by side) and auto-cdlc will use that one.
If it's on another drive, put its folder in `wwise` in `config.txt`. Then `process.bat --rebuild` on its
own builds the .psarc of every song that was left without one, without analysing them again.

### Two versions of the same song (studio and live)

Rocksmith tells songs apart by artist and title. Since 0.5.2, if you process a song whose artist and title
are already in `output` but from a different mp3, the album is added to its title: *Song (Live at X)*.
Both show up in the game and neither file overwrites the other. The album comes from the mp3 tags, the
"Artist - Album - NN - Title" file name, or the folder the mp3 is in.

Songs processed with earlier versions could share an internal key, so the game only showed one of them.
At the start of each batch you get a list of those; regenerate one of each pair (key **e** in
`auto-cdlc.bat`, or `process.bat --regenerate "output\<folder>"`) and copy its new `.psarc`.

### The update failed
Usually a network hiccup: run `process.bat` again. Your installation is untouched until an update
completes.

### "Couldn't send the results"
The server couldn't be reached. In Spain this happens on football match days, when some Cloudflare IPs are
blocked. Nothing is lost: the results are saved in `pending_uploads` and sent in the next batch.

### The antivirus complains
It's usually the CDLC Enabler (`D3DX9_42.dll`) or `cdlc-pack.exe`, an unsigned program. Add an exception
for those folders.

### How do I report a problem?
Open an issue on [GitHub](https://github.com/fesaje/auto-cdlc/issues) and attach the batch log,
`output\log_YYYY-MM-DD_HH-MM.txt`. Say which song and, if it's about the tab, roughly where
(minute:second).

## Other

### What is sent if I say yes to sending results?
The diagnostics, the report and the generated bass tab of each song (and its guitar tab, if it has a guitar
accompaniment), plus your 1-to-5 rating if you gave one. Never the audio, never the lyrics and
never your user name or folders. It's anonymous and optional: `send_results = no` turns it off for
good.

### Guitar?
Only as an experimental **guitar accompaniment**: with `guitar_accompaniment = yes` each song's `.psarc` also gets a
rhythm guitar part on the Rhythm path, with the chords madmom hears in the mix and one strum per beat. It is not a
transcription of the song's guitar: on the bench it gets the chord's root right on 82 % of the beats but the kind
(major, minor, power chord) only on 42 %, and riffs come out as chords: it is fine on songs of strummed open chords
and fails on songs built on riffs and power chords. In the game its tone is called "Accompaniment (experimental)". Transcribing the real guitar (riffs, solos,
power chords) is much harder than a bass line and waits for an open model that passes the bench. See *Guitar
accompaniment* in the usage guide; guitarists' opinions are welcome (rate its guitar from 1 to 5 with key **p** in
Songs). Since roadmap G4 there is also an experimental **MuScriptor guitar** (`guitar_accompaniment = muscriptor`): a
model transcribes the guitar's chords and single notes; better than the accompaniment on the bench, but about 15
minutes more per song on the CPU, and its weights are for non-commercial use (see *MuScriptor guitar* in the usage
guide). It works best on songs with a single guitar: with several at once they get mixed in one arrangement, and it
doesn't write bends or other techniques.

### Mac or Linux?
No, Windows only for now: Rocksmith 2014, Wwise and the packaging tool are set up for Windows.
