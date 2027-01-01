"""Evaluation bench (roadmap B1): one number per song, and a total, for a version of auto-cdlc.

The references are the bass arrangements of the songs that come with Rocksmith 2014 (made by Ubisoft's
transcribers, with techniques, and in sync with their own audio): 'prepare' takes them, with their audio,
out of the game's songs.psarc. A tab corrected by hand (.gp5) can be a reference too. References and audio
stay out of the public repository (desarrollo/banco/datos/ is in .gitignore); this script is what goes in.

  uv run python desarrollo/banco/banco.py prepare [--psarc songs.psarc] [--all]   # references + audio from the game
  uv run python desarrollo/banco/banco.py run [--label 0.7.0]                     # process the audio and score it
  uv run python desarrollo/banco/banco.py reference "output/Artist - Title" corrected.gp5 [--no-bars]
  uv run python desarrollo/banco/banco.py synthetic BENCH_FOLDER          # references from sintetico.py
  uv run python desarrollo/banco/banco.py evaluate output [--label 0.7.0]
  uv run python desarrollo/banco/banco.py compare results/0.7.0.json results/0.7.1.json
  uv run python desarrollo/banco/banco.py idmt IDMT_FOLDER [--notes]      # fingering (and notes) on IDMT-SMT-Bass-Single-Track
  uv run python desarrollo/banco/banco.py techniques [OUTPUT]             # B2 thresholds on a run made with techniques
  uv run python desarrollo/banco/banco.py sections [OUTPUT]               # A12 sections on any run (lyrics from LRCLIB)
  uv run python desarrollo/banco/banco.py dd [OUTPUT]                     # B11b difficulty levels against the official ones
  uv run python desarrollo/banco/banco.py mutes [OUTPUT]                  # B3 dead notes against the official ones
  uv run python desarrollo/banco/banco.py durations [OUTPUT]              # B14 note ends against the official ones
  uv run python desarrollo/banco/banco.py same RUN_A RUN_B                # A2: two runs of the same songs (stems, notes)
  uv run python desarrollo/banco/banco.py basicpitch [RUN]                 # B5: rule 5's diagnostic of Basic Pitch

Banco 2 (A3): prepare takes out the development set (the 20) and the validation set (the other songs with bass of
songs.psarc); run, evaluate and the commands that try variants take --set dev|validation|both. The validation set is shown
as totals only (committee rule 6) unless --show-validation.

Metrics per song (see README.md):
  notes_f     F-measure of notes: onset within 50 ms and the same pitch (MIDI)
  onsets_f    the same ignoring pitch
  string_fret share of the matched notes on the same string and fret (when the reference has them)
  techniques  precision of the technique marks (slides, hammer-ons...); 1.0 while nothing is marked:
              a missing technique costs nothing, a wrong one does (roadmap rule 4)
  slide_p/_r, legato_p/_r, bend_p/_r  their own columns (roadmap B2, not in the score): precision (of all
              our marks of that kind, how many fall on an official note with it) and coverage (of the official
              notes with it, how many we mark). The totals add up the counts of every song (the 0.8 -> 0.9 gate
              asks for slide precision >= 90 %)
  bars_f      F-measure of bar starts within 70 ms (unless the reference was made with --no-bars)
  sec_f1, sec_f2  their own columns (roadmap A12, not in the score): F-measure of the section boundaries within 1
              and 2 bars (the first section of each side left out: it always starts the song)
  sec_names   share of the official bars whose section has the same name as ours (verse = modverse...)
  chorus_p/_r bars we call chorus that are a chorus in the official chart, and official chorus bars we find
  preview_chorus  the preview (2.5 s in, after its fade-in) is inside an official chorus
  dead_p/_r   their own columns (roadmap B3, not in the score): dead notes (fret-hand mutes, the official notes with
              mute) matched by onset within 50 ms, pitch left aside: precision (of our dead notes in the stretch the
              reference covers, how many fall on an official dead note) and coverage (of the official ones, how many we
              mark). Also dead_ref, palm_ref (official palm mutes, only counted), dead_on_palm and dead_on_note (our
              dead notes that fall on an official palm mute or on an official plucked note: wrong either way).
              A dead note against an official dead note at the same time counts as the same note in notes_f, whatever
              its fret, and is left out of string_fret (a mute has no pitch to compare)
  dur_*       their own columns (roadmap B14, not in the score): the end of our notes (onset + sustain) against the
              official one in the complete arrangement, on the notes matched by onset and pitch: |error| median and
              90th percentile in ms and in beats, and the signed median (+ = ours too long), for the official long
              notes (with sustain) and short ones; dur_extra / dur_missing: notes with a sustain the official one
              doesn't have, and the other way round (du.L and du+ in the table). Read from datos/extracted
  dd          its own column (roadmap B11b, not in the score): the official chart's difficulty levels against ours
              at 25, 50 and 75 % of each phrase's hardest level: notes kept, density and hand moves (see medir_dd)
  score       100 x weighted mean: notes 0.55, string/fret 0.2, bars 0.2, techniques 0.05 (weights of the
              missing parts are spread over the rest)
"""
import argparse
import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import time
import sys
import unicodedata
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
DATOS = Path(os.environ.get("AUTO_CDLC_BANCO") or AQUI / "datos")
# Sets (Banco 2, roadmap A3, 12-12-2026). "dev": the 20 development songs (datos/references, datos/audio), the ones every
# decision is made on. "validation": the other songs with bass of the game's songs.psarc (datos/validation/references and
# datos/validation/audio), only to confirm a decision (committee rule 6): the commands that try variants print its totals,
# never its songs one by one (unless --show-validation), and its result files keep only the totals.
CONJUNTOS = ("dev", "validation")
CONJUNTO = "dev"            # the set being read now
VER_VALIDACION = False      # --show-validation
ESCRITOS = []               # result files written while reading the validation set (stripped of their songs afterwards)
TOL_NOTA = 0.05
TOL_COMPAS = 0.07
PESOS = {"notes_f": 0.55, "string_fret": 0.2, "bars_f": 0.2, "techniques": 0.05}
ESTANDAR = [28, 33, 38, 43]          # E1 A1 D2 G2: Rocksmith tuning offsets are relative to these
# technique codes, from the Rocksmith XML note attributes and from Guitar Pro note effects
TECNICAS_XML = {"slideTo": "slide", "slideUnpitchTo": "slide", "hammerOn": "legato", "pullOff": "legato",
                "hopo": "legato", "bend": "bend", "vibrato": "vibrato", "mute": "dead", "palmMute": "palm_mute",
                "harmonic": "harmonic", "harmonicPinch": "harmonic", "tap": "tap", "slap": "slap", "pluck": "pop"}


# The bench songs: 20 from the Rocksmith 2014 disc (every copy of the game has them), chosen so that between
# them they cover easy and busy lines, repeated notes, gallops, 6/8 and shuffle, syncopation, slow tempo,
# lowered tunings, odd bars, old recordings, fingers and pick.
CANCIONES = [
    ("The Police", "Every Breath You Take"),        # steady repeated eighths: the easy case
    ("The Rolling Stones", "Paint It, Black"),       # fast, repeated notes
    ("Foo Fighters", "Everlong"),                    # fast picked eighths
    ("Iron Maiden", "The Trooper"),                  # gallop: density
    ("Rush", "The Spirit Of Radio"),                 # busy line, section changes
    ("Queen", "We Are The Champions"),               # 6/8: ternary grid
    ("Joe Satriani", "Satch Boogie"),                # shuffle
    ("Aerosmith", "Walk This Way"),                  # syncopated funk
    ("System Of A Down", "Hypnotize"),               # low tuning
    ("Bob Dylan", "Knockin' On Heaven's Door"),      # slow and sparse
    ("R.E.M.", "Losing My Religion"),                # melodic line, position changes
    ("The Kinks", "You Really Got Me"),              # 1960s recording
    ("Muse", "Knights Of Cydonia"),                  # gallop with overdrive
    ("Weezer", "Say It Ain't So"),                   # tuned down
    ("Pantera", "Cemetery Gates"),                   # tuned down, clean and heavy parts, tempo changes
    ("Oasis", "Don't Look Back In Anger"),           # simple roots
    ("Radiohead", "Paranoid Android"),               # odd bars, changes of feel
    ("Nirvana", "Heart Shaped Box"),                 # slow and heavy
    ("Ramones", "Blitzkrieg Bop"),                   # fast punk eighths
    ("Alice In Chains", "Stone"),                    # low, sludgy riff
]


def raiz_conjunto(conjunto=None):
    return DATOS if (conjunto or CONJUNTO) == "dev" else DATOS / "validation"


def dir_refs(conjunto=None):
    """The references of a set (default: the one being read)."""
    return raiz_conjunto(conjunto) / "references"


def dir_audio(conjunto=None):
    return raiz_conjunto(conjunto) / "audio"


def ruta_resultado(nombre):
    """datos/results/<nombre>.json; while reading the validation set, <nombre>-validation.json (and it is remembered, to
    strip its songs afterwards)."""
    destino = DATOS / "results" / (f"{nombre}.json" if CONJUNTO == "dev" else f"{nombre}-validation.json")
    if CONJUNTO != "dev":
        ESCRITOS.append(destino)
    return destino


def sin_canciones(x):
    """A result without anything song by song (rule 6): lists of rows with a 'song' and keys that hold songs are dropped."""
    if isinstance(x, dict):
        return {k: sin_canciones(v) for k, v in x.items()
                if not ((k == "songs" or k.endswith("_songs") or k in ("per_song", "gate_songs"))
                        and isinstance(v, (list, dict)))     # a count of songs ("songs": 47) stays
                and not (isinstance(v, list) and v and all(isinstance(e, dict) and "song" in e for e in v))}
    if isinstance(x, list):
        return [sin_canciones(e) for e in x]
    return x


def nombres_validacion():
    """How the validation songs can show up in a printed line: their names (and file names), cut as the tables cut them."""
    nombres = set()
    for r in dir_refs("validation").glob("*.json") if dir_refs("validation").is_dir() else []:
        try:
            n = json.loads(r.read_text(encoding="utf-8")).get("song") or r.stem
        except Exception:
            n = r.stem
        for x in (n, nombre_archivo(n), r.stem):
            nombres.add(x[:30])
    return [n for n in nombres if len(n) >= 6]


class SoloTotales:
    """stdout while a command reads the validation set: lines naming a validation song are left out (rule 6)."""
    def __init__(self, destino, nombres):
        self.destino, self.nombres, self.resto, self.quitadas = destino, nombres, "", 0

    def write(self, texto):
        self.resto += texto
        *lineas, self.resto = self.resto.split("\n")
        for l in lineas:
            if any(n in l for n in self.nombres):
                self.quitadas += 1
            else:
                self.destino.write(l + "\n")
        return len(texto)

    def flush(self):
        self.destino.flush()


def por_conjuntos(cmd):
    """A bench command for --set dev / validation / both: the development set as always, then the validation set with only
    its totals on screen and in the result files (rule 6), unless --show-validation."""
    def envuelto(a):
        global CONJUNTO, VER_VALIDACION
        conjuntos = {"dev": ["dev"], "validation": ["validation"], "both": ["dev", "validation"]}[getattr(a, "set", "dev")]
        VER_VALIDACION = bool(getattr(a, "show_validation", False))
        for k, conjunto in enumerate(conjuntos):
            CONJUNTO = conjunto
            if conjunto == "dev":
                cmd(argparse.Namespace(**vars(a)))
                continue
            if not any(dir_refs("validation").glob("*.json")) if dir_refs("validation").is_dir() else True:
                print("\nNo validation set yet (datos/validation): run preparar.bat (banco.py prepare) first.")
                continue
            print("\n" + "=" * 100 + "\nVALIDATION SET (Banco 2): " + ("every line" if VER_VALIDACION else
                  "totals only; the songs one by one only with --show-validation (committee rule 6: the validation set "
                  "confirms decisions, it is never looked at to choose thresholds or variants)") + "\n" + "=" * 100)
            ESCRITOS.clear()
            salida = sys.stdout
            if not VER_VALIDACION:
                sys.stdout = SoloTotales(salida, nombres_validacion())
            try:
                cmd(argparse.Namespace(**vars(a)))
            except SystemExit as ex:
                if ex.code not in (None, 0):
                    print(f"(validation set: {ex.code})")
            finally:
                if not VER_VALIDACION:
                    quitadas = sys.stdout.quitadas
                    sys.stdout = salida
                    print(f"({quitadas} lines about single validation songs left out)")
                CONJUNTO = "dev"
            if not VER_VALIDACION:
                for f in ESCRITOS:
                    if f.exists():
                        f.write_text(json.dumps(sin_canciones(json.loads(f.read_text(encoding="utf-8"))),
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    envuelto.__doc__ = cmd.__doc__
    return envuelto


def auto_cdlc():
    """The program next to this folder, in the language of its config.txt."""
    sys.argv, guardados = ["auto_cdlc.py"], sys.argv
    sys.path.insert(0, str(RAIZ))
    import auto_cdlc as c
    sys.argv = guardados
    c.IDIOMA = "en" if c.leer_configuracion().get("language", "es").strip().lower()[:2] == "en" else "es"
    return c


def normal(texto):
    """Lowercase ASCII letters and digits only, without a leading 'the': for matching song names."""
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"[^a-z0-9]+", " ", t).strip()
    return re.sub(r"^the ", "", t).replace(" ", "")


# ---------------------------------------------------------------- reading auto-cdlc output
def carpeta_cancion(carpeta):
    """(main .rs2dlc project, its bass XML, diagnostics) of a song folder in output."""
    carpeta = Path(carpeta)
    proyectos = sorted(p for p in carpeta.glob("*.rs2dlc") if not p.stem.endswith("_nobass"))
    if not proyectos:
        raise SystemExit(f"{carpeta}: no .rs2dlc project (is it a song folder in output?)")
    pr = json.loads(proyectos[0].read_text(encoding="utf-8"))
    bajo = next(a["Fields"][0]["XML"] for a in pr["Arrangements"]
                if a["Case"] == "Instrumental" and a["Fields"][0].get("Priority", 0) == 0)
    diag = {}
    if (carpeta / "diagnostico.json").exists():
        diag = json.loads((carpeta / "diagnostico.json").read_text(encoding="utf-8"))
    return proyectos[0], carpeta / bajo, diag


def silencio_inicial(carpeta, diag):
    """Seconds of silence auto-cdlc put before the song (times in its files minus this = song time)."""
    an = Path(carpeta) / "analisis.json"
    if an.exists():
        datos = json.loads(an.read_text(encoding="utf-8"))
        if datos.get("pad") is not None:
            return float(datos["pad"])
    pad = (diag.get("resultado") or {}).get("silencio_inicial_s")
    if pad is None:
        raise SystemExit(f"{carpeta}: no diagnostico.json with the lead-in silence (silencio_inicial_s)")
    return float(pad)


def _hijos(elemento, etiqueta):
    """The children of a child element (an empty list when there is no such element)."""
    e = elemento.find(etiqueta)
    return list(e) if e is not None else []


def _tecnicas(attrs):
    return sorted({c for a, c in TECNICAS_XML.items() if attrs.get(a) not in (None, "", "0", "-1")})


def _destino_slide(attrs):
    """The fret a slide goes to (pitched slides only), or None."""
    v = attrs.get("slideTo")
    return int(v) if v not in (None, "", "-1") else None


def leer_xml(ruta, pad):
    """The complete arrangement and the bar starts of a Rocksmith bass XML, in song time. The complete
    arrangement is, for each phrase, the notes of its hardest level (what the game plays at 100 %); chords
    (double stops) count as one note per string. Notes: dicts with t, midi, string (0 = lowest), fret and
    techniques. Also returns every beat (for placing a .gp5 in time)."""
    raiz = ET.parse(ruta).getroot()
    tun = raiz.find("tuning")
    offsets = [int(tun.get(f"string{i}", 0)) for i in range(4)] if tun is not None else [0, 0, 0, 0]
    abiertas = [b + o for b, o in zip(ESTANDAR, offsets)]
    plantillas = [[int(c.get(f"fret{i}", -1)) for i in range(4)] for c in _hijos(raiz, "chordTemplates")]
    niveles = {int(lv.get("difficulty", k)): lv for k, lv in enumerate(_hijos(raiz, "levels"))}

    sus = lambda attrs: float(attrs.get("sustain") or 0.0)

    def notas_de(nivel):
        out = []
        for n in _hijos(nivel, "notes"):
            out.append((float(n.get("time")), int(n.get("string")), int(n.get("fret")), _tecnicas(n.attrib),
                        _destino_slide(n.attrib), sus(n.attrib)))
        for ch in _hijos(nivel, "chords"):
            t = float(ch.get("time"))
            hijas = ch.findall("chordNote")
            if hijas:
                out += [(t, int(c.get("string")), int(c.get("fret")), _tecnicas(c.attrib), _destino_slide(c.attrib),
                         sus(c.attrib)) for c in hijas]
            else:
                frets = plantillas[int(ch.get("chordId"))] if int(ch.get("chordId", -1)) < len(plantillas) else []
                out += [(t, s, f, [], None, 0.0) for s, f in enumerate(frets) if f >= 0]
        return out

    frases = [int(f.get("maxDifficulty", 0)) for f in _hijos(raiz, "phrases")]
    iters = [(float(i.get("time")), int(i.get("phraseId"))) for i in _hijos(raiz, "phraseIterations")]
    crudas = []
    if iters and frases and niveles:
        limites = [t for t, _ in iters[1:]] + [float("inf")]
        cache = {}
        for (t0, pid), t1 in zip(iters, limites):
            d = max((k for k in niveles if k <= frases[pid]), default=min(niveles))
            if d not in cache:
                cache[d] = notas_de(niveles[d])
            crudas += [n for n in cache[d] if t0 - 1e-4 <= n[0] < t1 - 1e-4]
    elif niveles:
        crudas = max((notas_de(lv) for lv in niveles.values()), key=len)
    # slide_to: the pitch the slide arrives at (as MIDI, like midi); sus: the note's sustain in seconds (B14)
    notas = [{"t": round(t - pad, 4), "midi": abiertas[s] + f, "string": s, "fret": f, "techniques": tec,
              "sus": round(su, 4), **({"slide_to": abiertas[s] + d} if d is not None else {})}
             for t, s, f, tec, d, su in crudas if 0 <= s < 4]
    ebeats = _hijos(raiz, "ebeats")
    compases = [round(float(b.get("time")) - pad, 4) for b in ebeats if b.get("measure") not in (None, "-1")]
    return sorted(notas, key=lambda x: (x["t"], x["string"])), compases, [float(b.get("time")) - pad for b in ebeats]


# tunings by their Rocksmith offsets (relative to E standard), for the report
NOMBRES_AFINACION = {(0, 0, 0, 0): "E", (-1, -1, -1, -1): "Eb", (-2, 0, 0, 0): "Drop D", (-2, -2, -2, -2): "D",
                     (-3, -1, -1, -1): "Drop C#", (-3, -3, -3, -3): "C#", (-4, -2, -2, -2): "Drop C",
                     (-4, -4, -4, -4): "C", (-5, -3, -3, -3): "Drop B", (-5, -5, -5, -5): "BEAD"}


def nombre_afinacion(offsets):
    o = tuple(int(x) for x in (list(offsets or []) + [0, 0, 0, 0])[:4])
    return NOMBRES_AFINACION.get(o, "/".join(str(x) for x in o))


def afinacion_xml(ruta):
    """(string offsets, cent offset) of a Rocksmith XML."""
    raiz = ET.parse(ruta).getroot()
    tun = raiz.find("tuning")
    offsets = [int(tun.get(f"string{i}", 0)) for i in range(4)] if tun is not None else [0, 0, 0, 0]
    cents = raiz.find("centOffset")
    try:
        cents = float(cents.text) if cents is not None and cents.text else 0.0
    except ValueError:
        cents = 0.0
    return offsets, cents


# ---------------------------------------------------------------- references
def leer_gp5_en_tiempo(gp5, beats, compases_xml):
    """Notes of a .gp5 written by auto-cdlc (and corrected by hand), placed in song time with the beat map of
    the folder it came from: bar k of the .gp5 is the bar starting at the k-th measure ebeat of the XML."""
    import guitarpro
    from guitarpro import models as gp
    cancion = guitarpro.parse(str(gp5))
    pista = cancion.tracks[0]
    cuerdas = sorted(pista.strings, key=lambda s: s.number)          # 1 = highest
    n_cuerdas = len(cuerdas)
    beats = np.asarray(beats)
    inicio_compas = [int(np.argmin(np.abs(beats - t))) for t in compases_xml]
    if len(pista.measures) > len(inicio_compas):
        raise SystemExit(f"{gp5}: it has {len(pista.measures)} bars and the song {len(inicio_compas)}. Correct the "
                         "notes but keep the bars (time signatures and number of bars) as auto-cdlc wrote them.")
    notas = []
    for k, medida in enumerate(pista.measures):
        b0 = inicio_compas[k]
        tiempos = medida.header.timeSignature.numerator
        sig = inicio_compas[k + 1] if k + 1 < len(inicio_compas) else b0 + tiempos
        if sig - b0 != tiempos and k + 1 < len(inicio_compas):
            raise SystemExit(f"{gp5}: bar {k + 1} is {tiempos}/4 in the .gp5 and has {sig - b0} beats in the song. "
                             "Keep the time signatures as auto-cdlc wrote them.")
        for voz in medida.voices[:1]:
            for beat in voz.beats:
                q = (beat.start - medida.header.start) / 960.0           # quarter notes into the bar
                pos = b0 + q
                i = int(np.clip(np.floor(pos), 0, len(beats) - 2))
                t = beats[i] + (pos - i) * (beats[i + 1] - beats[i])
                for n in beat.notes:
                    if n.type == gp.NoteType.tie:
                        continue
                    abierta = next(s.value for s in cuerdas if s.number == n.string)
                    e = n.effect
                    tec = set()
                    if e.slides: tec.add("slide")
                    if e.hammer: tec.add("legato")
                    if e.isBend: tec.add("bend")
                    if e.vibrato: tec.add("vibrato")
                    if e.palmMute: tec.add("palm_mute")
                    if e.isHarmonic: tec.add("harmonic")
                    if n.type == gp.NoteType.dead: tec.add("dead")
                    notas.append({"t": round(float(t), 4), "midi": abierta + n.value, "string": n_cuerdas - n.string,
                                  "fret": n.value, "techniques": sorted(tec)})
    return sorted(notas, key=lambda x: x["t"])


def cmd_reference(a):
    carpeta = Path(a.folder)
    _, xml, diag = carpeta_cancion(carpeta)
    pad = silencio_inicial(carpeta, diag)
    _, compases, beats = leer_xml(xml, pad)
    notas = leer_gp5_en_tiempo(a.gp5, beats, compases)
    nombre = a.name or carpeta.name
    ref = {"song": nombre, "folder": carpeta.name, "fingerprint": diag.get("huella"), "file": diag.get("archivo"),
           "from_version": diag.get("version"), "notes": notas,
           "bars": None if a.no_bars else compases[1:]}       # bar 1 is the empty COUNT bar
    destino = DATOS / "references" / f"{nombre}.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(ref, ensure_ascii=False, indent=0), encoding="utf-8")
    print(f"{destino}: {len(notas)} notes, " + ("bars not checked" if a.no_bars else f"{len(compases) - 1} bars"))


def cdlc_pack(c):
    """A cdlc-pack that can list and extract songs with their guitar arrangements (--solo-guitarra, since the guitar
    bench): the program's own if it can, otherwise the latest build of the cdlc-pack-bin pre-release, downloaded into
    datos/cdlc-pack (again if the one there is older)."""
    def sirve(exe):
        if not Path(exe).exists():
            return False
        r = subprocess.run([str(exe)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        return "--solo-guitarra" in (r.stderr or "") + (r.stdout or "")
    propio = c.ruta_cdlc_pack()
    if sirve(propio):
        return propio
    destino = DATOS / "cdlc-pack"
    exe = destino / ("cdlc-pack.exe" if c.SISTEMA == "win" else "cdlc-pack")
    if sirve(exe):
        return exe
    import zipfile
    url = f"https://github.com/fesaje/auto-cdlc/releases/download/cdlc-pack-bin/cdlc-pack-{c.rid_cdlc_pack()}.zip"
    print(c.T("Descargando la versión nueva de cdlc-pack (una sola vez, unos 60 MB)...",
              "Downloading the new cdlc-pack (only once, about 60 MB)..."), flush=True)
    destino.mkdir(parents=True, exist_ok=True)
    zip_ = destino / "cdlc-pack.zip"
    c._bajar(url, zip_)
    with zipfile.ZipFile(zip_) as z:
        z.extractall(destino)
    zip_.unlink()
    if c.SISTEMA != "win":
        for f in [exe, *(destino / "Tools").glob("*")]:
            if f.is_file() and f.suffix not in (".bin", ".zip", ".txt"):
                f.chmod(0o755)
    if not sirve(exe):
        raise SystemExit(c.T(f"El cdlc-pack descargado no sabe extraer canciones: {exe}",
                             f"The downloaded cdlc-pack can't extract songs: {exe}"))
    return exe


def buscar_songs_psarc(c):
    """Every songs.psarc of the game on this PC (the songs on the disc): next to the dlc folder of config.txt and
    of every install found, including folders named "Rocksmith 2014"."""
    candidatas = []
    carpeta = c.leer_configuracion().get("psarc_folder", "").strip()
    if carpeta:
        candidatas.append(Path(carpeta).parent / "songs.psarc")
    print(c.T("Buscando Rocksmith en este PC (hasta medio minuto)...",
              "Looking for Rocksmith on this PC (up to half a minute)..."), flush=True)
    candidatas += [dlc.parent / "songs.psarc" for dlc in c.carpetas_rocksmith()]
    vistas, halladas = set(), []
    for p in candidatas:
        try:
            clave = str(p.resolve()).lower()
        except OSError:
            continue
        if p.exists() and clave not in vistas:
            vistas.add(clave); halladas.append(p)
    return halladas


def listar_psarc(exe, psarc):
    """The songs with a bass arrangement in a .psarc, as cdlc-pack --listar gives them, and its diagnostics."""
    r = subprocess.run([str(exe), "--listar", str(psarc)], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    return [json.loads(l[8:]) for l in r.stdout.splitlines() if l.startswith("CANCION ")], (r.stderr or "").strip()


def elegir(disponibles):
    """The bench songs found among the available ones, and the ones missing."""
    elegidas, faltan = [], []
    for artista, titulo in CANCIONES:
        s = next((d for d in disponibles if normal(d["title"]) == normal(titulo)
                  and (normal(artista) in normal(d["artist"]) or normal(d["artist"]) in normal(artista))), None)
        (elegidas.append(s) if s else faltan.append(f"{artista} - {titulo}"))
    return elegidas, faltan


def nombre_archivo(texto):
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", texto).strip(" .") or "song"


def referencia_de_xml(xml, info, audio, c):
    """A reference from an arrangement taken out of a .psarc: its times are already the audio's."""
    notas, compases, _ = leer_xml(xml, 0.0)
    nombre = f"{info['artist']} - {info['title']}"
    return {"song": nombre, "folder": None, "fingerprint": c._huella(Path(audio)), "file": Path(audio).name,
            "from_version": "rocksmith", "dlc_key": info.get("key"), "tuning": info.get("tuning"),
            "cents": info.get("cents", 0.0), "notes": notas, "bars": compases, "sections": leer_secciones(xml, 0.0)}


# ---------------------------------------------------------------- sections (roadmap A12)
FAMILIA_SECCION = {"modverse": "verse", "modchorus": "chorus", "modbridge": "bridge", "rifff": "riff"}


def familia(nombre):
    """A section name without numbers, with the modulated parts as the plain ones (official: "solo7", "modchorus")."""
    n = re.sub(r"[^a-z]", "", (nombre or "").lower())
    return FAMILIA_SECCION.get(n, n)


def leer_secciones(ruta, pad):
    """[[time, name]] of the sections of a Rocksmith XML, in song time."""
    raiz = ET.parse(ruta).getroot()
    return sorted([[round(float(x.get("startTime")) - pad, 4), x.get("name") or ""] for x in _hijos(raiz, "sections")])


def secciones_de_referencia(ref):
    """The official sections of a reference; older references don't keep them: then from the XML that
    'prepare' took out (datos/extracted), which is still there."""
    if ref.get("sections"):
        return ref["sections"]
    xml = DATOS / "extracted" / nombre_archivo(str(ref.get("dlc_key") or "")) / "bass_RS2.xml"
    if ref.get("dlc_key") and xml.exists():
        return leer_secciones(xml, 0.0)
    return None


def medir_secciones(ref_secs, ref, est_secs, preview=None):
    """Section columns (A12) of one song: boundaries within 1 and 2 bars, names bar by bar, chorus bars, and
    whether the preview falls in a chorus. Times in song time; bars measured with the official bars."""
    barras = np.array(ref.get("bars") or [], dtype=float)
    notas = ref.get("notes") or []
    if len(barras) < 4 or not ref_secs or not est_secs or not notas:
        return {}
    largo = float(np.median(np.diff(barras)))
    pos = lambda t: float(np.interp(t, barras, np.arange(len(barras)), left=(t - barras[0]) / largo,
                                     right=len(barras) - 1 + (t - barras[-1]) / largo))
    t0, t1 = notas[0]["t"] - largo, notas[-1]["t"]
    dentro = lambda secs: [(t, n) for t, n in secs if t0 <= t <= t1]
    r, e = dentro(ref_secs), dentro(est_secs)
    rl, el = [pos(t) for t, _ in r[1:]], [pos(t) for t, _ in e[1:]]
    out = {}
    for tol, clave in ((1.01, "sec_f1"), (2.01, "sec_f2")):
        pares = sorted((abs(a - b), i, j) for i, a in enumerate(rl) for j, b in enumerate(el) if abs(a - b) <= tol)
        usados_r, usados_e, ok = set(), set(), 0
        for _, i, j in pares:
            if i not in usados_r and j not in usados_e:
                usados_r.add(i); usados_e.add(j); ok += 1
        p_ = ok / len(el) if el else None
        r_ = ok / len(rl) if rl else None
        out[clave] = round(2 * ok / (len(el) + len(rl)), 4) if (el or rl) else None
    nombre_en = lambda secs, t: familia(next((n for u, n in reversed(secs) if u <= t + 1e-3), secs[0][1]))
    compases_ref = [b + 0.05 * largo for b in barras if t0 <= b <= t1]
    if compases_ref:
        rn = [nombre_en(ref_secs, t) for t in compases_ref]
        en = [nombre_en(est_secs, t) for t in compases_ref]
        out["sec_names"] = round(float(np.mean([a == b for a, b in zip(rn, en)])), 4)
        ce = [a == "chorus" for a in rn], [b == "chorus" for b in en]
        out["chorus_ref_bars"], out["chorus_est_bars"] = int(sum(ce[0])), int(sum(ce[1]))
        out["chorus_right_bars"] = int(sum(a and b for a, b in zip(*ce)))
        out["chorus_p"] = round(out["chorus_right_bars"] / out["chorus_est_bars"], 4) if out["chorus_est_bars"] else None
        out["chorus_r"] = round(out["chorus_right_bars"] / out["chorus_ref_bars"], 4) if out["chorus_ref_bars"] else None
    if preview is not None and any(familia(n) == "chorus" for _, n in ref_secs):
        out["preview_chorus"] = int(nombre_en(ref_secs, preview + 2.5) == "chorus")
    out["sections_ref"], out["sections_est"] = len(r), len(e)
    return out


def totales_secciones(filas):
    """Means of the section columns, and chorus precision and coverage over every bar of every song."""
    t = {}
    for k in ("sec_f1", "sec_f2", "sec_names", "preview_chorus"):
        v = [f[k] for f in filas if f.get(k) is not None]
        t[k] = round(float(np.mean(v)), 4) if v else None
    bien, est, ref = (sum(f.get(k) or 0 for f in filas) for k in ("chorus_right_bars", "chorus_est_bars", "chorus_ref_bars"))
    t["chorus_p"] = round(bien / est, 4) if est else None
    t["chorus_r"] = round(bien / ref, 4) if ref else None
    return t


def texto_secciones(t):
    v = lambda x, pct=False: "-" if x is None else (f"{100 * x:.0f} %" if pct else f"{x:.3f}")
    return (f"boundaries F (1 bar) {v(t.get('sec_f1'))}, (2 bars) {v(t.get('sec_f2'))}  |  names {v(t.get('sec_names'), True)}"
            f"  |  chorus precision {v(t.get('chorus_p'), True)}, coverage {v(t.get('chorus_r'), True)}"
            f"  |  preview in a chorus {v(t.get('preview_chorus'), True)}")


# ---------------------------------------------------------------- dynamic difficulty (roadmap B11b)
DD_RELATIVOS = (0.25, 0.5, 0.75)      # levels compared: these shares of each phrase's hardest level


def xml_oficial(ref):
    """The official bass XML that 'prepare' took out for a reference (it has every difficulty level), or None."""
    if not ref.get("dlc_key"):
        return None
    for nombre in (nombre_archivo(str(ref["dlc_key"])), str(ref["dlc_key"])):
        x = DATOS / "extracted" / nombre / "bass_RS2.xml"
        if x.exists():
            return x
    return None


def leer_niveles(ruta, pad):
    """Every difficulty level of a Rocksmith XML, in song time: phrase iterations [(start, end, hardest level)],
    each level's notes [(t, string, fret)] (a chord counts once, as its lowest string) and anchors [(t, fret)]."""
    raiz = ET.parse(ruta).getroot()
    frases = [int(f.get("maxDifficulty", 0)) for f in _hijos(raiz, "phrases")]
    its = [(float(i.get("time")) - pad, int(i.get("phraseId"))) for i in _hijos(raiz, "phraseIterations")]
    try:
        fin = float(raiz.findtext("songLength") or 0) - pad
    except ValueError:
        fin = 0.0
    iters = [(t0, its[k + 1][0] if k + 1 < len(its) else max(fin, t0), frases[pid] if pid < len(frases) else 0)
             for k, (t0, pid) in enumerate(its)]
    plantillas = [[int(c.get(f"fret{i}", -1)) for i in range(4)] for c in _hijos(raiz, "chordTemplates")]
    niveles, anclas = {}, {}
    for k, lv in enumerate(_hijos(raiz, "levels")):
        d = int(lv.get("difficulty", k))
        ev = {}
        for n in _hijos(lv, "notes"):
            t = round(float(n.get("time")) - pad, 3)
            ev[t] = min(ev.get(t, (99, 0)), (int(n.get("string")), int(n.get("fret"))))
        for ch in _hijos(lv, "chords"):
            t = round(float(ch.get("time")) - pad, 3)
            hijas = [(int(x.get("string")), int(x.get("fret"))) for x in ch.findall("chordNote")]
            if not hijas:
                cid = int(ch.get("chordId", -1))
                hijas = [(s_, f_) for s_, f_ in enumerate(plantillas[cid] if 0 <= cid < len(plantillas) else []) if f_ >= 0]
            if hijas:
                ev[t] = min([ev.get(t, (99, 0))] + hijas)
        niveles[d] = sorted((t, s_, f_) for t, (s_, f_) in ev.items())
        anclas[d] = sorted((float(a.get("time")) - pad, int(a.get("fret"))) for a in _hijos(lv, "anchors"))
    return {"iters": iters, "levels": niveles, "anchors": anclas}


def _nivel(nv, d):
    """The level the game plays at difficulty d: d itself, or the highest one below it that exists."""
    ks = [k for k in nv["levels"] if k <= d]
    return max(ks) if ks else min(nv["levels"])


def _en(lista, t0, t1):
    return [x for x in lista if t0 - 1e-4 <= x[0] < t1 - 1e-4]


def _movimientos(anclas, t0, t1):
    """Hand moves (anchor fret changes) between t0 and t1."""
    previo, n = None, 0
    for t, f in anclas:
        if t >= t1 - 1e-4:
            break
        if previo is not None and f != previo and t >= t0 - 1e-4:
            n += 1
        previo = f
    return n


def _casados(a, b, tol=TOL_NOTA):
    """Indices of a with a note of b at the same time (one to one)."""
    return {i for i, _ in emparejar([{"t": x[0]} for x in a], [{"t": x[0]} for x in b], tol)}


def _parecido(a, b):
    """1 when two rates are equal, towards 0 as they part (symmetric)."""
    return 1.0 if a + b <= 1e-9 else 1.0 - abs(a - b) / (a + b)


APERTURA_S = 0.5          # hand opening (dd): the frets pressed within this many seconds of each note


def _apertura(notas):
    """Hand opening of some notes [(t, string, fret)]: for each pressed note (fret > 0), the frets between the lowest
    and the highest pressed within APERTURA_S of it. Returns (sum, notes). It comes from the notes themselves, the
    same way on both sides, so the transcribers' way of placing anchors doesn't count."""
    pisadas = sorted((t, f) for t, _, f in notas if f > 0)
    ts = np.array([t for t, _ in pisadas])
    fs = np.array([f for _, f in pisadas])
    total = 0.0
    for j, t in enumerate(ts):
        a, b = np.searchsorted(ts, t - APERTURA_S), np.searchsorted(ts, t + APERTURA_S, side="right")
        total += float(fs[a:b].max() - fs[a:b].min())
    return total, len(ts)


def _parecido_trastes(a, b):
    """How alike two hand openings (frets) are, with a tolerance of one fret: in the easy levels the opening is
    nearly always 0-0.2 frets, and without it 0.05 against 0 counted as nothing alike (bench, 07-12-2026)."""
    return 1.0 - abs(a - b) / (a + b + 1.0)


def medir_dd(oficial, nuestro):
    """DD columns (B11b) of one song: the official chart's levels against ours, at 25, 50 and 75 % of each phrase's
    hardest level (rounded; each side with its own phrases and number of levels), inside each official phrase that
    has levels. Per relative level:
      keep   of the official notes of that level that we play at all (in our hardest level), the share we keep in
             ours (the transcription's misses don't count: this measures the choice of notes)
      prec   of our notes of that level that the official chart has (at all), the share that are in its level
      dens   how alike the share of each phrase's notes the level has is (1 - difference, weighted by notes)
      share_ref / share_est  that share, over the whole song, on each side
      span_ref / span_est    how far the hand opens in that level: mean frets between the lowest and the highest
                             pressed within APERTURA_S of each note (_apertura); hand = how alike they are,
                             with a tolerance of one fret (_parecido_trastes)
      moves_ref / moves_est  hand moves (anchor changes) per minute in that level; jumps = how alike they are (data
                             only since 07-12-2026: the official transcribers place anchors far more often than our
                             hand model, so it compared their habits more than the difficulty)
      beat_ref / beat_est    share of the level's notes on a beat (within 50 ms)
    dd = 100 x the mean, over the three levels, of the mean of keep F (keep and prec), dens and hand (up to the first
    day's baseline, 67.6, it used jumps instead of hand)."""
    out, partes = {}, []
    for r in DD_RELATIVOS:
        k_ok = k_n = p_ok = p_n = 0
        dens, pesos = [], []
        n_r = nf_r = n_e = nf_e = 0
        mov_r = mov_e = 0
        ap_r = [0.0, 0]
        ap_e = [0.0, 0]
        dur = 0.0
        b_r = b_e = 0
        for t0, t1, maxd in oficial["iters"]:
            if maxd < 1:
                continue
            Rf = _en(oficial["levels"][_nivel(oficial, maxd)], t0, t1)
            if not Rf:
                continue
            d_r = _nivel(oficial, int(r * maxd + 0.5))
            R = _en(oficial["levels"][d_r], t0, t1)
            mov_r += _movimientos(oficial["anchors"].get(d_r, []), t0, t1)
            Ef, E = [], []
            for e0, e1, emax in nuestro["iters"]:
                a, b = max(t0, e0), min(t1, e1)
                if b <= a:
                    continue
                Ef += _en(nuestro["levels"][_nivel(nuestro, emax)], a, b)
                d_e = _nivel(nuestro, int(r * emax + 0.5))
                E += _en(nuestro["levels"][d_e], a, b)
                mov_e += _movimientos(nuestro["anchors"].get(d_e, []), a, b)
            hallables = [R[i] for i in sorted(_casados(R, Ef))]
            k_ok += len(_casados(hallables, E)); k_n += len(hallables)
            suyas = [E[i] for i in sorted(_casados(E, Rf))]
            p_ok += len(_casados(suyas, R)); p_n += len(suyas)
            for acum, notas in ((ap_r, R), (ap_e, E)):
                suma, cuantas = _apertura(notas)
                acum[0] += suma; acum[1] += cuantas
            dens.append(1.0 - abs(len(R) / len(Rf) - (len(E) / len(Ef) if Ef else 0.0))); pesos.append(len(Rf))
            n_r += len(R); nf_r += len(Rf); n_e += len(E); nf_e += len(Ef)
            dur += t1 - t0
            b_r += len(_casados(R, oficial.get("beats") or [], 0.05))
            b_e += len(_casados(E, nuestro.get("beats") or [], 0.05))
        if not k_n and not p_n:
            continue
        pc = f"{int(100 * r)}"
        keep = k_ok / k_n if k_n else None
        prec = p_ok / p_n if p_n else None
        kf = 2 * keep * prec / (keep + prec) if keep and prec else 0.0
        mr, me = 60 * mov_r / max(dur, 1e-3), 60 * mov_e / max(dur, 1e-3)
        sr = ap_r[0] / ap_r[1] if ap_r[1] else 0.0
        se = ap_e[0] / ap_e[1] if ap_e[1] else 0.0
        fila = {"keep": keep, "prec": prec, "dens": float(np.average(dens, weights=pesos)),
                "share_ref": n_r / nf_r if nf_r else None, "share_est": n_e / nf_e if nf_e else None,
                "span_ref": sr, "span_est": se, "hand": _parecido_trastes(sr, se),
                "moves_ref": mr, "moves_est": me, "jumps": _parecido(mr, me),
                "beat_ref": b_r / n_r if n_r else None, "beat_est": b_e / n_e if n_e else None}
        out.update({f"dd{pc}_{k}": round(v, 4) if v is not None else None for k, v in fila.items()})
        partes.append((kf + fila["dens"] + fila["hand"]) / 3)
    if partes:
        out["dd"] = round(100 * float(np.mean(partes)), 1)
    return out


def niveles_con_pulsos(ruta, pad):
    nv = leer_niveles(ruta, pad)
    nv["beats"] = [(t, 0, 0) for t in leer_xml(ruta, pad)[2]]
    return nv


def dd_de_salida(ref, xml, pad):
    """DD columns (B11b) of one of our songs against the official chart's levels (from datos/extracted)."""
    x = xml_oficial(ref)
    if x is None:
        return {}
    try:
        return medir_dd(niveles_con_pulsos(x, 0.0), niveles_con_pulsos(xml, pad))
    except Exception as ex:          # a measure that can't be taken must not stop the scoring
        return {"dd_error": str(ex)[:200]}


DD_COLUMNAS = ("dd",) + tuple(f"dd{int(100 * r)}_{k}" for r in DD_RELATIVOS
                              for k in ("keep", "prec", "dens", "share_ref", "share_est", "span_ref", "span_est",
                                        "hand", "moves_ref", "moves_est", "jumps", "beat_ref", "beat_est"))


def totales_dd(filas):
    t = {}
    for k in DD_COLUMNAS:
        v = [f[k] for f in filas if f.get(k) is not None]
        if v:
            t[k] = round(float(np.mean(v)), 4 if k != "dd" else 2)
    return t


def texto_dd(t):
    if t.get("dd") is None:
        return "-"
    v = lambda k, fmt="{:.2f}": "-" if t.get(k) is None else fmt.format(t[k])
    partes = [f"dd {t['dd']:.1f}"]
    for r in DD_RELATIVOS:
        pc = f"dd{int(100 * r)}_"
        partes.append(f"{int(100 * r)} %: keep {v(pc + 'keep')} prec {v(pc + 'prec')} dens {v(pc + 'dens')} "
                      f"(notes {v(pc + 'share_ref', '{:.0%}')} vs ours {v(pc + 'share_est', '{:.0%}')}) "
                      f"hand opens {v(pc + 'span_ref', '{:.1f}')} vs {v(pc + 'span_est', '{:.1f}')} frets "
                      f"(anchor moves/min {v(pc + 'moves_ref', '{:.1f}')} vs {v(pc + 'moves_est', '{:.1f}')}) "
                      f"on beat {v(pc + 'beat_ref', '{:.0%}')} vs {v(pc + 'beat_est', '{:.0%}')}")
    return "\n    ".join(partes)


# grading variants tried by 'dd' (B11b): (dd mode, changes). escala multiplies the notes/s and moves/s allowed at each
# step of DD_MANO (and divides the shortest gap); solo keeps only one of the three limits; pulso is DD_MANO_PULSO
# riff: curva multiplies the DD_RIFF density curve (the last level stays all); the other keys replace DD_RIFF's
VARIANTES_DD = [
    ("notes", {}), ("hand", {}), ("riff", {}),
    ("riff", {"curva": 0.8}), ("riff", {"curva": 1.25}), ("riff", {"por_compas": False}),
    ("riff", {"ritmo": 0.0}), ("riff", {"ritmo": 2.0}), ("riff", {"pulso": 0.0}), ("riff", {"pulso": 1.5}),
    ("riff", {"duracion": 0.0}), ("riff", {"tono": 0.0, "silencio": 0.0}),
    ("riff", {"ritmo": 0.0, "duracion": 0.0, "tono": 0.0, "silencio": 0.0}),
    ("hand", {"escala": 0.6}), ("hand", {"escala": 1.5}), ("hand", {"escala": 2.5}),
    ("hand", {"solo": "hueco_s"}), ("hand", {"solo": "densidad"}), ("hand", {"solo": "cambios"}),
    ("hand", {"pulso": 0.0}), ("hand", {"pulso": 1.5}),
]


def parametros_dd(base, pulso, cambios):
    """DD_MANO and DD_MANO_PULSO for a line of VARIANTES_DD, from auto-cdlc's own (base, pulso)."""
    import copy
    p = copy.deepcopy(base)
    e = cambios.get("escala")
    for v in p.values():
        if e:
            v["densidad"] *= e; v["cambios"] *= e; v["hueco_s"] /= e
        if cambios.get("solo"):
            for k in ("densidad", "cambios", "hueco_s"):
                if k != cambios["solo"]:
                    v[k] = 0.0 if k == "hueco_s" else 1e9
    return p, cambios.get("pulso", pulso)


def parametros_riff(base, cambios):
    """DD_RIFF for a riff line of VARIANTES_DD: curva multiplies the density curve (capped at 1, the last level
    stays all), the other keys replace DD_RIFF's."""
    p = dict(base)
    for k, v in cambios.items():
        if k == "curva":
            p["curva"] = [min(1.0, f * v) for f in base["curva"][:-1]] + [1.0]
        else:
            p[k] = v
    return p


def cmd_dd(a):
    """B11b without processing audio again: for every song of a run (it needs analisis.json), the arrangement's XML
    is written again with the levels graded by the beat (notes, as up to 0.9.0) and by the hand (hand) under each
    line of VARIANTES_DD, and its levels are compared with the official chart's (medir_dd). Seconds per song."""
    import tempfile
    c = auto_cdlc()
    refs = sorted(dir_refs().glob("*.json"))
    if not a.output:
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if any(d.glob("*/analisis.json"))),
                         key=lambda d: d.stat().st_mtime) if (DATOS / "outputs").is_dir() else []
        if not hechas_:
            raise SystemExit("No bench run yet (run medir.bat first).")
        a.output = str(hechas_[-1])
    canciones = []
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        carpeta = buscar_carpeta(ref, a.output)
        oficial = xml_oficial(ref)
        if carpeta is None or not (carpeta / "analisis.json").exists() or oficial is None:
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        an = json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
        pad = silencio_inicial(carpeta, diag)
        canciones.append({"ref": ref, "an": an, "diag": diag, "pad": pad, "oficial": niveles_con_pulsos(oficial, 0.0),
                          "como_salio": dd_de_salida(ref, xml, pad)})
    if not canciones:
        raise SystemExit(f"No song of {a.output} has analisis.json and its official chart in datos/extracted "
                         "(run preparar.bat if datos/extracted is missing).")
    print(f"{len(canciones)} songs from {a.output}\n", flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="banco-dd-"))
    originales = (c.DD_MANO, c.DD_MANO_PULSO, c.DD_GRADO, c.DD_RIFF)
    resultados = []
    variantes = VARIANTES_DD if not a.only else [v for v in VARIANTES_DD if not v[1]]
    try:
        for modo, cambios in variantes:
            if modo == "riff":
                c.DD_MANO, c.DD_MANO_PULSO = originales[0], originales[1]
                c.DD_RIFF = parametros_riff(originales[3], cambios)
            else:
                c.DD_MANO, c.DD_MANO_PULSO = parametros_dd(originales[0], originales[1], cambios)
                c.DD_RIFF = originales[3]
            c.DD_GRADO = modo
            filas = []
            for cn in canciones:
                an, diag = cn["an"], cn["diag"]
                c.DIGITACION = (diag.get("afinacion") or {}).get("digitacion") or c.DIGITACION_POR_DEFECTO
                c.CUANTIZACION = "soft" if (diag.get("cuantizacion") or {}).get("suave") else "hard"
                c.DD_MODO, c.DD_INICIAL = an.get("dd_modo", c.DD_MODO), float(an.get("dd_inicial") or 0)
                c.MICRO.clear(); c.MICRO.update({int(k): tuple(v) for k, v in (an.get("micro") or {}).items()})
                c.TECNICAS.clear(); c.TECNICAS.update({int(k): v for k, v in (an.get("tecnicas") or {}).items()})
                c.DIAG.clear()
                x = tmp / "bass.xml"
                c.escribir_xml_rs(x, np.array(an["completo"]), [tuple(v) for v in an["compases"]],
                                  [tuple(n) for n in an["tab"]], an["cuerdas"], an["cents"], an["pua"], an["meta"],
                                  an["duracion_ogg"], estructura=an.get("estructura"))
                fila = {"song": cn["ref"]["song"], "levels": (c.DIAG.get("dificultad") or {}).get("niveles"),
                        **medir_dd(cn["oficial"], niveles_con_pulsos(x, cn["pad"]))}
                filas.append(fila)
            t = totales_dd(filas)
            nombre = modo + (" " + " ".join(f"{k}={v}" for k, v in cambios.items()) if cambios else "")
            resultados.append({"variant": nombre, "total": t, "songs": filas})
            v = lambda k: "   -" if t.get(k) is None else f"{t[k]:.2f}"
            print(f"{nombre[:26]:<26} dd {t.get('dd', 0):5.1f}   " + "   ".join(
                f"{int(100 * r)}%: keep {v(f'dd{int(100 * r)}_keep')} prec {v(f'dd{int(100 * r)}_prec')} "
                f"dens {v(f'dd{int(100 * r)}_dens')} hand {v(f'dd{int(100 * r)}_hand')}" for r in DD_RELATIVOS)
                + "   on beat at 25%: " + ("-" if t.get("dd25_beat_est") is None else f"{t['dd25_beat_est']:.0%}"),
                flush=True)
    finally:
        c.DD_MANO, c.DD_MANO_PULSO, c.DD_GRADO, c.DD_RIFF = originales
        shutil.rmtree(tmp, ignore_errors=True)
    t_run = totales_dd([cn["como_salio"] for cn in canciones])
    print(f"\nThe run's own XML (as it came out): dd {t_run.get('dd', 0):.1f}")
    por_nombre = {r["variant"]: r for r in resultados}
    base = por_nombre.get("notes") or resultados[0]
    print("\nOfficial charts against our levels:")
    for k in ("notes", "hand", "riff"):
        if k in por_nombre:
            print(f"  {k + ':':<7}" + texto_dd(por_nombre[k]["total"]))
    print("\nAgainst notes, songs that go up / down (by more than 0.5):")
    for r in resultados[1:]:
        dif = [g.get("dd", 0) - f.get("dd", 0) for f, g in zip(base["songs"], r["songs"])]
        print(f"  {r['variant'][:40]:<40} dd {r['total'].get('dd', 0):5.1f}   up {sum(x > 0.5 for x in dif):2d}"
              f"   down {sum(x < -0.5 for x in dif):2d}")
    cols = [k for k in ("notes", "hand", "riff") if k in por_nombre]
    print("\nPer song: dd " + " -> ".join(cols) + "  (share of the notes at 25/50/75 %: official | "
          + " | ".join(cols) + ")")
    reparto = lambda d, lado: "/".join("-" if d.get(f"dd{r}_share_{lado}") is None else f"{d[f'dd{r}_share_{lado}']:.0%}"
                                       for r in (25, 50, 75))
    for j, cn in enumerate(canciones):
        filas_ = [por_nombre[k]["songs"][j] for k in cols]
        print(f"  {filas_[0]['song'][:40]:<40} " + " -> ".join(f"{f.get('dd', 0):5.1f}" for f in filas_)
              + f"   ({reparto(filas_[0], 'ref')} | " + " | ".join(reparto(f, "est") for f in filas_) + ")")
    destino = ruta_resultado(f"dd-{Path(a.output).name}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"output": a.output, "as_run": t_run, "variants": resultados}, ensure_ascii=False,
                                  indent=1), encoding="utf-8")
    print(f"\n-> {destino}")


def cmd_prepare(a):
    c = auto_cdlc()
    T = c.T
    indicado = a.psarc or a.psarc_pos
    candidatas = [Path(indicado)] if indicado else buscar_songs_psarc(c)
    if not candidatas or not candidatas[0].exists():
        raise SystemExit(T("No encuentro el songs.psarc de Rocksmith. Arrastra el archivo songs.psarc (está en la\n"
                           "carpeta del juego) encima de preparar.bat.",
                           "Can't find Rocksmith's songs.psarc. Drag the songs.psarc file (it's in the game's\n"
                           "folder) onto preparar.bat."))
    exe = cdlc_pack(c)
    mejor = None
    for psarc in candidatas:
        print(T(f"Leyendo las canciones de {psarc} ...", f"Reading the songs in {psarc} ..."), flush=True)
        disponibles, info = listar_psarc(exe, psarc)
        elegidas, faltan = elegir(disponibles)
        print(T(f"  {len(disponibles)} canciones con bajo, {len(elegidas)} de las {len(CANCIONES)} del banco",
                f"  {len(disponibles)} songs with bass, {len(elegidas)} of the {len(CANCIONES)} bench songs"), flush=True)
        if mejor is None or (len(disponibles) if a.all else len(elegidas)) > (len(mejor[1]) if a.all else len(mejor[2])):
            mejor = (psarc, disponibles, elegidas, faltan, info)
    psarc, disponibles, elegidas, faltan, info = mejor
    if not disponibles:
        raise SystemExit(T("No he encontrado canciones con bajo en ese archivo.", "No songs with bass in that file.")
                         + "\n" + info[-800:])
    DATOS.mkdir(parents=True, exist_ok=True)
    lista = DATOS / "songs_found.txt"
    lista.write_text("\n".join(f"{d['artist']} - {d['title']}  [{d['key']}]"
                               + (f"  guitar: {', '.join(g['type'] for g in d.get('guitar') or [])}" if d.get("guitar") else "")
                               + (f" (+{len(d['guitar_others'])} more)" if d.get("guitar_others") else "")
                               for d in disponibles) + "\n\n" + info + "\n", encoding="utf-8")
    if len(candidatas) > 1:
        print(T(f"Uso {psarc}", f"Using {psarc}"))
    if a.all:
        elegidas = disponibles
    elif faltan:
        print(T("No están en ese songs.psarc (se quedan fuera): ", "Not in that songs.psarc (left out): ")
              + "; ".join(faltan))
        print(T(f"(La lista de lo que sí hay está en {lista})", f"(What it does have is listed in {lista})"))
    conjunto = getattr(a, "set", "both")
    listas = 0
    if conjunto in ("dev", "both"):
        listas += sacar_conjunto(exe, psarc, elegidas, "dev", a.again, T)
    if conjunto in ("validation", "both") and not a.all:
        # Banco 2 (roadmap A3): every other song with bass of the same songs.psarc, apart, so that the 20 stay as they are
        dev = {s["key"] for s in elegidas}
        resto = [s for s in disponibles if s["key"] not in dev]
        print(T(f"\nConjunto de validación (Banco 2): {len(resto)} canciones con bajo que no están en las {len(CANCIONES)}"
                f" de desarrollo, en {raiz_conjunto('validation')}",
                f"\nValidation set (Banco 2): {len(resto)} songs with bass that are not among the {len(CANCIONES)} "
                f"development ones, in {raiz_conjunto('validation')}"), flush=True)
        n_v = sacar_conjunto(exe, psarc, resto, "validation", a.again, T, ver=getattr(a, "show_validation", False))
        print(T(f"  Validación: {n_v} canciones listas (no se enseñan una a una: regla 6 del comité).",
                f"  Validation: {n_v} songs ready (not listed one by one: committee rule 6)."))
    audio_dir = dir_audio("dev")
    print(T(f"\nListas {listas} canciones de desarrollo. Audio en {audio_dir}\nSiguiente paso: medir.bat (o banco.py run).",
            f"\n{listas} development songs ready. Audio in {audio_dir}\nNext step: medir.bat (or banco.py run)."))


def sacar_conjunto(exe, psarc, elegidas, conjunto, otra_vez, T, ver=True):
    """Takes the songs of one set out of the .psarc (bass and guitar arrangements into datos/extracted, the audio into the
    set's audio folder) and writes their references. Songs already in the set are not taken out again (unless otra_vez).
    Returns how many are ready."""
    extraidas, audio_dir, refs = DATOS / "extracted", dir_audio(conjunto), dir_refs(conjunto)
    for d in (extraidas, audio_dir, refs):
        d.mkdir(parents=True, exist_ok=True)
    hechas = {json.loads(f.read_text(encoding="utf-8")).get("dlc_key") for f in refs.glob("*.json")}
    pendientes = [s for s in elegidas if s["key"] not in hechas or otra_vez]
    if pendientes:
        print(T(f"Sacando {len(pendientes)} canciones (arreglos de bajo y guitarra, y audio); tarda unos minutos...",
                f"Taking out {len(pendientes)} songs (bass and guitar arrangements, and audio); it takes a few minutes..."),
              flush=True)
        for k in range(0, len(pendientes), 20):      # a few at a time: shorter command lines
            orden = [str(exe), "--extraer", str(psarc), "--salida", str(extraidas)]
            for s in pendientes[k:k + 20]:
                orden += ["--clave", s["key"]]
            r = subprocess.run(orden, capture_output=True, text=True, encoding="utf-8", errors="replace")
            for l in r.stdout.splitlines():
                if l.startswith("ERROR ") and ver:
                    print("  " + l)
    # the guitar arrangements (guitar bench, 11-12-2026) of the songs already in the bench: only the guitar files, so
    # that the bass arrangement, the audio and the references stay as they are
    sin_guitarra = [s for s in elegidas if (extraidas / nombre_archivo(s["key"])).is_dir()
                    and not (extraidas / nombre_archivo(s["key"]) / "guitar.json").exists()]
    if sin_guitarra:
        print(T(f"Sacando los arreglos de guitarra de {len(sin_guitarra)} canciones...",
                f"Taking out the guitar arrangements of {len(sin_guitarra)} songs..."), flush=True)
        orden = [str(exe), "--extraer", str(psarc), "--salida", str(extraidas), "--solo-guitarra"]
        for s in sin_guitarra:
            orden += ["--clave", s["key"]]
        r = subprocess.run(orden, capture_output=True, text=True, encoding="utf-8", errors="replace")
        for l in r.stdout.splitlines():
            if l.startswith("ERROR ") and ver:
                print("  " + l)
    import mutagen.oggvorbis
    listas, guitarras_n = 0, 0
    for s in elegidas:
        carpeta = extraidas / nombre_archivo(s["key"])
        xml, ogg, info_f = carpeta / "bass_RS2.xml", carpeta / "audio.ogg", carpeta / "info.json"
        nombre = nombre_archivo(f"{s['artist']} - {s['title']}")
        audio = audio_dir / f"{nombre}.ogg"
        if not xml.exists() or not (ogg.exists() or audio.exists()):
            continue
        guitarras = []
        if (carpeta / "guitar.json").exists():
            g = json.loads((carpeta / "guitar.json").read_text(encoding="utf-8"))
            guitarras = [x["type"] for x in g.get("arrangements", [])]
            guitarras += [f"+{len(g['others'])}"] if g.get("others") else []
        info = json.loads(info_f.read_text(encoding="utf-8")) if info_f.exists() else s
        if ogg.exists():
            shutil.move(str(ogg), str(audio))
            etiquetas = mutagen.oggvorbis.OggVorbis(str(audio))
            etiquetas["artist"], etiquetas["title"] = s["artist"], s["title"]
            etiquetas["album"] = s.get("album") or ""
            if s.get("year"):
                etiquetas["date"] = str(s["year"])
            etiquetas.save()
        ref = referencia_de_xml(xml, info, audio, c_actual())
        ref["set"] = conjunto
        (refs / f"{nombre}.json").write_text(json.dumps(ref, ensure_ascii=False, indent=0), encoding="utf-8")
        listas += 1
        guitarras_n += bool(guitarras)
        if ver:
            print(f"  OK  {nombre}  ({len(ref['notes'])} " + T("notas", "notes") + ")"
                  + ("  " + T("guitarra", "guitar") + f": {' '.join(guitarras)}" if guitarras else
                     "  " + T("sin guitarra", "no guitar")))
    if not ver:
        print(T(f"  {listas} canciones, {guitarras_n} con guitarra", f"  {listas} songs, {guitarras_n} with guitar"))
    return listas


_C = None


def c_actual():
    global _C
    if _C is None:
        _C = auto_cdlc()
    return _C


def cmd_run(a):
    """Processes the bench audio with this auto-cdlc (no .psarc, nothing sent, offline) and scores it."""
    c = auto_cdlc()
    T = c.T
    conjuntos = {"dev": ["dev"], "validation": ["validation"], "both": ["dev", "validation"]}[a.set]
    entradas = [dir_audio(k) for k in conjuntos]
    for k, audio in zip(conjuntos, entradas):
        if not audio.is_dir() or not any(audio.glob("*.ogg")):
            raise SystemExit(T("No hay canciones en el banco: ejecuta antes preparar.bat (o banco.py prepare).",
                               "The bench has no songs: run preparar.bat (or banco.py prepare) first.")
                             if k == "dev" else
                             T("No hay conjunto de validación: ejecuta antes preparar.bat (banco.py prepare).",
                               "No validation set: run preparar.bat (banco.py prepare) first."))
    etiqueta = a.label or "-".join([c.VERSION] + ([a.separation] if a.separation else [])
                                   + ([a.fingering] if a.fingering else [])
                                   + (["pyin"] if a.crepe_octave == "pyin" else [])
                                   + (["soft"] if a.quantize == "soft" else [])
                                   + ([a.techniques] if a.techniques in ("safe", "all") else [])
                                   + (["named"] if a.sections == "named" else [])
                                   + (["ddhand"] if a.dd == "hand" else [])
                                   + (["mutes"] if a.mutes == "on" else [])
                                   + (["durations"] if a.durations == "on" else [])
                                   + (["some"] if a.songs else [])
                                   + (["leadin"] if a.long_lead_in == "yes" else []))
    salida = DATOS / "outputs" / etiqueta
    if a.songs:
        partes = [x.strip().lower() for x in a.songs.split(",") if x.strip()]
        entradas = [f for d in entradas for f in sorted(d.glob("*.ogg")) if any(x in f.stem.lower() for x in partes)]
        if not entradas:
            raise SystemExit(T(f"Ninguna canción del banco se llama como {a.songs}.", f"No bench song matches {a.songs}."))
    n = len(entradas) if a.songs else sum(len(list(d.glob("*.ogg"))) for d in entradas)
    guardar = not a.no_stems
    texto_c = {"dev": T("las de desarrollo", "the development ones"), "validation": T("las de validación",
               "the validation ones"), "both": T("desarrollo y validación", "development and validation")}[a.set]
    print(T(f"Procesando {n} canciones ({texto_c}) con auto-cdlc {c.VERSION} en {salida}\n"
            f"(unos 3-4 minutos cada una, 10 con la separación completa; no se crea ningún .psarc ni se envía nada"
            + ("; se guardan los stems de cada canción" if guardar else "") + ")",
            f"Processing {n} songs ({texto_c}) with auto-cdlc {c.VERSION} into {salida}\n"
            f"(about 3-4 minutes each, 10 with the full separation; no .psarc is built and nothing is sent"
            + ("; each song's stems are kept" if guardar else "") + ")"), flush=True)
    orden = [sys.executable, str(RAIZ / "auto_cdlc.py"), *map(str, entradas), "--output", str(salida), "--no-psarc",
             "--offline", "--no-questions", "--no-update", "--send", "no",
             "--onset-detector", a.onset_detector] + ([] if a.resume else ["--force"]) \
        + (["--keep-stems"] if guardar else []) \
        + (["--separation", a.separation] if a.separation else []) \
        + (["--fingering", a.fingering] if a.fingering else []) \
        + (["--crepe-octave", a.crepe_octave] if a.crepe_octave else []) \
        + (["--quantize", a.quantize] if a.quantize else []) \
        + (["--techniques", a.techniques] if a.techniques else []) \
        + (["--sections", a.sections] if a.sections else []) \
        + (["--dd", a.dd] if a.dd else []) \
        + (["--mutes", a.mutes] if a.mutes else []) \
        + (["--durations", a.durations] if a.durations else []) \
        + (["--long-lead-in", a.long_lead_in] if a.long_lead_in else [])
    entorno = dict(os.environ, PYTHONUTF8="1")
    entorno.pop("AUTO_CDLC_BAT", None)
    r = subprocess.run(orden, cwd=str(RAIZ), env=entorno)
    if not list(salida.glob("*/diagnostico.json")):
        raise SystemExit(T(f"\nauto-cdlc no ha procesado ninguna canción (código {r.returncode}). El motivo está más "
                           f"arriba en esta ventana: cópiamelo entero.",
                           f"\nauto-cdlc processed no song (exit code {r.returncode}). The reason is further up in "
                           f"this window: copy all of it."))
    cmd_evaluate(argparse.Namespace(output=str(salida), label=etiqueta, set=a.set if a.set != "dev" else None,
                                    show_validation=a.show_validation))


def cmd_synthetic(a):
    """References from the synthetic cases of desarrollo/pruebas/sintetico.py (known answer, no strings)."""
    for caso in sorted(p for p in Path(a.bench).iterdir() if (p / "verdad.json").exists()):
        v = json.loads((caso / "verdad.json").read_text(encoding="utf-8"))
        ref = {"song": a.prefix + caso.name, "folder": None, "fingerprint": None, "file": None,
               "from_version": "synthetic", "bars": v["downbeats"],
               "notes": [{"t": n["t"], "midi": n["midi"], "string": None, "fret": None,
                          "techniques": n.get("techniques", []),
                          # a synthetic slide arrives at the next note (desarrollo/pruebas/tecnicas.py)
                          **({"slide_to": v["notas"][k + 1]["midi"]} if "slide" in n.get("techniques", [])
                             and k + 1 < len(v["notas"]) else {})}
                         for k, n in enumerate(v["notas"])]}
        destino = DATOS / "references" / f"{ref['song']}.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(ref, ensure_ascii=False, indent=0), encoding="utf-8")
        print(f"{destino}: {len(ref['notes'])} notes")
    print("Process each case's mezcla.wav with auto-cdlc, naming the file (or its title tag) like the case "
          f"({a.prefix}<case>), so that 'evaluate' finds its folder.")


# ---------------------------------------------------------------- metrics
def emparejar(ref, est, tol, igual=None):
    """One-to-one greedy matching by closeness in time; returns [(i_ref, j_est)]."""
    cand = []
    ts = np.array([e["t"] for e in est]) if est else np.zeros(0)
    for i, r in enumerate(ref):
        for j in np.flatnonzero(np.abs(ts - r["t"]) <= tol):
            if igual is None or igual(r, est[j]):
                cand.append((abs(ts[j] - r["t"]), i, int(j)))
    pares, usados_r, usados_e = [], set(), set()
    for _, i, j in sorted(cand):
        if i not in usados_r and j not in usados_e:
            usados_r.add(i); usados_e.add(j); pares.append((i, j))
    return pares


def f1(n_ref, n_est, ok):
    p, r = ok / max(n_est, 1), ok / max(n_ref, 1)
    return 2 * p * r / max(p + r, 1e-9)


def medir(ref, est_notas, est_compases, diag, ref_cents=0.0, est_cents=0.0, est_tuning=None):
    """Every metric of one song against its reference. Pitches are compared as they sound: each side's MIDI
    note plus its cent offset (a recording a little off A440 can be written a semitone apart on each side)."""
    rn = ref["notes"]
    if rn:     # only the stretch the reference covers (intros and endings it leaves out don't count)
        a, b = rn[0]["t"] - 1.0, rn[-1]["t"] + 1.0
        est_notas = [n for n in est_notas if a <= n["t"] <= b]
    desvio = (est_cents - ref_cents) / 100.0

    def misma(r, e):
        if "dead" in r["techniques"] and "dead" in e["techniques"]:
            return True                    # B3: a dead note has no pitch to compare
        return abs(e["midi"] + desvio - r["midi"]) < 0.5

    def misma_clase(r, e):
        d = (e["midi"] + desvio - r["midi"]) % 12
        return min(d, 12 - d) < 0.5

    pares = emparejar(rn, est_notas, TOL_NOTA, misma)
    pares_t = emparejar(rn, est_notas, TOL_NOTA)
    m = {"ref_notes": len(rn), "est_notes": len(est_notas),
         "notes_f": round(f1(len(rn), len(est_notas), len(pares)), 4),
         "onsets_f": round(f1(len(rn), len(est_notas), len(pares_t)), 4),
         "pitch_class_ok": round(sum(misma_clase(rn[i], est_notas[j]) for i, j in pares_t) / max(len(pares_t), 1), 4)}
    # how many official notes have no note of ours at their time, and how many of those repeat the note just
    # before (same pitch, at most 0.5 s later): the ones a detector that misses re-plucks loses
    hallada = {i for i, _ in pares_t}
    perdidas = [i for i in range(len(rn)) if i not in hallada]
    repetida = lambda i: i > 0 and rn[i - 1]["midi"] == rn[i]["midi"] and rn[i]["t"] - rn[i - 1]["t"] <= 0.5
    m["missed"] = len(perdidas)
    m["missed_repeated"] = sum(1 for i in perdidas if repetida(i))
    m["repeated_recall"] = round(1 - m["missed_repeated"] / max(sum(1 for i in range(len(rn)) if repetida(i)), 1), 4)
    con_cuerda = [(i, j) for i, j in pares if rn[i].get("string") is not None
                  and not ("dead" in rn[i]["techniques"] and "dead" in est_notas[j]["techniques"])]
    # same string, and the fret that gives the same sound there: with each side's tuning and cent offset (a
    # recording a semitone flat is charted one fret higher in E standard than in a tuning a semitone down)
    t_ref, t_est = list(ref.get("tuning") or [0, 0, 0, 0]), list(est_tuning or [0, 0, 0, 0])
    def misma_pos(a, b):
        if a["string"] != b["string"]:
            return False
        s = a["string"]
        if s >= len(t_ref) or s >= len(t_est):
            return a["fret"] == b["fret"]
        return abs((a["fret"] + t_ref[s] + ref_cents / 100) - (b["fret"] + t_est[s] + est_cents / 100)) < 0.5
    m["string_fret"] = (round(sum(misma_pos(rn[i], est_notas[j]) for i, j in con_cuerda) / len(con_cuerda), 4)
                        if con_cuerda else None)
    marcadas = [(i, j) for i, j in pares if est_notas[j]["techniques"]]
    m["techniques_marked"] = sum(len(est_notas[j]["techniques"]) for _, j in pares)
    bien = sum(len(set(est_notas[j]["techniques"]) & set(rn[i]["techniques"])) for i, j in marcadas)
    m["techniques"] = round(bien / m["techniques_marked"], 4) if m["techniques_marked"] else 1.0
    en_ref = sum(len(rn[i]["techniques"]) for i, _ in pares)
    m["techniques_recall"] = round(bien / en_ref, 4) if en_ref else None
    m.update(medir_tecnicas(rn, est_notas, pares, desvio))
    m.update(medir_muertas(rn, [e["t"] for e in est_notas if "dead" in e["techniques"]]))
    if ref.get("bars"):
        rb = [{"t": t} for t in ref["bars"]]
        if rn:
            rb = [x for x in rb if rn[0]["t"] - 0.5 <= x["t"] <= rn[-1]["t"] + 0.5]
            eb = [{"t": t} for t in est_compases if rn[0]["t"] - 0.5 <= t <= rn[-1]["t"] + 0.5]
        else:
            eb = [{"t": t} for t in est_compases]
        m["bars_f"] = round(f1(len(rb), len(eb), len(emparejar(rb, eb, TOL_COMPAS))), 4)
    else:
        m["bars_f"] = None
    m["grid_alignment"] = (diag.get("cuantizacion") or {}).get("alineacion")
    pesos = {k: w for k, w in PESOS.items() if m.get(k) is not None}
    m["score"] = round(100 * sum(w * m[k] for k, w in pesos.items()) / sum(pesos.values()), 1)
    return m


TECNICAS_B2 = ("slide", "legato", "bend")


def medir_tecnicas(rn, est_notas, pares, desvio=0.0):
    """B2's own columns: for slides, legato (hammer-on / pull-off) and bends, how many we mark (every mark in the
    stretch the reference covers: a mark on a note the official chart doesn't have is wrong in the game too),
    how many of those fall on an official note with that technique, and how many official notes have it.
    Also how many of the right slides go to the same pitch as the official one."""
    m = {}
    por_est = {j: i for i, j in pares}
    for k in TECNICAS_B2:
        marcadas = [j for j, e in enumerate(est_notas) if k in e["techniques"]]
        bien = [j for j in marcadas if j in por_est and k in rn[por_est[j]]["techniques"]]
        m[f"{k}_marked"], m[f"{k}_right"] = len(marcadas), len(bien)
        m[f"{k}_ref"] = sum(1 for r in rn if k in r["techniques"])
        m[f"{k}_p"] = round(len(bien) / len(marcadas), 4) if marcadas else None
        m[f"{k}_r"] = round(len(bien) / m[f"{k}_ref"], 4) if m[f"{k}_ref"] else None
        if k == "slide":
            m["slide_to_ok"] = sum(1 for j in bien if est_notas[j].get("slide_to") is not None
                                   and rn[por_est[j]].get("slide_to") is not None
                                   and abs(est_notas[j]["slide_to"] + desvio - rn[por_est[j]]["slide_to"]) < 0.5)
    return m


def medir_muertas(rn, muertas_t):
    """B3's own columns. rn: the official notes; muertas_t: the times of our dead notes (already in the stretch the
    reference covers). Matched by onset within TOL_NOTA, pitch left aside."""
    ref = [{"t": r["t"]} for r in rn if "dead" in r["techniques"]]
    est = [{"t": t} for t in sorted(muertas_t)]
    bien = len(emparejar(ref, est, TOL_NOTA))
    m = {"dead_ref": len(ref), "dead_marked": len(est), "dead_right": bien,
         "palm_ref": sum(1 for r in rn if "palm_mute" in r["techniques"]),
         "dead_p": round(bien / len(est), 4) if est else None,
         "dead_r": round(bien / len(ref), 4) if ref else None}
    # where the wrong ones fall: on an official palm mute, on an official plucked note, or on nothing
    vivas = set(j for _, j in emparejar(ref, est, TOL_NOTA))
    otras = [e for j, e in enumerate(est) if j not in vivas]
    palm = [{"t": r["t"]} for r in rn if "palm_mute" in r["techniques"] and "dead" not in r["techniques"]]
    pulsadas = [{"t": r["t"]} for r in rn if "dead" not in r["techniques"] and "palm_mute" not in r["techniques"]]
    en_palm = emparejar(palm, otras, TOL_NOTA)
    m["dead_on_palm"] = len(en_palm)
    usadas = {j for _, j in en_palm}
    m["dead_on_note"] = len(emparejar(pulsadas, [e for j, e in enumerate(otras) if j not in usadas], TOL_NOTA))
    return m


def totales_muertas(filas):
    """B3 over the whole bench: the counts of every song added up."""
    t = {k: sum(f.get(k) or 0 for f in filas)
         for k in ("dead_ref", "dead_marked", "dead_right", "palm_ref", "dead_on_palm", "dead_on_note")}
    t["dead_p"] = round(t["dead_right"] / t["dead_marked"], 4) if t["dead_marked"] else None
    t["dead_r"] = round(t["dead_right"] / t["dead_ref"], 4) if t["dead_ref"] else None
    t["dead_songs_ref"] = sum(1 for f in filas if f.get("dead_ref"))
    return t


def texto_muertas(t):
    pct = lambda v: "-" if v is None else f"{100 * v:.0f} %"
    return (f"precision {pct(t['dead_p'])} ({t['dead_right']}/{t['dead_marked']}), coverage {pct(t['dead_r'])} "
            f"({t['dead_right']}/{t['dead_ref']}; official dead notes in {t['dead_songs_ref']} songs); wrong ones on an "
            f"official plucked note {t['dead_on_note']}, on a palm mute {t['dead_on_palm']}; official palm mutes "
            f"{t['palm_ref']} (not measured)")


# ---------------------------------------------------------------- note durations (roadmap B14)
# Criterion written on 09-12-2026, before any bench data (rule 2). Over the whole bench (every matched note of every
# song pooled), the line closes WITHOUT code when all of these hold with the run as it came out:
#   long_med_b   official long notes (with sustain): median |end error| <= 1/8 beat
#   long_p90_b   ... and its 90th percentile <= 1/2 beat
#   extra_share  official short notes (no sustain) that we give a sustain: <= 10 % of them
# Otherwise B14 is done (durations = on). missing_share (official long notes we leave without sustain) is only
# reported: a missing tail doesn't make the player wait, and shortening can't fix it.
# Measured 09-12-2026: not met with any run (0.8.6-auto: long median 0.33, p90 1.39, signed -0.09, too few 37 %, too
# many 9 %); durations = on with any variant doesn't meet the rule to turn on (0.8.7-all: 2 of 10 better). B14 closed
# as an option that is off.
PUERTA_DURACIONES = {"long_med_b": 0.125, "long_p90_b": 0.5, "extra_share": 0.10}
# durations = on goes on by default only if, with DUR_PARAMS as they are (not the best variant: that one is a ceiling
# tuned on these 20 songs), against the run as it came out: long median and p90 both go down, extra_share goes down,
# missing_share rises by at most 5 points, and per song (songs with >= 20 long notes) the long median improves in at
# least 2/3 of them and gets worse by more than 1/16 beat in at most 2.
MEJORA_DURACIONES = {"missing_sube_max": 0.05, "canciones_min_largas": 20, "mejoran_min": 2 / 3,
                     "empeora_b": 1 / 16, "empeoran_max": 2}


def _duracion_beat(beats, t):
    """Length in seconds of the beat that holds instant t (the official ebeats)."""
    if beats is None or len(beats) < 2:
        return 0.5
    b = np.asarray(beats, dtype=float)
    i = int(np.clip(np.searchsorted(b, t, side="right") - 1, 0, len(b) - 2))
    return float(b[i + 1] - b[i]) or 0.5


def medir_duraciones(rn, beats, est_notas, desvio=0.0):
    """B14's own columns: how the end of our notes (onset + sustain) compares with the official one, in the complete
    arrangement (each phrase's hardest level), on the notes matched by onset within 50 ms and pitch. rn: the official
    notes with their sustain (leer_xml of the official XML, 'sus'); beats: the official ebeats. A note without sustain
    ends at its onset. Error = our end - official end: positive, our note lasts too long (the player waits); negative,
    too short. Dead notes are left out (a hit has no length). Per song the errors go in dur_err ([ms, beats, long]) so
    that the totals pool every note."""
    if not rn:
        return {}
    a, b = rn[0]["t"] - 1.0, rn[-1]["t"] + 1.0
    est = [e for e in est_notas if a <= e["t"] <= b]
    misma = lambda r, e: abs(e["midi"] + desvio - r["midi"]) < 0.5
    pares = emparejar(rn, est, TOL_NOTA, misma)
    err = []
    extra = falta = 0
    for i, j in pares:
        r, e = rn[i], est[j]
        if "dead" in r["techniques"] or "dead" in e["techniques"]:
            continue
        sr, se = float(r.get("sus") or 0.0), float(e.get("sus") or 0.0)
        d = (e["t"] + se) - (r["t"] + sr)
        err.append([int(round(1000 * d)), round(d / _duracion_beat(beats, r["t"]), 3), int(sr > 0)])
        extra += int(sr <= 0 and se > 0)
        falta += int(sr > 0 and se <= 0)
    m = {"dur_err": err, "dur_extra": extra, "dur_missing": falta}
    m.update(estadisticas_duracion(err, extra, falta))
    return m


def estadisticas_duracion(err, extra, falta):
    """Medians and 90th percentiles of |end error| (ms and beats) and the signed median, for the official long notes
    (with sustain), the short ones and all; the shares with a sustain too many / too few."""
    m = {}
    e = np.array(err, dtype=float).reshape(-1, 3)
    for nombre, sel in (("long", e[:, 2] == 1), ("short", e[:, 2] == 0), ("all", np.ones(len(e), bool))):
        x = e[sel]
        m[f"dur_{nombre}"] = int(len(x))
        if not len(x):
            continue
        m[f"dur_{nombre}_med_ms"] = round(float(np.median(np.abs(x[:, 0]))), 1)
        m[f"dur_{nombre}_p90_ms"] = round(float(np.percentile(np.abs(x[:, 0]), 90)), 1)
        m[f"dur_{nombre}_signed_ms"] = round(float(np.median(x[:, 0])), 1)
        m[f"dur_{nombre}_med_b"] = round(float(np.median(np.abs(x[:, 1]))), 4)
        m[f"dur_{nombre}_p90_b"] = round(float(np.percentile(np.abs(x[:, 1]), 90)), 4)
        m[f"dur_{nombre}_signed_b"] = round(float(np.median(x[:, 1])), 4)
        # how many end too late by more than half a beat (the ones that make you wait)
        m[f"dur_{nombre}_late"] = int(np.sum(x[:, 1] > 0.5))
    m["dur_extra_share"] = round(extra / m["dur_short"], 4) if m.get("dur_short") else None
    m["dur_missing_share"] = round(falta / m["dur_long"], 4) if m.get("dur_long") else None
    return m


def totales_duraciones(filas):
    """B14 over the whole bench: every matched note of every song pooled, and the criterion (PUERTA_DURACIONES)."""
    con = [f for f in filas if f.get("dur_err") is not None]
    if not con:
        return {}
    err = [x for f in con for x in f["dur_err"]]
    extra, falta = sum(f.get("dur_extra") or 0 for f in con), sum(f.get("dur_missing") or 0 for f in con)
    t = {"dur_songs": len(con), "dur_extra": extra, "dur_missing": falta, **estadisticas_duracion(err, extra, falta)}
    t["dur_problem"] = problema_duraciones(t)
    return t


def problema_duraciones(t):
    """The criterion of 09-12-2026 (PUERTA_DURACIONES): the conditions that fail (empty: close without code)."""
    g = PUERTA_DURACIONES
    fallan = []
    if t.get("dur_long_med_b") is not None and t["dur_long_med_b"] > g["long_med_b"]:
        fallan.append("long_med_b")
    if t.get("dur_long_p90_b") is not None and t["dur_long_p90_b"] > g["long_p90_b"]:
        fallan.append("long_p90_b")
    if t.get("dur_extra_share") is not None and t["dur_extra_share"] > g["extra_share"]:
        fallan.append("extra_share")
    return fallan


def texto_duraciones(t):
    if not t.get("dur_all"):
        return "-"
    v = lambda k, fmt: "-" if t.get(k) is None else fmt.format(t[k])
    lado = lambda n: (f"{n} {t.get(f'dur_{n}', 0)}: |error| median {v(f'dur_{n}_med_ms', '{:.0f}')} ms = "
                      f"{v(f'dur_{n}_med_b', '{:.2f}')} beat, p90 {v(f'dur_{n}_p90_ms', '{:.0f}')} ms = "
                      f"{v(f'dur_{n}_p90_b', '{:.2f}')} beat, signed median {v(f'dur_{n}_signed_b', '{:+.2f}')} beat, "
                      f">1/2 beat late {v(f'dur_{n}_late', '{}')}")
    fallan = t.get("dur_problem")
    return ("\n    ".join([lado("long"), lado("short")])
            + f"\n    sustain where the official has none {t.get('dur_extra', 0)} "
              f"({v('dur_extra_share', '{:.0%}')} of the official short ones); none where it has one "
              f"{t.get('dur_missing', 0)} ({v('dur_missing_share', '{:.0%}')} of the long ones)"
            + "\n    criterion of 09-12-2026 (long median <= 1/8 beat, long p90 <= 1/2 beat, sustain too many <= 10 %): "
            + ("met: close B14 without code" if fallan == [] else f"NOT met ({', '.join(fallan)}): B14 is needed"))


def duraciones_de_salida(ref, notas, desvio):
    """Duration columns (B14) of one of our songs against the official XML (datos/extracted: the references made
    before 0.9.2 don't keep the sustains)."""
    x = xml_oficial(ref)
    if x is None:
        return {}
    try:
        rn, _, beats = leer_xml(x, 0.0)
        return medir_duraciones(rn, beats, notas, desvio)
    except Exception as ex:          # a measure that can't be taken must not stop the scoring
        return {"dur_error": str(ex)[:200]}


def totales_tecnicas(filas):
    """Precision and coverage of each technique over the whole bench: the counts of every song added up."""
    t = {}
    for k in TECNICAS_B2:
        mk, ok, rf = (sum(f.get(f"{k}_{x}") or 0 for f in filas) for x in ("marked", "right", "ref"))
        t[f"{k}_marked"], t[f"{k}_right"], t[f"{k}_ref"] = mk, ok, rf
        t[f"{k}_p"] = round(ok / mk, 4) if mk else None
        t[f"{k}_r"] = round(ok / rf, 4) if rf else None
    t["slide_to_ok"] = sum(f.get("slide_to_ok") or 0 for f in filas)
    return t


def texto_tecnicas(t):
    pct = lambda v: "-" if v is None else f"{100 * v:.0f} %"
    return "  |  ".join(f"{k}: precision {pct(t[f'{k}_p'])} ({t[f'{k}_right']}/{t[f'{k}_marked']}), "
                        f"coverage {pct(t[f'{k}_r'])} ({t[f'{k}_right']}/{t[f'{k}_ref']})" for k in TECNICAS_B2)


def buscar_carpeta(ref, salida):
    """The folder of a reference's song in an output folder: by the input file's fingerprint, then by name."""
    salida = Path(salida)
    nombres = [x for x in (ref.get("folder"), ref.get("song")) if x]
    for d in sorted(salida.glob("*/diagnostico.json")):
        try:
            diag = json.loads(d.read_text(encoding="utf-8"))
        except Exception:
            continue
        if ref.get("fingerprint") and diag.get("huella") == ref["fingerprint"]:
            return d.parent
        if d.parent.name in nombres or Path(diag.get("archivo") or "").stem in nombres \
                or diag.get("titulo") in nombres:
            return d.parent
    return None


def cents_de_referencia(ref):
    """The reference's cent offset; older references don't keep it: then from the song's extracted info.json."""
    if ref.get("cents") is not None:
        return float(ref["cents"])
    info = DATOS / "extracted" / str(ref.get("dlc_key") or "") / "info.json"
    if ref.get("dlc_key") and info.exists():
        return float(json.loads(info.read_text(encoding="utf-8")).get("cents") or 0.0)
    return 0.0


def motivo_ausente(ref, salida):
    """Why a reference's song has no result: the lines of the batch log (registro_*.txt) that name it."""
    claves = [x for x in (ref.get("song"), Path(ref.get("file") or "").stem) if x]
    lineas = []
    for reg in sorted(Path(salida).glob("registro_*.txt")) + sorted(Path(salida).glob("log_*.txt")):
        texto = reg.read_text(encoding="utf-8", errors="replace").splitlines()
        for k, l in enumerate(texto):
            if any(c.lower() in l.lower() for c in claves):
                lineas += [x.strip() for x in texto[k:k + 4] if x.strip()]
    return " | ".join(lineas[-6:])[:600] or None


DIAG_CLAVES = ("afinacion", "transcripcion", "sonoridad", "fiabilidad", "cuantizacion", "beats", "compases_dudosos",
               "jugabilidad", "pua", "tiempos_s", "modelo_separacion", "separacion_auto", "frases", "dificultad",
               "muertas", "duraciones", "fases_s", "gpu", "demucs_semilla")


FASES_A5 = ("separacion_mdx", "separacion_demucs", "pulso_en_total", "transcripcion", "resto")
NOMBRES_FASES = {"separacion_mdx": "MDX", "separacion_demucs": "Demucs", "pulso_en_total": "beats",
                 "transcripcion": "transcr.", "resto": "rest", "total": "total"}


def fases_de_diag(diag):
    """Roadmap A5: (seconds per phase, estimated?) of one song. From 0.9.2 the program saves 'fases_s'; for older
    runs they are worked out from 'tiempos_s' (its steps): the MDX step also holds the wait for the beats, which run
    alongside it, and Demucs' own transcription is taken to cost what MDX's did (both are inside 'separacion_auto').
    (None, None) without times."""
    f = diag.get("fases_s")
    if f and f.get("total"):
        return {k: float(f.get(k) or 0.0) for k in FASES_A5 + ("total", "pulso")}, False
    t = diag.get("tiempos_s") or {}
    if not t.get("total"):
        return None, None
    auto = float(t.get("separacion_auto") or 0.0)
    trans = float(t.get("transcribir") or 0.0)
    motivo = (diag.get("separacion_auto") or {}).get("motivo")
    trans_d = 0.0 if not auto or motivo in ("demucs_sin_bajo", "error") else min(trans, auto)
    sep = float(t.get("separar_bajo_y_beats") or 0.0) + float(t.get("separar_por_canal") or 0.0)
    demucs_solo = not auto and str(diag.get("modelo_separacion") or "").endswith(".yaml")
    f = {"separacion_mdx": 0.0 if demucs_solo else sep, "separacion_demucs": sep if demucs_solo else auto - trans_d,
         "pulso_en_total": float(t.get("beats_y_compases") or 0.0), "transcripcion": trans + trans_d,
         "total": float(t["total"]), "pulso": None}
    f["resto"] = max(0.0, f["total"] - sum(f[k] for k in FASES_A5[:-1]))
    return f, True


def totales_fases(filas):
    """Mean and median of each phase over the songs that have times (A5)."""
    fs = [(f["phases"], f.get("phases_estimated")) for f in filas if f.get("phases")]
    if not fs:
        return {}
    t = {"phases_songs": len(fs), "phases_estimated": sum(1 for _, e in fs if e)}
    for k in FASES_A5 + ("total",):
        v = [x[k] for x, _ in fs]
        t[f"phase_{k}_mean"] = round(float(np.mean(v)), 1)
        t[f"phase_{k}_median"] = round(float(np.median(v)), 1)
    pul = [x["pulso"] for x, _ in fs if x.get("pulso") is not None]
    if pul:
        t["phase_pulso_mean"] = round(float(np.mean(pul)), 1)
    return t


def texto_fases_banco(t):
    if not t.get("phases_songs"):
        return "no times in this run"
    tot = t["phase_total_mean"] or 1.0
    partes = [f"{NOMBRES_FASES[k]} {t[f'phase_{k}_mean']:.0f} s / {t[f'phase_{k}_median']:.0f} s "
              f"({100 * t[f'phase_{k}_mean'] / tot:.0f} %)" for k in FASES_A5]
    txt = (f"mean / median over {t['phases_songs']} songs: " + " | ".join(partes)
           + f" | total {t['phase_total_mean']:.0f} s / {t['phase_total_median']:.0f} s")
    if t.get("phase_pulso_mean") is not None:
        txt += f"\n    beats on their own {t['phase_pulso_mean']:.0f} s (alongside the MDX separation)"
    if t.get("phases_estimated"):
        txt += (f"\n    ({t['phases_estimated']} songs estimated from an older run's steps: MDX includes the wait "
                "for the beats, Demucs' transcription taken as long as MDX's)")
    return txt


def _fases_de(origen):
    """(label, [(song, phases, estimated, gpu)], batch-log lines) from a results JSON (a label in datos/results or
    a path) or an output folder (its diagnostico.json files and registro_*.txt)."""
    p = Path(origen)
    if not p.exists() and (DATOS / "results" / f"{origen}.json").exists():
        p = DATOS / "results" / f"{origen}.json"
    if not p.exists() and (DATOS / "outputs" / origen).is_dir():
        p = DATOS / "outputs" / origen
    if not p.exists():
        raise SystemExit(f"Not found: {origen} (a run folder in datos/outputs, or a result in datos/results)")
    canciones, registro = [], []
    if p.is_file():
        res = json.loads(p.read_text(encoding="utf-8"))
        for f in res.get("songs", []):
            if f.get("missing"):
                continue
            fa, est = fases_de_diag(f.get("diag") or {})
            canciones.append((f["song"], fa, est, (f.get("diag") or {}).get("gpu")))
        salida = Path(res.get("output") or "")
        etiqueta = res.get("label") or p.stem
    else:
        for d in sorted(p.glob("*/diagnostico.json")):
            diag = json.loads(d.read_text(encoding="utf-8"))
            fa, est = fases_de_diag(diag)
            canciones.append((d.parent.name, fa, est, diag.get("gpu")))
        salida, etiqueta = p, p.name
    if salida.is_dir():
        for reg in sorted(salida.glob("registro_*.txt")) + sorted(salida.glob("log_*.txt")):
            registro += [l.strip() for l in reg.read_text(encoding="utf-8", errors="replace").splitlines()
                         if re.match(r"\[\d+/\d+\] ", l.strip())]
    return etiqueta, canciones, registro


def cmd_times(a):
    """A5: how long each phase takes, per song and in total, from runs already made (no audio). With two runs,
    the second against the first (CPU against GPU, say)."""
    corridas = []
    for origen in [a.output] + ([a.other] if a.other else []):
        etiqueta, canciones, registro = _fases_de(origen)
        filas = [{"phases": fa, "phases_estimated": e} for _, fa, e, _ in canciones]
        t = totales_fases(filas)
        corridas.append((etiqueta, canciones, t))
        print(f"\n== {etiqueta}: {len(canciones)} songs")
        print(f"{'song':34s} " + " ".join(f"{NOMBRES_FASES[k]:>9s}" for k in FASES_A5 + ("total",)) + "  gpu")
        for nombre, fa, est, gpu in canciones:
            if not fa:
                print(f"{nombre[:34]:34s}  (no times)")
                continue
            print(f"{nombre[:34]:34s} " + " ".join(f"{fa[k]:9.0f}" for k in FASES_A5 + ("total",))
                  + ("  ~" if est else "") + (f"  {(gpu or {}).get('usada', '-')}" if gpu else ""))
        print("Time per phase (A5): " + texto_fases_banco(t))
        segs = [float(m.group(1)) for l in registro for m in [re.search(r"\| (\d+) s", l)] if m]
        if segs:
            print(f"Batch log: {len(segs)} songs, mean {np.mean(segs):.0f} s, median {np.median(segs):.0f} s"
                  + (f" ({sum('[auto]' in l for l in registro)} with the full separation)" if registro else ""))
        if t.get("phases_songs"):
            tot = t["phase_total_mean"]
            for k in ("separacion_mdx", "separacion_demucs"):
                if t[f"phase_{k}_mean"]:
                    v = t[f"phase_{k}_mean"]
                    if k == "separacion_mdx" and t.get("phase_pulso_mean") is not None:
                        v = max(0.0, v - t["phase_pulso_mean"])     # the beats would still take their own time
                    print(f"  If {NOMBRES_FASES[k]} took no time at all, a song would take {v:.0f} s "
                          f"less: at most {100 * v / tot:.0f} % faster")
            print("  (the beats run alongside the MDX separation: when MDX gets faster, part of its time comes back "
                  "as waiting for the beats)")
    if len(corridas) == 2:
        (ea, _, ta), (eb, _, tb) = corridas
        if ta.get("phases_songs") and tb.get("phases_songs"):
            print(f"\n== {eb} against {ea} (means)")
            for k in FASES_A5 + ("total",):
                va, vb = ta[f"phase_{k}_mean"], tb[f"phase_{k}_mean"]
                print(f"  {NOMBRES_FASES[k]:9s} {va:7.0f} s -> {vb:7.0f} s"
                      + (f"  ({100 * (vb - va) / va:+.0f} %)" if va else ""))


# Development against validation (Banco 2), written before seeing any validation data (12-12-2026). The spread of the
# score between songs is about 12 points (development bench); with 20 and ~50 songs the standard error of the difference
# of the two means is about 12 x sqrt(1/20 + 1/50) = 3.2 points, so the choice of songs alone moves the difference up to
# ~6 points (2 SE) either way. The 20 songs were also used to choose defaults (B6 costs, B8 thresholds, the C# prior,
# B11b), which may make them look 1-2 points better than songs never looked at. Rule: difference = validation -
# development; normal if it is within 2 SE (computed from the two sets' per-song spread) of DIFERENCIA_ESPERADA. Below that
# band: probable overfitting to the development songs (look at what was tuned on them). Above it: the development songs are
# harder than the rest of the disc (they were chosen to cover hard cases), not a problem. A change that wins in development
# confirms in validation if it moves the validation total the same way (rule 6), whatever the gap between the sets.
DIFERENCIA_ESPERADA = -1.5
DIFERENCIA_SE = 2.0
COLUMNAS_TOTAL = ("score", "notes_f", "onsets_f", "string_fret", "bars_f", "techniques", "repeated_recall")


def puntuar_conjunto(refs, output):
    """The evaluate rows of some references against an output folder, and the version that made it."""
    filas, version = [], None
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        carpeta = buscar_carpeta(ref, output)
        if carpeta is None:
            motivo = motivo_ausente(ref, output)
            print(f"  {ref['song']}: not found in {output}" + (f"\n    {motivo}" if motivo else ""))
            filas.append({"song": ref["song"], "missing": True, "why": motivo})
            continue
        proyecto, xml, diag = carpeta_cancion(carpeta)
        version = version or diag.get("version")
        pad = silencio_inicial(carpeta, diag)
        notas, compases, _ = leer_xml(xml, pad)
        offsets, cents = afinacion_xml(xml)
        ref_cents = cents_de_referencia(ref)
        afin = {"tuning_ref": nombre_afinacion(ref.get("tuning")) if ref.get("tuning") is not None else None,
                "tuning_est": nombre_afinacion(offsets), "cents_ref": round(ref_cents), "cents_est": round(cents),
                "onset_detector": (diag.get("transcripcion") or {}).get("detector_ataques", "librosa")}
        filas.append({"song": ref["song"], "folder": carpeta.name, **afin,
                      **medir(ref, notas, compases[1:], diag, ref_cents, cents, offsets),
                      **secciones_de_salida(ref, proyecto, xml, pad, diag),
                      **dd_de_salida(ref, xml, pad),
                      **duraciones_de_salida(ref, notas, (cents - ref_cents) / 100.0),
                      # what the program saw (tuning candidates, onsets, levels...): enough to study a bad song
                      # from the results file alone, without sending its output folder
                      "diag": {k: diag.get(k) for k in DIAG_CLAVES if diag.get(k) is not None}})
        filas[-1]["phases"], filas[-1]["phases_estimated"] = fases_de_diag(diag)
    return filas, version


def totales_evaluate(filas):
    hechas = [f for f in filas if not f.get("missing")]
    total = {k: round(float(np.mean([f[k] for f in hechas if f.get(k) is not None])), 4)
             for k in COLUMNAS_TOTAL if any(f.get(k) is not None for f in hechas)}
    total["songs"], total["missing"] = len(hechas), len(filas) - len(hechas)
    # spread between songs (for the development/validation comparison)
    total["sd"] = {k: round(float(np.std([f[k] for f in hechas if f.get(k) is not None], ddof=1)), 4)
                   for k in COLUMNAS_TOTAL if sum(f.get(k) is not None for f in hechas) > 1}
    total.update(totales_tecnicas(hechas))
    total.update(totales_secciones(hechas))
    total.update(totales_dd(hechas))
    total.update(totales_muertas(hechas))
    total.update(totales_duraciones(hechas))
    total.update(totales_fases(hechas))
    return total


def lineas_total(total):
    """The total lines of evaluate that follow the table."""
    if any(total.get(f"{k}_marked") for k in TECNICAS_B2):
        print("Techniques (B2): " + texto_tecnicas(total))
    if total.get("sec_f2") is not None:
        print("Sections (A12): " + texto_secciones(total))
    if total.get("dd") is not None:
        print("Dynamic difficulty (B11b), official levels vs ours:\n    " + texto_dd(total))
    print("Dead notes (B3): " + texto_muertas(total))
    if total.get("dur_all"):
        print("Note durations (B14), end of our notes against the official ones (complete arrangement):\n    "
              + texto_duraciones(total))
    print("Time per phase (A5): " + texto_fases_banco(total))


def diferencia_conjuntos(dev, val):
    """Development against validation: each column, the difference (validation - development), its band of 2 standard
    errors and, for the score, the verdict of the rule written before the data (DIFERENCIA_ESPERADA)."""
    out, lineas = {}, []
    for k in COLUMNAS_TOTAL:
        if dev.get(k) is None or val.get(k) is None:
            continue
        sd_d, sd_v = (dev.get("sd") or {}).get(k), (val.get("sd") or {}).get(k)
        se = (float(np.sqrt(sd_d ** 2 / dev["songs"] + sd_v ** 2 / val["songs"]))
              if sd_d is not None and sd_v is not None and dev["songs"] and val["songs"] else None)
        esc = 100.0 if k == "score" else 1.0
        centro = DIFERENCIA_ESPERADA if k == "score" else 0.0
        d = val[k] - dev[k]
        fila = {"dev": dev[k], "validation": val[k], "diff": round(d, 4), "se": None if se is None else round(se, 4)}
        if se is not None:
            fila["band"] = [round(centro - DIFERENCIA_SE * se, 4), round(centro + DIFERENCIA_SE * se, 4)]
            fila["verdict"] = ("normal" if fila["band"][0] <= d <= fila["band"][1] else
                               "validation lower than normal: probable overfitting to the development songs"
                               if d < fila["band"][0] else
                               "validation higher than normal: the development songs are harder than the rest")
        out[k] = fila
        fmt = "{:6.1f}" if esc == 100.0 else "{:6.3f}"
        lineas.append(f"  {k:16} {fmt.format(dev[k])} {fmt.format(val[k])}  {d:+7.3f}"
                      + (f"   2 SE band [{fila['band'][0]:+.3f}, {fila['band'][1]:+.3f}]  {fila['verdict']}"
                         if se is not None else ""))
    return out, lineas


def cmd_evaluate(a):
    """Scores an output folder: the development songs (song by song, as always) and, if the folder has validation songs
    (Banco 2) or --set asks for them, the validation total and its difference with development (rule 6: validation songs
    one by one only with --show-validation)."""
    conjunto = getattr(a, "set", None)
    ver = bool(getattr(a, "show_validation", False))
    if not a.output:      # the latest bench run
        # the latest run that processed something (a run that failed at once leaves an empty folder)
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if any(d.glob("*/diagnostico.json"))),
                         key=lambda d: d.stat().st_mtime) if (DATOS / "outputs").is_dir() else []
        if not hechas_:
            raise SystemExit("No bench run to score yet (run medir.bat first).")
        a.output = str(hechas_[-1])
        a.label = a.label or hechas_[-1].name
    refs_d = sorted(dir_refs("dev").glob("*.json"))
    refs_v = sorted(dir_refs("validation").glob("*.json")) if dir_refs("validation").is_dir() else []
    if conjunto is None:       # development, and validation if the run has any of its songs
        hay_v = any(buscar_carpeta(json.loads(r.read_text(encoding="utf-8")), a.output) for r in refs_v)
        conjuntos = ["dev"] + (["validation"] if hay_v else [])
    else:
        conjuntos = {"dev": ["dev"], "validation": ["validation"], "both": ["dev", "validation"]}[conjunto]
    if "dev" in conjuntos and not refs_d:
        raise SystemExit(f"No references in {dir_refs('dev')} (see 'reference' and 'synthetic').")
    if "validation" in conjuntos and not refs_v:
        raise SystemExit(f"No validation set in {dir_refs('validation')}: run preparar.bat (banco.py prepare) first.")
    etiqueta, total_d, total_v = a.label, None, None
    if "dev" in conjuntos:
        filas, version = puntuar_conjunto(refs_d, a.output)
        total_d = totales_evaluate(filas)
        etiqueta = etiqueta or version or "sin-version"
        res = {"label": etiqueta, "version": version, "output": str(Path(a.output).resolve()), "set": "dev",
               "total": total_d, "songs": filas}
        destino = DATOS / "results" / f"{etiqueta}.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        tabla(filas)
        print(f"\nTOTAL {etiqueta}: score {total_d.get('score', 0):.1f} over {total_d['songs']} songs"
              + (f" ({total_d['missing']} missing)" if total_d["missing"] else "") + f"  -> {destino}")
        lineas_total(total_d)
    if "validation" in conjuntos:
        print("\n" + "=" * 100 + "\nVALIDATION SET (Banco 2, " + str(len(refs_v)) + " songs): "
              + ("song by song" if ver else "totals only (committee rule 6); song by song with --show-validation")
              + "\n" + "=" * 100)
        salida = sys.stdout
        if not ver:
            sys.stdout = SoloTotales(salida, nombres_validacion())
        try:
            filas_v, version_v = puntuar_conjunto(refs_v, a.output)
        finally:
            sys.stdout = salida
        total_v = totales_evaluate(filas_v)
        etiqueta = etiqueta or version_v or "sin-version"
        res = {"label": etiqueta, "version": version_v, "output": str(Path(a.output).resolve()), "set": "validation",
               "total": total_v, "songs": filas_v}
        destino = DATOS / "results" / f"{etiqueta}-validation.json"
        destino.parent.mkdir(parents=True, exist_ok=True)
        destino.write_text(json.dumps(res if ver else sin_canciones(res), ensure_ascii=False, indent=1), encoding="utf-8")
        if ver:
            tabla(filas_v)
        faltan = [f["song"] for f in filas_v if f.get("missing")]
        print(f"\nTOTAL {etiqueta} VALIDATION: score {total_v.get('score', 0):.1f} over {total_v['songs']} songs"
              + (f" ({len(faltan)} missing: {'; '.join(faltan)})" if faltan else "") + f"  -> {destino}")
        lineas_total(total_v)
        if total_d is None and (DATOS / "results" / f"{etiqueta}.json").exists():
            total_d = json.loads((DATOS / "results" / f"{etiqueta}.json").read_text(encoding="utf-8")).get("total")
        if total_d and total_v.get("songs"):
            dif, lineas = diferencia_conjuntos(total_d, total_v)
            print(f"\nDevelopment ({total_d['songs']} songs) against validation ({total_v['songs']} songs): validation - "
                  f"development, band of 2 standard errors (score centred on {DIFERENCIA_ESPERADA:+.1f}: the rule written "
                  "before the data, see DIFERENCIA_ESPERADA)")
            print(f"  {'column':16} {'dev':>6} {'valid.':>6}  {'diff':>7}")
            for l in lineas:
                print(l)
            res = json.loads(destino.read_text(encoding="utf-8"))
            res["dev_vs_validation"] = dif
            destino.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")


def secciones_de_salida(ref, proyecto, xml, pad, diag):
    """Section columns (A12) of one of our songs: its XML's sections and its project's preview start."""
    ref_secs = secciones_de_referencia(ref)
    if not ref_secs:
        return {}
    pr = json.loads(Path(proyecto).read_text(encoding="utf-8"))
    preview = pr.get("AudioPreviewStartTime")
    out = medir_secciones(ref_secs, ref, leer_secciones(xml, pad), float(preview) - pad if preview is not None else None)
    out["sections_mode"] = "named" if (diag.get("frases") or {}).get("por_secciones") else "fixed"
    return out


def tabla(filas):
    cols = [("score", "score", "{:5.1f}"), ("notes_f", "notes", "{:5.3f}"), ("onsets_f", "onset", "{:5.3f}"),
            ("string_fret", "str/fr", "{:6.3f}"), ("bars_f", "bars", "{:5.3f}"), ("techniques", "tech", "{:5.3f}"),
            ("repeated_recall", "repeat", "{:6.3f}"), ("slide_p", "sl.P", "{:5.2f}"), ("slide_r", "sl.R", "{:5.2f}"),
            ("sec_f2", "sec", "{:5.2f}"), ("chorus_r", "chor", "{:5.2f}"), ("dd", "dd", "{:5.1f}"),
            ("dead_ref", "mu.ref", "{:6d}"), ("dead_p", "mu.P", "{:5.2f}"), ("dead_r", "mu.R", "{:5.2f}"),
            ("dur_long_med_b", "du.L", "{:5.2f}"), ("dur_extra_share", "du+", "{:5.2f}")]
    afin = lambda f: ("" if f.get("tuning_ref") in (None, f.get("tuning_est"))
                      else f"  tuning {f.get('tuning_est')} (official {f.get('tuning_ref')})")
    ancho = max([len(f["song"]) for f in filas] + [4])
    print(f"{'song':<{ancho}}  " + "  ".join(f"{t:>6}" for _, t, _ in cols))
    for f in filas:
        if f.get("missing"):
            print(f"{f['song']:<{ancho}}  (missing)")
            continue
        print(f"{f['song']:<{ancho}}  " + "  ".join(
            f"{(fmt.format(f[k]) if f.get(k) is not None else '-'):>6}" for k, _, fmt in cols) + afin(f))


def cmd_compare(a):
    A, B = (json.loads(Path(x).read_text(encoding="utf-8")) for x in (a.a, a.b))
    pb = {f["song"]: f for f in B["songs"]}
    print(f"{'song':<40} {A['label']:>10} {B['label']:>10}   diff")
    for f in A["songs"]:
        g = pb.get(f["song"])
        if f.get("missing") or not g or g.get("missing"):
            continue
        d = g["score"] - f["score"]
        print(f"{f['song'][:40]:<40} {f['score']:>10.1f} {g['score']:>10.1f}  {d:+6.1f}" + ("  <--" if abs(d) >= 3 else ""))
    print(f"{'TOTAL':<40} {A['total']['score']:>10.1f} {B['total']['score']:>10.1f}  "
          f"{B['total']['score'] - A['total']['score']:+6.1f}")


def pares_de_carpetas(a, b):
    """[(name, folder in a, folder in b)]: two song folders, or the songs two output folders share (by folder name)."""
    a, b = Path(a), Path(b)
    if (a / "diagnostico.json").exists() and (b / "diagnostico.json").exists():
        return [(a.name, a, b)]
    nombres = sorted({d.parent.name for d in a.glob("*/diagnostico.json")} & {d.parent.name for d in b.glob("*/diagnostico.json")})
    return [(n, a / n, b / n) for n in nombres]


def diferencia_db(x, y):
    """How far apart two signals are, in dB below the first (None: identical)."""
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    d = float(np.sqrt(np.mean((x - y) ** 2)))
    if d == 0.0:
        return None
    return round(20 * float(np.log10(d / max(float(np.sqrt(np.mean(x ** 2))), 1e-12))), 1)


def cmd_same(a):
    """Two runs of the same songs, against each other (A2, the Demucs seed): the separation each one kept, the seed, the
    stems the runs kept (difference in dB) and the notes of the bass XML (F, onset within 50 ms and the same pitch). With
    the seed, both runs should give identical stems and F 1.000; without it, Demucs gave F 0.77-0.79 (A5)."""
    import soundfile as sf
    pares = pares_de_carpetas(a.a, a.b)
    if not pares:
        raise SystemExit(f"No song is in both {a.a} and {a.b}.")
    iguales = 0
    for nombre, x, y in pares:
        filas, pads, compases = [], [], []
        for carpeta in (x, y):
            _, xml, diag = carpeta_cancion(carpeta)
            pads.append(silencio_inicial(carpeta, diag))
            notas, barras, _ = leer_xml(xml, pads[-1])
            filas.append((notas, diag))
            compases.append(barras)
        (nx, dx), (ny, dy) = filas
        ok = len(emparejar(nx, ny, TOL_NOTA, lambda r, e: r["midi"] == e["midi"]))
        f = f1(len(nx), len(ny), ok)
        sep = lambda d: ("Demucs" if str(d.get("modelo_separacion", "")).endswith(".yaml") else "MDX")
        semilla = lambda d: ("seed " + str(d["demucs_semilla"]) if d.get("demucs_semilla") is not None
                             else "no seed" if "demucs_semilla" in d else "seed not recorded (before A2)")
        print(f"{nombre}\n  kept: {sep(dx)} / {sep(dy)}   Demucs: {semilla(dx)} / {semilla(dy)}\n"
              f"  notes: {len(nx)} / {len(ny)}, F {f:.3f}")
        if pads[0] != pads[1]:             # L2: the same song with another lead-in silence, that silence aside
            clave = lambda n: (n["midi"], n["string"], n["fret"], n["techniques"])
            iguales_n = len(nx) == len(ny) and all(clave(p) == clave(q) for p, q in zip(nx, ny))
            lejos = lambda p, q: max((abs(i - j) for i, j in zip(p, q)), default=0.0) * 1000 if len(p) == len(q) else None
            ms = lejos([n["t"] for n in nx], [n["t"] for n in ny]), lejos(*compases)
            print(f"  lead-in silence: {pads[0]:.3f} / {pads[1]:.3f} s; first note at {nx[0]['t'] + pads[0]:.3f} / "
                  f"{ny[0]['t'] + pads[1]:.3f} s\n  without it: pitch, string, fret and techniques "
                  + ("identical" if iguales_n else "DIFFERENT") + "; largest time difference: notes "
                  + " and bars ".join("not the same number" if m is None else f"{m:.1f} ms" for m in ms))
        stems = sorted({p.name for p in (x / "stems").glob("*.ogg")} & {p.name for p in (y / "stems").glob("*.ogg")}) \
            if (x / "stems").is_dir() and (y / "stems").is_dir() else []
        distintos = 0
        for st in stems:
            sa, _ = sf.read(str(x / "stems" / st))
            sb, _ = sf.read(str(y / "stems" / st))
            d = diferencia_db(sa, sb)
            distintos += d is not None
            print(f"  stem {st:28} " + ("identical" if d is None else f"differs: {d:+.1f} dB"))
        if not stems:
            print("  (no stems kept in both: run with --keep-stems to compare them)")
        iguales += f == 1.0 and len(nx) == len(ny) and not distintos
    print(f"\n{iguales} of {len(pares)} songs identical in both runs (same notes and stems).")


# ---------------------------------------------------------------- B5: Basic Pitch, the diagnostic of rule 5 (phase B1)
# Basic Pitch (Spotify, Apache-2.0): a small note model (nmp.onnx, 230 KB) that runs with the onnxruntime auto-cdlc already
# has. Its package asks for TensorFlow on Python >= 3.11, so the bench takes only its code and model out of the published
# wheel (into datos/basic-pitch, with its LICENSE and NOTICE) and runs it with ONNX. Development tool only: the program
# doesn't change.
BP_WHEEL = ("https://files.pythonhosted.org/packages/99/0e/3a36d22562daeb0ae3c78ac78da3f8dba96543c5576ed57d4acb8ddbab5b/"
            "basic_pitch-0.4.0-py2.py3-none-any.whl",
            "738adb503aae7fdfc7d1e1511aa0ce35052315f260a19531ef4c356708425db0")
# Basic Pitch's own note settings, with the bass range and a minimum length for sixteenths (written before the data)
BP_AJUSTES = {"onset": 0.5, "frame": 0.3, "min_ms": 58.0, "min_hz": 27.0, "max_hz": 420.0}
BP_VARIANTES = [("onset 0.3, frame 0.2", {"onset": 0.3, "frame": 0.2}),
                ("onset 0.7", {"onset": 0.7}),
                ("min 128 ms (its default)", {"min_ms": 127.7})]
BP_VENTANA = (-0.05, 0.10)     # where a note of ours looks for Basic Pitch's support, around its onset (s)
RANGO_BAJO = (23, 67)          # MIDI notes a bass part can have (low B of a 5-string to the 24th fret of G)
BP_NOTAS_GUARDADAS = 52         # Basic Pitch's pitches kept in basicpitch.npz: MIDI 21 (A0) to 72 (C5)
# Written before any bench data (13-12-2026). Rule 5: a measure separates if its AUC is >= 0.80 (or <= 0.20) on the
# development set; one session; if nothing separates, B5 closes without code. What each result would build:
#  1. "alone": Basic Pitch on the kept bass stem, reduced to one note at a time, has notes F >= ours + 0.03 (mean per
#     song, as notes_f) -> measure it as another transcriber of the whole song (an option, like B8's two separators).
#  2. "support": over our notes, Basic Pitch's activation at our pitch near our onset tells right notes (official note at
#     50 ms with the same sounding pitch) from wrong ones with AUC >= 0.80 -> an option that drops or fixes the notes
#     Basic Pitch doesn't hear.
#  3. "pitch": where our note has an official note at its onset but Basic Pitch's strongest pitch there is another one,
#     Basic Pitch has the official pitch at least twice as often as we do, and those notes are >= 2 % of ours -> an option
#     that takes Basic Pitch's pitch when they disagree.
#  4. "add": Basic Pitch's notes with no note of ours at 50 ms: their strength tells official notes from extra ones with
#     AUC >= 0.80 -> an option that adds them.
# Only BP_AJUSTES as they are decide (a variant that passes is a ceiling fitted to these songs). The validation set is
# looked at only to confirm (rule 6), in totals.
PUERTA_BP = {"auc": 0.80, "solo_mejora": 0.03, "tono_razon": 2.0, "tono_minimo": 0.02}


def auc_de(pos, neg):
    """Chance that a 'pos' value is higher than a 'neg' one (0.5: no separation; ties count half)."""
    if not pos or not neg:
        return None
    v = np.concatenate([np.asarray(pos, float), np.asarray(neg, float)])
    orden = v.argsort(kind="mergesort")
    rangos = np.empty(len(v))
    vs = v[orden]
    i = 0
    while i < len(vs):
        j = i
        while j + 1 < len(vs) and vs[j + 1] == vs[i]:
            j += 1
        rangos[orden[i:j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((rangos[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))


def separa(a):
    """Does an AUC separate, by rule 5?"""
    return a is not None and (a >= PUERTA_BP["auc"] or a <= 1 - PUERTA_BP["auc"])


def basic_pitch():
    """(basic_pitch.inference, basic_pitch.note_creation, path of nmp.onnx), from the published wheel kept in
    datos/basic-pitch (downloaded and checked the first time)."""
    import hashlib
    import types
    import urllib.request
    import zipfile
    destino = DATOS / "basic-pitch"
    modelo = destino / "basic_pitch" / "saved_models" / "icassp_2022" / "nmp.onnx"
    if not modelo.exists():
        destino.mkdir(parents=True, exist_ok=True)
        print("Downloading Basic Pitch 0.4.0 (Spotify, Apache-2.0) from PyPI, once...", flush=True)
        datos = urllib.request.urlopen(BP_WHEEL[0], timeout=120).read()
        if hashlib.sha256(datos).hexdigest() != BP_WHEEL[1]:
            raise SystemExit("The Basic Pitch wheel downloaded doesn't match its published checksum.")
        import io as _io
        with zipfile.ZipFile(_io.BytesIO(datos)) as z:
            for n in z.namelist():
                if n.startswith("basic_pitch/") or n.endswith(("/LICENSE", "/NOTICE")):
                    z.extract(n, destino)
    if "mir_eval" not in sys.modules:          # only used to make sounds of its output, which the bench doesn't
        sys.modules["mir_eval"] = types.ModuleType("mir_eval")
    if str(destino) not in sys.path:
        sys.path.insert(0, str(destino))
    import logging
    logging.getLogger().setLevel(logging.ERROR)   # its warnings about TensorFlow and TFLite not being installed
    import basic_pitch.inference as inf
    import basic_pitch.note_creation as nc
    return inf, nc, modelo


def stem_bajo(carpeta, diag):
    """The bass stem the song kept, from the stems the run saved (run --keep-stems): Demucs' or MDX's, and the one of the
    per-channel retry when there was one."""
    d = Path(carpeta) / "stems"
    if not d.is_dir():
        return None
    modelo = "demucs" if str(diag.get("modelo_separacion", "")).endswith(".yaml") else "mdx"
    cands = sorted(p for p in d.glob(f"{modelo}*_bass.ogg") if not p.name.endswith("_no_bass.ogg"))  # not MDX's rest
    canal = [p for p in cands if "_canal" in p.name]
    return (canal or cands or [None])[-1]


def salida_bp(carpeta, diag, forzar=False):
    """Basic Pitch's output (note and onset activations, frames x 88 from A0, and the time of each frame) on the kept bass
    stem of a song, kept in its folder as basicpitch.npz (seconds the first time, then read)."""
    cache = Path(carpeta) / "basicpitch.npz"
    stem = stem_bajo(carpeta, diag)
    if cache.exists() and not forzar:
        z = np.load(cache)
        # caches written before 13-12-2026 (noon) may hold MDX's no-bass stem: they don't say which stem they read
        if "stem" in z.files and stem is not None and str(z["stem"]) == stem.name:
            return {"note": z["note"].astype(np.float32), "onset": z["onset"].astype(np.float32), "times": z["times"]}
    if stem is None:
        return None
    inf, nc, modelo = basic_pitch()
    with contextlib.redirect_stdout(io.StringIO()):
        out = inf.run_inference(str(stem), inf.Model(str(modelo)))
    times = nc.model_frames_to_time(out["note"].shape[0])
    n_bp = BP_NOTAS_GUARDADAS          # only the low end (A0 to C5): the bass range and an octave of room
    np.savez_compressed(cache, note=out["note"][:, :n_bp].astype(np.float16),
                        onset=out["onset"][:, :n_bp].astype(np.float16), times=times.astype(np.float32),
                        stem=np.array(stem.name))
    return {"note": out["note"][:, :n_bp], "onset": out["onset"][:, :n_bp], "times": times}


def notas_bp(salida, ajustes):
    """Basic Pitch's note events with some settings: (all of them, one at a time), as {"t", "fin", "midi", "amp"}."""
    _, nc, _ = basic_pitch()
    ajustes = {**BP_AJUSTES, **ajustes}
    n = salida["note"]
    with contextlib.redirect_stdout(io.StringIO()):
        _, ev = nc.model_output_to_notes(
            {"note": n, "onset": salida["onset"], "contour": np.zeros((n.shape[0], 1), np.float32)},
            onset_thresh=ajustes["onset"], frame_thresh=ajustes["frame"], infer_onsets=True,
            min_note_len=max(1, int(round(ajustes["min_ms"] / 1000 * 22050 / 256))),
            min_freq=ajustes["min_hz"], max_freq=ajustes["max_hz"], include_pitch_bends=False, melodia_trick=True)
    todas = sorted(({"t": float(e[0]), "fin": float(e[1]), "midi": int(e[2]), "amp": float(e[3]), "techniques": []}
                    for e in ev), key=lambda x: x["t"])
    mono, grupo = [], []
    for x in todas + [None]:         # one note at a time: of the notes starting within 50 ms, the strongest
        if x is not None and grupo and x["t"] - grupo[0]["t"] <= TOL_NOTA:
            grupo.append(x)
            continue
        if grupo:
            mono.append(max(grupo, key=lambda g: g["amp"]))
        grupo = [x] if x is not None else []
    return todas, mono


def activacion(salida, t, midi):
    """Basic Pitch's highest note activation at a MIDI pitch (sounding, A440) around a time (BP_VENTANA)."""
    k = int(round(midi)) - 21
    if not 0 <= k < salida["note"].shape[1]:
        return 0.0
    ts = salida["times"]
    sel = (ts >= t + BP_VENTANA[0]) & (ts <= t + BP_VENTANA[1])
    return float(salida["note"][sel, k].max()) if sel.any() else 0.0


def tono_bp(salida, t):
    """Basic Pitch's strongest pitch in the bass range around a time, and its activation (None under the frame threshold)."""
    ts = salida["times"]
    sel = (ts >= t + BP_VENTANA[0]) & (ts <= t + BP_VENTANA[1])
    if not sel.any():
        return None
    a, b = RANGO_BAJO[0] - 21, RANGO_BAJO[1] - 21 + 1
    m = salida["note"][sel, a:b].max(axis=0)
    k = int(m.argmax())
    return (k + RANGO_BAJO[0]) if m[k] >= BP_AJUSTES["frame"] else None


def cmd_basicpitch(a):
    """B5 / phase B1: does Basic Pitch hear what pYIN and CREPE miss? Rule 5's diagnostic, on the bass stems a run kept
    (run --keep-stems): Basic Pitch alone against the official notes and ours, and whether it separates our right notes
    from our wrong ones, fixes our pitches, or finds the notes we miss. Decides with PUERTA_BP, written before the data."""
    if not a.output:
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if any(d.glob("*/stems/*_bass.ogg"))),
                         key=lambda d: d.stat().st_mtime) if (DATOS / "outputs").is_dir() else []
        if not hechas_:
            raise SystemExit("No bench run with saved stems: measure with medir.bat first (it keeps them since Banco 2).")
        a.output = str(hechas_[-1])
    refs = sorted(dir_refs().glob("*.json"))
    if not refs:
        raise SystemExit(f"No references in {dir_refs()}.")
    print(f"Basic Pitch (B5, rule 5) on the bass stems of {a.output}; the first time about 10-30 s per song "
          f"(kept as basicpitch.npz in each song's folder)\n", flush=True)
    filas = []
    pos_s, neg_s, pos_o, neg_o, pos_a, neg_a = [], [], [], [], [], []
    desac = {"n": 0, "bp": 0, "ours": 0, "neither": 0, "ours_notes": 0}
    variantes = [("as written", {})] + BP_VARIANTES
    f_var = {n: [] for n, _ in variantes}
    t0 = time.time()
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        carpeta = buscar_carpeta(ref, a.output)
        if carpeta is None:
            print(f"  {ref['song']}: not in the run")
            continue
        proyecto, xml, diag = carpeta_cancion(carpeta)
        salida = salida_bp(carpeta, diag, a.force)
        if salida is None:
            print(f"  {ref['song']}: no saved bass stem (stems/): measure again with medir.bat")
            continue
        pad = silencio_inicial(carpeta, diag)
        notas, _, _ = leer_xml(xml, pad)
        _, est_cents = afinacion_xml(xml)
        ref_cents = cents_de_referencia(ref)
        rn = ref["notes"]
        if not rn:
            continue
        lo, hi = rn[0]["t"] - 1.0, rn[-1]["t"] + 1.0
        notas = [n for n in notas if lo <= n["t"] <= hi]
        suena = lambda x, cents: x["midi"] + cents / 100.0          # sounding pitch, in semitones from A440
        misma = lambda cents: (lambda rr, e: "dead" in rr["techniques"] and "dead" in e["techniques"]
                               or abs(suena(e, cents) - suena(rr, ref_cents)) < 0.5)
        f_nuestra = f1(len(rn), len(notas), len(emparejar(rn, notas, TOL_NOTA, misma(est_cents))))
        fila = {"song": ref["song"], "ref_notes": len(rn), "est_notes": len(notas), "ours_f": round(f_nuestra, 4)}
        for nombre, aj in variantes:
            todas, mono = notas_bp(salida, aj)
            mono = [n for n in mono if lo <= n["t"] <= hi]
            f = f1(len(rn), len(mono), len(emparejar(rn, mono, TOL_NOTA, misma(0.0))))
            f_var[nombre].append(f)
            if nombre == "as written":
                fila["bp_f"] = round(f, 4)
                fila["bp_notes"] = len(mono)
                fila["bp_poly_f"] = round(f1(len(rn), len([n for n in todas if lo <= n["t"] <= hi]),
                                             len(emparejar(rn, [n for n in todas if lo <= n["t"] <= hi], TOL_NOTA,
                                                           misma(0.0)))), 4)
                bp_mono = mono
        # 2. support: our notes, right or wrong, and Basic Pitch's activation at our pitch
        bien = {j for _, j in emparejar(rn, notas, TOL_NOTA, misma(est_cents))}
        ps, ns, po, no_ = [], [], [], []
        for j, e in enumerate(notas):
            if "dead" in e["techniques"]:
                continue
            p = suena(e, est_cents)
            v = activacion(salida, e["t"], p)
            vo = max(v, activacion(salida, e["t"], p - 12), activacion(salida, e["t"], p + 12))
            (ps if j in bien else ns).append(v)
            (po if j in bien else no_).append(vo)
        pos_s += ps; neg_s += ns; pos_o += po; neg_o += no_
        fila["auc_support"] = None if auc_de(ps, ns) is None else round(auc_de(ps, ns), 3)
        # 3. pitch: our notes with an official note at their onset, where Basic Pitch hears another pitch
        n_d = {"n": 0, "bp": 0, "ours": 0}
        for i, j in emparejar(rn, notas, TOL_NOTA):
            e = notas[j]
            if "dead" in e["techniques"]:
                continue
            tb = tono_bp(salida, e["t"])
            nuestro = int(round(suena(e, est_cents)))
            if tb is None or tb == nuestro:
                continue
            oficial = suena(rn[i], ref_cents)
            n_d["n"] += 1
            n_d["bp"] += abs(tb - oficial) < 0.5
            n_d["ours"] += abs(nuestro - oficial) < 0.5
        for k in ("n", "bp", "ours"):
            desac[k] += n_d[k]
        desac["neither"] += n_d["n"] - n_d["bp"] - n_d["ours"]
        desac["ours_notes"] += len(notas)
        fila.update({"pitch_disagree": n_d["n"], "pitch_bp_right": n_d["bp"], "pitch_ours_right": n_d["ours"]})
        # 4. add: Basic Pitch's notes with no note of ours near them, official or not
        ts_n = np.array([e["t"] for e in notas]) if notas else np.zeros(0)
        solo_bp = [x for x in bp_mono if not (np.abs(ts_n - x["t"]) <= TOL_NOTA).any()]
        oficiales = {j for _, j in emparejar(rn, solo_bp, TOL_NOTA, misma(0.0))}
        pa = [x["amp"] for j, x in enumerate(solo_bp) if j in oficiales]
        na = [x["amp"] for j, x in enumerate(solo_bp) if j not in oficiales]
        pos_a += pa; neg_a += na
        fila.update({"bp_only": len(solo_bp), "bp_only_official": len(pa),
                     "auc_add": None if auc_de(pa, na) is None else round(auc_de(pa, na), 3)})
        filas.append(fila)
        print(f"  {ref['song'][:38]:38} notes F ours {fila['ours_f']:.3f}  BP {fila['bp_f']:.3f} (poly {fila['bp_poly_f']:.3f})"
              f"  AUC support {fila['auc_support'] if fila['auc_support'] is not None else '-'}"
              f"  pitch disagree {n_d['n']} (BP right {n_d['bp']}, ours {n_d['ours']})"
              f"  BP only {len(solo_bp)} ({len(pa)} official, AUC {fila['auc_add'] if fila['auc_add'] is not None else '-'})",
              flush=True)
    if not filas:
        raise SystemExit("No song could be measured.")
    media = lambda k: float(np.mean([f[k] for f in filas]))
    tot = {"songs": len(filas), "ours_f": round(media("ours_f"), 4), "bp_f": round(media("bp_f"), 4),
           "bp_poly_f": round(media("bp_poly_f"), 4),
           "variants_bp_f": {n: round(float(np.mean(v)), 4) for n, v in f_var.items()},
           "auc_support": auc_de(pos_s, neg_s), "auc_support_octave": auc_de(pos_o, neg_o),
           "support_right": len(pos_s), "support_wrong": len(neg_s),
           "pitch": desac, "auc_add": auc_de(pos_a, neg_a), "add_official": len(pos_a), "add_extra": len(neg_a)}
    r3 = lambda x: "-" if x is None else f"{x:.3f}"
    print(f"\nTOTAL over {len(filas)} songs ({time.time() - t0:.0f} s)")
    print(f"  1. Basic Pitch alone, one note at a time: notes F {tot['bp_f']:.3f} against ours {tot['ours_f']:.3f} "
          f"({tot['bp_f'] - tot['ours_f']:+.3f}; all its notes: {tot['bp_poly_f']:.3f}); variants: "
          + ", ".join(f"{n} {v:.3f}" for n, v in tot["variants_bp_f"].items() if n != "as written"))
    print(f"  2. Support for our notes: AUC {r3(tot['auc_support'])} (octave allowed {r3(tot['auc_support_octave'])}) on "
          f"{len(pos_s)} right and {len(neg_s)} wrong notes of ours")
    print(f"  3. Pitch where we disagree with Basic Pitch at an official onset: {desac['n']} notes "
          f"({desac['n'] / max(desac['ours_notes'], 1):.1%} of ours): BP right {desac['bp']}, ours right {desac['ours']}, "
          f"neither {desac['neither']}")
    print(f"  4. Notes only Basic Pitch has: {len(pos_a) + len(neg_a)}, {len(pos_a)} of them official; AUC of their strength "
          f"{r3(tot['auc_add'])}")
    dec = {"alone": tot["bp_f"] - tot["ours_f"] >= PUERTA_BP["solo_mejora"],
           "support": separa(tot["auc_support"]),
           "pitch": desac["bp"] >= PUERTA_BP["tono_razon"] * max(desac["ours"], 1)
                    and desac["n"] / max(desac["ours_notes"], 1) >= PUERTA_BP["tono_minimo"],
           "add": separa(tot["auc_add"])}
    tot["decisions"] = dec
    print("\nDecisions (PUERTA_BP, written before the data; only the settings as written count):")
    textos = {"alone": f"Basic Pitch as another transcriber: notes F >= ours + {PUERTA_BP['solo_mejora']}",
              "support": f"drop/fix the notes Basic Pitch doesn't hear: AUC >= {PUERTA_BP['auc']}",
              "pitch": f"Basic Pitch's pitch when we disagree: BP right >= {PUERTA_BP['tono_razon']:g}x ours and >= "
                       f"{PUERTA_BP['tono_minimo']:.0%} of our notes",
              "add": f"add Basic Pitch's notes we miss: AUC >= {PUERTA_BP['auc']}"}
    for k, t in textos.items():
        print(f"  {'BUILD' if dec[k] else 'no   '}  {t}")
    if not any(dec.values()):
        print("  -> Nothing separates: by rule 5, B5 closes without code.")
    destino = ruta_resultado(a.label or f"basicpitch-{Path(a.output).name}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"output": str(Path(a.output).resolve()), "settings": BP_AJUSTES, "gate": PUERTA_BP,
                                   "total": tot, "songs": filas}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n-> {destino}")


# ---------------------------------------------------------------- B15: long notes split in two (phase B2, rule 5)
# The lesson of B14: many official long notes end up short in our charts, probably because the transcription cuts them in
# two (a kick bleeding into the bass stem, or a swell of the string, read as a new pluck of the same note). B15 would
# join two notes of ours in a row with the same pitch when the second one isn't a real pluck. Rule 5's diagnostic first,
# on a run with saved stems: nothing is separated or transcribed again (the bass stem and Demucs' drums stem are read).
#
# Pairs: two notes of ours in a row (no note between them), same sounding pitch, the second at most B15_HUECO_S after the
# first, neither a dead note. Labels against the official chart:
#   split  (would join): no official note at the second one's onset (50 ms, any pitch): it is an extra note. "covered" if,
#          besides, an official note with that pitch at the first one's onset rings (onset + sustain) past it.
#   real   (must stay):  the second one matches an official note (50 ms and the same sounding pitch).
#   other pairs (an official note at the onset with another pitch) are left out.
# Measures of each pair (the key ones decide; the rest are data):
#   rise_db            KEY. Bass stem under 400 Hz (as partir_reataques): the biggest rise in dB of the loudness at the
#                      second onset (-20/+30 ms), the next 30 ms against the previous 40 ms. A real pluck should rise.
#   bass_minus_rest_db KEY. rise_db minus the same rise in the drums stem under 150 Hz (Demucs' drums; without it, MDX's
#                      no-bass stem): a kick bleeding into the bass rises in both.
#   rest_rise_db, decay_db (the first note's peak minus the lowest level just before the second), gap_beats, metric (0 on
#   the beat, 1 the eighth, 2 the sixteenth, 3 off the grid; our own beats) and first_beats (how long the first one is).
# Written before any bench data (13-12-2026). On the development set, B15 is built (an option, measured as rule 2 and 6
# say) only if all hold:
#   1. size: the "split" pairs are >= 2 % of our notes, and removing every "split" second note (the ceiling of a perfect
#      rule) raises notes F (mean per song, as notes_f) by >= 0.01;
#   2. rule 5: rise_db or bass_minus_rest_db separates "split" from "real" with AUC >= 0.80 (or <= 0.20), pooled.
# Otherwise B15 closes without code. The validation set only confirms, in totals (rule 6).
# Measured 13-12-2026 (0.9.3-b2): size met (split 14.8 % of our notes, ceiling +0.055 notes F; validation 18.6 %, +0.067),
# but nothing separates: rise_db AUC 0.211 (validation 0.228), bass_minus_rest_db 0.540 (0.571); best data measure metric
# 0.753. B15 closed without code (rule 5).
PUERTA_B15 = {"auc": 0.80, "parte_min": 0.02, "techo_f": 0.01}
B15_HUECO_S = 1.0
B15_CLAVE = ("rise_db", "bass_minus_rest_db")
B15_DATO = ("rest_rise_db", "decay_db", "gap_beats", "metric", "first_beats")


def stem_resto(carpeta):
    """The drums stem of a run with saved stems (Demucs'; MDX's no-bass stem when there is no Demucs one)."""
    d = Path(carpeta) / "stems"
    if not d.is_dir():
        return None
    for patron in ("demucs*_drums.ogg", "mdx*_no_bass.ogg"):
        cands = sorted(d.glob(patron))
        sin_canal = [p for p in cands if "_canal" not in p.name]
        if cands:
            return (sin_canal or cands)[0]
    return None


B15_SR, B15_HOP = 22050, 64


def energia_db(ruta, corte_hz):
    """Loudness in dB (RMS of 512 samples every 64, after a low-pass at corte_hz) of a stem, at 22050 Hz."""
    import librosa
    import scipy.signal as ss
    y, _ = librosa.load(str(ruta), sr=B15_SR, mono=True)
    b, a_ = ss.butter(4, corte_hz / (B15_SR / 2), "low")
    rms = librosa.feature.rms(y=ss.filtfilt(b, a_, y), frame_length=512, hop_length=B15_HOP)[0]
    return librosa.amplitude_to_db(rms + 1e-9)


def subida_db(e, t, antes=0.04, despues=0.03, ventana=(-0.02, 0.03)):
    """The biggest rise of a loudness curve at instant t: over the frames from t-20 ms to t+30 ms, the loudest of the next
    30 ms minus the quietest of the previous 40 ms."""
    fps = B15_SR / B15_HOP
    w1, w2 = max(1, int(antes * fps)), max(1, int(despues * fps))
    i0, i1 = int(round((t + ventana[0]) * fps)), int(round((t + ventana[1]) * fps))
    mejor = None
    for i in range(max(w1, i0), min(len(e) - w2, i1) + 1):
        v = float(e[i:i + w2].max() - e[i - w1:i].min())
        mejor = v if mejor is None else max(mejor, v)
    return mejor


def nivel_metrico(beats, t):
    """0 on a beat, 1 on the eighth between beats, 2 on a sixteenth, 3 elsewhere (our own beats)."""
    if beats is None or len(beats) < 2:
        return None
    b = np.asarray(beats, dtype=float)
    i = int(np.clip(np.searchsorted(b, t, side="right") - 1, 0, len(b) - 2))
    f = (t - b[i]) / max(b[i + 1] - b[i], 1e-6) * 4          # in sixteenths
    k = int(round(f)) % 4
    if abs(f - round(f)) > 0.3:
        return 3
    return {0: 0, 2: 1}.get(k, 2)


def cmd_splits(a):
    """B15 / phase B2: are the long notes we split in two telling themselves apart from real repeated plucks? Rule 5's
    diagnostic on the bass and drums stems a run kept (run --keep-stems): pairs of notes of ours with the same pitch, labelled
    with the official chart, the share of our notes that are an extra second half, the ceiling of joining them, and whether
    the rise of the bass at the second onset (alone or against the drums) separates them. Decides with PUERTA_B15, written
    before the data."""
    if not a.output:
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if any(d.glob("*/stems/*_bass.ogg"))),
                         key=lambda d: d.stat().st_mtime) if (DATOS / "outputs").is_dir() else []
        if not hechas_:
            raise SystemExit("No bench run with saved stems: measure with medir.bat first (it keeps them since Banco 2).")
        a.output = str(hechas_[-1])
    refs = sorted(dir_refs().glob("*.json"))
    if not refs:
        raise SystemExit(f"No references in {dir_refs()}.")
    print(f"Long notes split in two (B15, rule 5) on {a.output}: pairs of notes of ours in a row with the same pitch, "
          f"at most {B15_HUECO_S:g} s apart; a few seconds per song (reads the bass and drums stems)\n", flush=True)
    medidas = B15_CLAVE + B15_DATO
    pos = {k: [] for k in medidas}
    neg = {k: [] for k in medidas}
    filas, detectores = [], {}
    t0 = time.time()
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        carpeta = buscar_carpeta(ref, a.output)
        if carpeta is None:
            print(f"  {ref['song']}: not in the run")
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        sb, sr_ = stem_bajo(carpeta, diag), stem_resto(carpeta)
        if sb is None:
            print(f"  {ref['song']}: no saved bass stem (stems/): measure again with medir.bat")
            continue
        det = (diag.get("transcripcion") or {}).get("detector_ataques", "?")
        detectores[det] = detectores.get(det, 0) + 1
        pad = silencio_inicial(carpeta, diag)
        notas, _, beats = leer_xml(xml, pad)
        _, est_cents = afinacion_xml(xml)
        ref_cents = cents_de_referencia(ref)
        oficial = xml_oficial(ref)
        rn = leer_xml(oficial, 0.0)[0] if oficial is not None else ref["notes"]   # with each note's sustain
        if not rn:
            continue
        lo, hi = rn[0]["t"] - 1.0, rn[-1]["t"] + 1.0
        notas = [n for n in notas if lo <= n["t"] <= hi]
        suena = lambda x, cents: x["midi"] + cents / 100.0
        misma = lambda rr, e: abs(suena(e, est_cents) - suena(rr, ref_cents)) < 0.5
        con_tono = {j: i for i, j in emparejar(rn, notas, TOL_NOTA,
                                               lambda rr, e: ("dead" in rr["techniques"] and "dead" in e["techniques"])
                                               or misma(rr, e))}
        con_ataque = {j for _, j in emparejar(rn, notas, TOL_NOTA)}
        f_antes = f1(len(rn), len(notas), len(con_tono))
        eb, er = energia_db(sb, 400.0), (energia_db(sr_, 150.0) if sr_ is not None else None)
        fps = B15_SR / B15_HOP
        fila = {"song": ref["song"], "notes": len(notas), "pairs": 0, "split": 0, "covered": 0, "real": 0, "other": 0}
        quitar = set()
        for j in range(len(notas) - 1):
            x, y_ = notas[j], notas[j + 1]
            if "dead" in x["techniques"] or "dead" in y_["techniques"] or y_["t"] - x["t"] <= 1e-3:
                continue
            if y_["t"] - x["t"] > B15_HUECO_S or abs(suena(x, est_cents) - suena(y_, est_cents)) >= 0.5:
                continue
            fila["pairs"] += 1
            if j + 1 in con_tono:
                clase = "real"
            elif j + 1 in con_ataque:
                fila["other"] += 1
                continue
            else:
                clase = "split"
                quitar.add(j + 1)
                i = con_tono.get(j)
                if i is not None and rn[i]["t"] + float(rn[i].get("sus") or 0.0) >= y_["t"] - TOL_NOTA:
                    fila["covered"] += 1
            fila[clase] += 1
            v = {"rise_db": subida_db(eb, y_["t"])}
            v["rest_rise_db"] = subida_db(er, y_["t"]) if er is not None else None
            v["bass_minus_rest_db"] = (None if v["rise_db"] is None or v["rest_rise_db"] is None
                                       else v["rise_db"] - v["rest_rise_db"])
            k0, k1 = int(round(x["t"] * fps)), int(round(y_["t"] * fps))
            if 0 <= k0 < k1 <= len(eb):
                pico = float(eb[k0:min(k1, k0 + int(0.15 * fps) + 1)].max())
                v["decay_db"] = pico - float(eb[max(k0, k1 - int(0.06 * fps)):k1 + 1].min())
            else:
                v["decay_db"] = None
            db = _duracion_beat(beats, x["t"])
            v["gap_beats"] = (y_["t"] - x["t"]) / db
            v["metric"] = nivel_metrico(beats, y_["t"])
            v["first_beats"] = (float(x.get("sus") or 0.0) or (y_["t"] - x["t"])) / db
            for k in medidas:
                if v.get(k) is not None:
                    (pos if clase == "split" else neg)[k].append(float(v[k]))
        resto = [n for j, n in enumerate(notas) if j not in quitar]
        ok = len(emparejar(rn, resto, TOL_NOTA, lambda rr, e: ("dead" in rr["techniques"] and "dead" in e["techniques"])
                           or misma(rr, e)))
        fila.update({"ref_notes": len(rn), "notes_f": round(f_antes, 4),
                     "notes_f_joined": round(f1(len(rn), len(resto), ok), 4),
                     "split_share": round(fila["split"] / max(len(notas), 1), 4),
                     "drums_stem": sr_.name if sr_ is not None else None})
        filas.append(fila)
        print(f"  {ref['song'][:38]:38} notes {len(notas):5}  same-pitch pairs {fila['pairs']:4}: split {fila['split']:4} "
              f"({fila['split_share']:5.1%} of ours; {fila['covered']} inside an official sustain), real {fila['real']:4}, "
              f"other {fila['other']:3}  notes F {fila['notes_f']:.3f} -> joined {fila['notes_f_joined']:.3f}", flush=True)
    if not filas:
        raise SystemExit("No song could be measured.")
    suma = lambda k: sum(f[k] for f in filas)
    media = lambda k: float(np.mean([f[k] for f in filas]))
    aucs = {k: auc_de(pos[k], neg[k]) for k in medidas}
    tot = {"songs": len(filas), "notes": suma("notes"), "pairs": suma("pairs"), "split": suma("split"),
           "covered": suma("covered"), "real": suma("real"), "other": suma("other"),
           "split_share": round(suma("split") / max(suma("notes"), 1), 4),
           "notes_f": round(media("notes_f"), 4), "notes_f_joined": round(media("notes_f_joined"), 4),
           "auc": {k: None if v is None else round(v, 3) for k, v in aucs.items()},
           "medians": {k: {"split": round(float(np.median(pos[k])), 3) if pos[k] else None,
                           "real": round(float(np.median(neg[k])), 3) if neg[k] else None} for k in medidas},
           "onset_detector": detectores}
    techo = tot["notes_f_joined"] - tot["notes_f"]
    print(f"\nTOTAL over {len(filas)} songs ({time.time() - t0:.0f} s; onset detector of the run: "
          + ", ".join(f"{k} {v}" for k, v in detectores.items()) + ")")
    print(f"  Same-pitch pairs {tot['pairs']}: split {tot['split']} ({tot['split_share']:.1%} of our {tot['notes']} notes; "
          f"{tot['covered']} inside an official sustain), real {tot['real']}, other {tot['other']}")
    print(f"  Ceiling of joining every split pair: notes F {tot['notes_f']:.3f} -> {tot['notes_f_joined']:.3f} ({techo:+.3f})")
    print("  Measures, split against real (AUC; median split / real):")
    r3 = lambda x: "-" if x is None else f"{x:.3f}"
    for k in medidas:
        m = tot["medians"][k]
        print(f"    {'KEY ' if k in B15_CLAVE else 'data'} {k:20} AUC {r3(aucs[k])}   {r3(m['split'])} / {r3(m['real'])}"
              f"   ({len(pos[k])} / {len(neg[k])})")
    g = PUERTA_B15
    dec = {"size": tot["split_share"] >= g["parte_min"] and techo >= g["techo_f"],
           "separates": any(a_ is not None and (a_ >= g["auc"] or a_ <= 1 - g["auc"])
                            for a_ in (aucs[k] for k in B15_CLAVE))}
    tot["decisions"] = dec
    print("\nDecisions (PUERTA_B15, written before the data):")
    print(f"  {'yes' if dec['size'] else 'no '}  size: split pairs >= {g['parte_min']:.0%} of our notes and ceiling >= "
          f"+{g['techo_f']} notes F")
    print(f"  {'yes' if dec['separates'] else 'no '}  rule 5: {' or '.join(B15_CLAVE)} with AUC >= {g['auc']} (or <= "
          f"{1 - g['auc']:.2f})")
    print("  -> " + ("BUILD B15 as an option (measure it: rules 2 and 6)." if all(dec.values())
                     else "B15 closes without code (rule 5)."))
    destino = ruta_resultado(a.label or f"splits-{Path(a.output).name}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"output": str(Path(a.output).resolve()), "gate": PUERTA_B15, "gap_s": B15_HUECO_S,
                                   "total": tot, "songs": filas}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n-> {destino}")


# ---------------------------------------------------------------- IDMT-SMT-Bass-Single-Track
def _clave(tag):
    return tag.split("}")[-1].lower()


def leer_idmt(ruta):
    """Notes of one IDMT annotation (XML; also a text table onset offset pitch string fret): dicts with t, end,
    midi, string (0 = lowest, worked out from pitch - fret when it can be) and fret."""
    ruta = Path(ruta)
    filas = []
    if ruta.suffix.lower() == ".xml":
        raiz = ET.parse(ruta).getroot()
        for e in raiz.iter():
            hijos = {_clave(h.tag): (h.text or "").strip() for h in e}
            claves = set(hijos)
            if any("onset" in k for k in claves) and any("pitch" in k for k in claves):
                def campo(*nombres):
                    return next((v for k, v in hijos.items() for n in nombres if n in k and v), None)
                filas.append({"t": float(campo("onset")), "end": float(campo("offset") or "nan"),
                              "midi": int(round(float(campo("pitch")))),
                              "string_raw": int(campo("string")) if campo("string") else None,
                              "fret": int(campo("fret")) if campo("fret") else None,
                              "style": campo("excitation", "pluck"), "expression": campo("expression")})
    else:
        for linea in ruta.read_text(encoding="utf-8", errors="replace").splitlines():
            partes = linea.replace(",", " ").replace(";", " ").split()
            try:
                v = [float(x) for x in partes[:5]]
            except ValueError:
                continue
            if len(v) >= 3:
                filas.append({"t": v[0], "end": v[1], "midi": int(round(v[2])),
                              "string_raw": int(v[3]) if len(v) > 3 else None, "fret": int(v[4]) if len(v) > 4 else None})
    filas.sort(key=lambda x: x["t"])
    # string numbering: from the open string each note implies (pitch - fret), in E standard or with a low B
    abiertas = {23: -1, 28: 0, 33: 1, 38: 2, 43: 3}
    for f in filas:
        f["string"] = abiertas.get(f["midi"] - f["fret"]) if f.get("fret") is not None else None
    sin = [f for f in filas if f["string"] is None and f.get("string_raw") is not None]
    if sin:      # pitch - fret didn't give a known open string: use the annotated number, lowest = 0 or 1
        n = max(f["string_raw"] for f in filas if f.get("string_raw") is not None)
        bajo_es_1 = sum(abiertas.get(f["midi"] - f["fret"]) == f["string_raw"] - 1 for f in filas if f.get("fret") is not None) \
            >= sum(abiertas.get(f["midi"] - f["fret"]) == n - f["string_raw"] for f in filas if f.get("fret") is not None)
        for f in sin:
            f["string"] = f["string_raw"] - 1 if bajo_es_1 else n - f["string_raw"]
    return filas


def cmd_idmt(a):
    sys.argv = ["auto_cdlc.py"]
    sys.path.insert(0, str(RAIZ))
    import auto_cdlc as c
    raiz = Path(a.folder)
    if (raiz / "annotation").is_dir():       # the Zenodo zip: annotation/*.xml (misc/ repeats them as CSV)
        raiz = raiz / "annotation"
    anotaciones = sorted(p for p in raiz.rglob("*") if p.suffix.lower() in (".xml", ".txt", ".csv", ".lab")
                         and "readme" not in p.name.lower())
    filas = []
    for an in anotaciones:
        ref = leer_idmt(an)
        if not ref or all(r.get("fret") is None for r in ref):
            continue
        # fingering: the annotated notes, in order, through auto-cdlc's digitation in E standard (a low B
        # gets BEAD)
        cuerdas = [23, 28, 33, 38] if min(r["midi"] for r in ref) < 28 else [28, 33, 38, 43]
        q = [[2 * i, 2 * i + 1, r["midi"]] for i, r in enumerate(ref)]
        qa, _ = c.ajustar_a_rango(q, cuerdas)
        base = 0 if cuerdas[0] == 28 else -1        # BEAD: XML string 0 is the B
        ok = [r["string"] is not None for r in ref]
        fila = {"track": an.stem, "notes": len(ref)}
        # both fingerings, so B6 (hand) is compared with the one in use (classic) on the same notes
        for modo, col in (("classic", "fingering_ok"), ("hand", "fingering_ok_hand")):
            tab, _ = c.digitar(qa, list(reversed(cuerdas)), modo)
            bien = sum(1 for r, n, v in zip(ref, tab, ok)
                       if v and (4 - n[3]) + base == r["string"] and n[4] == r["fret"])
            fila[col] = round(bien / max(sum(ok), 1), 4)
        if a.notes:
            nombre = an.stem.split("_annotation")[0]
            wav = next((p for d in (an.parent, an.parent.parent / "audio") for p in d.glob(nombre + "*.wav")), None)
            if wav is not None:
                _, notas, *_ = c.transcribir(wav, None)
                est = [{"t": n[0], "midi": n[2]} for n in notas]
                # the detected onsets run a little early (the pipeline corrects it when quantising): best shift
                mejor = max(np.arange(-0.04, 0.121, 0.004), key=lambda d: len(emparejar(
                    ref, [{"t": e["t"] + d, "midi": e["midi"]} for e in est], 0.03)))
                est = [{"t": e["t"] + mejor, "midi": e["midi"]} for e in est]
                pares = emparejar(ref, est, TOL_NOTA, lambda r, e: r["midi"] == e["midi"])
                fila.update({"notes_f": round(f1(len(ref), len(est), len(pares)), 4), "shift_ms": round(mejor * 1000)})
        filas.append(fila)
        print(json.dumps(fila, ensure_ascii=False), flush=True)
    if not filas:
        raise SystemExit(f"No IDMT annotations with string and fret found in {a.folder}")
    total = {"tracks": len(filas)}
    for col in ("fingering_ok", "fingering_ok_hand"):
        total[col] = round(sum(f[col] * f["notes"] for f in filas) / sum(f["notes"] for f in filas), 4)
    if a.notes and any("notes_f" in f for f in filas):
        total["notes_f"] = round(float(np.mean([f["notes_f"] for f in filas if "notes_f" in f])), 4)
    print("TOTAL", json.dumps(total))
    destino = ruta_resultado(f"idmt-{a.label or c.VERSION}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"label": a.label or c.VERSION, "total": total, "tracks": filas}, indent=1),
                       encoding="utf-8")


# costs of the hand fingering (B6) tried by 'fingering': every combination of these values
REJILLA_MANO = {"MANO_AIRE": [0.0, 0.6, 1.0, 1.5, 2.0], "MANO_AIRE_ALTA": [0.3, 1.0, 2.0],
                "MANO_CAMBIO": [0.5, 1.0, 2.0], "MANO_ALTURA": [0.02, 0.04], "MANO_CUERDA": [0.05, 0.3, 0.5]}


def cmd_fingering(a):
    """B6 calibration without processing audio again: the notes auto-cdlc found in an output folder are
    fingered again with the classic cost and with the hand fingering under every cost in REJILLA_MANO, and the
    string/fret score is computed against the official charts. Minutes, not hours."""
    import itertools
    c = auto_cdlc()
    refs = sorted(dir_refs().glob("*.json"))
    if not a.output:
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if any(d.glob("*/diagnostico.json"))),
                         key=lambda d: d.stat().st_mtime)
        if not hechas_:
            raise SystemExit("No bench run yet (run medir.bat first).")
        a.output = str(hechas_[-1])
    canciones = []
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        carpeta = buscar_carpeta(ref, a.output)
        if carpeta is None:
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        notas, _, _ = leer_xml(xml, silencio_inicial(carpeta, diag))
        offsets, cents = afinacion_xml(xml)
        cuerdas = [b + o for b, o in zip(ESTANDAR, offsets)]
        rn = ref["notes"]
        if rn:
            notas = [n for n in notas if rn[0]["t"] - 1.0 <= n["t"] <= rn[-1]["t"] + 1.0]
        # one note per onset (a double stop keeps its lowest note), as auto-cdlc writes them
        notas = sorted(notas, key=lambda n: (n["t"], n["midi"]))
        ref_cents = cents_de_referencia(ref)
        desvio = (cents - ref_cents) / 100.0
        pares = [(i, j) for i, j in emparejar(rn, notas, TOL_NOTA,
                                              lambda x, e: abs(e["midi"] + desvio - x["midi"]) < 0.5)
                 if rn[i].get("string") is not None]
        if not pares:
            continue
        t_ref = list(ref.get("tuning") or [0, 0, 0, 0])
        q = [[2 * k, 2 * k + 1, n["midi"]] for k, n in enumerate(notas)]
        canciones.append({"song": ref["song"], "q": q, "cuerdas": cuerdas, "pares": pares, "rn": rn,
                          "offsets": offsets, "cents": cents, "ref_cents": ref_cents, "t_ref": t_ref})

    def puntuar(cn, tab):
        bien = 0
        for i, j in cn["pares"]:
            r, (_, _, _, cgp, f) = cn["rn"][i], tab[j]
            s = 4 - cgp                                    # Guitar Pro string 1 = highest -> XML 0 = lowest
            if s != r["string"]:
                continue
            bien += abs((r["fret"] + cn["t_ref"][s] + cn["ref_cents"] / 100)
                        - (f + cn["offsets"][s] + cn["cents"] / 100)) < 0.5
        return bien / len(cn["pares"])

    def ronda(modo):
        return [puntuar(cn, c.digitar(cn["q"], list(reversed(cn["cuerdas"])), modo)[0]) for cn in canciones]

    def estadistica(cn):
        rf = [cn["rn"][i]["fret"] for i, _ in cn["pares"]]
        return round(100 * float(np.mean(np.array(rf) == 0)), 1), round(float(np.mean(rf)), 1)

    clasica = ronda("classic")
    print(f"{len(canciones)} songs from {a.output}")
    print(f"classic: string_fret {np.mean(clasica):.4f}")
    originales = {k: getattr(c, k) for k in REJILLA_MANO}
    resultados = []
    claves = list(REJILLA_MANO)
    for valores in itertools.product(*(REJILLA_MANO[k] for k in claves)):
        for k, v in zip(claves, valores):
            setattr(c, k, v)
        por = ronda("hand")
        resultados.append((float(np.mean(por)), dict(zip(claves, valores)), por))
    for k, v in originales.items():
        setattr(c, k, v)
    resultados.sort(key=lambda x: -x[0])
    actual = next(r for r in resultados if all(r[1][k] == originales[k] for k in claves)) \
        if any(all(r[1][k] == originales[k] for k in claves) for r in resultados) else None
    if actual:
        print(f"hand, current costs: string_fret {actual[0]:.4f}")
    print("\nbest hand costs:")
    for m, p, _ in resultados[:10]:
        print(f"  {m:.4f}  " + "  ".join(f"{k}={v}" for k, v in p.items()))
    mejor = resultados[0]
    print("\nper song (official open strings % / mean fret): classic -> best hand")
    for cn, a_, b_ in zip(canciones, clasica, mejor[2]):
        aire, medio = estadistica(cn)
        print(f"  {cn['song'][:38]:38} ({aire:4}% / {medio:4})  {a_:.3f} -> {b_:.3f}")
    destino = ruta_resultado(f"fingering-{Path(a.output).name}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"output": str(a.output), "classic": round(float(np.mean(clasica)), 4),
                                   "classic_songs": dict(zip([x["song"] for x in canciones], clasica)),
                                   "hand": [{"string_fret": round(m, 4), "costs": p,
                                             "songs": dict(zip([x["song"] for x in canciones], por))}
                                            for m, p, por in resultados]}, indent=1), encoding="utf-8")
    print(f"\n-> {destino}")


# technique thresholds tried by 'techniques' (B2): each line changes some of a mode's values (see TEC_PARAMS in
# auto_cdlc.py); the first two are the modes as they are
VARIANTES_TECNICAS = [
    ("safe", {}), ("all", {}),
    ("safe", {"golpe_db": 1.5, "ataque_debil_db": 1.0}),          # stricter: no loudness rise at all
    ("safe", {"golpe_db": 3.5, "ataque_debil_db": 2.5}),          # looser on plucks
    ("safe", {"slide_min_s": 0.08}),                              # only slow slides
    ("safe", {"escalones_min": 0.45}),                            # two-fret slides with fewer stops
    ("safe", {"acuerdo": False}),                                 # one pitch tracker is enough
    ("safe", {"legato_max_s": 0.04}),                             # only sharper legato
    ("safe", {"caida_max_db": 5.0}),                              # the string must ring on more clearly
    ("all", {"usar": ("slide", "legato", "bend")}),               # all, without vibrato and slides to nowhere
]


def cmd_techniques(a):
    """B2 calibration without processing audio again. For a run made with techniques (medir_tecnicas.bat), each
    song's contorno.npz keeps the pitch contour and the transcribed notes: techniques, quantization, fingering
    and the XML are made again under each line of VARIANTES_TECNICAS and scored against the official charts:
    precision and coverage of slides, legato and bends, and notes F and score (splitting a slide changes the
    notes). Minutes, not hours."""
    import tempfile
    c = auto_cdlc()
    refs = sorted(dir_refs().glob("*.json"))
    if not a.output:
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if any(d.glob("*/contorno.npz"))),
                         key=lambda d: d.stat().st_mtime) if (DATOS / "outputs").is_dir() else []
        if not hechas_:
            raise SystemExit("No bench run with techniques yet: run medir_tecnicas.bat first "
                             "(banco.py run --techniques all).")
        a.output = str(hechas_[-1])
    canciones = []
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        carpeta = buscar_carpeta(ref, a.output)
        if carpeta is None or not (carpeta / "contorno.npz").exists():
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        an = json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
        C, notas, grid, pp = c.leer_contorno(carpeta / "contorno.npz")
        canciones.append({"ref": ref, "diag": diag, "an": an, "C": C, "notas": notas, "grid": grid, "pp": pp,
                          "pad": silencio_inicial(carpeta, diag), "ref_cents": cents_de_referencia(ref)})
    if not canciones:
        raise SystemExit(f"No song of {a.output} has contorno.npz: process the bench with techniques "
                         "(medir_tecnicas.bat) first.")
    print(f"{len(canciones)} songs from {a.output}", flush=True)
    resultados = []
    variantes = VARIANTES_TECNICAS if not a.only else [v for v in VARIANTES_TECNICAS if v[0] == a.only and not v[1]]
    tmp = Path(tempfile.mkdtemp(prefix="banco-tecnicas-"))
    originales = {k: dict(v) for k, v in c.TEC_PARAMS.items()}
    for modo, cambios in [("off", {})] + variantes:
        filas = []
        for cn in canciones:
            an, diag = cn["an"], cn["diag"]
            c.TECNICAS_MODO = modo
            c.TEC_PARAMS.update({k: dict(v) for k, v in originales.items()})
            if modo != "off":
                c.TEC_PARAMS[modo].update(cambios)
            c.DIGITACION = (diag.get("afinacion") or {}).get("digitacion") or c.DIGITACION_POR_DEFECTO
            c.CUANTIZACION = "soft" if (diag.get("cuantizacion") or {}).get("suave") else "hard"
            c.DD_MODO, c.DD_INICIAL = an.get("dd_modo", c.DD_MODO), float(an.get("dd_inicial") or 0)
            c.DIAG.clear()
            _, _, _, _, _, cuerdas, tab, _, _ = c.tab_desde_notas(cn["notas"], cn["grid"], cn["pp"], cn["C"])
            x = tmp / "bass.xml"
            c.escribir_xml_rs(x, np.array(an["completo"]), [tuple(v) for v in an["compases"]], tab, cuerdas,
                              an["cents"], an["pua"], an["meta"], an["duracion_ogg"])
            notas_x, compases_x, _ = leer_xml(x, cn["pad"])
            offsets, cents = afinacion_xml(x)
            filas.append({"song": cn["ref"]["song"], **medir(cn["ref"], notas_x, compases_x[1:], diag,
                                                             cn["ref_cents"], cents, offsets)})
        t = totales_tecnicas(filas)
        t.update({k: round(float(np.mean([f[k] for f in filas if f.get(k) is not None])), 4)
                  for k in ("score", "notes_f", "string_fret")})
        nombre = modo + (" " + " ".join(f"{k}={v}" for k, v in cambios.items()) if cambios else "")
        resultados.append({"variant": nombre, "total": t, "songs": filas})
        pct = lambda v: "   -" if v is None else f"{100 * v:4.0f}"
        print(f"{nombre[:58]:<58} score {t['score']:5.2f} notes {t['notes_f']:.3f}  "
              f"slide P{pct(t['slide_p'])} R{pct(t['slide_r'])} ({t['slide_right']}/{t['slide_marked']})  "
              f"legato P{pct(t['legato_p'])} R{pct(t['legato_r'])} ({t['legato_right']}/{t['legato_marked']})  "
              f"bend P{pct(t['bend_p'])} R{pct(t['bend_r'])} ({t['bend_right']}/{t['bend_marked']})", flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    # per song, for the two modes as they are: where the wrong marks are
    print("\nPer song (safe): slides right/marked/official, legato right/marked/official")
    seguro = next(r for r in resultados if r["variant"] == "safe")
    for f in seguro["songs"]:
        print(f"  {f['song'][:40]:<40} slides {f['slide_right']}/{f['slide_marked']}/{f['slide_ref']}"
              f"  legato {f['legato_right']}/{f['legato_marked']}/{f['legato_ref']}"
              f"  bends {f['bend_right']}/{f['bend_marked']}/{f['bend_ref']}")
    destino = ruta_resultado(f"techniques-{Path(a.output).name}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"output": a.output, "variants": resultados}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
    print(f"\n-> {destino}")


# dead-note thresholds tried by 'mutes' (B3): each line changes some of MUERTAS_PARAMS (auto_cdlc.py)
VARIANTES_MUERTAS = [
    {"tono_max": 0.0}, {"tono_max": 0.25},
    {"ataque_min_db": 6.0}, {"ataque_min_db": 12.0},
    {"nivel_min_db": -40.0}, {"nivel_min_db": -20.0},
    {"caida_min_db": 10.0}, {"caida_min_db": 20.0},
    {"plano_min": 0.2}, {"plano_min": 0.35},
    {"resto_ms": 25}, {"resto_ms": -1},             # -1: the rest of the mix is not looked at
    {"resto_rel_max_db": 0.0}, {"resto_rel_max_db": 99.0},
    {"contratiempo_db": 0.0},                       # off the beat ruled out like on the beat
    {"contratiempo_db": 99.0},                      # off the beat, never ruled out by the rest
]
# gate proposed before seeing any data (08-12-2026): mutes on by default when, over the whole bench, the precision is
# at least this, with at least this many dead notes marked, and no song with at least 5 marks below 50 %
PUERTA_MUERTAS = {"precision": 0.80, "marcadas": 30, "cancion_min_marcas": 5, "cancion_min_precision": 0.5}


def candidatas_de_contorno(c, carpeta, an, pad):
    """B3 candidates of a song processed before 0.9.2, from its contorno.npz (a run with techniques, medir_tecnicas.bat):
    the bass stem is in it and the rest of the mix is the song's .ogg minus that stem (only the low end is used, which
    the .ogg keeps well). None if the song has no contorno.npz or no .ogg."""
    import librosa
    npz = carpeta / "contorno.npz"
    ogg = carpeta / f"{an.get('nombre') or carpeta.name}.ogg"
    if not npz.exists() or not ogg.exists():
        return None
    C, notas, grid, _ = c.leer_contorno(npz)
    sr = c.AUDIO_TEC_SR
    mezcla, _ = librosa.load(str(ogg), sr=sr, mono=True)
    mezcla = mezcla[int(round(pad * sr)):]
    bajo = np.asarray(C["audio"], dtype=np.float64)
    n = min(len(mezcla), len(bajo))
    resto = c.ataques_graves(mezcla[:n] - bajo[:n], sr)
    c.DIAG.clear()
    q, desfase, _ = c.cuantizar(notas, grid)
    return c.muertas_en_slots(c.rasgos_muertas(notas, C, resto), notas, grid, desfase, q)


def cmd_mutes(a):
    """B3 without processing audio again. For every song of a run: the official dead notes (and palm mutes), the dead
    notes in our XML as it came out, and the candidates under MUERTAS_PARAMS and each line of VARIANTES_MUERTAS,
    scored against the official chart (onset within 50 ms). The candidates come from the song's muertas.json (runs
    made with 0.9.2 or later, whatever mutes was) or, for older runs with techniques, from its contorno.npz and .ogg.
    Seconds per song."""
    c = auto_cdlc()
    refs = sorted(dir_refs().glob("*.json"))
    if not a.output:
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if any(d.glob("*/analisis.json"))),
                         key=lambda d: d.stat().st_mtime) if (DATOS / "outputs").is_dir() else []
        if not hechas_:
            raise SystemExit("No bench run yet (run medir.bat first).")
        a.output = str(hechas_[-1])
    canciones = []
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        carpeta = buscar_carpeta(ref, a.output)
        if carpeta is None or not (carpeta / "analisis.json").exists():
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        an = json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
        pad = silencio_inicial(carpeta, diag)
        rn = ref["notes"]
        a0, b0 = (rn[0]["t"] - 1.0, rn[-1]["t"] + 1.0) if rn else (-1e9, 1e9)
        notas_xml, _, _ = leer_xml(xml, pad)
        cands, fuente = None, None
        if (carpeta / "muertas.json").exists():
            cands = json.loads((carpeta / "muertas.json").read_text(encoding="utf-8")).get("candidatas") or []
            fuente = "muertas.json"
        elif not a.no_contour:
            try:
                cands = candidatas_de_contorno(c, carpeta, an, pad)
                fuente = "contorno.npz + ogg" if cands is not None else None
            except Exception as ex:
                print(f"  {ref['song']}: contorno.npz: {type(ex).__name__}: {ex}")
        completo = np.array(an["completo"], dtype=float)
        for cd in cands or []:
            cd["t_song"] = c.tiempo_de_slot(completo, cd["slot"]) - pad if cd.get("slot") is not None else None
        canciones.append({"ref": ref, "rango": (a0, b0), "cands": cands, "fuente": fuente,
                          "xml_muertas": [n["t"] for n in notas_xml if "dead" in n["techniques"] and a0 <= n["t"] <= b0]})
    if not canciones:
        raise SystemExit(f"No song of {a.output} has analisis.json.")
    con = [cn for cn in canciones if cn["cands"] is not None]
    print(f"{len(canciones)} songs from {a.output}; with candidates: {len(con)} "
          + (f"({', '.join(sorted({cn['fuente'] for cn in con}))})" if con else
             "(none: measure again with this version, medir.bat, or use a run with contorno.npz)"), flush=True)

    def puntuar(elegir):
        filas = []
        for cn in canciones:
            a0, b0 = cn["rango"]
            ts = elegir(cn)
            if ts is None:
                continue
            filas.append({"song": cn["ref"]["song"],
                          **medir_muertas(cn["ref"]["notes"], [t for t in ts if t is not None and a0 <= t <= b0])})
        return filas

    resultados = []

    def fila(nombre, filas):
        t = totales_muertas(filas)
        malas = [f["song"] for f in filas if f["dead_marked"] >= PUERTA_MUERTAS["cancion_min_marcas"]
                 and (f["dead_p"] or 0) < PUERTA_MUERTAS["cancion_min_precision"]]
        t["songs_bad"] = malas
        t["gate"] = bool(t["dead_p"] is not None and t["dead_p"] >= PUERTA_MUERTAS["precision"]
                         and t["dead_marked"] >= PUERTA_MUERTAS["marcadas"] and not malas)
        resultados.append({"variant": nombre, "total": t, "songs": filas})
        pct = lambda v: "   -" if v is None else f"{100 * v:4.0f}"
        print(f"{nombre[:40]:<40} marked {t['dead_marked']:4d}  right {t['dead_right']:4d}  P{pct(t['dead_p'])} %"
              f"  R{pct(t['dead_r'])} %  on a plucked note {t['dead_on_note']:4d}  bad songs {len(malas)}"
              + ("  <- gate" if t["gate"] else ""), flush=True)
        return t

    print(f"\nOfficial dead notes: {sum(f['dead_ref'] for f in puntuar(lambda cn: []))} in "
          f"{sum(1 for f in puntuar(lambda cn: []) if f['dead_ref'])} songs; palm mutes "
          f"{sum(f['palm_ref'] for f in puntuar(lambda cn: []))}\n")
    fila("XML as it came out", puntuar(lambda cn: cn["xml_muertas"]))
    if con:
        originales = dict(c.MUERTAS_PARAMS)

        def con_params(cambios):
            def elegir(cn):
                if cn["cands"] is None:
                    return None
                return [cd["t_song"] for cd in cn["cands"] if c.es_muerta(cd, cambios)[0]]
            return elegir
        for cambios in [{}] + (VARIANTES_MUERTAS if not a.only else []):
            nombre = "MUERTAS_PARAMS" + (" " + " ".join(f"{k}={v}" for k, v in cambios.items()) if cambios else "")
            fila(nombre, puntuar(con_params(cambios)))
        c.MUERTAS_PARAMS.clear(); c.MUERTAS_PARAMS.update(originales)
        # per song, with the thresholds as they are
        base = next(r for r in resultados if r["variant"] == "MUERTAS_PARAMS")
        por = {f["song"]: f for f in base["songs"]}
        print("\nPer song (MUERTAS_PARAMS): official dead / palm mutes | candidates -> marked, right, on a plucked note"
              " | why the others were left out")
        for cn in canciones:
            f = por.get(cn["ref"]["song"])
            if f is None:
                print(f"  {cn['ref']['song'][:40]:<40} (no candidates)")
                continue
            motivos = {}
            for cd in cn["cands"]:
                m = c.es_muerta(cd)[1] or "chosen"
                motivos[m] = motivos.get(m, 0) + 1
            print(f"  {cn['ref']['song'][:40]:<40} {f['dead_ref']:4d} / {f['palm_ref']:4d} | {len(cn['cands']):4d} -> "
                  f"{f['dead_marked']:3d}, {f['dead_right']:3d}, {f['dead_on_note']:3d} | "
                  + " ".join(f"{k} {v}" for k, v in sorted(motivos.items(), key=lambda x: -x[1])))
    g = PUERTA_MUERTAS
    print(f"\nGate (proposed 08-12-2026, before the data): precision >= {100 * g['precision']:.0f} % over the bench with "
          f">= {g['marcadas']} marks, and no song with >= {g['cancion_min_marcas']} marks under "
          f"{100 * g['cancion_min_precision']:.0f} %. Only MUERTAS_PARAMS as it is decides; a variant that passes is a "
          "ceiling tuned on these 20 songs (see B2 and A12).")
    destino = ruta_resultado(f"mutes-{Path(a.output).name}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"output": a.output, "gate": PUERTA_MUERTAS, "variants": resultados},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {destino}")


# note-duration variants tried by 'durations' (B14): (durations mode, changes to DUR_PARAMS in auto_cdlc.py). corte_db
# and silencio_db must be among DUR_NIVELES; None leaves that cut out
VARIANTES_DURACIONES = [
    ("off", {}), ("on", {}),
    ("on", {"corte_db": 9}), ("on", {"corte_db": 12}), ("on", {"corte_db": 15}), ("on", {"corte_db": 25}),
    ("on", {"corte_db": 30}), ("on", {"corte_db": None}),
    ("on", {"silencio_db": 40}), ("on", {"silencio_db": 50}), ("on", {"silencio_db": None}),
    ("on", {"min_tiempos": 0.5}), ("on", {"min_tiempos": 2.0}),
    ("on", {"alargar_max": True}),
    ("on", {"corte_db": None, "silencio_db": None}),                   # only the lengthening at the top level
    ("on", {"corte_db": None, "silencio_db": None, "alargar_max": True}),  # only the sustain threshold
]


def fines_de_contorno(c, carpeta):
    """B14 note ends of a song processed before 0.9.2 with techniques (contorno.npz: medir_tecnicas.bat), worked out
    as tab_desde_notas does (the transcribed notes quantized on the saved grid). None without contorno.npz."""
    npz = carpeta / "contorno.npz"
    if not npz.exists():
        return None
    C, notas, grid, _ = c.leer_contorno(npz)
    c.DIAG.clear()
    q, desfase, _ = c.cuantizar(notas, grid)
    return c.fines_de_notas(notas, C, grid, desfase, q)


def cmd_durations(a):
    """B14 without processing audio again. For every song of a run with its official chart in datos/extracted: the end
    of our notes against the official ones (medir_duraciones) in the XML as it came out, and the XML written again from
    analisis.json with durations off and on under each line of VARIANTES_DURACIONES. The note ends come from the
    song's duraciones.json (runs made with 0.9.2 or later) or, for older runs with techniques, from its contorno.npz;
    without them only the variants that don't cut notes mean anything. Seconds per song."""
    import tempfile
    c = auto_cdlc()
    refs = sorted(dir_refs().glob("*.json"))
    if not a.output:
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if any(d.glob("*/analisis.json"))),
                         key=lambda d: d.stat().st_mtime) if (DATOS / "outputs").is_dir() else []
        if not hechas_:
            raise SystemExit("No bench run yet (run medir.bat first).")
        a.output = str(hechas_[-1])
    canciones = []
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        carpeta = buscar_carpeta(ref, a.output)
        oficial = xml_oficial(ref)
        if carpeta is None or not (carpeta / "analisis.json").exists() or oficial is None:
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        an = json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
        pad = silencio_inicial(carpeta, diag)
        offsets, cents = afinacion_xml(xml)
        desvio = (cents - cents_de_referencia(ref)) / 100.0
        rn, _, beats = leer_xml(oficial, 0.0)
        fines, fuente = None, None
        if (carpeta / "duraciones.json").exists():
            fines = json.loads((carpeta / "duraciones.json").read_text(encoding="utf-8")).get("notas") or []
            fuente = "duraciones.json"
        elif not a.no_contour:
            try:
                fines = fines_de_contorno(c, carpeta)
                fuente = "contorno.npz" if fines is not None else None
            except Exception as ex:
                print(f"  {ref['song']}: contorno.npz: {type(ex).__name__}: {ex}")
        canciones.append({"ref": ref, "an": an, "diag": diag, "pad": pad, "rn": rn, "beats": beats, "desvio": desvio,
                          "fines": fines, "fuente": fuente,
                          "como_salio": medir_duraciones(rn, beats, leer_xml(xml, pad)[0], desvio)})
    if not canciones:
        raise SystemExit(f"No song of {a.output} has analisis.json and its official chart in datos/extracted "
                         "(run preparar.bat if datos/extracted is missing).")
    con = [cn for cn in canciones if cn["fines"] is not None]
    print(f"{len(canciones)} songs from {a.output}; with note ends: {len(con)} "
          + (f"({', '.join(sorted({cn['fuente'] for cn in con}))})" if con else
             "(none: the variants that cut notes can't be tried; measure again with this version, medir.bat, or use a "
             "run with contorno.npz)"), flush=True)

    resultados = []
    sin_err = lambda f: {k: v for k, v in f.items() if k != "dur_err"}

    def linea(nombre, filas):
        t = totales_duraciones(filas)
        resultados.append({"variant": nombre, "total": t, "songs": [sin_err(f) for f in filas]})
        v = lambda k, fmt: "    -" if t.get(k) is None else fmt.format(t[k])
        print(f"{nombre[:52]:<52} long med {v('dur_long_med_b', '{:5.2f}')} p90 {v('dur_long_p90_b', '{:5.2f}')} "
              f"signed {v('dur_long_signed_b', '{:+5.2f}')} | short med {v('dur_short_med_b', '{:5.2f}')} "
              f"| sustain too many {v('dur_extra_share', '{:4.0%}')} too few {v('dur_missing_share', '{:4.0%}')} "
              f"| >1/2 beat late {v('dur_all_late', '{:4d}')}" + ("  <- criterion met" if t.get("dur_problem") == []
                                                                  else ""), flush=True)
        return t

    print("\n(beats: fractions of the official beat; long / short: official notes with / without a sustain)\n")
    t_run = linea("XML as it came out", [{"song": cn["ref"]["song"], **cn["como_salio"]} for cn in canciones])
    tmp = Path(tempfile.mkdtemp(prefix="banco-dur-"))
    originales = (c.DURACIONES_MODO, dict(c.DUR_PARAMS), c.DD_GRADO, c.DD_MODO, c.DD_INICIAL, c.CUANTIZACION)
    variantes = VARIANTES_DURACIONES if not a.only else [v for v in VARIANTES_DURACIONES if not v[1]]
    try:
        for modo, cambios in variantes:
            c.DURACIONES_MODO = modo
            c.DUR_PARAMS.clear(); c.DUR_PARAMS.update({**originales[1], **cambios})
            filas = []
            for cn in canciones:
                an, diag = cn["an"], cn["diag"]
                c.CUANTIZACION = "soft" if (diag.get("cuantizacion") or {}).get("suave") else "hard"
                c.DD_MODO, c.DD_INICIAL = an.get("dd_modo", originales[3]), float(an.get("dd_inicial") or 0)
                c.DD_GRADO = an.get("dd_grado") or "notes"
                c.MICRO.clear(); c.MICRO.update({int(k): tuple(v) for k, v in (an.get("micro") or {}).items()})
                c.TECNICAS.clear(); c.TECNICAS.update({int(k): v for k, v in (an.get("tecnicas") or {}).items()})
                c.cargar_duraciones(cn["fines"] or [])
                c.DIAG.clear()
                x = tmp / "bass.xml"
                c.escribir_xml_rs(x, np.array(an["completo"]), [tuple(v) for v in an["compases"]],
                                  [tuple(n) for n in an["tab"]], an["cuerdas"], an["cents"], an["pua"], an["meta"],
                                  an["duracion_ogg"], estructura=an.get("estructura"))
                filas.append({"song": cn["ref"]["song"], "shortened": (c.DIAG.get("duraciones") or {}).get("acortadas"),
                              **medir_duraciones(cn["rn"], cn["beats"], leer_xml(x, cn["pad"])[0], cn["desvio"])})
            nombre = modo + (" " + " ".join(f"{k}={v}" for k, v in cambios.items()) if cambios else "")
            linea(nombre, filas)
    finally:
        c.DURACIONES_MODO = originales[0]
        c.DUR_PARAMS.clear(); c.DUR_PARAMS.update(originales[1])
        c.DD_GRADO, c.DD_MODO, c.DD_INICIAL, c.CUANTIZACION = originales[2:]
        c.DURACIONES.clear()
        shutil.rmtree(tmp, ignore_errors=True)
    por = {r["variant"]: r for r in resultados}
    print("\nAs it came out:\n    " + texto_duraciones(t_run))
    on = por.get("on")
    veredicto = None
    if on:
        print("\ndurations = on with DUR_PARAMS as they are:\n    " + texto_duraciones(on["total"]))
        veredicto = mejora_duraciones(t_run, on["total"], por["XML as it came out"]["songs"], on["songs"])
        print("\nTurn on by default? (rule written 09-12-2026, before the data: long median and p90 down, sustain too many"
              " down, too few up by <= 5 points, long median better in >= 2/3 of the songs with >= 20 long notes and "
              "worse by > 1/16 beat in <= 2)\n    " + veredicto["texto"])
        print("\nPer song: long notes, |end error| median in beats (as it came out -> on), sustain too many, too few, "
              "notes shortened")
        for f, g in zip(por["XML as it came out"]["songs"], on["songs"]):
            v = lambda d, k, fmt: "-" if d.get(k) is None else fmt.format(d[k])
            print(f"  {f['song'][:40]:<40} {f.get('dur_long', 0):4d}  {v(f, 'dur_long_med_b', '{:.2f}')} -> "
                  f"{v(g, 'dur_long_med_b', '{:.2f}')}   +{v(f, 'dur_extra_share', '{:.0%}')} -> "
                  f"{v(g, 'dur_extra_share', '{:.0%}')}   -{v(f, 'dur_missing_share', '{:.0%}')} -> "
                  f"{v(g, 'dur_missing_share', '{:.0%}')}   {g.get('shortened') or 0}")
    destino = ruta_resultado(f"durations-{Path(a.output).name}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"output": a.output, "criterion": PUERTA_DURACIONES, "turn_on_rule": MEJORA_DURACIONES,
                                   "turn_on": veredicto, "variants": resultados}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
    print(f"\n-> {destino}")


def mejora_duraciones(antes, despues, filas_antes, filas_despues):
    """The rule of 09-12-2026 (MEJORA_DURACIONES) for durations = on against the run as it came out."""
    g = MEJORA_DURACIONES
    fallos = []
    menor = lambda k: despues.get(k) is not None and antes.get(k) is not None and despues[k] < antes[k]
    if not menor("dur_long_med_b"):
        fallos.append("long median not down")
    if not menor("dur_long_p90_b"):
        fallos.append("long p90 not down")
    if not menor("dur_extra_share"):
        fallos.append("sustain too many not down")
    if (despues.get("dur_missing_share") or 0) - (antes.get("dur_missing_share") or 0) > g["missing_sube_max"]:
        fallos.append("sustain too few up by more than 5 points")
    mejoran = empeoran = n = 0
    for f, h in zip(filas_antes, filas_despues):
        if (f.get("dur_long") or 0) < g["canciones_min_largas"] or f.get("dur_long_med_b") is None \
                or h.get("dur_long_med_b") is None:
            continue
        n += 1
        mejoran += int(h["dur_long_med_b"] < f["dur_long_med_b"])
        empeoran += int(h["dur_long_med_b"] - f["dur_long_med_b"] > g["empeora_b"])
    if n and mejoran < g["mejoran_min"] * n:
        fallos.append(f"better in {mejoran} of {n} songs")
    if empeoran > g["empeoran_max"]:
        fallos.append(f"worse in {empeoran} songs")
    texto = (f"songs with >= {g['canciones_min_largas']} long notes: {n}, better {mejoran}, worse {empeoran}. "
             + ("YES: every condition holds" if not fallos else "NO: " + "; ".join(fallos)))
    return {"si": not fallos, "fallos": fallos, "canciones": n, "mejoran": mejoran, "empeoran": empeoran, "texto": texto}


# section thresholds tried by 'sections' (A12), with the lyrics: each line changes some of SEC_PARAMS (auto_cdlc.py)
VARIANTES_SECCIONES = [
    {"umbral": 0.2}, {"umbral": 0.45}, {"umbral": 0.6},
    {"grupo": 0.45}, {"grupo": 0.65},
    {"estribillo": 0.45}, {"estribillo": 0.75},
    {"kernel": 8}, {"min_compases": 8},
    {"letra_bonus": 0.0}, {"letra_bonus": 0.7},
    {"voz": 0.15}, {"voz": 0.4},
    {"un_estribillo": False},                       # as in the first measure: every part with repeated lines is a chorus
    {"un_estribillo": False, "letra_bonus": 0.7},
    {"umbral": 0.45, "letra_bonus": 0.7},
]


def letra_cacheada(c, ref, an, refrescar=False, sin_red=False):
    """The synced lyrics of a bench song from LRCLIB, kept in datos/lyrics (a miss too, so the next run doesn't ask
    again). None when LRCLIB has none with the same length as the bench audio."""
    carpeta = DATOS / "lyrics"
    carpeta.mkdir(parents=True, exist_ok=True)
    f = carpeta / f"{nombre_archivo(ref['song'])}.json"
    if f.exists() and not refrescar:
        return json.loads(f.read_text(encoding="utf-8")).get("lrc")
    if sin_red:
        return None
    import soundfile as sf
    audio = dir_audio() / str(ref.get("file") or "")
    meta = an.get("meta") or {}
    dur = sf.info(str(audio)).duration if audio.exists() else float(an["duracion_ogg"]) - float(an.get("pad") or 0)
    rec, intentos = c.buscar_letra(meta.get("artista"), meta.get("titulo"), meta.get("album"), dur)
    lrc = rec.get("syncedLyrics") if rec else None
    f.write_text(json.dumps({"lrc": lrc, "lrclib_id": (rec or {}).get("id"), "tries": intentos}, ensure_ascii=False,
                            indent=0), encoding="utf-8")
    return lrc


def cmd_sections(a):
    """A12 without processing audio again: for every song of a run (any run: it needs the song's .ogg and
    analisis.json), the structure is found again under the fixed layout, the named one with and without lyrics,
    and each line of VARIANTES_SECCIONES; the XML is written as auto-cdlc writes it and its sections are scored
    against the official charts. The lyrics come from LRCLIB (internet) and stay in datos/lyrics. Minutes."""
    import tempfile
    c = auto_cdlc()
    refs = sorted(dir_refs().glob("*.json"))
    if not a.output:
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if any(d.glob("*/analisis.json"))),
                         key=lambda d: d.stat().st_mtime) if (DATOS / "outputs").is_dir() else []
        if not hechas_:
            raise SystemExit("No bench run yet (run medir.bat first).")
        a.output = str(hechas_[-1])
    canciones = []
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        carpeta = buscar_carpeta(ref, a.output)
        ref_secs = secciones_de_referencia(ref)
        if carpeta is None or not (carpeta / "analisis.json").exists() or not ref_secs:
            continue
        an = json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
        ogg = carpeta / f"{an['nombre']}.ogg"
        if not ogg.exists():
            continue
        _, _, diag = carpeta_cancion(carpeta)
        print(f"  {ref['song']}: ", end="", flush=True)
        completo, compases = np.array(an["completo"]), [tuple(v) for v in an["compases"]]
        pad = silencio_inicial(carpeta, diag)
        lrc = None if a.no_lyrics else letra_cacheada(c, ref, an, a.refresh_lyrics, a.offline)
        rasgos = c.rasgos_por_compas(ogg, completo, compases)
        energia = c.inicio_por_energia(ogg, an["duracion_ogg"])
        print(("lyrics" if lrc else "no lyrics") + f", {len(ref_secs)} official sections", flush=True)
        canciones.append({"ref": ref, "an": an, "diag": diag, "ogg": ogg, "completo": completo, "compases": compases,
                          "pad": pad, "lineas": c.lineas_de_lrc(lrc, pad) if lrc else None, "rasgos": rasgos,
                          "energia": energia, "ref_secs": ref_secs})
    if not canciones:
        raise SystemExit(f"No song of {a.output} has its .ogg, analisis.json and official sections.")
    con_letra = sum(1 for cn in canciones if cn["lineas"])
    print(f"\n{len(canciones)} songs from {a.output} ({con_letra} with lyrics on LRCLIB)\n", flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="banco-secciones-"))
    variantes = [("fixed", False, {}), ("named", True, {}), ("named, no lyrics", False, {})] \
        + [("named " + " ".join(f"{k}={v}" for k, v in p.items()), True, p) for p in VARIANTES_SECCIONES]
    resultados = []
    for nombre, usar_letra, cambios in variantes:
        filas = []
        for cn in canciones:
            an, diag = cn["an"], cn["diag"]
            c.DIGITACION = (diag.get("afinacion") or {}).get("digitacion") or c.DIGITACION_POR_DEFECTO
            c.CUANTIZACION = "soft" if (diag.get("cuantizacion") or {}).get("suave") else "hard"
            c.DD_MODO, c.DD_INICIAL = an.get("dd_modo", c.DD_MODO), float(an.get("dd_inicial") or 0)
            c.MICRO.clear(); c.MICRO.update({int(k): tuple(v) for k, v in (an.get("micro") or {}).items()})
            c.TECNICAS.clear(); c.TECNICAS.update({int(k): v for k, v in (an.get("tecnicas") or {}).items()})
            c.DIAG.clear()
            est = None
            if nombre != "fixed":
                est = c.estructura_cancion(cn["ogg"], cn["completo"], cn["compases"],
                                           cn["lineas"] if usar_letra else None, cambios, rasgos=cn["rasgos"])
            x = tmp / "bass.xml"
            c.escribir_xml_rs(x, cn["completo"], cn["compases"], [tuple(n) for n in an["tab"]], an["cuerdas"],
                              an["cents"], an["pua"], an["meta"], an["duracion_ogg"], estructura=est)
            prev = c.inicio_preview(est, cn["completo"], an["duracion_ogg"]) if est else None
            prev = cn["energia"] if prev is None else prev
            fila = {"song": cn["ref"]["song"], "lyrics": bool(cn["lineas"]) and usar_letra,
                    **medir_secciones(cn["ref_secs"], cn["ref"], leer_secciones(x, cn["pad"]), prev - cn["pad"])}
            if nombre in ("fixed", "named"):
                fila["official"] = [[round(t, 1), n] for t, n in cn["ref_secs"]]
                fila["ours"] = [[round(t, 1), n] for t, n in leer_secciones(x, cn["pad"])]
            filas.append(fila)
        t = totales_secciones(filas)
        t_letra = totales_secciones([f for f in filas if f["lyrics"]]) if usar_letra else None
        resultados.append({"variant": nombre, "total": t, "with_lyrics": t_letra, "songs": filas})
        print(f"{nombre[:34]:<34} " + texto_secciones(t), flush=True)
    shutil.rmtree(tmp, ignore_errors=True)
    print("\nPer song: boundaries F (2 bars) / names / chorus bars right of official, fixed -> named (lyrics)")
    fijo, nom = resultados[0]["songs"], resultados[1]["songs"]
    for f, g in zip(fijo, nom):
        v = lambda d, k, fmt="{:.2f}": "-" if d.get(k) is None else fmt.format(d[k])
        print(f"  {f['song'][:40]:<40} {'L' if g['lyrics'] else ' '}  {v(f, 'sec_f2')}/{v(f, 'sec_names')} -> "
              f"{v(g, 'sec_f2')}/{v(g, 'sec_names')}  chorus {g.get('chorus_right_bars', 0)}/{g.get('chorus_ref_bars', 0)}"
              f" (we say {g.get('chorus_est_bars', 0)})  preview {v(f, 'preview_chorus', '{}')} -> {v(g, 'preview_chorus', '{}')}")
    destino = ruta_resultado(f"sections-{Path(a.output).name}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"output": a.output, "variants": resultados}, ensure_ascii=False, indent=1),
                       encoding="utf-8")
    print(f"\n-> {destino}")


# ---------------------------------------------------------------- guitar (roadmap G1, G2; guitar bench, 11-12-2026)
GUITARRA_ESTANDAR = [40, 45, 50, 55, 59, 64]    # E2 A2 D3 G3 B3 E4: Rocksmith guitar tuning offsets are relative to these
TIPOS_GUITARRA = ("lead", "rhythm", "combo")
# which official arrangement each part of the guitar score is measured against, in order of preference: chords on the
# rhythm part (the chords), single notes on the lead part (riffs, melodies, solos). --ref forces one for both.
REF_ACORDES = ("rhythm", "combo", "lead")
REF_NOTAS = ("lead", "combo", "rhythm")
MUESTRAS_PULSO = 8          # points of each beat where the sounding chord is looked up (majority wins)
CUERDA_LIBRE_S = 2.0        # an event without sustain rings until the next one, at most this long
MIN_NOTAS_SUELTAS = 10      # a song's single-note part is scored from this many official notes
INTERVALOS = {"maj": (0, 4, 7), "min": (0, 3, 7)}
NOMBRES_NOTA = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def leer_guitarra(ruta, pad):
    """The complete arrangement of a Rocksmith guitar XML (lead, rhythm, combo or ours), in song time: for each phrase,
    its hardest level, as the game plays it at 100 %. Returns a dict with 'eventos' [(t, sorted sounding MIDI pitches,
    sustain, is_chord)] (simultaneous notes are one chord event), 'formas' [(t0, t1, template pitches, is_arpeggio)]
    (the hand shapes: the chord the hand holds), 'beats' (every ebeat) and 'cents'. Sounding pitch: open string + tuning
    offset + fret; fret 0 with a capo is the capo's fret (as Rocksmith2014.NET does); cents are added and rounded, so
    every side is compared as it sounds."""
    raiz = ET.parse(ruta).getroot()
    tun = raiz.find("tuning")
    offsets = [int(tun.get(f"string{i}", 0)) for i in range(6)] if tun is not None else [0] * 6
    try:
        capo = int((raiz.findtext("capo") or "0").strip() or 0)
    except ValueError:
        capo = 0
    try:
        cents = float((raiz.findtext("centOffset") or "0").strip() or 0)
    except ValueError:
        cents = 0.0
    abiertas = [b + o for b, o in zip(GUITARRA_ESTANDAR, offsets)]

    def suena(s, f):
        f = capo if (capo > 0 and f == 0) else f
        return int(round(abiertas[s] + f + cents / 100.0))

    plantillas = []
    for ct in _hijos(raiz, "chordTemplates"):
        trastes = [int(ct.get(f"fret{i}", -1)) for i in range(6)]
        nombre = (ct.get("displayName") or ct.get("chordName") or "")
        plantillas.append((sorted(suena(s, f) for s, f in enumerate(trastes) if f >= 0), nombre.endswith("-arp")))
    niveles = {int(lv.get("difficulty", k)): lv for k, lv in enumerate(_hijos(raiz, "levels"))}

    def del_nivel(nivel):
        notas, formas = [], []
        for n in _hijos(nivel, "notes"):
            s, f = int(n.get("string")), int(n.get("fret"))
            if 0 <= s < 6 and f >= 0:
                notas.append((float(n.get("time")), suena(s, f), float(n.get("sustain") or 0), False))
        for ch in _hijos(nivel, "chords"):
            t = float(ch.get("time"))
            hijas = ch.findall("chordNote")
            if hijas:
                notas += [(t, suena(int(x.get("string")), int(x.get("fret"))), float(x.get("sustain") or 0), True)
                          for x in hijas if 0 <= int(x.get("string")) < 6 and int(x.get("fret")) >= 0]
            else:
                cid = int(ch.get("chordId", -1))
                if 0 <= cid < len(plantillas):
                    notas += [(t, p, 0.0, True) for p in plantillas[cid][0]]
        for h in _hijos(nivel, "handShapes"):
            cid = int(h.get("chordId", -1))
            if 0 <= cid < len(plantillas) and plantillas[cid][0]:
                formas.append((float(h.get("startTime")), float(h.get("endTime")), plantillas[cid][0], plantillas[cid][1]))
        return notas, formas

    frases = [int(f.get("maxDifficulty", 0)) for f in _hijos(raiz, "phrases")]
    iters = [(float(i.get("time")), int(i.get("phraseId"))) for i in _hijos(raiz, "phraseIterations")]
    notas, formas = [], []
    if iters and frases and niveles:
        limites = [t for t, _ in iters[1:]] + [float("inf")]
        cache = {}
        for (t0, pid), t1 in zip(iters, limites):
            d = max((k for k in niveles if k <= frases[pid]), default=min(niveles))
            if d not in cache:
                cache[d] = del_nivel(niveles[d])
            notas += [n for n in cache[d][0] if t0 - 1e-4 <= n[0] < t1 - 1e-4]
            formas += [h for h in cache[d][1] if t0 - 1e-4 <= h[0] < t1 - 1e-4]
    elif niveles:
        notas, formas = max((del_nivel(lv) for lv in niveles.values()), key=lambda x: len(x[0]))
    # simultaneous notes (within 10 ms) are one event; a chord event is one with 2+ notes or written as a chord
    notas.sort()
    eventos = []
    for t, p, sus, es_acorde in notas:
        if eventos and t - eventos[-1][0] <= 0.01:
            e = eventos[-1]
            eventos[-1] = (e[0], sorted(set(e[1]) | {p}), max(e[2], sus), True)
        else:
            eventos.append((t, [p], sus, es_acorde))
    eventos = [(round(t - pad, 4), ps, sus, ac or len(set(ps)) > 1) for t, ps, sus, ac in eventos]
    formas = sorted((round(a - pad, 4), round(b - pad, 4), ps, arp) for a, b, ps, arp in formas)
    beats = [round(float(b.get("time")) - pad, 4) for b in _hijos(raiz, "ebeats")]
    compases = [round(float(b.get("time")) - pad, 4) for b in _hijos(raiz, "ebeats")
                if int(b.get("measure", -1) or -1) >= 0]
    return {"eventos": eventos, "formas": formas, "beats": beats, "compases": compases, "cents": cents, "capo": capo,
            "afinacion": offsets}


def etiqueta_acorde(alturas):
    """(root, kind, bass) of a set of sounding MIDI pitches, as pitch classes 0-11 (C = 0). kind: 'maj', 'min', '5'
    (root and fifth only: a power chord) or 'other' (anything else: sus, octaves, clusters; its root is the bass note).
    A triad's extra notes (sevenths, added notes) don't change it; when two triads fit (Am7 = C + A minor), the one on
    the bass note wins. Two notes a third apart over their lower note count as that triad without its fifth."""
    if not alturas:
        return None
    bajo = min(alturas) % 12
    pcs = {p % 12 for p in alturas}
    if len(pcs) == 2:
        a, b = sorted(pcs, key=lambda x: (x - bajo) % 12)
        iv = (b - a) % 12
        if iv == 7 or iv == 5:                       # root-fifth or fifth-root (inverted power chord: root is the upper)
            raiz = a if iv == 7 else b
            return (raiz, "5", bajo)
        if a == bajo and iv in (3, 4):
            return (a, "min" if iv == 3 else "maj", bajo)
    cand = [(r, q) for r in range(12) for q, ivs in INTERVALOS.items() if all((r + i) % 12 in pcs for i in ivs)]
    if cand:
        cand.sort(key=lambda rq: (rq[0] != bajo, len(pcs) - 3, rq[0], rq[1]))
        return (cand[0][0], cand[0][1], bajo)
    return (bajo, "other", bajo)


def nombre_acorde(e):
    if e is None:
        return "N"
    if e == "mono":
        return "mono"
    r, q, b = e
    txt = NOMBRES_NOTA[r] + {"maj": "", "min": "m", "5": "5", "other": "?", "sus2": "sus2", "sus4": "sus4",
                             "dim": "dim", "aug": "aug"}[q]
    return txt + (f"/{NOMBRES_NOTA[b]}" if b != r else "")


def linea_de_acordes(g):
    """A function t -> what the guitar holds at time t: (root, kind, bass) for a chord, 'mono' for a single note, None
    for nothing. A hand shape counts as its chord for all its length (arpeggios too: the hand holds the chord); outside
    hand shapes, the last event rings for its sustain or until the next event (at most CUERDA_LIBRE_S), unless it was
    played inside a hand shape: then it stops with the shape."""
    import bisect
    formas, eventos = g["formas"], g["eventos"]
    inicios_f = [f[0] for f in formas]
    t_ev = [e[0] for e in eventos]
    etiquetas_ev = [etiqueta_acorde(e[1]) if e[3] else "mono" for e in eventos]
    etiquetas_f = [etiqueta_acorde(f[2]) for f in formas]

    def dentro_de_forma(t):
        i = bisect.bisect_right(inicios_f, t) - 1
        return any(formas[k][0] <= t < formas[k][1] for k in range(i, max(-1, i - 4), -1))
    # an event played inside a hand shape stops with it: it never rings on outside the shape
    en_forma = [dentro_de_forma(x) for x in t_ev]

    def en(t):
        i = bisect.bisect_right(inicios_f, t) - 1
        # hand shapes don't overlap in a valid arrangement; look back a few in case they do
        for k in range(i, max(-1, i - 4), -1):
            if formas[k][0] <= t < formas[k][1]:
                return etiquetas_f[k]
        j = bisect.bisect_right(t_ev, t) - 1
        if j < 0 or en_forma[j]:
            return None
        sig = t_ev[j + 1] if j + 1 < len(t_ev) else float("inf")
        dura = max(eventos[j][2], min(sig - t_ev[j], CUERDA_LIBRE_S))
        return etiquetas_ev[j] if t < t_ev[j] + dura else None
    return en


def etiquetas_por_pulso(g, beats):
    """What each beat [beats[i], beats[i+1]) holds, by majority of MUESTRAS_PULSO points (see linea_de_acordes)."""
    en = linea_de_acordes(g)
    out = []
    for a, b in zip(beats[:-1], beats[1:]):
        votos = {}
        for j in range(MUESTRAS_PULSO):
            e = en(a + (j + 0.5) / MUESTRAS_PULSO * (b - a))
            votos[e] = votos.get(e, 0) + 1
        out.append(max(votos.items(), key=lambda kv: kv[1])[0])
    return out


def _es_acorde(e):
    return isinstance(e, tuple)


# ---- H2 (roadmap G5, phase E0, 18-12-2026): harmonic rhythm and strumming, two columns written before any bench data.
# Both are measured on the official grid (the chord reference's ebeats and its bars: an ebeat with measure >= 0 starts a
# bar; without bars, one every 4 beats), each side on its own, so they say how often a part changes chord and strums
# where it plays chords, not whether the chords are right (that is ch_*):
#   chg_bar    chord changes per bar: on the beats that hold a chord (etiquetas_por_pulso), in order, a beat whose root or
#              kind differs from the previous chord beat's is a change (the bass note left aside; beats with no chord or a
#              single note in between are skipped, they neither count nor reset). Changes / bars with at least one chord
#              beat. The first chord beat of the song is not a change.
#   strum_bar  strums per bar: chord events of the arrangement (2+ notes at once, or written as a chord: every chord the
#              game shows, repeats inside a hand shape too; arpeggio notes are single notes) between the first and the last
#              beat. Strums / bars with at least one strum.
#   *_ref      the same for the official arrangement (the chord reference), *_sim = 100 x (1 - |ours - official| /
#              (ours + official)): 100 when they match, 0 when one side has none (None when the official has none).
# Totals: over the songs with official chords on 20 %+ of their beats (the gate songs), the median per song of each
# side, their ratio (ours / official), the median of *_sim and the songs whose own ratio is within +-30 %. Phase E1's gate
# (accepted 18-12-2026) reads chg_bar: the median per song of ours within +-30 % of the official's.
RITMO_MARGEN = 0.30


def compas_de_pulsos(g, beats):
    """The bar index of each beat [beats[i], beats[i+1]) on an arrangement's bars (-1 before the first bar)."""
    import bisect
    inicios = g.get("compases") or beats[::4]
    return [bisect.bisect_right(inicios, a + 1e-3) - 1 for a in beats[:-1]]


def cambios_por_compas(etiquetas, compas):
    """(changes per bar with chords, changes, bars with chords) of a list of beat labels (see chg_bar)."""
    previo, cambios, con = None, 0, set()
    for e, k in zip(etiquetas, compas):
        if not _es_acorde(e):
            continue
        con.add(k)
        if previo is not None and e[:2] != previo[:2]:
            cambios += 1
        previo = e
    return (cambios / len(con) if con else None), cambios, len(con)


def rasgueos_por_compas(g, beats, inicios):
    """(strums per bar with strums, strums, bars with strums) of an arrangement on the given grid (see strum_bar)."""
    import bisect
    if len(beats) < 2:
        return None, 0, 0
    inicios = inicios or beats[::4]
    por = {}
    for t, _, _, ac in g["eventos"]:
        if ac and beats[0] - 1e-3 <= t < beats[-1]:
            k = bisect.bisect_right(inicios, t + 1e-3) - 1
            por[k] = por.get(k, 0) + 1
    n = sum(por.values())
    return (n / len(por) if por else None), n, len(por)


def parecido_ritmo(nuestro, oficial):
    """100 x (1 - |a - b| / (a + b)); None when the official has none to compare with, 0 when only ours has none."""
    if oficial is None:
        return None
    nuestro = nuestro or 0.0
    return round(100 * (1 - abs(nuestro - oficial) / (nuestro + oficial)), 1) if nuestro + oficial else 100.0


def ritmo_total(fs):
    """The H2 total line over some rows (the gate songs): medians per song, ratio, median similarity, songs within
    +-RITMO_MARGEN."""
    out = {}
    for k in ("chg_bar", "strum_bar"):
        pares = [(f.get(k), f.get(k + "_ref")) for f in fs if f.get(k + "_ref")]
        nuestro = [a or 0.0 for a, _ in pares]
        oficial = [b for _, b in pares]
        sims = [f[k.replace("_bar", "_sim")] for f in fs if f.get(k.replace("_bar", "_sim")) is not None]
        mn = round(float(np.median(nuestro)), 3) if nuestro else None
        mo = round(float(np.median(oficial)), 3) if oficial else None
        out[k] = {"songs": len(pares), "median": mn, "median_ref": mo,
                  "ratio": round(mn / mo, 3) if mn is not None and mo else None,
                  "median_sim": round(float(np.median(sims)), 1) if sims else None,
                  "within": sum(1 for a, b in zip(nuestro, oficial) if abs(a / b - 1) <= RITMO_MARGEN)}
        out[k]["gate"] = out[k]["ratio"] is not None and abs(out[k]["ratio"] - 1) <= RITMO_MARGEN
    return out


def texto_ritmo(r):
    """One line of ritmo_total."""
    def uno(nombre, x):
        if not x or x["median_ref"] is None:
            return f"{nombre}: -"
        return (f"{nombre} ours {x['median']} / official {x['median_ref']} (x{x['ratio']}, "
                f"{'within' if x['gate'] else 'outside'} +-{RITMO_MARGEN:.0%}), similarity {x['median_sim']}, "
                f"{x['within']}/{x['songs']} songs within +-{RITMO_MARGEN:.0%}")
    return ("  H2, median per song: " + uno("chord changes/bar", r.get("chg_bar")) + "\n"
            "                       " + uno("strums/bar", r.get("strum_bar")))


def notas_sueltas(g):
    """The single notes of an arrangement (events of one note), as dicts for emparejar: t and midi (sounding)."""
    return [{"t": t, "midi": ps[0]} for t, ps, _, ac in g["eventos"] if not ac and len(ps) == 1]


def medir_guitarra(ref_acordes, ref_notas, est):
    """Guitar columns of one song (see the module doc and the roadmap, 'Cómo se puntúa la guitarra'). The official
    beats are the beat grid: each beat gets the chord of the chord reference and the chord of our arrangement.
      chord beats  beats where the official arrangement holds a chord
      ch_root      share of chord beats where ours holds a chord with the same root
      ch_compat    same root and not major against minor (a power chord or 'other' takes either third)
      ch_type      same root and the same kind (major, minor, fifth, other): the inversion left aside
      ch_inv       ch_type with the same bass note too (the inversion counts)
      ch_prec      share of the beats where ours holds a chord that hold that same chord (root and kind) officially
      ch_f         F of ch_type and ch_prec
      mono_f       F of the single notes (onset within 50 ms, same sounding pitch, as notes_f of the bass) on the beats
                   where the chord reference holds no chord; mono_pc the same with the octave left aside
      score        100 x (chord beats x ch_f + single-note beats x mono_f) / (both), the part with no official notes
                   left out
      chg_bar, strum_bar (and _ref, _sim)  H2: chord changes and strums per bar, ours and official (see above
                   compas_de_pulsos); they don't enter the score"""
    beats = ref_acordes["beats"]
    ref = etiquetas_por_pulso(ref_acordes, beats)
    nuestra = etiquetas_por_pulso(est, beats)
    n_ac = sum(1 for e in ref if _es_acorde(e))
    raiz = compat = tipo = inv = 0
    for r, e in zip(ref, nuestra):
        if not (_es_acorde(r) and _es_acorde(e)) or r[0] != e[0]:
            continue
        raiz += 1
        if r[1] == e[1]:
            tipo += 1
            compat += 1
            inv += r[2] == e[2]
        elif {r[1], e[1]} != {"maj", "min"}:
            compat += 1
    est_ac = [(r, e) for r, e in zip(ref, nuestra) if _es_acorde(e)]
    prec_ok = sum(1 for r, e in est_ac if _es_acorde(r) and r[:2] == e[:2])
    fr = lambda a, b: a / b if b else None
    ch_type, ch_prec = fr(tipo, n_ac), fr(prec_ok, len(est_ac))
    ch_f = (2 * ch_type * ch_prec / (ch_type + ch_prec) if ch_type and ch_prec else 0.0) if n_ac else None
    # single notes: only where the chord reference holds no chord (on chord beats the chord columns judge)
    import bisect

    def fuera_de_acordes(t):
        i = bisect.bisect_right(beats, t) - 1
        return not (0 <= i < len(ref) and _es_acorde(ref[i]))
    rn = [n for n in notas_sueltas(ref_notas) if fuera_de_acordes(n["t"])] if ref_notas else []
    en = [n for n in notas_sueltas(est) if fuera_de_acordes(n["t"])]
    mono_f = mono_pc = None
    n_mono = 0
    if len(rn) >= MIN_NOTAS_SUELTAS:
        ok = len(emparejar(rn, en, TOL_NOTA, lambda a, b: a["midi"] == b["midi"]))
        ok_pc = len(emparejar(rn, en, TOL_NOTA, lambda a, b: a["midi"] % 12 == b["midi"] % 12))
        mono_f, mono_pc = f1(len(rn), len(en), ok), f1(len(rn), len(en), ok_pc)
        n_mono = len({bisect.bisect_right(beats, n["t"]) for n in rn})
    partes = [(n_ac, ch_f)] if n_ac else []
    partes += [(n_mono, mono_f)] if mono_f is not None else []
    peso = sum(p for p, _ in partes)
    score = 100 * sum(p * v for p, v in partes) / peso if peso else None
    r4 = lambda x: None if x is None else round(x, 4)
    # H2 (phase E0): harmonic rhythm and strums per bar, each side on the official grid
    compas = compas_de_pulsos(ref_acordes, beats)
    chg_o, chg_on, chg_ob = cambios_por_compas(ref, compas)
    chg_e, chg_en, chg_eb = cambios_por_compas(nuestra, compas)
    inicios = ref_acordes.get("compases")
    str_o, str_on, str_ob = rasgueos_por_compas(ref_acordes, beats, inicios)
    str_e, str_en, str_eb = rasgueos_por_compas(est, beats, inicios)
    r3 = lambda x: None if x is None else round(x, 3)
    ritmo = {"chg_bar": r3(chg_e), "chg_bar_ref": r3(chg_o), "chg_sim": parecido_ritmo(chg_e, chg_o),
             "chg_counts": [chg_en, chg_eb, chg_on, chg_ob],
             "strum_bar": r3(str_e), "strum_bar_ref": r3(str_o), "strum_sim": parecido_ritmo(str_e, str_o),
             "strum_counts": [str_en, str_eb, str_on, str_ob]}
    return {**ritmo, "beats": len(ref), "chord_beats": n_ac, "est_chord_beats": len(est_ac),
            "ch_root": r4(fr(raiz, n_ac)), "ch_compat": r4(fr(compat, n_ac)), "ch_type": r4(ch_type),
            "ch_inv": r4(fr(inv, n_ac)), "ch_prec": r4(ch_prec), "ch_f": r4(ch_f),
            "ch_kinds": {k: sum(1 for e in ref if _es_acorde(e) and e[1] == k) for k in ("maj", "min", "5", "other")},
            "mono_ref": len(rn), "mono_est": len(en), "mono_beats": n_mono, "mono_f": r4(mono_f),
            "mono_pc": r4(mono_pc), "score": None if score is None else round(score, 2),
            "_ref": ref, "_est": nuestra}


def guitarras_oficiales(ref):
    """{kind: path} of the official guitar arrangements of a reference's song (datos/extracted/<key>/*_RS2.xml, taken
    out by 'prepare' since the guitar bench)."""
    carpeta = DATOS / "extracted" / nombre_archivo(str(ref.get("dlc_key") or ""))
    return {t: carpeta / f"{t}_RS2.xml" for t in TIPOS_GUITARRA if (carpeta / f"{t}_RS2.xml").exists()}


def referencias_guitarra(ref, forzar=None):
    """(chord reference, single-note reference, their kinds) for a song, read in song time; None if it has no guitar."""
    oficiales = guitarras_oficiales(ref)
    if not oficiales:
        return None
    if forzar:
        if forzar not in oficiales:
            return None
        ta = tn = forzar
    else:
        ta = next(t for t in REF_ACORDES if t in oficiales)
        tn = next(t for t in REF_NOTAS if t in oficiales)
    ga = leer_guitarra(oficiales[ta], 0.0)
    gn = ga if tn == ta else leer_guitarra(oficiales[tn], 0.0)
    return ga, gn, ta, tn


def totales_guitarra(filas):
    """Mean score, pooled chord columns (every chord beat of the bench counts the same) and the 1.0 -> 1.x gate."""
    con = [f for f in filas if f.get("score") is not None]
    ac = [f for f in filas if f.get("chord_beats")]
    n = sum(f["chord_beats"] for f in ac)
    pool = lambda k: round(sum((f.get(k) or 0) * f["chord_beats"] for f in ac) / n, 4) if n else None
    ne = sum(f["est_chord_beats"] for f in ac)
    prec = round(sum((f.get("ch_prec") or 0) * f["est_chord_beats"] for f in ac) / ne, 4) if ne else None
    mono = [f for f in filas if f.get("mono_f") is not None]
    mediana = lambda k: round(float(np.median([f[k] for f in ac])), 4) if ac else None
    con_acordes = [f for f in ac if f["chord_beats"] >= 0.2 * f["beats"]]
    return {"songs": len(filas), "score": round(float(np.mean([f["score"] for f in con])), 2) if con else None,
            "chord_beats": n, "ch_root": pool("ch_root"), "ch_compat": pool("ch_compat"), "ch_type": pool("ch_type"),
            "ch_inv": pool("ch_inv"), "ch_prec": prec, "median_ch_type": mediana("ch_type"),
            "median_ch_compat": mediana("ch_compat"),
            "mono_f": round(float(np.mean([f["mono_f"] for f in mono])), 4) if mono else None,
            "songs_with_chords": len(con_acordes),
            "type_over_80": sum(1 for f in con_acordes if (f.get("ch_type") or 0) > 0.8),
            "compat_over_80": sum(1 for f in con_acordes if (f.get("ch_compat") or 0) > 0.8),
            "compat_over_70": sum(1 for f in con_acordes if (f.get("ch_compat") or 0) > 0.7),
            "rhythm": ritmo_total(con_acordes)}


def tabla_guitarra(filas, t, titulo):
    p = lambda x: "  -  " if x is None else f"{x:5.3f}"
    print(f"\n{titulo}")
    print(f"{'song':44} {'score':>6} {'ref':>9} {'beats':>5} {'chord':>5} {'root':>5} {'compat':>6} {'type':>5} "
          f"{'inv':>5} {'prec':>5} {'mono F':>6} {'notes':>9} {'chg/bar':>11} {'strum/bar':>11}")
    q = lambda a, b: f"{'-' if a is None else f'{a:.1f}'}/{'-' if b is None else f'{b:.1f}'}"
    for f in filas:
        print(f"{f['song'][:44]:44} {f['score'] if f['score'] is not None else '-':>6} {f['refs']:>9} {f['beats']:>5} "
              f"{f['chord_beats']:>5} {p(f['ch_root'])} {p(f['ch_compat']):>6} {p(f['ch_type'])} {p(f['ch_inv'])} "
              f"{p(f['ch_prec'])} {p(f['mono_f']):>6} {f['mono_est']:>4}/{f['mono_ref']:<4} "
              f"{q(f.get('chg_bar'), f.get('chg_bar_ref')):>11} {q(f.get('strum_bar'), f.get('strum_bar_ref')):>11}")
    print(f"TOTAL {t['songs']} songs: score {t['score']} · chord beats {t['chord_beats']} · root {t['ch_root']} · "
          f"compat {t['ch_compat']} · type {t['ch_type']} · with inversion {t['ch_inv']} · precision {t['ch_prec']} · "
          f"single notes F {t['mono_f']}")
    print(f"  median per song: type {t['median_ch_type']}, compat {t['median_ch_compat']} · songs with chords on 20 %+ "
          f"of their beats: {t['songs_with_chords']}, type > 80 %: {t['type_over_80']}, compat > 80 %: "
          f"{t['compat_over_80']}, compat > 70 %: {t['compat_over_70']}")
    print(texto_ritmo(t.get("rhythm") or {}) + "\n  (ours/official, over the songs with chords on 20 %+ of their beats)")


def puntuar_guitarras(pares, forzar=None):
    """[(reference dict, our guitar XML, pad)] -> rows of medir_guitarra (songs without an official guitar left out)."""
    filas = []
    for ref, xml, pad in pares:
        rg = referencias_guitarra(ref, forzar)
        if rg is None:
            continue
        ga, gn, ta, tn = rg
        m = medir_guitarra(ga, gn, leer_guitarra(xml, pad))
        m.pop("_ref"); m.pop("_est")
        filas.append({"song": ref["song"], "refs": ta if ta == tn else f"{ta[:3]}+{tn[:3]}", "file": Path(xml).name,
                      **m})
    return filas


def cmd_guitar(a):
    """Scores a guitar transcription (a Rocksmith guitar XML of ours, such as the test guitar of G0 or, later, G1's)
    against the official guitar arrangements of the bench songs, for every song of an output folder that has one."""
    refs = [json.loads(r.read_text(encoding="utf-8")) for r in sorted(dir_refs().glob("*.json"))]
    pares = []
    for ref in refs:
        carpeta = buscar_carpeta(ref, a.output)
        if carpeta is None:
            continue
        xmls = sorted(carpeta.glob(a.file))
        if not xmls:
            continue
        diag = {}
        if (carpeta / "diagnostico.json").exists():
            diag = json.loads((carpeta / "diagnostico.json").read_text(encoding="utf-8"))
        try:
            pad = silencio_inicial(carpeta, diag)
        except SystemExit:
            pad = 0.0                        # a folder made by hand, in song time
        pares.append((ref, xmls[0], pad))
    if not pares:
        raise SystemExit(f"No song of {a.output} has a guitar XML ({a.file}).")
    filas = puntuar_guitarras(pares, a.ref)
    if not filas:
        raise SystemExit("None of those songs has an official guitar arrangement in datos/extracted: run preparar.bat "
                         "again (it takes out the guitar arrangements of the songs already in the bench).")
    t = totales_guitarra(filas)
    tabla_guitarra(filas, t, f"Guitar ({a.file}) against the official arrangements")
    etiqueta = a.label or f"guitar-{Path(a.output).name}"
    destino = ruta_resultado(f"{etiqueta}")
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"output": str(a.output), "file": a.file, "songs": filas, "total": t},
                                  ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n-> {destino}")


# ---------------------------------------------------------------- chord baseline (madmom), before G1
RECONOCEDORES = ("cnn", "deepchroma")


def wav_para_madmom(c, audio):
    """madmom reads .wav by itself but needs ffmpeg in the PATH for anything else (the bench's .ogg, the .flac stems),
    and on Windows it isn't there: the audio goes through auto-cdlc's own ffmpeg into a 44.1 kHz mono .wav in the temporary
    folder (one per kind of input, replaced for every song)."""
    import tempfile
    destino = Path(tempfile.gettempdir()) / f"auto-cdlc-banco-madmom-{Path(audio).suffix.lstrip('.') or 'x'}.wav"
    if destino.exists():
        destino.unlink()
    c.ffmpeg("-i", str(audio), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(destino))
    return destino


def acordes_madmom(wav, reconocedor="cnn"):
    """[(start, end, (root, kind, bass) or None)] from madmom's chord recognizer (major/minor and no chord): 'cnn' is
    the CNN features + CRF (Korzeniowski and Widmer, 2016), 'deepchroma' the deep chroma + CRF (Korzeniowski and
    Widmer, 2016). Both come with madmom (already a dependency). Labels in root position: bass = root."""
    from madmom.features.chords import (CNNChordFeatureProcessor, CRFChordRecognitionProcessor,
                                        DeepChromaChordRecognitionProcessor)
    from madmom.audio.chroma import DeepChromaProcessor
    if reconocedor == "cnn":
        seg = CRFChordRecognitionProcessor()(CNNChordFeatureProcessor()(str(wav)))
    else:
        seg = DeepChromaChordRecognitionProcessor()(DeepChromaProcessor()(str(wav)))
    out = []
    for ini, fin, lab in seg:
        e = None
        if lab not in ("N", "X") and ":" in lab:
            raiz, q = lab.split(":")
            r = NOMBRES_NOTA.index(raiz.replace("Db", "C#").replace("Eb", "D#").replace("Gb", "F#")
                                   .replace("Ab", "G#").replace("Bb", "A#"))
            e = (r, "min" if q.startswith("min") else "maj", r)
        out.append((float(ini), float(fin), e))
    return out


def en_rejilla(segmentos, beats):
    """The chord of each beat [beats[i], beats[i+1]): the segment that covers most of it (None: no chord)."""
    out = []
    for a, b in zip(beats[:-1], beats[1:]):
        votos = {}
        for ini, fin, e in segmentos:
            solape = min(b, fin) - max(a, ini)
            if solape > 0:
                votos[e] = votos.get(e, 0) + solape
        out.append(max(votos.items(), key=lambda kv: kv[1])[0] if votos else None)
    return out


def trastes_cejilla(e):
    """An E-shape barre chord for a (root, kind, bass) label: (frets of the 6 strings, sounding pitches)."""
    r, q, _ = e
    f = (r - 4) % 12                     # root on the low E string
    trastes = {"maj": [f, f + 2, f + 2, f + 1, f, f], "min": [f, f + 2, f + 2, f, f, f],
               "5": [f, f + 2, f + 2, -1, -1, -1],
               # BTC's large vocabulary (G4, stage 1): E-shape sus and the E dim / E aug shapes moved up the neck
               "sus2": [f, f + 2, f + 4, f + 4, f, f], "sus4": [f, f + 2, f + 2, f + 2, f, f],
               "dim": [f, f + 1, f + 2, f, -1, -1], "aug": [f, f + 3, f + 2, f + 1, f + 1, f]
               }.get(q, [f, f + 2, f + 2, f + 1, f, f])
    return trastes


def escribir_xml_acordes(ruta, eventos, beats, fin):
    """A minimal Rocksmith guitar XML (E standard, one level) with one strummed chord per event and a hand shape for
    each run of the same chord: [(t, label)] events, the beat grid and the song end. What the guitar score reads."""
    plantillas, ids = [], {}
    for _, e in eventos:
        if e not in ids:
            ids[e] = len(plantillas)
            plantillas.append(e)
    L = ['<?xml version="1.0" encoding="UTF-8"?>', '<song version="8">', '  <title>chord baseline</title>',
         '  <arrangement>Rhythm</arrangement>', '  <capo>0</capo>',
         '  <tuning string0="0" string1="0" string2="0" string3="0" string4="0" string5="0" />',
         f'  <songLength>{fin:.3f}</songLength>', f'  <ebeats count="{len(beats)}">']
    L += [f'    <ebeat time="{t:.3f}" measure="{k // 4 + 1}" />' if k % 4 == 0 else f'    <ebeat time="{t:.3f}" />'
          for k, t in enumerate(beats)]
    L += ['  </ebeats>', '  <phrases count="1">', '    <phrase maxDifficulty="0" name="default" />', '  </phrases>',
          '  <phraseIterations count="1">', f'    <phraseIteration time="{beats[0] if beats else 0:.3f}" phraseId="0" />',
          '  </phraseIterations>', f'  <chordTemplates count="{len(plantillas)}">']
    for e in plantillas:
        tr = trastes_cejilla(e)
        L.append(f'    <chordTemplate chordName="{nombre_acorde(e)}" displayName="{nombre_acorde(e)}" '
                 + " ".join(f'fret{i}="{x}"' for i, x in enumerate(tr)) + " "
                 + " ".join(f'finger{i}="-1"' for i in range(6)) + " />")
    L += ['  </chordTemplates>', '  <levels count="1">', '    <level difficulty="0">', '      <notes count="0" />',
          f'      <chords count="{len(eventos)}">']
    L += [f'        <chord time="{t:.3f}" chordId="{ids[e]}" />' for t, e in eventos]
    L.append('      </chords>')
    # a hand shape over each run of the same chord, until the next different event (or the song end)
    formas = []
    for k, (t, e) in enumerate(eventos):
        if formas and formas[-1][2] == e and abs(formas[-1][1] - t) < 1e-6:
            pass
        else:
            formas.append([t, t, e])
        formas[-1][1] = eventos[k + 1][0] if k + 1 < len(eventos) else fin
    L.append(f'      <handShapes count="{len(formas)}">')
    L += [f'        <handShape chordId="{ids[e]}" startTime="{a:.3f}" endTime="{b:.3f}" />' for a, b, e in formas]
    L += ['      </handShapes>', '    </level>', '  </levels>', '</song>']
    Path(ruta).write_text("\n".join(L) + "\n", encoding="utf-8")


def eventos_en_rejilla(segmentos, beats):
    """One chord on every beat whose chord is not 'no chord' (a strum per beat)."""
    return [(a, e) for a, e in zip(beats[:-1], en_rejilla(segmentos, beats)) if e is not None]


def eventos_crudos(segmentos, beats=None):
    """One chord at the start of each recognizer segment, and on every beat inside it (so a long chord is still
    strummed), but at the recognizer's times: what the grid costs is the difference with eventos_en_rejilla."""
    out = []
    for ini, fin, e in segmentos:
        if e is None:
            continue
        out.append((ini, e))
        out += [(b, e) for b in (beats or []) if ini + 0.05 < b < fin - 0.05]
    return sorted(out)


def stem_guardado(carpeta, nombre="other"):
    """A stem the run kept for the song (run --keep-stems, the default since Banco 2): <song folder>/stems/demucs_<nombre>.ogg."""
    if carpeta is None:
        return None
    p = Path(carpeta) / "stems" / f"demucs_{nombre}.ogg"
    return p if p.exists() else None


def stem_other(c, audio, cache, carpeta=None):
    """The 'other' stem of Demucs (hdemucs_mmi, the model auto-cdlc uses: guitars, keys and the rest that is not
    drums, bass or vocals) of a bench song: the one the run kept in the song's folder if it has it (run --keep-stems);
    otherwise separated once and kept in datos/stems, with auto-cdlc's fixed Demucs seed (the same stem every time)."""
    guardado = stem_guardado(carpeta)
    if guardado is not None:
        return guardado
    destino = cache / f"{Path(audio).stem}_other.flac"
    if destino.exists():
        return destino
    import tempfile
    import soundfile as sf
    from audio_separator.separator import Separator
    tmp = Path(tempfile.mkdtemp(prefix="banco-other-"))
    try:
        wav = tmp / "mezcla.wav"
        c.ffmpeg("-i", str(audio), "-ac", "2", "-ar", "44100", str(wav))
        sep = Separator(output_dir=str(tmp), model_file_dir=str(RAIZ / "models"), output_format="WAV", log_level=40)
        sep.load_model(model_filename=c.MODELOS_SEPARACION["demucs"])
        with c.con_semilla():
            salidas = [Path(s) if Path(s).is_absolute() else tmp / s for s in sep.separate(str(wav))]
        otro = next(p for p in salidas if "(Other)" in p.name)
        y, sr = sf.read(str(otro))
        cache.mkdir(parents=True, exist_ok=True)
        sf.write(str(destino), y, sr, format="FLAC")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return destino


# ---- G4, stage 1 (18-12-2026; document "Modelos para la guitarra de auto-cdlc"): separate the guitar before looking
# for chords, and a large-vocabulary recognizer. Measured on CPU (decision of the user: GPU only later, as an option).
# Sources for 'chords': g6s = the guitar stem of Demucs htdemucs_6s (MIT; in auto-cdlc's audio-separator), gsw = the
# guitar stem of BS-Roformer SW (jarredou; community weights, licence not stated; ~700 MB, slow on CPU). Recognizer
# btc = BTC (Park et al., ISMIR 2019), large vocabulary (170 classes): code MIT, weights non-commercial, downloaded once
# from the official repository at a fixed commit and checked (datos/btc). Its 7ths and 6ths are written as their triad
# (the guitar score reads Am7 as A minor anyway), sus2 / sus4 / dim / aug with their own shapes.
SEPARADORES_GUITARRA = {"g6s": "htdemucs_6s.yaml", "gsw": "BS-Roformer-SW.ckpt"}
BTC_COMMIT = "2682317be668032e6e4b269ded36adaa2ad57df0"
BTC_ARCHIVOS = {"btc_model.py": "b8cc0b66f3e7bc92e9703ea408bce21d8a39b10c3133cb2ab569c285fceb3a27",
                "utils/transformer_modules.py": "a68458094e1af876b021d3f955b70f52382c30a818bb51aff908ffec35310ece",
                "utils/hparams.py": "101669dda58b2976ea9d0eb26f78b3a1d0b034f141a25d9687e15cd3096d70bf",
                "run_config.yaml": "47ee1db8753d5e3cd2fceea1204c87e4d050ff54b59276f966ef4834962a8756",
                "LICENSE": "7439cc22ff2efee600131dc5d800ab1204d8076a1a815d842a0319782520fc85",
                "test/btc_model_large_voca.pt": "1673d23f8f9a55ae7f9e8b80a51da616debb22675b8d8b67ea6ce0ef37b0ab51"}
BTC_CALIDADES = ['min', 'maj', 'dim', 'aug', 'min6', 'maj6', 'min7', 'minmaj7', 'maj7', '7', 'dim7', 'hdim7', 'sus2', 'sus4']
BTC_TIPO = {"min": "min", "min6": "min", "min7": "min", "minmaj7": "min", "maj": "maj", "maj6": "maj", "maj7": "maj",
            "7": "maj", "dim": "dim", "dim7": "dim", "hdim7": "dim", "aug": "aug", "sus2": "sus2", "sus4": "sus4"}
# Stage 1's decision, written before the data (the document's table): a source or recognizer wins if, pooled over the
# gate songs (official chords on 20 %+ of their beats, as chordrules), ch_prec rises 10 points or more over madmom on
# the mix (mix-cnn-grid) or ch_type rises 5 or more, and in both cases ch_compat loses at most 1 point. Validation must
# move the same way (rule 6). Silence where the guitar is quiet is a rule-5 diagnostic first: the guitar stem's level on
# each official beat must separate "official chord" from "no official chord" with AUC >= 0.80 (or <= 0.20).
PUERTA_G4_1 = {"prec": 0.10, "tipo": 0.05, "compat_baja": 0.01, "auc": 0.80}


def stem_guitarra(c, audio, cache, fuente):
    """The guitar stem of a bench song with htdemucs_6s (g6s, with auto-cdlc's Demucs seed) or BS-Roformer SW (gsw),
    separated once on CPU and kept in datos/stems (<song>_guitar-<source>.flac)."""
    destino = cache / f"{Path(audio).stem}_guitar-{fuente}.flac"
    if destino.exists():
        return destino
    import tempfile
    import soundfile as sf
    from audio_separator.separator import Separator
    tmp = Path(tempfile.mkdtemp(prefix="banco-guitar-"))
    try:
        wav = tmp / "mezcla.wav"
        c.ffmpeg("-i", str(audio), "-ac", "2", "-ar", "44100", str(wav))
        sep = Separator(output_dir=str(tmp), model_file_dir=str(RAIZ / "models"), output_format="WAV", log_level=40)
        sep.load_model(model_filename=SEPARADORES_GUITARRA[fuente])
        with c.con_semilla():
            salidas = [Path(x) if Path(x).is_absolute() else tmp / x for x in sep.separate(str(wav))]
        guitarra = next(x for x in salidas if "(guitar)" in x.name.lower())
        y, sr = sf.read(str(guitarra))
        cache.mkdir(parents=True, exist_ok=True)
        sf.write(str(destino), y, sr, format="FLAC")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return destino


def preparar_btc():
    """BTC's inference code and large-vocabulary weights from the official repository at BTC_COMMIT, downloaded once to
    datos/btc and checked against BTC_ARCHIVOS (only what inference needs: no training code, no mir_eval)."""
    import hashlib
    import urllib.request
    base = DATOS / "btc"
    for rel, suma in BTC_ARCHIVOS.items():
        ruta = base / rel
        if ruta.exists() and hashlib.sha256(ruta.read_bytes()).hexdigest() == suma:
            continue
        ruta.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://raw.githubusercontent.com/jayg996/BTC-ISMIR19/{BTC_COMMIT}/{rel}"
        print(f"  (downloading BTC: {rel})", flush=True)
        with urllib.request.urlopen(url, timeout=120) as r:
            datos = r.read()
        if hashlib.sha256(datos).hexdigest() != suma:
            raise RuntimeError(f"BTC: {rel} does not match its checksum")
        ruta.write_bytes(datos)
    (base / "utils" / "__init__.py").touch()
    return base


_BTC = {}


def cargar_btc():
    """BTC's model on CPU (once per run). Its modules are imported under their own names and taken out of sys.modules
    again, so its 'utils' package doesn't clash with anything else."""
    if "modelo" in _BTC:
        return _BTC["modelo"]
    import importlib
    import sys
    import torch
    base = preparar_btc()
    antes = {k: v for k, v in sys.modules.items() if k == "utils" or k.startswith("utils.") or k == "btc_model"}
    for k in antes:
        sys.modules.pop(k)
    sys.path.insert(0, str(base))
    try:
        bm = importlib.import_module("btc_model")
        import yaml                    # its HParams.load uses yaml.load without a Loader (gone in PyYAML 6)
        config = bm.HParams(**yaml.safe_load((base / "run_config.yaml").read_text(encoding="utf-8")))
    finally:
        sys.path.remove(str(base))
        for k in [k for k in sys.modules if k == "utils" or k.startswith("utils.") or k == "btc_model"]:
            sys.modules.pop(k)
        sys.modules.update(antes)
    config.feature["large_voca"] = True
    config.model["num_chords"] = 170
    viejo = "float" in np.__dict__
    np.float = float                   # BTC (2019) builds its timing signal with np.float, gone in NumPy 1.24
    try:
        modelo = bm.BTC_model(config=config.model)
    finally:
        if not viejo:
            del np.float
    ck = torch.load(str(base / "test" / "btc_model_large_voca.pt"), map_location="cpu", weights_only=False)
    modelo.load_state_dict(ck["model"])
    modelo.eval()
    _BTC["modelo"] = (modelo, config, ck["mean"], ck["std"])
    return _BTC["modelo"]


def acordes_btc(audio):
    """[(start, end, (root, kind, bass) or None)] from BTC's large vocabulary on an audio file (its own features: CQT
    of 144 bins, 24 per octave, at 22.05 kHz, in 10 s pieces, as its test.py). Kinds: maj, min, sus2, sus4, dim, aug."""
    import librosa
    import torch
    modelo, config, media, desv = cargar_btc()
    sr = config.mp3["song_hz"]
    y, _ = librosa.load(str(audio), sr=sr, mono=True)
    trozo = int(sr * config.mp3["inst_len"])
    cqt = lambda x: librosa.cqt(x, sr=sr, n_bins=config.feature["n_bins"],
                                bins_per_octave=config.feature["bins_per_octave"], hop_length=config.feature["hop_length"])
    partes = [cqt(y[i:i + trozo]) for i in range(0, len(y), trozo) if len(y[i:i + trozo]) > 0]
    f = np.log(np.abs(np.concatenate(partes, axis=1)) + 1e-6).T
    f = (f - media) / desv
    paso = config.mp3["inst_len"] / config.model["timestep"]
    n = config.model["timestep"]
    relleno = n - (f.shape[0] % n)
    f = np.pad(f, ((0, relleno), (0, 0)))
    pred = []
    with torch.no_grad():
        x = torch.tensor(f, dtype=torch.float32).unsqueeze(0)
        for t in range(f.shape[0] // n):
            sa, _ = modelo.self_attn_layers(x[:, n * t:n * (t + 1), :])
            p, _ = modelo.output_layer(sa)
            pred += [int(v) for v in p.squeeze().reshape(-1).tolist()]
    pred = pred[:len(pred) - relleno]

    def etiqueta(i):
        if i >= 168:                  # 168 X (unknown), 169 N (no chord)
            return None
        r, q = i // 14, BTC_CALIDADES[i % 14]
        return (r, BTC_TIPO[q], r)
    out, ini = [], 0
    for k in range(1, len(pred) + 1):
        if k == len(pred) or pred[k] != pred[ini]:
            out.append((round(ini * paso, 3), round(k * paso, 3), etiqueta(pred[ini])))
            ini = k
    return out


def diagnostico_nivel_guitarra(stem, ref_acordes):
    """Rule 5 for 'silence where the guitar is quiet': the guitar stem's level (RMS in dB below the song's 95th percentile
    of beat levels) on each official beat, with what the official chord reference holds there."""
    import soundfile as sf
    y, sr = sf.read(str(stem), always_2d=True)
    y = y.mean(axis=1)
    beats = ref_acordes["beats"]
    oficial = etiquetas_por_pulso(ref_acordes, beats)
    nivel = []
    for a, b in zip(beats[:-1], beats[1:]):
        x = y[int(max(a, 0) * sr):int(max(b, 0) * sr)]
        nivel.append(10 * np.log10(np.mean(x ** 2) + 1e-12) if len(x) else -120.0)
    if not nivel:
        return []
    tope = float(np.percentile(nivel, 95))
    return [(v - tope, "chord" if _es_acorde(e) else ("mono" if e == "mono" else "none")) for v, e in zip(nivel, oficial)]


def resumen_g4_1(resultados, diag_nivel):
    """Stage 1's decision (PUERTA_G4_1) over the 'grid' variants against mix-cnn-grid, and the rule-5 diagnostic of the
    guitar stems' level."""
    base = resultados.get("mix-cnn-grid")
    if not base:
        print("\n(G4 stage 1: no mix-cnn-grid variant to compare with: add --source mix --recognizer cnn)")
        return None
    puerta = {f["song"] for f in base["songs"] if f["chord_beats"] and f["chord_beats"] >= 0.2 * f["beats"]}
    m = resumen_g1(base["songs"], puerta)
    print(f"\nG4 stage 1, written before the data: against madmom on the mix (mix-cnn-grid), pooled over the "
          f"{m['songs']} gate songs ({m['chord_beats']} official chord beats): ch_prec +{PUERTA_G4_1['prec']:.0%} or "
          f"ch_type +{PUERTA_G4_1['tipo']:.0%}, and ch_compat down {PUERTA_G4_1['compat_baja']:.0%} at most.")
    print(f"{'variant':24} {'root':>6} {'compat':>6} {'type':>6} {'prec':>6} {'d.compat':>8} {'d.type':>7} {'d.prec':>7}"
          f" {'ours':>6}  decision")
    out = {"baseline": m, "variants": {}}
    for nombre, r in resultados.items():
        if not nombre.endswith("-grid"):
            continue
        v = resumen_g1(r["songs"], puerta)
        dc, dt, dp = v["ch_compat"] - m["ch_compat"], v["ch_type"] - m["ch_type"], v["ch_prec"] - m["ch_prec"]
        gana = nombre != "mix-cnn-grid" and (dp >= PUERTA_G4_1["prec"] - 1e-9 or dt >= PUERTA_G4_1["tipo"] - 1e-9) \
            and dc >= -PUERTA_G4_1["compat_baja"] - 1e-9
        out["variants"][nombre] = {**v, "d_compat": round(dc, 4), "d_type": round(dt, 4), "d_prec": round(dp, 4),
                                   "wins": gana}
        print(f"{nombre:24} {v['ch_root']:6.3f} {v['ch_compat']:6.3f} {v['ch_type']:6.3f} {v['ch_prec']:6.3f} "
              f"{100 * dc:+8.1f} {100 * dt:+7.1f} {100 * dp:+7.1f} {v['est_chord_beats']:>6}  "
              + ("baseline" if nombre == "mix-cnn-grid" else ("WINS" if gana else "-")))
    for fuente, filas in diag_nivel.items():
        acorde = [v for v, e in filas if e == "chord"]
        resto = [v for v, e in filas if e != "chord"]
        callada = [v for v, e in filas if e == "none"]
        mono = [v for v, e in filas if e == "mono"]
        auc = auc_de(acorde, resto)
        separa = auc is not None and (auc >= PUERTA_G4_1["auc"] or auc <= 1 - PUERTA_G4_1["auc"])
        q = lambda xs: "/".join(f"{x:.1f}" for x in np.percentile(xs, [25, 50, 75])) if xs else "-"
        print(f"  {fuente}: guitar level (dB below the song's 95th percentile), quartiles: official chord {q(acorde)} "
              f"(n {len(acorde)}) | no chord {q(resto)} (n {len(resto)}; nothing held {len(callada)}, a single note held "
              f"{len(mono)}) -> AUC {auc if auc is None else round(auc, 3)} (chord against no chord; against nothing "
              f"held only {auc_de(acorde, callada) and round(auc_de(acorde, callada), 3)}, against single notes "
              f"{auc_de(acorde, mono) and round(auc_de(acorde, mono), 3)}) -> "
              + ("SEPARATES: the silence rule may be built" if separa else "does not separate: no silence rule"))
        out.setdefault("level", {})[fuente] = {"auc": auc, "separates": separa, "n_chord": len(acorde),
                                               "n_rest": len(resto)}
    ganan = [n for n, v in out["variants"].items() if v["wins"]]
    print("  Wins: " + (", ".join(ganan) + " (confirm in validation: the same way, rule 6)" if ganan else "none"))
    return out


# ---- G4, stage 2 (18-12-2026, written before the data; document "Modelos para la guitarra de auto-cdlc"): MuScriptor
# (Kyutai x Mirelo, 2026; code MIT, weights CC-BY-NC 4.0 on Hugging Face after accepting them) transcribes the whole
# mix into notes with their instrument. It runs apart from auto-cdlc (uvx, its own environment, rule 3), on CPU, the
# small model first (decision of the user: GPU only later). Its guitar notes (an instrument name with "guitar" and not
# "bass") become our guitar part, with no rule on top: notes that start within MUSC_JUNTAS_S are one event, a chord when
# they hold 2+ pitches, a single note otherwise; each event rings until its notes end. Scored with the guitar score
# (chords and single notes) against the official arrangements. Decision (the document's table): it wins if the mean
# guitar score rises 10 points or more over madmom on the mix (stage 1 had no winner), or if its single notes reach
# F >= 0.30 (madmom writes none), and in both cases ch_compat (pooled over the gate songs) loses at most 1 point.
# Validation must move the same way (rule 6).
MUSC_VERSION = "0.4.0"
MUSC_JUNTAS_S = 0.04
PUERTA_G4_2 = {"score": 10.0, "mono_f": 0.30, "compat_baja": 0.01}


def notas_muscriptor(audio, cache, modelo):
    """MuScriptor's notes of an audio file [(start, end, MIDI pitch, instrument)], run once with uvx (its own pinned
    environment) and kept as its JSON event stream (cache)."""
    if not cache.exists():
        import subprocess
        cache.parent.mkdir(parents=True, exist_ok=True)
        tmp = cache.with_suffix(".part.json")
        orden = ["uvx", "--from", f"muscriptor=={MUSC_VERSION}", "muscriptor", "transcribe", str(audio),
                 "--model", modelo, "--device", "cpu", "--format", "json", "--output", str(tmp)]
        r = subprocess.run(orden, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0 or not tmp.exists():
            txt = (r.stderr or "") + (r.stdout or "")
            ultimas = " | ".join(l.strip() for l in txt.strip().splitlines()[-4:] if l.strip())[-700:]
            if any(w in txt.lower() for w in ("401 client error", "403 client error", "gatedrepoerror",
                                              "gated repo", "access to model")):
                raise RuntimeError(f"Hugging Face says no: accept the licence at "
                                   f"https://huggingface.co/MuScriptor/muscriptor-{modelo} and log in once with "
                                   f"'uvx hf auth login' (your token stays on your PC). Its message: {ultimas}")
            raise RuntimeError(f"MuScriptor failed: {ultimas}")
        tmp.replace(cache)
    eventos = json.loads(cache.read_text(encoding="utf-8"))
    inicios = {}
    notas = []
    for e in eventos:
        if e.get("type") == "start":
            inicios[e["index"]] = e
        elif e.get("type") == "end" and e.get("start_event_index") in inicios:
            st = inicios.pop(e["start_event_index"])
            notas.append((float(st["start_time"]), float(e["end_time"]), int(st["pitch"]), str(st.get("instrument"))))
    for st in inicios.values():                          # notes still open at the end
        notas.append((float(st["start_time"]), float(st["start_time"]) + 0.5, int(st["pitch"]), str(st.get("instrument"))))
    return sorted(notas)


def guitarra_de_notas(notas):
    """Our guitar part, in the shape leer_guitarra returns, from MuScriptor's guitar notes (see above)."""
    g = [n for n in notas if "guitar" in n[3].lower() and "bass" not in n[3].lower()]
    eventos = []
    for t0, t1, p, _ in g:
        if eventos and t0 - eventos[-1][0] <= MUSC_JUNTAS_S:
            t, ps, fin = eventos[-1]
            eventos[-1] = (t, ps | {p}, max(fin, t1))
        else:
            eventos.append((t0, {p}, t1))
    ev = [(round(t, 4), sorted(ps), round(max(fin - t, 0.0), 4), len(ps) > 1) for t, ps, fin in eventos]
    return {"eventos": ev, "formas": [], "beats": [], "compases": [], "cents": 0.0, "capo": 0, "afinacion": [0] * 6,
            "instrumentos": sorted({n[3] for n in g})}


def cmd_muscriptor(a):
    """G4 stage 2: MuScriptor's guitar notes on the bench songs, scored like 'guitar', against madmom on the mix from a
    'chords' result (PUERTA_G4_2)."""
    if getattr(a, "stage", None) == "2c":
        a.label = a.label or "g4-2c"
        return cmd_muscriptor_2c(a)
    if getattr(a, "stage", None) == "i8":
        a.label = a.label or "g4-i8"
        return cmd_muscriptor_i8(a)
    if getattr(a, "stage", None) == "j4":
        a.label = a.label or "j4"
        return cmd_muscriptor_j4(a)
    if getattr(a, "stage", None) == "f1":
        a.label = a.label or "f1"
        return cmd_muscriptor_f1(a)
    if getattr(a, "stage", None) == "j6b":
        a.label = a.label or "j6b"
        return cmd_muscriptor_j6b(a)
    if getattr(a, "stage", None) == "k1":
        a.label = a.label or "k1"
        return cmd_muscriptor_k1(a)
    if getattr(a, "stage", None) == "l4":
        a.label = a.label or "l4"
        return cmd_muscriptor_l4(a)
    if getattr(a, "stage", None) in ("m0", "m2", "m5", "n1", "n3", "n5", "b2", "g1", "g2", "d1", "r1", "s1", "q1", "q15", "q16"):
        a.label = a.label or a.stage
        return {"m0": cmd_muscriptor_m0, "m2": cmd_muscriptor_m2, "m5": cmd_muscriptor_m5, "n1": cmd_muscriptor_n1,
                "n3": cmd_muscriptor_n3, "n5": cmd_muscriptor_n5, "b2": cmd_muscriptor_b2, "g1": cmd_muscriptor_g1,
                "g2": cmd_muscriptor_g2, "d1": cmd_muscriptor_d1, "r1": cmd_muscriptor_r1,
                "s1": cmd_muscriptor_s1, "q1": cmd_muscriptor_q1, "q15": cmd_muscriptor_q15, "q16": cmd_muscriptor_q16}[a.stage](a)
    if getattr(a, "stage", None) == "j5b":
        a.label = a.label or "j5b"
        return cmd_muscriptor_j5b(a)
    if getattr(a, "hybrid", False):
        a.label = a.label or "g4-hib"
        return cmd_muscriptor_hibrido(a)
    c = auto_cdlc()
    fuentes = [x.strip() for x in a.source.split(",") if x.strip()]
    destino = DATOS / "guitar" / f"muscriptor-{a.model}"
    canciones = []
    for r in sorted(dir_refs().glob("*.json")):
        ref = json.loads(r.read_text(encoding="utf-8"))
        audio = dir_audio() / f"{nombre_archivo(ref['song'])}.ogg"
        if referencias_guitarra(ref, a.ref) is not None and audio.exists():
            canciones.append((ref, audio))
    print(f"{len(canciones)} songs, MuScriptor {MUSC_VERSION} ({a.model}, CPU), sources {fuentes}\n"
          f"(the first run downloads MuScriptor's environment and weights; every song is kept in {destino})", flush=True)
    resultados = {}
    for fuente in fuentes:
        filas = []
        for ref, audio in canciones:
            t0 = time.time()
            try:
                wav = audio if fuente == "mix" else stem_guitarra(c, audio, DATOS / "stems", fuente)
                cache = destino / nombre_archivo(ref["song"]) / f"{fuente}.json"
                nuevo = not cache.exists()
                est = guitarra_de_notas(notas_muscriptor(wav, cache, a.model))
            except Exception as ex:
                print(f"  {ref['song']}: {fuente} failed: {ex}", flush=True)
                if "Hugging Face" in str(ex):
                    raise SystemExit(str(ex))
                continue
            ga, gn, ta, tn = referencias_guitarra(ref, a.ref)
            est["beats"], est["compases"] = ga["beats"], ga["compases"]
            m = medir_guitarra(ga, gn, est)
            m.pop("_ref"), m.pop("_est")
            filas.append({"song": ref["song"], "refs": ta if ta == tn else f"{ta[:3]}+{tn[:3]}",
                          "file": f"muscriptor-{a.model}-{fuente}", **m})
            if nuevo:
                print(f"  {ref['song']}: {fuente} {time.time() - t0:.0f} s, {len(est['eventos'])} guitar events "
                      f"({', '.join(est['instrumentos']) or 'no guitar'})", flush=True)
        if not filas:
            continue
        t = totales_guitarra(filas)
        tabla_guitarra(filas, t, f"MuScriptor {a.model} on {fuente}")
        resultados[f"musc-{a.model}-{fuente}"] = {"songs": filas, "total": t}
    # the decision, against madmom on the mix as 'chords' measured it on the same run
    try:
        base_json = json.loads(ruta_resultado(a.baseline).read_text(encoding="utf-8"))
        base = base_json["variants"]["mix-cnn-grid"]
        base_score = base["total"]["score"]
        base_compat = base_json["g4_stage1"]["baseline"]["ch_compat"]
    except Exception as ex:
        print(f"\n(no baseline from the 'chords' result {a.baseline} ({ex}): run modelos_guitarra.bat first)")
        base_score = base_compat = None
    print(f"\nG4 stage 2, written before the data: against madmom on the mix (score {base_score}, ch_compat {base_compat} "
          f"over the gate songs): score +{PUERTA_G4_2['score']:.0f} or single notes F >= {PUERTA_G4_2['mono_f']}, and "
          f"ch_compat down {PUERTA_G4_2['compat_baja']:.0%} at most.")
    decision = {}
    for nombre, r in resultados.items():
        filas = r["songs"]
        puerta = {f["song"] for f in filas if f["chord_beats"] and f["chord_beats"] >= 0.2 * f["beats"]}
        v = resumen_g1(filas, puerta)
        sc, mf = r["total"]["score"], r["total"].get("mono_f")
        gana = None
        if base_score is not None and sc is not None:
            gana = (sc - base_score >= PUERTA_G4_2["score"] - 1e-9 or (mf or 0) >= PUERTA_G4_2["mono_f"] - 1e-9) \
                and v["ch_compat"] >= base_compat - PUERTA_G4_2["compat_baja"] - 1e-9
        decision[nombre] = {"score": sc, "mono_f": mf, **{k: v[k] for k in ("ch_root", "ch_compat", "ch_type", "ch_prec",
                                                                              "est_chord_beats", "songs")},
                            "wins": gana}
        print(f"  {nombre:24} score {sc} ({'' if base_score is None else f'{sc - base_score:+.1f}'}), single notes F "
              f"{mf}, gate songs: root {v['ch_root']:.3f} compat {v['ch_compat']:.3f} type {v['ch_type']:.3f} "
              f"prec {v['ch_prec']:.3f}, chord beats ours {v['est_chord_beats']} -> "
              + ("WINS (confirm in validation, rule 6)" if gana else ("does not win" if gana is not None else "?")))
    salida = ruta_resultado(a.label or f"muscriptor-{a.model}")
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"variants": resultados, "g4_stage2": decision}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"-> {salida}")


# ---- G4, stage 2b (21-12-2026; written before any data of this stage, after stage 2's totals): where MuScriptor's
# ch_compat loss comes from, and MuScriptor + madmom. Bench only, CPU, from caches: MuScriptor's event streams kept by
# 'muscriptor' (datos/guitar/muscriptor-<model>/<song>/mix.json) and madmom's CNN segments on the mix kept by 'chords'
# (datos/guitar/chords-<run>/<song>/mix-cnn.json), on the beat grid of that run (its bass XMLs: the beats auto-cdlc
# found, which is what the program would have). Neither MuScriptor nor madmom runs again; a song without both caches
# is left out (and said).
# 1. Diagnostic (rule 5: it decides nothing by itself). On the official chord beats of the gate songs (official chords
#    on 20 %+ of their beats), what MuScriptor holds on the official grid, in five classes: a compatible chord (what
#    ch_compat counts), a chord with another root, the same root but major against minor, a single note, nothing. For
#    each class, whether madmom (mix-cnn-grid as 'chords' writes it) is compatible on that beat. The ceilings are
#    points of ch_compat if that class's beats took madmom's chord exactly where madmom is right: they use the official
#    chart, so they are ceilings and not measures (and they leave out what the same change costs on beats with no
#    official chord: printed apart, as the beats a fill would add a chord to).
# 2. Hybrids, each as one rule on MuScriptor's part (guitarra_de_notas: events, no hand shapes), madmom's chord of each
#    of our beats being en_rejilla of its segments on the run's grid:
#    H-a "fill": on each of our beats where MuScriptor holds nothing (etiquetas_por_pulso on our grid: no chord and no
#       single note by majority) and madmom holds a chord, one strum of madmom's chord at the beat (an E-shape barre,
#       trastes_cejilla, ringing the beat). MuScriptor's chords and single notes stay as they are.
#    H-b "madmom's root": each MuScriptor chord event whose span (its start to where it stops ringing, as the guitar
#       score reads it) is held mostly by a madmom chord of another root takes madmom's root: a fifth or 'other' keeps
#       its own shape, moved by the root's interval (-5..+6 semitones); a major or minor chord becomes madmom's chord
#       (madmom's major or minor). Events where madmom holds no chord, or the same root, stay; single notes stay.
#    H-a+H-b: H-b, then H-a (the fill is decided on MuScriptor's own silences, which H-b doesn't move).
#    As data, they decide nothing: MuScriptor as it is (must give stage 2's numbers of 21-12-2026) and madmom as it is
#    (must give mix-cnn-grid of the 'chords' result g4-e1).
#    Gate: PUERTA_G4_2 against mix-cnn-grid of the baseline (score +10 or single notes F >= 0.30, and ch_compat pooled
#    over the gate songs down 1 point at most). Winner: of H-a, H-b and H-a+H-b that pass, the one with the most
#    ch_compat; when others are within 0.5 points of it, the simplest of them (H-a, then H-b, then H-a+H-b: one rule
#    that only adds where MuScriptor is silent, one that changes MuScriptor's chords, both). Validation must go the
#    same way: the development winner must pass the same gate in the validation set (rule 6). Without a winner nothing
#    is turned on; with one, nothing is turned on either in this stage: taking it to the program is another task.
HIB_DECIDEN = ("H-a", "H-b", "H-a+H-b")        # in order of simplicity (for ties)
HIB_VARIANTES = {"MuScriptor": (False, False), "madmom": None, "H-a": (True, False), "H-b": (False, True),
                 "H-a+H-b": (True, True)}
HIB_EMPATE = 0.005
HIB_CLASES = ("compat", "root", "majmin", "mono", "none")
HIB_NOMBRES = {"compat": "compatible chord", "root": "chord, another root", "majmin": "same root, maj vs min",
               "mono": "single note", "none": "nothing"}


def alturas_acorde(e):
    """The sounding pitches of an E-shape barre chord (trastes_cejilla) in E standard for a (root, kind, bass) label."""
    return sorted(GUITARRA_ESTANDAR[i] + f for i, f in enumerate(trastes_cejilla(e)) if f >= 0)


def acorde_compatible(r, e):
    """What ch_compat counts on one beat: both chords, the same root, and not major against minor."""
    return _es_acorde(r) and _es_acorde(e) and r[0] == e[0] and {r[1], e[1]} != {"maj", "min"}


def clase_hibrida(r, e):
    """The diagnostic's class of what we hold (e) on an official chord beat (r)."""
    if e is None:
        return "none"
    if e == "mono":
        return "mono"
    if e[0] != r[0]:
        return "root"
    return "majmin" if {r[1], e[1]} == {"maj", "min"} else "compat"


def acorde_en_tramo(a, b, rejilla, etiquetas):
    """The label (madmom's chord or None) that holds most of [a, b) on a grid with one label per beat; None outside it."""
    import bisect
    votos = {}
    i = max(bisect.bisect_right(rejilla, a) - 1, 0)
    while i < len(etiquetas) and rejilla[i] < b:
        solape = min(b, rejilla[i + 1]) - max(a, rejilla[i])
        if solape > 0:
            votos[etiquetas[i]] = votos.get(etiquetas[i], 0.0) + solape
        i += 1
    return max(votos.items(), key=lambda kv: kv[1])[0] if votos else None


def con_fundamental(ps, e, m):
    """H-b on one chord event: pitches ps (label e) with madmom's chord m of another root (see above)."""
    if e[1] in ("5", "other"):
        d = (m[0] - e[0]) % 12
        d = d - 12 if d > 6 else d
        nuevas = sorted(p + d for p in ps)
        if (etiqueta_acorde(nuevas) or (None,))[0] == m[0]:
            return nuevas
    return alturas_acorde(m)


def hibrida(est, rejilla, madmom, rellenar=False, fundamental=False):
    """A hybrid of MuScriptor's part (est, as guitarra_de_notas returns it) and madmom's chord of each beat of our grid
    (rejilla, madmom: one label per beat), see the stage-2b rules above. Returns the new part and how many events each
    rule changed or added."""
    ev = list(est["eventos"])
    cambiados = rellenos = 0
    if fundamental:
        nuevo = []
        for k, (t, ps, sus, ac) in enumerate(ev):
            e = etiqueta_acorde(ps) if ac else None
            if _es_acorde(e):
                sig = ev[k + 1][0] if k + 1 < len(ev) else float("inf")
                m = acorde_en_tramo(t, t + max(sus, min(sig - t, CUERDA_LIBRE_S)), rejilla, madmom)
                if _es_acorde(m) and m[0] != e[0]:
                    ps = con_fundamental(ps, e, m)
                    cambiados += 1
            nuevo.append((t, ps, sus, ac))
        ev = nuevo
    if rellenar:
        nuestra = etiquetas_por_pulso(est, rejilla)
        extra = [(round(a, 4), alturas_acorde(m), round(b - a, 4), True)
                 for a, b, e, m in zip(rejilla[:-1], rejilla[1:], nuestra, madmom) if e is None and _es_acorde(m)]
        rellenos = len(extra)
        ev = sorted(ev + extra, key=lambda x: (x[0], not x[3]))
    return {**est, "eventos": ev}, {"changed_root": cambiados, "filled": rellenos}


def diagnostico_hibrido(pares):
    """The stage-2b diagnostic over [(official labels, MuScriptor's, madmom's)] per beat (official grid) of some songs:
    the classes on the official chord beats, madmom on each, and the ceilings (see above)."""
    clases = {k: {"beats": 0, "madmom_compat": 0} for k in HIB_CLASES}
    hb = 0                         # H-b's own label (madmom's root, MuScriptor's fifth or 'other') compatible
    sin_oficial = {"none": 0, "mono": 0}       # beats with no official chord where a fill would add a chord
    n = 0
    for ref, mus, mad in pares:
        for r, e, m in zip(ref, mus, mad):
            if not _es_acorde(r):
                if e is None and _es_acorde(m):
                    sin_oficial["none" if r is None else "mono"] += 1
                continue
            n += 1
            k = clase_hibrida(r, e)
            clases[k]["beats"] += 1
            clases[k]["madmom_compat"] += bool(acorde_compatible(r, m))
            if k == "root" and _es_acorde(m):
                nueva = (m[0], e[1], m[0]) if e[1] in ("5", "other") else m
                hb += bool(acorde_compatible(r, nueva))
    pt = lambda x: round(100 * x / n, 2) if n else 0.0
    techos = {f"madmom where {HIB_NOMBRES[k]}": pt(clases[k]["madmom_compat"]) for k in ("none", "mono", "root", "majmin")}
    techos["H-b rule where chord, another root"] = pt(hb)
    techos["madmom on every non-compatible beat"] = pt(sum(clases[k]["madmom_compat"] for k in HIB_CLASES if k != "compat"))
    return {"chord_beats": n, "classes": clases, "ceilings_points": techos,
            "musc_compat": round(clases["compat"]["beats"] / n, 4) if n else None,
            "madmom_compat": round(sum(v["madmom_compat"] for v in clases.values()) / n, 4) if n else None,
            "fill_adds_on_no_official_chord": sin_oficial}


def texto_diagnostico_hibrido(d, titulo):
    n = d["chord_beats"]
    print(f"\n{titulo}: {n} official chord beats (MuScriptor compatible {d['musc_compat']}, madmom {d['madmom_compat']})")
    print(f"  {'MuScriptor holds':26} {'beats':>6} {'share':>6} {'madmom compatible there':>24}")
    for k in HIB_CLASES:
        v = d["classes"][k]
        sh = v["beats"] / n if n else 0
        mc = v["madmom_compat"] / v["beats"] if v["beats"] else 0
        print(f"  {HIB_NOMBRES[k]:26} {v['beats']:>6} {sh:6.1%} {v['madmom_compat']:>14} ({mc:5.1%})")
    print("  Ceilings, points of ch_compat with the official chart (not measures: madmom's chord only where it is right):")
    for k, v in d["ceilings_points"].items():
        print(f"    {k:44} +{v:.1f}")
    s = d["fill_adds_on_no_official_chord"]
    print(f"  A fill would also add a chord on {s['none'] + s['mono']} beats with no official chord (official nothing "
          f"{s['none']}, official single note {s['mono']}): precision it would lose.")


def cmd_muscriptor_hibrido(a):
    """G4 stage 2b: the diagnostic of MuScriptor's ch_compat loss and the MuScriptor + madmom hybrids (see above),
    from the caches of 'muscriptor' and 'chords' only."""
    import tempfile
    run = Path(a.run) if Path(a.run).is_dir() else DATOS / "outputs" / a.run
    if not run.is_dir():
        raise SystemExit(f"No bench run {a.run} (datos/outputs/<run>): it gives the beat grid madmom's chords were put on.")
    musc_dir = DATOS / "guitar" / f"muscriptor-{a.model}"
    mad_dir = DATOS / "guitar" / f"chords-{run.name}"
    tmp = Path(tempfile.mkdtemp(prefix="banco-hibrido-"))
    filas = {v: [] for v in HIB_VARIANTES}
    cuentas = {v: {"changed_root": 0, "filled": 0} for v in HIB_VARIANTES}
    diag_filas, saltadas = [], []
    refs = sorted(dir_refs().glob("*.json"))
    print(f"G4 stage 2b: MuScriptor {a.model} ({musc_dir}) + madmom CNN on the mix ({mad_dir}), grid of {run}, "
          f"{len(refs)} songs in the set; caches only (nothing is run again)", flush=True)
    try:
        for r in refs:
            ref = json.loads(r.read_text(encoding="utf-8"))
            rg = referencias_guitarra(ref, a.ref)
            if rg is None:
                continue
            nombre = nombre_archivo(ref["song"])
            cache_m = musc_dir / nombre / "mix.json"
            cache_d = mad_dir / nombre / "mix-cnn.json"
            carpeta = buscar_carpeta(ref, run)
            falta = [x for x, ok in (("MuScriptor's mix.json", cache_m.exists()), ("madmom's mix-cnn.json", cache_d.exists()),
                                     (f"its folder in {run.name}", carpeta is not None)) if not ok]
            guardado = json.loads(cache_d.read_text(encoding="utf-8")) if cache_d.exists() else {}
            if not falta and not (isinstance(guardado, dict) and guardado.get("fingerprint") == ref.get("fingerprint")
                                  and "segments" in guardado):
                falta.append("madmom's segments of this audio (another fingerprint: run 'chords' again)")
            if falta:
                saltadas.append(ref["song"])
                print(f"  skipped {ref['song']}: no {', no '.join(falta)}", flush=True)
                continue
            ga, gn, ta, tn = rg
            refs_txt = ta if ta == tn else f"{ta[:3]}+{tn[:3]}"
            # our grid and madmom on it, exactly as 'chords' does (mix-cnn-grid)
            _, xml, diag = carpeta_cancion(carpeta)
            pad = silencio_inicial(carpeta, diag)
            _, _, beats = leer_xml(xml, pad)
            beats = [b for b in beats if b >= -0.5]
            seg = [(x[0], x[1], tuple(x[2]) if x[2] else None) for x in guardado["segments"]]
            ruta = tmp / "mix-cnn-grid_RS2.xml"
            escribir_xml_acordes(ruta, eventos_en_rejilla(seg, beats), beats, beats[-1] + 2.0 if beats else 0.0)
            mad = leer_guitarra(ruta, 0.0)
            madmom = en_rejilla(seg, beats)
            musc = guitarra_de_notas(notas_muscriptor(None, cache_m, a.model))
            filas_c = {}
            for v, sw in HIB_VARIANTES.items():
                if sw is None:
                    est = mad
                else:
                    est, n = hibrida(musc, beats, madmom, *sw)
                    for k in n:
                        cuentas[v][k] += n[k]
                    est["beats"], est["compases"] = ga["beats"], ga["compases"]
                m = medir_guitarra(ga, gn, est)
                filas_c[v] = m
                fila = {k: x for k, x in m.items() if not k.startswith("_")}
                filas[v].append({"song": ref["song"], "refs": refs_txt, "file": f"stage2b-{v}", **fila})
            m0 = filas_c["MuScriptor"]
            if m0["chord_beats"] and m0["chord_beats"] >= 0.2 * m0["beats"]:
                diag_filas.append((ref["song"], m0["_ref"], m0["_est"], filas_c["madmom"]["_est"]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not filas["MuScriptor"]:
        raise SystemExit("No song has both caches: run 'muscriptor' (muscriptor.bat) and 'chords' (modelos_guitarra.bat) "
                         "first.")
    print(f"{len(filas['MuScriptor'])} songs with both caches" + (f", {len(saltadas)} left out" if saltadas else ""))
    resultados = {}
    for v, fs in filas.items():
        t = totales_guitarra(fs)
        tabla_guitarra(fs, t, f"Stage 2b: {v}" + {"MuScriptor": " (as it is: stage 2)",
                                                    "madmom": " (as it is: mix-cnn-grid)"}.get(v, ""))
        resultados[v] = {"songs": fs, "total": t, "events": cuentas[v]}
    # 1. diagnostic (decides nothing)
    print("\n" + "-" * 100 + "\nG4 stage 2b, 1. Diagnostic (rule 5, decides nothing): what MuScriptor holds on the official "
          "chord beats of the gate songs")
    total_d = diagnostico_hibrido([(r, e, m) for _, r, e, m in diag_filas])
    texto_diagnostico_hibrido(total_d, "All gate songs")
    por_cancion = {}
    if CONJUNTO == "dev" or VER_VALIDACION:
        print("\n  Per song: official chord beats, then MuScriptor's classes (compatible / another root / maj vs min / "
              "single note / nothing), madmom compatible on the non-compatible ones, ceiling of madmom there (points of "
              "the song's ch_compat)")
        for song, r, e, m in diag_filas:
            d = diagnostico_hibrido([(r, e, m)])
            por_cancion[song] = d
            c = d["classes"]
            nc = sum(c[k]["madmom_compat"] for k in HIB_CLASES if k != "compat")
            print(f"  {song[:44]:44} {d['chord_beats']:>5}  " + " / ".join(f"{c[k]['beats']:>4}" for k in HIB_CLASES)
                  + f"   madmom {nc:>4}  +{d['ceilings_points']['madmom on every non-compatible beat']:.1f}")
    # 2. the decision
    try:
        base_json = json.loads(ruta_resultado(a.baseline).read_text(encoding="utf-8"))
        base = base_json["variants"]["mix-cnn-grid"]
        base_score = base["total"]["score"]
        if (base_json.get("g4_stage1") or {}).get("baseline"):
            base_compat = base_json["g4_stage1"]["baseline"]["ch_compat"]
        else:                           # a 'chords' result without stage 1's block: the same pooling over its gate songs
            bp = {f["song"] for f in base["songs"] if f["chord_beats"] and f["chord_beats"] >= 0.2 * f["beats"]}
            base_compat = resumen_g1(base["songs"], bp)["ch_compat"]
    except Exception as ex:
        print(f"\n(no baseline from the 'chords' result {a.baseline} ({ex}): the gate can't be read)")
        base_score = base_compat = None
    puerta = {f["song"] for f in filas["MuScriptor"] if f["chord_beats"] and f["chord_beats"] >= 0.2 * f["beats"]}
    print("\n" + "-" * 100 + f"\nG4 stage 2b, 2. Hybrids (written before the data): against madmom on the mix of "
          f"{a.baseline} (score {base_score}, ch_compat {base_compat} over the gate songs): score +{PUERTA_G4_2['score']:.0f}"
          f" or single notes F >= {PUERTA_G4_2['mono_f']}, and ch_compat down {PUERTA_G4_2['compat_baja']:.0%} at most. "
          f"Winner: the most ch_compat of {', '.join(HIB_DECIDEN)} that pass (within {HIB_EMPATE:.1%}: the simplest).")
    print(f"{'variant':12} {'score':>6} {'d.score':>7} {'mono F':>6} {'root':>6} {'compat':>6} {'d.compat':>8} {'type':>6} "
          f"{'prec':>6} {'chords':>6} {'chg/bar':>11} {'strum/bar':>11} {'changed':>7} {'filled':>6}  gate")
    decision = {}
    for v, r in resultados.items():
        g = resumen_g1(r["songs"], puerta)
        sc, mf = r["total"]["score"], r["total"].get("mono_f")
        pasa = None
        if base_score is not None and sc is not None:
            pasa = bool((sc - base_score >= PUERTA_G4_2["score"] - 1e-9 or (mf or 0) >= PUERTA_G4_2["mono_f"] - 1e-9)
                        and g["ch_compat"] >= base_compat - PUERTA_G4_2["compat_baja"] - 1e-9)
        rt = g["rhythm"]
        q = lambda x: "-/-" if not x or x.get("median") is None else f"{x['median']}/{x['median_ref']}"
        decision[v] = {"score": sc, "mono_f": mf, "decides": v in HIB_DECIDEN, "passes": pasa,
                       "d_score": None if base_score is None or sc is None else round(sc - base_score, 2),
                       "d_compat": None if base_compat is None else round(g["ch_compat"] - base_compat, 4),
                       **{k: g[k] for k in ("ch_root", "ch_compat", "ch_type", "ch_prec", "est_chord_beats", "songs",
                                            "rhythm")}, **r["events"]}
        print(f"{v:12} {sc!s:>6} {('-' if decision[v]['d_score'] is None else format(decision[v]['d_score'], '+.1f')):>7} "
              f"{('-' if mf is None else format(mf, '.3f')):>6} {g['ch_root']:6.3f} {g['ch_compat']:6.3f} "
              f"{('-' if base_compat is None else format(100 * (g['ch_compat'] - base_compat), '+.1f')):>8} "
              f"{g['ch_type']:6.3f} {g['ch_prec']:6.3f} {g['est_chord_beats']:>6} {q(rt.get('chg_bar')):>11} "
              f"{q(rt.get('strum_bar')):>11} {r['events']['changed_root']:>7} {r['events']['filled']:>6}  "
              + ("(data)" if v not in HIB_DECIDEN else ("passes" if pasa else ("does not pass" if pasa is not None else "?"))))
    # reproduction checks: MuScriptor as it is against stage 2, madmom as it is against the baseline
    try:
        s2 = json.loads(ruta_resultado(f"muscriptor-{a.model}").read_text(encoding="utf-8"))["g4_stage2"][
            f"musc-{a.model}-mix"]
        ok = abs((s2["score"] or 0) - (decision["MuScriptor"]["score"] or 0)) < 0.05 \
            and abs(s2["ch_compat"] - decision["MuScriptor"]["ch_compat"]) < 5e-4
        print(f"  MuScriptor as it is against stage 2 (muscriptor-{a.model}): score {s2['score']} / compat "
              f"{s2['ch_compat']} -> " + ("the same" if ok else "DIFFERENT"))
    except Exception:
        print(f"  (no stage-2 result muscriptor-{a.model} to check MuScriptor against)")
    if base_score is not None:
        ok = abs(base_score - (decision["madmom"]["score"] or 0)) < 0.05 \
            and abs(base_compat - decision["madmom"]["ch_compat"]) < 5e-4
        print(f"  madmom as it is against {a.baseline} mix-cnn-grid: score {base_score} / compat {base_compat} -> "
              + ("the same" if ok else "DIFFERENT"))
    pasan = [v for v in HIB_DECIDEN if decision[v]["passes"]]
    ganadora = None
    if pasan:
        mejor = max(decision[v]["ch_compat"] for v in pasan)
        ganadora = next(v for v in HIB_DECIDEN if v in pasan and decision[v]["ch_compat"] >= mejor - HIB_EMPATE - 1e-9)
    print(f"  Winner in this set: {ganadora or 'none'}" + ("" if pasan else " (none passes: nothing is turned on)"))
    out = {"run": str(run), "model": a.model, "baseline": a.baseline, "base_score": base_score,
           "base_compat": base_compat, "variants": decision, "winner": ganadora, "skipped": len(saltadas),
           "diagnostic": total_d, "per_song": por_cancion}
    if CONJUNTO != "dev":
        # rule 6: the development winner must pass the same gate here
        dev = DATOS / "results" / f"{a.label}.json"
        try:
            ganadora_dev = json.loads(dev.read_text(encoding="utf-8"))["g4_stage2b"]["winner"]
        except Exception:
            ganadora_dev = "?"
        confirmada = bool(ganadora_dev and ganadora_dev != "?" and decision.get(ganadora_dev, {}).get("passes"))
        out.update(dev_winner=ganadora_dev, confirmed=confirmada)
        print(f"  Development winner: {ganadora_dev or 'none'} -> " + (
            "confirmed in validation (rule 6). Taking it to the program is another task." if confirmada else
            ("not confirmed in validation: nothing is turned on" if ganadora_dev and ganadora_dev != "?" else
             "nothing to confirm" if ganadora_dev is None else "no development result yet (run --set dev first)")))
    salida = ruta_resultado(a.label)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"variants": resultados, "g4_stage2b": out}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"-> {salida}")


# ---- G4, stage 2c (21-12-2026; written before any data of this stage, after stage 2b's results and the committee's
# session of the same day): rule 5's two diagnostics I1 and I2 and, only for what separates, its variant, with the new
# gate I7 accepted by the user. Bench only, CPU, the caches of stage 2b (MuScriptor's datos/guitar/muscriptor-<model>/
# <song>/mix.json, madmom's datos/guitar/chords-<run>/<song>/mix-cnn.json, the beat grid of the run): MuScriptor and madmom
# don't run again; a song missing one of them is left out, and said.
# I1, MuScriptor's single notes on official chords (decides I3). On the official chord beats of the gate songs (official
#    chords on 20 %+ of their beats) where MuScriptor holds a single note (etiquetas_por_pulso on the official grid, as in
#    stage 2b), each of MuScriptor's single-note events (guitarra_de_notas: one pitch) that starts on such a beat is a
#    chord tone when its pitch class is one of the official chord's on that beat: the pitches of the hand shape's
#    template, or of the chord event, that holds the beat (linea_de_acordes' reading, origen_por_pulso). Pooled share of
#    chord tones over those notes, split by what holds the official beat: a hand shape written as an arpeggio ('-arp'), any
#    other hand shape (a riff or picking inside the shape) or a chord event outside hand shapes.
#    Criterion (the committee's, accepted): chord tones >= 80 % of those notes in development -> I3 is built; below, not.
#    As data (decides nothing): on the official single-note beats where MuScriptor also holds a single note, the share of
#    its notes there whose pitch class is the official note's.
# I2, who is right (decides H-c). On our grid (the run's beats: what the program has), the beats where MuScriptor and
#    madmom (en_rejilla, as stage 2b) disagree, in two groups: "root" (both hold a chord, of other roots) and "silent"
#    (MuScriptor holds a single note or nothing, madmom a chord). Each beat is labelled with the official chart read on
#    our beats (etiquetas_por_pulso of the chord reference on our grid; compatible as ch_compat counts it):
#      MuScriptor right   root: the official chord is compatible with MuScriptor's; silent: the official holds no chord
#                         (a chord there is a wrong chord)
#      only madmom right  the official chord is compatible with madmom's and not with MuScriptor's
#    Other beats (both wrong) are left out. Measures, none of them reads the official chart:
#      in_madmom_beat     share of the pitch classes of MuScriptor's guitar notes sounding in the beat that are in
#                         madmom's chord (its E-shape barre's pitch classes); no note sounding: no value
#      in_madmom_half     the same over the half bar holding the beat (half bars: from a strong beat, the first beat of
#                         each bar and the middle one of bars with an even number of beats, 4 or more, to the next)
#      notes_beat         how many of MuScriptor's guitar notes start in the beat
#      madmom_seg_s       length in seconds of madmom's segment holding the middle of the beat
#      madmom_change      1 if madmom's segments change chord inside the beat, else 0
#      instrument:<name>  1 if most of MuScriptor's guitar notes sounding in the beat are that instrument; one measure per
#                         instrument name on 5 %+ of the group's beats (no note sounding: no value)
#    AUC of each measure, "MuScriptor right" as the positive class, in each group and in both together; a measure is
#    read where it has 50+ beats of each label. Criterion (rule 5): a measure with AUC >= 0.80 or <= 0.20 in development
#    -> H-c is built with it; if several, the one farthest from 0.5 (one measure in one group, or in both groups when that
#    was the farthest). None: nothing is built.
# Variants, only for what passes its diagnostic:
#   I3 "arpeggio to shape": in each half bar of our grid with no MuScriptor chord event in it, MuScriptor's single-note
#      events starting in it, when there are 3 or more and their pitch classes are exactly a major or minor triad or a
#      root and its fifth, get a hand shape of that chord (template: their pitches, written as an arpeggio, as the game
#      draws one) from the first of them to the end of the half bar; the notes stay as they are.
#   H-c "selector": on the beats of the chosen group where the measure points to "only madmom right" (below the threshold
#      when AUC >= 0.80, above it when AUC <= 0.20), madmom's chord on that beat: one strum of it (E-shape barre, as stage
#      2b's fill) at the beat, ringing the beat; MuScriptor's events starting in the beat are dropped, a hand shape over
#      the beat is cut there, and what MuScriptor held at the end of the beat is struck again there so it rings on as
#      before. Threshold: the value with the highest Youden J (share of "only madmom right" beats it sends to madmom minus
#      share of "MuScriptor right" beats it sends to madmom) on the development beats of that group, fixed in the
#      development result before the variant is scored, and taken as it is for validation. Beats with no value stay
#      MuScriptor's. Which beats disagree, and the measure, come from MuScriptor as it is (also in I3+H-c).
#   I3+H-c, only when both are built: I3, then H-c.
#   As data (they decide nothing): MuScriptor as it is and madmom as it is (they must give stage 2b's numbers).
# Gate PUERTA_G4_2C (decision I7 of the user, 21-12-2026; it does not apply to stages 2 and 2b): against madmom on the mix
#   as it is (mix-cnn-grid, measured in the same command from the same caches): mean score +10 or single notes F >= 0.30
#   (PUERTA_G4_2's first half, unchanged), and ch_f pooled over the gate songs not below madmom's (it replaces "ch_compat
#   down 1 point at most"). Winner: of the variants built that pass, the most ch_f; when others are within 0.5 points of
#   it, the simplest of them (I3, H-c, I3+H-c). Validation (rule 6): the development decisions (what is built; H-c's
#   measure, group, direction and threshold) are read from the development result and used as they are, only totals are
#   shown, and the development winner must pass the same gate there. Without a winner nothing is turned on; with one,
#   neither: taking it to the program is another task. If neither diagnostic passes, no variant is measured.
PUERTA_G4_2C = {"score": 10.0, "mono_f": 0.30, "ch_f_baja": 0.0}
I1_TONOS = 0.80
I2_AUC = 0.80
I2_MIN = 50
I2_INSTRUMENTO = 0.05
I3_MIN_NOTAS = 3
C_DECIDEN = ("I3", "H-c", "I3+H-c")             # in order of simplicity (for ties)
C_EMPATE = 0.005
I2_GRUPOS = ("root", "silent", "both")
I2_MEDIDAS = ("in_madmom_beat", "in_madmom_half", "notes_beat", "madmom_seg_s", "madmom_change")


def linea_con_origen(g):
    """linea_de_acordes, also saying where the label comes from: t -> (label, pitch classes, origin), origin 'arp' (a
    hand shape written as an arpeggio), 'shape' (another hand shape), 'event' (an event outside hand shapes) or None."""
    import bisect
    formas, eventos = g["formas"], g["eventos"]
    inicios_f = [f[0] for f in formas]
    t_ev = [e[0] for e in eventos]
    etiquetas_ev = [etiqueta_acorde(e[1]) if e[3] else "mono" for e in eventos]
    etiquetas_f = [etiqueta_acorde(f[2]) for f in formas]
    nada = (None, frozenset(), None)

    def dentro_de_forma(t):
        i = bisect.bisect_right(inicios_f, t) - 1
        return any(formas[k][0] <= t < formas[k][1] for k in range(i, max(-1, i - 4), -1))
    en_forma = [dentro_de_forma(x) for x in t_ev]

    def en(t):
        i = bisect.bisect_right(inicios_f, t) - 1
        for k in range(i, max(-1, i - 4), -1):
            if formas[k][0] <= t < formas[k][1]:
                return etiquetas_f[k], frozenset(p % 12 for p in formas[k][2]), "arp" if formas[k][3] else "shape"
        j = bisect.bisect_right(t_ev, t) - 1
        if j < 0 or en_forma[j]:
            return nada
        sig = t_ev[j + 1] if j + 1 < len(t_ev) else float("inf")
        dura = max(eventos[j][2], min(sig - t_ev[j], CUERDA_LIBRE_S))
        if t < t_ev[j] + dura:
            return etiquetas_ev[j], frozenset(p % 12 for p in eventos[j][1]), "event"
        return nada
    return en


def origen_por_pulso(g, beats):
    """[(label, pitch classes, origin)] of each beat: the label of etiquetas_por_pulso (the same majority, ties the same
    way) with the pitch classes and origin of its first point holding that label."""
    en = linea_con_origen(g)
    out = []
    for a, b in zip(beats[:-1], beats[1:]):
        votos, primero = {}, {}
        for j in range(MUESTRAS_PULSO):
            e, pcs, o = en(a + (j + 0.5) / MUESTRAS_PULSO * (b - a))
            votos[e] = votos.get(e, 0) + 1
            primero.setdefault(e, (pcs, o))
        e = max(votos.items(), key=lambda kv: kv[1])[0]
        out.append((e, *primero[e]))
    return out


def diagnostico_i1(ga, musc):
    """I1 on one song (see above): {'chord': {origin: [beats, notes, chord tones]}, 'mono': [beats, notes, same pitch
    class]} over the official grid of ga (the chord reference) and MuScriptor's part musc."""
    import bisect
    beats = ga["beats"]
    ref = origen_por_pulso(ga, beats)
    mus = etiquetas_por_pulso(musc, beats)
    out = {"chord": {o: [0, 0, 0] for o in ("arp", "shape", "event")}, "mono": [0, 0, 0]}
    sueltas = [(t, ps[0]) for t, ps, _, ac in musc["eventos"] if not ac and len(ps) == 1]
    por_pulso = {}
    for t, p in sueltas:
        i = bisect.bisect_right(beats, t) - 1
        if 0 <= i < len(ref):
            por_pulso.setdefault(i, []).append(p)
    for i, ((r, pcs, o), e) in enumerate(zip(ref, mus)):
        if e != "mono":
            continue
        notas = por_pulso.get(i, [])
        if _es_acorde(r):
            c = out["chord"][o if o in out["chord"] else "event"]
        elif r == "mono":
            c = out["mono"]
        else:
            continue
        c[0] += 1
        c[1] += len(notas)
        c[2] += sum(1 for p in notas if p % 12 in pcs)
    return out


def suma_i1(partes):
    """I1 pooled over some songs, with the shares and the criterion."""
    t = {"chord": {o: [0, 0, 0] for o in ("arp", "shape", "event")}, "mono": [0, 0, 0]}
    for d in partes:
        for o, v in d["chord"].items():
            t["chord"][o] = [x + y for x, y in zip(t["chord"][o], v)]
        t["mono"] = [x + y for x, y in zip(t["mono"], d["mono"])]
    beats = sum(v[0] for v in t["chord"].values())
    notas = sum(v[1] for v in t["chord"].values())
    tonos = sum(v[2] for v in t["chord"].values())
    parte = round(tonos / notas, 4) if notas else None
    return {"beats": beats, "notes": notas, "chord_tones": tonos, "share": parte,
            "by_origin": {o: {"beats": v[0], "notes": v[1], "chord_tones": v[2],
                              "share": round(v[2] / v[1], 4) if v[1] else None} for o, v in t["chord"].items()},
            "on_official_single_notes": {"beats": t["mono"][0], "notes": t["mono"][1], "same_pc": t["mono"][2],
                                         "share": round(t["mono"][2] / t["mono"][1], 4) if t["mono"][1] else None},
            "builds_I3": parte is not None and parte >= I1_TONOS - 1e-9}


def compases_de_xml(ruta, pad):
    """The bar starts (ebeats with measure >= 0) of a Rocksmith XML, in song time."""
    raiz = ET.parse(ruta).getroot()
    return [round(float(b.get("time")) - pad, 4) for b in _hijos(raiz, "ebeats")
            if int(b.get("measure", -1) or -1) >= 0]


def medios_compases(beats, compases):
    """The half bars [(a, b)] of a grid: from each strong beat (the first of each bar and the middle one of bars with an
    even number of beats, 4 or more) to the next; the beats before the first bar start one half bar."""
    import bisect
    fuertes = {0}
    inicios = sorted({bisect.bisect_left(beats, t - 1e-3) for t in compases if beats and t >= beats[0] - 1e-3})
    inicios = [i for i in inicios if i < len(beats) - 1]
    for k, s in enumerate(inicios):
        fin = inicios[k + 1] if k + 1 < len(inicios) else len(beats) - 1
        n = fin - s
        fuertes.add(s)
        if n >= 4 and n % 2 == 0:
            fuertes.add(s + n // 2)
    fuertes = sorted(i for i in fuertes if i < len(beats) - 1)
    return [(beats[i], beats[j]) for i, j in zip(fuertes, fuertes[1:] + [len(beats) - 1])]


def clases_triada(pcs):
    """The (root, kind) whose pitch classes are exactly pcs: a major or minor triad, or a root and its fifth; else None."""
    for r in pcs:
        for q, ivs in (("maj", (0, 4, 7)), ("min", (0, 3, 7)), ("5", (0, 7))):
            if set(pcs) == {(r + i) % 12 for i in ivs}:
                return r, q
    return None


def arpegio_a_forma(est, medios):
    """I3 (see above) on MuScriptor's part: returns the new part and how many hand shapes it added."""
    formas = list(est.get("formas") or [])
    nuevas = 0
    for a, b in medios:
        dentro = [e for e in est["eventos"] if a - 1e-6 <= e[0] < b - 1e-6]
        if not dentro or any(e[3] for e in dentro):
            continue
        sueltas = [e for e in dentro if len(e[1]) == 1]
        if len(sueltas) < I3_MIN_NOTAS or len(sueltas) != len(dentro):
            continue
        alturas = sorted({e[1][0] for e in sueltas})
        if clases_triada({p % 12 for p in alturas}) is None:
            continue
        formas.append((sueltas[0][0], round(b, 4), alturas, True))
        nuevas += 1
    return {**est, "formas": sorted(formas)}, nuevas


def selector_pulsos(est, beats, elegidos, madmom):
    """H-c (see above) on a part: madmom's chord on the beats elegidos (indices of the grid). Returns the new part and how
    many beats changed."""
    import bisect
    elegidos = sorted(i for i in set(elegidos) if 0 <= i < len(beats) - 1 and _es_acorde(madmom[i]))
    if not elegidos:
        return est, 0
    ev0 = est["eventos"]
    t_ev = [e[0] for e in ev0]
    tramos = [(beats[i], beats[i + 1]) for i in elegidos]
    dentro = lambda t: any(a - 1e-6 <= t < b - 1e-6 for a, b in tramos)
    ev = [e for e in ev0 if not dentro(e[0])]
    formas0 = list(est.get("formas") or [])
    elegido = set(elegidos)
    en = linea_de_acordes(est)
    for i in elegidos:
        a, b = beats[i], beats[i + 1]
        ev.append((round(a, 4), alturas_acorde(madmom[i]), round(b - a, 4), True))
        if i + 1 in elegido or i + 1 >= len(beats) - 1:
            continue
        j = bisect.bisect_left(t_ev, b - 1e-6) - 1
        if j + 1 < len(t_ev) and t_ev[j + 1] <= b + 1e-6:
            continue                                      # an event of its own starts there
        if j < 0 or en(b) is None:
            continue
        en_forma = any(f[0] <= b < f[1] for f in formas0)
        if en_forma:
            continue                                      # the hand shape holds it again after the cut
        t, ps, sus, ac = ev0[j]
        sig = t_ev[j + 1] if j + 1 < len(t_ev) else float("inf")
        fin = t + max(sus, min(sig - t, CUERDA_LIBRE_S))
        if fin > b + 1e-3:
            ev.append((round(b, 4), ps, round(fin - b, 4), ac))
    formas = []
    for f0, f1, ps, arp in formas0:
        cortes = [(a, b) for a, b in tramos if a < f1 and b > f0]
        trozos = [(f0, f1)]
        for a, b in cortes:
            trozos = [x for t0, t1 in trozos for x in ((t0, min(t1, a)), (max(t0, b), t1)) if x[1] - x[0] > 1e-3]
        formas += [(round(t0, 4), round(t1, 4), ps, arp) for t0, t1 in trozos]
    return {**est, "eventos": sorted(ev, key=lambda x: (x[0], not x[3])), "formas": sorted(formas)}, len(elegidos)


def medidas_i2(beats, medios, notas, segmentos, madmom):
    """The I2 measures of each beat of our grid (see above): [{measure: value or None}], from MuScriptor's guitar notes
    [(start, end, pitch, instrument)] and madmom's segments [(start, end, label)] and chord per beat."""
    import bisect
    medio_de = []
    k = 0
    for a, _ in zip(beats[:-1], beats[1:]):
        while k + 1 < len(medios) and medios[k + 1][0] <= a + 1e-6:
            k += 1
        medio_de.append(medios[k] if medios else (a, a))
    ini_s = [s[0] for s in segmentos]
    notas = sorted(notas)
    t0s = [n[0] for n in notas]
    dmax = max((n[1] - n[0] for n in notas), default=0.0)

    def sonando(a, b):
        lo = bisect.bisect_left(t0s, a - dmax - 1e-6)
        hi = bisect.bisect_left(t0s, b)
        return [n for n in notas[lo:hi] if n[1] > a]
    out = []
    for i, (a, b) in enumerate(zip(beats[:-1], beats[1:])):
        m = madmom[i]
        pcs_m = {p % 12 for p in alturas_acorde(m)} if _es_acorde(m) else set()
        suenan = sonando(a, b)
        ha, hb = medio_de[i]
        suenan_m = sonando(ha, hb)
        parte = lambda ns: (sum(1 for x in {n[2] % 12 for n in ns} if x in pcs_m) / len({n[2] % 12 for n in ns})
                            if ns and pcs_m else None)
        medio = (a + b) / 2
        j = bisect.bisect_right(ini_s, medio) - 1
        seg = segmentos[j] if 0 <= j < len(segmentos) and segmentos[j][1] > medio else None
        k0, k1 = bisect.bisect_right(ini_s, a + 1e-3), bisect.bisect_left(ini_s, b - 1e-3)
        cambia = int(any(k > 0 and segmentos[k][2] != segmentos[k - 1][2] for k in range(k0, k1)))
        inst = None
        if suenan:
            cuenta = {}
            for n in suenan:
                cuenta[n[3]] = cuenta.get(n[3], 0) + 1
            inst = max(sorted(cuenta.items()), key=lambda kv: kv[1])[0]
        out.append({"in_madmom_beat": parte(suenan), "in_madmom_half": parte(suenan_m),
                    "notes_beat": bisect.bisect_left(t0s, b - 1e-6) - bisect.bisect_left(t0s, a - 1e-6),
                    "madmom_seg_s": round(seg[1] - seg[0], 4) if seg else None,
                    "madmom_change": cambia, "_instrument": inst})
    return out


def filas_i2(beats, ref_nuestra, mus, madmom, medidas):
    """The labelled disagreement beats of one song: [(beat index, group, 1 = MuScriptor right / 0 = only madmom right,
    measures)]."""
    out = []
    for i, (r, e, m) in enumerate(zip(ref_nuestra, mus, madmom)):
        if _es_acorde(e) and _es_acorde(m) and e[0] != m[0]:
            grupo = "root"
            if acorde_compatible(r, e):
                y = 1
            elif acorde_compatible(r, m):
                y = 0
            else:
                continue
        elif not _es_acorde(e) and _es_acorde(m):
            grupo = "silent"
            if not _es_acorde(r):
                y = 1
            elif acorde_compatible(r, m):
                y = 0
            else:
                continue
        else:
            continue
        out.append((i, grupo, y, medidas[i]))
    return out


def valor_i2(medidas, nombre):
    if nombre.startswith("instrument:"):
        inst = medidas.get("_instrument")
        return None if inst is None else float(inst == nombre.split(":", 1)[1])
    return medidas.get(nombre)


def diagnostico_i2(filas):
    """I2 pooled over some songs: per group, the beats of each label and the AUC of each measure, and the decision."""
    res = {}
    for grupo in I2_GRUPOS:
        fs = [f for f in filas if grupo == "both" or f[1] == grupo]
        insts = {}
        for f in fs:
            if f[3].get("_instrument"):
                insts[f[3]["_instrument"]] = insts.get(f[3]["_instrument"], 0) + 1
        medidas = list(I2_MEDIDAS) + [f"instrument:{k}" for k, v in sorted(insts.items())
                                      if fs and v >= I2_INSTRUMENTO * len(fs)]
        g = {"musc_right": sum(1 for f in fs if f[2] == 1), "madmom_right": sum(1 for f in fs if f[2] == 0),
             "measures": {}}
        for nombre in medidas:
            pos = [valor_i2(f[3], nombre) for f in fs if f[2] == 1]
            neg = [valor_i2(f[3], nombre) for f in fs if f[2] == 0]
            pos, neg = [x for x in pos if x is not None], [x for x in neg if x is not None]
            auc = auc_de(pos, neg) if len(pos) >= I2_MIN and len(neg) >= I2_MIN else None
            q = lambda xs: [round(float(x), 3) for x in np.percentile(xs, [25, 50, 75])] if xs else None
            g["measures"][nombre] = {"auc": None if auc is None else round(auc, 4), "n_musc": len(pos), "n_madmom": len(neg),
                                     "q_musc": q(pos), "q_madmom": q(neg),
                                     "separates": auc is not None and (auc >= I2_AUC - 1e-9 or auc <= 1 - I2_AUC + 1e-9)}
        res[grupo] = g
    cand = [(abs(m["auc"] - 0.5), grupo, nombre, m["auc"]) for grupo, g in res.items()
            for nombre, m in g["measures"].items() if m["separates"]]
    elegida = None
    if cand:
        _, grupo, nombre, auc = max(cand)
        elegida = {"group": grupo, "measure": nombre, "auc": auc, "direction": "below" if auc >= 0.5 else "above"}
    return {"groups": res, "chosen": elegida, "builds_H-c": elegida is not None}


def umbral_youden(filas, elegida):
    """H-c's threshold: of the values of the chosen measure on the development beats of its group, the one with the
    highest Youden J (see above). Beats go to madmom below it ('below') or above it ('above')."""
    fs = [f for f in filas if elegida["group"] == "both" or f[1] == elegida["group"]]
    vals = [(valor_i2(f[3], elegida["measure"]), f[2]) for f in fs]
    vals = [(v, y) for v, y in vals if v is not None]
    npos = sum(1 for _, y in vals if y == 1)
    nneg = len(vals) - npos
    unicos = sorted({v for v, _ in vals})
    cortes = [(x + y) / 2 for x, y in zip(unicos, unicos[1:])] or unicos
    mejor = None
    for u in cortes:
        a_madmom = (lambda v: v < u) if elegida["direction"] == "below" else (lambda v: v > u)
        tp = sum(1 for v, y in vals if y == 0 and a_madmom(v))
        fp = sum(1 for v, y in vals if y == 1 and a_madmom(v))
        j = (tp / nneg if nneg else 0) - (fp / npos if npos else 0)
        if mejor is None or j > mejor[0] + 1e-12:
            mejor = (j, u)
    return None if mejor is None else {"threshold": round(mejor[1], 6), "youden_j": round(mejor[0], 4)}


def elegidos_hc(filas_cancion, hc):
    """The beats of one song where H-c takes madmom's chord: every disagreement beat of the chosen group (labelled or
    not: the selector doesn't know the chart) whose measure is on madmom's side of the threshold."""
    out = []
    for i, grupo, m in filas_cancion:
        if hc["group"] != "both" and grupo != hc["group"]:
            continue
        v = valor_i2(m, hc["measure"])
        if v is None:
            continue
        if (v < hc["threshold"]) if hc["direction"] == "below" else (v > hc["threshold"]):
            out.append(i)
    return out


def grupos_desacuerdo(mus, madmom):
    """[(beat index, group)] of the beats where MuScriptor and madmom disagree (see I2), labelled or not."""
    out = []
    for i, (e, m) in enumerate(zip(mus, madmom)):
        if _es_acorde(e) and _es_acorde(m) and e[0] != m[0]:
            out.append((i, "root"))
        elif not _es_acorde(e) and _es_acorde(m):
            out.append((i, "silent"))
    return out


def cmd_muscriptor_2c(a):
    """G4 stage 2c: diagnostics I1 and I2 and, for what separates, the variants I3 and H-c with the gate PUERTA_G4_2C
    (see above), from the caches of 'muscriptor' and 'chords' only."""
    import tempfile
    run = Path(a.run) if Path(a.run).is_dir() else DATOS / "outputs" / a.run
    if not run.is_dir():
        raise SystemExit(f"No bench run {a.run} (datos/outputs/<run>): it gives the beat grid madmom's chords were put on.")
    musc_dir = DATOS / "guitar" / f"muscriptor-{a.model}"
    mad_dir = DATOS / "guitar" / f"chords-{run.name}"
    tmp = Path(tempfile.mkdtemp(prefix="banco-2c-"))
    canciones, saltadas = [], []
    refs = sorted(dir_refs().glob("*.json"))
    print(f"G4 stage 2c: MuScriptor {a.model} ({musc_dir}) + madmom CNN on the mix ({mad_dir}), grid of {run}, "
          f"{len(refs)} songs in the set; caches only (nothing is run again)", flush=True)
    try:
        for r in refs:
            ref = json.loads(r.read_text(encoding="utf-8"))
            rg = referencias_guitarra(ref, a.ref)
            if rg is None:
                continue
            nombre = nombre_archivo(ref["song"])
            cache_m = musc_dir / nombre / "mix.json"
            cache_d = mad_dir / nombre / "mix-cnn.json"
            carpeta = buscar_carpeta(ref, run)
            falta = [x for x, ok in (("MuScriptor's mix.json", cache_m.exists()), ("madmom's mix-cnn.json", cache_d.exists()),
                                     (f"its folder in {run.name}", carpeta is not None)) if not ok]
            guardado = json.loads(cache_d.read_text(encoding="utf-8")) if cache_d.exists() else {}
            if not falta and not (isinstance(guardado, dict) and guardado.get("fingerprint") == ref.get("fingerprint")
                                  and "segments" in guardado):
                falta.append("madmom's segments of this audio (another fingerprint: run 'chords' again)")
            if falta:
                saltadas.append(ref["song"])
                print(f"  skipped {ref['song']}: no {', no '.join(falta)}", flush=True)
                continue
            ga, gn, ta, tn = rg
            _, xml, diag = carpeta_cancion(carpeta)
            pad = silencio_inicial(carpeta, diag)
            _, _, beats = leer_xml(xml, pad)
            beats = [b for b in beats if b >= -0.5]
            compases = compases_de_xml(xml, pad)
            seg = [(x[0], x[1], tuple(x[2]) if x[2] else None) for x in guardado["segments"]]
            ruta = tmp / f"{len(canciones)}-mix-cnn-grid_RS2.xml"
            escribir_xml_acordes(ruta, eventos_en_rejilla(seg, beats), beats, beats[-1] + 2.0 if beats else 0.0)
            mad = leer_guitarra(ruta, 0.0)
            madmom = en_rejilla(seg, beats)
            notas = notas_muscriptor(None, cache_m, a.model)
            musc = guitarra_de_notas(notas)
            guit = [n for n in notas if "guitar" in n[3].lower() and "bass" not in n[3].lower()]
            medios = medios_compases(beats, compases)
            mus_n = etiquetas_por_pulso(musc, beats)
            medidas = medidas_i2(beats, medios, guit, seg, madmom)
            canciones.append({"song": ref["song"], "refs": ta if ta == tn else f"{ta[:3]}+{tn[:3]}", "ga": ga, "gn": gn,
                              "beats": beats, "medios": medios, "mad": mad, "madmom": madmom, "musc": musc,
                              "i1": diagnostico_i1(ga, musc),
                              "i2": filas_i2(beats, etiquetas_por_pulso(ga, beats), mus_n, madmom, medidas),
                              "desacuerdo": [(i, g, medidas[i]) for i, g in grupos_desacuerdo(mus_n, madmom)]})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not canciones:
        raise SystemExit("No song has both caches: run 'muscriptor' (muscriptor.bat) and 'chords' (modelos_guitarra.bat) "
                         "first.")
    print(f"{len(canciones)} songs with both caches" + (f", {len(saltadas)} left out" if saltadas else ""), flush=True)
    medir = lambda c, est: medir_guitarra(c["ga"], c["gn"], {**est, "beats": c["ga"]["beats"],
                                                             "compases": c["ga"]["compases"]})
    base = {c["song"]: medir(c, c["mad"]) for c in canciones}
    puerta = {s for s, m in base.items() if m["chord_beats"] and m["chord_beats"] >= 0.2 * m["beats"]}

    # 1. the diagnostics
    print("\n" + "-" * 100 + "\nG4 stage 2c, diagnostics (rule 5; written before the data, see PUERTA_G4_2C in banco.py)")
    i1 = suma_i1([c["i1"] for c in canciones if c["song"] in puerta])
    nombres_o = {"arp": "hand shape written as arpeggio", "shape": "other hand shape (riff/picking in the shape)",
                 "event": "chord event outside hand shapes"}
    print(f"\nI1. MuScriptor's single notes on the official chord beats of the gate songs ({len(puerta)} songs): "
          f"{i1['beats']} beats, {i1['notes']} notes starting on them, chord tones {i1['chord_tones']} "
          + ("(-)" if i1["share"] is None else f"({i1['share']:.1%})"))
    for o, v in i1["by_origin"].items():
        print(f"   {nombres_o[o]:46} beats {v['beats']:>5}  notes {v['notes']:>5}  chord tones {v['chord_tones']:>5}  "
              + ("-" if v["share"] is None else f"{v['share']:.1%}"))
    m1 = i1["on_official_single_notes"]
    print(f"   data: on official single-note beats where MuScriptor also plays one: {m1['beats']} beats, {m1['notes']} "
          f"notes, the official note's pitch class {m1['same_pc']} (" + ("-" if m1["share"] is None else
                                                                          f"{m1['share']:.1%}") + ")")
    print(f"   Criterion: chord tones >= {I1_TONOS:.0%} -> I3 is built.  This set: "
          + ("yes" if i1["builds_I3"] else "no"))
    if CONJUNTO == "dev" or VER_VALIDACION:
        print("   Per song (gate songs): beats, notes, chord tones")
        for c in canciones:
            if c["song"] in puerta:
                s = suma_i1([c["i1"]])
                print(f"     {c['song'][:44]:44} {s['beats']:>5} {s['notes']:>5} {s['chord_tones']:>5}  "
                      + ("-" if s["share"] is None else f"{s['share']:.1%}"))
    todas_i2 = [f for c in canciones for f in c["i2"]]
    i2 = diagnostico_i2(todas_i2)
    print(f"\nI2. Who is right where MuScriptor and madmom disagree, on our grid ({len(canciones)} songs; MuScriptor right = "
          f"positive class; AUC >= {I2_AUC} or <= {1 - I2_AUC:.2f} with {I2_MIN}+ beats of each separates)")
    for grupo, g in i2["groups"].items():
        print(f"   {grupo}: MuScriptor right {g['musc_right']}, only madmom right {g['madmom_right']}")
        for nombre, m in g["measures"].items():
            print(f"     {nombre:34} AUC {'-' if m['auc'] is None else format(m['auc'], '.3f'):>5}  "
                  f"(n {m['n_musc']}/{m['n_madmom']}; quartiles MuScriptor right {m['q_musc']}, madmom right "
                  f"{m['q_madmom']})" + ("  SEPARATES" if m["separates"] else ""))
    ch = i2["chosen"]
    print("   Criterion: a measure separates -> H-c is built with the farthest from 0.5.  This set: "
          + (f"yes, {ch['measure']} in {ch['group']} (AUC {ch['auc']:.3f})" if ch else "no"))

    # what is built: development decides, validation reads it (rule 6)
    if CONJUNTO == "dev":
        decide = {"I3": i1["builds_I3"], "H-c": None}
        if ch:
            decide["H-c"] = {**ch, **(umbral_youden(todas_i2, ch) or {})}
    else:
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["g4_stage2c"]
            decide = dev["decisions"]
        except Exception:
            raise SystemExit("No development result of stage 2c yet: run --set dev first (validation uses its decisions).")
    hc = decide.get("H-c")
    construidas = [v for v, ok in (("I3", decide["I3"]), ("H-c", bool(hc)), ("I3+H-c", decide["I3"] and bool(hc))) if ok]
    print(f"\nBuilt (decided in development): {', '.join(construidas) or 'nothing'}"
          + (f"; H-c: {hc['measure']} in {hc['group']}, madmom when {hc['direction']} {hc['threshold']} "
             f"(Youden J {hc.get('youden_j')})" if hc else ""))

    # 2. the variants
    variantes = ["MuScriptor", "madmom"] + construidas
    filas = {v: [] for v in variantes}
    cuentas = {v: {"shapes_added": 0, "beats_to_madmom": 0} for v in variantes}
    for c in canciones:
        for v in variantes:
            if v == "madmom":
                m = base[c["song"]]
            else:
                est = c["musc"]
                if v in ("I3", "I3+H-c"):
                    est, n = arpegio_a_forma(est, c["medios"])
                    cuentas[v]["shapes_added"] += n
                if v in ("H-c", "I3+H-c"):
                    est, n = selector_pulsos(est, c["beats"], elegidos_hc(c["desacuerdo"], hc), c["madmom"])
                    cuentas[v]["beats_to_madmom"] += n
                m = medir(c, est)
            fila = {k: x for k, x in m.items() if not k.startswith("_")}
            filas[v].append({"song": c["song"], "refs": c["refs"], "file": f"stage2c-{v}", **fila})
    resultados = {}
    for v, fs in filas.items():
        t = totales_guitarra(fs)
        if v in construidas or a.tables:
            tabla_guitarra(fs, t, f"Stage 2c: {v}" + {"MuScriptor": " (as it is)", "madmom": " (as it is: mix-cnn-grid)"}
                           .get(v, ""))
        resultados[v] = {"songs": fs, "total": t, "events": cuentas[v]}
    g_base = resumen_g1(filas["madmom"], puerta)
    base_score, base_f = resultados["madmom"]["total"]["score"], g_base["ch_f"]
    print("\n" + "-" * 100 + f"\nG4 stage 2c, gate PUERTA_G4_2C (I7, written before the data): against madmom on the mix "
          f"(score {base_score}, ch_f {base_f} over the {len(puerta)} gate songs): score +{PUERTA_G4_2C['score']:.0f} or "
          f"single notes F >= {PUERTA_G4_2C['mono_f']}, and ch_f not below madmom's. Winner: the most ch_f of "
          f"{', '.join(C_DECIDEN)} built and passing (within {C_EMPATE:.1%}: the simplest).")
    print(f"{'variant':12} {'score':>6} {'d.score':>7} {'mono F':>6} {'root':>6} {'compat':>6} {'type':>6} {'prec':>6} "
          f"{'ch_f':>6} {'d.ch_f':>7} {'chords':>6} {'chg/bar':>11} {'strum/bar':>11} {'shapes':>6} {'to mad':>6}  gate")
    decision = {}
    for v, r in resultados.items():
        g = resumen_g1(r["songs"], puerta)
        sc, mf = r["total"]["score"], r["total"].get("mono_f")
        pasa = bool(sc is not None and base_score is not None
                    and (sc - base_score >= PUERTA_G4_2C["score"] - 1e-9 or (mf or 0) >= PUERTA_G4_2C["mono_f"] - 1e-9)
                    and g["ch_f"] >= base_f - PUERTA_G4_2C["ch_f_baja"] - 1e-9)
        rt = g["rhythm"]
        q = lambda x: "-/-" if not x or x.get("median") is None else f"{x['median']}/{x['median_ref']}"
        decision[v] = {"score": sc, "mono_f": mf, "decides": v in C_DECIDEN, "passes": pasa,
                       "d_score": None if sc is None or base_score is None else round(sc - base_score, 2),
                       "d_ch_f": round(g["ch_f"] - base_f, 4),
                       **{k: g[k] for k in ("ch_root", "ch_compat", "ch_type", "ch_prec", "ch_f", "est_chord_beats",
                                            "songs", "rhythm")}, **r["events"]}
        print(f"{v:12} {sc!s:>6} {('-' if decision[v]['d_score'] is None else format(decision[v]['d_score'], '+.1f')):>7} "
              f"{('-' if mf is None else format(mf, '.3f')):>6} {g['ch_root']:6.3f} {g['ch_compat']:6.3f} "
              f"{g['ch_type']:6.3f} {g['ch_prec']:6.3f} {g['ch_f']:6.3f} {100 * (g['ch_f'] - base_f):+7.1f} "
              f"{g['est_chord_beats']:>6} {q(rt.get('chg_bar')):>11} {q(rt.get('strum_bar')):>11} "
              f"{r['events']['shapes_added']:>6} {r['events']['beats_to_madmom']:>6}  "
              + (("passes" if pasa else "does not pass") + ("" if v in C_DECIDEN else " (data, does not decide)")))
    # reproduction: MuScriptor and madmom as they are against stage 2b (same caches, same grid)
    try:
        s2b = json.loads(ruta_resultado("g4-hib").read_text(encoding="utf-8"))["g4_stage2b"]["variants"]
        for v in ("MuScriptor", "madmom"):
            ok = abs((s2b[v]["score"] or 0) - (decision[v]["score"] or 0)) < 0.05 \
                and abs(s2b[v]["ch_compat"] - decision[v]["ch_compat"]) < 5e-4
            print(f"  {v} as it is against stage 2b (g4-hib): score {s2b[v]['score']} / compat {s2b[v]['ch_compat']} -> "
                  + ("the same" if ok else "DIFFERENT"))
    except Exception:
        print("  (no stage-2b result g4-hib to check MuScriptor and madmom against)")
    try:
        bt = json.loads(ruta_resultado(a.baseline).read_text(encoding="utf-8"))["variants"]["mix-cnn-grid"]["total"]
        ok = abs((bt["score"] or 0) - (base_score or 0)) < 0.05
        print(f"  madmom as it is against {a.baseline} mix-cnn-grid: score {bt['score']} -> "
              + ("the same" if ok else "DIFFERENT"))
    except Exception:
        print(f"  (no 'chords' result {a.baseline} to check madmom against)")
    pasan = [v for v in C_DECIDEN if v in decision and decision[v]["passes"]]
    ganadora = None
    if pasan:
        mejor = max(decision[v]["ch_f"] for v in pasan)
        ganadora = next(v for v in C_DECIDEN if v in pasan and decision[v]["ch_f"] >= mejor - C_EMPATE - 1e-9)
    if not construidas:
        print("  Neither diagnostic passes in development: no variant is measured (MuScriptor and madmom only as data).")
    print(f"  Winner in this set: {ganadora or 'none'}" + ("" if pasan or not construidas else
                                                         " (none passes: nothing is turned on)"))
    out = {"run": str(run), "model": a.model, "base_score": base_score, "base_ch_f": base_f,
           "gate_songs": sorted(puerta), "i1": i1, "i2": i2, "decisions": decide, "built": construidas,
           "variants": decision, "winner": ganadora, "skipped": len(saltadas)}
    if CONJUNTO != "dev":
        try:
            ganadora_dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))[
                "g4_stage2c"]["winner"]
        except Exception:
            ganadora_dev = "?"
        confirmada = bool(ganadora_dev and ganadora_dev != "?" and decision.get(ganadora_dev, {}).get("passes"))
        out.update(dev_winner=ganadora_dev, confirmed=confirmada)
        print(f"  Development winner: {ganadora_dev or 'none'} -> " + (
            "CONFIRMED in validation (rule 6). Taking it to the program is another task." if confirmada else
            ("NOT confirmed in validation: nothing is turned on" if ganadora_dev and ganadora_dev != "?" else
             "nothing to confirm" if ganadora_dev is None else "no development result yet (run --set dev first)")))
    salida = ruta_resultado(a.label)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"variants": resultados, "g4_stage2c": out}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    print(f"-> {salida}")


# ---- G4, I8 (21-12-2026; written before any data of it, after the user chose, from stage 2c's I7 data, to put
# MuScriptor as it is into the program as an option that stays off). Before it is offered, the bench checks that what
# the program writes (auto_cdlc.escribir_xml_guitarra_muscriptor: real chord shapes, single notes fingered in the song's
# tuning, only between the first phrase and END) keeps what the bench measured for MuScriptor as it is. From the caches
# only (MuScriptor's mix.json, moved by the run's lead-in silence into the arrangement's time; madmom's segments for the
# gate), on the run's bass XML. Criterion, per set on the same songs: pooled score at most 2 points below MuScriptor as
# it is, ch_f over the gate songs at most 0.02 below, and the program's version still passing PUERTA_G4_2C against
# madmom on the mix (measured in the same command). Development decides; validation must agree (rule 6). It decides
# only whether the option is offered as it is; it stays off by default either way (rule 2).
I8_PUERTA = {"score_baja": 2.0, "ch_f_baja": 0.02}
# Playability (21-12-2026, written before the data, after the user saw a real song's file: Cerca del mar, 349 hand
# shapes in 3.5 minutes, median 0.16 s). The program now writes with auto_cdlc.MUSC_TOCABLE (two-note chords that are
# not fifths or octaves as single notes; a one-strum hand shape shorter than 0.25 s joined to a neighbour that holds its
# notes) and never a barre over a lower played string. The command also writes the part with those switches off
# ("program, before") and counts, from the XML, hand shapes, those shorter than 0.25 s per minute, anchors per minute,
# anchor jumps of 5 frets or more and impossible barres. Criterion: the program keeps I8_PUERTA against MuScriptor as it
# is AND has at least 30 % fewer short hand shapes per minute than "program, before", with no impossible barre; in
# development, and validation in the same direction (rule 6). If it fails, the switches go back off.
I8_TOCABLE = {"cortas_s": 0.25, "menos_cortas": 0.30, "salto": 5}


def tocabilidad_xml(ruta):
    """Playability counts of a guitar XML (see I8_TOCABLE): minutes, hand shapes, short ones, anchors, jumps and
    impossible barres."""
    raiz = ET.parse(ruta).getroot()
    nivel = _hijos(raiz, "levels")[0]
    hs = [(float(h.get("startTime")), float(h.get("endTime"))) for h in _hijos(nivel, "handShapes")]
    an = [int(a.get("fret")) for a in _hijos(nivel, "anchors")]
    malas = 0
    for c in _hijos(raiz, "chordTemplates"):
        fr = [int(c.get(f"fret{i}", -1)) for i in range(6)]
        fi = [int(c.get(f"finger{i}", -1)) for i in range(6)]
        for d in {x for x in fi if x > 0}:
            cs = [s for s in range(6) if fi[s] == d]
            if len({fr[s] for s in cs}) > 1 or any(0 <= fr[s] < fr[cs[0]] for s in range(min(cs) + 1, max(cs))):
                malas += 1
                break
    t0 = min([h[0] for h in hs] + [float(n.get("time")) for n in _hijos(nivel, "notes")] or [0.0])
    t1 = max([h[1] for h in hs] + [float(n.get("time")) for n in _hijos(nivel, "notes")] or [0.0])
    return {"min": max(t1 - t0, 1.0) / 60, "shapes": len(hs), "short": sum(1 for a, b in hs if b - a < I8_TOCABLE["cortas_s"]),
            "anchors": len(an), "jumps": sum(1 for a, b in zip(an, an[1:]) if abs(a - b) >= I8_TOCABLE["salto"]),
            "bad_barres": malas}


def cmd_muscriptor_i8(a):
    """G4, I8: MuScriptor's guitar as auto-cdlc writes it, against MuScriptor as it is and madmom (see above)."""
    import tempfile
    c = auto_cdlc()
    run = Path(a.run) if Path(a.run).is_dir() else DATOS / "outputs" / a.run
    if not run.is_dir():
        raise SystemExit(f"No bench run {a.run} (datos/outputs/<run>).")
    musc_dir = DATOS / "guitar" / f"muscriptor-{a.model}"
    mad_dir = DATOS / "guitar" / f"chords-{run.name}"
    tmp = Path(tempfile.mkdtemp(prefix="banco-i8-"))
    filas = {"MuScriptor": [], "program": [], "program, before": [], "madmom": []}
    toca = {"program": [], "program, before": []}
    cuentas = {"acordes": 0, "notas": 0, "sin_forma": 0, "otros": 0, "dobles_a_nota": 0, "unidas": 0}
    saltadas = []
    refs = sorted(dir_refs().glob("*.json"))
    print(f"G4 I8: MuScriptor {a.model} as auto-cdlc writes it, grid and tuning of {run}; caches only", flush=True)
    try:
        for r in refs:
            ref = json.loads(r.read_text(encoding="utf-8"))
            rg = referencias_guitarra(ref, a.ref)
            if rg is None:
                continue
            nombre = nombre_archivo(ref["song"])
            cache_m = musc_dir / nombre / "mix.json"
            cache_d = mad_dir / nombre / "mix-cnn.json"
            carpeta = buscar_carpeta(ref, run)
            guardado = json.loads(cache_d.read_text(encoding="utf-8")) if cache_d.exists() else {}
            if not (cache_m.exists() and carpeta is not None and guardado.get("fingerprint") == ref.get("fingerprint")
                    and "segments" in guardado):
                saltadas.append(ref["song"])
                print(f"  skipped {ref['song']}: a cache or its folder in {run.name} is missing", flush=True)
                continue
            ga, gn, ta, tn = rg
            refs_txt = ta if ta == tn else f"{ta[:3]}+{tn[:3]}"
            _, xml, diag = carpeta_cancion(carpeta)
            pad = silencio_inicial(carpeta, diag)
            _, _, beats = leer_xml(xml, pad)
            beats = [b for b in beats if b >= -0.5]
            seg = [(x[0], x[1], tuple(x[2]) if x[2] else None) for x in guardado["segments"]]
            ruta_m = tmp / f"{len(filas['madmom'])}-madmom.xml"
            escribir_xml_acordes(ruta_m, eventos_en_rejilla(seg, beats), beats, beats[-1] + 2.0 if beats else 0.0)
            notas = notas_muscriptor(None, cache_m, a.model)
            ruta_p = tmp / f"{len(filas['madmom'])}-program.xml"
            notas_p = [(t0 + pad, t1 + pad, p, i) for t0, t1, p, i in notas]
            cuenta = c.escribir_xml_guitarra_muscriptor(xml, ruta_p, None, None, notas=notas_p)
            ruta_a = tmp / f"{len(filas['madmom'])}-before.xml"
            c.escribir_xml_guitarra_muscriptor(xml, ruta_a, None, None, notas=notas_p, tocable={})
            for k in cuentas:
                cuentas[k] += cuenta.get(k, 0)
            toca["program"].append(tocabilidad_xml(ruta_p))
            toca["program, before"].append(tocabilidad_xml(ruta_a))
            partes = {"MuScriptor": guitarra_de_notas(notas), "program": leer_guitarra(ruta_p, pad),
                      "program, before": leer_guitarra(ruta_a, pad), "madmom": leer_guitarra(ruta_m, 0.0)}
            for v, est in partes.items():
                est["beats"], est["compases"] = ga["beats"], ga["compases"]
                m = medir_guitarra(ga, gn, est)
                filas[v].append({"song": ref["song"], "refs": refs_txt, "file": f"i8-{v}",
                                 **{k: x for k, x in m.items() if not k.startswith("_")}})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not filas["MuScriptor"]:
        raise SystemExit("No song has the caches: run muscriptor.bat and modelos_guitarra.bat first.")
    puerta = {f["song"] for f in filas["madmom"] if f["chord_beats"] and f["chord_beats"] >= 0.2 * f["beats"]}
    res = {}
    for v, fs in filas.items():
        t = totales_guitarra(fs)
        if v == "program" or a.tables:
            tabla_guitarra(fs, t, f"I8: {v}")
        res[v] = {"songs": fs, "total": t, "gate": resumen_g1(fs, puerta)}
    base_sc, base_f = res["madmom"]["total"]["score"], res["madmom"]["gate"]["ch_f"]
    print("\n" + "-" * 100 + f"\nG4 I8, written before the data: the program's version at most {I8_PUERTA['score_baja']} "
          f"points of score and {I8_PUERTA['ch_f_baja']} of ch_f below MuScriptor as it is, and passing PUERTA_G4_2C "
          f"against madmom (score {base_sc}, ch_f {base_f}, {len(puerta)} gate songs)")
    print(f"{'variant':12} {'score':>6} {'mono F':>6} {'root':>6} {'compat':>6} {'type':>6} {'prec':>6} {'ch_f':>6} "
          f"{'chords':>6} {'chg/bar':>11} {'strum/bar':>11}")
    for v, r in res.items():
        g = r["gate"]
        rt = g["rhythm"]
        q = lambda x: "-/-" if not x or x.get("median") is None else f"{x['median']}/{x['median_ref']}"
        print(f"{v:12} {r['total']['score']!s:>6} {r['total'].get('mono_f')!s:>6} {g['ch_root']:6.3f} "
              f"{g['ch_compat']:6.3f} {g['ch_type']:6.3f} {g['ch_prec']:6.3f} {g['ch_f']:6.3f} {g['est_chord_beats']:>6} "
              f"{q(rt.get('chg_bar')):>11} {q(rt.get('strum_bar')):>11}")
    p, m = res["program"], res["MuScriptor"]
    d_sc = round(p["total"]["score"] - m["total"]["score"], 2)
    d_f = round(p["gate"]["ch_f"] - m["gate"]["ch_f"], 4)
    pasa_g4 = bool((p["total"]["score"] - base_sc >= PUERTA_G4_2C["score"] - 1e-9
                    or (p["total"].get("mono_f") or 0) >= PUERTA_G4_2C["mono_f"] - 1e-9)
                   and p["gate"]["ch_f"] >= base_f - PUERTA_G4_2C["ch_f_baja"] - 1e-9)
    conserva = d_sc >= -I8_PUERTA["score_baja"] - 1e-9 and d_f >= -I8_PUERTA["ch_f_baja"] - 1e-9 and pasa_g4
    print(f"  program - MuScriptor as it is: score {d_sc:+.2f}, ch_f {d_f:+.4f}; PUERTA_G4_2C against madmom: "
          + ("passes" if pasa_g4 else "does not pass"))
    suma = lambda v: {k: sum(x[k] for x in toca[v]) for k in toca[v][0]} if toca[v] else {}
    tp, ta = suma("program"), suma("program, before")
    pm = lambda s, k: round(s[k] / s["min"], 2) if s else None
    print(f"  Playability (I8_TOCABLE), per minute of guitar part: {'':8} shapes  short<{I8_TOCABLE['cortas_s']}s  anchors  "
          f"jumps>={I8_TOCABLE['salto']}  impossible barres")
    for v, s in (("program", tp), ("program, before", ta)):
        print(f"    {v:17} {pm(s, 'shapes'):>8} {pm(s, 'short'):>12} {pm(s, 'anchors'):>8} {pm(s, 'jumps'):>9} "
              f"{s.get('bad_barres', 0):>8}")
    menos = None if not ta or not ta["short"] else round(1 - pm(tp, "short") / pm(ta, "short"), 3)
    tocable = bool(menos is not None and menos >= I8_TOCABLE["menos_cortas"] - 1e-9 and tp.get("bad_barres", 0) == 0)
    print(f"  short shapes {('-' if menos is None else f'{-menos:+.0%}')} against before "
          f"({cuentas['dobles_a_nota']} two-note chords written as a note, {cuentas['unidas']} short shapes joined); "
          f"playability: " + ("better as written (30 %+ fewer short shapes, no impossible barre)" if tocable else
                              "NOT as written"))
    conserva = conserva and tocable
    print(f"  Written: {cuentas['acordes']} chords ({cuentas['otros']} runs of 'other' chords with their own pitches, "
          f"{cuentas['sin_forma']} runs left out with no shape), {cuentas['notas']} single notes")
    print("  I8 in this set: " + ("KEEPS what MuScriptor gives and is more playable (the switches stay on; the option "
                                  "stays off by default)" if conserva else
                                  "DOES NOT pass: look at what the writing loses (or turn MUSC_TOCABLE off) before "
                                  "offering it"))
    out = {"run": str(run), "model": a.model, "d_score": d_sc, "d_ch_f": d_f, "passes_g4_2c": pasa_g4,
           "keeps": conserva, "counts": cuentas, "skipped": len(saltadas), "playable": tocable,
           "playability": {"program": tp, "program, before": ta, "fewer_short": menos},
           "variants": {v: {"total": r["total"], "gate": r["gate"]} for v, r in res.items()}}
    if CONJUNTO != "dev":
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["g4_i8"]["keeps"]
        except Exception:
            dev = None
        out["dev_keeps"] = dev
        print("  Development: " + ("keeps" if dev else "does not keep" if dev is False else "no result yet")
              + " -> " + ("CONFIRMED in validation" if dev and conserva else "not confirmed"))
    salida = ruta_resultado(a.label)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"variants": {v: {"songs": r["songs"], "total": r["total"]} for v, r in res.items()},
                                  "g4_i8": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {salida}")


# ---- J4 (26-12-2026, asked for by the user; written before any data of it). The hand moves too often in the MuScriptor
# guitar (46 anchors per minute in development, 50 in validation, almost one per hand shape). The program can now leave
# out the anchors the hand doesn't need (auto_cdlc.juntar_anclas, MUSC_TOCABLE's 'juntar_anclas', off): one rule and no
# variants. This stage writes each song's guitar twice from the caches, as the program does today and with that switch,
# and compares them. Gate, the user's: anchors per minute (pooled) at least 30 % fewer, score at most 0.5 points lower
# and ch_f (pooled over the gate songs: official chords on 20 %+ of the beats) at most 0.005 lower, in development; and
# the same three in validation (totals only, rule 6) to confirm it. The switch stays off even if it passes
# (turned on by the user on 27-12-2026, after seeing it in the game).
# Neither score nor ch_f reads anchors, so they only check that joining them touches nothing else. What a bad join would
# spoil is a note left out of the hand, so it is counted as data: fretted notes outside their anchor's four frets.
J4_PUERTA = {"menos_anclas": 0.30, "score_baja": 0.5, "ch_f_baja": 0.005}


def fuera_de_ancla(ruta):
    """(fretted notes outside the frets of the anchor in force, fretted notes) of a one-level guitar XML, chords too."""
    import bisect
    raiz = ET.parse(ruta).getroot()
    nivel = _hijos(raiz, "levels")[0]
    anclas = sorted((float(x.get("time")), int(x.get("fret")), float(x.get("width") or 4)) for x in _hijos(nivel, "anchors"))
    plantillas = [[int(x.get(f"fret{i}", -1)) for i in range(6)] for x in _hijos(raiz, "chordTemplates")]
    pisadas = [(float(n.get("time")), int(n.get("fret"))) for n in _hijos(nivel, "notes")]
    pisadas += [(float(x.get("time")), f) for x in _hijos(nivel, "chords") for f in plantillas[int(x.get("chordId"))]]
    pisadas = [x for x in pisadas if x[1] > 0]
    tiempos = [x[0] for x in anclas]
    fuera = 0
    for t, f in pisadas:
        k = bisect.bisect_right(tiempos, t + 1e-4) - 1
        fuera += k < 0 or not anclas[k][1] <= f < anclas[k][1] + anclas[k][2]
    return fuera, len(pisadas)


def cmd_muscriptor_j4(a):
    """J4: MuScriptor's guitar as auto-cdlc writes it, with and without joining the anchors the hand doesn't need (see
    above J4_PUERTA)."""
    import tempfile
    c = auto_cdlc()
    run = Path(a.run) if Path(a.run).is_dir() else DATOS / "outputs" / a.run
    if not run.is_dir():
        raise SystemExit(f"No bench run {a.run} (datos/outputs/<run>).")
    modos = {"program": {**c.MUSC_TOCABLE, "juntar_anclas": False}, "joined": {**c.MUSC_TOCABLE, "juntar_anclas": True}}
    filas, toca, saltadas = {v: [] for v in modos}, {v: [] for v in modos}, 0
    print(f"J4: anchors of the MuScriptor {a.model} guitar, as the program writes them and joined; grid and tuning of "
          f"{run}; caches only", flush=True)
    tmp = Path(tempfile.mkdtemp(prefix="banco-j4-"))
    try:
        for r in sorted(dir_refs().glob("*.json")):
            ref = json.loads(r.read_text(encoding="utf-8"))
            rg = referencias_guitarra(ref, a.ref)
            if rg is None:
                continue
            cache = DATOS / "guitar" / f"muscriptor-{a.model}" / nombre_archivo(ref["song"]) / "mix.json"
            carpeta = buscar_carpeta(ref, run)
            if carpeta is None or not cache.exists():
                saltadas += 1
                print(f"  skipped {ref['song']}: no MuScriptor cache or not in {run.name}", flush=True)
                continue
            ga, gn, ta, tn = rg
            _, xml, diag = carpeta_cancion(carpeta)
            pad = silencio_inicial(carpeta, diag)
            notas = [(t0 + pad, t1 + pad, p, i) for t0, t1, p, i in notas_muscriptor(None, cache, a.model)]
            for v, tocable in modos.items():
                ruta = tmp / f"{v}.xml"
                c.escribir_xml_guitarra_muscriptor(xml, ruta, None, None, notas=notas, tocable=tocable)
                fuera, pisadas = fuera_de_ancla(ruta)
                toca[v].append({**tocabilidad_xml(ruta), "outside": fuera, "fretted": pisadas})
                est = leer_guitarra(ruta, pad)
                est["beats"], est["compases"] = ga["beats"], ga["compases"]
                filas[v].append({"song": ref["song"], "refs": ta if ta == tn else f"{ta[:3]}+{tn[:3]}", "file": f"j4-{v}",
                                 **{k: x for k, x in medir_guitarra(ga, gn, est).items() if not k.startswith("_")}})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not filas["program"]:
        raise SystemExit("No song has the caches: run muscriptor.bat first.")
    puerta = {f["song"] for f in filas["program"] if f["chord_beats"] and f["chord_beats"] >= 0.2 * f["beats"]}
    res = {}
    for v in modos:
        s = {k: sum(x[k] for x in toca[v]) for k in toca[v][0]}
        res[v] = {"score": totales_guitarra(filas[v])["score"], "ch_f": resumen_g1(filas[v], puerta)["ch_f"],
                  "anchors_min": round(s["anchors"] / s["min"], 2), "jumps_min": round(s["jumps"] / s["min"], 2),
                  "outside": s["outside"], "fretted": s["fretted"]}
    print("\n" + "-" * 100 + f"\nJ4, written before the data ({len(filas['program'])} songs, {len(puerta)} gate songs, "
          f"{saltadas} left out)")
    if CONJUNTO == "dev" or VER_VALIDACION:
        print(f"{'song':44} {'anchors/min':>17} {'jumps>=5/min':>15}")
        for f, x, y in zip(filas["program"], toca["program"], toca["joined"]):
            print(f"{f['song'][:44]:44} {x['anchors'] / x['min']:>8.1f} ->{y['anchors'] / y['min']:>6.1f} "
                  f"{x['jumps'] / x['min']:>7.1f} ->{y['jumps'] / y['min']:>5.1f}")
    print(f"{'variant':10} {'score':>6} {'ch_f':>7} {'anchors/min':>12} {'jumps>=5/min':>13}   notes outside their anchor (data)")
    for v, x in res.items():
        print(f"{v:10} {x['score']!s:>6} {x['ch_f']:>7.4f} {x['anchors_min']:>12} {x['jumps_min']:>13}   {x['outside']} of "
              f"{x['fretted']}")
    p, j = res["program"], res["joined"]
    menos = round(1 - j["anchors_min"] / p["anchors_min"], 4) if p["anchors_min"] else 0.0
    d_sc, d_f = round(j["score"] - p["score"], 2), round(j["ch_f"] - p["ch_f"], 4)
    pasa = bool(menos >= J4_PUERTA["menos_anclas"] - 1e-9 and d_sc >= -J4_PUERTA["score_baja"] - 1e-9
                and d_f >= -J4_PUERTA["ch_f_baja"] - 1e-9)
    print(f"  joined - program: anchors per minute {-menos:+.1%}, score {d_sc:+.2f}, ch_f {d_f:+.4f}\n"
          f"  Gate: {J4_PUERTA['menos_anclas']:.0%} fewer anchors or more, score down {J4_PUERTA['score_baja']} at most, ch_f "
          f"down {J4_PUERTA['ch_f_baja']} at most -> " + ("PASSES" if pasa else "DOES NOT PASS"))
    out = {"run": str(run), "model": a.model, "songs_n": len(filas["program"]), "skipped": saltadas, "variants": res,
           "fewer_anchors": menos, "d_score": d_sc, "d_ch_f": d_f, "passes": pasa}
    if CONJUNTO != "dev":
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["j4"]["passes"]
        except (OSError, KeyError, ValueError):
            dev = None
        out["confirmed"] = None if dev is None else bool(dev and pasa)
        print("  Development: " + {True: "passes", False: "does not pass", None: "no result yet"}[dev] + " -> "
              + ("CONFIRMED in validation (the switch stays off: turning it on is the user's decision)"
                 if out["confirmed"] else "not confirmed"))
    salida = ruta_resultado(a.label)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"j4": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {salida}")


# ---- F1 (21-12-2026, the committee of that afternoon: "Roadmap F1"; written before any data of it). Two diagnostics of
# rule 5, bench only, from the MuScriptor caches the bench already has (datos/guitar/muscriptor-<model>/<song>/mix.json,
# its whole event stream: every instrument, the bass too) and the bass run 0.9.3-b2 (its XMLs, lead-in silence and
# muertas.json). No audio is processed and auto_cdlc.py doesn't change. Development decides; validation is read only in
# totals and must go the same way (rule 6). A song without the MuScriptor cache, or not in the run, is left out (and said).
#
# J5, MuScriptor's bass as a third opinion.
#   MuScriptor's bass notes: the cache's notes whose instrument name has "bass" (notas_muscriptor), in song time (the
#   audio MuScriptor read is the bench's audio), each onset moved to the nearest sixteenth of our grid (the run's bass
#   XML beats, minus its lead-in silence: what the program would have; onsets outside the grid stay), only in the stretch
#   the official chart covers (its first note - 1 s to its last + 1 s, as medir does). Pitch as MuScriptor writes it
#   (MIDI at A440, no cents).
#   F of notes against the official bass (50 ms and the same sounding pitch, as medir: official MIDI + its cents), mean
#   per song, next to ours (our XML's complete arrangement, our cents). As data: MuScriptor's raw onsets (not on the grid)
#   and MuScriptor one note at a time (of the notes starting within MUSC_JUNTAS_S, the lowest).
#   Diagnostic. Each of our notes (in the official stretch, dead notes left out) is "right" if it is matched to an official
#   note (50 ms and the same sounding pitch, one to one as medir matches) and "wrong" otherwise. Measure: MuScriptor
#   agrees (1) if one of its bass notes on the grid starts within 50 ms of ours with the same sounding pitch (|ours + our
#   cents - its| < 0.5 semitones), else 0. AUC of the agreement, "right" as the positive class, pooled over the songs, on
#   (a) all our notes and (b) our notes of unreliable pitch: the ones auto-cdlc kept as dead-note candidates in
#   muertas.json (rasgos_muertas: pYIN and CREPE trust a pitch on at most half of the note's first frames), placed by
#   their slot (tiempo_de_slot of analisis.json's grid, minus the lead-in silence) on the nearest of our notes within
#   J5_SLOT_S, when the candidate kept its slot (vivo). A group is read with J5_MIN notes of each label.
#   As data, not deciding: the same AUC with MuScriptor's raw onsets, and with an octave allowed.
#   Criterion: AUC >= 0.80 or <= 0.20 in (a) or (b) in development -> the vote "MuScriptor as third opinion" is proposed
#   (not built in F1), with the committee's gate: it goes in only if it raises the bass score 1 point or more in
#   development and doesn't lower it in validation. Validation confirms if the same group separates there the same way.
#   Nothing separates: J5 closes without code.
#
# J6, lead or rhythm guitar.
#   Songs of the set with both official Lead and Rhythm arrangements (datos/extracted/<key>/lead_RS2.xml and
#   rhythm_RS2.xml). Each MuScriptor guitar note (instrument name with "guitar" and not "bass", as guitarra_de_notas) is
#   labelled Lead if an official Lead note (every note of each event of leer_guitarra, its sounding pitch) starts within
#   50 ms with the same pitch and no Rhythm note does; Rhythm the other way round; notes matching both or neither are
#   left out (counted as data).
#   Diagnostic. Score of a note: the share of Lead among the labelled notes of its instrument in the OTHER songs of the set
#   (the song itself left out, so nothing is fitted on it); an instrument with no labelled note elsewhere gives no value
#   (the note is left out, counted). AUC of that score, Lead as the positive class, pooled, with J5_MIN notes of each label.
#   As data: notes per instrument and label (development only); in validation, also the score taken from the development
#   shares.
#   Criterion: AUC >= 0.80 or <= 0.20 in development -> propose (not build) how two guitar arrangements would go in the
#   .psarc. Validation confirms if it separates the same way there. Otherwise J6 closes, and G2 with it (committee,
#   21-12-2026 afternoon).
F1_AUC = 0.80
J5_MIN = 50
J5_SLOT_S = 0.03


def bajo_muscriptor(notas):
    """MuScriptor's bass notes [(start, end, MIDI, instrument)] of its notes (see J5)."""
    return [n for n in notas if "bass" in str(n[3]).lower()]


def a_semicorchea(t, beats):
    """An onset moved to the nearest sixteenth of a beat grid (a quarter of each beat); outside the grid it stays."""
    import bisect
    i = bisect.bisect_right(beats, t) - 1
    if i < 0 or i >= len(beats) - 1:
        return float(t)
    a, b = beats[i], beats[i + 1]
    return float(a + round((t - a) / (b - a) * 4) / 4 * (b - a))


def una_a_la_vez(notas):
    """One note at a time: of the notes starting within MUSC_JUNTAS_S, the lowest."""
    grupos = []
    for n in sorted(notas):
        if grupos and n[0] - grupos[-1][0][0] <= MUSC_JUNTAS_S:
            grupos[-1].append(n)
        else:
            grupos.append([n])
    return [min(g, key=lambda x: x[2]) for g in grupos]


def notas_bajo_j5(bajo, beats, rango, rejilla=True, una=False):
    """MuScriptor's bass notes as the bench reads ours ({'t', 'midi', 'techniques'}): on our grid (rejilla), in the official
    stretch (rango), one at a time (una: the lowest of those starting within MUSC_JUNTAS_S) if asked."""
    notas = sorted(bajo)
    if una:
        notas = una_a_la_vez(notas)
    out = []
    for t0, _, p, _ in notas:
        t = a_semicorchea(t0, beats) if rejilla else float(t0)
        if rango[0] <= t <= rango[1]:
            out.append({"t": round(t, 4), "midi": int(p), "techniques": []})
    return sorted(out, key=lambda x: (x["t"], x["midi"]))


def f_notas(rn, est, cents_ref, cents_est):
    """F of notes (50 ms and the same sounding pitch) as medir counts it."""
    misma = lambda r, e: ("dead" in r["techniques"] and "dead" in e["techniques"]) or \
        abs(e["midi"] + cents_est / 100.0 - (r["midi"] + cents_ref / 100.0)) < 0.5
    return f1(len(rn), len(est), len(emparejar(rn, est, TOL_NOTA, misma)))


def acuerdo_j5(nuestras, musc, cents_est, octava=False):
    """For each of our notes, 1 if a MuScriptor note starts within 50 ms with the same sounding pitch (or an octave away
    when octava), else 0."""
    ts = np.array([m["t"] for m in musc]) if musc else np.zeros(0)
    out = []
    for e in nuestras:
        p = e["midi"] + cents_est / 100.0
        cerca = np.flatnonzero(np.abs(ts - e["t"]) <= TOL_NOTA + 1e-9)
        ok = any(abs(musc[j]["midi"] - p) < 0.5 or (octava and min(abs(musc[j]["midi"] - p - 12),
                                                                    abs(musc[j]["midi"] - p + 12)) < 0.5) for j in cerca)
        out.append(int(ok))
    return out


def poco_fiables(notas, tiempos):
    """Indices of our notes (song time) with a candidate of unreliable pitch at tiempos (song time) within J5_SLOT_S."""
    ts = np.array([n["t"] for n in notas]) if notas else np.zeros(0)
    out = set()
    for t in tiempos:
        if len(ts):
            j = int(np.argmin(np.abs(ts - t)))
            if abs(ts[j] - t) <= J5_SLOT_S + 1e-9:
                out.add(j)
    return out


def filas_j5(rn, nuestras, musc, musc_crudo, cents_ref, cents_est, fiables_no):
    """The labelled notes of one song: [(1 right / 0 wrong, agrees, agrees raw, agrees with octave, unreliable)]."""
    misma = lambda r, e: abs(e["midi"] + cents_est / 100.0 - (r["midi"] + cents_ref / 100.0)) < 0.5
    bien = {j for _, j in emparejar(rn, nuestras, TOL_NOTA, misma)}
    ac = acuerdo_j5(nuestras, musc, cents_est)
    ac_c = acuerdo_j5(nuestras, musc_crudo, cents_est)
    ac_o = acuerdo_j5(nuestras, musc, cents_est, octava=True)
    return [(int(j in bien), ac[j], ac_c[j], ac_o[j], int(j in fiables_no))
            for j, e in enumerate(nuestras) if "dead" not in e["techniques"]]


def diagnostico_j5(filas):
    """J5 pooled: for all notes and the unreliable ones, the counts and the AUC of the agreement (and its data
    variants), and whether it separates."""
    res = {}
    for grupo, fs in (("all", filas), ("unreliable", [f for f in filas if f[4]])):
        bien = [f for f in fs if f[0] == 1]
        mal = [f for f in fs if f[0] == 0]
        g = {"right": len(bien), "wrong": len(mal),
             "right_agree": sum(f[1] for f in bien), "wrong_agree": sum(f[1] for f in mal)}
        leer = len(bien) >= J5_MIN and len(mal) >= J5_MIN
        for k, nombre in ((1, "auc"), (2, "auc_raw"), (3, "auc_octave")):
            a = auc_de([f[k] for f in bien], [f[k] for f in mal]) if leer else None
            g[nombre] = None if a is None else round(a, 4)
        g["separates"] = g["auc"] is not None and (g["auc"] >= F1_AUC - 1e-9 or g["auc"] <= 1 - F1_AUC + 1e-9)
        res[grupo] = g
    res["separates"] = res["all"]["separates"] or res["unreliable"]["separates"]
    return res


def notas_guitarra_oficial(g):
    """[(t, sounding MIDI)] of every note of an official guitar arrangement read with leer_guitarra."""
    return sorted((t, p) for t, ps, _, _ in g["eventos"] for p in ps)


def etiquetas_j6(guit, lead, rhythm):
    """For each MuScriptor guitar note (start, end, MIDI, instrument): 'lead', 'rhythm', 'both' or 'none' (see J6)."""
    def tiene(ref, t, p):
        ts = np.array([x[0] for x in ref]) if ref else np.zeros(0)
        return any(ref[j][1] == p for j in np.flatnonzero(np.abs(ts - t) <= TOL_NOTA + 1e-9))
    out = []
    for t, _, p, _ in guit:
        en_l, en_r = tiene(lead, t, int(p)), tiene(rhythm, t, int(p))
        out.append("both" if en_l and en_r else "lead" if en_l else "rhythm" if en_r else "none")
    return out


def cuentas_instrumento(canciones, fuera=None):
    """{instrument: [lead, rhythm]} of the labelled notes of the songs ([(song, [(instrument, label)])]), one left out."""
    c = {}
    for nombre, filas in canciones:
        if nombre == fuera:
            continue
        for inst, et in filas:
            if et in ("lead", "rhythm"):
                v = c.setdefault(inst, [0, 0])
                v[0 if et == "lead" else 1] += 1
    return c


def diagnostico_j6(canciones, cuentas_fijas=None):
    """J6 pooled: AUC of each note's instrument Lead share in the other songs (or in cuentas_fijas, the development counts,
    when given), Lead as the positive class."""
    pos, neg, sin_valor = [], [], 0
    for nombre, filas in canciones:
        c = cuentas_fijas if cuentas_fijas is not None else cuentas_instrumento(canciones, fuera=nombre)
        for inst, et in filas:
            if et not in ("lead", "rhythm"):
                continue
            v = c.get(inst)
            if not v or sum(v) == 0:
                sin_valor += 1
                continue
            (pos if et == "lead" else neg).append(v[0] / sum(v))
    a = auc_de(pos, neg) if len(pos) >= J5_MIN and len(neg) >= J5_MIN else None
    etiquetas = [et for _, filas in canciones for _, et in filas]
    return {"lead": len(pos), "rhythm": len(neg), "no_value": sin_valor,
            "both": etiquetas.count("both"), "none": etiquetas.count("none"),
            "auc": None if a is None else round(a, 4),
            "separates": a is not None and (a >= F1_AUC - 1e-9 or a <= 1 - F1_AUC + 1e-9)}


def cmd_muscriptor_f1(a):
    """F1: J5 (MuScriptor's bass as a third opinion) and J6 (lead or rhythm guitar), rule 5's diagnostics from the
    caches (see above F1_AUC)."""
    c = auto_cdlc()
    run = Path(a.run) if Path(a.run).is_dir() else DATOS / "outputs" / a.run
    if not run.is_dir():
        raise SystemExit(f"No bench run {a.run} (datos/outputs/<run>): it gives our bass notes, grid and lead-in silence.")
    musc_dir = DATOS / "guitar" / f"muscriptor-{a.model}"
    refs = sorted(dir_refs().glob("*.json"))
    ver = CONJUNTO == "dev" or VER_VALIDACION
    print(f"F1 (J5 and J6): MuScriptor {a.model} caches ({musc_dir}), bass run {run}, {len(refs)} songs in the set; "
          f"caches only (nothing is run again)", flush=True)
    f_filas, j5_filas, j6_canciones, inst_bajo, saltadas = [], [], [], {}, []
    sin_fiab = 0
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        nombre = nombre_archivo(ref["song"])
        cache = musc_dir / nombre / "mix.json"
        if not cache.exists():
            saltadas.append(ref["song"])
            print(f"  skipped {ref['song']}: no MuScriptor cache (mix.json)", flush=True)
            continue
        notas = notas_muscriptor(None, cache, a.model)
        # J6
        oficiales = guitarras_oficiales(ref)
        if "lead" in oficiales and "rhythm" in oficiales:
            lead = notas_guitarra_oficial(leer_guitarra(oficiales["lead"], 0.0))
            rhythm = notas_guitarra_oficial(leer_guitarra(oficiales["rhythm"], 0.0))
            guit = [n for n in notas if "guitar" in n[3].lower() and "bass" not in n[3].lower()]
            j6_canciones.append((ref["song"], list(zip([n[3] for n in guit], etiquetas_j6(guit, lead, rhythm)))))
        # J5
        carpeta = buscar_carpeta(ref, run)
        rn = ref.get("notes") or []
        if carpeta is None or not rn:
            print(f"  J5 skips {ref['song']}: " + ("not in the run" if carpeta is None else "no official bass notes"),
                  flush=True)
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        pad = silencio_inicial(carpeta, diag)
        nuestras, _, beats = leer_xml(xml, pad)
        _, cents_est = afinacion_xml(xml)
        cents_ref = cents_de_referencia(ref)
        rango = (rn[0]["t"] - 1.0, rn[-1]["t"] + 1.0)
        nuestras = [n for n in nuestras if rango[0] <= n["t"] <= rango[1]]
        bajo = bajo_muscriptor(notas)
        for n in bajo:
            inst_bajo[n[3]] = inst_bajo.get(n[3], 0) + 1
        musc = notas_bajo_j5(bajo, beats, rango)
        crudo = notas_bajo_j5(bajo, beats, rango, rejilla=False)
        una = notas_bajo_j5(bajo, beats, rango, una=True)
        tiempos = None
        if (carpeta / "muertas.json").exists() and (carpeta / "analisis.json").exists():
            completo = np.array(json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))["completo"], float)
            cands = json.loads((carpeta / "muertas.json").read_text(encoding="utf-8")).get("candidatas") or []
            tiempos = [c.tiempo_de_slot(completo, cd["slot"]) - pad for cd in cands
                       if cd.get("slot") is not None and cd.get("vivo", True)]
        else:
            sin_fiab += 1
        fn = poco_fiables(nuestras, tiempos or [])
        fs = filas_j5(rn, nuestras, musc, crudo, cents_ref, cents_est, fn)
        j5_filas += fs
        fila = {"song": ref["song"], "ref_notes": len(rn), "ours_notes": len(nuestras), "musc_notes": len(musc),
                "ours_f": round(f_notas(rn, nuestras, cents_ref, cents_est), 4),
                "musc_f": round(f_notas(rn, musc, cents_ref, 0.0), 4),
                "musc_raw_f": round(f_notas(rn, crudo, cents_ref, 0.0), 4),
                "musc_one_f": round(f_notas(rn, una, cents_ref, 0.0), 4),
                "unreliable": len(fn), "with_muertas": tiempos is not None}
        f_filas.append(fila)
    if not f_filas and not j6_canciones:
        raise SystemExit("No song has a MuScriptor cache: run 'muscriptor' (muscriptor.bat) first.")

    # J5
    print("\n" + "-" * 100 + "\nJ5, MuScriptor's bass as a third opinion (rule 5; written before the data, see F1_AUC)")
    out = {"run": str(run), "model": a.model, "skipped": len(saltadas)}
    if f_filas:
        if ver:
            print(f"{'song':44} {'notes':>6} {'ours F':>7} {'MuS F':>7} {'raw F':>7} {'one F':>7} {'unrel.':>6}")
            for f in f_filas:
                print(f"{f['song'][:44]:44} {f['ref_notes']:>6} {f['ours_f']:7.3f} {f['musc_f']:7.3f} "
                      f"{f['musc_raw_f']:7.3f} {f['musc_one_f']:7.3f} {f['unreliable']:>6}")
        media = lambda k: round(float(np.mean([f[k] for f in f_filas])), 4)
        tot = {"songs": len(f_filas), **{k: media(k) for k in ("ours_f", "musc_f", "musc_raw_f", "musc_one_f")},
               "musc_bass_notes": sum(f["musc_notes"] for f in f_filas),
               "songs_without_muertas": sin_fiab, "instruments": inst_bajo}
        print(f"Notes F, mean of {tot['songs']} songs: ours {tot['ours_f']:.3f} | MuScriptor on our grid "
              f"{tot['musc_f']:.3f} ({tot['musc_f'] - tot['ours_f']:+.3f}) | data: raw onsets {tot['musc_raw_f']:.3f}, "
              f"one note at a time {tot['musc_one_f']:.3f}")
        print(f"MuScriptor bass instruments: " + (", ".join(f"{k} {v}" for k, v in sorted(inst_bajo.items()))
                                                   or "none (MuScriptor wrote no bass)")
              + (f"; {sin_fiab} songs without muertas.json (no unreliable notes there)" if sin_fiab else ""))
        d5 = diagnostico_j5(j5_filas)
        r3 = lambda x: "-" if x is None else f"{x:.3f}"
        for grupo, nombre in (("all", "all our notes"), ("unreliable", "our notes of unreliable pitch")):
            g = d5[grupo]
            print(f"  {nombre:32} right {g['right']:>6} (MuScriptor agrees {g['right_agree']}), wrong {g['wrong']:>6} "
                  f"(agrees {g['wrong_agree']}) -> AUC {r3(g['auc'])}  (data: raw {r3(g['auc_raw'])}, octave "
                  f"{r3(g['auc_octave'])})" + ("  SEPARATES" if g["separates"] else ""))
        print(f"  Criterion: AUC >= {F1_AUC} or <= {1 - F1_AUC:.2f} (with {J5_MIN}+ notes of each label) in either group "
              f"-> propose the vote.  This set: " + ("separates" if d5["separates"] else "does not separate"))
        out["j5"] = {"total": tot, "diagnostic": d5, "songs": f_filas}
    else:
        print("  no song for J5 (none in the run)")
    # J6
    print("\n" + "-" * 100 + "\nJ6, lead or rhythm guitar (rule 5; written before the data, see F1_AUC)")
    if j6_canciones:
        d6 = diagnostico_j6(j6_canciones)
        print(f"  {len(j6_canciones)} songs with official Lead and Rhythm; MuScriptor guitar notes: Lead {d6['lead']}, "
              f"Rhythm {d6['rhythm']} (both {d6['both']}, neither {d6['none']}, instrument not in the other songs "
              f"{d6['no_value']}) -> AUC {'-' if d6['auc'] is None else format(d6['auc'], '.3f')} (Lead share of the "
              f"note's instrument in the other songs)" + ("  SEPARATES" if d6["separates"] else ""))
        todas = cuentas_instrumento(j6_canciones)
        if ver:
            for inst, (l, rr) in sorted(todas.items(), key=lambda kv: -sum(kv[1])):
                print(f"    {inst:34} Lead {l:>6}  Rhythm {rr:>6}  Lead share {l / max(l + rr, 1):.2f}")
        out["j6"] = {"songs_n": len(j6_canciones), "diagnostic": d6, "instruments": todas}
        if CONJUNTO != "dev":
            try:
                dev6 = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["f1"]["j6"]
                d6d = diagnostico_j6(j6_canciones, cuentas_fijas=dev6["instruments"])
                out["j6"]["with_dev_shares"] = d6d
                print(f"  data: with the development shares, AUC "
                      f"{'-' if d6d['auc'] is None else format(d6d['auc'], '.3f')} ({d6d['no_value']} notes of an "
                      f"instrument development hasn't labelled)")
            except Exception:
                print("  (no development result of F1 yet: the development shares can't be tried)")
        print(f"  Criterion: AUC >= {F1_AUC} or <= {1 - F1_AUC:.2f} (with {J5_MIN}+ notes of each label) -> propose two "
              f"guitar arrangements.  This set: " + ("separates" if d6["separates"] else "does not separate"))
    else:
        print("  no song of the set has both official Lead and Rhythm with a MuScriptor cache")
    # decisions
    j5s = out.get("j5", {}).get("diagnostic", {}).get("separates", False)
    j6s = out.get("j6", {}).get("diagnostic", {}).get("separates", False)
    print("\n" + "-" * 100)
    if CONJUNTO == "dev":
        print("Decisions (development):")
        print("  J5: " + ("SEPARATES -> propose (not build) the vote 'MuScriptor as third opinion': where our pitch is "
                          "unreliable (or on every note, as the group that separated says) a note MuScriptor doesn't "
                          "agree with is dropped or takes MuScriptor's pitch; it goes in only if the bass score rises 1 "
                          "point or more in development and doesn't fall in validation (the committee's gate)"
                          if j5s else "does not separate -> J5 closes without code"))
        print("  J6: " + ("SEPARATES -> propose (not build) two guitar arrangements in the .psarc: MuScriptor's notes of "
                          "the instruments on the Lead side to a Lead arrangement (path Lead), the rest to the Rhythm one "
                          "(path Rhythm), each with its tone" if j6s else
                          "does not separate -> J6 closes, and G2 with it"))
        if not j5s and not j6s:
            print("  -> Nothing separates: F1 closes without code; next, F2/F3.")
    else:
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["f1"]
            d5d = dev.get("j5", {}).get("diagnostic", {})
            dev5, dev6 = d5d.get("separates", False), dev.get("j6", {}).get("diagnostic", {}).get("separates", False)
        except Exception:
            dev5 = dev6 = None
            d5d = {}
        def mismo_lado(x, y):
            return x is not None and y is not None and (x >= 0.5) == (y >= 0.5)
        conf5 = bool(dev5) and any(d5d.get(g, {}).get("separates") and out.get("j5", {}).get("diagnostic", {}).get(
            g, {}).get("separates") and mismo_lado(d5d[g]["auc"], out["j5"]["diagnostic"][g]["auc"])
            for g in ("all", "unreliable"))
        conf6 = bool(dev6) and j6s and mismo_lado(dev["j6"]["diagnostic"]["auc"], out["j6"]["diagnostic"]["auc"])
        out["confirmed"] = {"j5": conf5, "j6": conf6}
        print("Validation against development: J5 " + ("no development result" if dev5 is None else
              "nothing to confirm" if not dev5 else "CONFIRMED" if conf5 else "NOT confirmed") + "; J6 "
              + ("no development result" if dev6 is None else "nothing to confirm" if not dev6 else
                 "CONFIRMED" if conf6 else "NOT confirmed"))
    salida = ruta_resultado(a.label)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"f1": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {salida}")


# ---- J6b (23-12-2026, "G2 reopened by the user", after a user's report on Reddit: with one guitar MuScriptor's part is
# "pretty close", with several it is jumbled; written before any data of it). J6 asked the instrument MuScriptor gives a
# note and it doesn't separate Lead from Rhythm (AUC 0.734 / 0.609). J6b asks where the note is: in the stereo image and
# among the other guitar notes. Bench only: the MuScriptor caches (mix.json) and, for the stereo image, the bench's own
# audio (the .ogg MuScriptor read). Nothing is transcribed or separated again and auto_cdlc.py doesn't change.
#
# Labels: J6's (etiquetas_j6), on the songs with official Lead and Rhythm. Notes matching both or neither are left out of
# the AUC (counted), but they do count as context for the measures below (the program would see them too).
#
# Measures of each MuScriptor guitar note. A higher value always means "more like Lead"; the side is fixed here, so only
# an AUC >= 0.80 counts (never <= 0.20):
#   center   1 - S / (M + S), energy of the side (L-R)/2 and mid (L+R)/2 signals at the note's first J6B_ARM harmonics,
#            in windows of J6B_VENTANA samples from its onset for at most J6B_DURA_S (and not past its end). Harmonics that
#            another MuScriptor note (any instrument) sounding at the onset also has (within 3 %) are left out, unless none
#            is left. The idea: solos sit in the centre; rhythm guitars at one side or doubled at both. A mono song gives
#            the same value to all its notes (no information).
#   height   the note's pitch.
#   alone    minus the number of other guitar notes sounding at its onset (starting within MUSC_JUNTAS_S counts).
#   line     0 if a higher guitar note sounds at its onset; if not (it is on the top line), 1 / (1 + the mean interval in
#            semitones to the previous and next notes of the top line within J6B_LINEA_S; 12 where there is none).
#   register the mean of height, alone and line, each as its rank (0 to 1) among the song's guitar notes.
#   all      the mean of center and register, as ranks. Equal weights: nothing is fitted.
#
# Diagnostic. AUC inside each song (Lead as the positive class): the program would have to split each song by itself.
# A song is read with J6B_MIN_CANCION notes of each label; the measure's AUC is the mean over those songs, and it is read
# with J6B_CANCIONES songs or more. As data, not deciding: the pooled AUC of the ranks, and the AUC inside each song of the
# overlapping notes only (another guitar note starting within MUSC_JUNTAS_S: the ones the Combo joins into a chord).
# Criterion: the winner is the measure with the highest AUC in development, if it is >= F1_AUC (0.80); of those less than
# J6B_EMPATE below it that also pass, the first in J6B_MEDIDAS (the simplest). Validation, read only in totals, confirms
# it if that same measure is >= 0.80 there. Confirmed: propose (not build) two guitar arrangements, with a gate of their
# own on the bench's guitar score. Otherwise J6b closes without code, and G2 with it.
J6B_MEDIDAS = ("center", "height", "alone", "line", "register", "all")
J6B_ARM = 6
J6B_VENTANA = 4096
J6B_DURA_S = 0.30
J6B_LINEA_S = 2.0
J6B_MIN_CANCION = 10
J6B_CANCIONES = 4
J6B_EMPATE = 0.01


def es_guitarra_musc(n):
    return "guitar" in n[3].lower() and "bass" not in n[3].lower()


def rangos01(v):
    """Ranks of the values from 0 to 1, ties sharing their mean; 0.5 for all when there is nothing to rank."""
    v = np.asarray(v, float)
    if len(v) < 2:
        return np.full(len(v), 0.5)
    _, inv, cuenta = np.unique(v, return_inverse=True, return_counts=True)
    fin = np.cumsum(cuenta)
    return ((fin - cuenta + fin - 1) / 2.0)[inv] / (len(v) - 1)


def reparto_armonicos(una, otra, sr, notas, todas):
    """For each note (start, end, MIDI, instrument), the share of the energy at its harmonics that is in the signal una
    against una + otra (samples, channels; channels add up), read as written for J6b's 'center'. NaN where both are
    silent. todas: every MuScriptor note, whose harmonics are avoided."""
    N = J6B_VENTANA
    ventana = np.hanning(N)[:, None]
    ini = np.array([n[0] for n in todas], float)
    fin = np.array([n[1] for n in todas], float)
    hz = 440.0 * 2.0 ** ((np.array([n[2] for n in todas], float) - 69) / 12.0)
    out = []
    for t0, t1, p, _ in notas:
        f0 = 440.0 * 2.0 ** ((p - 69) / 12.0)
        arm = [f0 * k for k in range(1, J6B_ARM + 1) if f0 * k < sr / 2 - 100]
        otras = hz[(ini <= t0 + MUSC_JUNTAS_S) & (fin > t0 + 0.02) & (np.abs(hz / f0 - 1) > 0.01)]
        libres = [f for f in arm if not any(abs(f / (g * max(1, round(f / g))) - 1) < 0.03 for g in otras)] or arm
        bins = sorted({b for f in libres for b in range(int(round(f * N / sr)) - 1, int(round(f * N / sr)) + 2)
                       if 0 < b <= N // 2})
        a = max(0, int(t0 * sr))
        b = max(a + N, int(min(t1, t0 + J6B_DURA_S) * sr))
        ea = eb = 0.0
        for i in range(a, b - N + 1, N // 2):
            if i + N > len(una):
                break
            ea += float((np.abs(np.fft.rfft(una[i:i + N] * ventana, axis=0)[bins]) ** 2).sum())
            eb += float((np.abs(np.fft.rfft(otra[i:i + N] * ventana, axis=0)[bins]) ** 2).sum())
        out.append(ea / (ea + eb) if ea + eb > 1e-9 else np.nan)
    return np.array(out, float)


def sin_huecos(v, vacio=1.0):
    """The values with the silent notes (NaN), which say nothing, at the song's median."""
    v = np.array(v, float)
    hay = np.isfinite(v)
    v[~hay] = np.median(v[hay]) if hay.any() else vacio
    return np.round(v, 6)


def centro_estereo(y, sr, notas, todas):
    """J6b's 'center' of each note (start, end, MIDI, instrument) in the stereo audio y (samples, channels). todas: every
    MuScriptor note, whose harmonics are avoided."""
    if y.ndim < 2 or y.shape[1] < 2:
        return np.full(len(notas), 1.0)
    medio, lado = (y[:, :1] + y[:, 1:2]) / 2.0, (y[:, :1] - y[:, 1:2]) / 2.0
    return sin_huecos(reparto_armonicos(medio, lado, sr, notas, todas))


def medidas_j6b(guit, centro):
    """J6b's measures of a song's guitar notes (sorted by start): {measure: values}, and which notes overlap."""
    t0 = np.array([n[0] for n in guit], float)
    t1 = np.array([n[1] for n in guit], float)
    p = np.array([n[2] for n in guit], float)
    solo, arriba, junto = [], [], []
    for i in range(len(guit)):
        suenan = (t0 <= t0[i] + MUSC_JUNTAS_S) & ((t1 > t0[i] + 0.02) | (np.abs(t0 - t0[i]) <= MUSC_JUNTAS_S))
        suenan[i] = False
        solo.append(-int(suenan.sum()))
        arriba.append(not (p[suenan] > p[i]).any())
        cerca = np.abs(t0 - t0[i]) <= MUSC_JUNTAS_S
        junto.append(bool(cerca.sum() > 1))
    linea = np.zeros(len(guit))
    cima = [i for i in range(len(guit)) if arriba[i]]
    for k, i in enumerate(cima):
        saltos = []
        for j in (k - 1, k + 1):
            vale = 0 <= j < len(cima) and abs(t0[cima[j]] - t0[i]) <= J6B_LINEA_S
            saltos.append(abs(p[cima[j]] - p[i]) if vale else 12.0)
        linea[i] = 1.0 / (1.0 + sum(saltos) / 2.0)
    m = {"center": np.asarray(centro, float), "height": p, "alone": np.array(solo, float), "line": linea}
    m["register"] = np.round((rangos01(m["height"]) + rangos01(m["alone"]) + rangos01(m["line"])) / 3.0, 9)
    m["all"] = np.round((rangos01(m["center"]) + rangos01(m["register"])) / 2.0, 9)
    return m, np.array(junto, bool)


def diagnostico_j6b(canciones, medidas=J6B_MEDIDAS):
    """J6b over [(song, labels, measures, overlapping)]: per measure, the mean AUC inside each song, how many songs it is
    read on and the data variants; and the winner by the rule above."""
    res = {}
    for medida in medidas:
        dentro, solapadas, pos, neg = [], [], [], []
        for _, ets, m, junto in canciones:
            et = np.array(ets)
            v, r = m[medida], rangos01(m[medida])
            for lista, vale in ((dentro, np.ones(len(et), bool)), (solapadas, junto)):
                l, rr = v[(et == "lead") & vale], v[(et == "rhythm") & vale]
                if min(len(l), len(rr)) >= J6B_MIN_CANCION:
                    lista.append(auc_de(list(l), list(rr)))
            pos += list(r[et == "lead"])
            neg += list(r[et == "rhythm"])
        media = lambda x: round(float(np.mean(x)), 4) if len(x) >= J6B_CANCIONES else None
        a = auc_de(pos, neg) if min(len(pos), len(neg)) >= J5_MIN else None
        res[medida] = {"auc": media(dentro), "songs_read": len(dentro), "auc_overlap": media(solapadas),
                       "songs_overlap": len(solapadas), "auc_pooled": None if a is None else round(a, 4),
                       "songs_over_gate": sum(x >= F1_AUC for x in dentro)}
        res[medida]["separates"] = res[medida]["auc"] is not None and res[medida]["auc"] >= F1_AUC - 1e-9
    pasan = [k for k in medidas if res[k]["separates"]]
    mejor = max((res[k]["auc"] for k in pasan), default=None)
    return res, next((k for k in pasan if res[k]["auc"] > mejor - J6B_EMPATE), None)


def cmd_muscriptor_j6b(a):
    """J6b: does the place of a note in the stereo image, or among the other guitar notes, tell Lead from Rhythm? (rule 5,
    see above J6B_MEDIDAS)."""
    import soundfile as sf
    musc_dir = DATOS / "guitar" / f"muscriptor-{a.model}"
    refs = sorted(dir_refs().glob("*.json"))
    ver = CONJUNTO == "dev" or VER_VALIDACION
    print(f"J6b, lead or rhythm guitar by stereo image and register: MuScriptor {a.model} caches ({musc_dir}), "
          f"{len(refs)} songs in the set; MuScriptor is not run again", flush=True)
    canciones, filas, sin_cache, sin_audio, mono = [], [], 0, 0, 0
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        oficiales = guitarras_oficiales(ref)
        if "lead" not in oficiales or "rhythm" not in oficiales:
            continue
        nombre = nombre_archivo(ref["song"])
        cache, audio = musc_dir / nombre / "mix.json", dir_audio() / f"{nombre}.ogg"
        if not cache.exists() or not audio.exists():
            sin_cache += not cache.exists()
            sin_audio += cache.exists()
            print(f"  skipped {ref['song']}: no " + ("audio" if cache.exists() else "MuScriptor cache (mix.json)"), flush=True)
            continue
        notas = notas_muscriptor(None, cache, a.model)
        guit = [n for n in notas if es_guitarra_musc(n)]
        if not guit:
            print(f"  skipped {ref['song']}: MuScriptor wrote no guitar", flush=True)
            continue
        ets = etiquetas_j6(guit, notas_guitarra_oficial(leer_guitarra(oficiales["lead"], 0.0)),
                           notas_guitarra_oficial(leer_guitarra(oficiales["rhythm"], 0.0)))
        y, sr = sf.read(str(audio), dtype="float32", always_2d=True)
        es_mono = y.shape[1] < 2 or float(np.mean((y[:, 0] - y[:, 1]) ** 2)) < 1e-4 * float(np.mean(y ** 2) + 1e-12)
        mono += es_mono
        centro = np.ones(len(guit)) if es_mono else centro_estereo(y, sr, guit, notas)
        m, junto = medidas_j6b(guit, centro)
        canciones.append((ref["song"], ets, m, junto))
        et = np.array(ets)
        fila = {"song": ref["song"], **{k: ets.count(k) for k in ("lead", "rhythm", "both", "none")}, "mono": bool(es_mono)}
        for k in J6B_MEDIDAS:
            l, rr = m[k][et == "lead"], m[k][et == "rhythm"]
            fila[k] = round(auc_de(list(l), list(rr)), 4) if min(len(l), len(rr)) >= J6B_MIN_CANCION else None
        filas.append(fila)
    if not canciones:
        raise SystemExit("No song of the set has official Lead and Rhythm, a MuScriptor cache and its audio: run "
                         "preparar.bat and muscriptor.bat first.")
    r3 = lambda x: "-" if x is None else f"{x:.3f}"
    print("\n" + "-" * 100 + "\nJ6b (rule 5; written before the data, see J6B_MEDIDAS)")
    if ver:
        print(f"{'song':36} {'Lead':>5} {'Rhy.':>5} {'both':>5} {'none':>5} " + " ".join(f"{k:>8}" for k in J6B_MEDIDAS))
        for f in filas:
            print(f"{f['song'][:36]:36} {f['lead']:>5} {f['rhythm']:>5} {f['both']:>5} {f['none']:>5} "
                  + " ".join(f"{r3(f[k]):>8}" for k in J6B_MEDIDAS) + ("  mono" if f["mono"] else ""))
    tot = {k: sum(f[k] for f in filas) for k in ("lead", "rhythm", "both", "none")}
    d, ganadora = diagnostico_j6b(canciones)
    print(f"{len(canciones)} songs with official Lead and Rhythm ({mono} mono; without cache {sin_cache}, without audio "
          f"{sin_audio}); guitar notes: Lead {tot['lead']}, Rhythm {tot['rhythm']}, both {tot['both']}, neither {tot['none']}")
    print(f"  {'measure':10} {'AUC':>7} {'songs':>6} {'>=0.80':>7}   data: {'overlapping':>11} {'songs':>6} {'pooled':>7}")
    for k in J6B_MEDIDAS:
        x = d[k]
        print(f"  {k:10} {r3(x['auc']):>7} {x['songs_read']:>6} {x['songs_over_gate']:>7}         {r3(x['auc_overlap']):>11} "
              f"{x['songs_overlap']:>6} {r3(x['auc_pooled']):>7}" + ("  SEPARATES" if x["separates"] else ""))
    print(f"  Criterion: mean AUC inside each song >= {F1_AUC} (songs with {J6B_MIN_CANCION}+ notes of each label, "
          f"{J6B_CANCIONES}+ songs).")
    out = {"model": a.model, "songs_n": len(canciones), "mono": int(mono), "labels": tot, "measures": d, "winner": ganadora,
           "songs": filas}
    print("\n" + "-" * 100)
    if CONJUNTO == "dev":
        if ganadora:
            print(f"Decision (development): '{ganadora}' SEPARATES -> validation must confirm it; then propose (not build) "
                  f"two guitar arrangements, Lead and Rhythm")
        elif all(d[k]["auc"] is None for k in J6B_MEDIDAS):
            print(f"Decision (development): CAN'T BE READ, fewer than {J6B_CANCIONES} songs with enough notes of each label "
                  f"-> nothing is proposed")
        else:
            print("Decision (development): nothing separates -> J6b closes without code, and G2 with it")
    else:
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["j6b"]["winner"]
            conf = dev is not None and d[dev]["separates"]
            out["development_winner"], out["confirmed"] = dev, bool(conf)
            print("Validation against development: " + ("nothing to confirm" if dev is None else
                  f"'{dev}' " + ("CONFIRMED" if conf else "NOT confirmed -> J6b closes without code, and G2 with it")))
        except (OSError, KeyError, ValueError):
            print("Validation against development: no development result (run --set dev first)")
    salida = ruta_resultado(a.label)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"j6b": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {salida}")


# ---- K1, with K4 and K5 (23-12-2026, the committee's session "separate Lead and Rhythm", accepted by the user that day;
# G2 reopened for this only; all of it written before any data). J6 and J6b looked at notes already transcribed. K1 splits
# the AUDIO first: the song's guitar stem goes through Listra92, an open separator trained for this, and each MuScriptor
# guitar note is looked for in the two tracks. Bench only: auto_cdlc.py doesn't change and MuScriptor isn't run again.
#
# Tracks. The guitar stem is stem_guitarra's htdemucs_6s one (K1_FUENTE, fixed: the one G4 stage 1 kept for both sets;
# only what is missing in datos/stems is separated). Listra92 (Mel-Band RoFormer, on CPU) predicts Lead; Rhythm is the
# stem minus Lead. Both are kept in datos/stems (<song>_guitar-g6s_listra92-lead / -rhythm.flac) for K2.
#
# Listra92 comes from its author's page, huggingface.co/listra92/MyModels, at a fixed revision, checked by SHA-256 and
# loaded with weights_only=True; kept in datos/listra92, never in the repository or the downloads. Licence: the page says
# OpenRAIL++ but has no licence text, and a public question there about redistribution (October 2026) has no answer:
# measuring with it is fine, shipping it is not decided. Its architecture code is the audio-separator auto-cdlc installs.
# That code (0.48.0) reads mlp_expansion_factor but doesn't pass it on to the mask estimator (it stays at 4 and this
# model has 2), so modelo_listra builds that layer itself.
#
# Labels: J6's (etiquetas_j6). Measures, a higher value always meaning "more like Lead" (only >= 0.80 counts):
#   listra      K1: the energy at the note's harmonics in the Lead track against Lead + Rhythm, with J6b's harmonics,
#               windows and avoided harmonics (reparto_armonicos). A note silent in both takes the song's median.
#   center_stem K5: J6b's 'center' on the guitar stem instead of the mix. DATA ONLY: it can't decide anything.
# Gate of K1 (J6b's rules): mean AUC inside each song >= K1_AUC, over the songs with J6B_MIN_CANCION notes of each label,
# J6B_CANCIONES songs or more; in development AND in validation (totals only, rule 6).
#
# K4, the impossible hand (its own gate, K4_AUC, same numbers and the same rules with chords for notes): does a chord that
# doesn't fit one hand tell the chords that mix Lead and Rhythm notes? A chord is what the program writes as one: guitar
# notes starting within MUSC_JUNTAS_S of its first, 2+ pitches. It is read if 2+ of its notes match an official
# arrangement: MIXED if one is Lead only and another Rhythm only, not mixed otherwise (one arrangement has them all).
# Notes matching neither stay in the chord: the program sees them too. It fits if the program's own fingering
# (digitar_acorde) finds a shape in the tuning of either official arrangement; 7+ pitches never fit. The value is 1 (it
# doesn't fit) or 0. If K4 passes without K1, it is proposed only to take false chords out of the Combo.
#
# Stop rule: if K1 doesn't pass, the Lead/Rhythm line closes and no other measure is tried on these songs. A song whose
# separation fails leaves the set incomplete: then nothing is decided, it has to be run again.
K1_AUC = 0.80
K4_AUC = 0.80
K1_FUENTE = "g6s"
K1_MEDIDAS = ("listra", "center_stem")
LISTRA_REPO = "listra92/MyModels"
LISTRA_REVISION = "aae55d81e0bce315bcb17bcf46c40f23cce41f5b"
LISTRA_ARCHIVO = "misc/model_mel_band_roformer_ep_72_sdr_3.2232.ckpt"
LISTRA_SHA256 = "b3c47bca33609ca1ba0bb2d2076410bfd1eb941b051b72afc1f3e24d12b17eef"
LISTRA_BYTES = 337073664
# the author's config_mel_band_roformer_Lead_Rhythm_Guitar.yaml, what inference needs
LISTRA_MODELO = dict(dim=384, depth=4, stereo=True, num_stems=1, time_transformer_depth=1, freq_transformer_depth=1,
                     num_bands=60, dim_head=64, heads=8, attn_dropout=0.0, ff_dropout=0.0, flash_attn=True,
                     dim_freqs_in=1025, sample_rate=44100, stft_n_fft=2048, stft_hop_length=441, stft_win_length=2048,
                     stft_normalized=False, mask_estimator_depth=2)
LISTRA_MLP = 2
LISTRA_SR = 44100
LISTRA_TROZO = 132300                 # its training chunk, 3 s
LISTRA_SOLAPE = 2                     # chunks over each instant (the author's config has 1, with hard joins every 3 s)
# seconds of CPU per second of song, measured on 2 cores (only for the estimate that is shown before starting)
K1_COSTE = {"stem": 1.2, "listra": 2.6}


def preparar_listra():
    """Listra92's weights from the author's page at LISTRA_REVISION, downloaded once to datos/listra92; always checked."""
    import hashlib
    import urllib.request
    ruta = DATOS / "listra92" / Path(LISTRA_ARCHIVO).name

    def suma(p):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for trozo in iter(lambda: f.read(1 << 20), b""):
                h.update(trozo)
        return h.hexdigest()
    if ruta.exists() and suma(ruta) == LISTRA_SHA256:
        return ruta
    ruta.parent.mkdir(parents=True, exist_ok=True)
    parte = ruta.with_suffix(".part")
    print(f"  (downloading Listra92, {LISTRA_BYTES / 1e6:.0f} MB, from huggingface.co/{LISTRA_REPO})", flush=True)
    url = f"https://huggingface.co/{LISTRA_REPO}/resolve/{LISTRA_REVISION}/{LISTRA_ARCHIVO}"
    try:
        with urllib.request.urlopen(url, timeout=120) as r, open(parte, "wb") as f:
            shutil.copyfileobj(r, f, 1 << 20)
        if suma(parte) != LISTRA_SHA256:
            raise RuntimeError("Listra92: the downloaded file does not match its checksum; it was deleted")
        parte.replace(ruta)
    finally:
        parte.unlink(missing_ok=True)
    return ruta


def modelo_listra(ruta):
    """Listra92 on CPU, from its weights: audio-separator's Mel-Band RoFormer with the mask estimator at LISTRA_MLP."""
    import torch
    from audio_separator.separator.uvr_lib_v5.roformer import mel_band_roformer as mbr
    modelo = mbr.MelBandRoformer(**LISTRA_MODELO)
    entradas = tuple(2 * int(f) * modelo.audio_channels for f in modelo.num_freqs_per_band.tolist())
    modelo.mask_estimators = torch.nn.ModuleList([mbr.MaskEstimator(
        dim=LISTRA_MODELO["dim"], dim_inputs=entradas, depth=LISTRA_MODELO["mask_estimator_depth"],
        mlp_expansion_factor=LISTRA_MLP)])
    pesos = torch.load(str(ruta), map_location="cpu", weights_only=True)
    for clave in ("state_dict", "model_state_dict", "state"):
        if isinstance(pesos.get(clave), dict):
            pesos = pesos[clave]
    modelo.load_state_dict(pesos, strict=True)           # every layer, or an error: never a half-loaded model
    return modelo.float().eval()


def por_trozos(y, predecir, trozo=LISTRA_TROZO, solape=LISTRA_SOLAPE):
    """predecir (channels, trozo samples) -> the same, over the whole of y (samples, channels), in chunks that overlap
    and fade into each other."""
    paso = trozo // solape
    borde = trozo - paso
    n = len(y)
    x = np.pad(y, ((borde, borde), (0, 0)), mode="reflect") if n > 1 else np.pad(y, ((borde, borde), (0, 0)))
    falta = (-(len(x) - trozo)) % paso if len(x) > trozo else trozo - len(x)
    x = np.pad(x, ((0, falta), (0, 0))).astype(np.float32)
    peso = (np.minimum(np.arange(1, trozo + 1), np.arange(trozo, 0, -1)) / (trozo / 2)).astype(np.float32)[:, None]
    suma, pesos = np.zeros_like(x), np.zeros((len(x), 1), np.float32)
    for i in range(0, len(x) - trozo + 1, paso):
        suma[i:i + trozo] += np.asarray(predecir(x[i:i + trozo].T), np.float32).T * peso
        pesos[i:i + trozo] += peso
    return (suma / pesos)[borde:borde + n]


def rutas_listra(audio, cache):
    """(Lead track, Rhythm track) of a bench song in datos/stems."""
    base = f"{Path(audio).stem}_guitar-{K1_FUENTE}_listra92"
    return cache / f"{base}-lead.flac", cache / f"{base}-rhythm.flac"


_LISTRA = {}


def partir_listra(audio, stem, cache):
    """The Lead and Rhythm tracks of a song's guitar stem with Listra92, made once on CPU and kept for K2."""
    lead, rhythm = rutas_listra(audio, cache)
    if lead.exists() and rhythm.exists():
        return lead, rhythm
    import soundfile as sf
    import torch
    if "modelo" not in _LISTRA:
        _LISTRA["modelo"] = modelo_listra(preparar_listra())
    y, sr = sf.read(str(stem), dtype="float32", always_2d=True)
    if sr != LISTRA_SR:
        raise RuntimeError(f"the guitar stem is at {sr} Hz, not {LISTRA_SR}")
    y = np.repeat(y, 2, axis=1) if y.shape[1] == 1 else y[:, :2]

    def predecir(x):
        with torch.inference_mode():
            return _LISTRA["modelo"](torch.from_numpy(np.ascontiguousarray(x))[None]).reshape(2, -1).numpy()
    es_lead = por_trozos(y, predecir)
    if not np.isfinite(es_lead).all():
        raise RuntimeError("Listra92 gave values that are not numbers")
    resto = y - es_lead
    pico = max(1.0, float(np.abs(es_lead).max()) / 0.999, float(np.abs(resto).max()) / 0.999)   # one gain for both
    cache.mkdir(parents=True, exist_ok=True)
    for ruta, x in ((lead, es_lead), (rhythm, resto)):
        parte = ruta.with_suffix(".part")
        sf.write(str(parte), x / pico, sr, format="FLAC", subtype="PCM_24")
        parte.replace(ruta)
    return lead, rhythm


def acordes_k4(c, guit, etiquetas, afinaciones):
    """K4's chords of a song [(mixed, doesn't fit one hand)], and how many chords can't be read. afinaciones: the open
    strings (sounding MIDI) of each official arrangement."""
    orden = sorted(range(len(guit)), key=lambda i: guit[i][:3])
    grupos = []
    for i in orden:
        if grupos and guit[i][0] - guit[grupos[-1][0]][0] <= MUSC_JUNTAS_S:
            grupos[-1].append(i)
        else:
            grupos.append([i])
    cabe = {}
    out, sin_leer = [], 0
    for g in grupos:
        alturas = tuple(sorted({int(guit[i][2]) for i in g}))
        if len(alturas) < 2:
            continue
        ets = [etiquetas[i] for i in g]
        if len(ets) - ets.count("none") < 2:
            sin_leer += 1
            continue
        if alturas not in cabe:
            cabe[alturas] = len(alturas) <= 6 and any(c.digitar_acorde(alturas, ab) is not None for ab in afinaciones)
        out.append(("lead" in ets and "rhythm" in ets, not cabe[alturas]))
    return out, sin_leer


def diagnostico_k4(canciones):
    """K4 over [(song, [(mixed, doesn't fit)])]: the mean AUC inside each song and its counts."""
    dentro, tot = [], {"mixed": 0, "mixed_no_fit": 0, "not_mixed": 0, "not_mixed_no_fit": 0}
    for _, acordes in canciones:
        pos, neg = [float(x) for m, x in acordes if m], [float(x) for m, x in acordes if not m]
        for k, v in (("mixed", pos), ("not_mixed", neg)):
            tot[k] += len(v)
            tot[f"{k}_no_fit"] += int(sum(v))
        if min(len(pos), len(neg)) >= J6B_MIN_CANCION:
            dentro.append(auc_de(pos, neg))
    a = round(float(np.mean(dentro)), 4) if len(dentro) >= J6B_CANCIONES else None
    return {**tot, "auc": a, "songs_read": len(dentro), "songs_over_gate": sum(x >= K4_AUC for x in dentro),
            "separates": a is not None and a >= K4_AUC - 1e-9}


def canciones_k1(modelo):
    """The set's songs with official Lead and Rhythm [(song, official paths, MuScriptor cache, audio)], and how many of
    them lack the cache or the audio."""
    out, faltan = [], 0
    for r in sorted(dir_refs().glob("*.json")):
        ref = json.loads(r.read_text(encoding="utf-8"))
        oficiales = guitarras_oficiales(ref)
        if "lead" not in oficiales or "rhythm" not in oficiales:
            continue
        nombre = nombre_archivo(ref["song"])
        cache = DATOS / "guitar" / f"muscriptor-{modelo}" / nombre / "mix.json"
        audio = dir_audio() / f"{nombre}.ogg"
        if cache.exists() and audio.exists():
            out.append((ref["song"], oficiales, cache, audio))
        else:
            faltan += 1
            print(f"  skipped {ref['song']}: no " + ("audio" if cache.exists() else "MuScriptor cache (mix.json)"), flush=True)
    return out, faltan


def plan_k1(canciones):
    """What K1 still has to separate, and about how long: said before starting."""
    import soundfile as sf
    cache = DATOS / "stems"
    dura = lambda au: sf.info(str(au)).duration
    sin_stem = [au for *_, au in canciones if not (cache / f"{au.stem}_guitar-{K1_FUENTE}.flac").exists()
                and not all(x.exists() for x in rutas_listra(au, cache))]
    sin_partir = [au for *_, au in canciones if not all(x.exists() for x in rutas_listra(au, cache))]
    minutos = lambda xs, k: sum(map(dura, xs)) * K1_COSTE[k] / 60
    a, b = minutos(sin_stem, "stem"), minutos(sin_partir, "listra")
    print(f"Before starting: {len(canciones)} songs with official Lead and Rhythm.\n"
          f"  Guitar stems missing in datos/stems (htdemucs_6s): {len(sin_stem)}, about {a:.0f} min\n"
          f"  Lead / Rhythm still to split (Listra92): {len(sin_partir)}, about {b:.0f} min"
          + (f", after downloading {LISTRA_BYTES / 1e6:.0f} MB once" if sin_partir and not (
              DATOS / "listra92" / Path(LISTRA_ARCHIVO).name).exists() else "")
          + f"\n  In all about {a + b:.0f} min (estimated from a 2-core computer; every song is kept, so it can be stopped "
          f"and run again)", flush=True)
    return {"songs": len(canciones), "stems": len(sin_stem), "splits": len(sin_partir), "minutes": round(a + b, 1)}


def cmd_muscriptor_k1(a):
    """K1: does an open Lead / Rhythm separator (Listra92) on the guitar stem tell MuScriptor's Lead notes from its Rhythm
    ones? With K4 (impossible hand) and K5 (stereo of the stem, data only). See above K1_AUC."""
    import soundfile as sf
    c = auto_cdlc()
    cache = DATOS / "stems"
    ver = CONJUNTO == "dev" or VER_VALIDACION
    print(f"K1, lead or rhythm guitar with Listra92 on the {K1_FUENTE} guitar stem ({'development' if CONJUNTO == 'dev' else 'validation'}): "
          f"MuScriptor {a.model} caches; MuScriptor is not run again", flush=True)
    lista, sin_cache = canciones_k1(a.model)
    if not lista:
        raise SystemExit("No song of the set has official Lead and Rhythm, a MuScriptor cache and its audio: run "
                         "preparar.bat and muscriptor.bat first.")
    plan_k1(lista)
    if getattr(a, "plan", False):
        return
    if not all(x.exists() for *_, au in lista for x in rutas_listra(au, cache)):
        try:
            _LISTRA["modelo"] = modelo_listra(preparar_listra())       # before hours of separation, not after
        except Exception as ex:
            raise SystemExit(f"Listra92 can't be used: {type(ex).__name__}: {str(ex)[:600]}\nNothing was measured.")
    canciones, k4, filas, fallos, mudas = [], [], [], 0, 0
    for cancion, oficiales, cache_musc, audio in lista:
        t0 = time.time()
        notas = notas_muscriptor(None, cache_musc, a.model)
        guit = [n for n in notas if es_guitarra_musc(n)]
        if not guit:
            print(f"  skipped {cancion}: MuScriptor wrote no guitar", flush=True)
            continue
        try:
            stem = stem_guitarra(c, audio, cache, K1_FUENTE)
            t1 = time.time()
            lead, rhythm = partir_listra(audio, stem, cache)
            (yl, sr), (yr, _) = (sf.read(str(x), dtype="float32", always_2d=True) for x in (lead, rhythm))
            ys, srs = sf.read(str(stem), dtype="float32", always_2d=True)
        except Exception as ex:
            fallos += 1
            print(f"  {cancion}: FAILED: {type(ex).__name__}: {ex}", flush=True)
            continue
        print(f"  {cancion}: stem {t1 - t0:.0f} s, split {time.time() - t1:.0f} s", flush=True)
        g = {k: leer_guitarra(oficiales[k], 0.0) for k in ("lead", "rhythm")}
        ets = etiquetas_j6(guit, notas_guitarra_oficial(g["lead"]), notas_guitarra_oficial(g["rhythm"]))
        parte = reparto_armonicos(yl, yr, sr, guit, notas)
        mudas += int((~np.isfinite(parte)).sum())
        m = {"listra": sin_huecos(parte, 0.5), "center_stem": centro_estereo(ys, srs, guit, notas)}
        _, junto = medidas_j6b(guit, m["center_stem"])
        canciones.append((cancion, ets, m, junto))
        abiertas = [[b + o + int(round(x["cents"] / 100.0)) for b, o in zip(GUITARRA_ESTANDAR, x["afinacion"])]
                    for x in g.values()]
        acordes, sin_leer = acordes_k4(c, guit, ets, abiertas)
        k4.append((cancion, acordes))
        et = np.array(ets)
        fila = {"song": cancion, **{k: ets.count(k) for k in ("lead", "rhythm", "both", "none")},
                "lead_track_share": round(float((yl ** 2).sum() / max(float((yl ** 2).sum() + (yr ** 2).sum()), 1e-12)), 3),
                "chords_mixed": sum(x for x, _ in acordes), "chords_not_mixed": sum(not x for x, _ in acordes),
                "chords_unread": sin_leer}
        for k in K1_MEDIDAS:
            l, rr = m[k][et == "lead"], m[k][et == "rhythm"]
            fila[k] = round(auc_de(list(l), list(rr)), 4) if min(len(l), len(rr)) >= J6B_MIN_CANCION else None
        filas.append(fila)
    if not canciones:
        raise SystemExit("No song could be measured (see the messages above).")
    r3 = lambda x: "-" if x is None else f"{x:.3f}"
    print("\n" + "-" * 100 + "\nK1, K4 and K5 (rule 5; written before the data, see K1_AUC)")
    if ver:
        print(f"{'song':36} {'Lead':>5} {'Rhy.':>5} {'both':>5} {'none':>5} {'listra':>7} {'center_s':>8} {'Lead track':>10} "
              f"{'mixed':>6} {'not m.':>6}")
        for f in filas:
            print(f"{f['song'][:36]:36} {f['lead']:>5} {f['rhythm']:>5} {f['both']:>5} {f['none']:>5} {r3(f['listra']):>7} "
                  f"{r3(f['center_stem']):>8} {f['lead_track_share']:>10.0%} {f['chords_mixed']:>6} {f['chords_not_mixed']:>6}")
    tot = {k: sum(f[k] for f in filas) for k in ("lead", "rhythm", "both", "none")}
    d, _ = diagnostico_j6b(canciones, K1_MEDIDAS)
    d["center_stem"].pop("separates")                                  # K5 is data
    d["listra"]["separates"] = d["listra"]["auc"] is not None and d["listra"]["auc"] >= K1_AUC - 1e-9
    d4 = diagnostico_k4(k4)
    print(f"{len(canciones)} songs measured ({sin_cache} without cache or audio, {fallos} failed); guitar notes: Lead "
          f"{tot['lead']}, Rhythm {tot['rhythm']}, both {tot['both']}, neither {tot['none']}; silent in both tracks {mudas}")
    print(f"  {'measure':16} {'AUC':>7} {'songs':>6} {'>=0.80':>7}   data: {'overlapping':>11} {'songs':>6} {'pooled':>7}")
    for k, nombre in (("listra", "K1 listra"), ("center_stem", "K5 center (data)")):
        x = d[k]
        print(f"  {nombre:16} {r3(x['auc']):>7} {x['songs_read']:>6} {x['songs_over_gate']:>7}         "
              f"{r3(x['auc_overlap']):>11} {x['songs_overlap']:>6} {r3(x['auc_pooled']):>7}"
              + ("  SEPARATES" if x.get("separates") else ""))
    print(f"  {'K4 no hand':16} {r3(d4['auc']):>7} {d4['songs_read']:>6} {d4['songs_over_gate']:>7}         chords that don't "
          f"fit one hand: mixed {d4['mixed_no_fit']} of {d4['mixed']}, not mixed {d4['not_mixed_no_fit']} of {d4['not_mixed']}"
          + ("  SEPARATES" if d4["separates"] else ""))
    print(f"  Gates: mean AUC inside each song >= {K1_AUC:.2f} (K1) and >= {K4_AUC:.2f} (K4), over the songs with "
          f"{J6B_MIN_CANCION}+ of each label ({J6B_CANCIONES}+ songs), in development and in validation.")
    out = {"model": a.model, "stem": K1_FUENTE, "listra": {"revision": LISTRA_REVISION, "sha256": LISTRA_SHA256},
           "songs_n": len(canciones), "failed": fallos, "without_cache": sin_cache, "labels": tot, "silent": mudas,
           "measures": d, "k4": d4, "songs": filas}
    lee = lambda x: "incomplete" if fallos else "unread" if x["auc"] is None else "separates" if x["separates"] else "no"
    out["k1_result"], out["k4_result"] = lee(d["listra"]), lee(d4)
    print("\n" + "-" * 100)
    no_leida = {"incomplete": f"NOT DECIDED, {fallos} songs failed: run it again",
                "unread": f"CAN'T BE READ, fewer than {J6B_CANCIONES} songs with enough of each label -> nothing is proposed"}
    if CONJUNTO == "dev":
        print("Decision (development):")
        print("  K1: " + no_leida.get(out["k1_result"], "SEPARATES -> validation must confirm it; then propose (not build) K2, "
              "MuScriptor on each track" if out["k1_result"] == "separates" else
              "does not separate -> the Lead/Rhythm line closes; no other measure is tried on these songs (stop rule)"))
        print("  K4: " + no_leida.get(out["k4_result"], "SEPARATES -> validation must confirm it; then propose (not build) it"
              + ("" if out["k1_result"] == "separates" else ", only to take false chords out of the Combo")
              if out["k4_result"] == "separates" else "does not separate -> K4 closes"))
    else:
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["k1"]
        except (OSError, KeyError, ValueError):
            dev = {}
            print("Validation against development: no development result (run --set dev first)")
        out["confirmed"] = {}
        for k, cierre in (("k1", "the Lead/Rhythm line closes (stop rule)"), ("k4", "K4 closes")) if dev else ():
            antes, ahora = dev.get(f"{k}_result"), out[f"{k}_result"]
            conf = antes == "separates" and ahora == "separates"
            out["confirmed"][k] = conf
            print(f"  {k.upper()}, validation against development: "
                  + ("nothing to confirm" if antes != "separates" else "CONFIRMED" if conf
                     else no_leida.get(ahora, f"NOT confirmed -> {cierre}")))
    salida = ruta_resultado(a.label)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"k1": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {salida}")


# ---- L4 (26-12-2026, "Roadmap L4"; written before any data of it). Bench only: auto_cdlc.py doesn't change. Does either of
# two signals of the guitar stem tell MuScriptor's right guitar notes from its wrong ones? MuScriptor small's notes are the
# cached ones on the whole mix (mix.json) and the stem is the cached g6s (htdemucs_6s); only missing stems are separated.
#
# Right note: some official guitar arrangement of the song (lead, rhythm or combo) has a note with the same sounding pitch
# whose onset is within 50 ms (TOL_NOTA). Any other guitar note of MuScriptor is wrong, also where the official charts are
# silent (they may leave out guitars that do sound: that can only hide a separation, never make one up).
#
# Signals, both over BP_VENTANA (-50 to +100 ms around the onset), both read "higher = right" (an AUC under 0.5 counts as it
# is, it is not turned round):
#   bp      Basic Pitch's highest note activation at the note's pitch on the g6s stem (the bench's Basic Pitch, as B5). Kept in
#           datos/guitar/basicpitch-g6s/<song>.npz.
#   energy  the stem's RMS there, in dB, minus the song's loud part: the 95th percentile of the RMS of windows of the same
#           length every 50 ms. (Inside one song that reference only shifts every value: it matters for the pooled figure.)
#
# Criterion (rule 5): AUC of right against wrong notes inside each song, averaged over the songs with L4_MIN_CANCION or more
# right notes and as many wrong ones; with fewer than L4_CANCIONES such songs it can't be read. A signal separates with a mean
# of L4_AUC or more in development, and is confirmed with the same in validation (totals only, rule 6). Each signal has its
# own gate; they are not combined, and no other window, percentile, stem or model is tried.
# Stop rule: what doesn't pass closes. What passes is only written down as a proposal: no rule is built.
L4_AUC = 0.80
L4_MIN_CANCION = 10
L4_CANCIONES = 4
L4_FUENTE = "g6s"
L4_SENALES = {"bp": "Basic Pitch at the pitch", "energy": "energy at the onset"}
L4_PERCENTIL = 95
L4_PASO_S = 0.05


def bp_guitarra(stem, cache):
    """Basic Pitch's note activations (frames x 88 from A0) on a guitar stem and the time of each frame, kept in cache."""
    if cache.exists():
        z = np.load(cache)
        if str(z["stem"]) == Path(stem).name:
            return {"note": z["note"].astype(np.float32), "times": z["times"]}
    inf, nc, modelo = basic_pitch()
    with contextlib.redirect_stdout(io.StringIO()):
        out = inf.run_inference(str(stem), inf.Model(str(modelo)))
    times = nc.model_frames_to_time(out["note"].shape[0]).astype(np.float32)
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, note=out["note"].astype(np.float16), times=times, stem=np.array(Path(stem).name))
    return {"note": out["note"], "times": times}


def energia_l4(y, sr, tiempos):
    """The stem's RMS from -50 to +100 ms of each time, in dB from the song's loud part (see L4)."""
    y = np.asarray(y, np.float64)
    suma = np.concatenate([[0.0], np.cumsum((y ** 2).mean(axis=1) if y.ndim > 1 else y ** 2)])
    n = len(suma) - 1

    def db(ts):
        a = np.clip(((ts + BP_VENTANA[0]) * sr).astype(int), 0, n)
        z = np.clip(((ts + BP_VENTANA[1]) * sr).astype(int), 0, n)
        return 10 * np.log10(np.maximum(suma[z] - suma[a], 0) / np.maximum(z - a, 1) + 1e-12)
    fuerte = np.percentile(db(np.arange(0, max(n / sr, L4_PASO_S), L4_PASO_S)), L4_PERCENTIL)
    return db(np.asarray(tiempos, float)) - fuerte


def diagnostico_l4(canciones):
    """L4 over [(song, right (bool array), {signal: values})]: per signal, the mean AUC inside each song."""
    res = {}
    for s in L4_SENALES:
        dentro, pos, neg = [], [], []
        for _, bien, m in canciones:
            p, q = list(m[s][bien]), list(m[s][~bien])
            pos, neg = pos + p, neg + q
            if min(len(p), len(q)) >= L4_MIN_CANCION:
                dentro.append(auc_de(p, q))
        media = float(np.mean(dentro)) if len(dentro) >= L4_CANCIONES else None
        junto = auc_de(pos, neg)
        res[s] = {"auc": None if media is None else round(media, 4), "songs_read": len(dentro),
                  "songs_over_gate": sum(x >= L4_AUC for x in dentro),
                  "auc_pooled": None if junto is None else round(junto, 4),
                  "result": "unread" if media is None else "separates" if media >= L4_AUC - 1e-9 else "no"}
    return res


def cmd_muscriptor_l4(a):
    """L4: does Basic Pitch's activation, or the energy, of the guitar stem tell MuScriptor's right guitar notes from its
    wrong ones? See above L4_AUC."""
    import soundfile as sf
    c = auto_cdlc()
    ver = CONJUNTO == "dev" or VER_VALIDACION
    print(f"L4, right or wrong guitar notes of MuScriptor {a.model}, by Basic Pitch and by energy on the {L4_FUENTE} guitar stem "
          f"({'development' if CONJUNTO == 'dev' else 'validation'}); MuScriptor is not run again", flush=True)
    canciones, filas, fallos, faltan = [], [], 0, 0
    for r in sorted(dir_refs().glob("*.json")):
        ref = json.loads(r.read_text(encoding="utf-8"))
        oficiales = guitarras_oficiales(ref)
        if not oficiales:
            continue
        cancion, nombre = ref["song"], nombre_archivo(ref["song"])
        cache = DATOS / "guitar" / f"muscriptor-{a.model}" / nombre / "mix.json"
        audio = dir_audio() / f"{nombre}.ogg"
        if not (cache.exists() and audio.exists()):
            faltan += 1
            print(f"  skipped {cancion}: no " + ("audio" if cache.exists() else "MuScriptor cache (mix.json)"), flush=True)
            continue
        t0 = time.time()
        try:
            guit = [n for n in notas_muscriptor(None, cache, a.model) if es_guitarra_musc(n)]
            if not guit:
                print(f"  skipped {cancion}: MuScriptor wrote no guitar", flush=True)
                continue
            official = sorted(x for g in oficiales.values() for x in notas_guitarra_oficial(leer_guitarra(g, 0.0)))
            stem = stem_guitarra(c, audio, DATOS / "stems", L4_FUENTE)
            bp = bp_guitarra(stem, DATOS / "guitar" / f"basicpitch-{L4_FUENTE}" / f"{nombre}.npz")
            y, sr = sf.read(str(stem), dtype="float32", always_2d=True)
            m = {"bp": np.array([activacion(bp, n[0], n[2]) for n in guit]),
                 "energy": energia_l4(y, sr, [n[0] for n in guit])}
        except Exception as ex:
            fallos += 1
            print(f"  {cancion}: FAILED: {type(ex).__name__}: {ex}", flush=True)
            continue
        bien = np.array([e != "none" for e in etiquetas_j6(guit, official, [])])
        canciones.append((cancion, bien, m))
        fila = {"song": cancion, "right": int(bien.sum()), "wrong": int((~bien).sum())}
        for s in L4_SENALES:
            p, q = list(m[s][bien]), list(m[s][~bien])
            fila[s] = round(auc_de(p, q), 4) if min(len(p), len(q)) >= L4_MIN_CANCION else None
        filas.append(fila)
        print(f"  {cancion}: {time.time() - t0:.0f} s", flush=True)
    if not canciones:
        raise SystemExit("No song could be measured: run preparar.bat and muscriptor.bat first (see the messages above).")
    r3 = lambda x: "-" if x is None else f"{x:.3f}"
    print("\n" + "-" * 100 + "\nL4 (rule 5; written before the data, see L4_AUC)")
    if ver:
        print(f"{'song':40} {'right':>6} {'wrong':>6} {'bp':>7} {'energy':>7}")
        for f in filas:
            print(f"{f['song'][:40]:40} {f['right']:>6} {f['wrong']:>6} {r3(f['bp']):>7} {r3(f['energy']):>7}")
    d = diagnostico_l4(canciones)
    right, wrong = sum(f["right"] for f in filas), sum(f["wrong"] for f in filas)
    print(f"{len(canciones)} songs measured ({faltan} without cache or audio, {fallos} failed); guitar notes: right {right}, "
          f"wrong {wrong}")
    print(f"  {'signal':26} {'AUC':>7} {'songs':>6} {'>=0.80':>7}   data: {'pooled':>7}")
    for s, nombre in L4_SENALES.items():
        x = d[s]
        print(f"  {nombre:26} {r3(x['auc']):>7} {x['songs_read']:>6} {x['songs_over_gate']:>7}         {r3(x['auc_pooled']):>7}"
              + ("  SEPARATES" if x["result"] == "separates" else ""))
    print(f"  Gate: mean AUC inside each song >= {L4_AUC:.2f}, over the songs with {L4_MIN_CANCION}+ right and wrong notes "
          f"({L4_CANCIONES}+ songs), in development and in validation.")
    if fallos:                                                         # a song missing by a failure decides nothing
        for x in d.values():
            x["result"] = "incomplete"
    out = {"model": a.model, "stem": L4_FUENTE, "songs_n": len(canciones), "failed": fallos, "without_cache": faltan,
           "right": right, "wrong": wrong, "signals": d, "songs": filas}
    no_leida = {"incomplete": f"NOT DECIDED, {fallos} songs failed: run it again",
                "unread": f"CAN'T BE READ, fewer than {L4_CANCIONES} songs with enough notes of each kind -> closes"}
    print("\n" + "-" * 100)
    if CONJUNTO == "dev":
        print("Decision (development):")
        for s, nombre in L4_SENALES.items():
            print(f"  {nombre}: " + no_leida.get(d[s]["result"], "SEPARATES -> validation must confirm it; then it is only "
                  "proposed, no rule is built" if d[s]["result"] == "separates" else "does not separate -> closes"))
    else:
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["l4"]["signals"]
        except (OSError, KeyError, ValueError):
            dev = {}
            print("Validation against development: no development result (run --set dev first)")
        out["confirmed"] = {}
        for s, nombre in L4_SENALES.items() if dev else ():
            antes, ahora = dev[s]["result"], d[s]["result"]
            out["confirmed"][s] = antes == ahora == "separates"
            print(f"  {nombre}, validation against development: "
                  + ("nothing to confirm" if antes != "separates" else "CONFIRMED -> proposed, no rule is built"
                     if out["confirmed"][s] else no_leida.get(ahora, "NOT confirmed -> closes")))
    salida = ruta_resultado(a.label)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"l4": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {salida}")


# ---- J5b (22-12-2026, "Roadmap J5b", after F1: J5 separates and is confirmed in validation; written before any data of
# it). The vote "MuScriptor's bass as a third opinion", bench only: the MuScriptor caches the bench already has
# (datos/guitar/muscriptor-<model>/<song>/mix.json) and the bass run 0.9.3-b2 (analisis.json, muertas.json). No audio is
# processed and auto_cdlc.py doesn't change.
#
# How the notes are rewritten. For each song and variant, a copy of the song's folder (its small files; no audio, no
# stems) gets another "tab" in analisis.json and goes through the program's own regenerar without building, so the XML,
# its levels (DD) and Alt. Bass come out as the program writes them. The notes are fingered again with the program's
# digitar, in the mode the run used, on the song's own tuning (the tuning is NOT chosen again: the pYIN pitches that
# choose it aren't kept in the run); a pitch that doesn't fit that tuning moves an octave (ajustar_a_rango), as in the
# program. The volume regenerar measures on the .ogg is left out (it doesn't reach the XML), so no audio is opened. A
# note that goes leaves a hole: the note before it keeps its end. Techniques stay only on notes that keep their pitch,
# string and fret, and so does the note after them.
# Reference ("ours"): the same rewriting with the notes untouched, on the same songs. As a check, the run's own XML is
# scored too: both must be the same, or it is said.
#
# MuScriptor's bass: only real bass instruments, by exact name (BAJOS_MUSC: acoustic_bass, electric_bass and contrabass,
# the double bass; F1's "bass" in the name also took bassoon). On our grid as in J5: each onset to the nearest sixteenth.
# The whole song is used, never cut to the official stretch (the program doesn't know it; medir cuts when scoring).
# "Agreement", as in J5: a MuScriptor bass note on the grid within 50 ms of ours with the same sounding pitch (our cents
# counted). "Unreliable pitch": the candidates of muertas.json that kept their slot (vivo), by their slot.
#
# Variants, from simplest to least simple:
#   V1  our notes of unreliable pitch without agreement are dropped.
#   V2  our notes of unreliable pitch without agreement take MuScriptor's pitch if it has a bass note within 50 ms (the
#       nearest in time, then the lowest); with none, they are dropped.
#   V3  as V2, on all our notes.
#   V4  MuScriptor's bass instead of ours: on our grid, one note at a time (of those starting within MUSC_JUNTAS_S the
#       lowest; two in one sixteenth, the longest, as cuantizar does; each ends where the next starts at the latest).
#       Notes outside our grid (which ends with our last bar) are lost, and counted.
#   A variant that would leave a song with fewer than J5B_MIN_NOTAS notes leaves it as ours (MuScriptor wrote no bass
#   there), and it is counted. A song without the cache, or not in the run, is left out of everything, ours included.
#
# Gate (the committee's, 21-12-2026) on the bass score of 'evaluate' (medir), mean over the songs, against ours:
#   development: +1.0 point or more; validation: not lower.
# Winner: chosen in development only, among the variants that pass there: the highest score; of those less than 0.5
# points below it, the simplest. Validation then confirms that winner or not (rule 6): if it falls there nothing goes in,
# and no other variant is picked by looking at validation. The other variants' validation totals are data.
# Shown too, not deciding: notes F, onsets F, string/fret and repeat; song by song in development only.
# A winner that is confirmed -> propose (not build) how it would go into the program. No winner -> J5 closes with the
# data; next, F2/F3.
# Since J5c the filter (BAJOS_MUSC) and V4's line are the program's own (bajo_de_muscriptor and bajo_en_slots in
# auto_cdlc.py), so V4 measures what bass_notes = muscriptor writes.
J5B_VARIANTES = ("V1", "V2", "V3", "V4")
J5B_NOMBRES = {"ours": "our bass, rewritten the same way", "V1": "unreliable without agreement: dropped",
               "V2": "unreliable: MuScriptor's pitch or dropped", "V3": "all: MuScriptor's pitch or dropped",
               "V4": "MuScriptor's bass instead of ours"}
J5B_PUERTA = {"dev": 1.0, "validation": 0.0}
J5B_EMPATE = 0.5
J5B_MIN_NOTAS = 8
J5B_COLUMNAS = ("score", "notes_f", "onsets_f", "string_fret", "repeated_recall")


def variante_j5b(v, tab, fiables_no, musc, tiempos, cents):
    """[start slot, end slot, MIDI] of our tab under V1, V2 or V3 (any other v: untouched), and what changed. fiables_no:
    slots of our notes of unreliable pitch; musc: MuScriptor's bass on our grid ({'t', 'midi'}); tiempos: the song time
    of each of our notes."""
    cuenta = {"dropped": 0, "repitched": 0}
    nuestras = [{"t": t, "midi": n[2]} for t, n in zip(tiempos, tab)]
    acuerdo = acuerdo_j5(nuestras, musc, cents)
    q = []
    for n, e, ok in zip(tab, nuestras, acuerdo):
        s0, s1, p = int(n[0]), int(n[1]), int(n[2])
        if v in ("V1", "V2", "V3") and not ok and (v == "V3" or s0 in fiables_no):
            cerca = [] if v == "V1" else [m for m in musc if abs(m["t"] - e["t"]) <= TOL_NOTA + 1e-9]
            if not cerca:
                cuenta["dropped"] += 1
                continue
            m = min(cerca, key=lambda x: (round(abs(x["t"] - e["t"]), 3), x["midi"]))
            p = int(np.floor(m["midi"] - cents / 100.0 + 0.5))
            cuenta["repitched"] += 1
        q.append([s0, s1, p])
    return q, cuenta


def reescribir_bajo(c, carpeta, destino, q, cuerdas=None):
    """A copy of a processed song's folder (destino, without its audio) with these bass notes ([start slot, end slot,
    MIDI]), fingered and written by the program (see above). cuerdas: other open strings (B2). Returns (its bass XML, notes moved an octave, whether the
    tab is the one the song had)."""
    carpeta, destino = Path(carpeta), Path(destino)
    destino.mkdir(parents=True)
    for f in carpeta.iterdir():
        if f.is_file() and f.suffix.lower() in (".rs2dlc", ".json", ".xml", ".png", ".jpg", ".jpeg") \
                and "_nobass" not in f.name and "_guitar_" not in f.name:
            shutil.copy(f, destino / f.name)
    proyecto, xml, diag = carpeta_cancion(destino)
    for f in (f"{proyecto.stem}.ogg", f"{proyecto.stem}_preview.ogg"):
        (destino / f).touch()                    # the project's checks only ask whether they are there
    an = json.loads((destino / "analisis.json").read_text(encoding="utf-8"))
    if cuerdas is not None:
        an["cuerdas"] = list(cuerdas)
    qa, movidas = c.ajustar_a_rango(q, an["cuerdas"])
    modo = (diag.get("afinacion") or {}).get("digitacion") or "classic"
    tab = [[int(x) for x in n] for n in c.digitar(qa, list(reversed(an["cuerdas"])), modo)[0]]
    antes = [[int(x) for x in n] for n in an["tab"]]
    sigue = {n[0]: n[2:] for n in antes}
    igual = {n[0]: sigue.get(n[0]) == n[2:] for n in tab}
    limpias = {str(n[0]) for i, n in enumerate(tab)
               if igual[n[0]] and (i + 1 == len(tab) or igual[tab[i + 1][0]])}
    an["tab"] = tab
    for k in ("tecnicas", "micro"):
        if an.get(k):
            an[k] = {s: x for s, x in an[k].items() if s in limpias}
    (destino / "analisis.json").write_text(json.dumps(an, ensure_ascii=False), encoding="utf-8")
    volumen, c.volumen_rocksmith = c.volumen_rocksmith, lambda ruta: 0.0
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            _, error, _ = c.regenerar(destino, compilar=False, correcciones={}, cents=float(an.get("cents") or 0))
    finally:
        c.volumen_rocksmith = volumen
    if error:
        raise RuntimeError(error)
    return xml, movidas, tab == antes


def medir_xml_bajo(ref, xml, pad, diag):
    """medir's columns of a bass XML against its reference, as evaluate scores it."""
    notas, compases, _ = leer_xml(xml, pad)
    offsets, cents = afinacion_xml(xml)
    return medir(ref, notas, compases[1:], diag, cents_de_referencia(ref), cents, offsets)


def elegir_j5b(totales):
    """(variants that pass the development gate, winner or None) from {variant: total}, ours included."""
    d = {v: totales[v]["score"] - totales["ours"]["score"] for v in J5B_VARIANTES}
    pasan = [v for v in J5B_VARIANTES if d[v] >= J5B_PUERTA["dev"] - 1e-9]
    if not pasan:
        return [], None
    mejor = max(d[v] for v in pasan)
    return pasan, next(v for v in pasan if d[v] == mejor or mejor - d[v] < J5B_EMPATE - 1e-9)


def cmd_muscriptor_j5b(a):
    """J5b: the vote "MuScriptor's bass as a third opinion", V1 to V4, from the caches (see above J5B_VARIANTES)."""
    import tempfile
    c = auto_cdlc()
    run = Path(a.run) if Path(a.run).is_dir() else DATOS / "outputs" / a.run
    if not run.is_dir():
        raise SystemExit(f"No bench run {a.run} (datos/outputs/<run>): it gives our bass notes and grid.")
    musc_dir = DATOS / "guitar" / f"muscriptor-{a.model}"
    refs = sorted(dir_refs().glob("*.json"))
    ver = CONJUNTO == "dev" or VER_VALIDACION
    print(f"J5b (MuScriptor's bass as a third opinion): MuScriptor {a.model} caches ({musc_dir}), bass run {run}, "
          f"{len(refs)} songs in the set; caches only (no audio is opened)", flush=True)
    todas = ("ours",) + J5B_VARIANTES
    filas = {v: [] for v in ("run",) + todas}
    cuentas = {v: {"notes": 0, "dropped": 0, "repitched": 0, "octave_moved": 0, "outside_grid": 0, "as_ours": 0}
               for v in todas}
    fuera = {"no MuScriptor cache": 0, "not in the run": 0, "no official bass notes": 0, "error": 0}
    instrumentos, errores, distintas, sin_muertas, no_fiables = {}, [], 0, 0, 0
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        cache = musc_dir / nombre_archivo(ref["song"]) / "mix.json"
        carpeta = buscar_carpeta(ref, run)
        motivo = ("no MuScriptor cache" if not cache.exists() else
                  "not in the run" if carpeta is None or not (carpeta / "analisis.json").exists() else
                  "no official bass notes" if not ref.get("notes") else None)
        if motivo:
            fuera[motivo] += 1
            print(f"  skipped {ref['song']}: {motivo}", flush=True)
            continue
        try:
            _, xml, diag = carpeta_cancion(carpeta)
            pad = silencio_inicial(carpeta, diag)
            an = json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
            cents = float(an.get("cents") or 0)
            rejilla = np.array(an["completo"], float) - pad
            notas_m = notas_muscriptor(None, cache, a.model)
            bajo = c.bajo_de_muscriptor(notas_m)
            musc = [{"t": a_semicorchea(n[0], list(rejilla)), "midi": int(n[2])} for n in bajo]
            tiempos = [c.tiempo_de_slot(rejilla, n[0]) for n in an["tab"]]
            hay_muertas = (carpeta / "muertas.json").exists()
            cands = (json.loads((carpeta / "muertas.json").read_text(encoding="utf-8")).get("candidatas") or []
                     if hay_muertas else [])
            fiables_no = {int(x["slot"]) for x in cands if x.get("slot") is not None and x.get("vivo", True)}
            medidas, cts = {"run": medir_xml_bajo(ref, xml, pad, diag)}, {}
            nuestro = [[int(n[0]), int(n[1]), int(n[2])] for n in an["tab"]]
            with tempfile.TemporaryDirectory(prefix="auto-cdlc-j5b-", ignore_cleanup_errors=True) as tmp:
                for v in todas:
                    if v == "V4":
                        q, n_fuera = c.bajo_en_slots(bajo, rejilla, cents)
                        ct = {"outside_grid": n_fuera}
                    else:
                        q, ct = variante_j5b(v, an["tab"], fiables_no, musc, tiempos, cents)
                    if v != "ours" and len(q) < J5B_MIN_NOTAS:
                        q, ct = nuestro, {"as_ours": 1}
                    x, movidas, misma = reescribir_bajo(c, carpeta, Path(tmp) / v / carpeta.name, q)
                    if v == "ours":
                        igual = misma
                    medidas[v] = medir_xml_bajo(ref, x, pad, diag)
                    cts[v] = {**ct, "notes": len(q), "octave_moved": movidas}
        except Exception as ex:                   # the song is left out of every line, ours included
            fuera["error"] += 1
            errores.append(f"{type(ex).__name__}: {ex}"[:200])
            print(f"  skipped {ref['song']}: {errores[-1]}", flush=True)
            continue
        distintas += not igual or medidas["ours"]["score"] != medidas["run"]["score"]
        sin_muertas += not hay_muertas
        no_fiables += sum(1 for n in an["tab"] if int(n[0]) in fiables_no)
        for n in notas_m:
            if "bass" in str(n[3]).lower():
                instrumentos[n[3]] = instrumentos.get(n[3], 0) + 1
        for v, m in medidas.items():
            filas[v].append({"song": ref["song"], **{k: m[k] for k in J5B_COLUMNAS}, "bars_f": m["bars_f"],
                             "ref_notes": m["ref_notes"], "est_notes": m["est_notes"], **cts.get(v, {})})
        for v in todas:
            for k, n in cts[v].items():
                cuentas[v][k] += n
    n = len(filas["ours"])
    print("Left out: " + (", ".join(f"{k} {x}" for k, x in fuera.items() if x) or "none")
          + (f" ({' | '.join(sorted(set(errores)))})" if errores and ver else ""))
    if not n:
        raise SystemExit("No song has both a MuScriptor cache and the bass run: run 'muscriptor' (muscriptor.bat) first.")

    def total(fs):
        t = {"songs": len(fs)}
        for k in J5B_COLUMNAS:
            xs = [f[k] for f in fs if f[k] is not None]
            t[k] = round(float(np.mean(xs)), 4) if xs else None
        return t
    tot = {v: total(fs) for v, fs in filas.items()}
    usados = {k: x for k, x in instrumentos.items() if c.bajo_de_muscriptor([(0, 0, 0, k)])}
    otros = {k: x for k, x in instrumentos.items() if k not in usados}
    lista = lambda d: ", ".join(f"{k} {x}" for k, x in sorted(d.items())) or "none"
    print(f"MuScriptor bass instruments: {lista(usados)} (left out by the filter: {lista(otros)})")
    print(f"Our notes: {cuentas['ours']['notes']}, of unreliable pitch {no_fiables}"
          + (f"; {sin_muertas} songs without muertas.json (V1 and V2 can't change them)" if sin_muertas else ""))
    print(f"Check: the run as it came out {tot['run']['score']:.2f}, ours rewritten {tot['ours']['score']:.2f}"
          + ("; the same tab and score in every song" if not distintas else
             f"; {distintas} songs don't come out the same (the variants are compared with ours rewritten)"))
    if ver:
        print("\nBass score by song (change against ours)")
        print(f"{'song':44} {'ours':>6} " + " ".join(f"{v:>14}" for v in J5B_VARIANTES)
              + "   notes F: ours " + " ".join(f"{v:>5}" for v in J5B_VARIANTES))
        for i, f in enumerate(filas["ours"]):
            print(f"{f['song'][:44]:44} {f['score']:6.1f} "
                  + " ".join(f"{filas[v][i]['score']:6.1f} ({filas[v][i]['score'] - f['score']:+5.1f})"
                             for v in J5B_VARIANTES)
                  + f"            {f['notes_f']:.3f} " + " ".join(f"{filas[v][i]['notes_f']:.3f}" for v in J5B_VARIANTES))
    r3 = lambda x: "    -" if x is None else f"{x:.3f}"
    print(f"\nTotals, mean of {n} songs\n{'variant':47} {'score':>6} {'change':>7} {'notes':>6} {'onset':>6} {'str/fr':>6} "
          f"{'repeat':>6} {'up/down':>8}  notes written, dropped, pitch taken, octave moved")
    for v in todas:
        t, ct = tot[v], cuentas[v]
        dif = [x["score"] - y["score"] for x, y in zip(filas[v], filas["ours"])]
        t["change"] = round(t["score"] - tot["ours"]["score"], 4)
        t["up"], t["down"] = sum(x > 1e-9 for x in dif), sum(x < -1e-9 for x in dif)
        t.update(ct)
        print(f"{(v + '  ' + J5B_NOMBRES[v])[:47]:47} {t['score']:6.2f} {t['change']:+7.2f} {r3(t['notes_f']):>6} "
              f"{r3(t['onsets_f']):>6} {r3(t['string_fret']):>6} {r3(t['repeated_recall']):>6} "
              f"{str(t['up']) + '/' + str(t['down']):>8}  {ct['notes']}, {ct['dropped']}, {ct['repitched']}, "
              f"{ct['octave_moved']}"
              + (f"; {ct['outside_grid']} outside our grid" if ct["outside_grid"] else "")
              + (f"; {ct['as_ours']} songs left as ours" if ct["as_ours"] else ""))
    out = {"run": run.name, "model": a.model, "left_out": fuera, "instruments": instrumentos, "not_the_same": distintas,
           "unreliable": no_fiables, "totals": tot, "per_song": filas}
    print("\n" + "-" * 100)
    if CONJUNTO == "dev":
        pasan, gana = elegir_j5b(tot)
        out["passes"], out["winner"] = pasan, gana
        print(f"Gate, development: +{J5B_PUERTA['dev']:.1f} score points. Pass: {', '.join(pasan) or 'none'}")
        print("WINNER (development): " + (f"{gana}, {J5B_NOMBRES[gana]} ({tot[gana]['change']:+.2f}; the highest score, "
              f"or the simplest less than {J5B_EMPATE} below it). Validation has to confirm it" if gana else
              "none -> J5 closes with this data; next, F2/F3"))
    else:
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["j5b"]
        except Exception:
            dev = None
        if dev is None or (dev.get("run"), dev.get("model")) != (run.name, a.model):
            print("No development result of J5b for this run and model yet: run it with --set dev first. Nothing decided.")
        elif not dev.get("winner"):
            print("Development has no winner: nothing to confirm -> J5 closes with this data; next, F2/F3")
        else:
            gana = dev["winner"]
            bien = tot[gana]["score"] - tot["ours"]["score"] >= J5B_PUERTA["validation"] - 1e-9
            out["winner"], out["confirmed"] = gana, bien
            print(f"Gate, validation: not lower than ours. Development's winner {gana}: {tot[gana]['change']:+.2f} -> "
                  + ("CONFIRMED: propose (not build) how it goes into the program" if bien else
                     "NOT confirmed: nothing goes in, J5 closes with this data; next, F2/F3"))
    salida = ruta_resultado(a.label)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"j5b": out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {salida}")


# ---- M0 to M5 (27-12-2026, "Roadmap de guitarra"; all of this written before any data of these lines). The guitar the
# program writes from MuScriptor small's cached notes, on the grid and tuning of the bench run 0.9.3-b2. One variant and one
# value for each line, no other threshold is tried. Development decides, validation confirms, in totals only (rule 6).
#
# An official note is any note of any official guitar arrangement of the song (lead, rhythm, combo), at its hardest level.
# Two notes match with the same sounding pitch and onsets within TOL_NOTA (50 ms).
#
# M0, measure (it changes no score):
#   position   of the official notes our guitar has (the same time and pitch in two arrangements count once, as the first one
#              writes it), the share that ours has on the same string and fret
#   lost       of MuScriptor's guitar notes that match an official one, the share missing from what is written: 1 - matching
#              notes written / matching notes heard
#   long notes a note is long with a sustain over 0. Precision: of our long notes, those that match a long official one (a
#              wrong note counts against it). Coverage: of the long official notes, those that match a long one of ours.
#              As data, the same precision over our long notes that match some official note only.
#   It must give, in development, the figures of the loose analysis of 27-12-2026 within M0_MARGEN; if not, why, first.
M0_PARTIDA = {"position": 0.63, "lost": 0.13}
M0_MARGEN = 0.01
# M1, chords by what was heard. elegir_formas adds to the cost of each shape its disagreement with the notes MuScriptor
# heard in that run of chords, times MUSC_PESO_OIDO (1.0): (heard notes the shape lacks + notes it adds that were not heard) /
# heard notes, counted strum by strum over the run. The run's own notes, fingered (digitar_acorde, the pitches most of its
# strums have), are one more candidate. madmom's guitar doesn't change.
#   Passes, development: position 72 % or more; score down 0.5 at most; ch_f (gate songs) down 0.01 at most; anchor jumps of 5
#   frets or more per minute up 10 % at most; no impossible barre. Validation: position up 5 points or more, the same limits.
# Measured on 27-12-2026: position 63.2 -> 61.7 % in development. DOES NOT PASS, closed (code: branch m1-m3-guitarra).
M1_PUERTA = {"position": 0.72, "position_val": 0.05, "score_baja": 0.5, "ch_f_baja": 0.01, "saltos": 0.10}
# M2, long notes. Diagnostic first: MuScriptor's length of each guitar note that matches an official one, in beats of our grid
# at its onset; the class is whether the official note nearest in time is long. AUC inside each song, mean over the songs with
# M2_MIN or more of each class; with fewer than M2_CANCIONES songs it can't be read. Under M2_AUC in either set: it stops, and
# nothing is built. If it separates, a note of M2_PULSOS beats or more is written with its sustain, cut before the next stroke
# of its string, and it passes with M2_PUERTA (M0's strict precision and coverage) in both sets and the same notes.
# Measured on 27-12-2026: AUC 0.630 and 0.618 in validation. Does not separate: closed.
M2_AUC = 0.80
M2_MIN = 10
M2_CANCIONES = 5
M2_PULSOS = 1.0
M2_PUERTA = {"precision": 0.60, "coverage": 0.40}
# M3, lowered 6th string. When M3_NOTAS or more of MuScriptor's guitar notes, and M3_PARTE or more of them, are 1 or 2
# semitones under the open 6th string, that string alone goes down 2 semitones in the guitar (the bass keeps its tuning).
#   Right tuning: the six offsets of the chord reference (REF_ACORDES). Passes: at least one tuning put right in development,
#   none spoiled in either set, and the score lower in neither.
# Measured on 27-12-2026: development puts 1 right and spoils none; validation puts 1 right and spoils 1. NOT CONFIRMED
# (code: branch m1-m3-guitarra).
M3_NOTAS = 5
M3_PARTE = 0.01
# M4, helping MuScriptor (small, 0.4.0; new caches; heavy, development only tonight). Two variants, with --instruments:
#   A  the mix; every guitar, electric bass, drums and voice
#   B  the kept guitar stem (g6s); every guitar
# Pilot on six fixed songs against the guitar as it is now, both written by the same program: only the variant with the higher
# mean score goes on (a tie: A), and only if it wins M4_PILOTO points or more; then the other 14 songs.
#   Passes, on the 20: score up 3 or more and ch_f (gate songs) down 0.01 at most. As data, in A, the bass score of
#   MuScriptor's bass (J5b's V4) before and after. If it passes it is NOT turned on: validation is for another night.
# Measured on 27 and 28-12-2026, pilot: now 58.45, A 57.63 (-0.82), B 49.35 (-9.10). DOES NOT WIN, closed; the other 14
# songs weren't run (code: branch m4-instrumentos).
M4_GUITARRAS = ("acoustic_guitar", "clean_electric_guitar", "distorted_electric_guitar")
M4_VARIANTES = {"A": ("mix", M4_GUITARRAS + ("electric_bass", "drums", "voice")), "B": ("g6s", M4_GUITARRAS)}
M4_CANCIONES = ("Foo Fighters - Everlong", "Muse - Knights of Cydonia", "Nirvana - Heart Shaped Box",
                "The Rolling Stones - Paint It, Black", "Bob Dylan - Knockin' on Heaven's Door",
                "Joe Satriani - Satch Boogie")
M4_PILOTO = 1.0
M4_PUERTA = {"score": 3.0, "ch_f_baja": 0.01}
# M5, palm mute, diagnostic only: nothing is built. On the g6s guitar stem, at MuScriptor's onset of each guitar note that
# matches an official one; muted or not as the official note nearest in time. Both signals read "higher = muted":
#   decay       level (RMS, dB) of 0-50 ms from the onset minus that of 50-150 ms
#   brightness  minus the spectral centroid (Hz) of the first 100 ms
#   Each on its own: AUC inside each song, mean over the songs with M5_MIN or more notes of each class (M5_CANCIONES songs or
#   more, or it can't be read). It separates with M5_AUC or more in development and in validation.
# Measured on 27-12-2026: brightness 0.779 and 0.852 in validation, decay 0.476 and 0.540. NOT CONFIRMED: closed.
M5_AUC = 0.80
M5_MIN = 20
M5_CANCIONES = 5
# ---- N1 to N4 (28-12-2026; all of this written before any data of these lines). Same guitar, notes, matching and rules as M0.
# N1, why the position differs (measure only). Of the official notes our guitar has (M0's "found"), those that ours has on
# another string or fret, each one in the first cause that holds:
#   tuning       our guitar's tuning isn't the official one (the six offsets of the chord reference, as in M3)
#   arrangement  ours is where another official arrangement of the song writes it (M0 reads only the first one: a fault of the
#                measure, not of the guitar)
#   chord        ours is part of a chord (two or more of our notes at the same time)
#   single       the rest
#   The four add up to every note in another place. For each: its share, how many official ones are on a higher or lower fret,
#   and its ceiling, what the position would gain with all of them right (its notes / found).
#   CLEAR when the same cause is the largest in both sets and its ceiling is N1_TECHO or more in each.
# Measured on 28-12-2026: chord, 53.0 % of them and a ceiling of 19.5 points in development, 46.7 % and 29.0 in validation. CLEAR.
N1_CAUSAS = ("tuning", "arrangement", "chord", "single")
N1_TECHO = {"dev": 0.09, "validation": 0.05}
# N2, a better place on the neck: only with a clear cause in N1, and only for chord or single: one change, its hypothesis and
#   its value written before measuring. Gate: M1_PUERTA. Passing or not it goes to a branch, off. With tuning nothing is built
#   (M3 is closed); with arrangement only the measure gets a second figure next to M0's.
# Measured on 28-12-2026 (branch n2-cejilla-electrica: an electric guitar's major and minor chords take no open shape):
#   position 63.2 -> 70.1 % in development, jumps 3.44 -> 4.14 a minute (20 % more). DOES NOT PASS, closed.
# N3, where the notes heard get lost (measure only). Each guitar note MuScriptor heard is right (it matches an official one) or
# false. A right one is lost if nothing written matches its official note; a false one is removed if nothing written has its
# pitch within TOL_NOTA. Each, in the step of the program that takes it away:
#   grouping  it is written at its event's time, now too far from the official note
#   doubles   a stroke of two notes left as one (dobles_a_nota)
#   joined    a short chord joined to its neighbour (unir_s): its strum sounds another chord than with that switch off, and
#             with it off the note is written
#   no shape  a chord nothing is written for
#   shape     the chord heard changed for a shape that lacks the note
#   octave    a single note moved by octaves into the guitar's range
#   other     the rest (outside the song's bars, and so on)
#   A step is a CANDIDATE if it takes away more right notes than false ones in both sets. Nothing is built.
# Measured on 28-12-2026: no candidate. Two thirds are lost in the shapes, which take away more false notes than right ones.
N3_PASOS = ("grouping", "doubles", "joined", "no shape", "shape", "octave", "other")
# N4, could palm mute (M5) be measured again? A count only, no signal is read: official songs with guitar on this computer in
# neither set, and those with M5_MIN or more notes of each class. With N4_CANCIONES or more, the plan of a new measure is
# written (not run); with fewer, M5 stays closed.
# Counted on 28-12-2026: none left outside both sets. M5 stays closed.
N4_CANCIONES = 20
# N5, why the guitar's tuning isn't the official one (28-12-2026; measure only, nothing is built; written before the data). Ours
# is the bass's (afinacion_guitarra), and the bass only goes under E standard when a lower note repeats (elegir_afinacion).
# The songs are N1's: the six offsets of our guitar aren't those of the chord reference. Tunings are compared as they sound
# (offset + cents / 100, rounded). Each song, in the first cause that holds:
#   cents        the same open strings once the cents are counted: only written in another way
#   guitar own   our bass has the official bass tuning; the official guitar has another one
#   unplayed     our bass's lowest string is too high, and the official bass hardly goes under it (fewer notes than the
#                program asks for: the greater of 4 and 1 % of them): the bass can't tell
#   missed       the same, but the official bass does go under it: we didn't hear or didn't use those notes
#   too low      our bass's lowest string is too low
#   upper        the lowest string is right, another one isn't
# As data: the notes of N1's tuning cause in each, and in how many songs MuScriptor's guitar goes under our 6th string with
# M3's rule (M3_NOTAS and M3_PARTE, any distance).
# Ceiling: the same guitar written with the official guitar's offsets (an oracle: not something the program can do).
#   WORTH WORKING ON if that raises the position N5_TECHO or more in validation. Development has two such songs, so on its own
#   it can't be read; a cause is CLEAR with half or more of the songs of both sets together. Whatever comes out, a fix needs its
#   own line and gate, and M3 stays closed.
# Measured on 28-12-2026: 2 songs of 20 and 14 of 46; in all 16 the bass's tuning is wrong too. "missed" is CLEAR (8 of 16).
#   Ceiling: position 63.2 -> 66.4 % in development, 37.9 -> 49.9 % in validation. WORTH WORKING ON.
N5_CAUSAS = ("cents", "guitar own", "unplayed", "missed", "too low", "upper")
N5_TECHO = 0.05


# ---- P1 to P4, the bass's tuning (28-12-2026; all of this written before processing any of the new songs). N5 says that the
# guitar's tuning is wrong because the bass's is, and development has two such songs: too few to decide on.
# P1, new songs: the 49 of the game's rs1compatibilitydisc_p.psarc (the only ones taken as official), in a bench of their own,
# datos/rs1 (AUTO_CDLC_BANCO there, 'prepare --psarc ... --all --set dev'). Split at random with P1_SEMILLA, apart those whose
# bass is in E standard and those that aren't: P1_DECIDIR of each to decide, the rest to confirm. With the bench's own: the 20
# development songs decide, the validation ones confirm (in totals only).
P1_SEMILLA = 20261228
P1_DECIDIR = {"standard": 20, "other": 5}
# P2, the program as it is (new songs: run 'p2' of datos/rs1; the old ones: 0.9.3-b2, the choice of tuning hasn't changed since).
#   A tuning is wrong when the four strings, as they sound, aren't the official ones. How: too high (unplayed, missed), too low or
#   upper, as in N5. With fewer than P2_MINIMO wrong songs to decide on, it STOPS there.
P2_MINIMO = 4
# P3, where the right tuning gets lost (deciding songs only, from diagnostico.json). Songs whose saved choice isn't the tuning
# written are left out. Each wrong one, in the first that holds:
#   not listed  the official tuning isn't in AFINACIONES: it can never be chosen
#   lost        it competed and another one won
#   few         notes were heard from the official lowest string up to under ours (pYIN or the final ones), but it didn't compete
#   not heard   none was
#   other       the rest
#   A cause is CLEAR with half or more of the wrong songs.
P3_CAUSAS = ("not listed", "lost", "few", "not heard", "other")
# P4, one change for the clear cause of P3, its hypothesis and value written before measuring it. Passes:
#   deciding:   puts right 2 tunings or more, spoils none, mean bass score down 0.5 at most
#   confirming (only if deciding passes): puts right 3 or more, spoils 1 at most, the same limit for the score
#   Passing or not it goes to a branch, off: it changes what is seen in the game.
P4_PUERTA = {"decide": {"right": 2, "spoiled": 0}, "confirm": {"right": 3, "spoiled": 1}, "score_baja": 0.5}


# ---- B2, G1 and G2 (28-12-2026, "Roadmap: consolidar el bajo y volver a la guitarra"; all of this written before any data of
# these lines). From the caches, on the bench run 0.9.3-b2. One change and one value for each line, no other is tried.
# Development decides, validation confirms, in totals only, and it is measured only if development passes. The bass's tuning
# mistakes of these songs were already known (N5 and P2), so the confirmation of B2 and G1 is less clean than it should be.
#
# B2, MuScriptor's bass chooses its tuning too. Today, with MuScriptor's bass (J5b's V4), the notes are MuScriptor's and the
#   tuning is the one our own detector chose from pYIN's notes. Hypothesis: the same rule (elegir_afinacion, untouched: its lowest
#   repeated note, its list, its costs) is right more often reading MuScriptor's notes, those V4 writes. Nothing else changes: the
#   cents are ours, and a song where MuScriptor writes fewer than J5B_MIN_NOTAS bass notes keeps its tuning.
#   Compared with V4 as it is, not with our bass. A tuning is wrong as in P2: its four strings, as they sound, aren't the official
#   ones. Put right: wrong now and right with the change. Spoiled: the other way round.
#   Passes: B2_PUERTA's tunings put right (at least) and spoiled (at most), and the mean bass score not lower.
# Measured on 28-12-2026: development puts 1 right (Everlong) and spoils none, score 78.22 -> 78.36. DOES NOT PASS, closed;
#   validation wasn't measured.
B2_PUERTA = {"dev": {"right": 2, "spoiled": 0}, "validation": {"right": 3, "spoiled": 1}}
# G1, the good tuning in the guitar: only if B2 is confirmed. The MuScriptor guitar copies B2's bass tuning instead of today's
#   (afinacion_guitarra, untouched). Nothing else changes.
#   Passes: position (M0) not lower in development and G1_POSICION or more higher in validation; mean guitar score not lower in
#   either.
# Not measured: B2 didn't pass.
G1_POSICION = 0.05
# G2, a simple guitar: only MuScriptor's chords on the strong beats, no single notes. On today's tuning (not G1's). Exactly:
#   chord        MuScriptor's guitar notes starting within MUSC_JUNTAS_S are one stroke, as in the program. A stroke is a chord with
#                two or more pitches, except two that aren't an octave, a fifth or a fourth (the program writes those as one note).
#   strong beat  the program's tiempos_fuertes on our bars: the first beat of each bar and, in bars of an even number of 4 or more
#                beats, the middle one.
#   on it        the nearest sixteenth of our grid to the stroke is that beat. With two strokes on one beat, the nearest one.
#   The rest of the guitar notes are left out before writing. The program writes what is left as always: same shapes, hand shapes
#   and anchors; each stroke at its own time, ringing as today (its length, or until the next one, at most MUSC_SUENA_S).
#   Right notes are M0's: of the notes written, those that match an official one (written_right / written).
#   Passes, development: G2_PUERTA's precision or more; ch_f (gate songs of today's guitar) down ch_f_baja at most; anchor jumps of 5
#   frets or more per minute not higher. Validation: precision up precision_val or more and the same limit for ch_f.
#   As data: official notes that are no longer played (M0's found, before and after), and the guitar score (single notes count in
#   it, so it has to go down: it decides nothing).
# Measured on 28-12-2026: right 47.4 -> 46.9 % in development, ch_f 0.5485 -> 0.5061, jumps 3.44 -> 1.01 a minute. DOES NOT
#   PASS, closed; validation wasn't measured (code for the program, off: branch g2-guitarra-sencilla).
G2_PUERTA = {"precision": 0.60, "precision_val": 0.10, "ch_f_baja": 0.02}
# Intervals: 95 %, bootstrap over the songs (B2_VUELTAS times, B2_SEMILLA). They decide nothing.
B2_VUELTAS = 2000
B2_SEMILLA = 20261228


# ---- D1, another ear for the guitar (29-12-2026; all of this written before any data of it). Dettato 2.0.1 (KobiMusic, 2026; code
# and weights Apache-2.0) in its own environment (notas_dettato.py), on CPU, against MuScriptor small, the cached one. A pilot on
# M4's six development songs, with two variants:
#   A  the mix, as Dettato is meant to be used; its guitar is the notes of its guitar tracks
#   B  the kept guitar stem (g6s); its guitar is every note, whatever track it is in
# The drum model isn't run (it changes nothing of the rest). No threshold of Dettato is touched, and its times aren't corrected.
# Two questions, each with its own gate, and nothing else is tried:
#   alone   the program writes Dettato's guitar as it writes MuScriptor's. The variant with the higher mean guitar score (a tie: A)
#           passes with score D1_PUERTA's points or more over MuScriptor's guitar and ch_f (gate songs of today's guitar) down
#           ch_f_baja at most: M4's gate for the whole set, not its softer pilot one, because changing the ear has to win clearly.
#   double  does Dettato tell MuScriptor's right guitar notes from its wrong ones? A note is agreed when Dettato has the same pitch
#           within TOL_NOTA, in any track (in A too: naming the instrument is Dettato's weakest step). Right is as in M0. AUC inside
#           each song of right against wrong, agreed = 1, averaged over the songs with min or more of each (L4's measure and gate,
#           with songs or more). The variant with the higher AUC (a tie: A) passes with auc or more.
# If one passes, the other 14 development songs are run with that variant only, with the same gates; nothing is turned on. If neither
# does, Dettato closes for the guitar. As data, they decide nothing: the notes as heard (right of the heard, official ones heard, F),
# what is left of MuScriptor's guitar keeping only the agreed notes, and each ear's delay against the official chart.
# Measured on 29-12-2026: score 58.45 now, 39.96 A, 53.30 B; ch_f 0.6623, 0.4773, 0.5557; double check, AUC 0.676 A, 0.679 B, no song
#   at the gate. NEITHER PASSES: Dettato is closed for the guitar, and the other 14 songs aren't run.
DETTATO_VERSION = "2.0.1"
D1_VARIANTES = {"A": "mix", "B": "g6s"}
D1_CANCIONES = ("Foo Fighters - Everlong", "Muse - Knights of Cydonia", "Nirvana - Heart Shaped Box",
                "The Rolling Stones - Paint It, Black", "Bob Dylan - Knockin' on Heaven's Door",
                "Joe Satriani - Satch Boogie")
D1_PUERTA = {"score": 3.0, "ch_f_baja": 0.01, "auc": 0.80, "min": 10, "songs": 4}


# ---- R1, Riley's guitar transcriber (1-1-2027; all of this written before any data of it). The guitar model of
# hf_midi_transcription (Xavier Riley, MIT), its default one (guitar-gaps.pth), in its own environment (notas_riley.py), on CPU,
# against MuScriptor small, the cached one. The same pilot as D1: its six songs, its two questions and its gates (D1_PUERTA), word
# for word, with one variant:
#   R  the kept guitar stem (g6s), every note is guitar: the model is made for a guitar on its own, so the mix isn't tried
# No threshold of it is touched, its other guitar models aren't tried and its times aren't corrected. If one question passes, the
# other 14 development songs, with the same gates; nothing is turned on. If neither does, Riley closes for the guitar.
# Measured on 1-1-2027: score 58.45 now, 37.77 R; ch_f 0.6623, 0.3258; double check, AUC 0.650, no song at the gate. NEITHER PASSES:
#   Riley is closed for the guitar, and the other 14 songs aren't run.
RILEY_SHA256 = "65483e7c0e340a90415b15b520687587698c8c728f5fa470a205f13ee45c6513"
R1_VARIANTES = {"R": "g6s"}


# ---- S1, a sure guitar: only MuScriptor's guitar notes that Riley hears too (1-1-2027; written before any data of these songs). The
# idea comes from R1's six songs (right 49.8 -> 74.1 % of the notes as heard, losing 52.6 % of the right ones), so they are left out:
# development is the other 14. Exactly:
#   agreed  Riley (R1's model, on the kept g6s stem) has the same pitch within TOL_NOTA: D1's agreement. The other guitar notes are
#           left out before writing, and the program writes what is left as always, as in G2.
#   Passes, development: G2's gate for a simpler guitar, as it was: G2_PUERTA's precision or more (right of the notes written), ch_f
#   (gate songs of today's guitar) down ch_f_baja at most, and anchor jumps per minute not higher. Validation, only if development
#   passes: precision up precision_val or more and the same limit for ch_f. Nothing is turned on.
#   As data, they decide nothing: official notes no longer played, the guitar score, and the official notes left in a gap (no guitar
#   note of ours within S1_HUECO_S seconds), before and after.
# No other way of joining the two ears, no other tolerance and no other gate is tried. If it doesn't pass, Riley is closed here too.
# Measured on 1-1-2027: right 48.4 -> 65.5 %, ch_f 0.5048 -> 0.2438, jumps 3.92 -> 1.57 a minute, official notes in a gap 1.3 -> 28.7 %.
#   DOES NOT PASS (the chords), closed; validation wasn't measured.
S1_HUECO_S = 2.0


# ---- Q15, FiloBass as a second opinion on our bass (1-1-2027, committee of that day; written before any data of it). The bass model of
# hf_midi_transcription (Xavier Riley, MIT; filobass_20000_iterations.pth, trained on double bass), R1's network and environment (notas_riley.py),
# on CPU, with no threshold touched and its times as they come. On D1's six songs:
#   heard    the kept bass stem of the bench run (stem_bajo), every note of it.
#   ours     the notes of the run's bass as written, in the stretch the reference covers; right if pares_medir pairs them (Q31's label).
#   agreed   FiloBass has a note within TOL_NOTA of ours with the same sounding pitch, our cents counted (acuerdo_j5).
#   gate     AUC inside each song of right against wrong, agreed = 1, averaged over the songs with D1_PUERTA's min or more of each (its songs or more):
#            its auc or more. One variant; if it passes it is only proposed, and if not, FiloBass is closed.
#   As data, they decide nothing: what the agreed notes are, the right ones without agreement, and FiloBass's own notes against the official ones.
# Measured on 1-1-2027: AUC 0.789, three songs of six at the gate. Doesn't pass; closed.
FILOBASS_SHA256 = "cbc792a1b6b6002a73ee0a433c0fe5e097ee728034fe2ea70b24bd06b5026e84"


# ---- Q1, the bass with two ears (1-1-2027, committee of that day; all of this written before any data of it). MuScriptor's bass (J5b's
# V4) goes quiet where it doesn't hear the bass; ours writes something there. From the caches, on the bench run 0.9.3-b2. Exactly:
#   gap       an official bass note with no written note of V4 (its XML as the program writes it) starting within S1_HUECO_S seconds
#             of it: S1's gap, on the bass.
#   judge     the share of official notes in a gap, all the songs together. Under Q1_JUEZ in development the bench can't judge: the line
#             is NO JUDGE, the rest is printed as data, nothing passes and validation isn't measured.
#   V5        V4's line (bajo_en_slots) and, in each stretch of Q1_CALLA_S seconds or more in which no note of it sounds (from the end of
#             one to the start of the next; also from the start of the grid to its first note, and from the end of its last one to the
#             end of the grid), our notes that start inside, cut where MuScriptor comes back. Nothing else of ours goes in.
#             A song where MuScriptor writes fewer than J5B_MIN_NOTAS notes is left as ours in both, as in J5b.
#   right     matched one to one with an official note as medir does it: within TOL_NOTA and the same sounding pitch, among the written
#             notes of the stretch the reference covers (a second more at each end).
#   recovered an official note that was in a gap and is now matched by a right note. Only having some note near doesn't count (as data).
# Gate, development: Q1_PUERTA's recovered or more of the official notes in gaps, right or more of the filling notes (those of the
#   stretch the reference covers; the others are counted apart), and the mean bass score down score_baja at most against V4.
#   Validation, only if development passes, once and in totals: the same gate, word for word.
# No other length of silence and no other way of joining the two is tried. If it passes it is built off, on the branch q1-dos-oidos;
# bass_notes = auto goes on meaning our notes.
# Measured on 1-1-2027: development, 4.3 % in a gap, recovered 52.6 %, filling notes right 58.7 %, score +0.89: passes. Validation, 1.4 %,
#   56.4 %, 29.7 % and -0.02: NOT CONFIRMED (the filling notes), closed; nothing was built.
Q1_JUEZ = 0.01
Q1_CALLA_S = 4.0
Q1_PUERTA = {"recovered": 0.50, "right": 0.50, "score_baja": 0.3}


# ---- Q9, today's pick index (1-1-2027, committee of that day; written before any data of it). One value a song, the indice_pua kept
# in its analisis.json (today: 7 dB or more is a pick, PUA_UMBRAL_DB), against bassPick of the official bass arrangement
# (extracted/<key>/bass_RS2.xml). The songs are P1's groups (canciones_p): "decide" decides, "confirm" confirms, in totals only.
#   count  first of all, how many songs of each class there are in the two groups. With fewer than Q9_MIN of a class in either of them it
#          CAN'T BE DECIDED, and nothing else is looked at. A song with no index (fewer than 20 notes long enough) or no official XML is
#          left out, and counted.
#   gate   AUC (auc_de) of the picked songs over the others: Q9_AUC or more in both groups. "confirm" is measured once, only if "decide"
#          passes.
#   data   how many songs today's threshold gets right, and how many saying always fingers does. The program isn't changed.
# Measured on 1-1-2027: 23 and 22 songs to decide, AUC 0.435. DOES NOT PASS; "confirm" wasn't measured.
Q9_MIN = 8
Q9_AUC = 0.80


# ---- Q31 to Q34, learning from the official arrangements (1-1-2027, committee of that day; each line's text written before any data of
# it). Common to all four. Only the 45 songs of "decide" (canciones_p) are learned from, in Q31_PARTES parts grouped by artist (the
# part of the song's name before " - ", as normal() writes it; GroupKFold, shuffled with Q31_SEMILLA): every figure of a "decide" song
# comes from what was learned without its part. "confirm" is opened at the end of each line, once, only if "decide" passes, in totals: what
# is learned from the whole of "decide", and for a song whose artist is in "decide" too, learned again without that artist. So no figure
# comes from a song by an artist seen while learning. Nothing by song goes into the repository. auto_cdlc.py isn't touched.
Q31_SEMILLA = 20270101
Q31_PARTES = 5
# Q31, which of our notes are right. Each written bass note of the bench runs, in the stretch the reference covers:
#   label     right if pares_medir pairs it: an official note within TOL_NOTA with the same sounding pitch, one to one, as medir does.
#   measures  (fifteen, Q31_MEDIDAS; times in beats are our sixteenths / 4, and capped at 8 beats; semitones capped at 24)
#     pitch_ok      muertas.json: the larger of pyin_ok and crepe_ok; 1 for the notes it doesn't list (both trust them)
#     length        log2 of the beats it lasts as written          since, until  log2 of the beats from the onset before and to the next
#     rest          beats of silence before it                      decay         duraciones.json: how much of it goes by before it is 20 dB
#                                                                                 down (n20), 0 to 1; 1 if it never is
#     jump_in, jump_out  semitones from the note before and to the next
#     same_near     share of our other notes within 4 beats with its pitch
#     metric        0 on the beat, 1 on the eighth, 2 on the other sixteenths     bar_start  1 on the first sixteenth of a bar
#     rise          subida_db of the kept bass stem under 400 Hz (B15's rise_db)  drums_rise the same of the drums under 150 Hz (stem_resto)
#     level         the bass's loudest in its first 0.1 s, in dB from the 95th percentile of that figure over the song's notes
#     pitch         its MIDI pitch
#   models    two, standardized: logistic regression (C = 1) and boosted trees (depth 2, 50 of them, sklearn's defaults otherwise). The one
#             with the higher AUC over all the notes of the cross-validation; with less than Q31_EMPATE between them, the logistic.
#   use       the notes with a probability under a threshold go, and the rest is written with reescribir_bajo. The threshold is the one of
#             Q31_UMBRALES (0: none goes) with the best mean notes F. For each part of "decide" it is chosen on the other parts' notes;
#             for "confirm", on all of them. A song that would be left with fewer than J5B_MIN_NOTAS notes stays as it is.
#   gate      AUC Q31_PUERTA's or more, and the mean bass score up score or more in "decide" and not lower in "confirm".
# Measured on 1-1-2027: passes. "decide", AUC 0.849 (trees) and score +2.76 [1.85, 3.58]; "confirm", +2.80 [2.04, 3.47].
Q31_MEDIDAS = ("pitch_ok", "length", "since", "until", "rest", "decay", "jump_in", "jump_out", "same_near", "metric", "bar_start", "rise",
               "drums_rise", "level", "pitch")
Q31_UMBRALES = [round(0.05 * k, 2) for k in range(15)]
Q31_EMPATE = 0.01
Q31_PUERTA = {"auc": 0.80, "score": 1.0}

# Q32, the string and the fret of the bass (the guitar, another day). The same fingering (digitar_mano, untouched) with other costs.
#   learning   the official bass lines (one note per onset, the lowest of a double stop; dead notes, and notes out of the 20 frets, left out), fingered
#              again on their own tuning with today's costs and with Q32_N combinations drawn at random (Q32_SEMILLA) from Q32_RANGOS: "log" evenly in
#              the logarithm, "lin" evenly, "int" a whole number, both ends in. The best combination is the one with the highest share of notes
#              on the official string, mean of the songs (a tie: the first one, and today's comes before all).
#   measure    our own notes of the bench runs, on the tuning they have, written by reescribir_bajo with today's costs and with the learned ones: for each
#              part of "decide", those learned without it; for "confirm", from all of "decide", without the song's artist.
#   gate       in both groups: mean string_fret up Q32_SUBE or more, and none of the other columns lower (score, notes F, onsets F, repeated, bars, techniques).
# The costs of the guitar aren't touched. If it passes it is proposed, not built.
# Measured on 1-1-2027: doesn't pass (string_fret +0.029 [-0.006, 0.073] in "decide"); closed, "confirm" not measured.
Q32_SEMILLA = 20270102
Q32_N = 200
Q32_RANGOS = {"MANO_CAMBIO": ("log", 0.25, 3.0), "MANO_CAMBIO_TRASTE": ("log", 0.02, 0.5), "MANO_ESTIRAR": ("log", 0.2, 3.0),
              "MANO_ALTURA": ("log", 0.005, 0.2), "MANO_CUERDA": ("log", 0.02, 1.5), "MANO_AIRE": ("lin", 0.0, 3.0),
              "MANO_AIRE_ALTA": ("lin", 0.0, 3.0), "MANO_AIRE_BAJA": ("int", 3, 9)}
Q32_SUBE = 0.03

# Q33, the bass's tuning, chosen by a linear score instead of elegir_afinacion's rule. No audio.
#   compete    the ten tunings of AFINACIONES, in every song.
#   measures   (six, Q33_MEDIDAS) of each tuning with the song's final notes (analisis.json's tab; where it keeps the real pitch of a note it moved
#              an octave, "alturas", that one; the runs of 0.9.3 don't)
#     cost         of digitar's classic fingering per note, after ajustar_a_rango, as today
#     moved        share of the notes that don't fit: those under its lowest string (diagnostico.json's notas_mas_graves_finales, the five lowest pitches
#                  before any was moved) and those over its 20th fret
#     under_pyin, under_final   log(1 + notes) under its lowest string, as pYIN heard them (notas_mas_graves_pyin, five lowest) and in the final notes
#     open         share of open strings in the hand fingering
#     prior        AFINACIONES' own
#   learning   on the songs whose official tuning, on our cents, is one of the ten: the differences of its measures with those of each of the other nine (and
#              the opposite ones), divided by each measure's deviation, in a logistic regression without a constant (C = 1). The score is linear, and the
#              highest wins (a tie: the first of AFINACIONES).
#   gate       wrong as in P2 (the four strings as they sound aren't the official ones). "decide", with the cross-validation: Q33_PUERTA's right or more put
#              right and spoiled at most spoiled. "confirm": fewer wrong than today (20 of 71).
# Measured on 1-1-2027: doesn't pass ("decide": 3 put right, 1 spoiled); closed, "confirm" not measured.
Q33_MEDIDAS = ("cost", "moved", "under_pyin", "under_final", "open", "prior")
Q33_PUERTA = {"right": 3, "spoiled": 0}

# Q34, a pick told by four measures instead of indice_pua alone. Only because Q9 failed for its AUC, not for lack of songs; its classes, its songs
# and its left out ones are Q9's (filas_pua).
#   measures   (Q34_MEDIDAS) medians over the plucks of the kept bass stem (stem_bajo, at the program's SR), the plucks and the energies being those of
#              indice_pua (onset_detect's peaks from 10 ms before; those with 0.2 s or more until the next one; windows of 23 ms):
#     index      indice_pua as the song keeps it: 2 to 8 kHz in the attack (0 to 45 ms) against the sustain (80 to 200 ms), in dB
#     click      in the attack, 2 to 8 kHz against under 1 kHz, in dB            bright  the same in the sustain
#     peak_ms    milliseconds from there to the loudest of its first 0.1 s (all the band)
#   learning   logistic regression (C = 1), standardized, one value a song, the same parts by artist.
#   gate       AUC Q9_AUC or more in both groups, and in both higher than the index's alone on the same songs.
# Measured on 1-1-2027: doesn't pass (AUC 0.271 [0.128, 0.423] in "decide", the index alone 0.435); closed, "confirm" not measured.
Q34_MEDIDAS = ("index", "click", "bright", "peak_ms")


def repartir_p1(canciones):
    """{key: 'decide' or 'confirm'} from {key: the official bass's four offsets} (see P1_SEMILLA)."""
    import random
    azar, out = random.Random(P1_SEMILLA), {}
    for tipo, n in P1_DECIDIR.items():
        claves = sorted(k for k, o in canciones.items() if any(o[:4]) == (tipo == "other"))
        azar.shuffle(claves)
        out.update({k: "decide" if i < n else "confirm" for i, k in enumerate(claves)})
    return out


def canciones_m(a, cache=None):
    """The songs of the set for M0 to M5: a dict per song with its reference, official guitars, bass XML of the run, lead-in
    silence, beats (song time) and MuScriptor's notes (song time), from the caches only. cache: another cache file for a
    song's name (M4). Songs without a guitar are left out; the others that can't be read are said and counted."""
    run = Path(a.run) if Path(a.run).is_dir() else DATOS / "outputs" / a.run
    if not run.is_dir():
        raise SystemExit(f"No bench run {a.run} (datos/outputs/<run>).")
    out, faltan = [], 0
    for r in sorted(dir_refs().glob("*.json")):
        ref = json.loads(r.read_text(encoding="utf-8"))
        rg = referencias_guitarra(ref, a.ref)
        if rg is None:
            continue
        nombre = nombre_archivo(ref["song"])
        ruta = cache(nombre) if cache else DATOS / "guitar" / f"muscriptor-{a.model}" / nombre / "mix.json"
        carpeta = buscar_carpeta(ref, run)
        if carpeta is None or not ruta.exists():
            faltan += 1
            print(f"  skipped {ref['song']}: no MuScriptor cache or not in {run.name}", flush=True)
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        pad = silencio_inicial(carpeta, diag)
        out.append({"song": ref["song"], "name": nombre, "ref": ref, "rg": rg, "folder": carpeta, "xml": xml, "pad": pad,
                    "beats": leer_xml(xml, pad)[2], "notes": notas_muscriptor(None, ruta, a.model)})
    if not out:
        raise SystemExit("No song has the caches: run muscriptor.bat first.")
    return out, faltan


def guitarra_del_programa(c, x, ruta, **opciones):
    """Writes a canciones_m song's guitar as the program does; returns (its row for the guitar score, the program's counts)."""
    notas = [(t0 + x["pad"], t1 + x["pad"], p, i) for t0, t1, p, i in x["notes"]]
    cuenta = c.escribir_xml_guitarra_muscriptor(x["xml"], ruta, None, None, notas=notas, **opciones)
    ga, gn, ta, tn = x["rg"]
    est = leer_guitarra(ruta, x["pad"])
    est["beats"], est["compases"] = ga["beats"], ga["compases"]
    return {"song": x["song"], "refs": ta if ta == tn else f"{ta[:3]}+{tn[:3]}", "file": Path(ruta).name,
            **{k: v for k, v in medir_guitarra(ga, gn, est).items() if not k.startswith("_")}}, cuenta


def total_m(filas, puerta=None):
    """{'score': mean guitar score, 'ch_f': pooled over the gate songs} of some rows; puerta: the gate songs (default: the
    rows' own, official chords on 20 %+ of the beats)."""
    if puerta is None:
        puerta = {f["song"] for f in filas if f["chord_beats"] and f["chord_beats"] >= 0.2 * f["beats"]}
    return {"score": totales_guitarra(filas)["score"], "ch_f": resumen_g1(filas, puerta)["ch_f"], "gate_n": len(puerta)}


def guardar_m(a, clave, out):
    salida = ruta_resultado(a.label)
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({clave: out}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {salida}")


def notas_escritas(ruta, pad):
    """Every note of a guitar XML's complete arrangement (each phrase's hardest level), sorted: (time in song time, sounding
    MIDI as leer_guitarra reads it, string, fret, sustain, palm muted?). A chord without its own notes has its template's."""
    raiz = ET.parse(ruta).getroot()
    tun = raiz.find("tuning")
    abiertas = [b + (int(tun.get(f"string{i}", 0)) if tun is not None else 0) for i, b in enumerate(GUITARRA_ESTANDAR)]
    capo, cents = int(float(raiz.findtext("capo") or 0)), float(raiz.findtext("centOffset") or 0)
    plantillas = [[int(x.get(f"fret{i}", -1)) for i in range(6)] for x in _hijos(raiz, "chordTemplates")]
    muda = lambda e: e.get("palmMute") not in (None, "", "0")

    def nota(t, s, f, sus, pm):
        return (round(t - pad, 4), int(round(abiertas[s] + (capo if capo > 0 and f == 0 else f) + cents / 100.0)), s, f,
                sus, pm)

    def del_nivel(nivel):
        out = [nota(float(n.get("time")), int(n.get("string")), int(n.get("fret")), float(n.get("sustain") or 0), muda(n))
               for n in _hijos(nivel, "notes")]
        for ch in _hijos(nivel, "chords"):
            t, hijas = float(ch.get("time")), ch.findall("chordNote")
            if hijas:
                out += [nota(t, int(n.get("string")), int(n.get("fret")), float(n.get("sustain") or 0), muda(n) or muda(ch))
                        for n in hijas]
            else:
                out += [nota(t, s, f, 0.0, muda(ch)) for s, f in enumerate(plantillas[int(ch.get("chordId"))]) if f >= 0]
        return out
    niveles = {int(lv.get("difficulty", k)): lv for k, lv in enumerate(_hijos(raiz, "levels"))}
    frases = [int(f.get("maxDifficulty", 0)) for f in _hijos(raiz, "phrases")]
    iters = [(float(i.get("time")), int(i.get("phraseId"))) for i in _hijos(raiz, "phraseIterations")]
    leidos, notas = {}, []
    for (t0, pid), t1 in zip(iters, [t for t, _ in iters[1:]] + [float("inf")]):
        d = max((k for k in niveles if k <= frases[pid]), default=min(niveles))
        if d not in leidos:
            leidos[d] = del_nivel(niveles[d])
        notas += [n for n in leidos[d] if t0 - 1e-4 <= n[0] + pad < t1 - 1e-4]
    return sorted(notas)


def buscador_notas(notas):
    """A function (time, MIDI) -> the notes (tuples starting with time and MIDI) with that pitch within TOL_NOTA, in order."""
    import bisect
    por_tono = {}
    for n in sorted(notas):
        por_tono.setdefault(n[1], []).append(n)
    tiempos = {p: [n[0] for n in ns] for p, ns in por_tono.items()}

    def buscar(t, p):
        if p not in por_tono:
            return []
        i = bisect.bisect_left(tiempos[p], t - TOL_NOTA - 1e-9)
        return por_tono[p][i:bisect.bisect_right(tiempos[p], t + TOL_NOTA + 1e-9)]
    return buscar


M0_CUENTAS = ("official", "found", "same_place", "heard_right", "written", "written_right", "long", "long_right",
              "long_matched", "official_long", "official_long_found")


def cuentas_m0(oficiales, nuestras, oidas):
    """M0's counts of one song: oficiales, the notes_escritas of each official arrangement; nuestras, ours; oidas,
    MuScriptor's guitar notes (start, end, MIDI, instrument)."""
    todas = [n for notas in oficiales for n in notas]
    en_of, en_nu = buscador_notas(todas), buscador_notas(nuestras)
    largas_of, largas_nu = [n for n in todas if n[4] > 0], [n for n in nuestras if n[4] > 0]
    en_of_l, en_nu_l = buscador_notas(largas_of), buscador_notas(largas_nu)
    q = dict.fromkeys(M0_CUENTAS, 0)
    vistas = set()
    for n in todas:
        if (round(n[0], 2), n[1]) in vistas:
            continue
        vistas.add((round(n[0], 2), n[1]))
        q["official"] += 1
        m = en_nu(n[0], n[1])
        if m:
            q["found"] += 1
            q["same_place"] += m[0][2:4] == n[2:4]
    q["heard_right"] = sum(bool(en_of(n[0], int(n[2]))) for n in oidas)
    q["written"], q["written_right"] = len(nuestras), sum(bool(en_of(n[0], n[1])) for n in nuestras)
    q["long"], q["long_right"] = len(largas_nu), sum(bool(en_of_l(n[0], n[1])) for n in largas_nu)
    q["long_matched"] = sum(bool(en_of(n[0], n[1])) for n in largas_nu)
    unicas = {(round(n[0], 2), n[1]): n for n in largas_of}
    q["official_long"] = len(unicas)
    q["official_long_found"] = sum(bool(en_nu_l(n[0], n[1])) for n in unicas.values())
    return q


def cifras_m0(cuentas):
    """M0's figures, pooled over the songs' counts."""
    s = {k: sum(q[k] for q in cuentas) for k in M0_CUENTAS}
    parte = lambda a, b: round(s[a] / s[b], 4) if s[b] else None
    return {**s, "position": parte("same_place", "found"),
            "lost": round(1 - s["written_right"] / s["heard_right"], 4) if s["heard_right"] else None,
            "long_precision": parte("long_right", "long"), "long_precision_matched": parte("long_right", "long_matched"),
            "long_coverage": parte("official_long_found", "official_long")}


def medir_modos_m(c, base, modos):
    """Writes every song's guitar in each mode {name: MUSC_TOCABLE's switches} and measures it: {name: [per song: the guitar
    score's row ('row'), M0's counts ('m0'), playability ('play'), the notes ('events'), the tuning ('tuning')]}."""
    import tempfile
    out = {v: [] for v in modos}
    with tempfile.TemporaryDirectory(prefix="banco-m-") as tmp:
        for x in base:
            oficiales = [notas_escritas(g, 0.0) for g in guitarras_oficiales(x["ref"]).values()]
            oidas = [n for n in x["notes"] if es_guitarra_musc(n)]
            for v, tocable in modos.items():
                ruta = Path(tmp) / f"{v}.xml"
                fila, _ = guitarra_del_programa(c, x, ruta, tocable=tocable)
                nuestras = notas_escritas(ruta, x["pad"])
                out[v].append({"song": x["song"], "row": fila, "m0": cuentas_m0(oficiales, nuestras, oidas),
                               "play": tocabilidad_xml(ruta), "events": [n[:4] for n in nuestras],
                               "tuning": leer_guitarra(ruta, x["pad"])["afinacion"]})
    return out


def resumen_modo_m(filas, puerta):
    play = {k: sum(f["play"][k] for f in filas) for k in filas[0]["play"]}
    return {**total_m([f["row"] for f in filas], puerta), "m0": cifras_m0([f["m0"] for f in filas]),
            "jumps_min": round(play["jumps"] / play["min"], 3), "bad_barres": play["bad_barres"]}


def puerta_de(filas):
    return {f["row"]["song"] for f in filas if f["row"]["chord_beats"] and f["row"]["chord_beats"] >= 0.2 * f["row"]["beats"]}


def confirmar_m(a, clave, pasa, out):
    """In validation: does it confirm what development said (its result file)?"""
    if CONJUNTO == "dev":
        return
    try:
        dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))[clave]["passes"]
    except (OSError, KeyError, ValueError):
        dev = None
    out["confirmed"] = None if dev is None else bool(dev and pasa)
    print("  Development: " + {True: "passes", False: "does not pass", None: "no result yet"}[dev] + " -> "
          + ("CONFIRMED in validation" if out["confirmed"] else "not confirmed"))


def cmd_muscriptor_m0(a):
    """M0: string and fret, notes lost when written and long notes of the guitar the program writes (see M0_PARTIDA)."""
    c = auto_cdlc()
    base, faltan = canciones_m(a)
    filas = medir_modos_m(c, base, {"program": None})["program"]
    t = resumen_modo_m(filas, puerta_de(filas))
    m = t["m0"]
    print("\n" + "-" * 100 + f"\nM0, the MuScriptor {a.model} guitar as the program writes it ({len(filas)} songs, {faltan} left out)")
    pc = lambda x: "    -" if x is None else f"{x:5.1%}"
    if CONJUNTO == "dev" or VER_VALIDACION:
        print(f"{'song':44} {'position':>8} {'lost':>6}  long notes: ours, official")
        for f in filas:
            y = cifras_m0([f["m0"]])
            print(f"{f['song'][:44]:44} {pc(y['position']):>8} {pc(y['lost']):>6}  {y['long']}, {y['official_long']}")
    print(f"  position: {pc(m['position'])} of the {m['found']} official notes we have ({m['official']} official) are on the same "
          f"string and fret\n  lost when written: {pc(m['lost'])} of the right notes MuScriptor heard ({m['heard_right']} -> "
          f"{m['written_right']})\n  long notes: ours {m['long']}, official {m['official_long']}; precision "
          f"{pc(m['long_precision'])}, coverage {pc(m['long_coverage'])} (data: precision over the matched ones "
          f"{pc(m['long_precision_matched'])})\n  score {t['score']}, ch_f {t['ch_f']}")
    out = {"songs_n": len(filas), "skipped": faltan, **t}
    if CONJUNTO == "dev":
        out["reproduces"] = all(abs(m[k] - v) <= M0_MARGEN + 1e-9 for k, v in M0_PARTIDA.items())
        print(f"  Against the loose analysis ({M0_PARTIDA}, within {M0_MARGEN}): "
              + ("REPRODUCED" if out["reproduces"] else "NOT reproduced: find out why first"))
    guardar_m(a, "m0", out)


def auc_por_cancion(canciones, minimo, canciones_min, puerta):
    """[(positive values, negative values)] per song -> the mean AUC inside each song with enough of each class."""
    aucs = [auc_de(list(p), list(q)) for p, q in canciones if min(len(p), len(q)) >= minimo]
    media = float(np.mean(aucs)) if len(aucs) >= canciones_min else None
    return {"auc": None if media is None else round(media, 4), "songs_read": len(aucs),
            "songs_over_gate": sum(x >= puerta for x in aucs), "positives": sum(len(p) for p, _ in canciones),
            "negatives": sum(len(q) for _, q in canciones),
            "separates": media is not None and media >= puerta - 1e-9}


def con_su_oficial(x):
    """[(MuScriptor's guitar note, the official note it matches: the nearest in time)] of a canciones_m song."""
    buscar = buscador_notas([n for g in guitarras_oficiales(x["ref"]).values() for n in notas_escritas(g, 0.0)])
    out = []
    for n in x["notes"]:
        m = buscar(n[0], int(n[2])) if es_guitarra_musc(n) else []
        if m:
            out.append((n, min(m, key=lambda o: abs(o[0] - n[0]))))
    return out


def en_pulsos(t0, t1, beats):
    """A length in beats of the grid at its start (outside the grid, those of the nearest beat)."""
    import bisect
    i = min(max(bisect.bisect_right(beats, t0) - 1, 0), len(beats) - 2)
    return (t1 - t0) / max(beats[i + 1] - beats[i], 1e-3)


def texto_auc(d):
    return (f"AUC {'-' if d['auc'] is None else format(d['auc'], '.3f')} over {d['songs_read']} songs ({d['songs_over_gate']} at the "
            f"gate or over); {d['positives']} notes against {d['negatives']}")


def cmd_muscriptor_m2(a):
    """M2, the diagnostic: does MuScriptor's length tell the long official notes from the rest? (see M2_AUC)"""
    base, faltan = canciones_m(a)
    canciones = []
    for x in base:
        v = [(en_pulsos(n[0], n[1], x["beats"]), o[4] > 0) for n, o in con_su_oficial(x)]
        canciones.append(([y for y, larga in v if larga], [y for y, larga in v if not larga]))
    d = auc_por_cancion(canciones, M2_MIN, M2_CANCIONES, M2_AUC)
    print("\n" + "-" * 100 + f"\nM2, diagnostic, written before the data ({len(base)} songs, {faltan} left out): MuScriptor's length "
          f"in beats, long official notes against the rest\n  {texto_auc(d)}\n  Gate: {M2_AUC} or more over {M2_CANCIONES}+ songs with "
          f"{M2_MIN}+ notes of each -> " + ("SEPARATES" if d["separates"] else "CAN'T BE READ: it stops" if d["auc"] is None
                                           else "does not separate: it stops"))
    out = {"songs_n": len(base), "skipped": faltan, **d, "passes": d["separates"]}
    confirmar_m(a, "m2", d["separates"], out)
    guardar_m(a, "m2", out)


def senales_m5(y, sr, tiempos):
    """M5's two signals (see M5_AUC) of a mono signal at each time: (decay in dB, minus the centroid in Hz)."""
    db = lambda v: 10 * np.log10(np.mean(np.square(v)) + 1e-12) if len(v) else -120.0
    n50, out = int(0.05 * sr), []
    ventana, hz = np.hanning(2 * n50), np.fft.rfftfreq(2 * n50, 1 / sr)
    for t in tiempos:
        i = max(int(round(t * sr)), 0)
        v = y[i:i + 3 * n50]
        if len(v) < 3 * n50:
            out.append((np.nan, np.nan))
            continue
        mag = np.abs(np.fft.rfft(v[:2 * n50] * ventana))
        out.append((db(v[:n50]) - db(v[n50:]), -float((mag * hz).sum() / (mag.sum() + 1e-12))))
    return np.array(out, float).reshape(-1, 2)


def cmd_muscriptor_m5(a):
    """M5, diagnostic: do the decay or the brightness of the g6s guitar stem tell the palm-muted notes? (see M5_AUC)"""
    import soundfile as sf
    base, faltan = canciones_m(a)
    senales, sin_pista = {"decay": [], "brightness": []}, 0
    for x in base:
        stem = DATOS / "stems" / f"{x['name']}_guitar-g6s.flac"
        if not stem.exists():
            sin_pista += 1
            print(f"  skipped {x['song']}: no g6s stem", flush=True)
            continue
        pares = con_su_oficial(x)
        y, sr = sf.read(str(stem), dtype="float32", always_2d=True)
        s = senales_m5(y.mean(axis=1), sr, [n[0] for n, _ in pares])
        muda = np.array([o[5] for _, o in pares], bool)
        for k, nombre in enumerate(senales):
            vale = np.isfinite(s[:, k])
            senales[nombre].append((s[vale & muda, k], s[vale & ~muda, k]))
    print("\n" + "-" * 100 + f"\nM5, diagnostic, written before the data ({len(base) - sin_pista} songs, {faltan + sin_pista} left out): "
          f"palm-muted official notes against the rest, on the g6s guitar stem")
    d = {k: auc_por_cancion(v, M5_MIN, M5_CANCIONES, M5_AUC) for k, v in senales.items()}
    for k, x in d.items():
        print(f"  {k:10} {texto_auc(x)} -> " + ("SEPARATES" if x["separates"] else "can't be read" if x["auc"] is None
                                               else "does not separate"))
    print(f"  Gate: {M5_AUC} or more over {M5_CANCIONES}+ songs with {M5_MIN}+ notes of each. Nothing is built either way.")
    pasa = any(x["separates"] for x in d.values())
    out = {"songs_n": len(base) - sin_pista, "skipped": faltan + sin_pista, "signals": d, "passes": pasa}
    if CONJUNTO != "dev":
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["m5"]["signals"]
        except (OSError, KeyError, ValueError):
            dev = {}
        out["confirmed"] = {k: bool(dev.get(k, {}).get("separates") and x["separates"]) for k, x in d.items()}
        print(f"  Confirmed (the same signal in both sets): {[k for k, v in out['confirmed'].items() if v] or 'none'}")
    guardar_m(a, "m5", out)


def causas_n1(oficiales, nuestras, afinada):
    """N1's counts of one song {found, same, <cause>: [notes, official on a higher fret, on a lower one]}: the official notes
    as cuentas_m0 takes them; afinada: is our tuning the official one?"""
    todas = [n for notas in oficiales for n in notas]
    en_of, en_nu = buscador_notas(todas), buscador_notas(nuestras)
    a_la_vez = {}
    for n in nuestras:
        a_la_vez[n[0]] = a_la_vez.get(n[0], 0) + 1
    q = {"found": 0, "same": 0, **{k: [0, 0, 0] for k in N1_CAUSAS}}
    vistas = set()
    for n in todas:
        if (round(n[0], 2), n[1]) in vistas:
            continue
        vistas.add((round(n[0], 2), n[1]))
        m = en_nu(n[0], n[1])
        if not m:
            continue
        q["found"] += 1
        sitio = m[0][2:4]
        if sitio == n[2:4]:
            q["same"] += 1
            continue
        causa = ("tuning" if not afinada else "arrangement" if any(o[2:4] == sitio for o in en_of(n[0], n[1]))
                 else "chord" if a_la_vez[m[0][0]] > 1 else "single")
        q[causa][0] += 1
        q[causa][1] += n[3] > sitio[1]
        q[causa][2] += n[3] < sitio[1]
    return q


def resumen_n1(cuentas):
    found, same = sum(q["found"] for q in cuentas), sum(q["same"] for q in cuentas)
    out = {"found": found, "same": same, "position": round(same / max(found, 1), 4), "causes": {}}
    for k in N1_CAUSAS:
        n, alto, bajo = (sum(q[k][i] for q in cuentas) for i in range(3))
        out["causes"][k] = {"notes": n, "share": round(n / max(found - same, 1), 4), "higher": alto, "lower": bajo,
                            "ceiling": round(n / max(found, 1), 4)}
    out["largest"] = max(N1_CAUSAS, key=lambda k: out["causes"][k]["notes"])
    return out


def cmd_muscriptor_n1(a):
    """N1: why the official notes we have are on another string or fret (see N1_CAUSAS)."""
    import tempfile
    c = auto_cdlc()
    base, faltan = canciones_m(a)
    cuentas = []
    with tempfile.TemporaryDirectory(prefix="banco-n1-") as tmp:
        for x in base:
            ruta = Path(tmp) / "g.xml"
            guitarra_del_programa(c, x, ruta)
            oficiales = [notas_escritas(g, 0.0) for g in guitarras_oficiales(x["ref"]).values()]
            cuentas.append(causas_n1(oficiales, notas_escritas(ruta, x["pad"]),
                                     leer_guitarra(ruta, x["pad"])["afinacion"] == x["rg"][0]["afinacion"]))
    t = resumen_n1(cuentas)
    print("\n" + "-" * 100 + f"\nN1, written before the data ({len(base)} songs, {faltan} left out): {t['found']} official notes found, "
          f"{t['same']} on the same string and fret ({t['position']:.1%})")
    print(f"  {'cause':12} {'notes':>6} {'share':>6} {'ceiling':>8}   official on a higher / lower fret")
    for k, v in t["causes"].items():
        print(f"  {k:12} {v['notes']:>6} {v['share']:>6.1%} {v['ceiling']:>+8.1%}   {v['higher']} / {v['lower']}")
    suma = sum(v["notes"] for v in t["causes"].values())
    print(f"  Sum of the causes: {suma} of {t['found'] - t['same']}")
    if CONJUNTO == "dev" or VER_VALIDACION:
        print(f"  {'song':44} {'position':>8} " + " ".join(f"{k:>11}" for k in N1_CAUSAS))
        for x, q in zip(base, cuentas):
            print(f"  {x['song'][:44]:44} {q['same'] / max(q['found'], 1):>8.1%} " + " ".join(f"{q[k][0]:>11}" for k in N1_CAUSAS))
    techo = t["causes"][t["largest"]]["ceiling"]
    pasa = techo >= N1_TECHO[CONJUNTO] - 1e-9
    print(f"  Largest cause: {t['largest']}, ceiling {techo:+.1%} (it has to be {N1_TECHO[CONJUNTO]:.0%} or more) -> "
          + ("enough in this set" if pasa else "NOT ENOUGH"))
    out = {"songs_n": len(base), "skipped": faltan, **t, "passes": pasa}
    if CONJUNTO != "dev":
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["n1"]
        except (OSError, KeyError, ValueError):
            dev = {}
        out["clear"] = t["largest"] if pasa and dev.get("passes") and dev.get("largest") == t["largest"] else None
        print("  Clear cause (the same in both sets): " + (out["clear"] or "NONE"))
    guardar_m(a, "n1", out)


def pasos_n3(c, oficiales, oidas, escritas, sin_unir, t_ini, t_fin):
    """N3's counts of one song {step: [right notes lost, false notes removed]}, and the totals. oidas: MuScriptor's guitar
    notes; escritas, sin_unir: what the program writes, and with unir_s off; t_ini, t_fin: the song's bars (song time)."""
    import bisect
    en_of, en_nu = buscador_notas([n for notas in oficiales for n in notas]), buscador_notas(escritas)

    def por_golpe(notas):                          # the pitches written at a time (the XML rounds to the millisecond)
        golpes = {}
        for n in notas:
            golpes.setdefault(n[0], set()).add(n[1])
        tiempos = sorted(golpes)

        def leer(t):
            i = bisect.bisect_left(tiempos, t - 0.002)
            return golpes[tiempos[i]] if i < len(tiempos) and tiempos[i] <= t + 0.002 else set()
        return leer
    con, sin = por_golpe(escritas), por_golpe(sin_unir)
    eventos = c.eventos_de_muscriptor(oidas)
    inicios = [e[0] for e in eventos]
    clases = lambda ps: {p % 12 for p in ps}
    q = {"right": 0, "false": 0, **{k: [0, 0] for k in N3_PASOS}}
    for n in oidas:
        p, of = int(n[2]), en_of(n[0], int(n[2]))
        q["right" if of else "false"] += 1
        if any(en_nu(t, p) for t in ([o[0] for o in of] or [n[0]])):
            continue
        t, ps, _, acorde = eventos[bisect.bisect_right(inicios, n[0]) - 1]
        w = con(t)
        if p in w:
            paso = "grouping"
        elif not t_ini - 1e-3 <= t < t_fin - 0.05:
            paso = "other"
        elif acorde and len(ps) == 2 and (ps[1] - ps[0]) % 12 not in (0, 7, 5) and p == ps[0]:
            paso = "doubles"
        elif not w:
            paso = "no shape" if acorde else "other"
        elif len(ps) == 1 or (len(ps) == 2 and (ps[1] - ps[0]) % 12 not in (0, 7, 5)):
            paso = "octave" if p % 12 in clases(w) else "other"
        else:
            paso = "joined" if p in sin(t) and clases(sin(t)) != clases(w) else "shape"
        q[paso][0 if of else 1] += 1
    en_oi = buscador_notas([(n[0], int(n[2])) for n in oidas])
    nuevas = [n for n in escritas if not en_oi(n[0], n[1])]
    q["added_right"] = sum(bool(en_of(n[0], n[1])) for n in nuevas)
    q["added_false"] = len(nuevas) - q["added_right"]
    return q


def cmd_muscriptor_n3(a):
    """N3: in which step of the program the notes MuScriptor heard get lost (see N3_PASOS)."""
    import tempfile
    c = auto_cdlc()
    base, faltan = canciones_m(a)
    cuentas = []
    with tempfile.TemporaryDirectory(prefix="banco-n3-") as tmp:
        for x in base:
            escritas = []
            for tocable in (None, {**c.MUSC_TOCABLE, "unir_s": 0}):
                guitarra_del_programa(c, x, Path(tmp) / "g.xml", tocable=tocable)
                escritas.append(notas_escritas(Path(tmp) / "g.xml", x["pad"]))
            _, raiz, _, dentro, _ = c.base_xml_guitarra(x["xml"])
            fin = dentro[-1][0] if dentro else float(raiz.findtext("songLength"))
            cuentas.append(pasos_n3(c, [notas_escritas(g, 0.0) for g in guitarras_oficiales(x["ref"]).values()],
                                    [n for n in x["notes"] if es_guitarra_musc(n)], *escritas,
                                    (dentro[0][0] if dentro else 0.0) - x["pad"], fin - x["pad"]))
    tot = {k: sum(q[k] for q in cuentas) for k in ("right", "false", "added_right", "added_false")}
    pasos = {k: {"right": sum(q[k][0] for q in cuentas), "false": sum(q[k][1] for q in cuentas)} for k in N3_PASOS}
    perdidas, quitadas = (sum(v[k] for v in pasos.values()) for k in ("right", "false"))
    candidatos = [k for k, v in pasos.items() if v["right"] > v["false"]]
    print("\n" + "-" * 100 + f"\nN3, written before the data ({len(base)} songs, {faltan} left out): MuScriptor heard {tot['right']} right "
          f"guitar notes and {tot['false']} false ones")
    print(f"  {'step':10} {'right lost':>10} {'share':>6} {'false removed':>14}")
    for k, v in pasos.items():
        print(f"  {k:10} {v['right']:>10} {v['right'] / max(perdidas, 1):>6.1%} {v['false']:>14}" + ("   more right than false" if k in candidatos else ""))
    print(f"  All: {perdidas} right lost ({perdidas / max(tot['right'], 1):.1%}), {quitadas} false removed "
          f"({quitadas / max(tot['false'], 1):.1%}). The shapes add {tot['added_right']} right and {tot['added_false']} false ones.")
    out = {"songs_n": len(base), "skipped": faltan, **tot, "steps": pasos, "lost": perdidas, "removed": quitadas, "more_right": candidatos}
    if CONJUNTO != "dev":
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["n3"]["more_right"]
        except (OSError, KeyError, ValueError):
            dev = []
        out["candidates"] = [k for k in candidatos if k in dev]
        print(f"  Candidates (in both sets): {', '.join(out['candidates']) or 'NONE'}")
    guardar_m(a, "n3", out)


def suenan(offsets, cents):
    """A tuning as it sounds: its offsets with the cents counted, in whole semitones."""
    return [int(round(o + cents / 100.0)) for o in offsets]


def causa_n5(guit, guit_of, bajo, bajo_of, alturas):
    """N5's cause for one song (see N5_CAUSAS). Tunings as they sound: guit, guit_of, our guitar's and the official one's six
    strings; bajo, bajo_of, the bass's four. alturas: the official bass notes, in semitones over a standard low E."""
    if guit == guit_of:
        return "cents"
    if bajo == bajo_of:
        return "guitar own"
    if bajo[0] > bajo_of[0]:
        return "missed" if sum(p < bajo[0] for p in alturas) >= max(4, int(0.01 * len(alturas))) else "unplayed"
    return "too low" if bajo[0] < bajo_of[0] else "upper"


def cmd_muscriptor_n5(a):
    """N5: why our guitar's tuning isn't the official one, and what the official one would give (see N5_CAUSAS)."""
    import tempfile
    c = auto_cdlc()
    base, faltan = canciones_m(a)
    copiada = c.afinacion_guitarra
    casos, m0, notas = [], {"now": [], "official": []}, {k: 0 for k in N5_CAUSAS}
    with tempfile.TemporaryDirectory(prefix="banco-n5-") as tmp:
        ruta = Path(tmp) / "g.xml"
        for x in base:
            oficiales = [notas_escritas(g, 0.0) for g in guitarras_oficiales(x["ref"]).values()]
            oidas, of = [n for n in x["notes"] if es_guitarra_musc(n)], x["rg"][0]
            for modo in m0:
                try:
                    if modo == "official":
                        c.afinacion_guitarra = lambda _: list(of["afinacion"])
                    guitarra_del_programa(c, x, ruta)
                finally:
                    c.afinacion_guitarra = copiada
                nuestras = notas_escritas(ruta, x["pad"])
                m0[modo].append(cuentas_m0(oficiales, nuestras, oidas))
                if modo == "now":
                    guit, escritas = leer_guitarra(ruta, x["pad"]), nuestras
            if guit["afinacion"] == of["afinacion"]:
                continue
            bajo, cents = afinacion_xml(x["xml"])
            bajo_of, cents_of = (list(x["ref"].get("tuning") or []) + [0] * 4)[:4], cents_de_referencia(x["ref"])
            alturas = [5 * n["string"] + n["fret"] + int(round(bajo_of[n["string"]] + cents_of / 100.0))
                       for n in x["ref"].get("notes") or [] if n.get("string") in (0, 1, 2, 3) and n.get("fret") is not None]
            causa = causa_n5(suenan(guit["afinacion"], guit["cents"]), suenan(of["afinacion"], of["cents"]),
                             suenan(bajo, cents), suenan(bajo_of, cents_of), alturas)
            sexta = GUITARRA_ESTANDAR[0] + guit["afinacion"][0] + guit["cents"] / 100.0
            debajo = sum(n[2] < sexta - 0.5 for n in oidas)
            n = causas_n1(oficiales, escritas, False)["tuning"][0]
            notas[causa] += n
            casos.append({"song": x["song"], "cause": causa, "ours": guit["afinacion"], "official": of["afinacion"],
                          "bass": bajo, "official_bass": bajo_of, "cents": [round(guit["cents"]), round(of["cents"])], "notes": n,
                          "under_6th": debajo, "heard": len(oidas),
                          "under": debajo >= M3_NOTAS and debajo >= M3_PARTE * max(len(oidas), 1)})
    t = {v: cifras_m0(q) for v, q in m0.items()}
    total = max(sum(notas.values()), 1)
    causas = {k: {"songs": sum(y["cause"] == k for y in casos), "notes": notas[k], "share": round(notas[k] / total, 4),
                  "under": sum(y["cause"] == k and y["under"] for y in casos)} for k in N5_CAUSAS}
    print("\n" + "-" * 100 + f"\nN5, written before the data ({len(base)} songs, {faltan} left out): {len(casos)} with another tuning")
    print(f"  {'cause':11} {'songs':>5} {'notes in another place':>23} {'guitar heard under our 6th':>27}")
    for k, v in causas.items():
        print(f"  {k:11} {v['songs']:>5} {v['notes']:>16} {v['share']:>6.1%} {v['under']:>19} of {v['songs']}")
    if CONJUNTO == "dev" or VER_VALIDACION:
        for y in casos:
            print(f"    {y['song'][:40]:40} {y['cause']}: ours {y['ours']}, official {y['official']}; bass {y['bass']}, official "
                  f"{y['official_bass']}; cents {y['cents'][0]} and {y['cents'][1]}; under our 6th {y['under_6th']} of {y['heard']}")
    sube = t["official"]["position"] - t["now"]["position"]
    print(f"  Ceiling, written with the official tuning: position {t['now']['position']:.1%} -> {t['official']['position']:.1%} ({sube:+.1%}), "
          f"lost {t['now']['lost']:.1%} -> {t['official']['lost']:.1%}")
    out = {"songs_n": len(base), "skipped": faltan, "wrong": len(casos), "causes": causas, "position": {v: x["position"] for v, x in t.items()},
           "lost": {v: x["lost"] for v, x in t.items()}, "worth": sube >= N5_TECHO - 1e-9}
    if CONJUNTO == "dev":
        out["cases"] = casos
    else:
        print(f"  Worth working on ({N5_TECHO:.0%} or more): {'YES' if out['worth'] else 'NO'}")
        try:
            dev = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))["n5"]
            juntas = {k: v["songs"] + dev["causes"][k]["songs"] for k, v in causas.items()}
        except (OSError, KeyError, ValueError):
            juntas = None
        n = sum(juntas.values()) if juntas else 0
        out["both"], out["clear"] = juntas, next((k for k, v in (juntas or {}).items() if n and 2 * v >= n), None)
        print(f"  Both sets together: {juntas}; clear cause: {out['clear'] or 'NONE'}")
    guardar_m(a, "n5", out)


def canciones_p(a, grupo):
    """The songs of P1's group [{song, new, folder, xml, diag, ref}]: the bench's own and those of datos/rs1; and how many
    aren't in their run."""
    rs1 = DATOS / "rs1"
    reparto = json.loads((rs1 / "split.json").read_text(encoding="utf-8"))
    viejas = [(json.loads(f.read_text(encoding="utf-8")), DATOS / "outputs" / a.run, False)
              for f in sorted(dir_refs("dev" if grupo == "decide" else "validation").glob("*.json"))]
    nuevas = [(json.loads(f.read_text(encoding="utf-8")), rs1 / "outputs" / a.new_run, True)
              for f in sorted((rs1 / "references").glob("*.json"))]
    out, faltan = [], 0
    for ref, run, nueva in viejas + [x for x in nuevas if reparto.get(x[0]["dlc_key"]) == grupo]:
        carpeta = buscar_carpeta(ref, run) if run.is_dir() else None
        if carpeta is None:
            faltan += 1
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        out.append({"song": ref["song"], "new": nueva, "folder": carpeta, "xml": xml, "diag": diag, "ref": ref})
    return out, faltan


def afinacion_p(x):
    """A canciones_p song's bass tunings: (ours, the official one) as they sound, our offsets, the official offsets on our
    cents, and how it is wrong (N5's words; None if it is right)."""
    bajo, cents = afinacion_xml(x["xml"])
    of, cents_of = (list(x["ref"].get("tuning") or []) + [0] * 4)[:4], cents_de_referencia(x["ref"])
    nuestra, oficial = suenan(bajo, cents), suenan(of, cents_of)
    if nuestra == oficial:
        return nuestra, oficial, bajo, bajo, None
    alturas = [5 * n["string"] + n["fret"] + oficial[n["string"]] for n in x["ref"].get("notes") or []
               if n.get("string") in (0, 1, 2, 3) and n.get("fret") is not None]
    return nuestra, oficial, bajo, suenan(of, cents_of - cents), causa_n5([0], [1], nuestra, oficial, alturas)


def causa_p3(c, af, nuestra, oficial):
    """P3's cause (see P3_CAUSAS). af: diagnostico.json's afinacion; nuestra, oficial: the offsets of the four strings."""
    cuerdas = [e + o for e, o in zip(ESTANDAR, oficial)]
    nombre = next((n for n, cs, _ in c.AFINACIONES if list(cs) == cuerdas), None)
    if nombre is None:
        return "not listed"
    if any(x["afinacion"] == nombre for x in af.get("candidatas") or []):
        return "lost"
    if nuestra[0] <= oficial[0]:
        return "other"
    entre = {c._nombre_nota(p) for p in range(cuerdas[0], ESTANDAR[0] + nuestra[0])}
    oidas = {n for k in ("notas_mas_graves_pyin", "notas_mas_graves_finales") for n, v in (af.get(k) or {}).items() if v}
    return "few" if entre & oidas else "not heard"


def cmd_tuning(a):
    """P1 to P3: the bass's tuning against the official one (see P1_SEMILLA)."""
    import collections
    c = auto_cdlc()
    if a.stage == "p1":
        destino = DATOS / "rs1" / "split.json"
        if destino.exists():
            raise SystemExit(f"Already split: {destino}")
        refs = [json.loads(f.read_text(encoding="utf-8")) for f in sorted((DATOS / "rs1" / "references").glob("*.json"))]
        g = repartir_p1({r["dlc_key"]: list(r["tuning"]) for r in refs})
        destino.write_text(json.dumps(g, indent=1), encoding="utf-8")
        print(dict(collections.Counter(g.values())))
        return
    ver = a.group == "decide"
    base, faltan = canciones_p(a, a.group)
    filas = []
    for x in base:
        nuestra, oficial, bajo, of, mal = afinacion_p(x)
        filas.append({"song": x["song"], "new": x["new"], "ours": nuestra, "official": oficial, "wrong": mal, "_x": x, "_b": bajo, "_o": of})
    print("\n" + "-" * 100 + f"\n{a.stage.upper()}, written before the data ({a.group}: {len(base)} songs, {faltan} not processed)")
    malas = [f for f in filas if f["wrong"]]
    out = {"group": a.group, "songs_n": len(base), "missing": faltan, "wrong": len(malas)}
    if a.stage == "p2":
        for nombre, fs in (("old", [f for f in filas if not f["new"]]), ("new", [f for f in filas if f["new"]])):
            q = collections.Counter(f["wrong"] for f in fs if f["wrong"])
            especiales = [f for f in fs if any(f["official"])]
            out[nombre] = {"songs": len(fs), "wrong": sum(q.values()), "how": dict(q), "not_standard": len(especiales),
                           "not_standard_wrong": sum(bool(f["wrong"]) for f in especiales)}
            print(f"  {nombre}: {len(fs)} songs, {sum(q.values())} wrong {dict(q)}; official bass not in E standard: {len(especiales)}, "
                  f"{out[nombre]['not_standard_wrong']} of them wrong")
        if ver:
            for f in malas:
                print(f"    {f['song'][:46]:46} {'new' if f['new'] else 'old'}  ours {f['ours']}, official {f['official']}: {f['wrong']}")
            out["goes_on"] = len(malas) >= P2_MINIMO
            print(f"  Wrong: {len(malas)}; it takes {P2_MINIMO} -> " + ("GOES ON" if out["goes_on"] else "STOPS: too few to decide on"))
    else:
        if not ver:
            raise SystemExit("P3 only looks at the deciding songs.")
        causas, casos, fuera = dict.fromkeys(P3_CAUSAS, 0), [], []
        for f in malas:
            af = f["_x"]["diag"].get("afinacion") or {}
            elegida = next((list(cs) for n, cs, _ in c.AFINACIONES if n == af.get("elegida")), None)
            if elegida != [e + o for e, o in zip(ESTANDAR, f["_b"])]:
                fuera.append(f["song"])
                continue
            causa = causa_p3(c, af, f["_b"], f["_o"])
            causas[causa] += 1
            casos.append({"song": f["song"], "cause": causa, "ours": f["_b"], "official": f["_o"], "wrong": f["wrong"],
                          **{k: af.get(k) for k in ("nota_grave_repetida", "umbral_repeticiones", "notas_mas_graves_pyin",
                                                    "notas_mas_graves_finales", "candidatas")}})
        for y in casos:
            print(f"    {y['song'][:46]:46} {y['cause']}: ours {y['ours']}, official {y['official']}; lowest repeated {y['nota_grave_repetida']} "
                  f"(from {y['umbral_repeticiones']} times), pYIN {y['notas_mas_graves_pyin']}, final {y['notas_mas_graves_finales']}, "
                  + "; ".join(f"{z['afinacion']} {z['puntos']} ({z['notas_movidas_de_octava']} moved)" for z in y["candidatas"] or []))
        clara = next((k for k, v in causas.items() if casos and 2 * v >= len(casos)), None)
        print(f"  Causes: {causas}; left out: {fuera or 'none'}; clear: {clara or 'NONE'}")
        out.update(causes=causas, cases=casos, left_out=fuera, clear=clara)
    a.label = a.stage + ("" if ver else "-confirm")
    guardar_m(a, a.stage, out)


def intervalo_canciones(filas, cifra):
    """95 % interval of cifra(rows) over the songs (rows: one numeric row per song)."""
    v = np.array(filas, float)
    azar = np.random.default_rng(B2_SEMILLA)
    xs = [cifra(v[azar.integers(0, len(v), len(v))]) for _ in range(B2_VUELTAS)]
    return [round(float(x), 4) for x in np.nanpercentile(xs, [2.5, 97.5])]


def exigir_desarrollo(a, clave):
    """B2, G1 and G2 are measured in validation only if development passes."""
    if CONJUNTO == "dev":
        return
    try:
        pasa = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))[clave]["passes"]
    except (OSError, KeyError, ValueError):
        pasa = None
    if not pasa:
        raise SystemExit(f"{clave.upper()}: development " + ("hasn't been measured" if pasa is None else "doesn't pass")
                         + ": validation isn't measured.")


def afinacion_b2(c, carpeta, pad, notas):
    """B2's choice for a song of the run: (its analisis.json, MuScriptor's bass line as V4 writes it or None if it hardly has
    any, the four open strings to use). notas: MuScriptor's, in song time."""
    an = json.loads((Path(carpeta) / "analisis.json").read_text(encoding="utf-8"))
    q, _ = c.bajo_en_slots(c.bajo_de_muscriptor(notas), np.array(an["completo"], float) - pad, float(an.get("cents") or 0))
    if len(q) < J5B_MIN_NOTAS:
        return an, None, list(an["cuerdas"])
    diag = dict(c.DIAG)
    try:
        cuerdas = c.elegir_afinacion(q, [])[1]             # no pYIN notes: the rule reads those of the line
    finally:
        c.DIAG.clear()
        c.DIAG.update(diag)
    return an, q, [int(x) for x in cuerdas]


def cmd_muscriptor_b2(a):
    """B2: MuScriptor's bass with the tuning chosen from its own notes, against V4 as it is (see B2_PUERTA)."""
    import tempfile
    exigir_desarrollo(a, "b2")
    c = auto_cdlc()
    run = Path(a.run) if Path(a.run).is_dir() else DATOS / "outputs" / a.run
    ver = CONJUNTO == "dev" or VER_VALIDACION
    filas, fuera, errores = [], {"no MuScriptor cache": 0, "not in the run": 0, "no official bass notes": 0, "error": 0}, []
    for r in sorted(dir_refs().glob("*.json")):
        ref = json.loads(r.read_text(encoding="utf-8"))
        cache = DATOS / "guitar" / f"muscriptor-{a.model}" / nombre_archivo(ref["song"]) / "mix.json"
        carpeta = buscar_carpeta(ref, run)
        motivo = ("no MuScriptor cache" if not cache.exists() else
                  "not in the run" if carpeta is None or not (carpeta / "analisis.json").exists() else
                  "no official bass notes" if not ref.get("notes") else None)
        if motivo:
            fuera[motivo] += 1
            print(f"  skipped {ref['song']}: {motivo}", flush=True)
            continue
        try:
            _, xml, diag = carpeta_cancion(carpeta)
            pad = silencio_inicial(carpeta, diag)
            an, q, cuerdas = afinacion_b2(c, carpeta, pad, notas_muscriptor(None, cache, a.model))
            linea = q or [[int(n[0]), int(n[1]), int(n[2])] for n in an["tab"]]
            cents = afinacion_xml(xml)[1]
            of = suenan((list(ref.get("tuning") or []) + [0] * 4)[:4], cents_de_referencia(ref))
            medidas, afinaciones = {}, {"now": [int(x) for x in an["cuerdas"]], "new": cuerdas}
            with tempfile.TemporaryDirectory(prefix="auto-cdlc-b2-", ignore_cleanup_errors=True) as tmp:
                for v, cs in afinaciones.items():
                    if v == "new" and cs == afinaciones["now"]:
                        medidas[v] = medidas["now"]
                        continue
                    x, movidas, _ = reescribir_bajo(c, carpeta, Path(tmp) / v / carpeta.name, linea, cs)
                    medidas[v] = {**medir_xml_bajo(ref, x, pad, diag), "octave_moved": movidas}
                    assert afinacion_xml(x)[0] == [s - e for s, e in zip(cs, ESTANDAR)], "the XML has another tuning"
        except Exception as ex:                   # the song is left out of both sides
            fuera["error"] += 1
            errores.append(f"{type(ex).__name__}: {ex}"[:200])
            print(f"  skipped {ref['song']}: {errores[-1]}", flush=True)
            continue
        bien = {v: suenan([s - e for s, e in zip(cs, ESTANDAR)], cents) == of for v, cs in afinaciones.items()}
        filas.append({"song": ref["song"], "right": bien, "tuning": {v: [s - e for s, e in zip(cs, ESTANDAR)] for v, cs in
                                                                    afinaciones.items()},
                      "official": of, "few_notes": q is None,
                      **{v: {k: m[k] for k in (*J5B_COLUMNAS, "octave_moved")} for v, m in medidas.items()}})
    print("Left out: " + (", ".join(f"{k} {x}" for k, x in fuera.items() if x) or "none")
          + (f" ({' | '.join(sorted(set(errores)))})" if errores and ver else ""))
    if not filas:
        raise SystemExit("No song has both a MuScriptor cache and the bass run: run 'muscriptor' (muscriptor.bat) first.")
    n = len(filas)
    media = lambda v, k: round(float(np.mean([f[v][k] for f in filas if f[v][k] is not None])), 4)
    t = {v: {**{k: media(v, k) for k in J5B_COLUMNAS}, "wrong": sum(not f["right"][v] for f in filas),
             "octave_moved": sum(f[v]["octave_moved"] for f in filas)} for v in ("now", "new")}
    arregla = sum(f["right"]["new"] and not f["right"]["now"] for f in filas)
    estropea = sum(f["right"]["now"] and not f["right"]["new"] for f in filas)
    cambian = sum(f["tuning"]["new"] != f["tuning"]["now"] for f in filas)
    dif = [[f["new"]["score"] - f["now"]["score"]] for f in filas]
    sube = float(np.mean(dif))
    print("\n" + "-" * 100 + f"\nB2, written before the data ({n} songs): MuScriptor's bass, tuning chosen from its own notes, against V4 "
          "as it is")
    if ver:
        for f in filas:
            if f["tuning"]["new"] != f["tuning"]["now"] or not f["right"]["now"]:
                print(f"    {f['song'][:44]:44} now {f['tuning']['now']}, new {f['tuning']['new']}, sounds officially {f['official']}: "
                      f"{'right' if f['right']['now'] else 'wrong'} -> {'right' if f['right']['new'] else 'wrong'}; score "
                      f"{f['now']['score']} -> {f['new']['score']}")
    for v, nombre in (("now", "V4 as it is"), ("new", "its own tuning")):
        print(f"  {nombre:15} wrong tunings {t[v]['wrong']:>2}; score {t[v]['score']:.2f}, notes F {t[v]['notes_f']:.3f}, string/fret "
              f"{t[v]['string_fret']:.3f}, notes moved an octave {t[v]['octave_moved']}")
    inter = intervalo_canciones(dif, lambda x: x.mean())
    print(f"  Tunings changed {cambian}: put right {arregla}, spoiled {estropea}; score {sube:+.2f} {inter} "
          f"(up in {sum(x[0] > 1e-9 for x in dif)} songs, down in {sum(x[0] < -1e-9 for x in dif)})")
    p = B2_PUERTA[CONJUNTO]
    pasa = arregla >= p["right"] and estropea <= p["spoiled"] and sube >= -1e-9
    print(f"  Gate: {p['right']} or more put right, {p['spoiled']} spoiled at most, score not lower -> "
          + ("PASSES" if pasa else "DOES NOT PASS"))
    out = {"songs_n": n, "left_out": fuera, "changed": cambian, "put_right": arregla, "spoiled": estropea, "totals": t,
           "score_change": round(sube, 4), "score_interval": inter, "passes": pasa, "per_song": filas}
    confirmar_m(a, "b2", pasa, out)
    guardar_m(a, "b2", out)


def notas_g2(c, notas, beats, compases):
    """MuScriptor's notes G2 keeps: those of its guitar chords on the strong beats (see G2_PUERTA)."""
    import bisect
    fuerte = c.tiempos_fuertes([bisect.bisect_right(compases, x + 1e-3) - 1 for x in beats])
    grupos = []
    for n in sorted(x for x in notas if es_guitarra_musc(x)):
        if grupos and n[0] - grupos[-1][0][0] <= c.MUSC_JUNTAS_S:
            grupos[-1].append(n)
        else:
            grupos.append([n])
    mejor = {}
    for g in grupos:
        ps = sorted({n[2] for n in g})
        if len(ps) < 2 or (len(ps) == 2 and (ps[1] - ps[0]) % 12 not in (0, 5, 7)):
            continue
        t = g[0][0]
        i = bisect.bisect_right(beats, t) - 1
        if not 0 <= i < len(beats) - 1:
            continue
        dieciseisavo = int(np.floor(4 * (t - beats[i]) / (beats[i + 1] - beats[i]) + 0.5))
        if dieciseisavo not in (0, 4):
            continue
        k = i + dieciseisavo // 4
        if fuerte[k] and (k not in mejor or abs(t - beats[k]) < abs(mejor[k][0][0] - beats[k])):
            mejor[k] = g
    return sorted(n for g in mejor.values() for n in g)


def medir_par_m(c, base, cambio):
    """Every canciones_m song's guitar as the program writes it ('now') and changed ('new'): {mode: medir_modos_m's rows}.
    cambio(song) -> (MuScriptor's notes to write, the bass's four offsets to copy or None for its own)."""
    import tempfile
    out, copiada = {"now": [], "new": []}, c.afinacion_guitarra
    with tempfile.TemporaryDirectory(prefix="banco-g-") as tmp:
        ruta = Path(tmp) / "g.xml"
        for x in base:
            oficiales = [notas_escritas(g, 0.0) for g in guitarras_oficiales(x["ref"]).values()]
            oidas = [n for n in x["notes"] if es_guitarra_musc(n)]
            for v in out:
                notas, offsets = cambio(x) if v == "new" else (x["notes"], None)
                try:
                    if offsets is not None:
                        c.afinacion_guitarra = lambda _, o=offsets: copiada(o)
                    fila, _ = guitarra_del_programa(c, {**x, "notes": notas}, ruta)
                finally:
                    c.afinacion_guitarra = copiada
                nuestras = notas_escritas(ruta, x["pad"])
                raiz = ET.parse(ruta).getroot()
                out[v].append({"song": x["song"], "row": fila, "m0": cuentas_m0(oficiales, nuestras, oidas),
                               "play": tocabilidad_xml(ruta), "tuning": leer_guitarra(ruta, x["pad"])["afinacion"],
                               "single": sum(len(_hijos(nv, "notes")) for nv in _hijos(raiz, "levels"))})
    return out


def cifras_g(filas):
    """{mode: resumen_modo_m's figures and the precision} of medir_par_m's rows, on the gate songs of today's guitar."""
    puerta = puerta_de(filas["now"])
    t = {v: resumen_modo_m(fs, puerta) for v, fs in filas.items()}
    for v, x in t.items():
        x["precision"] = round(x["m0"]["written_right"] / x["m0"]["written"], 4) if x["m0"]["written"] else 0.0
        x["single"] = sum(f["single"] for f in filas[v])
    return t, puerta


def intervalos_g(filas, puerta):
    """95 % intervals of new - now for position, precision, score and ch_f."""
    cuenta = lambda arriba, abajo: [[f["m0"][k] for f in (x, y) for k in (arriba, abajo)] for x, y in zip(filas["now"], filas["new"])]
    parte = lambda v: v[:, 2].sum() / max(v[:, 3].sum(), 1) - v[:, 0].sum() / max(v[:, 1].sum(), 1)
    nota = [[y["row"]["score"] - x["row"]["score"]] for x, y in zip(filas["now"], filas["new"])
            if x["row"]["score"] is not None and y["row"]["score"] is not None]
    acordes = [[z for f in (x["row"], y["row"]) for z in ((f.get("ch_type") or 0) * f["chord_beats"], f["chord_beats"],
                                                         (f.get("ch_prec") or 0) * f["est_chord_beats"], f["est_chord_beats"])]
               for x, y in zip(filas["now"], filas["new"]) if x["song"] in puerta]

    def ch_f(v):
        s, out = v.sum(axis=0), []
        for k in (0, 4):
            tipo, prec = s[k] / max(s[k + 1], 1), s[k + 2] / max(s[k + 3], 1)
            out.append(2 * tipo * prec / (tipo + prec) if tipo + prec else 0.0)
        return out[1] - out[0]
    return {"position": intervalo_canciones(cuenta("same_place", "found"), parte),
            "precision": intervalo_canciones(cuenta("written_right", "written"), parte),
            "score": intervalo_canciones(nota, lambda v: v.mean()) if nota else None,
            "ch_f": intervalo_canciones(acordes, ch_f) if acordes else None}


def tabla_g(t, inter):
    pc = lambda x: "-" if x is None else f"{x:.1%}"
    print(f"  {'':22} {'now':>10} {'new':>10}   95 % interval of the change")
    for nombre, f, clave in (("right of the written", lambda x: pc(x["precision"]), "precision"),
                             ("same string and fret", lambda x: pc(x["m0"]["position"]), "position"),
                             ("ch_f", lambda x: f"{x['ch_f']:.4f}", "ch_f"), ("guitar score", lambda x: f"{x['score']}", "score"),
                             ("jumps per minute", lambda x: f"{x['jumps_min']}", None),
                             ("notes written", lambda x: f"{x['m0']['written']}", None),
                             ("single notes", lambda x: f"{x['single']}", None),
                             ("official notes we have", lambda x: f"{x['m0']['found']}", None),
                             ("impossible barres", lambda x: f"{x['bad_barres']}", None)):
        print(f"  {nombre:22} {f(t['now']):>10} {f(t['new']):>10}   {inter.get(clave) or ''}")


def cmd_muscriptor_g1(a):
    """G1: the MuScriptor guitar on B2's bass tuning (see G1_POSICION)."""
    try:
        b2 = json.loads((DATOS / "results" / "b2-validation.json").read_text(encoding="utf-8"))["b2"].get("confirmed")
    except (OSError, KeyError, ValueError):
        b2 = None
    if not b2:
        raise SystemExit("G1 is only measured if B2 is confirmed in validation.")
    exigir_desarrollo(a, "g1")
    c = auto_cdlc()
    base, faltan = canciones_m(a)

    def cambio(x):
        cuerdas = afinacion_b2(c, x["folder"], x["pad"], x["notes"])[2]
        return x["notes"], [s - e for s, e in zip(cuerdas, ESTANDAR)]
    filas = medir_par_m(c, base, cambio)
    t, puerta = cifras_g(filas)
    inter = intervalos_g(filas, puerta)
    cambian = sum(x["tuning"] != y["tuning"] for x, y in zip(filas["now"], filas["new"]))
    print("\n" + "-" * 100 + f"\nG1, written before the data ({len(base)} songs, {faltan} left out): the guitar on B2's tuning; {cambian} change")
    tabla_g(t, inter)
    minimo = 0.0 if CONJUNTO == "dev" else G1_POSICION
    sube, nota = t["new"]["m0"]["position"] - t["now"]["m0"]["position"], t["new"]["score"] - t["now"]["score"]
    pasa = sube >= minimo - 1e-9 and nota >= -1e-9
    print(f"  Gate: position {'not lower' if not minimo else f'{minimo:.0%} or more higher'} ({sube:+.1%}), score not lower ({nota:+.2f}) -> "
          + ("PASSES" if pasa else "DOES NOT PASS"))
    out = {"songs_n": len(base), "skipped": faltan, "changed": cambian, **t, "intervals": inter, "passes": pasa}
    confirmar_m(a, "g1", pasa, out)
    guardar_m(a, "g1", out)


def cmd_muscriptor_g2(a):
    """G2: only MuScriptor's chords on the strong beats, against the guitar as it is (see G2_PUERTA)."""
    exigir_desarrollo(a, "g2")
    c = auto_cdlc()
    base, faltan = canciones_m(a)
    filas = medir_par_m(c, base, lambda x: (notas_g2(c, x["notes"], x["beats"], leer_xml(x["xml"], x["pad"])[1]), None))
    t, puerta = cifras_g(filas)
    inter = intervalos_g(filas, puerta)
    print("\n" + "-" * 100 + f"\nG2, written before the data ({len(base)} songs, {faltan} left out): only the chords on the strong beats")
    tabla_g(t, inter)
    if CONJUNTO == "dev" or VER_VALIDACION:
        print(f"    {'song':40} right of the written, now and new; notes written")
        for x, y in zip(filas["now"], filas["new"]):
            pr = [f["m0"]["written_right"] / max(f["m0"]["written"], 1) for f in (x, y)]
            print(f"    {x['song'][:40]:40} {pr[0]:6.1%} {pr[1]:6.1%}   {x['m0']['written']} -> {y['m0']['written']}")
    now, new, p = t["now"], t["new"], G2_PUERTA
    acordes = new["ch_f"] - now["ch_f"] >= -p["ch_f_baja"] - 1e-9
    if CONJUNTO == "dev":
        pasa = new["precision"] >= p["precision"] - 1e-9 and acordes and new["jumps_min"] <= now["jumps_min"] + 1e-9
        texto = f"right {p['precision']:.0%} or more, ch_f down {p['ch_f_baja']} at most, jumps per minute not higher"
    else:
        pasa = new["precision"] - now["precision"] >= p["precision_val"] - 1e-9 and acordes
        texto = f"right up {p['precision_val']:.0%} or more, ch_f down {p['ch_f_baja']} at most"
    deja = now["m0"]["found"] - new["m0"]["found"]
    print(f"  Official notes no longer played: {deja} of the {now['m0']['found']} we have today ({now['m0']['official']} official)")
    print(f"  Gate: {texto} -> " + ("PASSES" if pasa else "DOES NOT PASS"))
    out = {"songs_n": len(base), "skipped": faltan, **t, "intervals": inter, "official_lost": deja, "passes": pasa}
    if CONJUNTO == "dev":
        out["per_song"] = [{"song": x["song"], "now": x["m0"], "new": y["m0"], "jumps": [x["play"]["jumps"], y["play"]["jumps"]]}
                           for x, y in zip(filas["now"], filas["new"])]
    confirmar_m(a, "g2", pasa, out)
    guardar_m(a, "g2", out)


def notas_dettato(audio, cache):
    """Dettato's notes of an audio file [(start, end, MIDI pitch, instrument)], run once in its own environment (the folder
    AUTO_CDLC_DETTATO, by default 'dettato' next to auto-cdlc's: .venv and modelos) and kept in cache."""
    if not cache.exists():
        carpeta = Path(os.environ.get("AUTO_CDLC_DETTATO") or RAIZ.parent / "dettato")
        python = next((x for x in (carpeta / ".venv" / "Scripts" / "python.exe", carpeta / ".venv" / "bin" / "python") if x.exists()),
                      None)
        if python is None:
            raise RuntimeError(f"Dettato isn't in {carpeta} (.venv with dettato=={DETTATO_VERSION})")
        cache.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([str(python), str(AQUI / "notas_dettato.py"), str(audio), str(cache)], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0),
                           env={**os.environ, "HF_HOME": str(carpeta / "modelos"), "HF_HUB_OFFLINE": "1", "PYTHONUTF8": "1"})
        if r.returncode != 0 or not cache.exists():
            raise RuntimeError("Dettato failed: " + " | ".join((r.stderr or r.stdout or "").strip().splitlines()[-4:])[-700:])
    d = json.loads(cache.read_text(encoding="utf-8"))
    if d["version"] != DETTATO_VERSION:
        raise RuntimeError(f"{cache} is from Dettato {d['version']}, not {DETTATO_VERSION}")
    return [(float(t0), float(t1), int(p), str(i)) for t0, t1, p, _, i in d["notes"]]


def cache_d1(variante, nombre):
    return DATOS / "guitar" / f"dettato-{variante.lower()}" / nombre / f"{D1_VARIANTES[variante]}.json"


def guitarra_d1(variante, notas):
    """Dettato's guitar notes in a variant, named as MuScriptor names a guitar (see D1)."""
    return [(*n[:3], "guitar") for n in notas if variante == "B" or es_guitarra_musc(n)]


def oido_d1(oficiales, oidas):
    """The notes as heard against the official ones (M0's matching): counts, and the delays (s) of the same pitch within 150 ms."""
    unicas = {(round(n[0], 2), n[1]) for notas in oficiales for n in notas}
    por_tono = {}
    for t, p in unicas:
        por_tono.setdefault(p, []).append(t)
    en_of, en_oidas = buscador_notas([n for notas in oficiales for n in notas]), buscador_notas([(n[0], n[2]) for n in oidas])
    cerca = [min((n[0] - t for t in por_tono.get(n[2], ())), key=abs, default=9.0) for n in oidas]
    return {"heard": len(oidas), "heard_right": sum(bool(en_of(n[0], n[2])) for n in oidas), "official": len(unicas),
            "official_heard": sum(bool(en_oidas(t, p)) for t, p in unicas), "delays": [round(x, 4) for x in cerca if abs(x) <= 0.15]}


def notas_riley(audio, cache, modelo="guitar-gaps.pth", sha=None, instrumento="guitar"):
    """Riley's guitar notes of an audio file [(start, end, MIDI pitch, "guitar")], run once in its own environment (the folder
    AUTO_CDLC_RILEY, by default 'riley' next to auto-cdlc's: .venv and modelos/guitar-gaps.pth) and kept in cache. Or the bass's, with
    FiloBass's model (Q15)."""
    sha, nombre_modelo = sha or RILEY_SHA256, modelo
    if not cache.exists():
        carpeta = Path(os.environ.get("AUTO_CDLC_RILEY") or RAIZ.parent / "riley")
        python = next((x for x in (carpeta / ".venv" / "Scripts" / "python.exe", carpeta / ".venv" / "bin" / "python") if x.exists()),
                      None)
        modelo = carpeta / "modelos" / nombre_modelo
        if python is None or not modelo.exists():
            raise RuntimeError(f"Riley isn't in {carpeta} (.venv with piano-transcription-inference, and {modelo.name} in modelos)")
        cache.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([str(python), str(AQUI / "notas_riley.py"), str(audio), str(modelo), str(cache), instrumento], capture_output=True,
                           text=True, encoding="utf-8", errors="replace", env={**os.environ, "PYTHONUTF8": "1"},
                           creationflags=getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0))
        if r.returncode != 0 or not cache.exists():
            raise RuntimeError("Riley failed: " + " | ".join((r.stderr or r.stdout or "").strip().splitlines()[-4:])[-700:])
    d = json.loads(cache.read_text(encoding="utf-8"))
    if d["version"] != sha:
        raise RuntimeError(f"{cache} is from another model ({d['version'][:12]}), not {nombre_modelo}")
    return [(float(t0), float(t1), int(p), str(i)) for t0, t1, p, _, i in d["notes"]]


def cache_r1(variante, nombre):
    return DATOS / "guitar" / "riley" / nombre / f"{R1_VARIANTES[variante]}.json"


def cifras_oido_d1(cuentas):
    s = {k: sum(q[k] for q in cuentas) for k in ("heard", "heard_right", "official", "official_heard")}
    p, r = s["heard_right"] / max(s["heard"], 1), s["official_heard"] / max(s["official"], 1)
    retrasos = [x for q in cuentas for x in q["delays"]]
    return {**s, "right": round(p, 4), "found": round(r, 4), "f": round(2 * p * r / (p + r), 4) if p + r else 0.0,
            "delay_ms": round(1000 * float(np.median(retrasos)), 1) if retrasos else None}


def acuerdo_d1(oficiales, guitarra, dettato):
    """MuScriptor's guitar notes, [(right?, agreed by Dettato?)] (see D1)."""
    en_of = buscador_notas([n for notas in oficiales for n in notas])
    en_de = buscador_notas([(n[0], n[2]) for n in dettato])
    return [(bool(en_of(n[0], int(n[2]))), bool(en_de(n[0], int(n[2])))) for n in guitarra]


def cifras_acuerdo_d1(canciones):
    """The double check over [per song: acuerdo_d1's pairs]: the mean AUC, and what the agreed notes are."""
    d = auc_por_cancion([([float(a) for b, a in ps if b], [float(a) for b, a in ps if not b]) for ps in canciones],
                        D1_PUERTA["min"], D1_PUERTA["songs"], D1_PUERTA["auc"])
    todas = [x for ps in canciones for x in ps]
    bien, juntas = sum(b for b, _ in todas), [b for b, a in todas if a]
    return {**d, "notes": len(todas), "right_now": round(bien / max(len(todas), 1), 4), "agreed": len(juntas),
            "right_agreed": round(sum(juntas) / max(len(juntas), 1), 4), "right_lost": round(1 - sum(juntas) / max(bien, 1), 4)}


def decidir_d1(tot, acuerdo):
    """D1's decision from {now, A, B: total_m's figures} and {A, B: cifras_acuerdo_d1's}."""
    sola = max(acuerdo, key=lambda v: (tot[v]["score"], v == "A"))
    doble = max(acuerdo, key=lambda v: (acuerdo[v]["auc"] or 0.0, v == "A"))
    pasa = (tot[sola]["score"] - tot["now"]["score"] >= D1_PUERTA["score"] - 1e-9
            and tot[sola]["ch_f"] - tot["now"]["ch_f"] >= -D1_PUERTA["ch_f_baja"] - 1e-9)
    return {"alone": {"variant": sola, "passes": pasa}, "double": {"variant": doble, "passes": acuerdo[doble]["separates"]},
            "passes": pasa or acuerdo[doble]["separates"]}


def cmd_muscriptor_d1(a):
    """D1: Dettato on the mix (A) or on the guitar stem (B), alone and as a second opinion on MuScriptor's guitar (see D1_PUERTA)."""
    piloto_oido(a, "d1", "Dettato", D1_VARIANTES, notas_dettato, cache_d1, 4.0, "A = Dettato on the mix, B = on the guitar stem")


def cmd_muscriptor_r1(a):
    """R1: Riley's guitar model on the guitar stem, alone and as a second opinion on MuScriptor's guitar (see R1_VARIANTES)."""
    piloto_oido(a, "r1", "Riley", R1_VARIANTES, notas_riley, cache_r1, 0.5, "R = Riley on the guitar stem")


def piloto_oido(a, etapa, nombre, variantes, notas_de, cache_de, ritmo, que):
    """D1's pilot with another ear: notas_de(audio, cache) hears each of its variants ({name: "mix" or a stem}), ritmo minutes a minute."""
    if CONJUNTO != "dev":
        raise SystemExit(f"{etapa.upper()} is a pilot on six development songs: it isn't measured in validation.")
    c = auto_cdlc()
    base, _ = canciones_m(a)
    base = sorted((x for x in base if x["song"] in D1_CANCIONES), key=lambda x: x["beats"][-1])
    if len(base) != len(D1_CANCIONES):
        raise SystemExit(f"The pilot needs its {len(D1_CANCIONES)} songs; found: {[x['song'] for x in base]}")
    pendientes = [(x, v) for x in base for v in variantes if not cache_de(v, x["name"]).exists()]
    minutos = sum(x["beats"][-1] for x, _ in pendientes) / 60
    print(f"{etapa.upper()}, {len(base)} songs, {nombre} on CPU; {len(pendientes)} transcriptions missing, {minutos:.0f} minutes of "
          f"music, about {minutos * ritmo / 60:.1f} h (at {ritmo:g} minutes a minute)", flush=True)
    if a.plan:
        return
    fallos = 0
    for x, v in pendientes:
        t0 = time.time()
        try:
            audio = dir_audio() / f"{x['name']}.ogg"
            wav = audio if variantes[v] == "mix" else stem_guitarra(c, audio, DATOS / "stems", variantes[v])
            notas_de(wav, cache_de(v, x["name"]))
            print(f"  {time.strftime('%H:%M')} {x['song']}: {v} {time.time() - t0:.0f} s", flush=True)
        except Exception as ex:
            fallos += 1
            print(f"  {time.strftime('%H:%M')} {x['song']}: {v} FAILED: {type(ex).__name__}: {ex}", flush=True)
    if fallos:
        raise SystemExit(f"{fallos} transcriptions failed: nothing is decided. The same command goes on where it stopped.")
    oficiales = [[notas_escritas(g, 0.0) for g in guitarras_oficiales(x["ref"]).values()] for x in base]
    crudas = {v: [notas_de(None, cache_de(v, x["name"])) for x in base] for v in variantes}
    guitarras = {"now": [[n for n in x["notes"] if es_guitarra_musc(n)] for x in base],
                 **{v: [guitarra_d1(v, ns) for ns in crudas[v]] for v in variantes}}
    filas = {v: medir_modos_m(c, [{**x, "notes": g} for x, g in zip(base, gs)], {"program": None})["program"]
             for v, gs in guitarras.items()}
    puerta = puerta_de(filas["now"])
    tot = {v: resumen_modo_m(fs, puerta) for v, fs in filas.items()}
    oido = {v: [oido_d1(of, g) for of, g in zip(oficiales, gs)] for v, gs in guitarras.items()}
    pares = {v: [acuerdo_d1(of, g, ns) for of, g, ns in zip(oficiales, guitarras["now"], crudas[v])] for v in variantes}
    acuerdo = {v: cifras_acuerdo_d1(ps) for v, ps in pares.items()}
    print("\n" + "-" * 100 + f"\n{etapa.upper()}, written before the data ({len(base)} songs, {len(puerta)} gate songs): now = MuScriptor {a.model}, "
          + que)
    print(f"  {'guitar score':44} " + " ".join(f"{v:>7}" for v in filas))
    for k, x in enumerate(base):
        print(f"  {x['song'][:44]:44} " + " ".join(f"{fs[k]['row']['score']:7.1f}" for fs in filas.values()))
    for v, t in tot.items():
        o = cifras_oido_d1(oido[v])
        esc = t["m0"]["written_right"] / max(t["m0"]["written"], 1)
        print(f"  {v:4} score {t['score']:6.2f} ({t['score'] - tot['now']['score']:+.2f})  ch_f {t['ch_f']:.4f} "
              f"({t['ch_f'] - tot['now']['ch_f']:+.4f})  | written {t['m0']['written']}, right {esc:.1%}\n"
              f"       heard {o['heard']}, right {o['right']:.1%}; official notes heard {o['found']:.1%} of {o['official']}; F {o['f']:.3f}; "
              f"median delay {o['delay_ms']} ms")
    print("  Double check, MuScriptor's guitar notes:")
    for v, d in acuerdo.items():
        print(f"  {v:4} {texto_auc(d)}\n       right {d['right_now']:.1%} of {d['notes']} now -> {d['right_agreed']:.1%} of the {d['agreed']} "
              f"agreed; {d['right_lost']:.1%} of the right ones lost")
    dec = decidir_d1(tot, acuerdo)
    print(f"  Alone, best {dec['alone']['variant']}: score +{D1_PUERTA['score']} or more, ch_f down {D1_PUERTA['ch_f_baja']} at most -> "
          + ("PASSES" if dec["alone"]["passes"] else "DOES NOT PASS"))
    print(f"  Double check, best {dec['double']['variant']}: AUC {D1_PUERTA['auc']} or more -> "
          + ("PASSES" if dec["double"]["passes"] else "DOES NOT PASS"))
    print("  " + ("The other 14 development songs, with what passed (not turned on)" if dec["passes"] else
                  f"Neither passes: {nombre} closes for the guitar"))
    por = {v: [{"song": x["song"], "score": f["row"]["score"], "m0": f["m0"], "heard": {k: z for k, z in o.items() if k != "delays"}}
               for x, f, o in zip(base, filas[v], oido[v])] for v in filas}
    guardar_m(a, etapa, {"songs_n": len(base), "totals": tot, "heard": {v: cifras_oido_d1(o) for v, o in oido.items()},
                        "double": acuerdo, "double_songs": {v: [cifras_acuerdo_d1([p]) for p in ps] for v, ps in pares.items()},
                        "decision": dec, "passes": dec["passes"], "per_song": por})


def notas_s1(notas, riley):
    """MuScriptor's guitar notes that Riley hears too (see S1_HUECO_S)."""
    oye = buscador_notas([(n[0], n[2]) for n in riley])
    return [n for n in notas if es_guitarra_musc(n) and oye(n[0], int(n[2]))]


def huecos_s1(oficiales, notas):
    """(official notes with none of these notes within S1_HUECO_S seconds, official notes)."""
    import bisect
    unicas, ts = {(round(n[0], 2), n[1]) for ns in oficiales for n in ns}, sorted(n[0] for n in notas)
    lejos = lambda t: bisect.bisect_left(ts, t - S1_HUECO_S) == bisect.bisect_right(ts, t + S1_HUECO_S)
    return sum(lejos(t) for t, _ in unicas), len(unicas)


def cmd_muscriptor_s1(a):
    """S1: only the guitar notes MuScriptor and Riley agree on, against the guitar as it is (see S1_HUECO_S)."""
    exigir_desarrollo(a, "s1")
    c = auto_cdlc()
    base, faltan = canciones_m(a)
    base = [x for x in base if x["song"] not in D1_CANCIONES]                  # where the idea comes from
    pendientes = [x for x in base if not cache_r1("R", x["name"]).exists()]
    minutos = sum(x["beats"][-1] for x in pendientes) / 60
    print(f"S1, {len(base)} songs; Riley is missing on {len(pendientes)}, {minutos:.0f} minutes of music, about {minutos * 0.65:.0f} "
          "minutes on CPU", flush=True)
    if a.plan:
        return
    fallos, ver = 0, CONJUNTO == "dev" or VER_VALIDACION
    for k, x in enumerate(pendientes):
        t0, nombre = time.time(), x["song"] if ver else f"song {k + 1}"
        try:
            notas_riley(stem_guitarra(c, dir_audio() / f"{x['name']}.ogg", DATOS / "stems", R1_VARIANTES["R"]), cache_r1("R", x["name"]))
            print(f"  {time.strftime('%H:%M')} {nombre}: {time.time() - t0:.0f} s", flush=True)
        except Exception as ex:
            fallos += 1
            print(f"  {time.strftime('%H:%M')} {nombre}: FAILED: {type(ex).__name__}" + (f": {ex}" if ver else ""), flush=True)
    if fallos:
        raise SystemExit(f"{fallos} transcriptions failed: nothing is decided. The same command goes on where it stopped.")
    quedan = {x["song"]: notas_s1(x["notes"], notas_riley(None, cache_r1("R", x["name"]))) for x in base}
    filas = medir_par_m(c, base, lambda x: (quedan[x["song"]], None))
    t, puerta = cifras_g(filas)
    inter = intervalos_g(filas, puerta)
    print("\n" + "-" * 100 + f"\nS1, written before the data ({len(base)} songs, {faltan} left out): only the notes Riley hears too")
    tabla_g(t, inter)
    oficiales = [[notas_escritas(g, 0.0) for g in guitarras_oficiales(x["ref"]).values()] for x in base]
    huecos = {v: np.sum([huecos_s1(of, ns) for of, ns in zip(oficiales, gs)], axis=0).tolist() for v, gs in
              {"now": [[n for n in x["notes"] if es_guitarra_musc(n)] for x in base], "new": [quedan[x["song"]] for x in base]}.items()}
    print("  Official notes in a gap: " + " -> ".join(f"{h[0] / max(h[1], 1):.1%}" for h in huecos.values()))
    if ver:
        print(f"    {'song':40} right of the written, now and new; notes written; guitar score")
        for x, y in zip(filas["now"], filas["new"]):
            pr = [f["m0"]["written_right"] / max(f["m0"]["written"], 1) for f in (x, y)]
            print(f"    {x['song'][:40]:40} {pr[0]:6.1%} {pr[1]:6.1%}   {x['m0']['written']} -> {y['m0']['written']}   "
                  f"{x['row']['score']} -> {y['row']['score']}")
    now, new, p = t["now"], t["new"], G2_PUERTA
    acordes = new["ch_f"] - now["ch_f"] >= -p["ch_f_baja"] - 1e-9
    if CONJUNTO == "dev":
        pasa = new["precision"] >= p["precision"] - 1e-9 and acordes and new["jumps_min"] <= now["jumps_min"] + 1e-9
        texto = f"right {p['precision']:.0%} or more, ch_f down {p['ch_f_baja']} at most, jumps per minute not higher"
    else:
        pasa = new["precision"] - now["precision"] >= p["precision_val"] - 1e-9 and acordes
        texto = f"right up {p['precision_val']:.0%} or more, ch_f down {p['ch_f_baja']} at most"
    deja = now["m0"]["found"] - new["m0"]["found"]
    print(f"  Official notes no longer played: {deja} of the {now['m0']['found']} we have today ({now['m0']['official']} official)")
    print(f"  Gate: {texto} -> " + ("PASSES" if pasa else "DOES NOT PASS"))
    out = {"songs_n": len(base), "skipped": faltan, **t, "intervals": inter, "official_lost": deja, "gaps": huecos, "passes": pasa}
    if CONJUNTO == "dev":
        out["per_song"] = [{"song": x["song"], "now": x["m0"], "new": y["m0"], "score": [x["row"]["score"], y["row"]["score"]],
                            "jumps": [x["play"]["jumps"], y["play"]["jumps"]]} for x, y in zip(filas["now"], filas["new"])]
    confirmar_m(a, "s1", pasa, out)
    guardar_m(a, "s1", out)


def pares_medir(ref, est, desvio):
    """(the written notes medir counts, its one-to-one pairs of right notes [(official, written)]). desvio: our cents minus the
    reference's, in semitones."""
    rn = ref["notes"]
    est = [n for n in est if rn and rn[0]["t"] - 1.0 <= n["t"] <= rn[-1]["t"] + 1.0]
    return est, emparejar(rn, est, TOL_NOTA, lambda r, e: ("dead" in r["techniques"] and "dead" in e["techniques"])
                          or abs(e["midi"] + desvio - r["midi"]) < 0.5)


def silencios_q1(q, rejilla, minimo=None):
    """The stretches [(start slot, end slot)] of Q1_CALLA_S seconds or more in which no note of the line q sounds."""
    c, n_slots = auto_cdlc(), 4 * (len(rejilla) - 1 - 4)
    bordes = [(x[1], y[0]) for x, y in zip([[0, 0, 0]] + q, q + [[n_slots, n_slots, 0]])]
    t = lambda s: c.tiempo_de_slot(rejilla, s)
    return [(a, z) for a, z in bordes if z > a and t(z) - t(a) >= (Q1_CALLA_S if minimo is None else minimo) - 1e-9]


def dos_oidos_q1(q, nuestras, rejilla):
    """V5: (MuScriptor's line q with our notes where it is quiet, the start slots of ours that went in)."""
    out, puestas = [list(n) for n in q], set()
    for a, z in silencios_q1(q, rejilla):
        for n in nuestras:
            if a <= n[0] < z:
                out.append([int(n[0]), min(int(n[1]), z), int(n[2])])
                puestas.add(int(n[0]))
    return sorted(out), puestas


def cuentas_q1(ref, v4, v5, t_puestas, desvio):
    """Q1's counts of a song from the notes written by V4 and V5 (leer_xml) and the times of the filling ones."""
    lejos = lambda ns: [not any(abs(n["t"] - r["t"]) <= S1_HUECO_S for n in ns) for r in ref["notes"]]
    hueco, sigue = lejos(v4), lejos(v5)
    dentro, pares = pares_medir(ref, v5, desvio)
    es_relleno = lambda n: any(abs(n["t"] - t) <= 0.01 for t in t_puestas)
    relleno = {j for j, n in enumerate(dentro) if es_relleno(n)}
    return {"official": len(hueco), "gap": sum(hueco), "gap_after": sum(sigue), "recovered": sum(hueco[i] for i, _ in pares),
            "filled": len(relleno), "filled_right": sum(j in relleno for _, j in pares),
            "filled_outside": sum(es_relleno(n) for n in v5) - len(relleno)}


def salida_q1(c, carpeta):
    """In how many songs of an output folder with MuScriptor's notes V5 would write something: totals only, nothing is changed."""
    con = tramos = notas = mirar = 0
    for f in sorted(Path(carpeta).glob(f"*/{c.SUFIJO_MUSCRIPTOR}")):
        try:
            an = json.loads((f.parent / "analisis.json").read_text(encoding="utf-8"))
            nuestras = an if an.get("bajo_notas", "own") == "own" else an.get("bajo_otro") or {}
            rejilla = np.array(an["completo"], float)
            q, _ = c.bajo_en_slots(c.bajo_de_muscriptor(notas_muscriptor(None, f, "small")), rejilla, float(an.get("cents") or 0))
            tab = [n[:3] for n in nuestras["tab"]]
        except (OSError, KeyError, ValueError):
            continue
        mirar += 1
        llenos = [(a, z) for a, z in silencios_q1(q, rejilla) if any(a <= n[0] < z for n in tab)]
        con, tramos, notas = con + bool(llenos), tramos + len(llenos), notas + len(dos_oidos_q1(q, tab, rejilla)[1])
    return {"songs": mirar, "with_gaps": con, "gaps": tramos, "notes": notas}


def cmd_muscriptor_q1(a):
    """Q1: MuScriptor's bass with our notes where it goes quiet, against MuScriptor's alone (see Q1_PUERTA)."""
    import tempfile
    exigir_desarrollo(a, "q1")
    c = auto_cdlc()
    run = Path(a.run) if Path(a.run).is_dir() else DATOS / "outputs" / a.run
    filas, fuera = [], 0
    for r in sorted(dir_refs().glob("*.json")):
        ref = json.loads(r.read_text(encoding="utf-8"))
        cache = DATOS / "guitar" / f"muscriptor-{a.model}" / nombre_archivo(ref["song"]) / "mix.json"
        carpeta = buscar_carpeta(ref, run)
        if not cache.exists() or carpeta is None or not ref.get("notes"):
            fuera += 1
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        pad = silencio_inicial(carpeta, diag)
        an = json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
        cents, rejilla = float(an.get("cents") or 0), np.array(an["completo"], float) - pad
        nuestras = [[int(x) for x in n[:3]] for n in an["tab"]]
        q4, _ = c.bajo_en_slots(c.bajo_de_muscriptor(notas_muscriptor(None, cache, a.model)), rejilla, cents)
        if len(q4) < J5B_MIN_NOTAS:
            q4, q5, puestas = nuestras, nuestras, set()
        else:
            q5, puestas = dos_oidos_q1(q4, nuestras, rejilla)
        medidas, notas = {}, {}
        with tempfile.TemporaryDirectory(prefix="auto-cdlc-q1-", ignore_cleanup_errors=True) as tmp:
            for v, q in (("V4", q4), ("V5", q5)):
                x, _, _ = reescribir_bajo(c, carpeta, Path(tmp) / v / carpeta.name, q)
                medidas[v], notas[v] = medir_xml_bajo(ref, x, pad, diag), leer_xml(x, pad)[0]
                suyos = afinacion_xml(x)[1]
        cuenta = cuentas_q1(ref, notas["V4"], notas["V5"], [c.tiempo_de_slot(rejilla, s) for s in puestas],
                            (suyos - cents_de_referencia(ref)) / 100.0)
        filas.append({"song": ref["song"], **cuenta, **{v: {k: m[k] for k in J5B_COLUMNAS} for v, m in medidas.items()}})
    suma = {k: sum(f[k] for f in filas) for k in ("official", "gap", "gap_after", "recovered", "filled", "filled_right", "filled_outside")}
    parte = lambda n, d: round(n / d, 4) if d else None
    media = {v: {k: round(float(np.mean([f[v][k] for f in filas if f[v][k] is not None])), 4) for k in J5B_COLUMNAS} for v in ("V4", "V5")}
    en_hueco = parte(suma["gap"], suma["official"])
    recupera, buenas = parte(suma["recovered"], suma["gap"]), parte(suma["filled_right"], suma["filled"])
    cambio = media["V5"]["score"] - media["V4"]["score"]
    razon = lambda k, n: intervalo_canciones([[f[k], f[n]] for f in filas], lambda v: v[:, 0].sum() / v[:, 1].sum() if v[:, 1].sum() else np.nan)
    inter = {"gap": razon("gap", "official"), "recovered": razon("recovered", "gap") if suma["gap"] else None,
             "right": razon("filled_right", "filled") if suma["filled"] else None,
             "score": intervalo_canciones([[f["V5"]["score"] - f["V4"]["score"]] for f in filas], lambda v: v.mean())}
    juez, p = en_hueco is not None and en_hueco >= Q1_JUEZ, Q1_PUERTA
    pct = lambda x: "-" if x is None else f"{x:.1%}"
    print("\n" + "-" * 100 + f"\nQ1, written before the data ({len(filas)} songs, {fuera} left out): MuScriptor's bass, ours where it goes quiet")
    print(f"  Official notes in a gap with V4: {suma['gap']} of {suma['official']}, {pct(en_hueco)} {inter['gap']}; it takes {Q1_JUEZ:.0%} -> "
          + ("there is a judge" if juez else "NO JUDGE: the rest is data"))
    print(f"  Recovered: {suma['recovered']}, {pct(recupera)} {inter['recovered']} (still in a gap with V5: {suma['gap_after']})")
    print(f"  Filling notes: {suma['filled']}, right {suma['filled_right']}, {pct(buenas)} {inter['right']}; outside what the reference "
          f"covers: {suma['filled_outside']}")
    for v in ("V4", "V5"):
        print(f"  {v}: score {media[v]['score']:.2f}, notes F {media[v]['notes_f']:.3f}, string/fret {media[v]['string_fret']:.3f}")
    print(f"  Score {cambio:+.2f} {inter['score']}")
    if CONJUNTO == "dev" or VER_VALIDACION:
        for f in filas:
            if f["gap"] or f["filled"] or f["filled_outside"]:
                print(f"    {f['song'][:44]:44} in a gap {f['gap']}, recovered {f['recovered']}; filling {f['filled']}, right "
                      f"{f['filled_right']}, outside {f['filled_outside']}; score {f['V4']['score']} -> {f['V5']['score']}")
    pasa = bool(juez and recupera >= p["recovered"] - 1e-9 and buenas is not None and buenas >= p["right"] - 1e-9
                and cambio >= -p["score_baja"] - 1e-9)
    print(f"  Gate: recovered {p['recovered']:.0%} or more, filling notes right {p['right']:.0%} or more, score down {p['score_baja']} at most -> "
          + ("PASSES" if pasa else "DOES NOT PASS" if juez else "NO JUDGE"))
    out = {"songs_n": len(filas), "left_out": fuera, "counts": suma, "in_gap": en_hueco, "judge": juez, "recovered": recupera,
           "right": buenas, "score_change": round(cambio, 4), "intervals": inter, "totals": media, "passes": pasa, "per_song": filas}
    if CONJUNTO == "dev" and not juez and getattr(a, "output", None):
        out["own_output"] = o = salida_q1(c, a.output)
        print(f"  In {a.output}, songs with MuScriptor's notes: {o['songs']}; with silences of {Q1_CALLA_S:.0f} s or more where we do write: "
              f"{o['with_gaps']} ({o['gaps']} silences, {o['notes']} notes)")
    confirmar_m(a, "q1", pasa, out)
    guardar_m(a, "q1", out)


# ---- Q16, Guitab for the string and the fret (1-1-2027, committee of that day; written before any data of it). Guitab (D. Morotti; code MIT, weights
# CC BY-NC-SA, the published default E25) gives, 86 times a second, how likely each fret of each string is. Nothing it hears is added: it only says
# where to play the notes the program already writes from MuScriptor.
#   songs      development songs in standard E: our guitar's tuning (the bass's) and every official guitar's without offsets or capo.
#   audio      the kept g6s guitar stem.
#   value      of a pitch on a string, at a time: the log of (the probability of its fret, averaged over the Q16_TRAMAS frames from MuScriptor's onset,
#              plus 1e-6). A fret over 19 has none: 1e-6.
#   notes      each single note goes to the string with the highest value. Each run of the same chord, which the program writes with one shape,
#              keeps its pitches and takes the strings, one each, with the highest sum over its strums. On a tie, the program's.
#   gate       M0's position (official notes we have that are on the same string and fret, pooled) Q16_PUERTA or more, and ch_f (gate songs) not
#              lower. One variant. As data: the same for the program's own fingering, and the 95 % interval over the songs.
#   Whether a hand can play it isn't judged here. If it passes it is only proposed.
# Measured on 1-1-2027: 66.0 % in place against 68.9 % with the program's own fingering, ch_f the same. Doesn't pass; closed.
Q16_PUERTA = 0.72
Q16_TRAMAS = 5
GUITAB_SHA256 = "9b25c6361062e6b40e4d5bb0122141b73e5e1fa82bfd850fb18575e4f3089076"


def trastes_guitab(audio, cache):
    """(Guitab's probabilities [frame, string, 21], frames a second) of an audio file, run once in its own environment (the folder AUTO_CDLC_GUITAB,
    by default 'guitab' next to auto-cdlc's: .venv, src and modelos/guitab_e25.safetensors) and kept in cache."""
    if not cache.exists():
        import subprocess
        carpeta = Path(os.environ.get("AUTO_CDLC_GUITAB") or RAIZ.parent / "guitab")
        python = next((p for p in (carpeta / ".venv" / "Scripts" / "python.exe", carpeta / ".venv" / "bin" / "python") if p.exists()), None)
        modelo = carpeta / "modelos" / "guitab_e25.safetensors"
        if python is None or not modelo.exists():
            raise RuntimeError(f"Guitab isn't in {carpeta} (.venv and modelos/guitab_e25.safetensors)")
        cache.parent.mkdir(parents=True, exist_ok=True)
        r = subprocess.run([str(python), str(AQUI / "trastes_guitab.py"), str(audio), str(modelo), str(cache), str(carpeta / "src")],
                           capture_output=True, text=True, encoding="utf-8", errors="replace")
        if r.returncode != 0 or not cache.exists():
            raise RuntimeError("Guitab failed: " + " | ".join(((r.stderr or "") + (r.stdout or "")).strip().splitlines()[-4:])[-700:])
    with np.load(cache) as d:
        if str(d["version"]) != GUITAB_SHA256:
            raise RuntimeError(f"{cache} is from another model ({str(d['version'])[:12]}), not guitab_e25")
        return d["tab"].astype(np.float32), float(d["fps"])


def elegir_cuerdas(trastes, abiertas, valores):
    """The six frets (-1 = not played) for the same pitches as trastes, one string each, with the highest sum of valores [string, fret]; the same
    ones on a tie."""
    import itertools
    tonos = [(s, abiertas[s] + f) for s, f in enumerate(trastes) if f >= 0]
    suma = lambda pares: sum(valores[s][f] if f < len(valores[s]) else np.log(1e-6) for s, f in pares)
    mejor, puntos = [(s, trastes[s]) for s, _ in tonos], None
    puntos = suma(mejor)
    for cuerdas in itertools.permutations(range(6), len(tonos)):
        pares = [(s, p - abiertas[s]) for s, (_, p) in zip(cuerdas, tonos)]
        if all(0 <= f <= 24 for _, f in pares) and suma(pares) > puntos + 1e-9:
            mejor, puntos = pares, suma(pares)
    out = [-1] * 6
    for s, f in mejor:
        out[s] = int(f)
    return out


def recolocar_q16(eventos, abiertas, valores_en):
    """eventos_guitarra_muscriptor's answer with the same notes where Guitab puts them. valores_en(t): [string, fret] at that time."""
    plantillas, acordes, notas, formas, anclas, cuenta = eventos
    notas2 = []
    for t, s, f in notas:
        uno = elegir_cuerdas([f if k == s else -1 for k in range(6)], abiertas, valores_en(t))
        s2 = next(k for k in range(6) if uno[k] >= 0)
        notas2.append((t, s2, uno[s2]))
    tandas = []                                                   # runs of one chord, in the order of formas
    for t, cid, primera in acordes:
        if primera or not tandas:
            tandas.append([cid, []])
        tandas[-1][1].append(t)
    if len(tandas) != len(formas):
        raise RuntimeError("the chord runs and the hand shapes don't match")
    plantillas2, acordes2, formas2, ids = [], [], [], {}
    for (cid, ts), (_, t0, t1) in zip(tandas, formas):
        nombre, mostrar, trastes, dedos = plantillas[cid]
        nuevos = elegir_cuerdas(trastes, abiertas, np.sum([valores_en(t) for t in ts], axis=0))
        k = ids.setdefault((nombre, tuple(nuevos)), len(plantillas2))
        if k == len(plantillas2):
            plantillas2.append((nombre, mostrar, nuevos, dedos if nuevos == list(trastes) else [-1] * 6))
        acordes2 += [(t, k, i == 0) for i, t in enumerate(ts)]
        formas2.append((k, t0, t1))
    return plantillas2, acordes2, notas2, formas2, anclas, cuenta


def cmd_muscriptor_q16(a):
    """Q16: Guitab's string and fret for the notes of MuScriptor's guitar (see Q16_PUERTA)."""
    if CONJUNTO != "dev":
        raise SystemExit("Q16 is a pilot on development songs: it isn't measured in validation.")
    c = auto_cdlc()
    todas, _ = canciones_m(a)
    abiertas = list(c.GUITARRA_ABIERTAS)

    def en_mi(x):
        if any(c.base_xml_guitarra(x["xml"])[4]):
            return False
        raices = [ET.parse(g).getroot() for g in guitarras_oficiales(x["ref"]).values()]
        return all(not any(int(r.find("tuning").get(f"string{i}", 0)) for i in range(6)) and float(r.findtext("capo") or 0) <= 0 for r in raices)
    stem = lambda x: DATOS / "stems" / f"{x['name']}_guitar-g6s.flac"
    cache = lambda x: DATOS / "guitar" / "guitab-e25" / f"{x['name']}.npz"
    en_e = [x for x in todas if en_mi(x)]
    base = [x for x in en_e if stem(x).exists() or cache(x).exists()]
    faltan = [x for x in base if not cache(x).exists()]
    print(f"Q16, {len(base)} development songs in standard E of {len(todas)} with guitar ({len(en_e) - len(base)} without the stem); {len(faltan)} to "
          f"hear with Guitab on CPU, {sum(x['beats'][-1] for x in faltan) / 60:.0f} minutes of music", flush=True)
    if not base:
        raise SystemExit("No song to measure.")
    if a.plan:
        return
    for x in faltan:
        t0 = time.time()
        trastes_guitab(stem(x), cache(x))                         # a failure stops here; the same command goes on where it was
        print(f"  {time.strftime('%H:%M')} {x['song']}: {time.time() - t0:.0f} s", flush=True)
    filas, original = {"now": [], "guitab": []}, c.eventos_guitarra_muscriptor
    for x in base:
        tab, fps = trastes_guitab(None, cache(x))

        def valores_en(t):
            i = min(max(int(round((t - x["pad"]) * fps)), 0), len(tab) - 1)
            return np.log(tab[i:i + Q16_TRAMAS, :, 1:].mean(axis=0) + 1e-6)
        filas["now"] += medir_modos_m(c, [x], {"program": None})["program"]
        try:
            c.eventos_guitarra_muscriptor = lambda *z, **k: recolocar_q16(original(*z, **k), abiertas, valores_en)
            filas["guitab"] += medir_modos_m(c, [x], {"program": None})["program"]
        finally:
            c.eventos_guitarra_muscriptor = original
    puerta = puerta_de(filas["now"])
    tot = {v: resumen_modo_m(fs, puerta) for v, fs in filas.items()}
    inter = {v: intervalo_canciones([[f["m0"]["same_place"], f["m0"]["found"]] for f in fs],
                                    lambda v: v[:, 0].sum() / v[:, 1].sum() if v[:, 1].sum() else np.nan) for v, fs in filas.items()}
    print("\n" + "-" * 100 + f"\nQ16, written before the data ({len(base)} songs, {len(puerta)} gate songs): MuScriptor's guitar on the strings Guitab says")
    for f, g in zip(filas["now"], filas["guitab"]):
        p, q = cifras_m0([f["m0"]])["position"], cifras_m0([g["m0"]])["position"]
        print(f"    {f['song'][:44]:44} in place {'-' if p is None else format(p, '.1%')} -> {'-' if q is None else format(q, '.1%')} of {f['m0']['found']}")
    for v, t in tot.items():
        print(f"  {v:7} in place {t['m0']['position']:.1%} {inter[v]} of {t['m0']['found']}; score {t['score']:.2f}, ch_f {t['ch_f']}")
    ch0, ch1 = tot["now"]["ch_f"], tot["guitab"]["ch_f"]
    pasa = bool(tot["guitab"]["m0"]["position"] >= Q16_PUERTA - 1e-9 and (ch0 is None or ch1 is not None and ch1 >= ch0 - 1e-9))
    print(f"  Gate: {Q16_PUERTA:.0%} or more in place and ch_f not lower -> " + ("PASSES" if pasa else "DOES NOT PASS"))
    guardar_m(a, "q16", {"songs_n": len(base), "totals": tot, "intervals": inter, "passes": pasa,
                         "per_song": {v: [{"song": f["song"], "m0": f["m0"]} for f in fs] for v, fs in filas.items()}})


def cmd_muscriptor_q15(a):
    """Q15: does FiloBass, on the kept bass stem, tell our right bass notes from our wrong ones? (See FILOBASS_SHA256.)"""
    if CONJUNTO != "dev":
        raise SystemExit("Q15 is a pilot on six development songs: it isn't measured in validation.")
    run = Path(a.run) if Path(a.run).is_dir() else DATOS / "outputs" / a.run
    cache_de = lambda cancion: DATOS / "guitar" / "filobass" / nombre_archivo(cancion) / "bass.json"
    base = []
    for r in sorted(dir_refs().glob("*.json")):
        ref = json.loads(r.read_text(encoding="utf-8"))
        if ref["song"] not in D1_CANCIONES:
            continue
        carpeta = buscar_carpeta(ref, run)
        _, xml, diag = carpeta_cancion(carpeta) if carpeta else (None, None, None)
        stem = stem_bajo(carpeta, diag) if carpeta else None
        if stem is not None or carpeta is not None and cache_de(ref["song"]).exists():
            base.append({"song": ref["song"], "ref": ref, "folder": carpeta, "xml": xml, "diag": diag, "stem": stem,
                         "cache": cache_de(ref["song"])})
    if len(base) != len(D1_CANCIONES):
        raise SystemExit(f"Q15 needs its {len(D1_CANCIONES)} songs with their bass stem; found: {[x['song'] for x in base]}")
    base.sort(key=lambda x: x["ref"]["notes"][-1]["t"])
    faltan = [x for x in base if not x["cache"].exists()]
    minutos = sum(x["ref"]["notes"][-1]["t"] for x in faltan) / 60
    print(f"Q15, {len(base)} songs, FiloBass on CPU; {len(faltan)} transcriptions missing, about {minutos * 0.65:.0f} minutes", flush=True)
    if a.plan:
        return
    oir = lambda x: notas_riley(x["stem"], x["cache"], "filobass_20000_iterations.pth", FILOBASS_SHA256, "bass")
    for x in faltan:
        t0 = time.time()
        oir(x)                                                   # a failure stops here; the same command goes on where it was
        print(f"  {time.strftime('%H:%M')} {x['song']}: {time.time() - t0:.0f} s", flush=True)
    pares, filas = [], []
    for x in base:
        cents, pad = float(afinacion_xml(x["xml"])[1]), silencio_inicial(x["folder"], x["diag"])
        escritas, parejas = pares_medir(x["ref"], leer_xml(x["xml"], pad)[0], (cents - cents_de_referencia(x["ref"])) / 100.0)
        filo = [{"t": n[0], "midi": n[2]} for n in oir(x)]
        buenas = {j for _, j in parejas}
        ps = list(zip((j in buenas for j in range(len(escritas))), acuerdo_j5(escritas, filo, cents)))
        dentro, suyas = pares_medir(x["ref"], [{**n, "techniques": []} for n in filo], -cents_de_referencia(x["ref"]) / 100.0)
        pares.append(ps)
        filas.append({"song": x["song"], **cifras_acuerdo_d1([ps]), "filobass": len(dentro), "filobass_right": len(suyas),
                      "official": len(x["ref"]["notes"])})
    d = cifras_acuerdo_d1(pares)
    print("\n" + "-" * 100 + f"\nQ15, written before the data ({len(base)} songs): FiloBass as a second opinion on our bass")
    for f, ps in zip(filas, pares):
        uno = auc_por_cancion([([float(g) for r, g in ps if r], [float(g) for r, g in ps if not r])], D1_PUERTA["min"], 1, D1_PUERTA["auc"])
        f["auc"] = uno["auc"]
        print(f"    {f['song'][:44]:44} AUC {'-' if f['auc'] is None else format(f['auc'], '.3f')}; ours {f['notes']}, right {f['right_now']:.1%}, of "
              f"the agreed {f['right_agreed']:.1%}; FiloBass {f['filobass']}, right {f['filobass_right']}, official {f['official']}")
    print(f"  {texto_auc(d)}\n  Right {d['right_now']:.1%} of {d['notes']} now -> {d['right_agreed']:.1%} of the {d['agreed']} agreed; "
          f"{d['right_lost']:.1%} of the right ones lost")
    print(f"  Gate: AUC {D1_PUERTA['auc']:.2f} or more -> " + ("PASSES" if d["separates"] else "DOES NOT PASS"))
    guardar_m(a, "q15", {"songs_n": len(base), "double": d, "passes": d["separates"], "per_song": filas})


def pua_oficial(x):
    """bassPick of a canciones_p song's official bass XML (True, False; None if there isn't one)."""
    clave = str(x["ref"].get("dlc_key") or "")
    for nombre in (nombre_archivo(clave), clave):
        f = (DATOS / "rs1" if x["new"] else DATOS) / "extracted" / nombre / "bass_RS2.xml"
        if clave and f.exists():
            p = ET.parse(f).getroot().find("arrangementProperties")
            return None if p is None or p.get("bassPick") is None else p.get("bassPick") != "0"
    return None


def exigir_grupo(a, clave):
    """"confirm" is measured only if "decide" passes (the result file of its label)."""
    if a.group == "decide":
        return
    try:
        pasa = json.loads((DATOS / "results" / f"{a.label}.json").read_text(encoding="utf-8"))[clave]["passes"]
    except (OSError, KeyError, ValueError):
        pasa = None
    if not pasa:
        raise SystemExit(f"{clave.upper()}: \"decide\" " + ("hasn't been measured" if pasa is None else "doesn't pass")
                         + ": \"confirm\" isn't measured.")


def guardar_grupo(a, clave, out):
    """A result of a 'learn' stage; of "confirm", without anything song by song."""
    salida = DATOS / "results" / (a.label + ("" if a.group == "decide" else "-confirm") + ".json")
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({clave: out if a.group == "decide" else sin_canciones(out)}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"-> {salida}")


def filas_pua(a, grupo):
    """[{song, pick, index}] of a group, and how many songs are left out."""
    base, faltan = canciones_p(a, grupo)
    filas = []
    for x in base:
        an = json.loads((x["folder"] / "analisis.json").read_text(encoding="utf-8"))
        pua, indice = pua_oficial(x), an.get("indice_pua")
        if pua is None or indice is None or not np.isfinite(indice):
            faltan += 1
        else:
            filas.append({"song": x["song"], "pick": pua, "index": float(indice), "_x": x})
    return filas, faltan


def auc_filas(filas, valor="index"):
    """(AUC of the picked songs over the others, its 95 % interval over the songs)."""
    cifra = lambda v: auc_de(list(v[v[:, 0] > 0, 1]), list(v[v[:, 0] == 0, 1]))
    datos = [[float(f["pick"]), f[valor]] for f in filas]
    inter = intervalo_canciones(datos, lambda v: np.nan if cifra(v) is None else cifra(v))
    return cifra(np.array(datos)), inter


def cmd_learn_q9(a):
    """Q9: the pick index each song keeps against the official bassPick (see Q9_MIN)."""
    c = auto_cdlc()
    exigir_grupo(a, "q9")
    grupos = {g: filas_pua(a, g) for g in ("decide", "confirm")}
    clases = {g: {"pick": sum(f["pick"] for f in fs), "fingers": sum(not f["pick"] for f in fs), "left_out": n} for g, (fs, n) in grupos.items()}
    print("\n" + "-" * 100 + "\nQ9, written before the data: the pick index of today against the official bassPick")
    for g, k in clases.items():
        print(f"  {g}: {k['pick']} songs with a pick, {k['fingers']} with fingers, {k['left_out']} left out")
    out = {"group": a.group, "classes": clases, "decidable": min(min(k["pick"], k["fingers"]) for k in clases.values()) >= Q9_MIN}
    if not out["decidable"]:
        out["passes"] = False
        print(f"  Fewer than {Q9_MIN} songs of a class in a group -> CAN'T BE DECIDED")
        return guardar_grupo(a, "q9", out)
    filas = grupos[a.group][0]
    auc, inter = auc_filas(filas)
    hoy = sum((f["index"] >= c.PUA_UMBRAL_DB) == f["pick"] for f in filas)
    dedos = sum(not f["pick"] for f in filas)
    pasa = auc >= Q9_AUC - 1e-9
    print(f"  {a.group}, {len(filas)} songs: AUC {auc:.3f} {inter}; it takes {Q9_AUC:.2f} -> " + ("PASSES" if pasa else "DOES NOT PASS"))
    print(f"  Data: right with today's {c.PUA_UMBRAL_DB:g} dB {hoy}, always fingers {dedos}, of {len(filas)}")
    if a.group == "decide":
        for f in sorted(filas, key=lambda f: -f["index"]):
            print(f"    {f['song'][:46]:46} {f['index']:6.2f} dB  {'pick' if f['pick'] else 'fingers'}")
    out.update(auc=round(auc, 4), interval=inter, right_today=hoy, right_always_fingers=dedos, songs_n=len(filas), passes=pasa,
               per_song=[{k: f[k] for k in ("song", "pick", "index")} for f in filas])
    guardar_grupo(a, "q9", out)


def artista_de(cancion):
    return normal(cancion.split(" - ")[0])


def partes_q31(canciones):
    """The part (0 to Q31_PARTES - 1) of each song of this list of names, all the songs of an artist in the same one."""
    from sklearn.model_selection import GroupKFold
    grupos, parte = [artista_de(x) for x in canciones], np.zeros(len(canciones), int)
    corte = GroupKFold(min(Q31_PARTES, len(set(grupos))), shuffle=True, random_state=Q31_SEMILLA)
    for k, (_, fuera) in enumerate(corte.split(grupos, groups=grupos)):
        parte[fuera] = k
    return [int(k) for k in parte]


def en_paralelo(f, xs):
    """[f(x) for x in xs] in a few processes of one command (light work: notes and kept stems, no models)."""
    from concurrent.futures import ProcessPoolExecutor
    n = min(int(os.environ.get("AUTO_CDLC_PROCESOS") or 4), len(xs))
    if n < 2:
        return [f(x) for x in xs]
    with ProcessPoolExecutor(n) as ex:
        return list(ex.map(f, xs))


def medidas_q31(an, muertas, duraciones, subidas, subidas_resto, niveles):
    """Q31_MEDIDAS of each note of analisis.json's tab: [[...]]. muertas, duraciones: those files; the last three, a value (or None) a note."""
    tab = [[int(x) for x in n[:3]] for n in an["tab"]]
    dudosas = {int(x["slot"]): max(x.get("pyin_ok") or 0.0, x.get("crepe_ok") or 0.0) for x in muertas.get("candidatas") or []
               if x.get("slot") is not None and x.get("vivo", True)}
    dura = {int(x["slot"]): x for x in duraciones.get("notas") or []}
    inicios = {4 * int(m[0]) - 16 for m in an["compases"]}       # bars: [first beat, beats], the count-in bar first
    fuertes = [x for x in niveles if x is not None]
    alto = float(np.percentile(fuertes, 95)) if fuertes else 0.0
    lg = lambda slots: float(np.log2(min(max(slots, 1), 32) / 4))
    out = []
    for k, (s0, s1, p) in enumerate(tab):
        antes, sigue = tab[k - 1] if k else None, tab[k + 1] if k + 1 < len(tab) else None
        cerca = [n[2] for n in tab[max(0, k - 32):k + 33] if n[0] != s0 and abs(n[0] - s0) <= 16]
        d = dura.get(s0) or {}
        decae = (d["n20"] - s0) / max(d["fin"] - s0, 1e-6) if d.get("n20") is not None and d.get("fin") is not None else 1.0
        out.append([dudosas.get(s0, 1.0), lg(s1 - s0), lg(s0 - antes[0]) if antes else 3.0, lg(sigue[0] - s0) if sigue else 3.0,
                    min(max(s0 - antes[1], 0) / 4, 8.0) if antes else 8.0, min(max(decae, 0.0), 1.0),
                    float(min(abs(p - antes[2]), 24)) if antes else 0.0, float(min(abs(sigue[2] - p), 24)) if sigue else 0.0,
                    sum(x == p for x in cerca) / len(cerca) if cerca else 0.0, {0: 0.0, 2: 1.0}.get(s0 % 4, 2.0), float(s0 in inicios),
                    subidas[k] or 0.0, subidas_resto[k] or 0.0, (niveles[k] if niveles[k] is not None else alto - 60.0) - alto, float(p)])
    return out


def notas_q31(x):
    """A canciones_p song for Q31: {song, slots, x (its measures), y (right or not), inside (in the stretch medir counts)}."""
    c = auto_cdlc()
    d, diag = x["folder"], x["diag"]
    leer = lambda f: json.loads((d / f).read_text(encoding="utf-8")) if (d / f).exists() else {}
    an, pad = leer("analisis.json"), silencio_inicial(d, diag)
    rejilla = np.array(an["completo"], float) - pad
    slots = [int(n[0]) for n in an["tab"]]
    ts = [c.tiempo_de_slot(rejilla, s) for s in slots]
    sb, sr_ = stem_bajo(d, diag), stem_resto(d)
    eb, er = energia_db(sb, 400.0) if sb else None, energia_db(sr_, 150.0) if sr_ else None
    fps = B15_SR / B15_HOP
    nivel = lambda t: float(eb[max(0, int(t * fps)):int((t + 0.1) * fps) + 1].max()) if eb is not None and 0 <= int(t * fps) < len(eb) else None
    medidas = medidas_q31(an, leer("muertas.json"), leer("duraciones.json"), [subida_db(eb, t) if eb is not None else None for t in ts],
                          [subida_db(er, t) if er is not None else None for t in ts], [nivel(t) for t in ts])
    escritas = leer_xml(x["xml"], pad)[0]
    dentro, pares = pares_medir(x["ref"], escritas, (afinacion_xml(x["xml"])[1] - cents_de_referencia(x["ref"])) / 100.0)
    de_slot = lambda t: int(np.argmin(np.abs(np.array(ts) - t)))
    idx = [de_slot(n["t"]) for n in dentro]
    y, hay = np.zeros(len(slots), int), np.zeros(len(slots), int)
    hay[idx] = 1
    y[[idx[j] for _, j in pares]] = 1
    return {"song": x["song"], "slots": slots, "x": medidas, "y": y.tolist(), "inside": hay.tolist(), "official": len(x["ref"]["notes"])}


def datos_q31(a, grupo):
    """(canciones_p's songs with official notes, their notas_q31), the second kept in datos/learn/q31."""
    base = [x for x in canciones_p(a, grupo)[0] if x["ref"].get("notes")]
    ruta = lambda x: DATOS / "learn" / "q31" / f"{grupo}-{nombre_archivo(x['song'])}.json"
    faltan = [x for x in base if not ruta(x).exists()]
    for x, d in zip(faltan, en_paralelo(notas_q31, faltan)):
        ruta(x).parent.mkdir(parents=True, exist_ok=True)
        ruta(x).write_text(json.dumps(d), encoding="utf-8")
    return base, [json.loads(ruta(x).read_text(encoding="utf-8")) for x in base]


def modelo_q31(nombre):
    from sklearn.ensemble import GradientBoostingClassifier
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    return make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000) if nombre == "logistic" else
                         GradientBoostingClassifier(max_depth=2, n_estimators=50, random_state=Q31_SEMILLA))


def aprender_q31(nombre, ds):
    """The model on the notes inside the stretch of these songs."""
    x = np.concatenate([np.array(d["x"])[np.array(d["inside"]) > 0] for d in ds])
    y = np.concatenate([np.array(d["y"])[np.array(d["inside"]) > 0] for d in ds])
    return modelo_q31(nombre).fit(x, y)


def cruzada(ds, aprender, aplicar):
    """Cross-validation over the songs: [aplicar(what was learned without its part, d) for each d], and each one's part."""
    partes = partes_q31([d["song"] for d in ds])
    sabido = {k: aprender([d for d, q in zip(ds, partes) if q != k]) for k in sorted(set(partes))}
    return [aplicar(sabido[k], d) for d, k in zip(ds, partes)], partes


def sin_su_artista(ds, nuevas, aprender, aplicar):
    """For "confirm": [aplicar(what was learned from ds without d's artist, d) for d in nuevas]."""
    suyos, sabido = {artista_de(d["song"]) for d in ds}, {}
    out = []
    for d in nuevas:
        quien = artista_de(d["song"]) if artista_de(d["song"]) in suyos else None
        if quien not in sabido:
            sabido[quien] = aprender([x for x in ds if artista_de(x["song"]) != quien])
        out.append(aplicar(sabido[quien], d))
    return out


def auc_notas(ds, ps):
    dentro = [(y, v) for d, p in zip(ds, ps) for y, v, h in zip(d["y"], p, d["inside"]) if h]
    return auc_de([v for y, v in dentro if y], [v for y, v in dentro if not y])


def umbral_q31(ds, ps):
    """The threshold of Q31_UMBRALES with the best mean notes F (the lowest of a tie)."""
    def f(u):
        fs = []
        for d, p in zip(ds, ps):
            queda = [(y, h) for y, v, h in zip(d["y"], p, d["inside"]) if v >= u]
            queda = queda if len(queda) >= J5B_MIN_NOTAS else list(zip(d["y"], d["inside"]))
            fs.append(f1(d["official"], sum(h for _, h in queda), sum(y for y, _ in queda)))
        return float(np.mean(fs))
    return max(Q31_UMBRALES, key=lambda u: (round(f(u), 9), -u))


def medir_lineas(x_qs):
    """(x, {name: notes [start, end, MIDI] or None (as it is)}, {name: MANO_* costs}) -> {name: medir's columns}, each line written by
    reescribir_bajo."""
    import tempfile
    x, lineas, costes = x_qs
    c, out = auto_cdlc(), {}
    pad = silencio_inicial(x["folder"], x["diag"])
    an = json.loads((x["folder"] / "analisis.json").read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="auto-cdlc-q3-", ignore_cleanup_errors=True) as tmp:
        for v, q in lineas.items():
            antes = {k: getattr(c, k) for k in costes.get(v, {})}
            try:
                for k, valor in costes.get(v, {}).items():
                    setattr(c, k, valor)
                xml = reescribir_bajo(c, x["folder"], Path(tmp) / v / x["folder"].name, [[int(n) for n in m[:3]] for m in (q or an["tab"])])[0]
            finally:
                for k, valor in antes.items():
                    setattr(c, k, valor)
            m = medir_xml_bajo(x["ref"], xml, pad, x["diag"])
            out[v] = {k: m[k] for k in (*J5B_COLUMNAS, "bars_f", "techniques", "est_notes")}
    return out


def media_columnas(filas, v):
    xs = lambda k: [f[v][k] for f in filas if f[v][k] is not None]
    return {k: round(float(np.mean(xs(k))), 4) if xs(k) else None for k in (*J5B_COLUMNAS, "bars_f", "techniques", "est_notes")}


def tabla_columnas(t):
    for v, m in t.items():
        print(f"  {v:10} " + ", ".join(f"{k} {m[k]:.4g}" for k in m if m[k] is not None))


def cmd_learn_q31(a):
    """Q31: which of our notes are right, learned from the official charts (see Q31_MEDIDAS)."""
    exigir_grupo(a, "q31")
    base, ds = datos_q31(a, "decide")
    aprender = {m: (lambda quienes, m=m: aprender_q31(m, quienes)) for m in ("logistic", "trees")}
    aplicar = lambda modelo, d: modelo.predict_proba(np.array(d["x"]))[:, 1].tolist()
    ps, aucs = {}, {}
    for m in aprender:
        ps[m], partes = cruzada(ds, aprender[m], aplicar)
        aucs[m] = auc_notas(ds, ps[m])
    gana = "trees" if aucs["trees"] - aucs["logistic"] >= Q31_EMPATE - 1e-12 else "logistic"
    final = umbral_q31(ds, ps[gana])
    print("\n" + "-" * 100 + f"\nQ31, written before the data ({a.group}): which of our notes are right")
    buenas, todas = sum(sum(d["y"]) for d in ds), sum(sum(d["inside"]) for d in ds)
    if a.group == "decide":
        p = ps[gana]
        umbrales = {k: umbral_q31([d for d, q in zip(ds, partes) if q != k], [v for v, q in zip(p, partes) if q != k]) for k in sorted(set(partes))}
        us, auc = [umbrales[k] for k in partes], aucs[gana]
        print(f"  {len(ds)} songs, {todas} notes, right {buenas / todas:.1%}; AUC of the cross-validation: "
              + ", ".join(f"{m} {v:.3f}" for m, v in aucs.items()) + f" -> {gana}")
        print(f"  Thresholds of the parts: {list(umbrales.values())}; of all: {final}")
    else:
        nuevos, dn = datos_q31(a, "confirm")
        p = sin_su_artista(ds, dn, aprender[gana], aplicar)
        base, ds, us, auc = nuevos, dn, [final] * len(dn), auc_notas(dn, p)
        print(f"  {len(ds)} songs, {gana}, threshold {final}: AUC {auc:.3f} (data)")
    tareas = []
    for x, d, v, u in zip(base, ds, p, us):
        an = json.loads((x["folder"] / "analisis.json").read_text(encoding="utf-8"))
        queda = [n for n, z in zip(an["tab"], v) if z >= u]
        tareas.append((x, {"now": None, "new": queda if len(queda) >= J5B_MIN_NOTAS else None}, {}))
    filas = [{"song": x["song"], **m} for x, m in zip(base, en_paralelo(medir_lineas, tareas))]
    t = {v: media_columnas(filas, v) for v in ("now", "new")}
    tabla_columnas(t)
    dif = [[f["new"]["score"] - f["now"]["score"]] for f in filas]
    sube, inter = float(np.mean(dif)), intervalo_canciones(dif, lambda v: v.mean())
    print(f"  Score {sube:+.2f} {inter}; up in {sum(x[0] > 1e-9 for x in dif)} songs, down in {sum(x[0] < -1e-9 for x in dif)}")
    g = Q31_PUERTA
    pasa = bool(auc >= g["auc"] - 1e-9 and sube >= g["score"] - 1e-9) if a.group == "decide" else sube >= -1e-9
    print("  Gate: " + (f"AUC {g['auc']:.2f} or more and score up {g['score']} or more" if a.group == "decide" else "score not lower")
          + " -> " + ("PASSES" if pasa else "DOES NOT PASS"))
    out = {"group": a.group, "songs_n": len(ds), "auc_cv": {k: round(v, 4) for k, v in aucs.items()}, "model": gana, "auc": round(auc, 4),
           "threshold": final, "totals": t, "score_change": round(sube, 4), "interval": inter, "passes": pasa, "per_song": filas}
    if gana == "logistic" or a.group == "decide":
        m = aprender_q31("logistic", datos_q31(a, "decide")[1])
        out["logistic_weights"] = dict(zip(Q31_MEDIDAS, np.round(m[-1].coef_[0], 3).tolist()))
        print("  Data, the logistic's weights on all of decide: " + ", ".join(f"{k} {v:+.2f}" for k, v in
              sorted(out["logistic_weights"].items(), key=lambda z: -abs(z[1]))))
    guardar_grupo(a, "q31", out)


def combinaciones_q32(c):
    """Today's MANO_* costs and Q32_N drawn from Q32_RANGOS."""
    azar, out = np.random.default_rng(Q32_SEMILLA), [{k: getattr(c, k) for k in Q32_RANGOS}]
    for _ in range(Q32_N):
        d = {}
        for k, (tipo, a, z) in Q32_RANGOS.items():
            d[k] = (int(azar.integers(a, z + 1)) if tipo == "int" else float(azar.uniform(a, z)) if tipo == "lin" else
                    float(np.exp(azar.uniform(np.log(a), np.log(z)))))
        out.append(d)
    return out


def linea_oficial_q32(c, ref):
    """(the official line [start, end, MIDI] with one note per onset, the official string of each (0 = lowest), its open strings)."""
    cuerdas = [e + o for e, o in zip(ESTANDAR, (list(ref.get("tuning") or []) + [0] * 4)[:4])]
    por_t = {}
    for n in ref["notes"]:
        if n.get("string") in (0, 1, 2, 3) and "dead" not in n["techniques"] and 0 <= n["midi"] - cuerdas[n["string"]] <= c.TRASTE_MAX:
            t = round(n["t"], 3)
            if t not in por_t or n["midi"] < por_t[t]["midi"]:
                por_t[t] = n
    notas = [por_t[t] for t in sorted(por_t)]
    return [[2 * k, 2 * k + 1, int(n["midi"])] for k, n in enumerate(notas)], [n["string"] for n in notas], cuerdas


def aciertos_q32(tarea):
    """(official line, its strings, open strings, combinations) -> the share on the official string with each combination."""
    q, suyas, cuerdas, combos = tarea
    c, out = auto_cdlc(), []
    c.ENLACES.clear(); c.TRASTEADAS.clear()
    hoy = {k: getattr(c, k) for k in Q32_RANGOS}
    try:
        for d in combos:
            for k, v in d.items():
                setattr(c, k, v)
            tab = c.digitar_mano(q, list(reversed(cuerdas)))[0]
            out.append(float(np.mean([4 - n[3] == s for n, s in zip(tab, suyas)])))
    finally:
        for k, v in hoy.items():
            setattr(c, k, v)
    return out


def cmd_learn_q32(a):
    """Q32: the costs of the hand fingering learned from the official bass lines (see Q32_RANGOS)."""
    exigir_grupo(a, "q32")
    c = auto_cdlc()
    combos = combinaciones_q32(c)
    base = [x for x in canciones_p(a, "decide")[0] if x["ref"].get("notes")]
    filas = en_paralelo(aciertos_q32, [(*linea_oficial_q32(c, x["ref"]), combos) for x in base])
    ds = [{"song": x["song"], "hits": h} for x, h in zip(base, filas)]
    aprender = lambda quienes: int(np.argmax(np.round(np.mean([d["hits"] for d in quienes], axis=0), 9)))
    if a.group == "decide":
        elegidas, _ = cruzada(ds, aprender, lambda k, d: k)
    else:
        nuevas = [x for x in canciones_p(a, "confirm")[0] if x["ref"].get("notes")]
        elegidas = sin_su_artista(ds, [{"song": x["song"]} for x in nuevas], aprender, lambda k, d: k)
        base = nuevas
    final, medias = aprender(ds), np.mean([d["hits"] for d in ds], axis=0)
    print("\n" + "-" * 100 + f"\nQ32, written before the data ({a.group}, {len(base)} songs): the costs of the hand learned from the official lines")
    print(f"  Official lines of decide, on the official string: {medias[0]:.4f} with today's costs, {medias[final]:.4f} with the best of {Q32_N} "
          f"(learned on all of them: {', '.join(f'{k} {v:.3g}' for k, v in combos[final].items())})")
    if a.group == "decide":
        fuera = float(np.mean([d["hits"][k] - d["hits"][0] for d, k in zip(ds, elegidas)]))
        print(f"  The same out of its part: {fuera:+.4f}; combinations of the parts: {sorted(set(elegidas))}")
    medidas = en_paralelo(medir_lineas, [(x, {"now": None, "new": None}, {"new": combos[k]}) for x, k in zip(base, elegidas)])
    filas = [{"song": x["song"], **m} for x, m in zip(base, medidas)]
    t = {v: media_columnas(filas, v) for v in ("now", "new")}
    tabla_columnas(t)
    con = [f for f in filas if f["now"]["string_fret"] is not None and f["new"]["string_fret"] is not None]
    dif = [[f["new"]["string_fret"] - f["now"]["string_fret"]] for f in con]
    sube, inter = float(np.mean(dif)), intervalo_canciones(dif, lambda v: v.mean())
    bajan = [k for k in ("score", "notes_f", "onsets_f", "repeated_recall", "bars_f", "techniques")
             if t["now"][k] is not None and t["new"][k] < t["now"][k] - 1e-9]
    pasa = sube >= Q32_SUBE - 1e-9 and not bajan
    print(f"  string_fret {sube:+.4f} {inter}; up in {sum(x[0] > 1e-9 for x in dif)} songs, down in {sum(x[0] < -1e-9 for x in dif)}; other columns "
          f"lower: {', '.join(bajan) or 'none'}")
    print(f"  Gate: string_fret up {Q32_SUBE} or more, no other column lower -> " + ("PASSES" if pasa else "DOES NOT PASS"))
    guardar_grupo(a, "q32", {"group": a.group, "songs_n": len(base), "official_now": round(float(medias[0]), 4),
                             "official_best": round(float(medias[final]), 4), "costs": combos[final], "totals": t, "change": round(sube, 4),
                             "interval": inter, "lower": bajan, "passes": pasa, "per_song": filas})


def medidas_q33(c, an, af):
    """Q33_MEDIDAS of each tuning of AFINACIONES for a song: analisis.json and diagnostico.json's afinacion."""
    midi = {c._nombre_nota(p): p for p in range(0, 128)}
    graves = lambda k: {midi[n]: int(v) for n, v in (af.get(k) or {}).items() if n in midi}
    pyin, finales, alturas = graves("notas_mas_graves_pyin"), graves("notas_mas_graves_finales"), an.get("alturas") or {}
    q = [[int(n[0]), int(n[1]), int(alturas.get(str(int(n[0])), n[2]))] for n in an["tab"]]
    c.ENLACES.clear(); c.TRASTEADAS.clear()
    out = []
    for _, cuerdas, prior in c.AFINACIONES:
        qa, _ = c.ajustar_a_rango(q, cuerdas)
        alta = list(reversed(cuerdas))
        bajo = lambda d: sum(v for p, v in d.items() if p < cuerdas[0])
        movidas = bajo(finales) + sum(n[2] > cuerdas[-1] + c.TRASTE_MAX for n in q)
        out.append([c.digitar(qa, alta)[1] / len(qa), movidas / len(qa), float(np.log1p(bajo(pyin))), float(np.log1p(bajo(finales))),
                    float(np.mean([n[4] == 0 for n in c.digitar(qa, alta, "hand")[0]])), float(prior)])
    return out


def notas_q33(x):
    """A canciones_p song for Q33: {song, x (measures of each tuning), now, right (their place in AFINACIONES, or None), wrong (today)}."""
    c = auto_cdlc()
    _, _, bajo, of, mal = afinacion_p(x)
    an = json.loads((x["folder"] / "analisis.json").read_text(encoding="utf-8"))
    sitio = lambda offsets: next((k for k, (_, cs, _) in enumerate(c.AFINACIONES) if list(cs) == [e + o for e, o in zip(ESTANDAR, offsets)]), None)
    return {"song": x["song"], "x": medidas_q33(c, an, x["diag"].get("afinacion") or {}), "now": sitio(bajo), "right": sitio(of), "wrong": mal}


def aprender_q33(ds):
    """The weights of Q33's linear score, in the measures' own units."""
    from sklearn.linear_model import LogisticRegression
    desv = np.std(np.concatenate([np.array(d["x"]) for d in ds]), axis=0)
    desv[desv < 1e-9] = 1.0
    difs = np.concatenate([np.delete(np.array(d["x"])[d["right"]] - np.array(d["x"]), d["right"], axis=0) for d in ds if d["right"] is not None]) / desv
    m = LogisticRegression(C=1.0, fit_intercept=False, max_iter=1000).fit(np.concatenate([difs, -difs]), [1] * len(difs) + [0] * len(difs))
    return m.coef_[0] / desv


def cmd_learn_q33(a):
    """Q33: a linear score that chooses the bass's tuning, learned from the official ones (see Q33_MEDIDAS)."""
    exigir_grupo(a, "q33")
    c = auto_cdlc()
    ds = en_paralelo(notas_q33, canciones_p(a, "decide")[0])
    elegir = lambda pesos, d: int(np.argmax(np.round(np.array(d["x"]) @ pesos, 9)))
    if a.group == "decide":
        nuevas, elegidas = ds, cruzada(ds, aprender_q33, elegir)[0]
    else:
        nuevas = en_paralelo(notas_q33, canciones_p(a, "confirm")[0])
        elegidas = sin_su_artista(ds, nuevas, aprender_q33, elegir)
    filas = [{"song": d["song"], "now": d["now"], "new": k, "right": d["right"], "ok_now": d["wrong"] is None, "ok_new": k == d["right"]}
             for d, k in zip(nuevas, elegidas)]
    arregla = sum(f["ok_new"] and not f["ok_now"] for f in filas)
    estropea = sum(f["ok_now"] and not f["ok_new"] for f in filas)
    mal = {v: sum(not f[f"ok_{v}"] for f in filas) for v in ("now", "new")}
    print("\n" + "-" * 100 + f"\nQ33, written before the data ({a.group}, {len(filas)} songs): the tuning of the bass by a learned linear score")
    print(f"  Wrong today {mal['now']}, with the score {mal['new']}: put right {arregla}, spoiled {estropea}; official tuning not listed in "
          f"{sum(f['right'] is None for f in filas)}")
    if a.group == "decide":
        nombre = lambda k: "another" if k is None else c.AFINACIONES[k][0]
        for f in filas:
            if not (f["ok_now"] and f["ok_new"]):
                print(f"    {f['song'][:46]:46} today {nombre(f['now'])}, score {nombre(f['new'])}, official {nombre(f['right'])}: "
                      f"{'right' if f['ok_now'] else 'wrong'} -> {'right' if f['ok_new'] else 'wrong'}")
    pesos = dict(zip(Q33_MEDIDAS, np.round(aprender_q33(ds), 3).tolist()))
    print("  Data, the weights learned on all of decide: " + ", ".join(f"{k} {v:+.3g}" for k, v in pesos.items()))
    g = Q33_PUERTA
    pasa = arregla >= g["right"] and estropea <= g["spoiled"] if a.group == "decide" else mal["new"] < mal["now"]
    print("  Gate: " + (f"{g['right']} or more put right, {g['spoiled']} spoiled at most" if a.group == "decide" else f"fewer wrong than today's {mal['now']}")
          + " -> " + ("PASSES" if pasa else "DOES NOT PASS"))
    guardar_grupo(a, "q33", {"group": a.group, "songs_n": len(filas), "wrong": mal, "put_right": arregla, "spoiled": estropea, "weights": pesos,
                             "passes": pasa, "per_song": filas})


def golpes_q34(y, sr):
    """(click, bright, peak_ms) of a bass stem: medians over its plucks (see Q34_MEDIDAS), or None with fewer than 20."""
    import librosa
    hop = 64
    fr = sr / hop
    e = np.abs(librosa.stft(y, n_fft=512, hop_length=hop)) ** 2
    fq = librosa.fft_frequencies(sr=sr, n_fft=512)
    agudos, graves, todo = e[(fq >= 2000) & (fq < 8000)].sum(0), e[fq < 1000].sum(0), e.sum(0)
    picos = librosa.onset.onset_detect(y=y, sr=sr, hop_length=256, backtrack=False, units="time")
    ini = ((np.asarray(picos) - 0.01) * fr).astype(int)
    ini = ini[ini >= 0]
    wa, s0, s1 = int(0.045 * fr), int(0.08 * fr), int(0.2 * fr)
    db = lambda a, b: 10 * np.log10((a.mean() + 1e-12) / (b.mean() + 1e-12))
    vals = []
    for i, o in enumerate(ini):
        if (ini[i + 1] if i + 1 < len(ini) else len(todo)) - o < s1:
            continue
        vals.append((db(agudos[o:o + wa], graves[o:o + wa]), db(agudos[o + s0:o + s1], graves[o + s0:o + s1]),
                     1000.0 * float(np.argmax(todo[o:o + int(0.1 * fr)])) / fr))
    return [float(v) for v in np.median(np.array(vals), axis=0)] if len(vals) >= 20 else None


def notas_q34(x):
    """Q34's measures of a canciones_p song's bass stem, or None."""
    import librosa
    c, stem = auto_cdlc(), stem_bajo(x["folder"], x["diag"])
    return golpes_q34(librosa.load(str(stem), sr=c.SR, mono=True)[0], c.SR) if stem else None


def datos_q34(a, grupo):
    """[{song, pick, index, x}] of a group and how many are left out; the stem's measures are kept in datos/learn/q34."""
    filas, fuera = filas_pua(a, grupo)
    ruta = lambda f: DATOS / "learn" / "q34" / f"{grupo}-{nombre_archivo(f['song'])}.json"
    faltan = [f for f in filas if not ruta(f).exists()]
    for f, m in zip(faltan, en_paralelo(notas_q34, [f["_x"] for f in faltan])):
        ruta(f).parent.mkdir(parents=True, exist_ok=True)
        ruta(f).write_text(json.dumps(m), encoding="utf-8")
    out = []
    for f in filas:
        m = json.loads(ruta(f).read_text(encoding="utf-8"))
        if m is None:
            fuera += 1
        else:
            out.append({"song": f["song"], "pick": f["pick"], "index": f["index"], "x": [f["index"], *m]})
    return out, fuera


def cmd_learn_q34(a):
    """Q34: a pick told by four measures of the bass stem, learned from the official bassPick (see Q34_MEDIDAS)."""
    try:
        q9 = json.loads((DATOS / "results" / "q9.json").read_text(encoding="utf-8"))["q9"]
    except (OSError, KeyError, ValueError):
        q9 = {}
    if not q9.get("decidable") or q9.get("passes"):
        raise SystemExit("Q34 is only measured if Q9 could be decided and failed for its AUC.")
    exigir_grupo(a, "q34")
    ds, fuera = datos_q34(a, "decide")
    aprender = lambda quienes: modelo_q31("logistic").fit([d["x"] for d in quienes], [int(d["pick"]) for d in quienes])
    aplicar = lambda m, d: float(m.predict_proba([d["x"]])[0, 1])
    if a.group == "decide":
        nuevas, ps = ds, cruzada(ds, aprender, aplicar)[0]
    else:
        nuevas, fuera = datos_q34(a, "confirm")
        ps = sin_su_artista(ds, nuevas, aprender, aplicar)
    filas = [{**d, "p": p} for d, p in zip(nuevas, ps)]
    (auc, inter), (solo, _) = auc_filas(filas, "p"), auc_filas(filas)
    pasa = auc >= Q9_AUC - 1e-9 and auc > solo
    pesos = dict(zip(Q34_MEDIDAS, np.round(aprender(ds)[-1].coef_[0], 3).tolist()))
    print("\n" + "-" * 100 + f"\nQ34, written before the data ({a.group}, {len(filas)} songs, {fuera} left out): a pick by four measures")
    print(f"  AUC {auc:.3f} {inter}; the index alone {solo:.3f}")
    print("  Data, each measure alone: " + ", ".join(f"{k} {auc_de([f['x'][i] for f in filas if f['pick']], [f['x'][i] for f in filas if not f['pick']]):.3f}"
                                                     for i, k in enumerate(Q34_MEDIDAS)))
    print("  Data, the weights learned on all of decide: " + ", ".join(f"{k} {v:+.2f}" for k, v in pesos.items()))
    print(f"  Gate: AUC {Q9_AUC:.2f} or more and higher than the index's -> " + ("PASSES" if pasa else "DOES NOT PASS"))
    guardar_grupo(a, "q34", {"group": a.group, "songs_n": len(filas), "left_out": fuera, "auc": round(auc, 4), "interval": inter,
                             "auc_index": round(solo, 4), "weights": pesos, "passes": pasa,
                             "per_song": [{k: f[k] for k in ("song", "pick", "index", "p")} for f in filas]})


def cmd_learn(a):
    """What the official arrangements can teach (committee of 1-1-2027): the stages Q9 and Q31 to Q34, no audio is separated."""
    a.label = a.label or a.stage
    globals()[f"cmd_learn_{a.stage}"](a)


def cmd_chords(a):
    """The chord baseline before G1 (no new transcription code): madmom's chord recognizer on the mix and on Demucs'
    'other' stem of each bench song, placed on the beat grid of a bench run (its bass XML: the beats auto-cdlc found),
    written as guitar XMLs and scored with the guitar score. Also the recognizer's own times ('raw'), to see what the
    grid costs."""
    import time
    c = auto_cdlc()
    if not a.output:
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if any(d.glob("*/diagnostico.json"))),
                         key=lambda d: d.stat().st_mtime) if (DATOS / "outputs").is_dir() else []
        if not hechas_:
            raise SystemExit("No bench run yet (run medir.bat first): the chords go on its beat grid.")
        a.output = str(hechas_[-1])
    fuentes = [s.strip() for s in a.source.split(",") if s.strip()]
    reconocedores = [s.strip() for s in a.recognizer.split(",") if s.strip()]
    destino = DATOS / "guitar" / f"chords-{Path(a.output).name}"
    canciones = []
    for r in sorted(dir_refs().glob("*.json")):
        ref = json.loads(r.read_text(encoding="utf-8"))
        if not guitarras_oficiales(ref):
            continue
        carpeta = buscar_carpeta(ref, a.output)
        audio = dir_audio() / f"{nombre_archivo(ref['song'])}.ogg"
        if carpeta is None or not audio.exists():
            print(f"  (left out: {ref['song']}: " + ("no song folder in the run" if carpeta is None else "no audio") + ")")
            continue
        canciones.append((ref, carpeta, audio))
    if not canciones:
        raise SystemExit("No bench song has its official guitar (datos/extracted/<key>/*_RS2.xml), its audio and a "
                         f"folder in {a.output}. Run preparar.bat again first: it takes out the guitar arrangements.")
    print(f"{len(canciones)} songs, grid from {a.output}, sources {fuentes}, recognizers {reconocedores}\n"
          f"(Demucs takes about 3-4 minutes per song the first time, unless the run kept its stems; they stay in {DATOS / 'stems'})", flush=True)
    variantes = {}
    diag_nivel = {}
    for ref, carpeta, audio in canciones:
        _, xml, diag = carpeta_cancion(carpeta)
        pad = silencio_inicial(carpeta, diag)
        _, _, beats = leer_xml(xml, pad)
        beats = [b for b in beats if b >= -0.5]
        fin = beats[-1] + 2.0 if beats else 0.0
        d = destino / nombre_archivo(ref["song"])
        d.mkdir(parents=True, exist_ok=True)
        for fuente in fuentes:
            t0 = time.time()
            try:
                if fuente == "mix":
                    wav = audio
                elif fuente in SEPARADORES_GUITARRA:
                    wav = stem_guitarra(c, audio, DATOS / "stems", fuente)
                    rg = referencias_guitarra(ref, a.ref)
                    if rg is not None:
                        diag_nivel.setdefault(fuente, []).extend(diagnostico_nivel_guitarra(wav, rg[0]))
                else:
                    wav = stem_other(c, audio, DATOS / "stems", carpeta)
            except Exception as ex:
                print(f"  {ref['song']}: no '{fuente}' stem ({ex})")
                continue
            for rec in reconocedores:
                # the recognizer's segments are kept next to the XMLs (with the audio's fingerprint: a song taken out
                # again is recognized again)
                cache = d / f"{fuente}-{rec}.json"
                guardado = json.loads(cache.read_text()) if cache.exists() else {}
                if isinstance(guardado, dict) and guardado.get("fingerprint") == ref.get("fingerprint") and "segments" in guardado:
                    seg = [(x[0], x[1], tuple(x[2]) if x[2] else None) for x in guardado["segments"]]
                elif rec == "btc":
                    seg = acordes_btc(wav)
                    cache.write_text(json.dumps({"fingerprint": ref.get("fingerprint"), "segments": seg}))
                else:
                    seg = acordes_madmom(wav_para_madmom(c, wav), rec)
                    cache.write_text(json.dumps({"fingerprint": ref.get("fingerprint"), "segments": seg}))
                for modo, evs in (("grid", eventos_en_rejilla(seg, beats)), ("raw", eventos_crudos(seg, beats))):
                    nombre = f"{fuente}-{rec}-{modo}"
                    ruta = d / f"{nombre}_RS2.xml"
                    escribir_xml_acordes(ruta, evs, beats, fin)
                    variantes.setdefault(nombre, []).append((ref, ruta, 0.0))
            print(f"  {ref['song']}: {fuente} {time.time() - t0:.0f} s", flush=True)
    resultados = {}
    for nombre, pares in variantes.items():
        filas = puntuar_guitarras(pares, a.ref)
        t = totales_guitarra(filas)
        resultados[nombre] = {"songs": filas, "total": t}
        if not a.quiet or nombre.endswith("grid"):
            tabla_guitarra(filas, t, f"madmom chords: {nombre}")
    print("\nSummary (pooled over every official chord beat):")
    print(f"{'variant':26} {'score':>6} {'root':>6} {'compat':>6} {'type':>6} {'inv':>6} {'prec':>6} {'med.type':>8} "
          f"{'>80%':>5} {'chg/bar':>11} {'strum/bar':>11}")
    for nombre, r in resultados.items():
        t = r["total"]
        rt = t.get("rhythm") or {}
        q = lambda x: "-/-" if not x else f"{x['median']}/{x['median_ref']}"
        print(f"{nombre:26} {t['score'] if t['score'] is not None else '-':>6} {t['ch_root']!s:>6} {t['ch_compat']!s:>6} "
              f"{t['ch_type']!s:>6} {t['ch_inv']!s:>6} {t['ch_prec']!s:>6} {t['median_ch_type']!s:>8} "
              f"{t['type_over_80']:>2}/{t['songs_with_chords']:<2} {q(rt.get('chg_bar')):>11} "
              f"{q(rt.get('strum_bar')):>11}")
    print("chg/bar, strum/bar (H2): median per song, ours/official, songs with chords on 20 %+ of their beats.")
    print("\nDecision rule written before the data: roadmap, 'Línea base de acordes (madmom)'.")
    g4 = resumen_g4_1(resultados, diag_nivel) if (set(fuentes) & set(SEPARADORES_GUITARRA) or "btc" in reconocedores) \
        else None
    salida = ruta_resultado(f"{a.label or 'chords-' + Path(a.output).name}")
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"output": str(a.output), "variants": resultados, "g4_stage1": g4}, ensure_ascii=False,
                                 indent=1), encoding="utf-8")
    print(f"-> {salida}")


# ---------------------------------------------------------------- G1 rules on madmom's chords (no audio processing)
# The variants and what keeps each rule on were written on 12-12-2026, before seeing any bench data (see G1_PARAMS in
# auto_cdlc.py and the roadmap, G1). 'madmom' is madmom as it is (the baseline, written with real shapes); 'rule' is
# the two G1 rules as they were written (rule 1 + rule 2; since the measure of 12-12-2026 both are off in the program,
# G1_PARAMS); the 'fifths ...' variants are rule 1 alone, the 'rule ...' variants change rule 2 on top of rule 1 as it
# was written. Every variant names both switches, so it doesn't depend on G1_PARAMS' defaults.
VARIANTES_G1 = [
    ("madmom", {"quintas": False, "notas": False}),
    ("fifths", {"quintas": True, "notas": False}),
    ("rule", {"quintas": True, "notas": True}),
    ("notes only", {"quintas": False, "notas": True}),
    ("fifths third<0.25", {"quintas": True, "notas": False, "tercera_max": 0.25}),
    ("fifths third<0.5", {"quintas": True, "notas": False, "tercera_max": 0.5}),
    ("fifths third<0.7", {"quintas": True, "notas": False, "tercera_max": 0.7}),
    ("fifths sat>=-10", {"quintas": True, "notas": False, "saturada_db": -10.0}),
    ("fifths sat>=-18", {"quintas": True, "notas": False, "saturada_db": -18.0}),
    ("fifths no sat", {"quintas": True, "notas": False, "saturada_db": None}),
    ("fifths per beat", {"quintas": True, "notas": False, "quinta_por": "pulso"}),
    ("rule fit<0.35", {"quintas": True, "notas": True, "ajuste_min": 0.35}),
    ("rule fit<0.55", {"quintas": True, "notas": True, "ajuste_min": 0.55}),
    ("rule no fit", {"quintas": True, "notas": True, "ajuste_min": None}),
    ("rule change>0.05", {"quintas": True, "notas": True, "cambio_max": 0.05}),
    ("rule change>0.12", {"quintas": True, "notas": True, "cambio_max": 0.12}),
    ("rule change>0.25", {"quintas": True, "notas": True, "cambio_max": 0.25}),
    ("rule no change", {"quintas": True, "notas": True, "cambio_max": None}),
    ("rule per beat", {"quintas": True, "notas": True, "suavizar": "pulso"}),
    ("rule two bars", {"quintas": True, "notas": True, "suavizar": "dos_compases"}),
    # Roadmap G5, phase E1 (18-12-2026; the rules, the gate and how the winner is chosen are written above G1_PARAMS in
    # auto_cdlc.py, before any bench data). Only H7, H7+H6 and H7+H6+H1 as they are decide; the rest are data.
    ("H7", {"bajo": True}),
    ("H7+H6", {"bajo": True, "quinta_dudosa": True}),
    ("H7+H6+H1", {"bajo": True, "quinta_dudosa": True, "ritmo_armonico": True}),
    ("H6", {"quinta_dudosa": True}),
    ("H1", {"ritmo_armonico": True}),
    ("H7 every beat", {"bajo": True, "bajo_cada_pulso": True}),
    ("H7 attack only", {"bajo": True, "bajo_sostenida": False}),
    ("H7 kind madmom", {"bajo": True, "bajo_tipo": "madmom"}),
    ("H7 root only", {"bajo": True, "bajo_notas_acorde": True}),
    ("H7+H6 pair 0.6", {"bajo": True, "quinta_dudosa": True, "tercera_par": 0.6}),
    ("H7+H6 pair 0.9", {"bajo": True, "quinta_dudosa": True, "tercera_par": 0.9}),
    ("H7+H1", {"bajo": True, "ritmo_armonico": True}),
]
# every switch of decidir_acordes, off: each variant turns on only what it names, whatever G1_PARAMS says
INTERRUPTORES_G1 = {"quintas": False, "notas": False, "bajo": False, "quinta_dudosa": False, "ritmo_armonico": False}
E1_DECIDEN = ("H7", "H7+H6", "H7+H6+H1")
PUERTA_E1 = {"compat_baja": 0.01}       # and chg_bar's median within +-RITMO_MARGEN of the official (ritmo_total gate)
PUERTA_G1_QUINTAS = {"tipo_sube": 0.05, "perdidas_mayor_menor": 0.10, "cancion_baja": 0.10}
PUERTA_G1_NOTAS = {"prec_sube": 0.10, "tipo_baja": 0.03}
PUERTA_1X = {"mediana": 0.75, "parte_70": 2 / 3, "tipo_sumado": 0.521}


def xml_guitarra_banco(ruta, plantillas, acordes, formas, beats, fin, offsets):
    """A minimal Rocksmith guitar XML (one level) with auto-cdlc's G1 events (eventos_guitarra_acordes), in song
    time: what the guitar score reads (the program writes the same music into the song's own skeleton)."""
    L = ['<?xml version="1.0" encoding="UTF-8"?>', '<song version="8">', '  <title>G1 rules</title>',
         '  <arrangement>Combo</arrangement>', '  <capo>0</capo>',
         '  <tuning ' + " ".join(f'string{i}="{o}"' for i, o in enumerate(offsets)) + ' />',
         f'  <songLength>{fin:.3f}</songLength>', f'  <ebeats count="{len(beats)}">']
    L += [f'    <ebeat time="{t:.3f}" measure="1" />' if m else f'    <ebeat time="{t:.3f}" />' for t, m in beats]
    L += ['  </ebeats>', '  <phrases count="1">', '    <phrase maxDifficulty="0" name="default" />', '  </phrases>',
          '  <phraseIterations count="1">', f'    <phraseIteration time="{beats[0][0] if beats else 0:.3f}" phraseId="0" />',
          '  </phraseIterations>', f'  <chordTemplates count="{len(plantillas)}">']
    for nombre, _, trastes, dedos in plantillas:
        L.append(f'    <chordTemplate chordName="{nombre}" displayName="{nombre}" '
                 + " ".join(f'fret{i}="{x}"' for i, x in enumerate(trastes) if x >= 0) + " "
                 + " ".join(f'finger{i}="{x}"' for i, x in enumerate(dedos) if x >= 0) + " />")
    L += ['  </chordTemplates>', '  <levels count="1">', '    <level difficulty="0">', '      <notes count="0" />',
          f'      <chords count="{len(acordes)}">']
    L += [f'        <chord time="{t:.3f}" chordId="{cid}" />' for t, cid, _ in acordes]
    L += ['      </chords>', f'      <handShapes count="{len(formas)}">']
    L += [f'        <handShape chordId="{cid}" startTime="{a:.3f}" endTime="{b:.3f}" />' for cid, a, b in formas]
    L += ['      </handShapes>', '    </level>', '  </levels>', '</song>']
    Path(ruta).write_text("\n".join(L) + "\n", encoding="utf-8")


def pulsos_del_bajo(xml, pad):
    """[(time in song time, starts a bar)] of a bass XML's ebeats."""
    return [(round(float(b.get("time")) - pad, 4), b.get("measure") not in (None, "-1"))
            for b in _hijos(ET.parse(xml).getroot(), "ebeats")]


def senal_banco(c, audio):
    """The bench song's audio (the time of madmom's segments) at 22050 Hz mono: soundfile reads .ogg; if it can't,
    through auto-cdlc's ffmpeg."""
    import librosa
    try:
        y, _ = librosa.load(str(audio), sr=22050, mono=True)
    except Exception:
        y, _ = librosa.load(str(wav_para_madmom(c, audio)), sr=22050, mono=True)
    return y


def resumen_g1(filas, puerta):
    """Pooled columns over the gate songs (official chords on 20 %+ of their beats; the same songs for every variant)."""
    fs = [f for f in filas if f["song"] in puerta]
    n = sum(f["chord_beats"] for f in fs)
    ne = sum(f["est_chord_beats"] for f in fs)
    pool = lambda k: sum((f.get(k) or 0) * f["chord_beats"] for f in fs) / n if n else 0.0
    prec = sum((f.get("ch_prec") or 0) * f["est_chord_beats"] for f in fs) / ne if ne else 0.0
    tipo = pool("ch_type")
    tipos = [f.get("ch_type") or 0 for f in fs]
    return {"rhythm": ritmo_total(fs), "songs": len(fs), "chord_beats": n, "est_chord_beats": ne,
            "ch_root": round(pool("ch_root"), 4),
            "ch_compat": round(pool("ch_compat"), 4), "ch_type": round(tipo, 4), "ch_prec": round(prec, 4),
            "ch_f": round(2 * tipo * prec / (tipo + prec), 4) if tipo + prec else 0.0,
            "median_ch_type": round(float(np.median(tipos)), 4) if tipos else None,
            "type_over_70": sum(1 for x in tipos if x > 0.7),
            "gate": bool(tipos) and float(np.median(tipos)) >= PUERTA_1X["mediana"]
            and sum(1 for x in tipos if x > 0.7) >= PUERTA_1X["parte_70"] * len(tipos) and tipo >= PUERTA_1X["tipo_sumado"]}


def cmd_chordrules(a):
    """G1: the guitar chords as auto-cdlc writes them (--guitar chords), rewritten without processing audio on a bench run:
    madmom's segments saved by 'chords' (datos/guitar/chords-<run>/<song>/<source>-cnn.json) on the run's beat grid, the
    G1 rules as they are and their variants (VARIANTES_G1), real chord shapes in the run's tuning, scored with the guitar
    score. The rules' measures (chroma of the mix on each beat, the mix's distortion) are read from the bench audio once
    and kept next to the segments (<source>-g1.json): seconds per song, no separation and no madmom."""
    c = auto_cdlc()
    if not a.output:
        hechas_ = sorted((d for d in (DATOS / "outputs").glob("*") if (DATOS / "guitar" / f"chords-{d.name}").is_dir()),
                         key=lambda d: d.stat().st_mtime) if (DATOS / "outputs").is_dir() else []
        if not hechas_:
            raise SystemExit("No run with madmom's chords yet: run acordes.bat first (banco.py chords).")
        a.output = str(hechas_[-1])
    origen = DATOS / "guitar" / f"chords-{Path(a.output).name}"
    if not origen.is_dir():
        raise SystemExit(f"No {origen}: run acordes.bat on {a.output} first (banco.py chords).")
    destino = DATOS / "guitar" / f"chordrules-{Path(a.output).name}"
    elegidas = [(nombre, {**INTERRUPTORES_G1, **params}) for nombre, params in VARIANTES_G1
                if not a.only or nombre in ("madmom", "fifths", "rule", "notes only") + E1_DECIDEN]
    pares = {nombre: [] for nombre, _ in elegidas}
    diag_g1 = {"tercera_5": [], "tercera_triada": [], "ajuste_acorde": [], "ajuste_notas": [], "cambio_acorde": [],
               "cambio_notas": [], "ajuste_c_acorde": [], "ajuste_c_notas": [], "cambio_c_acorde": [],
               "cambio_c_notas": []}
    quintas_oficiales = {}
    cuentas = {nombre: {} for nombre, _ in elegidas}
    for r in sorted(dir_refs().glob("*.json")):
        ref = json.loads(r.read_text(encoding="utf-8"))
        if not guitarras_oficiales(ref):
            continue
        carpeta = buscar_carpeta(ref, a.output)
        d = origen / nombre_archivo(ref["song"])
        cache = d / f"{a.source}-cnn.json"
        audio = dir_audio() / f"{nombre_archivo(ref['song'])}.ogg"
        if carpeta is None or not cache.exists() or not audio.exists():
            print(f"  (left out: {ref['song']}: " + ("no song folder in the run" if carpeta is None else
                  "no madmom segments" if not cache.exists() else "no audio") + ")")
            continue
        seg = [(x[0], x[1], tuple(x[2][:2]) if x[2] else None) for x in json.loads(cache.read_text())["segments"]]
        _, xml, diag = carpeta_cancion(carpeta)
        pad = silencio_inicial(carpeta, diag)
        pulsos = [p for p in pulsos_del_bajo(xml, pad) if p[0] >= -0.5]
        beats = [t for t, _ in pulsos]
        compas, n = [], -1
        for _, m in pulsos:
            n += bool(m)
            compas.append(max(n, 0))
        tun = ET.parse(xml).getroot().find("tuning")
        offsets = c.afinacion_guitarra([int(tun.get(f"string{i}", 0)) for i in range(4)] if tun is not None else [0] * 4)
        etiquetas = c.acorde_por_pulso(seg, beats)
        # H7: our bass notes (the run's analisis.json, in song time) on the beats, with and without held notes
        try:
            notas_b = c.notas_bajo_de_analisis(json.loads((Path(carpeta) / "analisis.json").read_text(encoding="utf-8")),
                                               restar_pad=True)
        except Exception as ex:
            print(f"  ({ref['song']}: no bass notes for H7: {ex})")
            notas_b = []
        bajos = {True: c.bajo_por_pulso(notas_b, beats, True), False: c.bajo_por_pulso(notas_b, beats, False)}
        guardado_r = d / f"{a.source}-g1.json"
        rasgos = None
        if guardado_r.exists():
            g = json.loads(guardado_r.read_text())
            if g.get("beats") == [round(b, 3) for b in beats] and g.get("fingerprint") == ref.get("fingerprint"):
                rasgos = g["rasgos"]
        if rasgos is None:
            fuente = audio if a.source == "mix" else (stem_guardado(carpeta)
                                                      or DATOS / "stems" / f"{audio.stem}_other.flac")
            rasgos = c.rasgos_acordes(senal_banco(c, fuente), 22050, beats, etiquetas)
            guardado_r.write_text(json.dumps({"fingerprint": ref.get("fingerprint"), "beats": [round(b, 3) for b in beats],
                                              "rasgos": rasgos}))
        destino_c = destino / nombre_archivo(ref["song"])
        destino_c.mkdir(parents=True, exist_ok=True)
        fin = beats[-1] + 2.0 if beats else 0.0
        for nombre, params in elegidas:
            dec, c1 = c.decidir_acordes(etiquetas, rasgos, compas[:-1], params,
                                        bajos[params.get("bajo_sostenida", c.G1_PARAMS["bajo_sostenida"])])
            plantillas, acordes, formas, _, c2 = c.eventos_guitarra_acordes(beats, dec, offsets)
            ruta = destino_c / f"{nombre.replace(' ', '_').replace('<', 'lt').replace('>', 'gt').replace('=', '')}_RS2.xml"
            xml_guitarra_banco(ruta, plantillas, acordes, formas, pulsos, fin, offsets)
            pares[nombre].append((ref, ruta, 0.0))
            cuentas[nombre][ref["song"]] = {**c1, **c2, "saturacion_db": (rasgos.get("saturacion") or {}).get(
                "agudos_vs_graves_db")}
        # diagnostic (decides nothing): the measures on our beats against what the official arrangement holds there
        oficial = etiquetas_por_pulso(referencias_guitarra(ref, a.ref)[0], beats)
        suaves = {}
        for clave in ("ajuste", "cambio"):
            grupos = {}
            for k, pp in enumerate(rasgos["pulsos"]):
                if pp[clave] is not None:
                    grupos.setdefault(compas[k], []).append(pp[clave])
            suaves[clave] = [float(np.median(grupos[compas[k]])) if compas[k] in grupos else None
                             for k in range(len(rasgos["pulsos"]))]
        for k, (e, o, pp) in enumerate(zip(etiquetas, oficial, rasgos["pulsos"])):
            if e is None:
                continue
            if _es_acorde(o) and o[0] == e[0] and o[1] in ("5", "maj", "min"):
                diag_g1["tercera_5" if o[1] == "5" else "tercera_triada"].append(c.tercera_relativa(pp["croma"])[e[0]])
            lado = "acorde" if _es_acorde(o) else "notas"     # no chord in the chord reference: single notes or rests
            if lado:
                for clave in ("ajuste", "cambio"):
                    if pp[clave] is not None:
                        diag_g1[f"{clave}_{lado}"].append(pp[clave])
                    if suaves[clave][k] is not None:
                        diag_g1[f"{clave}_c_{lado}"].append(suaves[clave][k])
        n_ac = sum(1 for o in oficial if _es_acorde(o))
        quintas_oficiales[ref["song"]] = sum(1 for o in oficial if _es_acorde(o) and o[1] == "5") / n_ac if n_ac else None
        print(f"  {ref['song']}: mix distortion {(rasgos.get('saturacion') or {}).get('agudos_vs_graves_db')} dB, "
              f"fifths {cuentas['fifths'][ref['song']]['quintas_pulsos'] if 'fifths' in cuentas else '-'} beats, "
              f"single-note beats {cuentas['rule'][ref['song']]['notas'] if 'rule' in cuentas else '-'}", flush=True)
    if not pares["madmom"]:
        raise SystemExit("No song to score.")
    # per-beat rows (official and ours) to count the major/minor beats rule 1 loses
    resultados, por_pulso = {}, {}
    for nombre, _ in elegidas:
        filas = []
        for ref, xml, pad in pares[nombre]:
            ga, gn, ta, tn = referencias_guitarra(ref, a.ref)
            m = medir_guitarra(ga, gn, leer_guitarra(xml, pad))
            por_pulso.setdefault(nombre, {})[ref["song"]] = (m.pop("_ref"), m.pop("_est"))
            filas.append({"song": ref["song"], "refs": ta if ta == tn else f"{ta[:3]}+{tn[:3]}", **m,
                          "counts": cuentas[nombre].get(ref["song"])})
        resultados[nombre] = filas
    base = resultados["madmom"]
    puerta = {f["song"] for f in base if f["chord_beats"] and f["chord_beats"] >= 0.2 * f["beats"]}
    resumen = {n: resumen_g1(f, puerta) for n, f in resultados.items()}

    def perdidas_mm(nombre):
        """Share of the official major/minor beats that madmom got right (root and kind) and the variant gets wrong."""
        bien = mal = 0
        for cancion in puerta:
            ref_, est0 = por_pulso["madmom"][cancion]
            _, est1 = por_pulso[nombre][cancion]
            for r, e0, e1 in zip(ref_, est0, est1):
                if _es_acorde(r) and r[1] in ("maj", "min") and _es_acorde(e0) and e0[:2] == r[:2]:
                    bien += 1
                    mal += not (_es_acorde(e1) and e1[:2] == r[:2])
        return mal / bien if bien else 0.0

    tipo_de = lambda nombre: {f["song"]: f.get("ch_type") or 0 for f in resultados[nombre]}
    tabla_guitarra([f for f in resultados["rule"] if True], totales_guitarra(resultados["rule"]),
                   "The two G1 rules as written (variant rule) against the official arrangements")
    print(f"\nPer song (songs of the gate marked *): ch_type madmom -> fifths -> rule, chord beats ours/official, "
          f"fifth beats written / right")
    t0, t1, t2 = tipo_de("madmom"), tipo_de("fifths"), tipo_de("rule")
    for f in resultados["rule"]:
        s = f["song"]
        ref_, est = por_pulso["fifths"][s]
        q = sum(1 for e in est if _es_acorde(e) and e[1] == "5")
        qb = sum(1 for r, e in zip(ref_, est) if _es_acorde(e) and e[1] == "5" and _es_acorde(r) and r[:2] == e[:2])
        cnt = cuentas["rule"][s]
        print(f"  {'*' if s in puerta else ' '} {s[:42]:42} {t0[s]:.3f} -> {t1[s]:.3f} -> {t2[s]:.3f}   "
              f"{f['est_chord_beats']:>4}/{f['chord_beats']:<4}  fifths {q:>4}/{qb:<4}  distortion "
              f"{cnt['saturacion_db']} dB")
    print(f"\nPooled over the {len(puerta)} gate songs (official chords on 20 %+ of their beats; "
          f"{resumen['madmom']['chord_beats']} chord beats):")
    print(f"{'variant':22} {'root':>6} {'compat':>6} {'type':>6} {'prec':>6} {'F':>6} {'med.type':>8} {'>70%':>5} "
          f"{'d.type':>7} {'d.prec':>7} {'lost m/m':>8} {'ours':>6} gate {'chg/bar':>6} {'strum/bar':>9} "
          f"{'d.compat':>8} E1")
    def pasa_e1(nombre):
        """Phase E1's gate (see PUERTA_E1): chord changes per bar near the official's and ch_compat kept."""
        r = resumen[nombre]
        return bool(r["rhythm"]["chg_bar"].get("gate")) and \
            r["ch_compat"] >= resumen["madmom"]["ch_compat"] - PUERTA_E1["compat_baja"] - 1e-9
    for nombre, _ in elegidas:
        r = resumen[nombre]
        rt = r["rhythm"]
        r["e1_gate"] = pasa_e1(nombre)
        q = lambda x: "-" if not x or x["median"] is None else f"{x['median']:.2f}"
        print(f"{nombre:22} {r['ch_root']:6.3f} {r['ch_compat']:6.3f} {r['ch_type']:6.3f} {r['ch_prec']:6.3f} "
              f"{r['ch_f']:6.3f} {r['median_ch_type']:8.3f} {r['type_over_70']:>2}/{r['songs']:<2} "
              f"{100 * (r['ch_type'] - resumen['madmom']['ch_type']):+7.1f} "
              f"{100 * (r['ch_prec'] - resumen['madmom']['ch_prec']):+7.1f} {100 * perdidas_mm(nombre):7.1f}% "
              f"{r['est_chord_beats']:>6} {'yes' if r['gate'] else 'no ':4} {q(rt['chg_bar']):>6} "
              f"{q(rt['strum_bar']):>9} {100 * (r['ch_compat'] - resumen['madmom']['ch_compat']):+8.1f} "
              f"{'yes' if r['e1_gate'] else 'no'}")
    rm = resumen["madmom"]["rhythm"]
    print(f"chg/bar, strum/bar (H2): median per song of ours; official: chord changes/bar "
          f"{rm['chg_bar']['median_ref']}, strums/bar {rm['strum_bar']['median_ref']}.")
    print("Baseline of 1.0 (variant madmom, as --guitar accompaniment writes it):")
    print(texto_ritmo(rm))
    print(f"\nGate 1.0 -> 1.x (accepted 12-12-2026): median ch_type >= {PUERTA_1X['mediana']:.0%}, 2 of every 3 songs "
          f"over 70 %, pooled ch_type >= {PUERTA_1X['tipo_sumado']:.1%} (madmom baseline 42.1 % + 10).")
    # the two decisions, as written before the data
    q, m = resumen["fifths"], resumen["madmom"]
    baja = [s for s in puerta if t0[s] - t1[s] > PUERTA_G1_QUINTAS["cancion_baja"]]
    ok1 = (q["ch_type"] - m["ch_type"] >= PUERTA_G1_QUINTAS["tipo_sube"]
           and perdidas_mm("fifths") <= PUERTA_G1_QUINTAS["perdidas_mayor_menor"] and not baja)
    print(f"\nRule 1 (fifth against triad), written before the data: ch_type +{PUERTA_G1_QUINTAS['tipo_sube']:.0%} or more "
          f"over madmom ({100 * (q['ch_type'] - m['ch_type']):+.1f}), major/minor beats lost <= "
          f"{PUERTA_G1_QUINTAS['perdidas_mayor_menor']:.0%} ({100 * perdidas_mm('fifths'):.1f} %), no gate song down "
          f"more than {PUERTA_G1_QUINTAS['cancion_baja']:.0%} ({', '.join(baja) or 'none'}) -> "
          + ("STAYS ON" if ok1 else "GOES OFF"))
    b1 = q if ok1 else m
    sin1 = "rule" if ok1 else "notes only"
    r2 = resumen[sin1]
    ok2 = (r2["ch_prec"] - b1["ch_prec"] >= PUERTA_G1_NOTAS["prec_sube"]
           and b1["ch_type"] - r2["ch_type"] <= PUERTA_G1_NOTAS["tipo_baja"] and r2["ch_f"] > b1["ch_f"])
    print(f"Rule 2 (chord or single notes), on top of rule 1 as decided ({'on' if ok1 else 'off'}): ch_prec "
          f"+{PUERTA_G1_NOTAS['prec_sube']:.0%} or more ({100 * (r2['ch_prec'] - b1['ch_prec']):+.1f}), ch_type down "
          f"<= {PUERTA_G1_NOTAS['tipo_baja']:.0%} ({100 * (b1['ch_type'] - r2['ch_type']):+.1f}), F up "
          f"({b1['ch_f']:.3f} -> {r2['ch_f']:.3f}) -> " + ("STAYS ON" if ok2 else "GOES OFF"))
    print("Only the variants as they are decide (a variant that passes is a ceiling fitted to these songs).")
    # phase E1 (roadmap G5), as written before the data (above G1_PARAMS in auto_cdlc.py)
    m = resumen["madmom"]
    print(f"\nPhase E1 (G5), written before the data: gate = median per song of chord changes/bar within "
          f"+-{RITMO_MARGEN:.0%} of the official ({m['rhythm']['chg_bar']['median_ref']}) and pooled ch_compat at most "
          f"{100 * PUERTA_E1['compat_baja']:.0f} point below madmom's ({m['ch_compat']:.3f}).")
    for nombre in E1_DECIDEN:
        if nombre not in resumen:
            continue
        r = resumen[nombre]
        x = r["rhythm"]["chg_bar"]
        print(f"  {nombre:10} changes/bar {x['median']} (x{x['ratio']}), ch_compat {r['ch_compat']:.3f} "
              f"({100 * (r['ch_compat'] - m['ch_compat']):+.1f}), ch_type {r['ch_type']:.3f} "
              f"({100 * (r['ch_type'] - m['ch_type']):+.1f}) -> " + ("PASSES" if r["e1_gate"] else "does not pass"))
    candidatas = [n for n in ("H7", "H7+H6") if n in resumen and resumen[n]["e1_gate"]]
    ganadora = None
    if candidatas:
        ganadora = "H7+H6" if "H7+H6" in candidatas and ("H7" not in candidatas or resumen["H7+H6"]["ch_compat"]
                                                         > resumen["H7"]["ch_compat"]) else "H7"
    print("  Winner (of H7 and H7+H6 passing, the higher ch_compat; H1 is only measured): "
          + (f"{ganadora} (confirm in validation: it must move the same way, rule 6)" if ganadora
             else "none: the accompaniment stays as it is"))
    # does each measure separate what it should, on our beats where madmom gives a chord? (decides nothing)
    def auc(pos, neg):
        """Chance that a 'pos' value is higher than a 'neg' one (0.5: no separation; ties count half)."""
        if not pos or not neg:
            return None
        todos = sorted([(v, 1) for v in pos] + [(v, 0) for v in neg])
        rangos, i = {}, 0
        while i < len(todos):
            j = i
            while j + 1 < len(todos) and todos[j + 1][0] == todos[i][0]:
                j += 1
            for k in range(i, j + 1):
                rangos[k] = (i + j) / 2 + 1
            i = j + 1
        suma = sum(rangos[k] for k, (_, et) in enumerate(todos) if et == 1)
        return (suma - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg))
    q = lambda xs: "-" if not xs else " / ".join(f"{np.percentile(xs, p):.3f}" for p in (25, 50, 75))
    print(f"\nDiagnostic ({a.source}; decides nothing): the rules' measures on our beats with a madmom chord, against what "
          f"the official arrangement holds on that beat. AUC 0.5 = no separation, 1.0 or 0.0 = perfect. Quartiles 25/50/75.")
    filas_d = [("third / max(root, fifth), madmom's root right", "official fifth", "tercera_5", "official triad",
                "tercera_triada"),
               ("ajuste (fit) per beat", "official chord", "ajuste_acorde", "official no chord", "ajuste_notas"),
               ("ajuste, median of the bar", "official chord", "ajuste_c_acorde", "official no chord", "ajuste_c_notas"),
               ("cambio (change) per beat", "official chord", "cambio_acorde", "official no chord", "cambio_notas"),
               ("cambio, median of the bar", "official chord", "cambio_c_acorde", "official no chord",
                "cambio_c_notas")]
    resumen_d = {}
    for titulo, n1, k1, n2, k2 in filas_d:
        x = auc(diag_g1[k1], diag_g1[k2])
        resumen_d[titulo] = {"auc": None if x is None else round(x, 3), k1: q(diag_g1[k1]), k2: q(diag_g1[k2]),
                             "n": [len(diag_g1[k1]), len(diag_g1[k2])]}
        print(f"  {titulo:46} {n1} {q(diag_g1[k1])} (n {len(diag_g1[k1])}) | {n2} {q(diag_g1[k2])} "
              f"(n {len(diag_g1[k2])}) | AUC {'-' if x is None else f'{x:.3f}'}")
    sat = [(cuentas["madmom"][s_]["saturacion_db"], quintas_oficiales[s_]) for s_ in quintas_oficiales
           if quintas_oficiales[s_] is not None and cuentas["madmom"][s_]["saturacion_db"] is not None]
    if sat:
        conq = [x for x, f in sat if f >= 0.3]
        sinq = [x for x, f in sat if f < 0.3]
        xa = auc(conq, sinq)
        print(f"  {'mix distortion (dB) per song':46} songs with 30 %+ official fifths {q(conq)} (n {len(conq)}) | "
              f"the rest {q(sinq)} (n {len(sinq)}) | AUC {'-' if xa is None else f'{xa:.3f}'}")
        resumen_d["saturacion"] = {"auc": None if xa is None else round(xa, 3), "con_quintas": conq, "sin": sinq}
    salida = ruta_resultado(f"{a.label or 'chordrules-' + Path(a.output).name}")
    salida.parent.mkdir(parents=True, exist_ok=True)
    salida.write_text(json.dumps({"output": str(a.output), "source": a.source,
        "params": c.G1_PARAMS, "gate_songs": sorted(puerta), "summary": resumen,
        "rule1_on": ok1, "rule2_on": ok2, "e1_winner": ganadora, "diagnostic": resumen_d,
        "variants": {n: f for n, f in resultados.items()}},
        ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"-> {salida}")


def main():
    ap = argparse.ArgumentParser(description="auto-cdlc evaluation bench (roadmap B1)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("reference", help="freeze a hand-corrected .gp5 as a reference")
    s.add_argument("folder", help="the song's folder in output (the run the .gp5 came from)")
    s.add_argument("gp5", help="the corrected .gp5")
    s.add_argument("--name", help="name of the reference (default: the folder's name)")
    s.add_argument("--no-bars", action="store_true", help="the bars of that run are wrong: don't score bars")
    s = sub.add_parser("synthetic", help="references from desarrollo/pruebas/sintetico.py cases")
    s.add_argument("bench")
    s.add_argument("--prefix", default="synthetic-")
    s = sub.add_parser("evaluate", help="score an output folder against every reference")
    s.add_argument("output", nargs="?", help="default: the latest bench run (datos/outputs)")
    s.add_argument("--label", help="name of the result (default: the version that made the output)")
    s = sub.add_parser("compare", help="compare two results")
    s.add_argument("a"); s.add_argument("b")
    s = sub.add_parser("tuning", help="P2 and P3: how often the bass's tuning is wrong, and where the right one gets lost (no "
                       "audio; the bench's run and the songs of datos/rs1)")
    s.add_argument("--stage", choices=["p1", "p2", "p3"], default="p2", help="p1: split the songs of datos/rs1 (once)")
    s.add_argument("--group", choices=["decide", "confirm"], default="decide", help="confirm: totals only")
    s.add_argument("--run", default="0.9.3-b2", help="the old songs' bench run (default: 0.9.3-b2)")
    s.add_argument("--new-run", default="p2", help="the new songs' run in datos/rs1 (default: p2)")
    s = sub.add_parser("learn", help="what the official arrangements can teach (P1's groups of songs, from what the runs kept). Q9: the pick "
                       "index of today against the official bassPick; q31: which of our notes are right; q32: the costs of the hand fingering; q33: the bass's "
                       "tuning by a linear score; q34: a pick by four measures")
    s.add_argument("--stage", choices=["q9", "q31", "q32", "q33", "q34"], default="q9")
    s.add_argument("--group", choices=["decide", "confirm"], default="decide", help="confirm: once, in totals only, if decide passes")
    s.add_argument("--run", default="0.9.3-b2", help="the old songs' bench run (default: 0.9.3-b2)")
    s.add_argument("--new-run", default="p2", help="the new songs' run in datos/rs1 (default: p2)")
    s.add_argument("--label", help="name of the result (default: the stage)")
    s = sub.add_parser("fingering", help="B6: finger again an output's notes under many hand costs (no audio)")
    s.add_argument("output", nargs="?", help="default: the latest bench run (datos/outputs)")
    s = sub.add_parser("techniques", help="B2: techniques again under several thresholds, from a run's contorno.npz (no audio)")
    s.add_argument("output", nargs="?", help="default: the latest bench run with contorno.npz (datos/outputs)")
    s.add_argument("--only", choices=["safe", "all"], help="only that mode as it is (and off)")
    s = sub.add_parser("sections", help="A12: named sections again under several thresholds, from any run (no audio processing)")
    s.add_argument("output", nargs="?", help="default: the latest bench run (datos/outputs)")
    s.add_argument("--no-lyrics", action="store_true", help="don't use lyrics at all")
    s.add_argument("--refresh-lyrics", action="store_true", help="ask LRCLIB again (default: datos/lyrics)")
    s.add_argument("--offline", action="store_true", help="only the lyrics already in datos/lyrics")
    s = sub.add_parser("dd", help="B11b: difficulty levels graded by the beat and by the hand, against the official "
                                  "levels, from any run (no audio)")
    s.add_argument("output", nargs="?", help="default: the latest bench run (datos/outputs)")
    s.add_argument("--only", action="store_true", help="only notes, hand and riff as they are, no variants")
    s = sub.add_parser("mutes", help="B3: dead notes against the official ones, under several thresholds, from any run "
                                     "(no audio processing)")
    s.add_argument("output", nargs="?", help="default: the latest bench run (datos/outputs)")
    s.add_argument("--only", action="store_true", help="only the thresholds as they are, no variants")
    s.add_argument("--no-contour", action="store_true", help="don't work out candidates from contorno.npz (older runs)")
    s = sub.add_parser("durations", help="B14: the end of our notes against the official ones, as they came out and "
                                         "cut by the bass loudness under several thresholds, from any run (no audio)")
    s.add_argument("output", nargs="?", help="default: the latest bench run (datos/outputs)")
    s.add_argument("--only", action="store_true", help="only off and on as they are, no variants")
    s.add_argument("--no-contour", action="store_true", help="don't work out note ends from contorno.npz (older runs)")
    s = sub.add_parser("times", help="A5: seconds per phase (MDX, Demucs, beats, transcription, rest) of a run, "
                                     "and a second run against it (no audio)")
    s.add_argument("output", help="a run folder (datos/outputs/<run>) or a result (datos/results/<label>.json or <label>)")
    s.add_argument("other", nargs="?", help="another run to compare with the first")
    s = sub.add_parser("guitar", help="G1: a guitar transcription (Rocksmith XML) against the official guitar "
                                      "arrangements: chords per beat and single notes (no audio)")
    s.add_argument("output", help="an output folder with a guitar XML in each song's folder")
    s.add_argument("--file", default="*_guitar_RS2.xml", help="the guitar XML of each song folder (default: "
                                                               "*_guitar_RS2.xml, the one auto-cdlc writes)")
    s.add_argument("--ref", choices=list(TIPOS_GUITARRA), help="score chords and single notes against this official "
                   "arrangement (default: chords against rhythm, else combo, else lead; notes against lead, combo, rhythm)")
    s.add_argument("--label", help="name of the result (default: guitar-<output folder>)")
    s = sub.add_parser("chords", help="chord baseline before G1: madmom's chord recognizer on the mix and on Demucs' "
                                      "'other' stem, on a run's beat grid, scored like 'guitar'")
    s.add_argument("output", nargs="?", help="the bench run whose beat grid is used (default: the latest)")
    s.add_argument("--source", default="mix,other",
                   help="comma list of mix, other, g6s (guitar stem of htdemucs_6s), gsw (guitar stem of BS-Roformer "
                        "SW) (default: mix,other)")
    s.add_argument("--recognizer", default="cnn,deepchroma",
                   help="comma list of cnn, deepchroma (madmom), btc (BTC, large vocabulary) (default: cnn,deepchroma)")
    s.add_argument("--ref", choices=list(TIPOS_GUITARRA), help="as in 'guitar'")
    s.add_argument("--quiet", action="store_true", help="only the per-song table of the grid variants")
    s.add_argument("--label", help="name of the result (default: chords-<run>)")
    s = sub.add_parser("chordrules", help="G1: the guitar chords as auto-cdlc writes them (--guitar chords), with the G1 "
                                          "rules and variants, from the madmom segments 'chords' saved (no separation, no madmom)")
    s.add_argument("output", nargs="?", help="the bench run whose grid 'chords' used (default: the latest with chords)")
    s.add_argument("--source", default="mix", choices=["mix", "other"], help="madmom's segments on the mix (default) "
                   "or on Demucs' 'other' stem")
    s.add_argument("--ref", choices=list(TIPOS_GUITARRA), help="as in 'guitar'")
    s.add_argument("--only", action="store_true", help="only madmom, fifths, notes only and the rule (no variants)")
    s.add_argument("--label", help="name of the result (default: chordrules-<run>)")
    s = sub.add_parser("muscriptor", help="G4 stage 2: MuScriptor's guitar notes (CPU, through uvx) scored against the "
                                          "official guitar arrangements, against madmom on the mix")
    s.add_argument("--model", default="small", choices=["small", "medium", "large"], help="MuScriptor's size (small)")
    s.add_argument("--source", default="mix", help="comma list of mix, g6s, gsw (guitar stems kept by 'chords')")
    s.add_argument("--baseline", default="g4-e1", help="the 'chords' result to compare with (default: g4-e1)")
    s.add_argument("--ref", choices=list(TIPOS_GUITARRA), help="as in 'guitar'")
    s.add_argument("--label", help="name of the result (default: muscriptor-<model>; with --hybrid, g4-hib; with "
                   "--stage 2c, g4-2c; i8, g4-i8; f1, f1; j5b, j5b; j6b, j6b; k1, k1; l4, l4)")
    s.add_argument("--hybrid", action="store_true", help="G4 stage 2b: no MuScriptor run; the diagnostic of its ch_compat "
                   "and the MuScriptor + madmom hybrids, from the caches of 'muscriptor' and 'chords' only")
    s.add_argument("--run", default="0.9.3-b2", help="with --hybrid or --stage 2c, i8, j4, f1 or j5b: the bench run whose grid 'chords' "
                   "used (default: 0.9.3-b2)")
    s.add_argument("--stage", choices=["2b", "2c", "i8", "j4", "f1", "j5b", "j6b", "k1", "l4", "m0", "m2", "m5", "n1", "n3", "n5", "b2", "g1", "g2", "d1", "r1", "s1", "q1", "q15", "q16"], help="with --hybrid: 2b (default) or 2c, G4 stage 2c: "
                   "diagnostics I1 and I2 and, for what separates, I3 and H-c with the gate PUERTA_G4_2C (I7), caches "
                   "only; --stage 2c alone implies --hybrid. i8: MuScriptor's guitar as auto-cdlc writes it (--guitar "
                   "muscriptor) against MuScriptor as it is, from the caches (label g4-i8). j4: "
                   "that guitar without the anchors the hand doesn't need, against as it is, caches only (label j4). f1: roadmap F1, the "
                   "diagnostics J5 (MuScriptor's bass as a third opinion, on --run) and J6 (lead or rhythm guitar), "
                   "caches only (label f1). j5b: roadmap J5b, our bass notes rewritten with MuScriptor's bass as a third "
                   "opinion (V1 to V4) and scored, caches only (label j5b). j6b: lead or rhythm guitar by "
                   "stereo image and register, from the caches and the bench audio (label j6b). k1: the guitar stem split in Lead and "
                   "Rhythm by Listra92: which track each note sounds in (label k1); it always uses the g6s stem. l4: do Basic Pitch or the energy of "
                   "the g6s guitar stem tell MuScriptor's right guitar notes from its wrong ones? (label l4). m0, m2, m5: guitar roadmap of 27-12-2026, "
                   "from the caches, each its own label: string and fret, notes lost and long notes of the guitar as written; do "
                   "MuScriptor's lengths tell the long notes?; do the decay or the brightness of the g6s stem tell the palm-muted "
                   "notes?; b2, g1, g2: MuScriptor's bass with the tuning its own notes choose, the guitar on that tuning, and "
                   "a simple guitar of chords on the strong beats, from the caches; d1: Dettato's guitar on six development "
                   "songs, alone and as a second opinion on MuScriptor's (runs what is missing: hours); r1: "
                   "the same with Riley's guitar model on the guitar stem; s1: only the guitar notes that MuScriptor and Riley agree on, on "
                   "the other development songs; q1: MuScriptor's bass with our notes where it goes quiet, caches only; q15: "
                   "FiloBass on the bass stem of six development songs, as a second opinion on our bass (runs what is missing: minutes); "
                   "q16: Guitab's string and fret for the notes of MuScriptor's guitar, development songs in standard E")
    s.add_argument("--output", help="with --stage q1: if the bench can't judge, count the silences in this output folder (read only)")
    s.add_argument("--plan", action="store_true", help="with --stage k1, d1, r1, s1, q15 or q16: only say what is missing and about how long it "
                   "would take; nothing is downloaded or separated")
    s.add_argument("--tables", action="store_true", help="with --stage 2c or i8: also the per-song tables of MuScriptor "
                   "and madmom as they are")
    s = sub.add_parser("basicpitch", help="B5 (phase B1): rule 5's diagnostic of Basic Pitch on the bass stems a run kept: "
                                          "alone, as support for our notes, for their pitch, for the notes we miss")
    s.add_argument("output", nargs="?", help="a bench run with saved stems (default: the latest)")
    s.add_argument("--force", action="store_true", help="run Basic Pitch again even if basicpitch.npz is there")
    s.add_argument("--label", help="name of the result (default: basicpitch-<run>)")
    s = sub.add_parser("splits", help="B15 (phase B2): rule 5's diagnostic of the long notes we split in two: same-pitch "
                                      "pairs of our notes against the official chart and the rise of the bass at the second one")
    s.add_argument("output", nargs="?", help="a bench run with saved stems (default: the latest)")
    s.add_argument("--label", help="name of the result (default: splits-<run>)")
    s = sub.add_parser("idmt", help="fingering (and with --notes, transcription) on IDMT-SMT-Bass-Single-Track")
    s.add_argument("folder")
    s.add_argument("--notes", action="store_true", help="also transcribe each track's audio")
    s.add_argument("--label")
    s = sub.add_parser("prepare", help="references and audio from the songs on the Rocksmith 2014 disc")
    s.add_argument("psarc_pos", nargs="?", metavar="PSARC", help="the same as --psarc (a file dropped on preparar.bat)")
    s.add_argument("--psarc", help="the game's songs.psarc (default: found next to the dlc folder), or any .psarc")
    s.add_argument("--all", action="store_true", help="every song with a bass arrangement, not only the 20")
    s.add_argument("--again", action="store_true", help="take out again songs that are already in the bench")
    s = sub.add_parser("run", help="process the bench audio with this version and score it")
    s.add_argument("--label", help="name of the result (default: the program's version)")
    s.add_argument("--separation", choices=["mdx", "demucs", "auto"],
                   help="bass separation model; auto = MDX and Demucs, one kept per song (default: config.txt, normally auto)")
    s.add_argument("--fingering", choices=["classic", "hand"],
                   help="fingering to measure (default: the one in config.txt); the label gets -hand")
    s.add_argument("--crepe-octave", choices=["crepe", "pyin"],
                   help="who decides the octave when CREPE and pYIN differ by one (default: config.txt); "
                        "with pyin the label gets -pyin")
    s.add_argument("--quantize", choices=["hard", "soft"],
                   help="quantization to measure (B7; default: config.txt); with soft the label gets -soft")
    s.add_argument("--onset-detector", default="mixed", choices=["auto", "mixed", "neural", "librosa"],
                   help="onset detector to measure (default: mixed, the one not yet on by default)")
    s.add_argument("--techniques", choices=["off", "safe", "all"],
                   help="techniques to measure (B2; default: config.txt); with safe or all the label gets it and each "
                        "song keeps contorno.npz for 'techniques'")
    s.add_argument("--dd", choices=["notes", "hand"],
                   help="how the difficulty levels are graded (B11b; default: config.txt); with hand the label gets -ddhand")
    s.add_argument("--mutes", choices=["off", "on"],
                   help="dead notes to measure (B3; default: config.txt); with on the label gets -mutes. Every run keeps "
                        "each song's muertas.json for 'mutes'")
    s.add_argument("--durations", choices=["off", "on"],
                   help="note durations to measure (B14; default: config.txt); with on the label gets -durations. Every "
                        "run keeps each song's duraciones.json for 'durations'")
    s.add_argument("--resume", action="store_true",
                   help="go on with a run that stopped: songs already processed in its folder are not done again")
    s.add_argument("--no-stems", action="store_true",
                   help="don't keep each song's stems (by default every run keeps them as .ogg in stems/, ~30 MB a song)")
    s.add_argument("--songs", metavar="NAMES",
                   help="only the songs whose name has one of these texts (comma list); the label gets -some")
    s.add_argument("--long-lead-in", choices=["yes", "no"],
                   help="L2, more silence in front of an early first note (default: config.txt); with yes the label gets "
                        "-leadin. Compare with 'same': notes and beats, the added silence aside")
    s.add_argument("--sections", choices=["fixed", "named"],
                   help="sections to measure (A12; default: config.txt); with named the label gets -named. Offline, so "
                        "without lyrics: for the lyrics use 'sections' on the run")
    s = sub.add_parser("same", help="A2: two runs of the same songs (two output folders, or two song folders): stems "
                                     "and notes against each other (the Demucs seed makes them equal)")
    s.add_argument("a"); s.add_argument("b")
    for nombre, sp in sub.choices.items():
        # Banco 2 (roadmap A3): which set a command reads (rule 6: the validation set only in totals)
        if nombre in ("fingering", "techniques", "sections", "dd", "mutes", "durations", "guitar", "chords", "chordrules",
                      "basicpitch", "splits", "muscriptor",
                      "run", "prepare", "evaluate"):
            defecto = {"prepare": "both", "evaluate": None}.get(nombre, "dev")
            sp.add_argument("--set", choices=["dev", "validation", "both"], default=defecto,
                            help={"prepare": "which songs to take out: the 20 development ones, the validation set "
                                             "(the other songs with bass of songs.psarc) or both (default)",
                                  "evaluate": "development, validation or both (default: development, and validation "
                                              "if the run has its songs)",
                                  "run": "which songs to process: development (default), validation or both"}.get(
                                nombre, "development songs (default), validation songs (only their totals: rule 6) or both"))
            sp.add_argument("--show-validation", action="store_true",
                            help="also show the validation songs one by one (rule 6: never to choose thresholds)")
    a = ap.parse_args()
    for nombre in ("fingering", "techniques", "sections", "dd", "mutes", "durations", "guitar", "chords", "chordrules",
                   "basicpitch", "splits", "muscriptor"):
        if a.cmd == nombre:
            return por_conjuntos(globals()["cmd_" + nombre])(a)
    {"reference": cmd_reference, "same": cmd_same, "synthetic": cmd_synthetic, "evaluate": cmd_evaluate, "compare": cmd_compare,
     "idmt": cmd_idmt, "fingering": cmd_fingering, "prepare": cmd_prepare, "run": cmd_run,
     "techniques": cmd_techniques, "sections": cmd_sections, "dd": cmd_dd, "mutes": cmd_mutes,
     "durations": cmd_durations, "tuning": cmd_tuning, "learn": cmd_learn, "times": cmd_times, "guitar": cmd_guitar, "chords": cmd_chords,
     "chordrules": cmd_chordrules}[a.cmd](a)


if __name__ == "__main__":
    main()
