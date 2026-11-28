# Installation

**English** | [Español](../es/instalacion.md)

You only do this once. It takes about 15 minutes, mostly downloads.

## Requirements

- **Windows 10 or 11, 64-bit**, with about 3 GB of free space. Also on **Linux** and **macOS (beta)**:
  see [Linux](#linux) and [macOS](#macos-beta) below.
- **Rocksmith 2014 Remastered** (PC, Steam) and a Rocksmith cable for your bass.
- An internet connection during installation. After that it is only needed for album art, official
  tones and lyrics.

You don't need to install Python, ffmpeg or .NET: the installer takes care of everything.

## 1. What the game and the builder need

### CDLC Enabler (lets Rocksmith load custom songs)

Without it the game ignores any `.psarc` that isn't official.

1. Download it from CustomsForge: <https://ignition4.customsforge.com/tools/cdlcenabler>
2. Run the installer as administrator and click the option to unlock CDLC.

It places a `D3DX9_42.dll` file in the Rocksmith folder. If your antivirus deletes it, add an exception
for that folder.

### Wwise (converts audio to Rocksmith's format)

It's the same one DLC Builder uses.

1. Download the installer from <https://ignition4.customsforge.com/tools/wwise>
2. Install version 2019, 2021, 2022 or 2023 with the default options.

auto-cdlc looks for it in `Program Files\Audiokinetic` and in the `WWISEROOT` variable (the Wwise installer
sets it). If it still isn't found, put the Wwise folder or the path to `WwiseConsole.exe` in
`config.txt` (key `wwise`).

## 2. auto-cdlc

1. Download **`auto-cdlc-<version>-windows.zip`** from the
   [latest release](https://github.com/fesaje/auto-cdlc/releases/latest).
2. Unzip it into one of your own folders, for example `Documents\auto-cdlc`. Better not under
   `Program Files`, because the program writes into its own folder.
3. Double-click **`install.bat`**. It first asks for the language (Spanish or English) and then does four
   things:
   1. installs `uv`, a Python manager that doesn't touch your system's Python;
   2. sets up Python 3.13 and the libraries (about 1 GB the first time);
   3. checks that `cdlc-pack`, the `.psarc` builder, is there, and downloads it if missing;
   4. checks for Wwise. If it finds Rocksmith's `dlc` folder in Steam, it offers to save the `.psarc`
      files straight there.

> If you clone the repository with git instead of downloading the zip, `install.bat` downloads
> `cdlc-pack` from the latest release.

> **Coming from 0.4 or earlier?** Just run `process.bat` (or the old `procesar.bat`) and accept the update.
> On the first run your folders and settings are converted to the new English names automatically.

## 3. First test

1. Copy an mp3 into the `input` folder.
2. Double-click **`process.bat`**, answer the questions (Enter keeps the default) and wait.
3. The first song takes longer because it downloads:
   - the bass separation model (about 30 MB);
   - the Beat This! beat model (about 80 MB);
   - the database of official tones (about 8 MB).
4. When it's done, the `.psarc` is in the `psarc` folder, or in Rocksmith's `dlc` folder if you set that
   up. Open Rocksmith and look for the song in *Learn a Song*.

## Linux

auto-cdlc runs on 64-bit Linux (x86_64), for Rocksmith 2014 played through Steam with Proton.

1. **Rocksmith and the CDLC Enabler.** Download the CDLC Enabler from CustomsForge
   (<https://ignition4.customsforge.com/tools/cdlcenabler>), copy its `D3DX9_42.dll` into the game folder
   (Steam → Rocksmith 2014 → Manage → Browse local files) and set these launch options in Steam
   (Properties → General): `WINEDLLOVERRIDES="D3DX9_42=n,b" %command%`
2. **Wine and Wwise.** On Linux, Wwise runs through Wine, like in DLC Builder. Install Wine with your package
   manager (for example `sudo apt install wine`) and then the **Windows** version of Wwise 2019, 2021, 2022
   or 2023 inside Wine's default prefix (`~/.wine`), running its installer with `wine`. With another prefix,
   set `WINEPREFIX` or put the path to `WwiseConsole.exe` in `config.txt` (key `wwise`).
3. **auto-cdlc.** Download `auto-cdlc-…-linux.zip` from the
   [latest release](https://github.com/fesaje/auto-cdlc/releases/latest), unzip it and, in a terminal in that
   folder, run `./install.sh`. It finds your Steam libraries (native, Flatpak or Snap) and asks where the
   songs should go.
4. Put your mp3s in `input` and run `./auto-cdlc.sh` (the interface) or `./process.sh`.

It needs about **8 GB** of free space: PyTorch for Linux brings NVIDIA's libraries even if you don't use
them (about 4 GB).

## macOS (beta)

The Mac version is new and has been tested less: if something fails, say yes to the anonymous installation
report and open an [issue](https://github.com/fesaje/auto-cdlc/issues).

- It needs a Mac with **Apple Silicon** (M1 or later) and **macOS 14** or later. Intel Macs aren't
  supported: the libraries it uses (PyTorch) no longer exist for them.
- **Rocksmith 2014 Remastered for Mac** (Steam) with CustomsForge's CDLC patch for Mac.
- **Wwise** 2019, 2021, 2022 or 2023 for Mac, installed with the Audiokinetic Launcher: it must end up in
  `/Applications/Audiokinetic`.
- Download `auto-cdlc-…-mac.zip` from the [latest release](https://github.com/fesaje/auto-cdlc/releases/latest),
  unzip it and open **`install.command`**. The first time macOS may block it because it isn't signed:
  right-click it → Open → Open. After that, use **`auto-cdlc.command`** or **`process.command`**.
- It builds Mac `.psarc` files (`_m.psarc`) and offers the game's `dlc` folder in your Steam library.

## Common problems

| Symptom | Fix |
|---|---|
| `install.bat` fails installing uv | Install it manually from <https://docs.astral.sh/uv/> and run `install.bat` again. |
| "uv not found" when processing | Close the window and open `process.bat` again. If it persists, run `install.bat` again. |
| The report says "sin psarc … Wwise" | Wwise wasn't found: install it or put its path in `config.txt`. Meanwhile you can build by hand with DLC Builder (see [usage](usage.md#building-or-editing-by-hand)). |
| The song doesn't show up in the game | Check that the `.psarc` is in Rocksmith's `dlc` folder and that the CDLC Enabler is installed. |
| The antivirus complains | It's usually about the CDLC Enabler or `cdlc-pack.exe` (an unsigned executable). Add an exception for those folders. |

If none of this helps, open an [issue](https://github.com/fesaje/auto-cdlc/issues) with a screenshot of
the window.
