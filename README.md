<div align="center">

# 🎸 auto-cdlc

**Automatic Rocksmith 2014 CDLC creator: turn your mp3s into playable bass custom songs (`.psarc`), on your own PC, for free.**

[![Latest release](https://img.shields.io/github/v/release/fesaje/auto-cdlc?label=release&color=2ea44f)](https://github.com/fesaje/auto-cdlc/releases/latest)
[![Downloads](https://img.shields.io/github/downloads/fesaje/auto-cdlc/total?color=blue)](https://github.com/fesaje/auto-cdlc/releases)
[![Windows · Linux · macOS (beta)](https://img.shields.io/badge/Windows%20%C2%B7%20Linux%20%C2%B7%20macOS%20(beta)-0078D6)](docs/en/installation.md)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-lightgrey)](LICENSE)

**English** · [Español](README.es.md)

[**⬇ Download the latest version**](https://github.com/fesaje/auto-cdlc/releases/latest) ·
[Installation](docs/en/installation.md) · [FAQ](docs/en/faq.md) · [Changelog](CHANGELOG.md)

https://github.com/user-attachments/assets/0573e3b3-61a2-43c2-81b5-324dd98d6650

<img src="docs/img/songs-en.png" alt="auto-cdlc interface: the processed songs, by artist and album, with the report of the selected one" width="900">

</div>

Make your own **Rocksmith CDLC** from the songs you already have: put your mp3s in a folder, run it and get
`.psarc` custom songs ready to play bass in Rocksmith 2014 Remastered, with tab, dynamic difficulty, tone,
lyrics and album art.
Everything runs locally with open-source models: no accounts, no per-song fees, and your music is never
uploaded anywhere.

## ✨ What you get

|  |  |
|---|---|
| 🎼 **Bass tab** with **dynamic difficulty**, up to 10 levels per phrase, like official songs | 🐢 A **simplified arrangement** ("Alt. Bass") to warm up: one note per bar, half bar, beat or eighth |
| 🎛️ The **amp tone**: the official one when the artist has DLC, or the one you choose per album | 🎤 **On-screen lyrics**, **album art**, album and year, when they can be found |
| 🎚️ The **tuning** (E, Eb, Drop D, D… down to BEAD, also for 5-string basses) and a **fingering** that keeps your hand still | 📦 A ready **`.psarc`**, built without opening DLC Builder, straight into Rocksmith's `dlc` folder |
| ✏️ A **tab viewer** that plays along with the song: **fix** wrong notes and bars and **name the sections** in seconds | 🗺️ A **bar-by-bar map** of where the tab may be wrong, and how demanding each phrase is |
| 🖥️ A **text interface** to browse your songs, launch batches, change settings and **retouch** tone, pick, scroll speed or difficulty without analysing again | 🔇 An optional **no-bass version** of each song, to play the bass line with the band |
| ✅ A **reliability traffic light** for every song (sort and filter by it, optionally tagged in the game's title), and the ones worth checking listed apart | 🔄 **Self-updating**, in English and Spanish |
| 🎸 An optional, experimental **guitar accompaniment** (chords of the mix, Rhythm path) in the same `.psarc`, so a guitarist can play along — not a transcription of the song's guitar; or, slower, the guitar transcribed by MuScriptor (`guitar_accompaniment = muscriptor`) | |

## 🚀 Quick start

1. **Install Wwise** (2019 to 2023: it converts the audio) and the **CDLC Enabler** (lets the game load
   custom songs). [Step by step](docs/en/installation.md).
2. **Download** `auto-cdlc-…-windows.zip` from the [latest release](https://github.com/fesaje/auto-cdlc/releases/latest),
   unzip it and run **`install.bat`** (on Linux: the `-linux.zip` and `./install.sh`; on Mac, beta: the
   `-mac.zip` and `install.command`, see [Linux and macOS](docs/en/installation.md#linux)). It finds your Rocksmith installs and asks where the songs should go.
3. **Put your mp3s** in `input` and run **`auto-cdlc.bat`** (the interface) or **`process.bat`** (straight
   away, asking a few questions). Besides `.mp3` it takes `.flac`, `.wav`, `.ogg`, `.opus`, `.m4a`, `.aac` and
   `.wma`.

## 🔁 From mp3 to playing

1. **Process a batch.** Tick your songs in the **Batch** tab and press Start. It groups them by artist and
   album, asks only what it needs and then runs unattended, overnight if you like: about **3–4 minutes per
   song** on a regular PC, no graphics card needed.

   <div align="center">
   <img src="docs/img/batch-en.png" alt="The Batch screen: songs grouped by artist and album with tick boxes, batch options and a summary" width="900">
   </div>

2. **See what's worth checking.** In the **Songs** tab each song has a reliability traffic light (`■■■` high,
   `■■□` medium, `■□□` low; sort by it, or press **f** to show only the ones to check) and a map of its bars:
   green is fine, yellow or red deserves a look (the screenshot at the top). If you like, the game's title says
   it too: `Song [?]` or `Song [??]`.
3. **Listen and fix it in the viewer.** Press **v** on a song to see its tab bar by bar. **Space** plays the
   song from any bar with the tab's bass on top while the cursor follows along. A note an octave off, on the
   wrong string or that shouldn't be there, a bar a sixteenth early or late: one key each. Name the sections
   (verse, chorus…) so Riff Repeater makes sense, and press **m** on the bars you can't fix.

   <div align="center">
   <img src="docs/img/viewer-en.png" alt="The tab viewer: the bass tab bar by bar with named sections, a corrected note, a bar marked wrong and the bar that's playing" width="900">
   </div>

4. **Press g and play.** The `.psarc` is rebuilt in seconds with your corrections, without analysing the
   audio again, and it goes straight to Rocksmith's `dlc` folder.

## ⚙️ How it works

```mermaid
flowchart LR
    A[mp3] --> B[Bass separation<br/>MDX / Demucs]
    A --> C[Beat, downbeat<br/>and bars<br/>madmom + Beat This!]
    B --> D[Notes<br/>pYIN + CREPE]
    C --> E[Quantising to<br/>the beat grid]
    D --> E
    E --> F[Tuning, fingering<br/>and difficulty levels]
    F --> G[.psarc<br/>cdlc-pack]
    A -.-> H[Lyrics, album art,<br/>official tone]
    H -.-> G
    G --> V[Tab viewer<br/>listen and fix]
    V -- corrections --> F
```

The details, for the curious and for contributors, are in [How it works](docs/en/how-it-works.md).

## 🛠️ Going further by hand

For what the viewer doesn't do, each song's folder in `output` has everything used to build it: `_AB.mp3`
(with headphones, the real bass on the left and the tab on the right), `_clics.mp3` (a click on every beat,
higher on beat 1), a `.gp5`, a `.svl`, the arrangement XMLs and a DLC Builder project. Open them in Guitar
Pro, TuxGuitar, Editor on Fire or DLC Builder, then rebuild the `.psarc` without analysing again:
`process.bat --rebuild "output\Artist - Title"`. It's a good **starting point for charting a song by hand**:
the beat map and the notes are already there.

## 📚 Documentation

| | |
|---|---|
| **[Installation](docs/en/installation.md)** | Requirements, Wwise, CDLC Enabler, installer and first test |
| **[FAQ](docs/en/faq.md)** | Using it, checking a song, editing and rebuilding, common problems |
| **[Usage](docs/en/usage.md)** | The interface, the batch questions, the output, every option in `config.txt` |
| **[How it works](docs/en/how-it-works.md)** | The pipeline in detail |
| **[Changelog](CHANGELOG.md)** · **[Third-party software](THIRD_PARTY.md)** | |

## ⚠️ Limitations

- **Windows** 10/11, **Linux** (x86_64, Rocksmith through Proton) and **macOS** in beta (Apple Silicon).
  **4-string bass** only.
- **How good is it?** Every change is measured against the official bass arrangements of 67 songs from the
  game's own disc (20 to tune, 47 kept apart to check): about **6 in 10 notes** come out exactly like the
  official chart (same onset and pitch), about **7 in 10** on the same string and fret, and **8 in 10** bar lines
  in the right place. Only what wins there gets turned on.
- It's an **automatic transcription**: clear basslines come out very playable; busy, syncopated or muddy
  ones will have extra, missing or misplaced notes, most of them quick to fix in the viewer. Swing and
  compound meters (6/8, 12/8) aren't handled well yet.
- Techniques aren't detected: slides, hammer-ons, slap and harmonics come out as plain notes.

## 💡 Why

I play bass with Rocksmith and kept finding very few songs in Spanish on the usual CDLC sites, so I built
a tool to chart the songs nobody else has charted. It's meant for **personal practice**.

## 🤝 Helping improve it

When you process a batch, you can send an **anonymous report** for each song: the diagnostics and the
generated tab, never the audio, the lyrics or your folders. It's optional (`send_results = no` turns it
off) and it's how the transcription gets better. The most useful thing you can send: the bars you **mark
as wrong** in the viewer, along with your corrections (also anonymous, sent when you apply them), and a
**rating from 1 to 5** after playing a song (key **p**). **Guitarists**: try the experimental guitar
accompaniment and rate it, I don't play guitar and can't judge it by ear.

Found a bug or a song that comes out badly? Open an [issue](https://github.com/fesaje/auto-cdlc/issues) and
attach the **batch log** (`output\log_….txt`). English or Spanish, both welcome.

## 🙏 Built on

[Rocksmith2014.NET / DLC Builder](https://github.com/iminashi/Rocksmith2014.NET) ·
[audio-separator](https://github.com/nomadkaraoke/python-audio-separator) ·
[Demucs](https://github.com/facebookresearch/demucs) ·
[madmom](https://github.com/CPJKU/madmom) ·
[Beat This!](https://github.com/CPJKU/beat_this) ·
[librosa](https://github.com/librosa/librosa) ·
[torchcrepe](https://github.com/maxrmorrison/torchcrepe) ·
[LRCLIB](https://lrclib.net) ·
[Textual](https://github.com/Textualize/textual). Full list and licences in [THIRD_PARTY.md](THIRD_PARTY.md).

<sub>Searching for: Rocksmith 2014 CDLC creator · make your own CDLC · custom songs from mp3 · automatic bass
tab · psarc · Rocksmith bass tabs · free alternative to paid CDLC generators.</sub>

## ⚖️ Legal notice and licence

auto-cdlc doesn't include or download any music. It's meant for making CDLC **for personal use** from songs
you already own. Don't upload the generated charts as they are to CDLC sites, and don't share CDLC of
copyrighted songs without permission, especially songs that exist as official DLC.

Rocksmith is a trademark of Ubisoft. This project isn't affiliated with Ubisoft or CustomsForge.

Code under the [MIT](LICENSE) licence. madmom's models are licensed CC BY-NC-SA, so the program as a whole
may only be used **non-commercially**. Third-party software keeps its own licences.
