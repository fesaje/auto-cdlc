"""
auto_cdlc.py - From audio files to bass CDLC for Rocksmith 2014 (4-string bass).

Usage (normally through process.bat):
    uv run auto_cdlc.py                        -> processes everything in the "input" folder
    uv run auto_cdlc.py song.mp3 other.flac    -> processes those files
    uv run auto_cdlc.py folder/                -> processes every audio file in that folder
    uv run auto_cdlc.py --rebuild output/<song> -> rebuilds the .psarc after editing the XMLs by hand
Main options (run with --help for all of them):
    --output FOLDER    results folder (default "output")
    --force            process again songs that already have results

For each song it creates output/<name>/ with:
    <name>.ogg          audio with a silent lead-in (open it in EOF with File > New)
    <name>.svl          beat map (EOF: File > Import > Sonic Visualiser)
    <name>.gp5          bass tab (EOF: File > Import > Guitar Pro > PART REAL_BASS)
    <name>_bass_RS2.xml Rocksmith arrangement (plus _bass2 simplified and _vocals lyrics)
    <name>.rs2dlc       DLC Builder project
    <name>_AB.mp3       left = real bass, right = synthesised tab (check with headphones)
    <name>_clics.mp3    the song with a click on every beat (higher on beat 1)
    <name>.mid          the transcription as MIDI
    informe.txt         processing report
and the .psarc in the psarc folder (or the one set in config.txt).

Note: identifiers and most of the comments in the analysis code are still in Spanish; the parts users
and contributors touch most (configuration, batches, packaging, updates) are commented in English.
"""
import contextlib
import re
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")

import numpy as np

AQUI = Path(__file__).resolve().parent
VERSION = "1.0.4"
REPO = "https://github.com/fesaje/auto-cdlc"
UA = f"auto-cdlc/{VERSION} (+{REPO})"
ENVIOS_URL = "https://auto-cdlc-envios.auto-cdlc.workers.dev"
# Windows, Linux (Rocksmith through Steam/Proton, Wwise through Wine) and macOS (beta, Apple Silicon)
SISTEMA = "win" if os.name == "nt" else "mac" if sys.platform == "darwin" else "linux"
EXT_LANZADOR = {"win": ".bat", "linux": ".sh", "mac": ".command"}[SISTEMA]  # voluntary results server (Cloudflare Worker); config.txt: upload_server
CONF_ENVIO = "preguntar"  # send_results: preguntar (ask) / si (yes) / no
ENVIAR = False            # decided for each batch
SIN_INTERNET = False      # --offline or online = no in config.txt
DIAG = {}                 # diagnostics of the current song (filled by each stage; saved to diagnostico.json)


FASES = ("separacion_mdx", "separacion_demucs", "pulso_en_total", "transcripcion")


def cerrar_fases(total):
    """DIAG['fases_s'] with 'resto' and 'total': the phases that add up to the song's wall-clock time (MDX and
    Demucs separation, the wait for the beats, which run alongside the separation, and transcription), the rest
    (decoding, quantising, fingering, files, .psarc) and 'pulso' (the beats' own time, as information)."""
    f = DIAG.setdefault("fases_s", {})
    for n in FASES + ("pulso",):
        f.setdefault(n, 0.0)
    f["total"] = round(total, 1)
    f["resto"] = round(max(0.0, total - sum(f[n] for n in FASES)), 1)
    return f


def texto_fases(f):
    """One line for informe.txt (roadmap A5)."""
    if not f:
        return "-"
    partes = [f"{T('separación MDX', 'MDX separation')} {f['separacion_mdx']:.0f} s"]
    if f.get("separacion_demucs"):
        partes.append(f"Demucs {f['separacion_demucs']:.0f} s")
    partes += [T(f"pulso {f['pulso']:.0f} s (a la vez que la separación; añade {f['pulso_en_total']:.0f} s)",
                 f"beats {f['pulso']:.0f} s (alongside the separation; adds {f['pulso_en_total']:.0f} s)"),
               f"{T('transcripción', 'transcription')} {f['transcripcion']:.0f} s",
               f"{T('resto', 'rest')} {f['resto']:.0f} s"
               + (T(f" (con la guitarra de acompañamiento, {f['guitarra']:.0f} s)",
                    f" (with the guitar accompaniment, {f['guitarra']:.0f} s)") if f.get("guitarra") else "")
               + (T(f" (con el bajo de MuScriptor, {f['bajo_muscriptor']:.0f} s)",
                    f" (with MuScriptor's bass, {f['bajo_muscriptor']:.0f} s)") if f.get("bajo_muscriptor") else "")]
    return " | ".join(partes)


class fase:
    """Roadmap A5: adds the wall-clock seconds of a step to DIAG['fases_s'][name] (a song can run a step twice:
    MDX and Demucs each transcribe). Used as `with fase("transcripcion"):`."""
    def __init__(self, *nombres):
        self.nombres = nombres

    def __enter__(self):
        self.t = time.perf_counter()

    def __exit__(self, *_):
        f = DIAG.setdefault("fases_s", {})
        for n in self.nombres:
            f[n] = round(f.get(n, 0.0) + time.perf_counter() - self.t, 1)
COMPILAR = True           # build the .psarc with tools/cdlc-pack
CARPETA_PSARC = None
WWISE = None
SIN_PSARC = []   # songs of the batch that ended without a .psarc: (file, reason)
REVISAR = []     # songs of the batch whose tab may be unreliable: (file, level, reasons)


def motivos_revisar(diag):
    """Signs that the tab may be weak, with thresholds taken from the uploaded results: unsteady beat,
    doubtful downbeat, many odd bars, notes that don't fit the grid or barely measurable pitch."""
    b, p = diag.get("beats", {}), diag.get("deteccion_pulso", {})
    q, t = diag.get("cuantizacion", {}), diag.get("transcripcion", {})
    m = []
    tmin, tmax = b.get("tempo_compas_min"), b.get("tempo_compas_max")
    if (p.get("madmom_beats_inestables_pct") or 0) >= 15 or (b.get("beats_saltados_o_dobles") or 0) >= 30 \
            or (tmin and tmax and tmax / tmin > 1.6):
        m.append(T("pulso inestable", "unsteady beat"))
    if b.get("confianza_tiempo_1", 1) < 0.7:
        m.append(T("tiempo 1 dudoso", "doubtful downbeat"))
    if len(b.get("compases_irregulares") or []) >= 5:
        m.append(T("muchos compases irregulares", "many odd bars"))
    if q.get("alineacion", 1) < 0.08:
        m.append(T("notas fuera de la rejilla", "notes off the grid"))
    if t.get("tramas_con_tono_fiable_pct", 100) < 5:
        m.append(T("tono del bajo poco claro", "unclear bass pitch"))
    return m


def nivel_fiabilidad(motivos):
    """alta / media / baja from the reasons of motivos_revisar (none, one, two or more)."""
    return ("alta", "media", "baja")[min(2, len(motivos))]


# ---------------- reliability mark in the game's title (roadmap C3, A16) ----------------
# With reliability_mark = yes (or --reliability-mark yes, also per song with --regenerate and Retouch) a song of
# medium or low reliability gets a short tag at the END of its title in the game: "Title [?]" or "Title [??]".
# The title's SortValue keeps the plain title, so the game's alphabetical order doesn't change, and neither does
# the DLC key nor the .psarc's name (cdlc-pack names it from the SortValue). High reliability: no tag.
MARCAS_FIABILIDAD = {"media": " [?]", "baja": " [??]"}


def quitar_marca_fiabilidad(titulo):
    """The title without the reliability tag, if it has one."""
    titulo = titulo or ""
    for m in sorted(MARCAS_FIABILIDAD.values(), key=len, reverse=True):
        if titulo.endswith(m):
            return titulo[:-len(m)]
    return titulo


def titulo_en_juego(titulo, nivel, marca=True):
    """The title the game shows: with the tag of a medium or low reliability if marca, else the plain one."""
    titulo = quitar_marca_fiabilidad(titulo)
    return titulo + MARCAS_FIABILIDAD.get(nivel, "") if marca else titulo


def fiabilidad_cancion(carpeta, diag=None):
    """Reliability level (alta / media / baja) of a processed song, from its diagnostico.json; None if unknown
    (songs from before 0.5)."""
    import json
    if diag is None:
        try:
            diag = json.loads((Path(carpeta) / "diagnostico.json").read_text(encoding="utf-8"))
        except Exception:
            return None
    nivel = (diag.get("fiabilidad") or {}).get("nivel")
    return nivel if nivel in ("alta", "media", "baja") else None


def poner_marca_fiabilidad(proyecto_path, marca, nivel):
    """Puts (marca True) or takes away the reliability tag in the project's title. Returns the title it leaves."""
    import json
    proyecto_path = Path(proyecto_path)
    pr = json.loads(proyecto_path.read_text(encoding="utf-8"))
    limpio = quitar_marca_fiabilidad(pr["Title"]["Value"])
    nuevo = titulo_en_juego(limpio, nivel, marca)
    titulo = {"Value": nuevo, "SortValue": a_ascii(limpio)}
    if pr["Title"] != titulo:
        pr["Title"] = titulo
        proyecto_path.write_text(json.dumps(pr, ensure_ascii=False, indent=2), encoding="utf-8")
    return nuevo


def marca_de_cancion(carpeta, analisis=None, proyecto=None):
    """Whether a processed song has the reliability tag on: analisis.json's marca_fiabilidad, else its title."""
    if analisis and "marca_fiabilidad" in analisis:
        return bool(analisis["marca_fiabilidad"])
    if proyecto:
        t = (proyecto.get("Title") or {}).get("Value") or ""
        return quitar_marca_fiabilidad(t) != t
    return False
ATAQUE_POR_PICO = True     # ritmo de cada nota desde el pico del ataque (ver transcribir)
PARTIR_REPETIDAS = True    # split long notes where the bass plucks again; config.txt: split_repeated
UMBRAL_REATAQUE_DB = 3.0   # minimum energy rise to count as a new pluck; config.txt: reattack_threshold_db
DETECTOR_POR_DEFECTO = "librosa"   # what "auto" means; "mixed" once the bench shows it is better (rule 2)
DETECTOR_ATAQUES = DETECTOR_POR_DEFECTO  # mixed | neural (madmom RNN only) | librosa; config.txt: onset_detector
UMBRAL_ATAQUE_NEURAL = 0.15  # peak threshold of the neural onset activation (0-1)
LETRA = True               # look up lyrics on LRCLIB; config.txt: lyrics
ARREGLO_SIMPLE = 2         # None = sin segundo arreglo; 0 compás, 1 medio compás, 2 tiempo, 3 corchea
NOMBRES_SIMPLE = {0: "una nota por compás", 1: "una por medio compás", 2: "una por tiempo", 3: "una por corchea"}
NOMBRES_SIMPLE_EN = {0: "one note per bar", 1: "one per half bar", 2: "one per beat", 3: "one per eighth note"}
VELOCIDAD_SCROLL = 1.3     # in-game note speed; config.txt: scroll_speed
VELOCIDAD_AUTO = False     # "auto": proporcional al tempo (VELOCIDAD_SCROLL es la de 120 BPM)
VELOCIDAD_LIMITES = (0.9, 2.2)
MADMOM_INESTABLE = 0.03    # % de beats de madmom fuera de sitio a partir del cual se usan los de Beat This!
TONO_MODO = "auto"         # in-game bass tone; config.txt: bass_tone
TONO_CREPE = True          # pitch of each note with CREPE (more reliable on low notes than pYIN); config.txt: crepe_pitch
# When CREPE and pYIN disagree by exactly an octave: crepe = CREPE wins (as up to 0.8.5); pyin = pYIN keeps the
# octave (CREPE, fed the audio an octave up, can jump an octave up on the lowest notes: Deluxe - Gigante, 44 G1
# written as G2). auto = OCTAVA_POR_DEFECTO (crepe until the bench shows pyin is better, rule 2).
# config.txt: crepe_octave
OCTAVA_POR_DEFECTO = "crepe"
OCTAVA_CREPE = OCTAVA_POR_DEFECTO
# Quantization (roadmap B7). hard: every note on the sixteenth grid (up to 0.8.6). soft: in Rocksmith each note
# is moved only part of the way to its grid position, keeping some of the feel, and in sections where the bass
# plays in triplets or with a shuffle the grid is the triplet one. The .gp5 keeps the hard sixteenth grid.
# auto = CUANTIZACION_POR_DEFECTO (hard until the bench shows soft is better, rule 2). config.txt: quantize
CUANTIZACION_POR_DEFECTO = "hard"
CUANTIZACION = CUANTIZACION_POR_DEFECTO
SUAVE_CONSERVA = 0.4       # soft: share of the distance to the grid that is kept (the note moves 60 %)
TERNARIO_VENTANA = 4       # beats each side of a note used to decide whether its section is binary or ternary
TERNARIO_MIN_NOTAS = 4     # off-beat notes needed in the window to decide
TERNARIO_RAZON = 0.6       # ternary when at least this share of those notes is nearer the triplet grid
MICRO = {}                 # slot -> where the note really is (float slot) and the grid chosen; set by cuantizar
# Techniques (roadmap B2), read from the pitch contour (f0 of CREPE and pYIN) of each note: slides, hammer-ons and
# pull-offs, bends with their curve, and (only with "all") vibrato and slides to nowhere at the end of a note.
# off: none (up to 0.8.7). safe: only marks that both pitch trackers see and that pass strict thresholds
# (precision first, rule 4). all: looser thresholds and every technique. auto = TECNICAS_POR_DEFECTO = off: on the
# bench (0.8.8, 20 official charts) only 6-7 % of the slides marked are right; in real stems a pluck hardly gets
# louder, so plucks and techniques look alike. Closed as an option (control session 04-12-2026); techniques come
# back only with a trained detector (roadmap B4). config.txt: techniques
TECNICAS_POR_DEFECTO = "off"
TECNICAS_MODO = TECNICAS_POR_DEFECTO
# Song structure (roadmap A12): sections with names (intro, verse, chorus, solo...) found from the bars that repeat
# in the mix and from the synced lyrics (the lines that come back are the chorus); phrases are cut at the section
# starts and then every 4 bars, and the preview starts at the first chorus. fixed: every section is a "riff" every
# 8 bars and phrases every 4 (up to 0.8.8). named: the new structure. auto = SECCIONES_POR_DEFECTO = fixed: on the
# bench (04-12-2026, 20 official charts, 17 with lyrics) the boundaries are no better than fixed ones (F within 2 bars
# 0.645 vs 0.639) and only 37 % of the bars called chorus are one; the preview lands in a chorus as often as the
# loudest part (17 %). Closed as an option; it stays for testing (banco.py sections, secciones.bat). config.txt: sections
SECCIONES_POR_DEFECTO = "fixed"
SECCIONES_MODO = SECCIONES_POR_DEFECTO
# Every section name the game knows (Rocksmith2014.NET, AttributesCreation.getSectionUIName): any other name makes
# the build fail. auto-cdlc only writes some of them.
NOMBRES_SECCION = ("fadein", "fadeout", "buildup", "chorus", "hook", "head", "bridge", "ambient", "breakdown",
                   "interlude", "intro", "melody", "modbridge", "modchorus", "modverse", "outro", "postbrdg",
                   "postchorus", "postvs", "prebrdg", "prechorus", "preverse", "riff", "silence", "solo",
                   "transition", "vamp", "variation", "verse", "tapping", "noguitar")
SEC_PARAMS = {
    "min_compases": 4,       # shortest section
    "kernel": 4,             # half width (bars) of the checkerboard kernel that finds the changes
    "umbral": 0.30,          # a change needs at least this novelty (0-1)
    "ajuste": 0.8,           # a boundary moves 1-2 bars to make its section a multiple of 4 bars if novelty there >= this share
    "grupo": 0.55,           # two sections are the same part (verse, chorus...) from this similarity (0-1)
    "voz": 0.25,             # a section is sung when the lyric lines cover at least this share of it
    "estribillo": 0.6,       # a sung section is a chorus when at least this share of its lines come back elsewhere
    "solo_min": 8,           # an instrumental section in the middle is a solo from this length (bars) if it is unique
    "unir_max": 16,          # neighbouring sections with the same name are joined up to this length (bars)
    "letra_bonus": 0.35,     # novelty added where the lyrics change from repeated lines to new ones (or back)
    "un_estribillo": True,   # only one part (group) can be the chorus, and only if it comes at least twice
}
PREVIEW_ANTES_S = 2.0      # the preview starts this much before the first chorus, so the fade-in ends as it begins
TECNICAS = {}              # slot -> technique of the note on that slot; set by asignar_tecnicas
ENLACES = set()            # slots of notes that must be on the same string as the note before (legato, slides)
TRASTEADAS = set()         # slots of notes that can't be on an open string (slides, bends, vibrato)
CONTORNO_FPS = 100         # frames per second of the saved pitch contour (CREPE's rate)
LIGADO_CUERDA = 4.0        # fingering cost of a slide's or legato's second note on another string
AUDIO_TEC_SR = 2000        # the bass is kept at this rate for the fine pitch of the techniques (up to 1 kHz)
# Thresholds per mode: (safe, all). Times in s, pitches in semitones, energies in dB. Starting values from the
# synthetic cases (desarrollo/pruebas/tecnicas.py); the bench calibrates them (banco.py techniques).
TEC_PARAMS = {
    "safe": {"guarda": 0.03, "tono_min_per": 0.5, "acuerdo": True, "voz_min": 0.7, "caida_max_db": 8.0,
             "ataque_debil_db": 1.5, "ataque_debil_rel": 1.2, "hueco_max": 0.03, "golpe_db": 2.5,
             "slide_min_st": 2, "slide_min_s": 0.055, "slide_max_s": 0.6, "slide_enlace_min": 0.10,
             "escalones_min": 0.6, "legato_max_s": 0.045, "legato_max_st": 5, "bend_min_st": 0.4,
             "bend_max_st": 1.3, "bend_max_par": 1, "bend_subida_min_s": 0.05, "vibrato": False, "slide_final": False,
             "usar": ("slide", "legato", "bend")},
    "all": {"guarda": 0.025, "tono_min_per": 0.4, "acuerdo": False, "voz_min": 0.6, "caida_max_db": 10.0,
            "ataque_debil_db": 2.5, "ataque_debil_rel": 1.5, "hueco_max": 0.04, "golpe_db": 3.5,
            "slide_min_st": 2, "slide_min_s": 0.05, "slide_max_s": 0.8, "slide_enlace_min": 0.08,
            "escalones_min": 0.5, "legato_max_s": 0.05, "legato_max_st": 7, "bend_min_st": 0.35,
            "bend_max_st": 2.2, "bend_max_par": 2, "bend_subida_min_s": 0.04, "vibrato": True,
            "vibrato_min_st": 0.25, "vibrato_hz": (3.5, 9.0),
            "slide_final": True, "slide_final_min_st": 3.0,
            "usar": ("slide", "legato", "bend", "vibrato", "unpitched")},
}
# Dead notes / fret-hand mutes (roadmap B3): a pluck in the bass stem with a clear attack, no pitch that pYIN or
# CREPE trust, and a loudness that falls at once, written as a note with mute (an x in the game and in the .gp5).
# Ruled out when a low attack of the rest of the mix (kick, snare body: what leaks into the stem) comes at the
# same time, except off the beat with a weak one (funk ghost notes between the kicks). Precision before coverage
# (rule 4): a missing dead note costs nothing, a wrong one does. off: none (up to 0.9.1). on: marked. auto =
# MUERTAS_POR_DEFECTO = off: measured on the bench (08-12-2026) it got 1 right out of 22 marked (5 %), with no
# threshold close to the 80 % gate, and was closed as an option that is off. config.txt: mutes
MUERTAS_POR_DEFECTO = "off"
MUERTAS_MODO = MUERTAS_POR_DEFECTO
# Thresholds (starting values from how a dead note sounds, not tuned on any data: banco.py mutes tries others).
# Loudness in dB over 20 ms windows of the bass stem (up to 1 kHz); attacks in the low end (under 300 Hz).
MUERTAS_PARAMS = {
    "tono_max": 0.1,          # at most this share of the note's first frames with a pitch pYIN or CREPE trusts
    "ataque_min_db": 9.0,     # clear attack: the loudness jumps at least this much over the 50 ms before
    "nivel_min_db": -30.0,    # and reaches at least this much below the song's loud bass (99th percentile)
    "caida_min_db": 15.0,     # the energy falls at once: this much within caida_s of the peak...
    "caida_s": 0.08,
    "span_min_s": 0.03,       # ... measured before the next note; with less room than this it can't be told
    "plano_min": 0.0,         # spectral flatness of its first 64 ms (0 tonal, 1 noise); 0 = not used
    "resto_ms": 15,           # a low attack of the rest of the mix this close: kick or snare leaking...
    "resto_min_db": 3.0,      # ... when it rises at least this much in 30 ms
    "resto_rel_max_db": 6.0,  # ... and the bass stem's low end is at most this much louder than the rest's there (a
                              # leak is quieter than the drum it comes from; a dead note over a soft drum is louder)
    "contratiempo_db": 12.0,  # off the beat, only a rest attack rising at least this much (a kick) rules it out
}
MUERTAS_CANDIDATAS = []    # the last song's candidates with their measures (muertas.json; set by tab_desde_notas)
DD_MUERTA_DESDE = 3        # dead notes join the difficulty levels from this beat step on (3 = eighths)
# Note durations (roadmap B14, idea D3): in the complete arrangement a note ends where it was quantized (the next
# attack unless the loudness fell 30 dB, see transcribir) and gets a sustain when that is a beat or more. off: that
# (up to 0.9.1). on: each note ends where the bass stem's loudness falls corte_db under the note's own peak, or
# where it falls silencio_db under the song's loud bass (whichever comes first; never later than before), it gets a
# sustain only from min_tiempos beats on, and the easy levels' lengthening (a note held up to the next, at most half
# a bar) no longer reaches a phrase's complete version. auto = DURACIONES_POR_DEFECTO = off until the bench column
# (banco.py durations) says it gets closer to the official charts (rule 2). config.txt: durations
# Measured 09-12-2026 (banco.py durations on 0.8.6-auto, 0.9.2-b3 and 0.8.7-all): the criterion fails (official long
# notes: median end error 0.33 beats, p90 1.39, 37 % without a tail; short ones with a tail 9 %), but on hardly moves
# it (0.29 -> 0.29, 19 % -> 18 %, better in 2 of 10 songs): closed as an option that is off, not recommended.
DURACIONES_POR_DEFECTO = "off"
DURACIONES_MODO = DURACIONES_POR_DEFECTO
# Starting values, not tuned on any data: banco.py durations tries others. corte_db and silencio_db must be among
# DUR_NIVELES (the ends kept in duraciones.json); None leaves that cut out.
DUR_PARAMS = {"corte_db": 20, "silencio_db": 45, "min_tiempos": 1.0, "alargar_max": False}
DUR_NIVELES = {"n": (6, 9, 12, 15, 20, 25, 30), "a": (35, 40, 45, 50)}
DURACIONES = {}            # slot -> where the note's loudness falls (float slots; duraciones.json, tab_desde_notas)
DURACIONES_CANDIDATAS = []  # the last song's note ends, as saved in duraciones.json
DD_INICIAL = 0            # % of notes in the easiest level; config.txt: start_difficulty
DD_MODO = "propia"        # propia (own) | dlcbuilder | ninguna (none); config.txt: difficulty
# How the own levels are graded (roadmap B11b). notes: by the beat only (one note per bar, per half bar, per beat,
# per eighth, then all; up to 0.9.0). hand: the same beat skeleton, but from the half-bar step up the new notes that
# make the hand move, cross strings or come fast wait for a later level, so the easy levels keep the notes on the
# strong beats with the hand still. auto = DD_GRADO_POR_DEFECTO = hand since 07-12-2026 (rule 2: bench's DD column,
# banco.py dd, with the hand opening: notes 80.2, hand 81.0, 11 songs up and 1 down; the user played it and accepted
# it). riff (a second try) stays as an option: 76.0. Built on events (time, hand position, strings) so that a
# guitar arrangement can use it with chords (idea C5: one strum per bar in the easiest levels). config.txt: dd
DD_GRADO_POR_DEFECTO = "hand"
DD_GRADO = DD_GRADO_POR_DEFECTO
# hand grading, per beat step (1 half bar, 2 beat, 3 eighth; 0, one note per bar, is never touched): the share of
# B11a's demanding thresholds (UMBRAL_NOTAS_S notes/s, UMBRAL_CAMBIOS_S hand moves/s) a bar may reach at that step,
# and the shortest gap (s) between two of its notes. Starting values, not calibrated: banco.py dd tries others.
DD_MANO = {1: {"densidad": 0.3, "cambios": 0.3, "hueco_s": 0.40},
           2: {"densidad": 0.5, "cambios": 0.5, "hueco_s": 0.25},
           3: {"densidad": 0.75, "cambios": 0.8, "hueco_s": 0.15}}
DD_MANO_PULSO = 0.5       # hand grading: weight of each step off the strong beat when choosing which note waits
# dd = riff (B11b, second try after the bench of 07-12-2026): each phrase's levels take its best-scored notes
# (puntuar_riff) along a density curve instead of the beat steps. curva: share of the phrase's notes in each level,
# from the easiest; the last is always all. With 10 levels the bench's 25/50/75 % levels are levels 2, 5 and 7: the
# official charts have 20, 40 and 70 % of the notes there (ours by the beat: 24, 49 and 79 %). por_compas: the
# first level still has the best note of every bar with notes. Starting values, not calibrated: banco.py dd.
DD_RIFF = {"ritmo": 1.0, "pulso": 0.5, "duracion": 0.5, "tono": 0.3, "silencio": 0.3, "vecinos": 2,
           "curva": [0.06, 0.12, 0.20, 0.27, 0.34, 0.40, 0.55, 0.70, 0.85, 1.0], "por_compas": True}
UMBRAL_CENTS = 30.0       # minimum deviation (cents) to change the Tuning Pitch; config.txt: cents_threshold
CENTS_DISCO = True        # the songs of an album that measure alike share one Tuning Pitch; config.txt: album_cents
CENTS_DISCO_MARGEN = 10.0  # cents from the album's median to count as "alike"
EXTENSIONES = {".mp3", ".wav", ".flac", ".ogg", ".m4a", ".aac", ".opus", ".wma"}

# ---------------- parámetros (los que funcionaron en las pruebas) ----------------
SR = 22050                 # análisis del bajo
HOP = 256
MODELO_BAJO = "kuielab_b_bass.onnx"
# config.txt: separation_model. mdx (default) gives the steadiest pitch; demucs (hdemucs_mmi) puts notes on the
# beat more precisely on clean mixes but loses pitch on dense ones, and takes about 1.5x longer on CPU.
MODELOS_SEPARACION = {"mdx": "kuielab_b_bass.onnx", "demucs": "hdemucs_mmi.yaml"}
# separation_model = auto (roadmap B8): MDX first, then Demucs too, and each song keeps one. Demucs wins unless it
# loses the pitch (under AUTO_TONO_MIN % of frames with reliable pitch) or invents notes (AUTO_RAZON_NOTAS times
# MDX's notes or more: bleed on slow songs and long notes); it always wins when MDX has no pitch (under
# AUTO_TONO_MDX %). Simulated on the bench (0.8.4 MDX and Demucs runs, 20 songs): 66.51 MDX, 67.88 Demucs,
# 70.27 auto (ceiling 70.78). Any ratio between 1.33 and 1.6 and any minimum between 2.5 and 6.9 % gives the same.
# Takes about twice as long (two separations and two transcriptions). Default since 0.8.7: bench 04-12-2026
# (0.8.6-auto, 20 songs) 72.85 against 69.65 with MDX alone. process.bat asks before each batch whether to take
# the fast way (MDX only) instead; separation_model = mdx makes the fast way permanent.
SEPARACION_AUTO = True
SEPARACION_FIJADA = False  # --separation given for this batch: process.bat doesn't ask
AUTO_TONO_MIN = 5.0
AUTO_RAZON_NOTAS = 1.45
AUTO_TONO_MDX = 7.0
# Demucs is random: shifts = 2 moves the song by a random amount before each pass, so two runs of the same song gave
# different stems (notes F 0.77-0.79 between them, A5). With a fixed seed (roadmap A2, measured 12-12-2026) two runs give
# the same stem and the same notes, and the bench can be repeated. None = random, as before. The environment variable
# AUTO_CDLC_DEMUCS_SEED overrides it (a number, or "off"), to measure.
DEMUCS_SEMILLA = 2014
# torchcrepe adds random noise (numpy's) to the pitch it reads. It only had a fixed seed when Demucs had just run, so the
# same song could change a little with its place in the batch, or when its stems were read back (26-12-2026, J7: F 0.967
# between two equal runs). Now it is always the one it had after Demucs.
CREPE_SEMILLA = 2014
# --keep-stems (the bench, roadmap A3): every stem of every separation is kept, as Ogg Vorbis, in the song's folder
# (stems/<model>_<stem>.ogg), so that commands without audio and the guitar work (G1/G2) can use them later.
GUARDAR_STEMS = False
STEMS_CALIDAD = 6          # Ogg Vorbis quality (about 190 kbit/s stereo): plenty for analysis, a fifth of FLAC
PYIN_MIN_PROB = 0.3        # confianza mínima de pYIN; por debajo decide la CQT
ENERGIA_MIN_DB = -40       # notas más flojas que esto (respecto al pico) se ignoran
DUR_MIN = 0.04             # s
ATAQUE_MUDO_S = 0.25       # an attack with this much silence after it isn't one (see empieza_a_sonar)
TRASTE_MAX = 20
# Fingering (roadmap B6). classic: string/fret jumps (up to 0.8.5). hand: Viterbi over (string, fret, hand
# position), like a bassist with one finger per fret. auto = DIGITACION_POR_DEFECTO. Bench 02-12-2026
# (banco.py fingering on the 0.8.4 notes, official charts): string/fret 0.612 classic -> 0.744 hand, better in
# 17 of 20 songs, so hand is the default since 0.8.6. config.txt: fingering
DIGITACION_POR_DEFECTO = "hand"
DIGITACION = DIGITACION_POR_DEFECTO
MANO_ANCHO = 4             # frets under the hand: index on h, pinky on h+3
MANO_MAX = TRASTE_MAX - MANO_ANCHO + 1
MANO_CAMBIO = 1.0          # moving the hand at all
MANO_CAMBIO_TRASTE = 0.1   # ... plus this per fret moved
MANO_ESTIRAR = 0.8         # pinky one fret beyond the hand (h+4)
MANO_ALTURA = 0.02         # per fret of hand height: low positions are preferred
MANO_CUERDA = 0.3          # per string crossed (0.05 before the IDMT calibration)
MANO_AIRE = 1.0            # open string with the hand up to MANO_AIRE_BAJA...
MANO_AIRE_BAJA = 5
MANO_AIRE_ALTA = 1.0       # ... and higher up
# Calibrated on IDMT-SMT-Bass-Single-Track (17 lines, string and fret annotated): string/fret 0.768 classic,
# 0.694 with free open strings (bench 0.8.6-hand: too many of them), 0.900 with these costs (a plateau: open
# string cost 1-3 and string crossing 0.3-0.5 all give 0.90). The bench checks them with banco.py fingering.
# Afinaciones de bajo de 4 cuerdas: (nombre, cuerdas de grave a aguda en MIDI, penalización a priori)
AFINACIONES = [
    ("E estándar",  [28, 33, 38, 43], 0.00),
    ("Eb estándar", [27, 32, 37, 42], 0.05),
    ("Drop D",      [26, 33, 38, 43], 0.05),
    ("D estándar",  [26, 31, 36, 41], 0.08),
    ("Drop C#",     [25, 32, 37, 42], 0.10),
    ("C# estándar", [25, 30, 35, 40], 0.18),   # 0.8.5: was 0.10; it beat the official Drop C# in all three
                                                #   bench songs in C# (Stone, Heart Shaped Box, Hypnotize)
    ("Drop C",      [24, 31, 36, 41], 0.10),
    ("C estándar",  [24, 29, 34, 39], 0.12),
    ("Drop B",      [23, 30, 35, 40], 0.12),
    # B standard = BEAD: the four low strings of a 5-string bass, used when the lowest note is B0 or with
    # five_string = yes (0.7.x also let it compete below E1; the bench showed it beat the official tunings).
    # Named "B estándar" up to 0.6.x.
    ("BEAD",        [23, 28, 33, 38], 0.15),
]
BEAD = "BEAD"
CINCO_CUERDAS = False      # 5-string bass: BEAD whenever the song goes below E1, no retuning; config.txt: five_string
VERSION_SIN_BAJO = False   # extra .psarc with the song without bass, to play along with it; config.txt: no_bass_version
GUITARRA_ACOMP = False     # roadmap C1: guitar accompaniment in each song's .psarc: False, "chords" (G1's chords) or
                           # "muscriptor" (G4, I8); config.txt: guitar_accompaniment = no / yes / muscriptor
BAJO_NOTAS_POR_DEFECTO = "own"           # roadmap J5c: what bass_notes = auto means (with_guitar in 1.0.3 and 1.0.4)
BAJO_NOTAS = BAJO_NOTAS_POR_DEFECTO     # whose bass notes: "own", "with_guitar" or "muscriptor"; config.txt: bass_notes
MARCA_FIABILIDAD = False   # roadmap C3 (A16): medium/low reliability marked in the game's title; config.txt: reliability_mark
AUTOR_PSARC = "auto-cdlc"     # the package's author (toolkit.version in the .psarc), written in the .rs2dlc (roadmap Q7)
SUFIJO_SIN_BAJO = "_nobass"   # its audio and project in the song's folder: <name>_nobass.ogg / .rs2dlc
# Índice de púa (contraste agudo ataque/sostenido, dB). Umbral calibrado con canciones conocidas:
# con púa 'Qué puedo hacer' 10.3 y 'Un buen día' 7.1 (Los Planetas); con dedos 'Me agarraste' 6.3 (Quique González).
PUA_UMBRAL_DB = 7.0
TONO_BATCH = None          # --tone for a batch: same tone for every album, nothing asked
PUA_BATCH = None           # --pick for a batch: "pua" / "dedos" for every album, nothing asked
PUA_FORZADA = None         # None = detectar; True/False = fijado para el disco en las preguntas
PUA_MARGEN_DB = 1.0       # a menos de 1 dB del umbral se avisa de que conviene comprobarlo de oído
SPM = 16                   # semicorcheas por compás (4/4)
MARGEN_INICIAL = 0.5       # s de silencio antes del compás COUNT
# Roadmap L2 (26-12-2026), on since 27-12-2026 (tried in the game): with long_lead_in = yes, a song whose first bass note would come before
# ENTRADA_MIN_S gets more silence in front, so that it comes at ENTRADA_S or just after (in whole milliseconds: every
# time of the song moves by exactly the same). Only when a song is processed. config.txt: long_lead_in
ENTRADA_LARGA = True
ENTRADA_MIN_S, ENTRADA_S = 8.0, 10.0
BPM_MIN, BPM_MAX = 60, 180


def silencio_extra(primera):
    """L2: the seconds of silence to add in front of a song whose first note is at `primera` (0 if it isn't early)."""
    if not ENTRADA_LARGA or primera >= ENTRADA_MIN_S:
        return 0.0
    return float(np.ceil(round((ENTRADA_S - primera) * 1000, 3))) / 1000


def _lanzadores(msg):
    """Messages name process.bat / auto-cdlc.bat; on Linux and macOS the launchers are .sh / .command."""
    if SISTEMA == "win" or not isinstance(msg, str) or ".bat" not in msg:
        return msg
    msg = msg.replace("process.bat", "./process" + EXT_LANZADOR).replace("auto-cdlc.bat", "./auto-cdlc" + EXT_LANZADOR)
    return msg.replace("install.bat", "./install" + EXT_LANZADOR).replace("output\\", "output/")


def log(msg):
    msg = _lanzadores(msg)
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:
        # a console that isn't UTF-8 (run without process.bat): show what it can instead of failing the song
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(str(msg).encode(enc, "replace").decode(enc, "replace"), flush=True)


IDIOMA = "es"              # interface language: es / en (config.txt: language)


def T(es, en):
    """Text in the interface language."""
    return en if IDIOMA == "en" else es


AFIN_EN = {"E estándar": "E standard", "Eb estándar": "Eb standard", "D estándar": "D standard",
           "C# estándar": "C# standard", "C estándar": "C standard", "B estándar": "B standard",
           "BEAD": "BEAD (B standard)"}


def fuente_txt(f):
    return {"etiquetas": T("etiquetas ID3", "ID3 tags"), "nombre del archivo": T("nombre del archivo", "file name"),
            "en linea": T("artista buscado en internet por título y duración; compruébalo",
                          "artist looked up online by title and length; check it")}.get(f, f)


def afin_txt(nombre):
    if IDIOMA == "en":
        return AFIN_EN.get(nombre, nombre)
    return "BEAD (B estándar)" if nombre == BEAD else nombre


# Tuning shown and sorted in the interface (roadmap D8): short names as players say them; Drop X keep theirs
AFIN_CORTA = {"E estándar": "E", "Eb estándar": "Eb", "D estándar": "D", "C# estándar": "C#", "C estándar": "C",
              "B estándar": "BEAD", "BEAD": "BEAD"}
NOTAS_AFIN = ["C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B"]
E_ESTANDAR = [28, 33, 38, 43]


def _cuerdas_validas(cuerdas):
    try:
        cuerdas = [int(round(float(x))) for x in cuerdas]
    except (TypeError, ValueError):
        return None
    return cuerdas if len(cuerdas) == 4 and all(15 <= x <= 50 for x in cuerdas) else None


def _afin_xml(carpeta):
    """Strings and cents from the main bass XML's <tuning> and <centOffset> (offsets from E standard)."""
    import re
    xml = next(iter(sorted(Path(carpeta).glob("*_bass_RS2.xml"))), None)
    if xml is None:
        return None
    try:
        with open(xml, encoding="utf-8", errors="replace") as f:
            cabeza = f.read(4000)
    except OSError:
        return None
    m = re.search(r"<tuning\b([^>]*)/?>", cabeza)
    if not m:
        return None
    off = dict(re.findall(r'string(\d)="(-?\d+)"', m.group(1)))
    if not all(str(i) in off for i in range(4)):
        return None
    cents = re.search(r"<centOffset>\s*(-?[\d.]+)\s*</centOffset>", cabeza)
    return [E_ESTANDAR[i] + int(off[str(i)]) for i in range(4)], float(cents.group(1)) if cents else 0.0


def afinacion_cancion(carpeta, analisis=None, diag=None):
    """Tuning of a processed song, read from what its folder already has, without analysing anything (roadmap D8):
    analisis.json (strings and cents written), else the bass XML (<tuning>, <centOffset>), else diagnostico.json
    (chosen tuning, cents applied). analisis / diag can be given already read ({} = the song has none).
    None for a song with none of them (the interface shows "?"). Otherwise a dict: nombre (AFINACIONES name, None
    for an unusual one), cuerdas (MIDI, low to high), cents (Tuning Pitch written), fuente, base (short name: "Eb",
    "Drop D", "D G C F" for an unusual one), corta (with the cents: "E +45¢") and orden (sort key: higher tunings
    first, the same tuning together)."""
    import json
    carpeta = Path(carpeta)
    cuerdas, cents, fuente = None, 0.0, None
    if analisis is None and (carpeta / ANALISIS).exists():
        try:
            analisis = json.loads((carpeta / ANALISIS).read_text(encoding="utf-8"))
        except Exception:
            analisis = None
    if analisis:
        cuerdas = _cuerdas_validas(analisis.get("cuerdas"))
        if cuerdas:
            cents, fuente = float(analisis.get("cents") or 0), "analisis"
    if cuerdas is None:
        x = _afin_xml(carpeta)
        if x and _cuerdas_validas(x[0]):
            cuerdas, cents, fuente = x[0], x[1], "xml"
    if cuerdas is None:
        if diag is None and (carpeta / "diagnostico.json").exists():
            try:
                diag = json.loads((carpeta / "diagnostico.json").read_text(encoding="utf-8"))
            except Exception:
                diag = None
        nombre = (((diag or {}).get("afinacion") or {}).get("elegida")
                  or ((diag or {}).get("resultado") or {}).get("afinacion"))
        if nombre == "B estándar":
            nombre = BEAD
        cuerdas = next((list(a[1]) for a in AFINACIONES if a[0] == nombre), None)
        if cuerdas is None:
            return None
        cents, fuente = float(((diag or {}).get("resultado") or {}).get("cents_aplicados") or 0), "diagnostico"
    nombre = next((a[0] for a in AFINACIONES if list(a[1]) == cuerdas), None)
    corta = AFIN_CORTA.get(nombre, nombre) if nombre else " ".join(NOTAS_AFIN[p % 12] for p in cuerdas)
    cents, base = round(cents), corta
    if cents:
        corta += f" {cents:+d}¢"
    return {"nombre": nombre, "cuerdas": cuerdas, "cents": cents, "fuente": fuente, "base": base, "corta": corta,
            "orden": round(-(sum(cuerdas) + 4 * cents / 100), 2)}


def leer_afinacion(texto):
    """--tuning's (or Retouch's, a full name) value -> the AFINACIONES name, or "auto" (the one detected). Short names as the interface
    shows them, in any case ('E', 'drop d', 'dropd', 'Db', 'BEAD'). None if it isn't one."""
    v = re.sub(r"(standard|estándar|estandar|[\s_-])", "", str(texto or "").strip().lower())
    v = {"b": "bead", "d#": "eb", "db": "c#", "dropdb": "dropc#"}.get(v, v)
    if v == "auto":
        return "auto"
    return next((a[0] for a in AFINACIONES if AFIN_CORTA.get(a[0], a[0]).lower().replace(" ", "") == v), None)


MARGEN_CENTS = 10   # D8: tunings this close in cents count as one (no one retunes the bass for 3 cents)


def _rango_cents(base, hi, lo):
    if hi == lo:
        return base + (f" {hi:+d}¢" if hi else "")
    fmt = lambda x: f"{x:+d}" if x else "0"
    return f"{base} {fmt(hi)} " + T("a", "to") + f" {fmt(lo)}¢"


def agrupar_afinaciones(afins, margen=MARGEN_CENTS):
    """Groups of tunings you play without retuning (D8): the same strings and cents within `margen` of the group's
    highest one (from the highest down, so a group spans at most `margen` cents). Returns, aligned with `afins`
    (afinacion_cancion results; None stays None), dicts with orden (the group's highest tuning), corta ("E -30 a -38¢")
    and larga (with the tuning's full name)."""
    por_cuerdas = {}
    for a in afins:
        if a:
            por_cuerdas.setdefault(tuple(a["cuerdas"]), set()).add(a["cents"])
    grupo_de = {}
    for cuerdas, centss in por_cuerdas.items():
        grupo = None
        for cents in sorted(centss, reverse=True):
            if grupo is None or grupo[0] - cents > margen:
                grupo = [cents, cents]
            grupo[1] = cents
            grupo_de[(cuerdas, cents)] = grupo
    salida = []
    for a in afins:
        if not a:
            salida.append(None)
            continue
        hi, lo = grupo_de[(tuple(a["cuerdas"]), a["cents"])]
        larga_base = afin_txt(a["nombre"]) if a["nombre"] else a["base"]
        salida.append({"orden": round(-(sum(a["cuerdas"]) + 4 * hi / 100), 2),
                       "corta": _rango_cents(a["base"], hi, lo), "larga": _rango_cents(larga_base, hi, lo)})
    return salida


def texto_afinaciones(afins, grupos=None):
    """'3 tunings: E 4, Drop D 2, Eb 1' for a list of afinacion_cancion results (None = unknown, counted apart),
    in sort order, counting as one the tunings within MARGEN_CENTS (agrupar_afinaciones; `grupos` if already
    computed). ("", 0) if none is known; also returns how many different tunings there are."""
    grupos = agrupar_afinaciones(afins) if grupos is None else grupos
    cuenta = {}
    for a, g in zip(afins, grupos):
        if a and g:
            k = (g["orden"], g["corta"])
            cuenta[k] = cuenta.get(k, 0) + 1
    if not cuenta:
        return "", 0
    partes = ", ".join(f"{corta} {n}" for (_, corta), n in sorted(cuenta.items()))
    n = len(cuenta)
    return (T(f"{n} afinación" if n == 1 else f"{n} afinaciones distintas",
              f"{n} tuning" if n == 1 else f"{n} different tunings") + f": {partes}"), n


def si_no(r):
    """¿La respuesta es afirmativa? Vale s/si/y/yes."""
    return str(r).strip().lower()[:1] in ("s", "y")


# ---------------- utilidades de audio ----------------
def ffmpeg_bin():
    """ffmpeg del sistema si existe; si no, el que viene dentro de imageio-ffmpeg.
    Se copia como bin/ffmpeg(.exe) y se añade al PATH para que audio-separator también lo encuentre."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    import imageio_ffmpeg
    destino_dir = AQUI / "bin"
    destino_dir.mkdir(exist_ok=True)
    destino = destino_dir / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not destino.exists():
        shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), destino)
        destino.chmod(0o755)
    os.environ["PATH"] = str(destino_dir) + os.pathsep + os.environ.get("PATH", "")
    return str(destino)


def ffmpeg(*args):
    # its messages can carry the console's code page (an accented path or tag): never let decoding them fail
    r = subprocess.run([ffmpeg_bin(), "-y", "-v", "error", *args], capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg falló: {(r.stderr or '').strip()[:500]}")


def bytes_id3(ruta):
    """Size of the ID3v2 tags a file starts with (0 if it has none)."""
    total = 0
    with open(ruta, "rb") as f:
        while True:
            f.seek(total)
            cab = f.read(10)
            if len(cab) < 10 or cab[:3] != b"ID3" or any(b & 0x80 for b in cab[6:]):
                return total
            total += 10 + (cab[6] << 21 | cab[7] << 14 | cab[8] << 7 | cab[9]) + (10 if cab[5] & 0x10 else 0)


def decodificar(ruta, destino):
    """An input song as stereo 44.1 kHz WAV. ffmpeg goes by the content, not by the extension, but it can't open a WAV
    renamed to .mp3 that got an ID3 tag in front ("invalid start code ID3 in RIFF header"): if it fails and there is
    such a tag, it tries again from the end of the tag."""
    salida = ("-vn", "-ac", "2", "-ar", "44100", str(destino))
    try:
        ffmpeg("-i", str(ruta), *salida)
    except RuntimeError:
        salto = bytes_id3(ruta)
        if not salto:
            raise
        try:
            ffmpeg("-skip_initial_bytes", str(salto), "-i", str(ruta), *salida)
        except RuntimeError:
            salto = 0
        if not salto:
            raise                            # the first error, the one about the file as it is
        DIAG.setdefault("entrada", {})["id3_saltado_bytes"] = salto


def abrir_etiquetas(ruta):
    """mutagen's easy tags of a file. A WAV with an ID3 tag in front isn't an MP3 for mutagen: its tag is read alone."""
    import mutagen
    try:
        return mutagen.File(str(ruta), easy=True)
    except mutagen.MutagenError:
        if not bytes_id3(ruta):
            raise
        from types import SimpleNamespace
        from mutagen.easyid3 import EasyID3
        t = EasyID3(str(ruta))
        return SimpleNamespace(tags=t, get=t.get)


ETIQUETA_BASURA = re.compile(
    r"^(unknown( artist)?|artista desconocido|desconocido|various( artists)?|varios( artistas)?|va|"
    r"track ?\d*|pista ?\d*|untitled|sin t[ií]tulo|audio ?track|new recording.*|\d+)$"
    r"|www\.|https?://|\.(com|net|org|ru|info)\b", re.I)


def leer_etiquetas(ruta):
    """Etiquetas ID3/Vorbis/MP4 del archivo, ya reparadas (vacío si no hay o no se pueden leer)."""
    out = {}
    try:
        tags = abrir_etiquetas(ruta)
        if tags and tags.tags:
            for clave in ("artist", "albumartist", "title", "album", "date", "tracknumber", "genre"):
                v = " / ".join(x.strip() for x in (tags.get(clave) or []) if x and x.strip())
                if v:
                    out[clave] = arreglar_texto(v)
    except Exception as ex:
        out["error"] = str(ex)[:200]
    return out


def _etiqueta_valida(texto):
    return bool(texto) and not ETIQUETA_BASURA.search(texto.strip())


def partes_nombre(stem):
    """'Artista - Título', 'Artista - Disco - 08 - Título' o 'Artista - 08 - Título' (del nombre del archivo).
    Devuelve (artista, disco, título); vacíos si el nombre no tiene esa forma."""
    stem = stem.replace("_", " ").strip()
    if " - " not in stem:
        return "", "", ""
    partes = [x.strip() for x in stem.split(" - ")]
    if re.fullmatch(r"\d{1,3}", partes[0]) and len(partes) > 2:     # '01 - Artista - Título'
        partes = partes[1:]
    artista = re.sub(r"^\d{1,3}[ .-]+", "", partes[0]).strip()   # '01 - ...' / '01. Artista - ...'
    resto = partes[1:]
    pista = [i for i, x in enumerate(resto[:-1]) if re.fullmatch(r"\d{1,3}", x)]
    if pista:
        i = pista[-1]
        return artista, " - ".join(resto[:i]), quitar_coletilla(" - ".join(resto[i + 1:]))
    return artista, "", quitar_coletilla(" - ".join(resto))


COLETILLA = (r"(official )?(music )?(video ?clip|videoclip|video oficial|v[ií]deo|lyric video|visuali[sz]er|"
             r"audio( oficial)?|official (audio|video|music video|lyric video)|letra|lyrics?|hd|hq|4k)")


def quitar_coletilla(titulo):
    """Quita '(Official Video)', '[Videoclip]', '(Letra)', '(MP3_320K)'... también sin paréntesis al final
    ('... Official Video', como dejan los nombres de archivo de las descargas), y el id de YouTube."""
    t = re.sub(r"\s*[\(\[]" + COLETILLA + r"[\)\]]", "", titulo, flags=re.I)
    t = re.sub(r"\s*[\(\[]\s*(mp3|m4a|aac|flac|ogg)?[ _-]?\d{2,3}\s?k(bps)?\s*[\)\]]", "", t, flags=re.I)
    t = re.sub(r"\s*[\(\[](mp3|m4a|flac)[\)\]]", "", t, flags=re.I)
    t = re.sub(r"\s*\[[A-Za-z0-9_-]{11}\]$", "", t)
    t = re.sub(r"\s+(official (music |lyric )?video|official audio|lyric video|video ?clip|videoclip)$", "", t, flags=re.I)
    return t.strip()


def _sin_artista_delante(titulo, artista):
    """'THE BLUE VAN "Racketeer"' o 'Wallows – Calling After Me' con artista 'The Blue Van' / 'Wallows':
    el título de muchos vídeos lleva el artista delante. Se quita, y también las comillas alrededor."""
    if artista:
        patron = r"\s*".join(re.escape(p) for p in artista.split())
        m = re.match(r"^\s*" + patron + r"\s*(?:[-:|]\s*)?(?=\S)", titulo, flags=re.I)
        if m and len(titulo) > m.end():
            titulo = titulo[m.end():]
    titulo = titulo.strip()
    if len(titulo) > 2 and titulo[0] in "\"“'‘«" and titulo[-1] in "\"”'’»":
        titulo = titulo[1:-1].strip()
    return titulo


def metadatos(ruta):
    """Artista y título. Prioridad: etiquetas del archivo (si traen artista y título que no sean de
    relleno), después el nombre 'Artista - Título', y por último lo que haya.
    Devuelve (artista, titulo, fuente, etiquetas)."""
    et = leer_etiquetas(ruta)
    guion = lambda x: re.sub(r"\s+[–—]\s+", " - ", x or "")       # en / em dash as separator
    # descargas de YouTube: el "álbum" es el título del vídeo; no es un disco y estropearía portada y letra
    if et.get("album") and et.get("title") and \
            (_normalizar(et["album"]) == _normalizar(et["title"]) or re.search(COLETILLA + r"\)?\s*$", et["album"], re.I)):
        et = {k: v for k, v in et.items() if k != "album"}
    a_et = et.get("artist") or et.get("albumartist") or ""
    a_et = a_et.split(" / ")[0]  # varios artistas: el primero
    t_et = guion(et.get("title", ""))
    stem = guion(ruta.stem.replace("_", " ")).strip()
    a_nom, _, t_nom = partes_nombre(stem)
    a_et, t_et = re.sub(r"\s+", " ", a_et).strip(), re.sub(r"\s+", " ", t_et).strip()
    # etiquetas de descargas de YouTube: "LosPlanetasVEVO" / "Los Planetas - Topic" y "Artista - Título (Videoclip)"
    a_et = re.sub(r"\s*(VEVO|- Topic|(official\s*)?(youtube\s*)?channel|official( music)?)$", "",
                  a_et, flags=re.I).strip()
    t_et = quitar_coletilla(t_et)
    if " - " in t_et:
        izq, der = (x.strip() for x in t_et.split(" - ", 1))
        if _normalizar(izq).replace(" ", "") in (_normalizar(a_et).replace(" ", ""), _normalizar(a_nom).replace(" ", "")) \
                or not a_et:
            a_et, t_et = izq, der
    t_et = _sin_artista_delante(t_et, a_et)
    if _etiqueta_valida(a_et) and _etiqueta_valida(t_et):
        return a_et, t_et, "etiquetas", et
    if a_nom and t_nom:
        return a_nom, t_nom, "nombre del archivo", et
    titulo = t_et if _etiqueta_valida(t_et) else (quitar_coletilla(stem) or stem)
    if not _etiqueta_valida(a_et):
        hallado = _artistas_en_linea().get(_huella(ruta))
        if hallado:                       # found before by buscar_artista_en_linea (only reads the file here)
            return hallado, titulo, "en linea", et
    artista = a_et if _etiqueta_valida(a_et) else T("Desconocido", "Unknown")
    return artista, titulo, "mixta", et


ARTISTAS_EN_LINEA = "artists_found.json"   # next to auto-cdlc: input file (name|size) -> artist found online
_ARTISTAS = None
BUSQUEDA_ARTISTA = None                    # last online artist search (goes to diagnostico.json)


def _artistas_en_linea():
    global _ARTISTAS
    if _ARTISTAS is None:
        import json
        try:
            _ARTISTAS = json.loads((AQUI / ARTISTAS_EN_LINEA).read_text(encoding="utf-8"))
        except Exception:
            _ARTISTAS = {}
    return _ARTISTAS


def buscar_artista_en_linea(ruta, titulo):
    """A file with no artist in its tags or its name ('Good Company.mp3'): looks the title up in iTunes and
    Deezer and keeps the artist only if the songs with that title and the same length (±3 s) are all by one
    artist. The answer (or that nothing was found) is saved, so the song keeps the same name afterwards and
    the search isn't repeated. Returns the artist or None."""
    import json, urllib.parse
    clave = _huella(ruta)
    guardados = _artistas_en_linea()
    if clave in guardados or SIN_INTERNET:
        return guardados.get(clave) or None
    try:
        import mutagen
        dur = float(mutagen.File(str(ruta)).info.length)
    except Exception:
        return None
    # each source lists the best-known recordings first: a match weighs 1/(1 + its place in the list)
    votos, nombres, vistos = {}, {}, []
    q = urllib.parse.quote(titulo)

    def votar(pos, nombre, pista, d, fuente):
        if nombre and _parecido(pista, titulo) >= 0.9 and abs(d - dur) <= 3:
            k = _normalizar(nombre)
            votos[k] = votos.get(k, 0) + 1 / (1 + pos)
            nombres.setdefault(k, nombre)
            vistos.append(f"{fuente} #{pos + 1}: {nombre} - {pista} ({d:.0f} s)")
    try:
        for i, r in enumerate(_http_json(f"https://itunes.apple.com/search?term={q}&entity=song&limit=50")
                              .get("results", [])):
            votar(i, r.get("artistName"), r.get("trackName"), (r.get("trackTimeMillis") or 0) / 1000, "itunes")
    except Exception as ex:
        vistos.append(f"itunes: {ex}"[:120])
    try:
        for i, r in enumerate(_http_json(f"https://api.deezer.com/search/track?q={q}&limit=50").get("data", [])):
            votar(i, (r.get("artist") or {}).get("name"), r.get("title"), r.get("duration") or 0, "deezer")
    except Exception as ex:
        vistos.append(f"deezer: {ex}"[:120])
    orden = sorted(votos.items(), key=lambda kv: -kv[1])
    # a clear winner: near the top of the lists and well ahead of the next artist
    elegido = None
    if orden and orden[0][1] >= 0.5 and (len(orden) == 1 or orden[0][1] >= 2 * orden[1][1]):
        elegido = nombres[orden[0][0]]
    global BUSQUEDA_ARTISTA
    BUSQUEDA_ARTISTA = {"elegido": elegido, "duracion_s": round(dur, 1), "coincidencias": vistos[:20]}
    guardados[clave] = elegido or ""
    try:
        (AQUI / ARTISTAS_EN_LINEA).write_text(json.dumps(guardados, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass
    return elegido


def nombre_carpeta(artista, titulo):
    """'Artista - Título' válido como nombre de carpeta/archivo en Windows."""
    n = f"{artista} - {titulo}"
    n = re.sub(r'[?*"<>\x00-\x1f]', "", n)
    n = re.sub(r"[:/\\|]", "-", n)
    n = re.sub(r"\s+", " ", n).strip().rstrip(". ")
    return n[:120].rstrip(". ") or "Sin nombre"


_INDICES = {}


def _huella(ruta):
    """Identifies an input file: name and size. Two different recordings named the same ('01 - Song.mp3' in a
    studio album and in a live one) have different sizes."""
    try:
        return f"{ruta.name}|{ruta.stat().st_size}"
    except OSError:
        return ruta.name


def _misma_entrada(diag, ruta):
    """True if the song in this diagnostico.json came from the file 'ruta' (by name and size; songs processed
    before 0.5.2 stored the size in KB under 'entrada')."""
    if diag.get("archivo") != ruta.name:
        return False
    if "huella" in diag:
        return diag["huella"] == _huella(ruta)
    kb = (diag.get("entrada") or {}).get("tamaño_kb")
    try:
        return kb is None or abs(kb - ruta.stat().st_size / 1024) < 1
    except OSError:
        return True


def _indice_salida(salida):
    """{input file: folder} of what's already processed in 'output' (read once per run). Keys are the
    file's fingerprint (name|size) and, for songs from before 0.5.2, just its name."""
    import json
    clave = str(Path(salida).resolve())
    if clave not in _INDICES:
        idx = {}
        for diag in Path(salida).glob("*/diagnostico.json"):
            try:
                d = json.loads(diag.read_text(encoding="utf-8"))
                idx.setdefault(d.get("huella") or d.get("archivo"), diag.parent)
            except Exception:
                pass
        _INDICES[clave] = idx
    return _INDICES[clave]


def _album_de(ruta, et):
    """Album of an input file: its tag, else the 'Artist - Album - NN - Title' file name, else its folder."""
    album = (et or {}).get("album") or partes_nombre(ruta.stem)[1]
    if not album and ruta.parent.name.lower() not in ("input", "entrada", "processed", "procesadas", "real"):
        album = ruta.parent.name
    return re.sub(r"\s+", " ", album or "").strip()


_PROCESADAS = {}


def _procesadas(salida):
    """Artist, title and input file of every song in 'output' (cached; procesar() clears it)."""
    import json
    clave = str(Path(salida).resolve())
    if clave not in _PROCESADAS:
        lista = []
        for diag in Path(salida).glob("*/diagnostico.json"):
            try:
                d = json.loads(diag.read_text(encoding="utf-8"))
            except Exception:
                continue
            lista.append({k: d.get(k) for k in ("artista", "titulo", "titulo_original", "archivo", "huella", "entrada")
                          if k in d})
        _PROCESADAS[clave] = lista
    return _PROCESADAS[clave]


def titulo_sin_choque(salida, ruta, artista, titulo, et):
    """Rocksmith tells songs apart by artist and title, so two recordings of the same song (studio and live,
    or a re-recording) would step on each other in the game. If another song already processed has the same
    artist and title, this one gets its album added: 'Song (Live at X)'. The first one keeps its title."""
    clave = (_normalizar(artista), _normalizar(titulo))
    for d in _procesadas(salida):
        if (_normalizar(d.get("artista")), _normalizar(d.get("titulo_original") or d.get("titulo"))) != clave:
            continue
        if _misma_entrada(d, ruta):
            return d.get("titulo") or titulo      # this very file, processed before: keep what it got then
        album = _album_de(ruta, et)
        if album and _normalizar(album) not in _normalizar(titulo):
            return f"{titulo} ({album})"
        return f"{titulo} (2)"
    return titulo


def destino(ruta, salida):
    """Carpeta de salida de un mp3. Si ya se procesó con el nombre antiguo (el del archivo), se reutiliza
    esa para no repetir el trabajo; si otra canción distinta ocupa el nombre, se añade ' (2)', ' (3)'..."""
    import json
    artista, titulo, fuente, et = metadatos(ruta)
    titulo = titulo_sin_choque(salida, ruta, artista, titulo, et)
    def es_suya(d):
        """Folder 'd' holds this file's song (or a song too old to have stored which file it came from)."""
        diag = d / "diagnostico.json"
        try:
            return not diag.exists() or _misma_entrada(json.loads(diag.read_text(encoding="utf-8")), ruta)
        except Exception:
            return True

    antiguo = salida / ruta.stem
    if (antiguo / f"{ruta.stem}.gp5").exists() and es_suya(antiguo):
        return ruta.stem, antiguo, artista, titulo, fuente, et
    base = nombre_carpeta(artista, titulo)
    # nombre con la regla de la 0.2.1.1 ('?' y ':' cambiados por '-'): si ya existe, se reutiliza
    viejo = re.sub(r"\s+", " ", re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", f"{artista} - {titulo}")).strip().rstrip(". ")[:120].rstrip(". ")
    if viejo != base and (salida / viejo / f"{viejo}.gp5").exists() and es_suya(salida / viejo):
        return viejo, salida / viejo, artista, titulo, fuente, et
    # procesada antes con otro nombre (p. ej. si cambió cómo se lee el título del archivo): se reconoce
    # por el nombre del mp3 guardado en su diagnostico.json
    idx = _indice_salida(salida)
    previa = idx.get(_huella(ruta))
    if previa is None and ruta.name in idx:      # processed before 0.5.2: only the name was stored
        try:
            d = json.loads((idx[ruta.name] / "diagnostico.json").read_text(encoding="utf-8"))
            previa = idx[ruta.name] if _misma_entrada(d, ruta) else None
        except Exception:
            previa = None
    if previa and (previa / f"{previa.name}.gp5").exists():
        return previa.name, previa, artista, titulo, fuente, et
    for k in range(1, 50):
        nombre = base if k == 1 else f"{base} ({k})"
        d = salida / nombre
        diag = d / "diagnostico.json"
        try:
            ocupada = diag.exists() and not _misma_entrada(json.loads(diag.read_text(encoding="utf-8")), ruta)
        except Exception:
            ocupada = False
        if not ocupada:
            return nombre, d, artista, titulo, fuente, et
    return base, salida / base, artista, titulo, fuente, et


INVISIBLES = re.compile("[\ufeff\u200b-\u200f\u202a-\u202e\u2060-\u2064\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def arreglar_texto(texto):
    """Repara textos con la codificación rota (p. ej. 'EdiciÃ³n' -> 'Edición'), típico de etiquetas ID3, y quita
    caracteres invisibles (la marca BOM que dejan algunos programas al principio de una etiqueta, espacios de
    ancho cero, marcas de dirección): no se ven, pero rompen nombres de archivo y consolas que no son UTF-8."""
    texto = INVISIBLES.sub("", texto).strip() if texto else texto
    if texto and any(m in texto for m in ("Ã", "Â", "â€")):
        try:
            return texto.encode("cp1252", errors="strict").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            try:
                return texto.encode("latin-1").decode("utf-8")
            except (UnicodeEncodeError, UnicodeDecodeError):
                pass
    return texto


def a_ascii(texto):
    """'Luces de neón' -> 'Luces de neon' (para nombres de archivo y orden en el juego)."""
    import unicodedata
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode()


def _articulo(artista):
    """The leading "The " of an artist ('The Waterboys' -> 'The '), or '' ('Therapy?', 'The' alone...)."""
    m = re.match(r"(the\s+)(?=\S)", a_ascii(artista), flags=re.I)
    return m.group(1) if m else ""


def orden_artista(artista):
    """The name the game sorts an artist by: without accents and without a leading "The", as its own songs do (up to
    1.0.3 The Waterboys were under T). Only English "The": Los Planetas stay under L."""
    return a_ascii(artista)[len(_articulo(artista)):]


def mmss(segundos):
    segundos = max(0, int(round(segundos)))
    return f"{segundos // 60}:{segundos % 60:02d}"


def album_y_anio(ruta):
    """Álbum y año de las etiquetas del archivo (si no hay: álbum vacío y año actual)."""
    album, year, de_etiqueta = "", time.localtime().tm_year, False
    try:
        import re
        tags = abrir_etiquetas(ruta)
        if tags:
            album = arreglar_texto((tags.get("album") or [""])[0].strip())
            m = re.search(r"(19|20)\d\d", (tags.get("date") or [""])[0])
            if m: year, de_etiqueta = int(m.group(0)), True
    except Exception:
        pass
    return {"album": album, "year": year, "year_de_etiqueta": de_etiqueta}


# ---------------- 1. separación del bajo ----------------
class SinBajo(RuntimeError):
    """La canción no tiene bajo (o casi nada): no es un fallo, se salta y no se vuelve a intentar."""


def semilla_demucs():
    """The Demucs seed in use: DEMUCS_SEMILLA, or AUTO_CDLC_DEMUCS_SEED from the environment ("off": random)."""
    v = os.environ.get("AUTO_CDLC_DEMUCS_SEED", "").strip().lower()
    if v in ("off", "none", "no", "random"):
        return None
    if v.lstrip("-").isdigit():
        return int(v)
    return DEMUCS_SEMILLA


class con_semilla:
    """with con_semilla(): Demucs inside gives the same result every time (its random shifts come from Python's random;
    numpy's and torch's are fixed too, in case). Python's random state is put back afterwards."""
    def __init__(self, semilla=None):
        self.semilla = semilla_demucs() if semilla is None else semilla

    def __enter__(self):
        import random
        self.estado = random.getstate()
        if self.semilla is not None:
            random.seed(self.semilla)
            np.random.seed(self.semilla % 2 ** 32)
            try:
                import torch
                torch.manual_seed(self.semilla)
            except Exception:
                pass
        return self

    def __exit__(self, *_):
        import random
        random.setstate(self.estado)
        return False


def separar_bajo(wav_mezcla, tmp):
    """Returns (bass stem, the other stems): MDX gives one 'No Bass' stem, Demucs one per instrument."""
    from audio_separator.separator import Separator
    modelos = AQUI / "models"
    modelos.mkdir(exist_ok=True)
    demucs = MODELO_BAJO.endswith(".yaml")
    with fase("separacion_demucs" if demucs else "separacion_mdx"):
        sep = Separator(output_dir=str(tmp), model_file_dir=str(modelos), output_format="WAV",
                        log_level=40)
        sep.load_model(model_filename=MODELO_BAJO)
        if demucs:
            DIAG["demucs_semilla"] = semilla_demucs()
        with con_semilla() if demucs else contextlib.nullcontext():
            salidas = [Path(s) if Path(s).is_absolute() else Path(tmp) / s for s in sep.separate(str(wav_mezcla))]
    bajo = next((p for p in salidas if "(Bass)" in p.name), None)
    if bajo is None:
        raise RuntimeError(f"No se generó el stem de bajo: {salidas}")
    if GUARDAR_STEMS:
        guardar_stems(salidas, Path(tmp).name if Path(tmp).name.startswith("canal_") else "")
    return bajo, [p for p in salidas if p != bajo]


STEMS_CANCION = None       # the song folder whose stems/ gets them (set for each song when GUARDAR_STEMS)


def guardar_stems(salidas, extra=""):
    """--keep-stems: each stem of a separation as stems/<model>[_<channel>]_<stem>.ogg in the song's folder."""
    if STEMS_CANCION is None:
        return
    import re
    destino = Path(STEMS_CANCION) / "stems"
    destino.mkdir(parents=True, exist_ok=True)
    modelo = "demucs" if MODELO_BAJO.endswith(".yaml") else "mdx"
    for p in salidas:
        m = re.search(r"\(([^)]+)\)", p.name)
        nombre = (m.group(1) if m else p.stem).lower().replace(" ", "_")
        try:
            ffmpeg("-i", str(p), "-c:a", "libvorbis", "-q:a", str(STEMS_CALIDAD),
                   str(destino / f"{modelo}{'_' + extra if extra else ''}_{nombre}.ogg"))
        except Exception as ex:
            DIAG.setdefault("avisos", []).append(f"guardar stem {p.name}: {ex}"[:200])


def equilibrio_graves(wav):
    """Low end (under 150 Hz) of the left channel minus the right one, in dB, of the mix. Near 0 in modern
    mixes; away from it when the bass sits on one side (1960s stereo). None if mono or unreadable. (The
    separated bass comes out centred, so it can't tell.)"""
    try:
        import soundfile as sf
        from scipy.signal import butter, sosfilt
        y, sr = sf.read(str(wav), always_2d=True)
        if y.shape[1] < 2:
            return None
        sos = butter(4, 150, btype="low", fs=sr, output="sos")
        g = sosfilt(sos, y[:, :2], axis=0)
        e = np.sqrt((g ** 2).mean(axis=0)) + 1e-9
        return round(float(20 * np.log10(e[0] / e[1])), 1)
    except Exception:
        return None


def separar_por_canal(mezcla, tmp, dif_antes, canales=("izquierdo", "derecho"), margen=10):
    """Separates the left and/or the right channel of the mix on their own (each doubled to stereo). Returns
    (bass stem, other stems, 'izquierdo'/'derecho', dB below the mix) for the one with the most bass, if it beats
    the stereo try by `margen` dB and is above the no-bass threshold; else None."""
    mejor = None
    filtros = {"izquierdo": "pan=stereo|c0=c0|c1=c0", "derecho": "pan=stereo|c0=c1|c1=c1"}
    for canal, filtro in ((k, filtros[k]) for k in canales):
        d = Path(tmp) / f"canal_{canal}"
        d.mkdir(exist_ok=True)
        wav = d / "mezcla.wav"
        try:
            ffmpeg("-i", str(mezcla), "-af", filtro, str(wav))
            b, r = separar_bajo(wav, d)
            dif = sonoridades(mezcla, b).get("bajo_respecto_mezcla_db")
        except Exception as ex:
            DIAG.setdefault("avisos", []).append(f"separar canal {canal}: {ex}"[:200])
            continue
        DIAG.setdefault("separacion_por_canal", {})[canal] = dif
        if dif is not None and (mejor is None or dif > mejor[3]):
            mejor = (b, r, canal, dif)
    if mejor and mejor[3] >= -35 and mejor[3] >= dif_antes + margen:
        return mejor
    return None


def probar_demucs(mezcla, tmp, n_mdx, semicorchea, balance):
    """separation_model = auto (roadmap B8): separates and transcribes again with Demucs after MDX and decides
    which one the song keeps (see AUTO_TONO_MIN). Returns (bass stem, other stems, transcribir() result) if
    Demucs wins, else None; DIAG ends up describing the separation that was kept."""
    global MODELO_BAJO
    tono_mdx = DIAG.get("transcripcion", {}).get("tramas_con_tono_fiable_pct", 0.0)
    guardado = {k: DIAG.get(k) for k in ("transcripcion", "pua", "sonoridad")}
    info = {"mdx": {"tono_fiable_pct": tono_mdx, "notas": n_mdx}}
    DIAG["separacion_auto"] = info
    log(T("  Separación automática: pruebo también Demucs...", "  Automatic separation: trying Demucs too..."))
    d = Path(tmp) / "demucs"
    d.mkdir(exist_ok=True)
    modelo = MODELO_BAJO
    try:
        MODELO_BAJO = MODELOS_SEPARACION["demucs"]
        bajo, resto = separar_bajo(mezcla, d)
        son = sonoridades(mezcla, bajo)
        dif = son.get("bajo_respecto_mezcla_db")
        if dif is None or dif < -35:
            info.update(elegido="mdx", motivo="demucs_sin_bajo", demucs={"bajo_respecto_mezcla_db": dif})
            log(T("  Me quedo con MDX (Demucs no saca bajo).", "  Keeping MDX (Demucs finds no bass)."))
            return None
        with fase("transcripcion"):
            r = transcribir(bajo, semicorchea)
    except Exception as ex:
        DIAG.setdefault("avisos", []).append(f"separacion auto (demucs): {ex}"[:200])
        info.update(elegido="mdx", motivo="error")
        DIAG.update(guardado)
        return None
    finally:
        MODELO_BAJO = modelo
    tono = DIAG.get("transcripcion", {}).get("tramas_con_tono_fiable_pct", 0.0)
    n = len(r[1])
    info["demucs"] = {"tono_fiable_pct": tono, "notas": n}
    if not r[1]:
        motivo = "demucs_sin_notas"
    elif tono_mdx < AUTO_TONO_MDX and tono > tono_mdx:
        motivo = "mdx_sin_tono"
    elif tono < AUTO_TONO_MIN:
        motivo = "demucs_sin_tono"
    elif n >= AUTO_RAZON_NOTAS * n_mdx:
        motivo = "demucs_inventa_notas"
    else:
        motivo = "demucs"
    gana = motivo in ("mdx_sin_tono", "demucs")
    info.update(elegido="demucs" if gana else "mdx", motivo=motivo)
    if not gana:
        DIAG.update(guardado)
        log(T(f"  Me quedo con MDX ({motivo}).", f"  Keeping MDX ({motivo})."))
        return None
    DIAG["modelo_separacion"] = MODELOS_SEPARACION["demucs"]
    DIAG["sonoridad"] = {**son, "graves_izq_menos_der_db": balance}
    log(T(f"  Me quedo con Demucs ({n} notas, {tono:.0f} % de tono fiable; MDX: {n_mdx}, {tono_mdx:.0f} %).",
          f"  Keeping Demucs ({n} notes, {tono:.0f} % reliable pitch; MDX: {n_mdx}, {tono_mdx:.0f} %)."))
    return bajo, resto, r


def texto_separacion():
    """Report line: which separation the song kept and whether Demucs ran with the fixed seed (A2)."""
    modelo = "Demucs" if str(DIAG.get("modelo_separacion", "")).endswith(".yaml") else "MDX"
    auto = DIAG.get("separacion_auto") or {}
    txt = (T(f"completa, se queda {modelo}", f"full, keeps {modelo}") + (f" ({auto['motivo']})" if auto.get("motivo") else "")
           if auto else modelo)
    if "demucs_semilla" in DIAG:
        s = DIAG["demucs_semilla"]
        txt += T(f" | Demucs con semilla fija {s} (repetible)" if s is not None else " | Demucs al azar (sin semilla)",
                 f" | Demucs with fixed seed {s} (repeatable)" if s is not None else " | Demucs random (no seed)")
    return txt


def pista_sin_bajo(resto, destino_wav):
    """The song without bass (roadmap A1): MDX's 'No Bass' stem, or the sum of Demucs' other stems."""
    import soundfile as sf
    unico = next((p for p in resto if "(No Bass)" in p.name or "(Instrumental)" in p.name), None)
    if unico is not None or len(resto) == 1:
        return unico or resto[0]
    if not resto:
        return None
    suma, sr = None, 44100
    for p in resto:
        d, sr = sf.read(str(p), always_2d=True)
        suma = d if suma is None else suma[:len(d)] + d[:len(suma)]
    pico = float(np.abs(suma).max())
    sf.write(str(destino_wav), suma / pico * 0.98 if pico > 0.98 else suma, sr)
    return Path(destino_wav)


# ---------------- 2. beats y compases (madmom) ----------------
BEAT_THIS_SHA256 = "8c328b45f59d8dd3dff219253ff6a8d6482be57d0133a29140e2febbf8eb8331"
BEAT_THIS_URLS = ["https://cloud.cp.jku.at/public.php/dav/files/7ik4RrBKTS273gp/final0.ckpt",
                  "https://huggingface.co/rtikw/localmusic-assets/resolve/main/analysis/beat_this-final0.ckpt"]


def modelo_beat_this():
    """Ruta del modelo de Beat This! (se descarga una vez y se comprueba su huella SHA-256)."""
    import hashlib, urllib.request
    ruta = AQUI / "models" / "beat_this-final0.ckpt"

    def valido(r):
        if not r.exists() or r.stat().st_size < 50_000_000:
            return False
        h = hashlib.sha256()
        with open(r, "rb") as f:
            for bloque in iter(lambda: f.read(1 << 20), b""):
                h.update(bloque)
        return h.hexdigest() == BEAT_THIS_SHA256
    if valido(ruta):
        return ruta
    if getattr(modelo_beat_this, "fallo", False):
        return None                                  # ya falló en esta tanda: no reintentar en cada canción
    ruta.parent.mkdir(exist_ok=True)
    for url in BEAT_THIS_URLS:
        try:
            log(T("  Descargando el modelo de Beat This! (una sola vez, 81 MB)...",
              "  Downloading the Beat This! model (only once, 81 MB)..."))
            tmp = ruta.with_suffix(".parcial")
            urllib.request.urlretrieve(url, tmp)
            if valido(tmp):
                tmp.replace(ruta); return ruta
            tmp.unlink(missing_ok=True)
        except Exception as ex:
            DIAG.setdefault("beat_this_descarga", []).append(f"{url.split('/')[2]}: {str(ex)[:120]}")
    modelo_beat_this.fallo = True
    log(T("  Aviso: no he podido descargar el modelo de Beat This!; el tiempo 1 sale solo de madmom.",
          "  Warning: couldn't download the Beat This! model; the downbeat comes from madmom only."))
    return None


def activacion_beat_this(wav_mezcla):
    """Probabilidad de beat y de tiempo 1 de Beat This! (CPJKU, 2024), a 100 tramas/s como madmom."""
    ckpt = modelo_beat_this()
    if ckpt is None:
        return None, None
    from beat_this.inference import Audio2Frames
    from beat_this.model.postprocessor import Postprocessor
    from beat_this.preprocessing import load_audio
    sig, sr = load_audio(str(wav_mezcla))
    b, d = Audio2Frames(checkpoint_path=str(ckpt), device="cpu")(sig, sr)   # una sola pasada de la red
    beats, _ = Postprocessor(type="minimal")(b, d)
    act = np.stack([1 / (1 + np.exp(-b.numpy())), 1 / (1 + np.exp(-d.numpy()))], 1)
    return np.repeat(act, 2, axis=0), np.asarray(beats)


def unificar_octava(beats):
    """Keeps the same pulse level through the whole song. Beat trackers sometimes switch to half the tempo
    for a stretch (a half-time breakdown, a fade-out) or to double (a fast drum fill): from then on the bars
    come out twice as long or short and the notes get quantised to the wrong grid. Measured against the
    song's median beat: a stretch at about half speed gets a beat in the middle of each gap, and one at
    about double speed loses every other beat. Real tempo changes (other ratios) are left alone.
    Returns (beats, added, removed)."""
    beats = np.asarray(beats, dtype=float)
    if len(beats) < 16:
        return beats, 0, 0
    ref = float(np.median(np.diff(beats)))
    out, puestos, quitados = [beats[0]], 0, 0
    k = 1
    while k < len(beats):
        r = (beats[k] - out[-1]) / ref
        if r < 0.62 and k + 1 < len(beats) and 0.75 < (beats[k + 1] - out[-1]) / ref < 1.35:
            quitados += 1; k += 1               # double speed: this beat falls between two real ones
            continue
        if 1.7 < r < 2.35:
            out.append((out[-1] + beats[k]) / 2); puestos += 1
        out.append(beats[k]); k += 1
    return np.array(out), puestos, quitados


def reparar_beats(beats):
    """Rellena los beats que faltan y quita los que sobran: un hueco de 2 o 3 beats (tramo flojo donde
    el detector se calla) se parte en beats iguales, y un beat metido a mitad (doble) se quita. Sin esto,
    cada hueco se convertía en un compás de 6/4 o en un tempo absurdo."""
    beats = np.asarray(beats, dtype=float)
    if len(beats) < 8:
        return beats, 0, 0
    out, puestos, quitados = [beats[0]], 0, 0
    for k in range(1, len(beats)):
        ibi_loc = np.median(np.diff(beats[max(0, k - 9):k + 8]))
        g = beats[k] - out[-1]
        r = g / ibi_loc
        if r < 0.6 and k + 1 < len(beats):
            quitados += 1                       # beat de más: se salta
            continue
        if 1.6 < r < 4.5:
            n = int(round(r))
            out += list(out[-1] + g * np.arange(1, n) / n); puestos += n - 1
        out.append(beats[k])
    return np.array(out), puestos, quitados


def precargar_modulos():
    """Imports in the main thread what the beats thread and the bass separation both import. The first time,
    two threads importing scipy at once can make Python stop one of them with "deadlock detected by
    _ModuleLock('scipy.linalg.cython_lapack')" (a report from 0.8.5): the song then failed before starting."""
    for nombre in ("scipy.linalg", "scipy.signal", "scipy.ndimage", "scipy.interpolate", "scipy.special",
                   "scipy.fft", "torch", "audio_separator.separator"):
        try:
            __import__(nombre)
        except Exception:
            pass


def detectar_beats(wav_mezcla):
    """Beats y activación de 'tiempo 1'. Beats: madmom (DBN, tempo 60-180), o Beat This! cuando madmom
    salta de tempo. Tiempo 1: Beat This! si cuenta el mismo pulso (o la mitad); si no, la red de compases
    de madmom (que solo se calcula entonces: es lenta)."""
    from madmom.features.beats import RNNBeatProcessor, DBNBeatTrackingProcessor
    beats = np.asarray(DBNBeatTrackingProcessor(fps=100, min_bpm=BPM_MIN, max_bpm=BPM_MAX)(
        RNNBeatProcessor()(str(wav_mezcla))))
    info = {"motor_tiempo_1": "madmom"}
    act, act_alt = None, None
    try:
        act_bt, beats_bt = activacion_beat_this(wav_mezcla)
    except Exception as ex:
        act_bt, beats_bt = None, None
        info["beat_this_error"] = str(ex)[:200]
    if act_bt is not None and len(beats_bt) > 8 and len(beats) > 8:
        r = float(np.median(np.diff(beats_bt)) / np.median(np.diff(beats)))
        info["beat_this_relacion_tempo"] = round(r, 2)
        ibi = np.diff(beats)
        inestable = float(np.mean(np.abs(ibi / np.median(ibi) - 1) > 0.3))
        info["madmom_beats_inestables_pct"] = round(100 * inestable, 1)
        if 0.85 < r < 1.15:
            act = act_bt; info["motor_tiempo_1"] = "beat_this"
            if inestable > MADMOM_INESTABLE:
                beats = np.asarray(beats_bt); info["motor_pulso"] = "beat_this (madmom inestable)"
        elif 1.8 < r < 2.2:
            # Beat This! cuenta a la mitad (blancas): sus tiempos 1 siguen cayendo en principios de compás,
            # así que su activación sirve. Si además madmom salta entre tempos, se usan los beats de
            # Beat This! partidos por la mitad, que son más estables
            act = act_bt; info["motor_tiempo_1"] = "beat_this (a mitad de tempo)"
            if inestable > MADMOM_INESTABLE:
                medios = (beats_bt[:-1] + beats_bt[1:]) / 2
                beats = np.sort(np.concatenate([beats_bt, medios]))
                info["motor_pulso"] = "beat_this x2 (madmom inestable)"
        else:
            # Beat This! cuenta el pulso al doble: su "tiempo 1" marca medios compases y confundiría al
            # detector de compases; se usa la red de compases de madmom
            info["motor_tiempo_1"] = "madmom (beat_this a otro tempo)"
            if 0.4 < r < 0.6:
                # Beat This! cuenta al doble. En 4/4 su tiempo 1 no sirve, pero en las canciones ternarias
                # (6/8, zamba...) cuenta corcheas y su tiempo 1 sí cae en el principio de compás: se guarda
                # y construir_grid decide si la canción es ternaria y cuál de las dos activaciones usar
                act_alt = act_bt
    if act is None:
        from madmom.features.downbeats import RNNDownBeatProcessor
        act = np.asarray(RNNDownBeatProcessor()(str(wav_mezcla)))
    detectados = np.asarray(beats, dtype=float)
    beats, o_puestos, o_quitados = unificar_octava(beats)
    if o_puestos or o_quitados:
        info["octava_unificada"] = {"beats_puestos": o_puestos, "beats_quitados": o_quitados}
    beats, puestos, quitados = reparar_beats(beats)
    info["beats_rellenados"], info["beats_quitados"] = puestos, quitados
    # beats the tracker didn't give (added to fill gaps or to keep the pulse level): the per-bar map marks
    # the bars that have them
    if len(detectados) and len(beats):
        lejos = np.abs(beats[:, None] - detectados[None, :]).min(axis=1) > 0.01
        info["beats_puestos_s"] = [round(float(x), 2) for x in beats[lejos][:300]]
    DIAG["deteccion_pulso"] = info
    return beats, act, act_alt


# probabilidades de compases irregulares (por compás): bajas para que sólo aparezcan con evidencia clara
P_COMPAS = {2: 0.003, 3: 0.005, 5: 0.005, 6: 0.002}


def compases_viterbi(a, metro=4):
    """Posición de cada beat dentro de su compás (0 = tiempo 1), compás a compás, y la verosimilitud del
    camino. El compás de base es 'metro' (4 = 4/4, 3 = 3/4 o 6/8); admite compases sueltos de 2 a 6 tiempos
    si la red lo indica claramente (en 3/4 no se admite el de 6: son dos de 3)."""
    K = 6
    largos = {n: P_COMPAS.get(n, 0.0) for n in range(2, K + 1) if n != metro}
    if metro == 3:
        largos[6] = 0.0; largos[4] = P_COMPAS[3]
    largos[metro] = 1 - sum(largos.values())
    LT = np.full((K, K), -np.inf)
    resto = 1.0
    for st in range(K):                         # en la posición st, el compás acaba con st+1 tiempos
        pf = largos.get(st + 1, 0.0)
        h = pf / resto if resto > 1e-12 else 1.0
        if h > 0: LT[st, 0] = np.log(min(h, 1.0))
        if h < 1 and st + 1 < K: LT[st, st + 1] = np.log(1 - h)
        resto -= pf
    a = np.clip(a, 1e-3, 1 - 1e-3)
    em = np.stack([np.log(a)] + [np.log(1 - a)] * (K - 1), axis=1)       # (N, K)
    N = len(a)
    d = np.full(K, -np.inf); d[:metro] = np.log(1 / metro); d = d + em[0]
    bp = np.zeros((N, K), dtype=int)
    for i in range(1, N):
        c = d[:, None] + LT                    # desde (fila) -> hacia (columna)
        bp[i] = c.argmax(0); d = c.max(0) + em[i]
    pos = np.zeros(N, dtype=int); pos[-1] = int(d.argmax())
    for i in range(N - 1, 0, -1):
        pos[i - 1] = bp[i, pos[i]]
    return pos, float(d.max())


def construir_grid(beats, act, duracion, act_alt=None):
    """Devuelve grid de beats (cubre desde antes del segundo 0 hasta el final), índices de inicio de compás
    (el último es la marca de fin), tempo, confianza del tiempo 1, compases irregulares y compás de base.
    Se prueba 4/4 y 3/4 (las canciones en 3 o en 6/8 salían como 4/4 con decenas de compases "irregulares").
    act_alt: activación de Beat This! cuando cuenta al doble; solo vale si la canción es ternaria."""
    med = float(np.median(np.diff(beats)))
    fr = np.clip(np.round(beats * 100).astype(int), 0, len(act) - 1)

    def act_en(ac):
        f = np.clip(fr, 0, len(ac) - 1)
        return np.array([ac[max(0, x - 2):x + 3, 1].max() for x in f])

    candidatos = []
    for nombre, ac in (("principal", act), ("beat_this_doble", act_alt)):
        if ac is None:
            continue
        a_ = act_en(ac)
        p4, l4 = compases_viterbi(a_, 4)
        p3, l3 = compases_viterbi(a_, 3)
        # 3/4 si explica claramente mejor el tiempo 1 (margen para no cambiar canciones en 4/4 por ruido)
        metro_, pos_, ll = (3, p3, l3) if l3 > l4 + 6.0 else (4, p4, l4)
        if nombre == "beat_this_doble" and metro_ != 3:
            continue                            # en 4/4 al doble, su "tiempo 1" marca medios compases
        uno = a_[pos_ == 0].mean() if (pos_ == 0).any() else 0.0
        otros = a_[pos_ != 0].mean() if (pos_ != 0).any() else 0.0
        candidatos.append((uno - otros, nombre, metro_, pos_, a_, round(l3 - l4, 1)))
    _, fuente, metro, pos, a, ventaja3 = max(candidatos, key=lambda c: c[0])
    # En el final (ritardando, fundido, nota larga) los beats son poco fiables y salen compases "irregulares"
    # falsos: los últimos 3 compases se fuerzan al compás de base, empezando en el último tiempo 1 anterior.
    corte = len(pos) - 3 * metro
    if corte > metro:
        inicio = max(i for i in range(corte + 1) if pos[i] == 0)
        pos = pos.copy()
        pos[inicio:] = np.arange(len(pos) - inicio) % metro
    # hacia atrás: completar el compás del primer beat y añadir compases enteros hasta cubrir el segundo 0
    n_pre = int(pos[0])
    while beats[0] - n_pre * med > 0:
        n_pre += metro
    grid = list(beats[0] - k * med for k in range(n_pre, 0, -1)) + list(beats)
    posg = [(int(pos[0]) - k) % metro for k in range(n_pre, 0, -1)] + list(pos)
    # hacia delante: seguir en el compás de base hasta pasar el final y cerrar el compás
    while grid[-1] < duracion + med or posg[-1] != 0:
        grid.append(grid[-1] + med)
        posg.append(0 if posg[-1] >= metro - 1 else posg[-1] + 1)
    grid, posg = np.array(grid), np.array(posg)
    barras = np.flatnonzero(posg == 0)
    # confianza: compases (con beats reales) cuyo tiempo 1 tiene la activación más alta del compás
    ag = np.concatenate([np.full(n_pre, np.nan), a, np.full(len(grid) - n_pre - len(a), np.nan)])
    aciertos = total = 0
    irregulares = []
    for i in range(len(barras) - 1):
        seg = ag[barras[i]:barras[i + 1]]
        if np.isnan(seg).any():
            continue
        total += 1; aciertos += int(np.argmax(seg) == 0)
        if len(seg) != metro:
            irregulares.append((i, len(seg)))
    conf = aciertos / total if total else 0.0
    ibi = np.diff(beats)
    tempos_compas = [60 / np.mean(np.diff(grid[barras[i]:barras[i + 1] + 1]))
                     for i in range(len(barras) - 1) if barras[i + 1] - barras[i] >= 2]
    a_uno = [ag[b] for b in barras[:-1] if not np.isnan(ag[b])]
    a_otros = ag[~np.isnan(ag)][posg[~np.isnan(ag)] != 0] if (~np.isnan(ag)).any() else np.array([0.0])
    DIAG["beats"] = {
        "beats_madmom": len(beats), "tempo_mediano": round(60 / med, 1),
        "tempo_compas_min": round(float(min(tempos_compas)), 1) if tempos_compas else None,
        "tempo_compas_max": round(float(max(tempos_compas)), 1) if tempos_compas else None,
        "variacion_entre_beats_ms": round(float(np.std(ibi) * 1000), 1),
        "beats_saltados_o_dobles": int(np.sum((ibi > 1.5 * med) | (ibi < 0.6 * med))),
        "confianza_tiempo_1": round(conf, 3),
        "activacion_media_en_el_1": round(float(np.mean(a_uno)), 3) if a_uno else None,
        "activacion_media_resto": round(float(np.mean(a_otros)), 3),
        "compases_irregulares": [{"compas_grid": i, "tiempos": n} for i, n in irregulares],
        "beats_añadidos_al_principio": int(n_pre),
        "compas_de_base": f"{metro}/4", "ventaja_3_sobre_4": ventaja3, "activacion_tiempo_1": fuente,
    }
    return grid, barras, 60 / med, conf, irregulares, metro


def fase_por_bajo(grid, barras, metro, notas, conf, umbral_conf=0.7, margen=0.15, minimo=30):
    """Cuando el tiempo 1 es dudoso, mira en qué tiempo del compás cambia de nota el bajo: casi siempre
    cambia en el 1 (con el acorde). Si otro tiempo gana con claridad, se corren los compases para que
    empiecen ahí. Devuelve (grid, barras, tiempos_corridos, info)."""
    grid = np.asarray(grid, dtype=float); barras = np.asarray(barras)
    info = {"aplicada": False}
    if conf >= umbral_conf or metro < 2:
        return grid, barras, 0, info
    notas = sorted(notas)
    inicios = np.array([n[0] for n in notas])

    def nota_en(t):
        k = int(np.searchsorted(inicios, t + 0.06)) - 1
        while k >= 0 and notas[k][1] <= t:
            k -= 1
        return notas[k][2] % 12 if k >= 0 and notas[k][1] > t else None
    pcs = [nota_en(t) for t in grid]
    fase = np.full(len(grid), -1)
    for a, b in zip(barras[:-1], barras[1:]):
        if b - a == metro:
            fase[a:b] = np.arange(metro)
    cambios, total = np.zeros(metro), np.zeros(metro)
    for k in range(1, len(grid)):
        if fase[k] >= 0 and pcs[k] is not None and pcs[k - 1] is not None:
            total[fase[k]] += 1; cambios[fase[k]] += pcs[k] != pcs[k - 1]
    if total.min() < minimo:
        return grid, barras, 0, info
    tasa = cambios / total
    info.update({"cambios_por_tiempo": [round(float(x), 2) for x in tasa]})
    s = int(np.argmax(tasa))
    if s == 0 or tasa[s] - tasa[0] < margen:
        return grid, barras, 0, info
    # los compases pasan a empezar en el tiempo s: se añaden (metro - s) tiempos delante y s detrás
    med = float(np.median(np.diff(grid)))
    e = metro - s
    grid = np.concatenate([grid[0] - med * np.arange(e, 0, -1), grid, grid[-1] + med * np.arange(1, s + 1)])
    barras = np.concatenate([[0], barras + metro])
    info.update({"aplicada": True, "tiempos_corridos": s})
    return grid, barras, s, info


# ---------------- 3. notas ----------------
def partir_reataques(notas, y, desde=3.0, sep=0.06, min_dur=0.12):
    """El detector de ataques no ve bien los golpes repetidos sobre la misma nota (La-La-La-La): la cuerda
    sigue sonando y apenas cambia nada. Aquí se buscan subidas rápidas de energía en la banda del bajo
    (hasta 400 Hz) dentro de cada nota y se corta en ellas. Returns (notes, start times of the new pieces)."""
    import librosa, scipy.signal as ss
    hop = 64
    b, a = ss.butter(4, 400 / (SR / 2), "low")
    e = librosa.amplitude_to_db(librosa.feature.rms(y=ss.filtfilt(b, a, y), frame_length=512, hop_length=hop)[0] + 1e-9)
    w1, w2 = max(1, int(0.04 * SR / hop)), max(1, int(0.03 * SR / hop))
    sube = np.full(len(e), -99.0)
    for i in range(w1, len(e) - w2):
        sube[i] = e[i:i + w2].max() - e[i - w1:i].min()
    picos, _ = ss.find_peaks(sube, height=desde, distance=max(1, int(sep * SR / hop)))
    t_re = librosa.frames_to_time(picos, sr=SR, hop_length=hop)
    fr = lambda t: int(round(t * SR / hop))
    techo = e.max()
    out, cortes = [], []
    for t0, t1, p in notas:
        pico_nota = e[fr(t0):max(fr(t1), fr(t0) + 1)].max()
        dentro = []
        for t in t_re[(t_re >= t0 + min_dur) & (t_re <= t1 - 0.07)]:
            # tiene que haber habido una caída antes de la subida: si no, es el propio ataque de la nota
            # (en graves la energía tarda en llegar a su máximo) y no un golpe nuevo
            if dentro and t - dentro[-1] < min_dur:
                continue
            ini = fr(dentro[-1] if dentro else t0)
            i = fr(t)
            antes = e[ini:max(ini, i - w1)]          # tramo previo al valle
            # y el golpe nuevo tiene que sonar como una nota: cerca del pico de la nota y por encima del
            # ruido de fondo. Si no, es la cola de la nota apagándose en un silencio (el ruido sube y baja
            # unos dB y parecería un ataque): de ahí salían notas fantasma en los tramos sin bajo
            nuevo = e[i:i + w2].max()
            if nuevo < pico_nota - 12 or nuevo < techo + ENERGIA_MIN_DB + 10:
                continue
            if len(antes) and antes.max() - e[max(ini, i - w1):i].min() >= 1.5:
                dentro.append(float(t))
        bordes = [t0] + dentro + [t1]
        out += [(bordes[k], bordes[k + 1], p) for k in range(len(bordes) - 1)]
        cortes += dentro
    return out, cortes


def retonar_crepe(notas, y, cents, contorno=None):
    """Tono de cada nota con CREPE (red neuronal de tono, modelo 'tiny'). CREPE falla en las notas más
    graves del bajo, así que se le pasa el audio una octava más alto (se reproduce al doble de velocidad)
    y luego se baja la octava. Donde CREPE no está seguro se queda el tono de pYIN.
    Also returns, for each note, whether CREPE was sure of it. contorno: a dict that gets CREPE's pitch per frame
    (10 ms, MIDI with the recording's cents taken out) and its periodicity, for the techniques (B2)."""
    try:
        import librosa, torch, torchcrepe
    except Exception as ex:
        return notas, {"error": f"CREPE no disponible: {ex}"[:200]}, [False] * len(notas)
    y8 = librosa.resample(y, orig_sr=SR, target_sr=8000)
    azar = np.random.get_state()
    np.random.seed(CREPE_SEMILLA)
    try:
        with torch.no_grad():
            f, per = torchcrepe.predict(torch.tensor(y8, dtype=torch.float32)[None], 16000, hop_length=80,
                                        fmin=50, fmax=1000, model="tiny", return_periodicity=True,
                                        batch_size=2048, device="cpu")
    finally:
        np.random.set_state(azar)
    midi = librosa.hz_to_midi(f[0].numpy() / 2) - cents / 100
    per = per[0].numpy()
    if contorno is not None:
        contorno["crepe"], contorno["crepe_per"] = midi.astype(np.float32), per.astype(np.float32)
    escala, nombre_ton = tonalidad(notas)
    # las notas "de la canción" se miden en la propia canción: así se respetan los modos (en Re mixolidio
    # el Do natural es tan normal como el Do#, y la plantilla de Re mayor lo daría por extraño)
    peso = np.zeros(12)
    for t0, t1, p in notas:
        peso[int(p) % 12] += max(t1 - t0, 0.05)
    peso /= max(peso.sum(), 1e-9)
    escala = {k for k in range(12) if peso[k] >= 0.04} | ({k for k in escala if peso[k] >= 0.02})
    out, usadas, cambiadas, por_tonalidad, por_octava, seguras = [], 0, 0, 0, 0, []
    for t0, t1, p in notas:
        a = int(t0 * 100); b = max(a + 1, int((t0 + 0.6 * (t1 - t0)) * 100))
        ok = per[a:b] > 0.3
        segura = False
        if ok.sum() >= 1:
            q = int(round(float(np.median(midi[a:b][ok]))))
            if 20 <= q <= 43 + TRASTE_MAX:
                usadas += 1; segura = True
                if abs(q - p) == 12 and OCTAVA_CREPE == "pyin":
                    # an exact octave apart: CREPE (fed the audio an octave up) jumps an octave up on the
                    # lowest notes (Deluxe - Gigante: 44 G1 written as G2, never the other way round);
                    # pYIN keeps the octave
                    por_octava += 1
                elif q != p and abs(q - p) <= 2 and (p % 12) in escala and (q % 12) not in escala:
                    # pYIN y CREPE discrepan un semitono o dos y solo pYIN cae en la tonalidad: suele ser
                    # un deslizamiento o una nota algo desafinada; se queda la de la tonalidad
                    por_tonalidad += 1
                else:
                    cambiadas += q != p; p = q
        out.append((t0, t1, p)); seguras.append(segura)
    return out, {"notas_con_tono_crepe": usadas, "distintas_de_pyin": cambiadas,
                 "tonalidad_estimada": nombre_ton, "dudas_resueltas_por_tonalidad": por_tonalidad,
                 "octava": OCTAVA_CREPE, "octava_de_pyin": por_octava,
                 "periodicidad_media": round(float(np.mean(per)), 3)}, seguras


def tonalidad(notas):
    """Tonalidad aproximada (perfiles de Krumhansl) a partir de las notas pesadas por su duración.
    Devuelve las clases de nota de su escala (en menor, con la sensible) y un nombre."""
    hist = np.zeros(12)
    for t0, t1, p in notas:
        hist[int(p) % 12] += max(t1 - t0, 0.05)
    mayor = np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88])
    menor = np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17])
    mejor = max(((np.corrcoef(hist, np.roll(perfil, k))[0, 1], k, modo)
                 for k in range(12) for modo, perfil in (("mayor", mayor), ("menor", menor))))
    _, k, modo = mejor
    grados = [0, 2, 4, 5, 7, 9, 11] if modo == "mayor" else [0, 2, 3, 5, 7, 8, 10, 11]
    nombres = "Do Do# Re Re# Mi Fa Fa# Sol Sol# La La# Si".split()
    return {(k + g) % 12 for g in grados}, f"{nombres[k]} {modo}"


def partir_con_red(notas, red, min_dur=0.12, borde=0.06):
    """Splits a note where the onset network hears a new pluck inside it (a string plucked again while it
    still rings). The note's own attack and the next one are left alone. Returns (notes, new start times)."""
    red = np.asarray(sorted(red))
    out, cortes = [], []
    for t0, t1, p in notas:
        bordes = [t0]
        for t in red[(red >= t0 + min_dur) & (red <= t1 - borde)]:
            if t - bordes[-1] >= min_dur:
                bordes.append(float(t))
        bordes.append(t1)
        out += [(bordes[k], bordes[k + 1], p) for k in range(len(bordes) - 1)]
        cortes += bordes[1:-1]
    return out, cortes


def ataques_neurales(bajo_wav):
    """Attacks of the bass stem with madmom's onset network (RNN), or None if it can't run."""
    try:
        from madmom.features.onsets import RNNOnsetProcessor, OnsetPeakPickingProcessor
        act = RNNOnsetProcessor()(str(bajo_wav))
        pp = OnsetPeakPickingProcessor(threshold=UMBRAL_ATAQUE_NEURAL, combine=0.04, pre_max=0.03,
                                       post_max=0.03, fps=100)
        return [float(t) for t in pp(act)]
    except Exception as ex:
        DIAG.setdefault("avisos", []).append(f"ataques neurales: {ex}"[:200])
        return None


def empieza_a_sonar(seg, tiempos, ataque, umbral_db):
    """When the note of an attack starts to sound: `ataque`, unless there is silence at it and in the ATAQUE_MUDO_S after
    it. Then, the first moment that sounds, or None (no note) if that is just the next attack starting. seg: the loudness
    (dB) of the frames up to the next attack, at `tiempos`; under umbral_db it is silence. The separated bass keeps a very
    faint noise where the recording is silent, and the attack detector can hear an attack there: by its loudest frame
    alone, the whole silence up to the next note passed as one long note."""
    suena = np.where((seg >= umbral_db) & (tiempos >= ataque))[0]
    if not len(suena):
        return None
    inicio = float(tiempos[suena[0]])
    if inicio - ataque < ATAQUE_MUDO_S:
        return ataque
    return inicio if tiempos[-1] - inicio >= ATAQUE_MUDO_S else None


def transcribir(bajo_wav, semicorchea=None):
    import librosa
    y, _ = librosa.load(str(bajo_wav), sr=SR, mono=True)
    o_env = librosa.onset.onset_strength(y=y, sr=SR, hop_length=HOP)
    ataques = librosa.onset.onset_detect(onset_envelope=o_env, sr=SR, hop_length=HOP,
                                         backtrack=True, units="time")
    neural = ataques_neurales(bajo_wav) if DETECTOR_ATAQUES in ("neural", "mixed") else None
    red = neural if DETECTOR_ATAQUES == "mixed" else None
    if DETECTOR_ATAQUES == "mixed":
        neural = None
    # Para el RITMO no sirve el inicio "retrocedido" (backtrack): retrocede hasta el mínimo de energía
    # anterior, y cuando la nota previa sigue sonando ese mínimo puede estar muy atrás. La nota acababa
    # una semicorchea antes (en la "a" del tiempo anterior) en vez de en el tiempo. Se usa el pico del
    # ataque menos el retroceso típico de la canción: mismo punto de referencia, sin los casos extremos.
    picos_on = librosa.onset.onset_detect(onset_envelope=o_env, sr=SR, hop_length=HOP,
                                          backtrack=False, units="time")
    if neural is not None and len(neural) > 4:
        # the neural detector also hears a string plucked again while it still rings (La-La-La-La), which
        # the energy-based one mostly missed. Its times are already the attack, so they are the rhythm;
        # each note's audio starts a little before (the pitch is measured from there)
        retroceso = None
        t_ritmo = list(neural)
        ataques = np.maximum(np.asarray(neural) - 0.02, 0.0)
    elif ATAQUE_POR_PICO and len(picos_on) == len(ataques) and len(ataques) > 4:
        retroceso = float(np.median(picos_on - ataques))
        t_ritmo = list(picos_on - retroceso)
    else:
        retroceso, t_ritmo = None, list(ataques)
    f0, _, vp = librosa.pyin(y, fmin=30, fmax=500, sr=SR, hop_length=HOP, frame_length=2048)
    tiempos = librosa.times_like(f0, sr=SR, hop_length=HOP)
    rms_db = librosa.amplitude_to_db(librosa.feature.rms(y=y, hop_length=HOP, frame_length=2048)[0], ref=1.0)
    pico = rms_db.max()

    # desvío de afinación de la grabación respecto a La=440 (cents), con los tramos de pitch fiable
    fiable = (~np.isnan(f0)) & (vp > 0.5)
    if fiable.sum() > 50:
        m = librosa.hz_to_midi(f0[fiable]); z = np.mean(np.exp(2j * np.pi * (m - np.round(m))))
        cents = float(np.angle(z) / (2 * np.pi) * 100)
    else:
        cents = 0.0
    FMIN = 21
    C = np.abs(librosa.cqt(y, sr=SR, hop_length=HOP, fmin=librosa.midi_to_hz(FMIN + cents / 100),
                           n_bins=72, bins_per_octave=12))

    def nota_cqt(idx):
        spec = C[:, idx].mean(axis=1); mejor, nota = -1, None
        for p in range(28, 60):            # respaldo: sólo E1 hacia arriba (por debajo da errores de octava)
            b = p - FMIN
            s = spec[b] + 0.6 * spec[b + 12] + 0.4 * spec[b + 19] + 0.3 * spec[b + 24]
            if s > mejor: mejor, nota = s, p
        return nota

    limites = list(ataques) + [len(y) / SR]
    notas, n_cqt, pitches_pyin, cortes = [], 0, [], []
    descartes = {"segmento_vacio": 0, "silencio": 0, "ataque_mudo": 0, "demasiado_corta": 0, "fuera_de_rango": 0}
    for i in range(len(ataques)):
        t0, t1 = limites[i], limites[i + 1]
        idx = np.where((tiempos >= t0) & (tiempos < t1))[0]
        if len(idx) < 2: descartes["segmento_vacio"] += 1; continue
        seg = rms_db[idx]
        if seg.max() - pico < ENERGIA_MIN_DB: descartes["silencio"] += 1; continue
        inicio = empieza_a_sonar(seg, tiempos[idx], t_ritmo[i], pico + ENERGIA_MIN_DB)
        if inicio is None: descartes["ataque_mudo"] += 1; continue
        if inicio != t_ritmo[i]:
            t0 = t_ritmo[i] = inicio
            suena = tiempos[idx] >= inicio
            seg, idx = seg[suena], idx[suena]
        bajo = np.where(seg < seg.max() - 30)[0]
        if len(bajo) and bajo[0] > 1:
            idx = idx[:bajo[0]]; t1 = tiempos[idx[-1]]
        if t1 - t0 < DUR_MIN: descartes["demasiado_corta"] += 1; continue
        ok = (~np.isnan(f0[idx])) & (vp[idx] > PYIN_MIN_PROB)
        if ok.sum() >= 2:
            p = int(round(librosa.hz_to_midi(np.median(f0[idx][ok])) - cents / 100))
            pitches_pyin.append(p)
        else:
            p = nota_cqt(idx[:max(4, len(idx) // 2)]); n_cqt += 1
        if 20 <= p <= 43 + TRASTE_MAX:
            notas.append((float(min(t_ritmo[i], t1 - 0.02)), float(t1), p))
        else:
            descartes["fuera_de_rango"] += 1
    n_antes = len(notas)
    guarda = 0.12
    if PARTIR_REPETIDAS and notas:
        # tras el ataque de una nota grave hay un pico, un bajón y luego el cuerpo de la nota: en ese tramo
        # no se corta (como mínimo 120 ms, o 3/4 de semicorchea si la canción es lenta)
        guarda = max(0.12, 0.75 * semicorchea) if semicorchea else 0.12
        notas, cortes = partir_reataques(notas, y, UMBRAL_REATAQUE_DB, min_dur=guarda)
    if red:
        notas, cortes_red = partir_con_red(notas, red, guarda if PARTIR_REPETIDAS else 0.12)
        cortes += cortes_red
    info_crepe, crepe_segura = {}, [False] * len(notas)
    crudo = {}
    if TONO_CREPE and notas:
        notas, info_crepe, crepe_segura = retonar_crepe(notas, y, cents, crudo)
    dur = np.array([t1 - t0 for t0, t1, _ in notas]) if notas else np.zeros(1)
    DIAG["transcripcion"] = {
        "retroceso_tipico_ms": round(retroceso * 1000) if retroceso is not None else None,
        "notas_antes_de_partir": n_antes, "cortes_por_reataque": len(notas) - n_antes, "crepe": info_crepe,
        "ataques": len(ataques), "detector_ataques": DETECTOR_ATAQUES if (neural is not None and len(neural) > 4) or red else "librosa",
        "notas": len(notas), "por_pyin": len(pitches_pyin), "por_cqt": n_cqt,
        "descartes": descartes,
        "tramas_con_tono_fiable_pct": round(100 * float(fiable.mean()), 1),
        "cents": round(cents, 1), "cents_concentracion": round(float(abs(z)), 3) if fiable.sum() > 50 else None,
        "duracion_notas_s": {"p10": round(float(np.percentile(dur, 10)), 3), "p50": round(float(np.median(dur)), 3),
                             "p90": round(float(np.percentile(dur, 90)), 3)},
        "rango_dinamico_db": round(float(pico - np.percentile(rms_db, 10)), 1),
    }
    # for the per-bar map, the notes whose pitch neither pYIN nor CREPE could measure (it comes from the CQT
    # fallback); for the playability index, the notes that came from splitting repeated ones
    medible = (~np.isnan(f0)) & (vp > PYIN_MIN_PROB)
    sin_tono = [t0 for (t0, t1, _), segura in zip(notas, crepe_segura)
                if not segura and int(medible[(tiempos >= t0) & (tiempos < t1)].sum()) < 2]
    extra = {"cortes": cortes, "sin_tono": sin_tono,
             "contorno": contorno_de_tono(len(y) / SR, f0, vp, rms_db, o_env, cents, crudo, y)}
    DIAG["transcripcion"]["notas_sin_tono_medido"] = len(sin_tono)
    return y, notas, len(ataques), n_cqt, cents, indice_pua(y), pitches_pyin, extra


def es_pua(indice):
    """¿Se marca el arreglo como tocado con púa? Lo fijado para el disco manda sobre la detección."""
    if PUA_FORZADA is not None:
        return bool(PUA_FORZADA)
    return bool(not np.isnan(indice) and indice >= PUA_UMBRAL_DB)


def indice_pua(y):
    """Contraste de energía aguda (2-8 kHz) entre el ataque (0-45 ms) y el sostenido (80-200 ms), en dB.
    La púa produce un 'clic' brillante y corto al pulsar; los dedos, mucho menos."""
    import librosa
    hop = 64; fr = SR / hop                       # ventana de 23 ms: no emborronar el ataque
    S = np.abs(librosa.stft(y, n_fft=512, hop_length=hop)) ** 2
    fq = librosa.fft_frequencies(sr=SR, n_fft=512)
    hf = S[(fq >= 2000) & (fq < 8000)].sum(0)
    # picos de ataque (sin retroceder: el retroceso cae ~60 ms antes del golpe), ventana desde 10 ms antes
    picos = librosa.onset.onset_detect(y=y, sr=SR, hop_length=256, backtrack=False, units="time")
    ini = ((np.asarray(picos) - 0.01) * fr).astype(int)
    ini = ini[ini >= 0]
    wa, s0, s1 = int(0.045 * fr), int(0.08 * fr), int(0.2 * fr)
    vals = []
    for i, o in enumerate(ini):
        fin = ini[i + 1] if i + 1 < len(ini) else len(hf)
        if fin - o < s1: continue
        vals.append(10 * np.log10((hf[o:o + wa].mean() + 1e-12) / (hf[o + s0:o + s1].mean() + 1e-12)))
    if vals:
        DIAG["pua"] = {"n": len(vals), "p25": round(float(np.percentile(vals, 25)), 2),
                       "p50": round(float(np.median(vals)), 2), "p75": round(float(np.percentile(vals, 75)), 2),
                       "umbral": PUA_UMBRAL_DB}
    return float(np.median(vals)) if len(vals) >= 20 else float("nan")


# ---------------- 3b. técnicas: slides, ligados y bends (roadmap B2) ----------------
def contorno_de_tono(duracion, f0, vp, rms_db, o_env, cents, crudo, y=None):
    """The song's pitch contour at CONTORNO_FPS: pYIN and CREPE pitch (MIDI, cents taken out; NaN where there is
    none), pYIN's voicing probability, CREPE's periodicity, loudness (dB) and onset strength; and the bass at
    AUDIO_TEC_SR (for the fine pitch of frecuencia_instantanea). About 1 MB for 4 minutes (float16); saved as
    contorno.npz when techniques are on, so the bench can try other thresholds without the audio."""
    import librosa
    n = int(duracion * CONTORNO_FPS) + 1
    idx = np.clip(np.round(np.arange(n) / CONTORNO_FPS * SR / HOP).astype(int), 0, len(f0) - 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        m_py = librosa.hz_to_midi(f0) - cents / 100
    def a_n(v, relleno):
        v = np.asarray(v, dtype=np.float32)[:n]
        return np.concatenate([v, np.full(n - len(v), relleno, dtype=np.float32)])
    return {"pyin": np.asarray(m_py, dtype=np.float32)[idx], "pyin_vp": np.asarray(vp, dtype=np.float32)[idx],
            "rms": np.asarray(rms_db, dtype=np.float32)[np.clip(idx, 0, len(rms_db) - 1)],
            "onset": np.asarray(o_env, dtype=np.float32)[np.clip(idx, 0, len(o_env) - 1)],
            "crepe": a_n(crudo.get("crepe", []), np.nan), "crepe_per": a_n(crudo.get("crepe_per", []), 0.0),
            "audio": (librosa.resample(np.asarray(y, dtype=np.float32), orig_sr=SR, target_sr=AUDIO_TEC_SR)
                      if y is not None else np.zeros(0, dtype=np.float32)),
            "cents": np.array([cents], dtype=np.float32)}


def guardar_contorno(ruta, C, notas, grid, pitches_pyin):
    """contorno.npz: the pitch contour and what the steps after the transcription need (notes, grid, pYIN
    pitches), so that banco.py techniques can redo techniques, quantization and fingering in seconds."""
    np.savez_compressed(ruta, **{k: np.asarray(v, dtype=np.float16) for k, v in C.items()},
                        notas=np.asarray(notas, dtype=np.float64).reshape(-1, 3), grid=np.asarray(grid, dtype=np.float64),
                        pitches_pyin=np.asarray(pitches_pyin, dtype=np.int16))


def leer_contorno(ruta):
    d = np.load(ruta)
    C = {k: d[k].astype(np.float32) for k in ("pyin", "pyin_vp", "rms", "onset", "crepe", "crepe_per", "audio", "cents")}
    notas = [(float(a), float(b), int(round(p))) for a, b, p in d["notas"]]
    return C, notas, d["grid"], [int(x) for x in d["pitches_pyin"]]


def _sin_saltos_de_octava(v):
    """Undoes octave errors in a pitch track: a jump of about 12 semitones from one frame to the next is the
    tracker changing octave, not the bassist (a real slide goes through the frets in between)."""
    v = v.copy()
    idx = np.flatnonzero(~np.isnan(v))
    if len(idx) < 2:
        return v
    desplaza, previo = 0.0, v[idx[0]]
    for i in idx[1:]:
        d = v[i] + desplaza - previo
        if abs(abs(d) - 12) < 1.5:
            desplaza -= 12 * np.sign(d)
        v[i] += desplaza
        previo = v[i]
    return v


def _tramo(C, t0, t1, p, par, ref=None):
    """The contour of t0..t1 (frames of 1/CONTORNO_FPS s): CREPE and pYIN each without octave jumps and moved to
    the octave of pitch p (measured on ref = (ta, tb), by default the first 60 % of the stretch), and both mixed
    (CREPE where it is sure, else pYIN). Returns (start frame, CREPE, pYIN, mixed)."""
    a = max(0, int(round(t0 * CONTORNO_FPS))); b = min(len(C["crepe"]), int(round(t1 * CONTORNO_FPS)))
    if b - a < 2:
        return a, np.zeros(0), np.zeros(0), np.zeros(0)
    cr = np.where(C["crepe_per"][a:b] >= par["tono_min_per"], C["crepe"][a:b], np.nan).astype(float)
    py = np.where(C["pyin_vp"][a:b] >= PYIN_MIN_PROB, C["pyin"][a:b], np.nan).astype(float)
    ra, rb = ref if ref is not None else (t0, t0 + 0.6 * (t1 - t0))
    ia, ib = max(0, int(round(ra * CONTORNO_FPS)) - a), max(1, int(round(rb * CONTORNO_FPS)) - a)
    out = []
    for v in (cr, py):
        v = _sin_saltos_de_octava(v)
        base = v[ia:ib][~np.isnan(v[ia:ib])]
        if len(base):
            v = v + 12 * round((p - float(np.median(base))) / 12)
        out.append(v)
    cr, py = out
    mezcla = np.where(np.isnan(cr), py, cr)
    return a, cr, py, mezcla


def _mediana(v):
    v = v[~np.isnan(v)]
    return float(np.median(v)) if len(v) else float("nan")


def _transicion(c, pa, pb, desde=0, tol=0.5, quieto=3):
    """Where a contour leaves pitch pa and settles on pb (within tol semitones, for quieto frames). Returns (last
    frame on pa, first frame on pb, frames in between that are neither, whether those go one way only) or None if
    it never settles on pb."""
    cerca_b = np.abs(c - pb) < tol
    llega = None
    for k in range(desde, len(c) - quieto + 1):
        v = c[k:k + quieto]
        if np.all(cerca_b[k:k + quieto] | np.isnan(v)) and cerca_b[k]:
            llega = k; break
    if llega is None:
        return None
    previos = np.flatnonzero(np.abs(c[:llega] - pa) < tol)
    if not len(previos):
        return None
    sale = int(previos[-1])
    medio = c[sale + 1:llega]
    medio = medio[~np.isnan(medio)]
    lo, hi = min(pa, pb) - 0.6, max(pa, pb) + 0.6
    d = np.diff(medio) if len(medio) > 1 else np.zeros(0)
    una_via = bool(np.all((medio >= lo) & (medio <= hi))) and bool(np.all(d * np.sign(pb - pa) > -0.4))
    return sale, llega, len(medio), una_via


def _subida_db(C, t):
    """Rise in loudness at instant t (dB): loudest 40 ms after minus quietest 40 ms before. A pluck makes it jump;
    a hammer-on, a pull-off or the end of a slide hardly change it."""
    i = int(round(t * CONTORNO_FPS)); r = C["rms"]
    if i < 1 or i >= len(r):
        return 99.0
    return float(r[i:i + 4].max() - r[max(0, i - 4):i].min())


def sigue_sonando(C, t, caida_max_db):
    """The string keeps sounding into instant t: the quietest moment of the 60 ms before isn't more than
    caida_max_db under the note that follows. Before a pluck the old note is often stopped (a dip); a hammer-on,
    a pull-off or a slide never stop the string."""
    i = int(round(t * CONTORNO_FPS)); r = C["rms"]
    if i < 6 or i + 6 > len(r):
        return False
    return float(r[i - 6:i + 1].min()) >= float(r[i:i + 6].max()) - caida_max_db


def _fuerza_ataque(C, t):
    i = int(round(t * CONTORNO_FPS)); o = C["onset"]
    return float(o[max(0, i - 3):i + 4].max()) if 0 <= i < len(o) else 0.0


def frecuencia_instantanea(C, t0, t1, pa, pb, armonico=None):
    """Fine pitch (MIDI, cents taken out) of the bass between t0 and t1, one value per ms, from the phase of the
    bass band-passed around pitches pa..pb (analytic signal). CREPE and pYIN look at 90-130 ms at a time, so
    any change of pitch looks like a glide to them; this follows the string within a period or two, enough to
    tell a slide (fret after fret) from a hammer-on or pull-off (one jump). NaN where the band is quiet.
    Some bass sounds (and stems) have hardly any fundamental: then the second harmonic is followed instead (up to
    six semitones apart, so the third harmonic stays out). Returns (times, pitches) or None."""
    if armonico is None:
        r = frecuencia_instantanea(C, t0, t1, pa, pb, 1)
        if (r is None or np.mean(np.isnan(r[1])) > 0.3) and abs(pb - pa) <= 6:
            r2 = frecuencia_instantanea(C, t0, t1, pa, pb, 2)
            if r2 is not None and (r is None or np.mean(np.isnan(r2[1])) < np.mean(np.isnan(r[1]))):
                return r2
        return r
    from scipy.signal import butter, sosfiltfilt, hilbert
    x, sr = C.get("audio"), AUDIO_TEC_SR
    if x is None or not len(x):
        return None
    lo_n, hi_n = min(pa, pb), max(pa, pb)
    f_bajo, f_alto = armonico * 440 * 2 ** ((lo_n - 69) / 12), armonico * 440 * 2 ** ((hi_n - 69) / 12)
    if hi_n - lo_n > 10 or f_alto * 1.2 > sr / 2:   # the band would let the lower note's next harmonic in
        return None
    tope = 1.85 if armonico == 1 else 1.4           # under the next harmonic of the lower note
    banda = (f_bajo / 2 ** (2.5 / 12), min(f_alto * 2 ** (2.5 / 12), tope * f_bajo))
    a = max(0, int((t0 - 0.08) * sr)); b = min(len(x), int((t1 + 0.08) * sr))
    if b - a < int(0.05 * sr):
        return None
    sos = butter(4, banda, btype="band", fs=sr, output="sos")
    z = hilbert(sosfiltfilt(sos, x[a:b].astype(np.float64)))
    fi = np.diff(np.unwrap(np.angle(z))) * sr / (2 * np.pi)
    env = np.abs(z[1:])
    paso = sr // 1000 * 1 or 1
    ancho = max(3, int(sr / f_bajo))                     # one period of the lower note
    fi = np.convolve(fi, np.ones(ancho) / ancho, mode="same")
    env_s = np.convolve(env, np.ones(ancho) / ancho, mode="same")
    with np.errstate(divide="ignore", invalid="ignore"):
        m = 69 + 12 * np.log2(np.clip(fi / armonico, 1e-3, None) / 440) - float(C["cents"][0]) / 100
    m[(env_s < 0.15 * env_s.max()) | (fi <= 0)] = np.nan
    t = (a + 1 + np.arange(len(m))) / sr
    dentro = (t >= t0) & (t <= t1)
    return t[dentro][::paso], m[dentro][::paso]


def paso_fino(C, t_sale, t_llega, pa, pb):
    """The change from pitch pa to pb measured with frecuencia_instantanea around the stretch where the coarse
    contour moves (t_sale..t_llega). Returns {"dt": s from leaving pa to settling on pb, "t_llega": when it
    settles, "escalones": share of that time spent on the semitones in between, "una_via": it only goes one way}
    or None if the fine pitch can't follow it."""
    r = frecuencia_instantanea(C, t_sale - 0.12, t_llega + 0.12, pa, pb)
    if r is None:
        return None
    t, m = r
    if len(m) < 20 or np.mean(np.isnan(m)) > 0.3:
        return None
    from scipy.ndimage import median_filter
    m = median_filter(np.nan_to_num(m, nan=np.nanmedian(m)), size=9, mode="nearest")
    # tight: with 0.5 a one-semitone change would leave pa and reach pb at the same instant
    tr = _transicion(m, pa, pb, tol=0.2, quieto=20)
    if tr is None:
        return None
    sale, llega, _, una_via = tr
    # settled on pb: stay there 20 ms
    # a fretted slide stops a moment on each fret on the way; a bend goes through the pitches in between evenly.
    # Share of the way spent within 0.2 of a semitone in between: about 0.4 when gliding evenly, more on frets
    medio = m[sale + 1:llega]
    medio = medio[(np.abs(medio - pa) > 0.5) & (np.abs(medio - pb) > 0.5)]
    escalones = float(np.mean(np.abs(medio - np.round(medio)) < 0.2)) if len(medio) >= 5 else 0.0
    return {"dt": (t[llega] - t[sale]), "t_sale": float(t[sale]), "t_llega": float(t[llega]),
            "escalones": escalones, "una_via": una_via}


def detectar_tecnicas(notas, C, modo, par=None, traza=None):
    """B2. Techniques from the pitch contour. notas: [(t0, t1, midi)] after the pitch stage; C: contorno_de_tono.
    Returns (notes, techniques): the notes (changed where a technique says where a note really starts: a slide's
    arrival note starts when the slide arrives; a note the onset detector cut in the middle of a bend goes back
    into it; a note whose pitch slides to another one and stays there is split in two) and, for each note, None
    or a dict:
      slide: semitones (+ up, - down) and enlace: index of the linked note it arrives at (or None)
      destino: True for that arrival note (not plucked: it continues the slide)
      legato: "h" (hammer-on) or "p" (pull-off) and desde: index of the note it comes from
      bend: [(seconds from the note's start, step in semitones)], with dur: the note's length
      vibrato: True;  unpitched: semitones of a slide to nowhere at the end of the note."""
    par = par or TEC_PARAMS[modo]
    usar = set(par["usar"])
    fps = CONTORNO_FPS
    notas = [list(n) for n in notas]
    if not notas:
        return [], []
    fuerzas = np.array([_fuerza_ataque(C, t0) for t0, _, _ in notas])
    fuerza_tipica = float(np.median(fuerzas)) if len(fuerzas) else 1.0
    g = par["guarda"]
    motivos = {}

    def descarte(m, t=None):
        motivos[m] = motivos.get(m, 0) + 1
        if traza is not None and t is not None:
            traza.append((round(t, 3), m))

    def golpe_en(ta, tb):
        """Loudest rise in loudness between ta and tb (a pluck inside a slide or a bend)."""
        return max(_subida_db(C, x / fps) for x in range(int(ta * fps), int(tb * fps) + 1))

    def coinciden(cr, py, a, b):
        """Both trackers give the same pitch over frames a..b (only checked in safe)."""
        if not par["acuerdo"]:
            return True
        x, y_ = _mediana(cr[a:b]), _mediana(py[a:b])
        return not (np.isnan(x) or np.isnan(y_)) and abs(x - y_) < 0.4

    tec = [None] * len(notas)
    quitar = set()
    # ---- between two notes: the second one isn't plucked (slide arriving, hammer-on, pull-off, bend) ----
    for i in range(len(notas) - 1):
        (a0, a1, pa_n), (b0, b1, pb_n) = notas[i], notas[i + 1]
        if pa_n == pb_n or b0 - a1 > par["hueco_max"] or tec[i + 1] is not None or i in quitar:
            continue
        a, cr, py, c = _tramo(C, a0, b1, pa_n, par, ref=(a0 + g, a0 + g + 0.6 * max(a1 - a0 - g, 0.02)))
        if len(c) < 6:
            continue
        ib = int(round(b0 * fps)) - a
        if not sigue_sonando(C, b0, par["caida_max_db"]):
            descarte("hueco_en_el_sonido", b0); continue
        # each note's own pitch: the first half of the first one, the end of the second one (the onset detector
        # often puts the second note where a slide starts, so its beginning is still on the way)
        ia0 = int(round((a0 + g) * fps)) - a
        ia1 = max(ia0 + 2, (ib + ia0) // 2)
        pa = _mediana(c[ia0:ia1])
        if np.isnan(pa):
            continue
        ib0, ib1 = ib + int(round(g * fps)), min(len(c) - 2, ib + int(round((g + 0.12) * fps)))
        for ib0_, ib1_ in ((ib0, ib1), (ib + max(int(round(g * fps)), int(0.4 * (len(c) - ib))), len(c) - 3)):
            pb = _mediana(c[ib0_:ib1_])
            if not np.isnan(pb) and int(round(pb - pa)) == pb_n - pa_n:
                ib0, ib1 = ib0_, ib1_
                break
        if np.isnan(pb):
            continue
        dp = int(round(pb - pa))
        if dp != pb_n - pa_n or abs((pb - pa) - dp) > 0.4:
            descarte(f"salto_distinto_de_las_notas", b0); continue
        if not (coinciden(cr, py, ia0, ia1) and coinciden(cr, py, ib0, ib1)):
            descarte("crepe_y_pyin_discrepan", b0); continue
        tr = _transicion(c, pa, pb, desde=ia0)
        if tr is None:
            continue
        fino = paso_fino(C, (a + tr[0]) / fps, (a + tr[1]) / fps, pa_n, pb_n)
        if fino is None:
            descarte("tono_fino_ilegible", b0); continue
        dt, golpe = fino["dt"], golpe_en(fino["t_sale"] - 0.03, fino["t_llega"] + 0.03)
        # two semitones up can be a slide of two frets or a bend of a tone: the stops on the fret in between decide
        # (three or more is always a slide: bass bends are a tone at most)
        if "slide" in usar and abs(dp) >= par["slide_min_st"] and par["slide_min_s"] <= dt <= par["slide_max_s"] \
                and fino["una_via"] and (abs(dp) >= 3 or fino["escalones"] >= par["escalones_min"]) \
                and golpe < par["golpe_db"]:
            # the arrival note starts when the slide arrives (the onset detector often hears the start of it)
            t_llega = max(fino["t_llega"], a0 + 0.05)
            if t_llega < b1 - 0.03:
                notas[i][1] = t_llega; notas[i + 1][0] = t_llega
            tec[i] = {"slide": dp, "enlace": i + 1}
            tec[i + 1] = {"destino": True}
        elif "legato" in usar and 1 <= abs(dp) <= par["legato_max_st"] and dt <= par["legato_max_s"] \
                and _subida_db(C, b0) < par["ataque_debil_db"] \
                and _fuerza_ataque(C, b0) < par["ataque_debil_rel"] * fuerza_tipica:
            tec[i + 1] = {"legato": "h" if dp > 0 else "p", "desde": i}
        elif "bend" in usar and 0 < dp <= par["bend_max_par"] and dt >= par["bend_subida_min_s"] \
                and fino["escalones"] < par["escalones_min"] and golpe < par["golpe_db"] \
                and (i + 2 >= len(notas) or notas[i + 2][0] - b1 > 0.02 or notas[i + 2][2] != pa_n
                     or _subida_db(C, notas[i + 2][0]) >= par["ataque_debil_db"]):
            # the onset detector cut a bend in two: the second half goes back into the first, which gets the curve
            a2, cr2, py2, c2 = _tramo(C, a0 + g, b1, pa_n, par, ref=(a0 + g, a1))
            if len(c2) >= 6:
                notas[i][1] = b1
                tec[i] = {"bend": curva_bend(c2 - pa, a2 / fps - a0), "dur": b1 - a0}
                quitar.add(i + 1)
        else:
            descarte("ni_slide_ni_ligado", b0)
            if traza is not None:
                traza.append((round(b0, 3), f"  dp={dp} dt={dt:.3f} esc={fino['escalones']:.2f} golpe={golpe:.1f} "
                                            f"subida={_subida_db(C, b0):.1f} fuerza={_fuerza_ataque(C, b0) / fuerza_tipica:.2f}"))

    # ---- inside one note: slide to another pitch that stays, bend, vibrato, slide to nowhere at the end ----
    out_n, out_t, mapa = [], [], {}
    for i, (t0, t1, p) in enumerate(notas):
        if i in quitar:
            continue
        mapa[i] = len(out_n)
        if tec[i] is not None or t1 - t0 < 0.12:
            out_n.append((t0, t1, p)); out_t.append(tec[i]); continue
        a, cr, py, c = _tramo(C, t0 + g, t1, p, par)
        hecho = None
        if len(c) >= 8 and np.mean(~np.isnan(c)) >= par["voz_min"]:
            pa = _mediana(c[:5])
            pe = _mediana(c[-7:-1]) if len(c) >= 10 else float("nan")
            if not np.isnan(pa) and round(pa) == p and abs(pa - round(pa)) < 0.35:
                if "slide" in usar and not np.isnan(pe) and abs(pe - pa) >= par["slide_min_st"] \
                        and abs(pe - round(pe)) < 0.35:
                    tr = _transicion(c, pa, pe)
                    fino = paso_fino(C, (a + tr[0]) / fps, (a + tr[1]) / fps, p, int(round(pe))) if tr else None
                    if fino is not None and tr[0] >= 4:
                        golpe = golpe_en(fino["t_sale"] - 0.03, fino["t_llega"] + 0.03)
                        dp = int(round(pe - pa))
                        if par["slide_min_s"] <= fino["dt"] <= par["slide_max_s"] and fino["una_via"] \
                                and (abs(dp) >= 3 or fino["escalones"] >= par["escalones_min"]) \
                                and golpe < par["golpe_db"] and coinciden(cr, py, 0, 5) \
                                and coinciden(cr, py, len(c) - 7, len(c) - 1):
                            t_llega = fino["t_llega"]
                            if t1 - t_llega >= par["slide_enlace_min"]:
                                hecho = [(t0, t_llega, p, {"slide": dp, "enlace": "siguiente"}),
                                         (t_llega, t1, p + dp, {"destino": True})]
                            else:
                                hecho = [(t0, t1, p, {"slide": dp, "enlace": None})]
                        elif golpe >= par["golpe_db"]:
                            descarte("golpe_dentro_del_slide")
                # bend: the pitch rises smoothly, less than a tone or so, and comes back or stays
                if hecho is None and "bend" in usar:
                    hecho = bend_en_nota(C, c, py, a, t0, t1, p, pa, par, golpe_en, descarte)
                if hecho is None and "vibrato" in usar and par.get("vibrato") and t1 - t0 >= 0.3:
                    if vibrato(C, t0, t1, p, par):
                        hecho = [(t0, t1, p, {"vibrato": True})]
                        # the swinging pitch makes the onset detector cut the note: an unplucked piece of the
                        # same pitch just before goes back into it
                        if out_n and out_t[-1] is None and out_n[-1][2] == p and t0 - out_n[-1][1] < 0.02 \
                                and _subida_db(C, t0) < par["ataque_debil_db"] and sigue_sonando(C, t0, par["caida_max_db"]):
                            hecho = [(out_n[-1][0], t1, p, {"vibrato": True})]
                            out_n.pop(); out_t.pop()
                            mapa[i - 1] = mapa[i] = len(out_n)
                if hecho is None and "unpitched" in usar and par.get("slide_final"):
                    u = slide_final(c, pa, par)
                    if u:
                        hecho = [(t0, t1, p, {"unpitched": u})]
        if hecho is None:
            out_n.append((t0, t1, p)); out_t.append(tec[i])
        else:
            base = len(out_n)
            for k, (x0, x1, xp, xt) in enumerate(hecho):
                if xt.get("enlace") == "siguiente":      # a split: its arrival note is the next one, new index
                    xt = {"slide": xt["slide"], "enlace_nuevo": base + k + 1}
                out_n.append((x0, x1, xp)); out_t.append(xt)
    # partners found in the first pass point to old indices: move them to the new ones
    final = []
    for t in out_t:
        if t and "desde" in t:
            t = dict(t, desde=mapa[t["desde"]])
        elif t and "enlace_nuevo" in t:
            t = {"slide": t["slide"], "enlace": t["enlace_nuevo"]}
        elif t and t.get("enlace") is not None:
            t = dict(t, enlace=mapa[t["enlace"]])
        final.append(t)
    DIAG["tecnicas_deteccion"] = {"descartes": motivos, "notas_unidas_a_un_bend": len(quitar)}
    return [tuple(n) for n in out_n], final


def bend_en_nota(C, c, py, a, t0, t1, p, pa, par, golpe_en, descarte):
    """A bend inside one note: the pitch rises smoothly (the fine pitch takes bend_subida_min_s or more), by
    bend_min_st to bend_max_st, stays up a while, and doesn't swing (vibrato). Returns [(t0, t1, p, technique)]
    or None."""
    fps = CONTORNO_FPS
    d = c - pa
    if not np.any(~np.isnan(d)):
        return None
    dmax = float(np.nanmax(d))
    if not par["bend_min_st"] <= dmax <= par["bend_max_st"]:
        return None
    k_alto = int(np.nanargmax(d >= 0.8 * dmax))
    arriba = np.nansum(d >= 0.5 * dmax) / fps
    cruces = int(np.sum(np.diff(np.sign(np.nan_to_num(d - 0.5 * dmax, nan=-1))) != 0))
    visto = (not par["acuerdo"]) or (np.any(~np.isnan(py)) and float(np.nanmax(py - pa)) >= par["bend_min_st"])
    if arriba < 0.05 or cruces > 2 or not visto:
        descarte("bend_dudoso"); return None
    # the rise, with the fine pitch: a bend takes a while; a fret change (slide of one, hammer-on) is a jump
    t_alto = (a + k_alto) / fps
    r = frecuencia_instantanea(C, max(t0, t_alto - 0.35), t_alto + 0.05, p, p + max(1, int(np.ceil(dmax))))
    if r is None:
        descarte("tono_fino_ilegible"); return None
    tt, m = r
    from scipy.ndimage import median_filter
    m = median_filter(np.nan_to_num(m - pa, nan=0.0), size=9, mode="nearest")
    alto = np.flatnonzero(m >= 0.8 * dmax)
    if not len(alto):
        return None
    bajos = np.flatnonzero(m[:alto[0]] <= 0.2 * dmax)
    subida = (tt[alto[0]] - tt[bajos[-1]]) if len(bajos) else 0.0
    if subida < par["bend_subida_min_s"] or golpe_en(t_alto - subida - 0.03, t_alto + 0.03) >= par["golpe_db"]:
        descarte("bend_dudoso"); return None
    return [(t0, t1, p, {"bend": curva_bend(d, a / fps - t0), "dur": t1 - t0})]


def curva_bend(d, desplaza):
    """Bend curve for Rocksmith: [(s from the note's start, step)] where the step (semitones, in quarter tones)
    changes. d: deviation from the note's pitch per frame; desplaza: s from the note's start to frame 0."""
    from scipy.ndimage import median_filter
    d = np.nan_to_num(d, nan=0.0)
    d = median_filter(d, size=5, mode="nearest")
    pasos = np.clip(np.round(d * 2) / 2, 0, 3)
    curva, previo = [], 0.0
    for k, s in enumerate(pasos):
        if s != previo:
            curva.append((round(desplaza + k / CONTORNO_FPS, 3), float(s))); previo = s
    if len(curva) > 8:                     # keep the shape: rise, peak, release
        k_max = int(np.argmax([s for _, s in curva]))
        keep = sorted({0, k_max, len(curva) - 1} | set(range(0, len(curva), max(1, len(curva) // 6))))
        curva = [curva[k] for k in keep]
    return curva


def vibrato(C, t0, t1, p, par):
    """Vibrato: with the fine pitch (CREPE smooths it away), the pitch swings around the note at 3.5-9 Hz, a
    quarter tone or more from peak to peak, four swings or more, and never strays a semitone."""
    from scipy.ndimage import uniform_filter1d
    r = frecuencia_instantanea(C, t0 + 0.08, t1 - 0.04, p - 1, p + 1)
    if r is None:
        return False
    _, m = r
    m = m[::10]                                   # 100 per second
    ok = ~np.isnan(m)
    if len(m) < 25 or ok.mean() < 0.8:
        return False
    m[~ok] = np.interp(np.flatnonzero(~ok), np.flatnonzero(ok), m[ok])
    if np.max(np.abs(m - p)) > 1.0:
        return False
    x = m - uniform_filter1d(m, size=25, mode="nearest")
    x = x[5:-5]
    if len(x) < 20:
        return False
    amplitud = float(np.percentile(x, 95) - np.percentile(x, 5))
    cruces = int(np.sum(np.diff(np.sign(x)) != 0))
    hz = cruces / 2 / (len(x) / 100)
    lo, hi = par.get("vibrato_hz", (3.5, 9.0))
    return amplitud >= par.get("vibrato_min_st", 0.25) and lo <= hz <= hi and cruces >= 8


def slide_final(c, pa, par):
    """Slide to nowhere at the end of a note: the last frames leave the note's pitch one way only, by
    slide_final_min_st semitones or more. Returns the semitones (rounded) or 0."""
    cola = c[-15:]
    cola = cola[~np.isnan(cola)]
    if len(cola) < 6:
        return 0
    d = cola - pa
    fin = float(d[-1])
    if abs(fin) < par.get("slide_final_min_st", 3.0) or abs(d[0]) > 0.5:
        return 0
    paso = np.diff(d) * np.sign(fin)
    if np.mean(paso > -0.2) < 0.85:
        return 0
    return int(round(fin))


# ---------------- dead notes (roadmap B3) ----------------
ENV_SR_PASO = 0.005        # loudness envelopes of the dead-note measures: one value every 5 ms...
ENV_VENTANA = 0.02         # ... over 20 ms


def envolvente_db(x, sr, ventana_s=ENV_VENTANA, paso_s=ENV_SR_PASO):
    """Loudness (dB) of a signal every paso_s over windows of ventana_s; frame k is centred at k * paso_s +
    ventana_s / 2."""
    w, h = max(1, int(round(ventana_s * sr))), max(1, int(round(paso_s * sr)))
    x = np.asarray(x, dtype=np.float64)
    if len(x) < w:
        x = np.pad(x, (0, w - len(x)))
    n = 1 + (len(x) - w) // h
    c = np.concatenate([[0.0], np.cumsum(x * x)])
    i = np.arange(n) * h
    return 10 * np.log10((c[i + w] - c[i]) / w + 1e-12)


def _frame_env(t):
    return int(round((t - ENV_VENTANA / 2) / ENV_SR_PASO))


def ataques_graves(y, sr):
    """Attacks in the low end (under 300 Hz) of a signal: {"t": times, "subida": dB risen in 30 ms, "env": the
    low-end loudness (dB, one value every ENV_SR_PASO)}. For the rest of the mix it finds the kick and the snare's
    body, the drums that leak into the bass stem; the bass hits are found the same way, so both times compare."""
    from scipy.signal import butter, sosfiltfilt, find_peaks
    y = np.asarray(y, dtype=np.float64)
    if len(y) < 64:
        return {"t": np.zeros(0), "subida": np.zeros(0), "env": np.full(1, -120.0)}
    g = sosfiltfilt(butter(4, 300, btype="low", fs=sr, output="sos"), y)
    env = envolvente_db(g, sr)
    atras = int(round(0.03 / ENV_SR_PASO))
    previo = np.array([env[max(0, k - atras):k].min() if k else env[0] for k in range(len(env))])
    sube = env - previo
    suelo = np.percentile(env, 99) - 50
    picos, _ = find_peaks(sube, height=3.0, distance=int(round(0.05 / ENV_SR_PASO)))
    picos = picos[env[picos] > suelo]
    return {"t": picos * ENV_SR_PASO + ENV_VENTANA / 2, "subida": sube[picos], "env": env}


def graves_del_resto(rutas):
    """ataques_graves of the rest of the mix (the other stems added up), at AUDIO_TEC_SR like the bass contour.
    None if it can't be read."""
    try:
        import soundfile as sf, librosa
        y, sr = None, 44100
        for p in rutas or []:
            d, sr = sf.read(str(p), always_2d=True)
            m = d.mean(axis=1)
            y = m if y is None else y[:len(m)] + m[:len(y)]
        if y is None:
            return None
        return ataques_graves(librosa.resample(y.astype(np.float32), orig_sr=sr, target_sr=AUDIO_TEC_SR), AUDIO_TEC_SR)
    except Exception as ex:
        DIAG.setdefault("avisos", []).append(f"notas muertas (resto): {ex}"[:200])
        return None


def rasgos_muertas(notas, C, resto=None):
    """B3: the measures that tell a dead note (a pluck without pitch, cut at once by the fretting hand) for each
    transcribed note that might be one (few frames with a trusted pitch). C: the pitch contour (contorno_de_tono);
    resto: ataques_graves of the rest of the mix, or None. Returns a list of dicts (see MUERTAS_PARAMS):
      pyin_ok, crepe_ok  share of the note's first frames (up to 150 ms) with a pitch pYIN / CREPE trust
      ataque_db          rise of the loudness at the attack over the 50 ms before
      nivel_db           its peak against the song's loud bass (99th percentile)
      caida_db, span_s   how much it falls after the peak, within caida_s or before the next note, and that time
      plano              spectral flatness (30-400 Hz) of its first 64 ms: 0 a clear pitch, towards 1 a thud
      resto_dt_ms, resto_subida_db  the nearest low attack of the rest of the mix to the bass hit and its rise
      rel_resto_db       the bass stem's low end against the rest's at the hit (a leak is much quieter)"""
    if not notas or C is None or not len(C.get("audio", [])):
        return []
    sr = AUDIO_TEC_SR
    a = np.asarray(C["audio"], dtype=np.float64)
    E = envolvente_db(a, sr)
    p99 = float(np.percentile(E, 99))
    graves = ataques_graves(a, sr)
    py, vp, cp = C["pyin"], C["pyin_vp"], C["crepe_per"]
    n100 = len(vp)
    out = []
    for i, (t0, t1, p) in enumerate(notas):
        f0 = int(round(t0 * CONTORNO_FPS))
        nf = int(np.clip(round(0.6 * (t1 - t0) * CONTORNO_FPS), 5, 15))
        if f0 >= n100:
            continue
        sl = slice(f0, min(n100, f0 + nf))
        pyin_ok = float(np.mean((~np.isnan(py[sl])) & (vp[sl] > PYIN_MIN_PROB)))
        crepe_ok = float(np.mean(cp[sl] > 0.3)) if len(cp) > f0 else 0.0
        if pyin_ok > 0.5 or crepe_ok > 0.5:
            continue                               # a pitched note: never a candidate
        k0 = _frame_env(t0)
        if k0 >= len(E) - 2:
            continue
        a0, a1 = max(0, k0 - 2), min(len(E), k0 + 13)
        kp = a0 + int(np.argmax(E[a0:a1]))
        pico = float(E[kp])
        antes = E[max(0, k0 - 10):max(1, k0 - 1)]
        ataque = pico - float(antes.min()) if len(antes) else 0.0
        sig = notas[i + 1][0] if i + 1 < len(notas) else t1 + 1.0
        k_fin = min(kp + int(round(MUERTAS_PARAMS["caida_s"] / ENV_SR_PASO)), _frame_env(sig) - 2, len(E) - 1)
        caida = pico - float(E[kp:k_fin + 1].min()) if k_fin > kp else 0.0
        span = max(0, k_fin - kp) * ENV_SR_PASO
        # the bass hit: the low-end attack nearest the note's start
        tg = graves["t"]
        cerca = np.flatnonzero(np.abs(tg - t0) <= 0.05) if len(tg) else np.zeros(0, dtype=int)
        t_golpe = float(tg[cerca[np.argmin(np.abs(tg[cerca] - t0))]]) if len(cerca) else float(t0)
        i0 = max(0, int(round((t_golpe - 0.005) * sr)))
        seg = a[i0:i0 + int(0.064 * sr)]
        plano = None
        if len(seg) >= 32:
            P = np.abs(np.fft.rfft(seg * np.hanning(len(seg)), n=512)) ** 2 + 1e-12
            fr = np.fft.rfftfreq(512, 1 / sr)
            banda = P[(fr >= 30) & (fr <= 400)]
            plano = float(np.exp(np.mean(np.log(banda))) / np.mean(banda))
        d = {"i": i, "t": round(float(t0), 4), "t1": round(float(t1), 4), "p": int(p),
             "pyin_ok": round(pyin_ok, 2), "crepe_ok": round(crepe_ok, 2), "ataque_db": round(ataque, 1),
             "nivel_db": round(pico - p99, 1), "caida_db": round(caida, 1), "span_s": round(span, 3),
             "plano": round(plano, 3) if plano is not None else None, "golpe": round(t_golpe, 4)}
        if resto is not None:
            tr = resto["t"]
            if len(tr):
                j = int(np.argmin(np.abs(tr - t_golpe)))
                d["resto_dt_ms"] = round(1000 * float(tr[j] - t_golpe), 1)
                d["resto_subida_db"] = round(float(resto["subida"][j]), 1)
            kg = _frame_env(t_golpe)
            eb, er = graves["env"], resto["env"]
            if 0 <= kg < min(len(eb), len(er)):
                vb = float(eb[max(0, kg - 2):kg + 3].max()); vr = float(er[max(0, kg - 2):kg + 3].max())
                d["rel_resto_db"] = round(vb - vr, 1)
        out.append(d)
    return out


def es_muerta(c, params=None):
    """Whether a candidate (rasgos_muertas, with its slot from tab_desde_notas) is written as a dead note.
    Returns (bool, reason it isn't)."""
    p = dict(MUERTAS_PARAMS, **(params or {}))
    if not c.get("vivo", True):
        return False, "cuantizar"
    if c["pyin_ok"] > p["tono_max"] or c["crepe_ok"] > p["tono_max"]:
        return False, "tono"
    if c["ataque_db"] < p["ataque_min_db"]:
        return False, "ataque"
    if c["nivel_db"] < p["nivel_min_db"]:
        return False, "nivel"
    if c["span_s"] < p["span_min_s"]:
        return False, "sin_sitio"
    # a shorter room than caida_s asks for the same fall per second
    if c["caida_db"] < p["caida_min_db"] * min(1.0, c["span_s"] / p["caida_s"]):
        return False, "caida"
    if p.get("plano_min") and (c.get("plano") is None or c["plano"] < p["plano_min"]):
        return False, "plano"
    dt = c.get("resto_dt_ms")
    if dt is not None and abs(dt) <= p["resto_ms"] and c.get("resto_subida_db", 0) >= p["resto_min_db"] \
            and c.get("rel_resto_db", -99.0) <= p["resto_rel_max_db"]:
        contratiempo = c.get("slot") is not None and int(c["slot"]) % 4 != 0
        if not contratiempo or c["resto_subida_db"] >= p["contratiempo_db"]:
            return False, "resto"
    return True, None


def tono_de_muerta(q, muertas):
    """The pitch a dead note is fingered with: that of the nearest note that isn't dead (the one before on a tie),
    so it falls where the hand already is. q: the quantized line [[s0, s1, p], ...] (changed in place)."""
    vivas = [k for k, n in enumerate(q) if n[0] not in muertas]
    if not vivas:
        return
    for k, n in enumerate(q):
        if n[0] not in muertas:
            continue
        j = min(vivas, key=lambda v: (abs(q[v][0] - n[0]), q[v][0] > n[0]))
        n[2] = q[j][2]


def muertas_en_slots(cands, notas, grid, desfase, q):
    """Each candidate's slot in the quantized line and whether its note kept that slot (vivo)."""
    en_q = {n[0]: n[2] for n in q}
    t_notas = np.array([n[0] for n in notas]) if notas else np.zeros(0)
    for c in cands:
        s = int(round(posicion_en_grid(grid, c["t"] + desfase) * 4))
        propia = len(t_notas) and np.min(np.abs(t_notas - c["t"])) < 1e-3
        c["slot"] = s
        c["vivo"] = bool(propia and s in en_q and en_q[s] == c["p"])
    return cands


def poner_muertas(tab, muertas):
    """Marks the notes on the slots in muertas as dead (TECNICAS: {"mute": 1}); a hammer-on or pull-off from a dead
    note is dropped. Returns how many were marked."""
    orden = sorted(tab, key=lambda n: n[0])
    n = 0
    for k, nota in enumerate(orden):
        if nota[0] not in muertas:
            continue
        TECNICAS[nota[0]] = {"mute": 1}
        n += 1
        if k + 1 < len(orden):
            sig = TECNICAS.get(orden[k + 1][0])
            if sig and sig.get("hopo"):
                TECNICAS.pop(orden[k + 1][0])
    return n


def guardar_muertas(ruta):
    """muertas.json: the song's dead-note candidates with their measures and slots (a few KB), so that banco.py mutes
    can try other thresholds and --regenerate --mutes can mark or unmark them without the audio."""
    import json
    try:
        Path(ruta).write_text(json.dumps({"version": VERSION, "modo": MUERTAS_MODO, "params": MUERTAS_PARAMS,
                                          "candidatas": MUERTAS_CANDIDATAS}, default=_a_json, ensure_ascii=False),
                              encoding="utf-8")
    except Exception as ex:
        DIAG.setdefault("avisos", []).append(f"muertas.json: {ex}"[:200])


def fines_de_notas(notas, contorno, grid, desfase, q):
    """B14: for each quantized note (its slot in q), where the bass stem's loudness falls DUR_NIVELES["n"] dB under
    the note's own peak and DUR_NIVELES["a"] dB under the song's loud bass (99th percentile), before the note's
    transcribed end (the next attack or the 30 dB cut of transcribir). Positions in slots (floats, like the
    quantizer: the grid plus its offset), so that durations = on, --regenerate and banco.py durations can cut the
    notes without the audio. A level that is never reached is left out (the note rings to its end)."""
    if contorno is None or not len(notas) or not len(q):
        return []
    rms = np.asarray(contorno.get("rms"), dtype=float)
    if not len(rms):
        return []
    fps = CONTORNO_FPS
    alto = float(np.percentile(rms, 99))
    en_q = {int(s0): int(p) for s0, _, p in q}
    out = []
    for t0, t1, p in notas:
        s0 = int(round(posicion_en_grid(grid, t0 + desfase) * 4))
        if en_q.get(s0) != int(p):
            continue                       # this note lost its slot to another one
        i0, i1 = int(round(t0 * fps)), min(len(rms), int(round(t1 * fps)))
        if i1 - i0 < 2:
            continue
        kp = i0 + int(np.argmax(rms[i0:min(i1, i0 + 15)]))          # the peak within 150 ms of the attack
        pico = float(rms[kp])
        tramo = rms[kp:i1]
        c = {"slot": s0, "fin": round(posicion_en_grid(grid, t1 + desfase) * 4, 3)}
        for clave, umbrales, ref in (("n", DUR_NIVELES["n"], pico), ("a", DUR_NIVELES["a"], alto)):
            for db in umbrales:
                bajo = np.flatnonzero(tramo < ref - db)
                if len(bajo):
                    c[f"{clave}{db}"] = round(posicion_en_grid(grid, (kp + int(bajo[0])) / fps + desfase) * 4, 3)
        out.append(c)
    return out


def guardar_duraciones(ruta):
    """duraciones.json: where each note's loudness falls (a few KB), for durations = on, --regenerate --durations and
    banco.py durations without the audio."""
    import json
    try:
        Path(ruta).write_text(json.dumps({"version": VERSION, "modo": DURACIONES_MODO, "params": DUR_PARAMS,
                                          "notas": DURACIONES_CANDIDATAS}, default=_a_json, ensure_ascii=False),
                              encoding="utf-8")
    except Exception as ex:
        DIAG.setdefault("avisos", []).append(f"duraciones.json: {ex}"[:200])


def cargar_duraciones(candidatas):
    """Fills DURACIONES (slot -> ends) from duraciones.json's notes."""
    DURACIONES.clear()
    DURACIONES.update({int(c["slot"]): c for c in candidatas or [] if c.get("slot") is not None})


def fin_escrito(s0, s1, params=None):
    """B14: the end slot of note s0 in the main arrangement. With durations = on, where its loudness falls (DUR_PARAMS:
    corte_db under its peak or silencio_db under the song's loud bass, the first), never later than s1 nor before
    s0 + 1; otherwise s1."""
    if DURACIONES_MODO != "on":
        return s1
    c = DURACIONES.get(int(s0))
    if not c:
        return s1
    p = params or DUR_PARAMS
    cortes = [c[k] for k in (f"n{p.get('corte_db')}", f"a{p.get('silencio_db')}") if c.get(k) is not None]
    if not cortes:
        return s1
    return int(min(s1, max(s0 + 1, int(round(min(cortes))))))


def sustain_minimo_slots():
    """Slots a note must last to get a sustain: a beat up to 0.9.1; with durations = on, DUR_PARAMS["min_tiempos"]."""
    return 4 * float(DUR_PARAMS.get("min_tiempos", 1.0)) if DURACIONES_MODO == "on" else 4


def es_nota_muerta(s0):
    return bool((TECNICAS.get(s0) or {}).get("mute"))


def enlaces_y_tecnicas(notas, tec, grid, desfase, q):
    """Carries the techniques of the transcribed notes to the slots of the quantized line q and fills ENLACES
    (the slots whose note has to be on the same string as the one before). A technique whose partner note was
    lost in the quantization (two notes on one slot) is dropped. Returns {slot: technique}."""
    ENLACES.clear(); TRASTEADAS.clear()
    if not tec:
        return {}
    slot = [int(round(posicion_en_grid(grid, t0 + desfase) * 4)) for t0, _, _ in notas]
    en_q = {s0: (k, p) for k, (s0, _, p) in enumerate(q)}
    vivo = lambda i: slot[i] in en_q and en_q[slot[i]][1] == notas[i][2]
    seguidas = lambda i, j: vivo(i) and vivo(j) and en_q[slot[j]][0] == en_q[slot[i]][0] + 1
    out = {}
    for i, t in enumerate(tec):
        if not t or not vivo(i):
            continue
        if "legato" in t:
            if seguidas(t["desde"], i):
                out[slot[i]] = {"legato": t["legato"], "desde": slot[t["desde"]]}
                ENLACES.add(slot[i])
        elif "slide" in t:
            j = t.get("enlace")
            if j is not None and seguidas(i, j):
                out[slot[i]] = {"slide": t["slide"], "enlace": slot[j]}
                ENLACES.add(slot[j]); TRASTEADAS.update((slot[i], slot[j]))
            elif j is None:
                out[slot[i]] = {"slide": t["slide"], "enlace": None}
                TRASTEADAS.add(slot[i])
        elif "bend" in t or "vibrato" in t or "unpitched" in t:
            out[slot[i]] = dict(t)
            TRASTEADAS.add(slot[i])
    return out


def asignar_tecnicas(tab, propuestas):
    """Checks each proposed technique against the fingering (same string, frets that can do it) and fills
    TECNICAS: {slot: Rocksmith note attributes}. Returns how many of each kind were written and dropped."""
    TECNICAS.clear()
    cuenta = {"slide": 0, "legato": 0, "bend": 0, "vibrato": 0, "unpitched": 0, "descartadas": 0}
    if not propuestas:
        return cuenta
    pos = {n[0]: k for k, n in enumerate(tab)}
    for s0, t in sorted(propuestas.items()):
        k = pos.get(s0)
        if k is None:
            cuenta["descartadas"] += 1; continue
        _, s1, _, cuerda, traste = tab[k]
        attrs = None
        if "legato" in t:
            j = pos.get(t["desde"])
            if j is not None and j == k - 1 and tab[j][3] == cuerda and tab[j][1] == s0 and tab[j][4] != traste:
                sube = traste > tab[j][4]
                if sube == (t["legato"] == "h") and abs(traste - tab[j][4]) <= 7:
                    attrs = {"hammerOn": 1, "hopo": 1} if sube else {"pullOff": 1, "hopo": 1}
                    tipo = "legato"
        elif "slide" in t:
            destino = traste + t["slide"]
            if traste >= 1 and 1 <= destino <= TRASTE_MAX:
                j = pos.get(t["enlace"]) if t.get("enlace") is not None else None
                if t.get("enlace") is None:
                    attrs, tipo = {"slideTo": destino}, "slide"
                elif j == k + 1 and tab[j][3] == cuerda and tab[j][4] == destino and s1 == tab[j][0]:
                    attrs, tipo = {"slideTo": destino, "linkNext": 1}, "slide"
        elif "bend" in t:
            if traste >= 1 and any(s > 0 for _, s in t["bend"]):
                attrs, tipo = {"bend": max(s for _, s in t["bend"]), "bendValues": t["bend"], "dur": t["dur"]}, "bend"
        elif "vibrato" in t:
            if traste >= 1:
                attrs, tipo = {"vibrato": 80}, "vibrato"
        elif "unpitched" in t:
            destino = traste + t["unpitched"]
            if traste >= 1 and 1 <= destino <= TRASTE_MAX:
                attrs, tipo = {"slideUnpitchTo": destino}, "unpitched"
        if attrs is None:
            cuenta["descartadas"] += 1
        else:
            TECNICAS[s0] = attrs
            cuenta[tipo] += 1
    return cuenta


def tab_desde_notas(notas, grid, pitches_pyin, contorno=None, resto=None):
    """From the transcribed notes to the fingered tab: techniques (when on), quantization, tuning, fingering and
    the techniques checked against the fingering; the dead notes (B3) are measured always (MUERTAS_CANDIDATAS) and
    marked with mutes = on. resto: ataques_graves of the rest of the mix. Shared by procesar and the bench
    (banco.py techniques and mutes).
    Returns (notes, q, offset, doubtful share, tuning name, strings, tab, octave-moved notes, lowest note)."""
    tec = None
    if TECNICAS_MODO != "off" and contorno is not None:
        notas, tec = detectar_tecnicas(notas, contorno, TECNICAS_MODO)
    q, desfase, ambiguas = cuantizar(notas, grid)
    propuestas = enlaces_y_tecnicas(notas, tec, grid, desfase, q)
    n_enlaces = len(ENLACES)
    MUERTAS_CANDIDATAS.clear()
    try:
        MUERTAS_CANDIDATAS.extend(muertas_en_slots(rasgos_muertas(notas, contorno, resto), notas, grid, desfase, q))
    except Exception as ex:
        DIAG.setdefault("avisos", []).append(f"notas muertas: {type(ex).__name__}: {ex}"[:200])
    DURACIONES_CANDIDATAS.clear()
    try:
        DURACIONES_CANDIDATAS.extend(fines_de_notas(notas, contorno, grid, desfase, q))
    except Exception as ex:
        DIAG.setdefault("avisos", []).append(f"duraciones: {type(ex).__name__}: {ex}"[:200])
    cargar_duraciones(DURACIONES_CANDIDATAS)
    muertas = set()
    for c in MUERTAS_CANDIDATAS:
        ok, motivo = es_muerta(c)
        c["elegida"], c["motivo"] = ok, motivo
        if ok:
            muertas.add(c["slot"])
    if MUERTAS_MODO == "on" and muertas:
        tono_de_muerta(q, muertas)               # fingered where the hand is
        for s in muertas:
            propuestas.pop(s, None)
    try:
        # the linked notes (ENLACES) stay on the string of the note before: the fingering pays for leaving it
        afin_nombre, cuerdas, tab, movidas, nota_grave = elegir_afinacion(q, pitches_pyin)
    finally:
        ENLACES.clear(); TRASTEADAS.clear()
    cuenta = asignar_tecnicas(tab, propuestas)
    n_muertas = poner_muertas(tab, muertas) if MUERTAS_MODO == "on" else 0
    motivos = {}
    for c in MUERTAS_CANDIDATAS:
        motivos[c["motivo"] or "elegida"] = motivos.get(c["motivo"] or "elegida", 0) + 1
    DIAG["muertas"] = {"modo": MUERTAS_MODO, "candidatas": len(MUERTAS_CANDIDATAS), "por_motivo": motivos,
                       "con_resto": resto is not None, "en_la_tablatura": n_muertas}
    if TECNICAS_MODO != "off":
        detectadas = {}
        for t in tec or []:
            for k in ("slide", "legato", "bend", "vibrato", "unpitched"):
                if t and k in t:
                    detectadas[k] = detectadas.get(k, 0) + 1
        DIAG["tecnicas"] = {"modo": TECNICAS_MODO, "detectadas": detectadas, "tras_cuantizar": len(propuestas),
                            "enlaces": n_enlaces, "escritas": cuenta,
                            **(DIAG.pop("tecnicas_deteccion", None) or {})}
    return notas, q, desfase, ambiguas, afin_nombre, cuerdas, tab, movidas, nota_grave


# ---------------- 4. cuantización + digitación ----------------
def posicion_en_grid(grid, t):
    """Position of instant t in beats of the grid (beat index + fraction)."""
    i = int(np.clip(np.searchsorted(grid, t) - 1, 0, len(grid) - 2))
    return i + (t - grid[i]) / (grid[i + 1] - grid[i])


def cuantizar(notas, grid):
    def pos(t):
        return posicion_en_grid(grid, t)
    # Desfase entre los ataques detectados y la rejilla. Medir solo el encaje en semicorcheas es ambiguo:
    # d y d - 1 semicorchea encajan igual de bien, y elegir mal corre TODA la tablatura una casilla
    # (las notas del tiempo y del "y" acaban en la "e" y la "a"). Para desempatar se suma, con menos peso,
    # el encaje en corcheas y en negras: el bajo cae casi siempre en ellas.
    semicorchea = float(np.median(np.diff(grid))) / 4
    inicios = np.array([t0 for t0, _, _ in notas])

    def encaje(d, pesos=(1.0, 0.5, 0.25)):
        ph = np.array([pos(t) for t in inicios + d])
        return sum(w * np.mean(np.cos(2 * np.pi * k * ph)) for w, k in zip(pesos, (4, 2, 1)))

    # margen físico: los ataques detectados van de algo tarde (-40 ms) a bastante pronto (+120 ms);
    # la ventana nunca es más corta que una semicorchea para poder probar todas las fases
    candidatos = np.arange(-0.040, max(0.120, -0.040 + semicorchea), 0.002)
    desfase = float(max(candidatos, key=encaje))
    solo_semicorchea = float(max(np.arange(0, semicorchea, 0.002), key=lambda d: encaje(d, (1.0, 0, 0))))
    q = {}
    choques, choques_otra_nota = 0, 0
    reales = {}
    for t0, t1, p in notas:
        x = pos(t0 + desfase) * 4
        s0 = int(round(x)); s1 = max(s0 + 1, int(round(pos(t1 + desfase) * 4)))
        if s0 in q:
            choques += 1; choques_otra_nota += int(q[s0][2] != p)
        if s0 not in q or (s1 - s0) > (q[s0][1] - q[s0][0]):
            q[s0] = [s0, s1, p]; reales[s0] = x
    MICRO.clear()
    MICRO.update(microtiempos(reales))
    antes_del_grid = sum(1 for v in q.values() if v[0] < 0)
    q = sorted(v for v in q.values() if v[0] >= 0)    # seguridad: nada antes del grid
    for i in range(len(q) - 1):
        q[i][1] = min(q[i][1], q[i + 1][0])
    q = [x for x in q if x[1] > x[0]]
    err = np.array([pos(t0 + desfase) * 4 - round(pos(t0 + desfase) * 4) for t0, _, _ in notas])
    ambiguas = float(np.mean(np.abs(err) > 0.35))
    semis = np.array([round(pos(t0 + desfase) * 4) % 4 for t0, _, _ in notas])
    DIAG["cuantizacion"] = {
        "desfase_ms": round(desfase * 1000), "semicorchea_ms": round(semicorchea * 1000),
        "desfase_version_anterior_ms": round(solo_semicorchea * 1000),
        "corrida_una_casilla_respecto_a_antes": abs(round((solo_semicorchea - desfase) / semicorchea)) >= 1,
        "alineacion": round(float(abs(np.mean(np.exp(2j * np.pi * err)))), 3),
        # para estudiar swing y tresillos: fase de cada ataque dentro de su tiempo (48 casillas: caben
        # semicorcheas y tresillos) y lo bien que encajan en 2, 3, 4 y 6 partes por tiempo (1 = perfecto)
        "fase_en_el_tiempo_48": np.bincount((np.array([pos(t0 + desfase) % 1 for t0, _, _ in notas]) * 48)
                                            .astype(int) % 48, minlength=48).tolist(),
        "encaje_por_division": {str(k): round(float(abs(np.mean(np.exp(2j * np.pi * k * np.array(
            [pos(t0 + desfase) for t0, _, _ in notas]))))), 3) for k in (2, 3, 4, 6)},
        "error_medio_semicorcheas": round(float(np.mean(np.abs(err))), 3), "ambiguas_pct": round(100 * ambiguas, 1),
        "choques_misma_casilla": choques, "choques_con_otra_nota": choques_otra_nota, "antes_del_grid": antes_del_grid,
        "notas_resultantes": len(q),
        "suave": CUANTIZACION == "soft",
        "ternario_pct": round(100 * float(np.mean([m[1] == 3 for m in MICRO.values()])), 1) if MICRO else 0.0,
        "posicion_en_el_tiempo_pct": {k: round(100 * float(np.mean(semis == i)), 1)
                                      for i, k in enumerate(["en_el_tiempo", "e", "y", "a"])},
    }
    return q, desfase, ambiguas


def microtiempos(reales):
    """B7. reales: {slot: where the note really falls, in slots}. For each note, whether its section is binary
    (sixteenths) or ternary (triplets, shuffle), decided from the bass notes around it, and the position it is
    written at in Rocksmith with soft quantization. Returns {slot: (position in slots, 4 or 3)}."""
    if not reales:
        return {}
    s = np.array(sorted(reales)); x = np.array([reales[k] for k in s])
    # common lag of the detected onsets: the notes on the beat land a little after it (the shift that best fits
    # the sixteenth grid is not the one of a shuffle), so phases are measured from where those notes really are
    f0 = (x / 4 + 0.5) % 1 - 0.5
    en_el_tiempo = np.abs(f0) < 0.12
    retraso = float(np.median(f0[en_el_tiempo])) if en_el_tiempo.sum() >= 4 else 0.0
    x = x - 4 * retraso
    f = (x / 4) % 1
    d4 = np.abs(f * 4 - np.round(f * 4)) / 4             # distance (in beats) to the sixteenth grid
    d3 = np.abs(f * 3 - np.round(f * 3)) / 3             # ... and to the triplet grid
    fuera = np.minimum(f, 1 - f) > 0.12                   # off the beat: only these say binary or ternary
    beat = x / 4
    out = {}
    for i, k in enumerate(s):
        cerca = fuera & (np.abs(beat - beat[i]) <= TERNARIO_VENTANA)
        ternario = cerca.sum() >= TERNARIO_MIN_NOTAS and np.mean(d3[cerca] < d4[cerca]) >= TERNARIO_RAZON
        div = 3 if ternario else 4
        b = np.floor(x[i] / 4)
        objetivo = (b + np.round(f[i] * div) / div) * 4    # nearest grid position, in slots
        pos = objetivo + SUAVE_CONSERVA * (x[i] - objetivo)
        out[int(k)] = (float(np.clip(pos, k - 0.49, k + 0.49)), div)
    return out


def slot_escrito(s0):
    """Where note s0 is written in Rocksmith: its grid slot (hard) or its soft position (B7)."""
    if CUANTIZACION != "soft" or s0 not in MICRO:
        return s0
    return MICRO[s0][0]


def _nombre_nota(midi):
    nombres = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
    return f"{nombres[int(midi) % 12]}{int(midi) // 12 - 1}"


ALTURAS_MOVIDAS = {}       # {slot: real pitch} of the notes the last tab moved an octave to fit its tuning (kept in analisis.json)


def alturas_movidas(q, qa):
    """{str(slot): real pitch} of the notes of q that ajustar_a_rango moved an octave in qa: if the tuning is changed by
    hand later, they go back to where they really are."""
    return {str(int(a[0])): int(a[2]) for a, b in zip(q, qa) if int(a[2]) != int(b[2])}


def ajustar_a_rango(q, cuerdas):
    """Sube/baja de octava las notas que no caben en el mástil con esta afinación (cuerdas de grave a aguda)."""
    out, movidas = [], 0
    for s0, s1, p in q:
        p2 = p
        while p2 < cuerdas[0]: p2 += 12
        while p2 > cuerdas[-1] + TRASTE_MAX: p2 -= 12
        movidas += p2 != p
        out.append([s0, s1, p2])
    return out, movidas


def elegir_afinacion(q, pitches_pyin):
    """Afinación de 4 cuerdas: E estándar salvo que haya notas graves que lo impidan de forma repetida.
    Si las hay, la nota más grave repetida fija la cuerda grave; entre 'drop' y estándar decide la digitación.
    BEAD (B standard) is the choice when the lowest note is B0 (or lower), and with five_string = yes it is the
    only candidate whenever the song goes below E1 (a 5-string bass plays it without retuning)."""
    # la evidencia de notas graves sale SOLO de pYIN (el respaldo CQT puede equivocarse de octava)
    pitches = np.array(pitches_pyin if len(pitches_pyin) else [p for _, _, p in q])
    umbral = max(4, int(0.01 * len(pitches)))
    cuenta = {p: int((pitches == p).sum()) for p in np.unique(pitches)}
    graves = [p for p in sorted(cuenta) if cuenta[p] >= umbral]
    L = graves[0] if graves else int(pitches.min())
    bead = [a for a in AFINACIONES if a[0] == BEAD]
    if L >= 28:
        candidatas = [a for a in AFINACIONES if a[0] == "E estándar"]
    elif CINCO_CUERDAS:
        candidatas = bead
    else:
        # BEAD only when nothing else reaches the lowest note (0.8.1: back to the 0.6 rule; in the bench, letting
        # BEAD compete whenever the song went below E1 chose it over the official Drop C# and Eb charts)
        candidatas = [a for a in AFINACIONES if a[1][0] == L] or [a for a in AFINACIONES if a[1][0] == 23]
        # pYIN hardly ever reads the lowest notes (C#1 is 35 Hz: under two periods in its window), so when the
        # final notes (CREPE, CQT) have plenty below L, the tunings that reach them compete too, and the notes
        # moved an octave decide. 0.8.4: Stone went to Eb with 333 of its 721 notes moved (official Drop C#)
        finales = np.array([p for _, _, p in q])
        umbral_q = max(umbral, int(0.03 * len(finales)))
        bajo_q = [p for p in range(23, L) if int((finales == p).sum()) >= umbral_q]
        if bajo_q:
            candidatas += [a for a in AFINACIONES if bajo_q[0] <= a[1][0] < L and a[0] != BEAD
                           and a not in candidatas]
    mejor, evaluadas = None, []
    for nombre, cuerdas, prior in candidatas:
        qa, movidas = ajustar_a_rango(q, cuerdas)
        tab, coste = digitar(qa, list(reversed(cuerdas)))
        # notes moved an octave to fit count against the tuning: BEAD reaches 5 semitones less at the top
        puntos = coste / max(1, len(qa)) + prior + 2.0 * movidas / max(1, len(qa))
        evaluadas.append({"afinacion": nombre, "puntos": round(puntos, 3), "notas_movidas_de_octava": movidas})
        if mejor is None or puntos < mejor[0]:
            mejor = (puntos, nombre, cuerdas, tab, movidas)
    _, nombre, cuerdas, tab, movidas = mejor
    if DIGITACION == "hand":       # B6: the tuning is chosen with the classic cost (calibrated), then refingered
        qa, _ = ajustar_a_rango(q, cuerdas)
        tab, _ = digitar(qa, list(reversed(cuerdas)), "hand")
    ALTURAS_MOVIDAS.clear(); ALTURAS_MOVIDAS.update(alturas_movidas(q, ajustar_a_rango(q, cuerdas)[0]))
    graves_vistas = {_nombre_nota(p): cuenta[p] for p in sorted(cuenta)[:5]}
    trastes = [t[4] for t in tab]
    finales = np.array([p for _, _, p in q])
    DIAG["afinacion"] = {"elegida": nombre, "nota_grave_repetida": _nombre_nota(L), "umbral_repeticiones": umbral,
                         "notas_mas_graves_finales": {_nombre_nota(p): int((finales == p).sum())
                                                      for p in sorted(set(finales.tolist()))[:5]},
                         "notas_mas_graves_pyin": graves_vistas, "candidatas": evaluadas,
                         "traste_max": int(max(trastes)), "traste_medio": round(float(np.mean(trastes)), 1),
                         "cuerdas_uso": {str(c): int(sum(1 for t in tab if t[3] == c)) for c in (1, 2, 3, 4)},
                         "cuerdas_al_aire_pct": round(100 * float(np.mean(np.array(trastes) == 0)), 1),
                         "digitacion": DIGITACION}
    return nombre, cuerdas, tab, movidas, L


def _estados_mano(f):
    """Hand positions (index-finger fret) a note on fret f can be played from, with their cost."""
    if f == 0:
        return [(h, (MANO_AIRE if h <= MANO_AIRE_BAJA else MANO_AIRE_ALTA) + MANO_ALTURA * h)
                for h in range(1, MANO_MAX + 1)]
    est = [(h, MANO_ALTURA * h) for h in range(max(1, f - MANO_ANCHO + 1), min(f, MANO_MAX) + 1)]
    if f - MANO_ANCHO >= 1:
        est.append((f - MANO_ANCHO, MANO_ESTIRAR + MANO_ALTURA * (f - MANO_ANCHO)))
    return est


def _cambio_mano(h0, h1):
    d = np.abs(np.asarray(h1)[None, :] - np.asarray(h0)[:, None])
    return np.where(d == 0, 0.0, MANO_CAMBIO + MANO_CAMBIO_TRASTE * d)


def digitar_mano(q, afinacion):
    """B6: Viterbi over (string, fret, hand position). Moving the hand costs, so do stretching beyond four frets
    and high positions; open strings are free low down. afinacion: strings from high to low (Guitar Pro string
    1 = highest). Returns (tab, cost, hand position per note)."""
    capas = []
    prev = None
    for s0, _, p in q:
        st = [(si + 1, p - o, h, c) for si, o in enumerate(afinacion) if 0 <= p - o <= TRASTE_MAX
              for h, c in _estados_mano(p - o)]
        if not st:                                     # can't happen after ajustar_a_rango; keep the old path
            return None
        S = np.array([x[0] for x in st]); H = np.array([x[2] for x in st]); C = np.array([x[3] for x in st])
        if s0 in TRASTEADAS:                           # B2: a slide or a bend can't be on an open string
            C = C + LIGADO_CUERDA * (np.array([x[1] for x in st]) == 0)
        if prev is None:
            total, atras = C.copy(), np.full(len(st), -1)
        else:
            pS, pH, pT = prev
            m = pT[:, None] + _cambio_mano(pH, H) + MANO_CUERDA * np.abs(S[None, :] - pS[:, None])
            if s0 in ENLACES:                          # B2: a slide or legato can't change string
                m = m + LIGADO_CUERDA * (S[None, :] != pS[:, None])
            atras = np.argmin(m, axis=0)
            total = m[atras, np.arange(len(st))] + C
        capas.append((st, atras))
        prev = (S, H, total)
    j = int(np.argmin(prev[2])); coste = float(prev[2][j])
    camino = []
    for st, atras in reversed(capas):
        camino.append(st[j]); j = int(atras[j])
    camino.reverse()
    tab = [[q[i][0], q[i][1], q[i][2], camino[i][0], camino[i][1]] for i in range(len(q))]
    return tab, coste, [c[2] for c in camino]


def posiciones_mano(trastes):
    """Hand position (index-finger fret) for each note of an already fingered line, with the costs of
    digitar_mano: the Rocksmith anchors come from here, so they match the fingering."""
    prev, capas = None, []
    for f in trastes:
        st = _estados_mano(int(f))
        H = np.array([h for h, _ in st]); C = np.array([c for _, c in st])
        if prev is None:
            total, atras = C.copy(), np.full(len(st), -1)
        else:
            pH, pT = prev
            m = pT[:, None] + _cambio_mano(pH, H)
            atras = np.argmin(m, axis=0)
            total = m[atras, np.arange(len(st))] + C
        capas.append((H, atras)); prev = (H, total)
    if not capas:
        return []
    j = int(np.argmin(prev[1])); hs = []
    for H, atras in reversed(capas):
        hs.append(int(H[j])); j = int(atras[j])
    return hs[::-1]


def digitar(q, afinacion, modo=None):
    """afinacion: cuerdas de aguda a grave (cuerda 1 = la más aguda, convención Guitar Pro). Devuelve (tab, coste).
    modo: classic (default here, the tuning is chosen with it) or hand (B6, digitar_mano)."""
    if (modo or "classic") == "hand":
        r = digitar_mano(q, afinacion)
        if r is not None:
            return r[0], r[1]
    capas, prev = [], None
    for s0, _, p in q:
        ligada = s0 in ENLACES
        aire = LIGADO_CUERDA if s0 in TRASTEADAS else 0.0
        capa = []
        for s, o in enumerate(afinacion):
            f = p - o
            if not 0 <= f <= TRASTE_MAX: continue
            if prev is None:
                capa.append([f * 0.3 + (aire if f == 0 else 0), f, s + 1, -1]); continue
            bc, bi = 1e9, -1
            for j, (pc, pf, ps, _) in enumerate(prev):
                c = pc + abs(f - pf) + (0.5 if s + 1 != ps else 0) + f * 0.05 \
                    + (LIGADO_CUERDA if ligada and s + 1 != ps else 0) + (aire if f == 0 else 0)
                if c < bc: bc, bi = c, j
            capa.append([bc, f, s + 1, bi])
        capas.append(capa); prev = capa
    j = int(np.argmin([x[0] for x in capas[-1]])); coste = capas[-1][j][0]
    camino = []
    for capa in reversed(capas):
        _, f, s, bp = capa[j]; camino.append((s, f)); j = max(bp, 0)
    camino.reverse()
    return [[q[i][0], q[i][1], q[i][2], camino[i][0], camino[i][1]] for i in range(len(q))], coste


# ---------------- 5. salidas ----------------
def escribir_svl(ruta, beats, etiquetas):
    with open(ruta, "w", encoding="utf-8") as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE sonic-visualiser>\n<sv>\n  <data>\n')
        f.write(f'    <model id="1" name="Beats" sampleRate="44100" start="0" end="{int(beats[-1]*44100)}" '
                'type="sparse" dimensions="1" resolution="1" notifyOnAdd="true" dataset="0" />\n')
        f.write('    <dataset id="0" dimensions="1">\n')
        for i, t in enumerate(beats):
            f.write(f'      <point frame="{int(round(t*44100))}" label="{etiquetas[i]}" />\n')
        f.write('    </dataset>\n  </data>\n</sv>\n')


def escribir_gp5(ruta, tab, compases, tempos, artista, titulo, cuerdas):
    """compases: lista de (beat de inicio, nº de tiempos) en coordenadas con el COUNT delante."""
    n_compases = len(compases)
    import guitarpro
    from guitarpro import models as gp
    # GP5 guarda los textos en cp1252: lo que no quepa ('ł', 'ő', japonés...) se cambia por la letra sin tilde
    # o por '?', en vez de hacer fallar toda la canción
    def cp1252(x):
        import unicodedata
        x = INVISIBLES.sub("", x or "")
        return "".join(ch if ch.encode("cp1252", "ignore") else
                       (unicodedata.normalize("NFKD", ch).encode("cp1252", "ignore").decode("cp1252") or "?")
                       for ch in x)
    song = gp.Song(); song.title = cp1252(titulo); song.artist = cp1252(artista); song.tempo = tempos[0]
    pista = song.tracks[0]; pista.name = "Bajo"; pista.channel.instrument = 33
    pista.strings = [gp.GuitarString(i + 1, v) for i, v in enumerate(reversed(cuerdas))]; pista.fretCount = 24
    h0 = song.measureHeaders[0]; h0.timeSignature.numerator = compases[0][1]; h0.timeSignature.denominator.value = 4
    while len(song.measureHeaders) < n_compases:
        h = gp.MeasureHeader(); h.number = len(song.measureHeaders) + 1
        h.timeSignature.numerator = compases[len(song.measureHeaders)][1]; h.timeSignature.denominator.value = 4
        song.addMeasureHeader(h); pista.measures.append(gp.Measure(pista, h))
    por_slot = {n[0] + SPM: n for n in tab}; inicios = sorted(por_slot)
    DUR = {16: (1, False), 12: (2, True), 8: (2, False), 6: (4, True), 4: (4, False),
           3: (8, True), 2: (8, False), 1: (16, False)}
    def mejor(s):
        for k in sorted(DUR, reverse=True):
            if k <= s: return k, DUR[k]
    for m in range(n_compases):
        voz = pista.measures[m].voices[0]; voz.beats = []
        sl, fin, primero = compases[m][0] * 4, (compases[m][0] + compases[m][1]) * 4, True
        while sl < fin:
            beat = gp.Beat(voz)
            if sl in por_slot:
                s0, s1, midi, cuerda, traste = por_slot[sl]
                k, (v, pto) = mejor(min(s1 + SPM, fin) - sl)
                n = gp.Note(beat); n.string = cuerda; n.value = traste
                n.type = gp.NoteType.dead if es_nota_muerta(s0) else gp.NoteType.normal     # B3: an x
                beat.notes.append(n); beat.status = gp.BeatStatus.normal
            else:
                sig = next((s for s in inicios if s > sl), fin)
                k, (v, pto) = mejor(min(sig, fin) - sl); beat.status = gp.BeatStatus.rest
            beat.duration = gp.Duration(value=v, isDotted=pto)
            if primero and m > 0 and tempos[m] != tempos[m - 1]:
                beat.effect.mixTableChange = gp.MixTableChange(tempo=gp.MixTableItem(value=tempos[m], duration=0))
            primero = False; voz.beats.append(beat); sl += k
    guitarpro.write(song, str(ruta))
    comp = guitarpro.parse(str(ruta))
    return sum(1 for mm in comp.tracks[0].measures for vv in mm.voices for bb in vv.beats
               if bb.status == gp.BeatStatus.normal)


# ---------------- 6. proyecto para DLC Builder (sin pasar por EOF) ----------------
TONO_BAJO = {   # tono de bajo limpio (del proyecto de ejemplo de Rocksmith2014.NET, licencia MIT)
    "GearList": {
        "Amp": {"Type": "Amps", "KnobValues": {
            "Bass_Amp_CH350B_15000": -1, "Bass_Amp_CH350B_250": -1, "Bass_Amp_CH350B_2500": 1,
            "Bass_Amp_CH350B_30": 3, "Bass_Amp_CH350B_7500": -1, "Bass_Amp_CH350B_800": 1,
            "Bass_Amp_CH350B_90": 0, "Bass_Amp_CH350B_Bass": 75, "Bass_Amp_CH350B_Gain": 10,
            "Bass_Amp_CH350B_Treble": 46},
            "Key": "Bass_Amp_CH350B", "Skin": "urn:image:dds:gear_bass_amp_ch350b_2", "SkinIndex": 2},
        "Cabinet": {"Type": "Cabinets", "KnobValues": {}, "Key": "Bass_Cab_CH410BC_57_OffAxis",
                    "Skin": "urn:image:dds:gear_bass_cab_ch410bc_2", "SkinIndex": 2},
        "PostPedal1": {"Type": "Pedals", "KnobValues": {
            "Bass_Pedal_MBComp_Compress": 37, "Bass_Pedal_MBComp_Filter": 240, "Bass_Pedal_MBComp_Rate": 30},
            "Key": "Bass_Pedal_MBComp", "Category": "30781"},
    },
    "ToneDescriptors": ["$[35715]BASS"],
    "NameSeparator": " - ", "IsCustom": True, "Volume": "-21.9", "Key": "bass", "Name": "bass",
}


TONOS_PRESET = {   # tonos de bajo de canciones oficiales (de la base de tonos de DLC Builder)
    "limpio": {"de": "tono limpio de DLC Builder", **{k: TONO_BAJO[k] for k in ("GearList", "ToneDescriptors", "Volume")}},
    "limpio_pua": {"de": "Ramones - Blitzkrieg Bop", "GearList": {"Amp": {"Type": "Amps", "KnobValues": {"Bass_Amp_HT300B_LoShift": 0, "Bass_Amp_HT300B_Mid": 100, "Bass_Amp_HT300B_MidFreq": 3, "Bass_Amp_HT300B_HiShift": 0, "Bass_Amp_HT300B_Bass": 74, "Bass_Amp_HT300B_Gain": 32, "Bass_Amp_HT300B_Treble": 90}, "Key": "Bass_Amp_HT300B"}, "Cabinet": {"Type": "Cabinets", "KnobValues": {}, "Key": "Bass_Cab_AT810BC_57_Edge"}, "PostPedal1": {"Type": "Pedals", "KnobValues": {"Bass_Pedal_MBComp_Filter": 160, "Bass_Pedal_MBComp_Compress": 41, "Bass_Pedal_MBComp_Rate": 100}, "Key": "Bass_Pedal_MBComp", "Category": "Dynamics"}}, "ToneDescriptors": ["$[35715]BASS"], "Volume": "-20.001999"},
    "saturado": {"de": "Bon Jovi - It's My Life", "GearList": {"Amp": {"Type": "Amps", "KnobValues": {"Bass_Amp_EdenWT550_Bass": 3.5, "Bass_Amp_EdenWT550_Mid": 1.5, "Bass_Amp_EdenWT550_LoFreq": 205, "Bass_Amp_EdenWT550_HiFreq": 2.6, "Bass_Amp_EdenWT550_Lo": -6, "Bass_Amp_EdenWT550_Hi": -3, "Bass_Amp_EdenWT550_MidFreq": 960, "Bass_Amp_EdenWT550_Treble": 8, "Bass_Amp_EdenWT550_Enhance": 25, "Bass_Amp_EdenWT550_Gain": 14}, "Key": "Bass_Amp_EdenWT550"}, "Cabinet": {"Type": "Cabinets", "KnobValues": {}, "Key": "Bass_Cab_EdenD610XST_Condenser_Edge"}, "PrePedal1": {"Type": "Pedals", "KnobValues": {"Bass_Pedal_BassOverdrive_Blend": 55, "Bass_Pedal_BassOverdrive_Gain": 54, "Bass_Pedal_BassOverdrive_Tone": 46, "Bass_Pedal_BassOverdrive_Filter": 74}, "Key": "Bass_Pedal_BassOverdrive", "Category": "30780"}, "PostPedal1": {"Type": "Pedals", "KnobValues": {"Bass_Pedal_MBComp_Filter": 390, "Bass_Pedal_MBComp_Compress": 48, "Bass_Pedal_MBComp_Rate": 80}, "Key": "Bass_Pedal_MBComp"}}, "ToneDescriptors": ["$[35715]BASS", "$[35716]OVERDRIVE"], "Volume": "-16.000"},
    "distorsion": {"de": "Motörhead - Ace of Spades", "GearList": {"Rack1": {"Type": "Racks", "KnobValues": {"Rack_StudioEQ_BassFreq": 160, "Rack_StudioEQ_HiMidFreq": 3.6, "Rack_StudioEQ_TrebleFreq": 14.2, "Rack_StudioEQ_LoMidFreq": 140, "Rack_StudioEQ_Treble": -4.5, "Rack_StudioEQ_LoMidQ": 1, "Rack_StudioEQ_Bass": 1, "Rack_StudioEQ_HiMid": 2.5, "Rack_StudioEQ_LoMid": -4.5, "Rack_StudioEQ_HiMidQ": 0}, "Key": "Rack_StudioEQ", "Category": "30785"}, "Amp": {"Type": "Amps", "KnobValues": {"Bass_Amp_HT100B_Pres": 36, "Bass_Amp_HT100B_Bass": 80, "Bass_Amp_HT100B_Mid": 86, "Bass_Amp_HT100B_Treble": 100, "Bass_Amp_HT100B_Gain": 92}, "Key": "Bass_Amp_HT100B"}, "Cabinet": {"Type": "Cabinets", "KnobValues": {}, "Key": "Bass_Cab_GB415BC_57_Edge"}, "PrePedal1": {"Type": "Pedals", "KnobValues": {"Pedal_EQ5_5700": 4, "Pedal_EQ5_2200": 8, "Pedal_EQ5_63": -3, "Pedal_EQ5_250": -6, "Pedal_EQ5_750": 2}, "Key": "Pedal_EQ5", "Category": "30785"}, "PostPedal1": {"Type": "Pedals", "KnobValues": {"Bass_Pedal_MBComp_Filter": 230, "Bass_Pedal_MBComp_Compress": 62, "Bass_Pedal_MBComp_Rate": 24}, "Key": "Bass_Pedal_MBComp", "Category": "30781"}}, "ToneDescriptors": ["$[35715]BASS", "$[35722]DISTORTION"], "Volume": "-20.000"},
    "fuzz": {"de": "Nirvana - Breed", "GearList": {"Amp": {"Type": "Amps", "KnobValues": {"Bass_Amp_HT300B_LoShift": 0, "Bass_Amp_HT300B_Mid": 98, "Bass_Amp_HT300B_MidFreq": 2, "Bass_Amp_HT300B_HiShift": 1, "Bass_Amp_HT300B_Bass": 91, "Bass_Amp_HT300B_Gain": 8, "Bass_Amp_HT300B_Treble": 72}, "Key": "Bass_Amp_HT300B", "Skin": "urn:image:dds:gear_bass_amp_ht300b_1", "SkinIndex": 1}, "Cabinet": {"Type": "Cabinets", "KnobValues": {}, "Key": "Bass_Cab_AT810BC_Tube_Cone"}, "PrePedal1": {"Type": "Pedals", "KnobValues": {"Bass_Pedal_BassFuzz_Tone": 64, "Bass_Pedal_BassFuzz_Gain": 12, "Bass_Pedal_BassFuzz_Filter": 65}, "Key": "Bass_Pedal_BassFuzz", "Category": "Distortion"}}, "ToneDescriptors": ["$[35715]BASS"], "Volume": "-17.779877"},
}
TONOS_DB_URL = "https://github.com/iminashi/tones/raw/main/official.db"


def _norm(t):
    t = a_ascii(str(t)).lower()
    t = re.sub(r"^the\s+|\s*\(.*?\)|\s*\[.*?\]", "", t)
    return re.sub(r"[^a-z0-9]+", "", t)


def base_tonos():
    """Base de tonos oficiales de Rocksmith (la misma que descarga DLC Builder). Se baja una vez (8 MB)."""
    import urllib.request
    ruta = AQUI / "models" / "tonos_oficiales.db"
    if ruta.exists():
        return ruta
    memo = ruta.with_suffix(".fallo")
    if SIN_INTERNET or (memo.exists() and time.time() - memo.stat().st_mtime < 86400):
        return None
    try:
        ruta.parent.mkdir(exist_ok=True)
        tmp = ruta.with_suffix(".part")
        urllib.request.urlretrieve(TONOS_DB_URL, tmp)
        if tmp.read_bytes()[:15] != b"SQLite format 3":
            raise RuntimeError("no es una base SQLite")
        tmp.replace(ruta)
        return ruta
    except Exception as ex:
        memo.write_text(str(ex)[:300])
        log(T(f"  Aviso: no se pudo bajar la base de tonos oficiales ({ex}); se usa el tono elegido en la configuración",
              f"  Warning: couldn't download the official tone database ({ex}); using the tone set in the configuration"))
        return None


def tono_oficial(artista=None, titulo=None, nombre=None):
    """Busca un tono de bajo oficial: por nombre exacto, o por canción, o por artista.
    Devuelve (definición, descripción) o (None, None)."""
    import json, sqlite3
    db = base_tonos()
    if db is None:
        return None, None
    con = sqlite3.connect(str(db))
    filas = con.execute("SELECT artist, title, name, description, definition FROM tones WHERE basstone = 1").fetchall()
    con.close()
    if nombre:
        cand = [f for f in filas if f[2].lower() == nombre.lower()]
        tipo = T("por nombre", "by name")
    else:
        a = _norm(artista)
        delart = [f for f in filas if _norm(f[0]) == a] if a else []
        cand = [f for f in delart if _norm(f[1]) == _norm(titulo)]
        tipo = T("de la misma canción", "from the same song")
        if not cand:
            cand, tipo = delart, T("del mismo artista", "from the same artist")
    if not cand:
        return None, None
    # el tono principal: el que solo es "Bass" (sin efecto especial), si lo hay
    cand.sort(key=lambda f: (f[3] != "Bass", "_bass" not in f[2].lower(), f[1], f[2]))
    ar, ti, nom, desc, d = cand[0]
    return json.loads(d), T("oficial", "official") + f" {tipo}: {ar} - {ti} ({nom})"


def rasgos_saturacion(bajo_wav=None, y=None):
    """Medidas del stem de bajo para estimar si va saturado. EXPERIMENTAL: el separador se queda con poco
    de los armónicos de la distorsión, así que solo se apuntan en el diagnóstico (para calibrar). G1 las usa sobre
    la mezcla entera (y: la señal ya cargada a 22050 Hz)."""
    import librosa
    sr = 22050
    if y is None:
        y, sr = librosa.load(str(bajo_wav), sr=22050, mono=True)
    S = np.abs(librosa.stft(y, n_fft=4096, hop_length=512)) ** 2
    f = librosa.fft_frequencies(sr=sr, n_fft=4096)
    rdb = 10 * np.log10(S.sum(0) + 1e-12)
    act = rdb > rdb.max() - 25
    if act.sum() < 20:
        return {}
    banda = lambda lo, hi: S[(f >= lo) & (f < hi)][:, act].sum(0) + 1e-12
    lo = banda(40, 300)
    blk = int(0.05 * sr); nb = len(y) // blk
    yb = y[:nb * blk].reshape(nb, blk)
    rb = np.sqrt((yb ** 2).mean(1)); pk = np.abs(yb).max(1)
    m = rb > rb.max() * 0.06
    return {"agudos_vs_graves_db": round(float(np.median(10 * np.log10(banda(800, 5000) / lo))), 1),
            "medios_vs_graves_db": round(float(np.median(10 * np.log10(banda(300, 800) / lo))), 1),
            "cresta_db": round(float(np.median(20 * np.log10(pk[m] / rb[m]))), 2)}


def elegir_tono(artista, titulo, pua, bajo_wav):
    """Tono del bajo en el juego. tono_bajo = auto: si la canción o el artista tiene DLC oficial, su tono;
    si no, limpio (con púa: el de los Ramones, más brillante). También se puede fijar un tipo
    (limpio, limpio_pua, saturado, distorsion, fuzz) o el nombre de un tono oficial (p. ej. MotoAce_bass)."""
    info = {"pedido": TONO_MODO}
    try:
        info["rasgos"] = rasgos_saturacion(bajo_wav)
    except Exception as ex:
        info["rasgos_error"] = str(ex)[:200]
    tono, origen = _resolver_tono(TONO_MODO, artista, titulo, pua)
    info["elegido"] = origen
    DIAG["tono"] = info
    return tono, origen


NOMBRE_PRESET = {"limpio": "clean", "limpio_pua": "clean_pick", "saturado": "overdrive", "distorsion": "distortion",
                 "fuzz": "fuzz"}   # the names used in config.txt since 0.5


def _resolver_tono(modo, artista, titulo, pua):
    """Tone object for the project and where it comes from, for a bass_tone value (auto, a preset or an
    official tone name)."""
    tono, origen = None, None
    modo = (modo or "auto").strip()
    modo = TONO_ALIAS.get(modo.lower(), modo)
    if modo.lower() in TONOS_PRESET:
        p = TONOS_PRESET[modo.lower()]; tono, origen = p, f"{NOMBRE_PRESET.get(modo.lower(), modo.lower())} ({p['de']})"
    elif modo.lower() != "auto":
        tono, origen = tono_oficial(nombre=modo)
        if tono is None:
            log(T(f"  Aviso: no encuentro el tono '{modo}'; uso el automático", f"  Warning: tone '{modo}' not found; using auto"))
    if tono is None:
        tono, origen = tono_oficial(artista, titulo)
    if tono is None:
        clave = "limpio_pua" if pua else "limpio"
        tono, origen = TONOS_PRESET[clave], f"{NOMBRE_PRESET[clave]} ({TONOS_PRESET[clave]['de']})"
    if IDIOMA == "en":
        origen = origen.replace("tono limpio de DLC Builder", "DLC Builder's clean tone")
    gear = {k: v for k, v in tono["GearList"].items() if v}
    return {"GearList": gear, "ToneDescriptors": tono.get("ToneDescriptors") or ["$[35715]BASS"],
            "NameSeparator": " - ", "IsCustom": True, "Volume": str(tono.get("Volume", "-20")),
            "Key": "bass", "Name": "bass"}, origen


def volumen_rocksmith(ruta):
    """Igual que el volumen automático de DLC Builder: -16 - sonoridad integrada (LUFS)."""
    import soundfile as sf, pyloudnorm
    datos, sr = sf.read(str(ruta))
    lufs = pyloudnorm.Meter(sr).integrated_loudness(datos)
    return 0.0 if not np.isfinite(lufs) else round(-16.0 - lufs, 1)


def _normalizar(texto):
    import re, unicodedata
    t = unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower()
    t = re.sub(r"\(.*?\)|\[.*?\]", " ", t)
    t = re.sub(r"\b(feat|ft|remaster(ed)?|version|videoclip|video|live|en directo)\b.*", " ", t)
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def _parecido(a, b):
    import difflib
    a, b = _normalizar(a), _normalizar(b)
    if not a or not b:
        return 0.0
    return 1.0 if (a in b or b in a) else difflib.SequenceMatcher(None, a, b).ratio()


def _http_json(url):
    import json, urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"))


def _http_bytes(url):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def _es_recopilatorio(album):
    """Recopilatorios, directos y similares (se prefieren los discos originales)."""
    import re
    return bool(re.search(r"grandes|greatest|best of|lo mejor|esencial|essential|imprescindible|colecci|collection|recopila|"
                          r"antolog|anthology|hits|exitos|en directo|en vivo|live|directo|sus canciones|"
                          r"edicion especial|deluxe|remaster|karaoke|tribut", _normalizar(album))
                or re.fullmatch(r"(cd|disc|disco|vol|volumen|volume) ?\d*", _normalizar(album)))


def buscar_album(artista, album, anio_etiqueta=None):
    """Si las etiquetas dicen de qué disco es la canción, se busca ESE disco (artista + álbum) y no la
    canción: así la portada es la del disco que tienes, aunque sea un directo o un recopilatorio."""
    import urllib.parse, unicodedata
    q = urllib.parse.quote(f"{artista} {album}")
    diag = DIAG.setdefault("caratula", {})
    diag["busqueda_disco"] = f"{artista} {album}"
    llano = lambda x: unicodedata.normalize("NFKD", x or "").encode("ascii", "ignore").decode().lower().strip()
    try:
        cands = [r for r in _http_json(f"https://itunes.apple.com/search?term={q}&entity=album&limit=25&country=ES").get("results", [])
                 if _parecido(r.get("artistName"), artista) >= 0.8 and _parecido(r.get("collectionName"), album) >= 0.85
                 and r.get("artworkUrl100")]
        diag["itunes_discos"] = [f'{r.get("collectionName")} ({(r.get("releaseDate") or "")[:4]})' for r in cands]
        if cands:
            # el que se llama exactamente igual, y si hay varias ediciones, la del año de las etiquetas
            r = min(cands, key=lambda r: (llano(r.get("collectionName")) != llano(album),
                                          anio_etiqueta is not None and (r.get("releaseDate") or "")[:4] != str(anio_etiqueta),
                                          r.get("releaseDate") or "9999"))
            anio = (r.get("releaseDate") or "")[:4]
            diag["elegida"] = f"iTunes (disco): {r.get('collectionName')} ({anio})"
            return {"fuente": "iTunes", "url": r["artworkUrl100"].replace("100x100bb", "600x600bb"),
                    # el nombre del disco, el de tus etiquetas (la tienda a veces lo censura: "M****a")
                    "album": album, "year": int(anio) if anio.isdigit() else None}
    except Exception as ex:
        diag["itunes_disco_error"] = str(ex)[:200]
    try:
        for r in _http_json(f"https://api.deezer.com/search/album?q={q}&limit=10").get("data", []):
            if _parecido(r["artist"]["name"], artista) >= 0.8 and _parecido(r["title"], album) >= 0.85 and r.get("cover_xl"):
                anio = None
                try:
                    fecha = _http_json(f"https://api.deezer.com/album/{r['id']}").get("release_date", "")
                    anio = int(fecha[:4]) if fecha[:4].isdigit() else None
                except Exception:
                    pass
                diag["elegida"] = f"Deezer (disco): {r.get('title')} ({anio})"
                return {"fuente": "Deezer", "url": r["cover_xl"], "album": album, "year": anio}
    except Exception as ex:
        diag["deezer_disco_error"] = str(ex)[:200]
    return None


def buscar_caratula(artista, titulo):
    """Busca la canción en iTunes y, si no, en Deezer. Exige que coincidan artista y título.
    Devuelve {fuente, url, album, year} o None (sin conexión o sin coincidencia)."""
    import re, urllib.parse
    q = urllib.parse.quote(f"{artista} {titulo}")
    diag = DIAG.setdefault("caratula", {"busqueda": f"{artista} {titulo}"})
    try:
        candidatos = []
        for r in _http_json(f"https://itunes.apple.com/search?term={q}&entity=song&limit=25&country=ES").get("results", []):
            if _parecido(r.get("artistName"), artista) >= 0.8 and _parecido(r.get("trackName"), titulo) >= 0.7 \
                    and r.get("artworkUrl100"):
                candidatos.append(r)
        diag["itunes_coincidencias"] = [
            {"album": r.get("collectionName"), "fecha": (r.get("releaseDate") or "")[:10], "discos": r.get("discCount"),
             "pistas": r.get("trackCount"), "recopilatorio": _es_recopilatorio(r.get("collectionName", ""))}
            for r in candidatos]
        if candidatos:
            # el disco original: primero los que no son recopilatorios/directos, y de ellos el más antiguo
            # desempate: un solo disco y menos pistas = disco original (las cajas y recopilatorios son más largos)
            r = min(candidatos, key=lambda r: (_es_recopilatorio(r.get("collectionName", ""))
                                                or "various" in _normalizar(r.get("collectionArtistName", "")),
                                                bool(re.search(r"\b(ep|single)\b", _normalizar(r.get("collectionName", "")))),
                                                r.get("releaseDate") or "9999",
                                                (r.get("discCount") or 1) > 1,
                                                r.get("trackCount") or 99))
            anio = (r.get("releaseDate") or "")[:4]
            diag["elegida"] = f"iTunes: {r.get('collectionName')} ({anio})"
            return {"fuente": "iTunes", "url": r["artworkUrl100"].replace("100x100bb", "600x600bb"),
                    "album": r.get("collectionName") or "", "year": int(anio) if anio.isdigit() else None}
    except Exception as ex:
        diag["itunes_error"] = str(ex)[:200]
    try:
        for r in _http_json(f"https://api.deezer.com/search?q={q}&limit=10").get("data", []):
            if _parecido(r["artist"]["name"], artista) >= 0.8 and _parecido(r["title"], titulo) >= 0.7 \
                    and r.get("album", {}).get("cover_xl"):
                anio = None
                try:
                    fecha = _http_json(f"https://api.deezer.com/album/{r['album']['id']}").get("release_date", "")
                    anio = int(fecha[:4]) if fecha[:4].isdigit() else None
                except Exception:
                    pass
                diag["elegida"] = f"Deezer: {r['album'].get('title')} ({anio})"
                return {"fuente": "Deezer", "url": r["album"]["cover_xl"], "album": r["album"].get("title") or "",
                        "year": anio}
    except Exception as ex:
        diag["deezer_error"] = str(ex)[:200]
    diag["elegida"] = None
    return None


def crear_portada(ruta_audio, destino, artista, titulo, caratula=None):
    """Portada 512x512 PNG: la de internet si se encontró, si no la incrustada en el audio
    (recortada a cuadrado), y si tampoco hay, una generada. Devuelve (ruta, origen)."""
    from PIL import Image, ImageDraw, ImageFont
    import io
    img, origen = None, T("generada", "generated")
    if caratula:
        try:
            img = Image.open(io.BytesIO(_http_bytes(caratula["url"]))).convert("RGB")
            origen = f"{T('de', 'from')} {caratula['fuente']}"
        except Exception:
            img = None
    try:
        if img is not None:
            raise StopIteration
        import mutagen
        f = mutagen.File(str(ruta_audio))
        datos = None
        if f is not None and f.tags is not None:
            for k in f.tags.keys():
                if k.startswith("APIC"):
                    datos = f.tags[k].data; break
            if datos is None and hasattr(f, "pictures") and f.pictures:
                datos = f.pictures[0].data
            if datos is None and "covr" in f.tags:
                datos = bytes(f.tags["covr"][0])
        if datos:
            img = Image.open(io.BytesIO(datos)).convert("RGB")
            origen = T("incrustada en el mp3", "embedded in the mp3")
    except StopIteration:
        pass
    except Exception:
        img = None
    if img is not None:
        w, h = img.size; lado = min(w, h)
        img = img.crop(((w - lado) // 2, (h - lado) // 2, (w + lado) // 2, (h + lado) // 2)).resize((512, 512))
    else:
        semilla = sum(map(ord, artista + titulo))
        c1 = np.array([40 + semilla % 80, 30 + (semilla // 7) % 60, 70 + (semilla // 13) % 100])
        c2 = c1[::-1] // 2
        t = np.linspace(0, 1, 512)[:, None, None]
        img = Image.fromarray(np.repeat((c1 * (1 - t) + c2 * t).astype(np.uint8), 512, axis=1))
        d = ImageDraw.Draw(img)
        try:
            fuente_g, fuente_p = ImageFont.load_default(size=44), ImageFont.load_default(size=30)
        except TypeError:
            fuente_g = fuente_p = ImageFont.load_default()
        def centrado(texto, y, fuente):
            texto = texto if len(texto) <= 22 else texto[:21] + "…"
            ancho = d.textlength(texto, font=fuente)
            d.text(((512 - ancho) / 2, y), texto, fill=(240, 240, 240), font=fuente)
        centrado(titulo, 200, fuente_g); centrado(artista, 270, fuente_p)
    img.save(destino, "PNG")
    return destino, origen


def inicio_por_energia(ogg, duracion, desde=10.0):
    """Start of the 28 s with the most energy (as DLC Builder does), away from the first 10 s (desde) and the end."""
    import librosa
    y, sr = librosa.load(str(ogg), sr=11025, mono=True)
    rms = librosa.feature.rms(y=y, frame_length=2048, hop_length=1024)[0]
    t = librosa.times_like(rms, sr=sr, hop_length=1024)
    ventana = int(28 * sr / 1024)
    energia = np.convolve(rms, np.ones(ventana), mode="valid")
    validos = (t[:len(energia)] > desde) & (t[:len(energia)] < duracion - 30)
    return float(t[:len(energia)][validos][np.argmax(energia[validos])]) if validos.any() else 0.0


def inicio_preview(estructura, completo, duracion):
    """Where the preview starts with named sections (A12): a little before the first chorus, if the 28 s fit.
    None: no chorus (or too late), so the loudest part is used."""
    for s in (estructura or {}).get("secciones") or []:
        if s["nombre"] == "chorus":
            t = float(completo[s["beat"]]) - PREVIEW_ANTES_S
            return t if 0 <= t <= duracion - 29 else None
    return None


def escribir_preview(ogg, destino, duracion, inicio=None, desde=10.0):
    """Vista previa de 28 s, con fundidos: desde inicio (el primer estribillo, A12) o, si no se da, del tramo
    con más energía (como la de DLC Builder)."""
    if inicio is None:
        inicio = inicio_por_energia(ogg, duracion, desde)
    ffmpeg("-ss", f"{inicio:.2f}", "-t", "28", "-i", str(ogg),
           "-af", "afade=t=in:st=0:d=2.5,afade=t=out:st=25.5:d=2.5", "-c:a", "libvorbis", "-q:a", "5", str(destino))
    return inicio


# ---------------- song structure (roadmap A12) ----------------
def lineas_de_lrc(lrc, desplazamiento=0.0):
    """[(time, text)] of a synced lyric (LRC), sorted, with the lead-in silence added. Lines without text (the
    LRC's instrumental marks) are kept: they end the line before."""
    lineas = []
    for l in (lrc or "").splitlines():
        marcas = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", l)
        texto = INVISIBLES.sub("", re.sub(r"\[[^\]]*\]", "", l)).strip()
        for mm, ss in marcas:
            lineas.append((int(mm) * 60 + float(ss) + desplazamiento, texto))
    return sorted(lineas)


def _palabras(texto):
    import unicodedata
    t = unicodedata.normalize("NFKD", texto.lower()).encode("ascii", "ignore").decode()
    return re.findall(r"[a-z0-9']+", t)


def rasgos_por_compas(audio, completo, compases):
    """Per music bar (compases[1:]): harmony (chroma of each quarter of the bar, 48 values), timbre (13 MFCC) and
    loudness (dB), from the mix (the song's .ogg, with the lead-in silence: the times of completo)."""
    import librosa
    sr, hop = 22050, 512
    y, _ = librosa.load(str(audio), sr=sr, mono=True)
    croma = librosa.feature.chroma_cqt(y=y, sr=sr, hop_length=hop)
    mfcc = librosa.feature.mfcc(y=y, sr=sr, hop_length=hop, n_mfcc=14)[1:]
    rms = librosa.feature.rms(y=y, hop_length=hop)[0]
    fps, n = sr / hop, croma.shape[1]
    H, M, V = [], [], []
    for b, nb in compases[1:]:
        f0 = int(np.clip(completo[b] * fps, 0, n - 1))
        f1 = int(np.clip(completo[min(b + nb, len(completo) - 1)] * fps, f0 + 4, n))
        cuartos = np.array_split(np.arange(f0, f1), 4)
        h = np.concatenate([croma[:, q].mean(axis=1) if len(q) else np.zeros(12) for q in cuartos])
        H.append(h / (np.linalg.norm(h) + 1e-9))
        M.append(mfcc[:, f0:f1].mean(axis=1))
        V.append(20 * np.log10(float(rms[f0:f1].mean()) + 1e-6))
    return np.array(H), np.array(M), np.array(V)


def _afinidad(S):
    """A similarity matrix on 0-1 by its own spread (median of the off-diagonal -> 0, 95th percentile -> 1):
    chroma similarities of a whole song are all high, what matters is which are higher."""
    fuera = S[~np.eye(len(S), dtype=bool)]
    if not len(fuera):
        return np.ones_like(S)
    p50, p95 = np.percentile(fuera, 50), np.percentile(fuera, 95)
    return np.clip((S - p50) / max(p95 - p50, 1e-6), 0, 1)


def _novedad(S, w):
    """Foote novelty: a Gaussian-tapered checkerboard kernel of half width w bars along the diagonal. Value at i =
    change between bar i-1 and bar i. Normalised to 0-1."""
    n = len(S)
    g = np.exp(-0.5 * ((np.arange(-w, w) + 0.5) / (w / 2)) ** 2)
    K = np.outer(g, g) * np.outer(np.sign(np.arange(-w, w) + 0.5), np.sign(np.arange(-w, w) + 0.5))
    P = np.pad(S, w, mode="edge")
    nov = np.array([float((K * P[i:i + 2 * w, i:i + 2 * w]).sum()) for i in range(n)])
    nov = np.maximum(nov, 0)
    return nov / nov.max() if nov.max() > 0 else nov


def estructura_cancion(audio, completo, compases, lineas=None, p=None, rasgos=None):
    """Sections of a song (A12). audio: the mix with the lead-in silence (times of completo); compases: [(beat, n)]
    with the COUNT bar first; lineas: synced lyric lines [(time, text)] in the same times, or None.
      1. Per bar, harmony, timbre and loudness; similarity of every pair of bars, and the same along 4 bars
         (repeated passages show as diagonal stripes).
      2. Boundaries: where the novelty peaks (and where the lyrics change from new lines to lines that come back),
         at least min_compases apart, nudged 1-2 bars to make sections of a multiple of 4 bars.
      3. Sections that sound alike (along their bars) form a group: the same part of the song.
      4. Names from the game's list: with lyrics, sung sections whose lines come back elsewhere are the chorus and
         the rest verses (only one part can be the chorus, the one that comes back most, at least twice; a short
         one right before the choruses, prechorus; one unique after a chorus, bridge);
         unsung ones are intro, outro, solo (long and unique) or riff. Without lyrics only intro, outro and riff:
         precision before coverage.
    Returns {"secciones": [{"compas", "beat", "nombre", "grupo", "compases", "voz", "repetidas"}], "info": {...}}
    or None when the song is too short. p: thresholds that change those of SEC_PARAMS; rasgos: rasgos_por_compas
    already computed (banco.py sections tries several thresholds on the same audio)."""
    p = {**SEC_PARAMS, **(p or {})}
    nb = len(compases) - 1
    if nb < 2 * p["min_compases"]:
        return None
    H, M, V = rasgos if rasgos is not None else rasgos_por_compas(audio, completo, compases)
    Sc = _afinidad(H @ H.T)
    Z = np.column_stack([(M - M.mean(0)) / (M.std(0) + 1e-6), (V - V.mean()) / (V.std() + 1e-6)])
    D = np.sqrt(((Z[:, None, :] - Z[None, :, :]) ** 2).sum(-1))
    Sm = np.exp(-D / (np.median(D[D > 0]) if (D > 0).any() else 1.0))
    L = 4                                   # repeated passages: similarity along 4 bars
    Sp = np.zeros_like(Sc)
    for k in range(L):
        Sp[:nb - k, :nb - k] += Sc[k:, k:]
    Sp /= L
    nov = 0.5 * _novedad(0.5 * Sc + 0.5 * Sm, p["kernel"]) + 0.5 * _novedad(Sp, p["kernel"])
    # times of the bars (beat index -> time), for the lyrics
    t_comp = np.array([completo[b] for b, _ in compases[1:]] + [completo[min(compases[-1][0] + compases[-1][1],
                                                                          len(completo) - 1)]])
    con_texto = [(t, x) for t, x in (lineas or []) if _palabras(x)]
    voz, rep_linea, linea_bar = np.zeros(nb), [], []
    if con_texto:
        # how many times each line comes back (the same words, in another place)
        claves = [" ".join(_palabras(x)) for _, x in con_texto]
        cuenta = {c_: claves.count(c_) for c_ in claves}
        todas = sorted(lineas or [])
        for (t, x), clave in zip(con_texto, claves):
            sig = next((u for u, _ in todas if u > t + 1e-3), t + 8.0)
            fin = min(sig, t + max(2.5, 0.45 * len(_palabras(x))) + 0.5)
            for i in range(nb):
                solape = min(fin, t_comp[i + 1]) - max(t, t_comp[i])
                if solape > 0:
                    voz[i] += solape / max(t_comp[i + 1] - t_comp[i], 1e-3)
            # the bar a line belongs to: a line sung as a pick-up just before the bar counts in that bar
            mitad = 0.5 * float(np.median(np.diff(t_comp)))
            linea_bar.append(int(np.clip(np.searchsorted(t_comp, t + mitad, side="right") - 1, 0, nb - 1)))
            rep_linea.append(cuenta[clave] >= 2)
        voz = np.clip(voz, 0, 1)
        # the lyrics change from new lines to lines that come back (or back): likely a section start
        orden = np.argsort(linea_bar, kind="stable")
        for a, b in zip(orden[:-1], orden[1:]):
            if rep_linea[a] != rep_linea[b] and linea_bar[b] > linea_bar[a]:
                nov[linea_bar[b]] += p["letra_bonus"]
        nov = nov / max(nov.max(), 1e-9)
    # boundaries: peaks, strongest first, at least min_compases from each other and from both ends
    m = p["min_compases"]
    pico = [i for i in range(m, nb - m + 1) if nov[i] >= p["umbral"]
            and nov[i] == max(nov[max(0, i - 2):i + 3])]
    limites = []
    for i in sorted(pico, key=lambda i: -nov[i]):
        if all(abs(i - j) >= m for j in limites):
            limites.append(i)
    limites = sorted(limites)
    ajustados, previo = [], 0
    for i in limites:
        if (i - previo) % 4:
            for j in (i - 1, i + 1, i - 2, i + 2):
                if (j - previo) % 4 == 0 and j - previo >= m and nb - j >= m and nov[j] >= p["ajuste"] * nov[i] \
                        and j not in ajustados:
                    i = j
                    break
        ajustados.append(i); previo = i
    cortes = [0] + sorted(set(ajustados)) + [nb]
    segs = [(a, b) for a, b in zip(cortes[:-1], cortes[1:]) if b > a]
    novedad_limites = list(cortes[1:-1])

    # groups: sections that sound alike along their bars
    def similitud(s, r):
        n = min(s[1] - s[0], r[1] - r[0])
        k = np.arange(n)
        return float(0.6 * Sc[s[0] + k, r[0] + k].mean() + 0.4 * Sm[s[0] + k, r[0] + k].mean())
    def agrupar(segs):
        grupos, miembros = [], []
        for s in segs:
            mejor, g = -1.0, None
            for gi, ms in enumerate(miembros):
                v = float(np.mean([similitud(s, segs[x]) for x in ms]))
                if v >= p["grupo"] and v > mejor:
                    mejor, g = v, gi
            if g is None:
                g = len(miembros); miembros.append([])
            miembros[g].append(len(grupos)); grupos.append(g)
        return grupos, miembros
    grupos, miembros = agrupar(segs)
    # a boundary the novelty missed, found from a repetition: a section longer than another of its part, whose extra
    # bars sound like what comes after that other one (a prechorus run into its chorus), is split there
    for _ in range(len(segs)):
        partido = False
        for i, (a, b) in enumerate(segs):
            for j in miembros[grupos[i]]:
                lj = segs[j][1] - segs[j][0]
                if j == i or j + 1 >= len(segs) or b - a - lj < m or lj < m:
                    continue
                if similitud((a + lj, b), segs[j + 1]) >= p["grupo"]:
                    segs = segs[:i] + [(a, a + lj), (a + lj, b)] + segs[i + 1:]
                    partido = True
                    break
            if partido:
                break
        if not partido:
            break
        grupos, miembros = agrupar(segs)

    # names
    info = []
    for (a, b), g in zip(segs, grupos):
        mias = [r for r, lb in zip(rep_linea, linea_bar) if a <= lb < b]
        info.append({"voz": float(voz[a:b].mean()), "lineas": len(mias),
                     "repetidas": (sum(mias) / len(mias)) if mias else 0.0})
    hay_letra = len(con_texto) >= 4
    cantadas = [k for k, x in enumerate(info) if hay_letra and (x["voz"] >= p["voz"] or x["lineas"] >= 2)]
    nombres = []
    for k, ((a, b), x) in enumerate(zip(segs, info)):
        if k in cantadas:
            nombres.append("chorus" if x["repetidas"] >= p["estribillo"] else "verse")
        elif hay_letra and cantadas and k < cantadas[0]:
            nombres.append("intro")
        elif hay_letra and cantadas and k > cantadas[-1]:
            nombres.append("outro")
        elif not hay_letra and k == 0 and b - a <= 8 and len(segs) >= 3:
            nombres.append("intro")
        elif not hay_letra and k == len(segs) - 1 and b - a <= 8 and len(segs) >= 3:
            nombres.append("outro")
        elif hay_letra and b - a >= p["solo_min"] and len(miembros[grupos[k]]) == 1:
            nombres.append("solo")
        else:
            nombres.append("riff")
    if hay_letra and "chorus" in nombres:
        # two sung parts with lines that come back, one always right before the other: the short one leading in
        # is the prechorus
        for g, ms in enumerate(miembros):
            if all(nombres[j] == "chorus" and j + 1 < len(segs) and nombres[j + 1] == "chorus"
                   and grupos[j + 1] != g and segs[j][1] - segs[j][0] <= 8
                   and segs[j][1] - segs[j][0] < segs[j + 1][1] - segs[j + 1][0] for j in ms) and len(ms) >= 2:
                for j in ms:
                    nombres[j] = "prechorus"
    if hay_letra and "chorus" in nombres and p["un_estribillo"]:
        # only one part of the song is the chorus: the one whose sections come back most, with the most repeated lines
        # (bench, 04-12-2026: in rock many verse lines repeat too, and every sung part with them was called chorus).
        # It has to be there at least twice; the other sung parts are verses
        cand = {}
        for k, nm in enumerate(nombres):
            if nm == "chorus":
                cand.setdefault(grupos[k], []).append(k)
        puntos = {g: sum(info[k]["repetidas"] * (segs[k][1] - segs[k][0]) for k in ks) for g, ks in cand.items()
                  if len(ks) >= 2}
        elegido = max(puntos, key=lambda g: (puntos[g], -cand[g][0])) if puntos else None
        for k, nm in enumerate(nombres):
            if nm == "chorus" and grupos[k] != elegido:
                nombres[k] = "verse"
    if hay_letra and "chorus" in nombres:
        primer = nombres.index("chorus")
        for k in range(len(segs)):
            if nombres[k] != "verse":
                continue
            g = grupos[k]
            # prechorus: a short sung part right before choruses, the same part more than once, after a verse
            antes = [j for j in miembros[g] if j + 1 < len(segs) and nombres[j + 1] == "chorus"]
            if segs[k][1] - segs[k][0] <= 8 and len(antes) >= 2 and k + 1 < len(segs) and nombres[k + 1] == "chorus" \
                    and k > 0 and nombres[k - 1] == "verse" and grupos[k - 1] != g:
                nombres[k] = "prechorus"
            # bridge: sung once, after a chorus, sounding like no verse, when the verses do repeat
            elif k > primer and len(miembros[g]) == 1 and any(
                    nombres[j] == "verse" and len(miembros[grupos[j]]) >= 2 for j in range(len(segs))):
                nombres[k] = "bridge"
    # neighbours with the same name that are the same part (a chorus played twice) are one section (up to unir_max
    # bars); two different parts keep their boundary even with the same name (a riff and another riff)
    secs = []
    for (a, b), g, nm, x in zip(segs, grupos, nombres, info):
        if secs and secs[-1]["nombre"] == nm and secs[-1]["grupo"] == g and b - secs[-1]["inicio"] <= p["unir_max"]:
            secs[-1]["fin"] = b
            continue
        secs.append({"inicio": a, "fin": b, "nombre": nm, "grupo": g, "voz": round(x["voz"], 2),
                     "repetidas": round(x["repetidas"], 2)})
    out = [{"compas": s["inicio"] + 1, "beat": int(compases[s["inicio"] + 1][0]), "nombre": s["nombre"],
            "grupo": s["grupo"], "compases": s["fin"] - s["inicio"], "voz": s["voz"], "repetidas": s["repetidas"]}
           for s in secs]
    return {"secciones": out,
            "info": {"letra": hay_letra, "lineas": len(con_texto), "compases": nb, "grupos": len(miembros),
                     "limites": [int(a) + 1 for a, _ in segs[1:]],
                     "limites_novedad": [int(i) + 1 for i in novedad_limites],
                     "novedad": [round(float(v), 2) for v in nov]}}


def tiempo_de_slot(completo, s):
    """Instante (s) de la semicorchea s (coordenadas del grid, sin COUNT) en el audio con silencio."""
    b = s / 4 + 4
    i = int(np.clip(np.floor(b), 0, len(completo) - 2))
    return float(completo[i] + (b - i) * (completo[i + 1] - completo[i]))


def calcular_anclas(eventos):
    """Posiciones de la mano (anchors): [(time, index-finger fret, width)]. eventos: [(tiempo, traste)].
    With fingering = hand (B6) they come from posiciones_mano, the same hand model as the fingering; an anchor
    whose notes need the pinky one fret beyond the hand (h+4) is 5 frets wide, so the game shows the stretch instead
    of a jump (D9). The classic anchors are always 4 wide."""
    if DIGITACION == "hand" and eventos:
        anclas = []
        for (t, f), h in zip(eventos, posiciones_mano([f for _, f in eventos])):
            if not anclas or anclas[-1][1] != h:
                anclas.append([t, h, MANO_ANCHO])
            if f - h == MANO_ANCHO:
                anclas[-1][2] = MANO_ANCHO + 1
        return [tuple(a) for a in anclas]
    return [(t, h, MANO_ANCHO) for t, h in _anclas_clasicas(eventos)]


def _anclas_clasicas(eventos):
    trastes = [f for _, f in eventos if f > 0]
    if not trastes:
        return [(eventos[0][0], 1)] if eventos else []
    actual = max(1, min(trastes[:8]))
    anclas = [(eventos[0][0], actual)]
    for t, f in eventos:
        if f == 0:
            continue
        if f < actual:
            actual = f
        elif f > actual + 3:
            actual = max(1, f - 3)
        else:
            continue
        anclas.append((t, actual))
    return anclas


NIVELES_DD = ["un golpe por compás", "uno por medio compás", "uno por tiempo", "corcheas", "completa"]


def niveles_dd(tab, compases, completo, grado=None):
    """Dificultad dinámica propia, igual en toda la canción y basada en el pulso:
    nivel 0 = una nota por compás (la del 1, o la primera si el 1 va vacío), 1 = una por medio compás,
    2 = una por tiempo, 3 = una por corchea, 4 = todas. Así lo sencillo sigue el ritmo de la canción.
    grado (DD_GRADO by default): notes, only that; hand (B11b), then graduar_por_mano moves to a later level the new
    notes of each step that make the hand move, cross strings or come too fast (see DD_MANO); riff, then the first
    value is not a level but each note's score (puntuar_riff: higher comes first) and escribir_xml_rs fills each
    phrase's levels along the DD_RIFF density curve.
    Devuelve, para cada nota de tab, el nivel mínimo en el que aparece (o su puntuación con riff), y su compás."""
    inicios = np.array([b for b, _ in compases])
    nivel = np.full(len(tab), 4)
    compas_de = np.zeros(len(tab), dtype=int)
    metrica = np.zeros(len(tab), dtype=int)    # 0 downbeat, 1 half bar, 2 beat, 3 eighth, 4 sixteenth
    posicion = np.zeros(len(tab), dtype=int)   # sixteenth inside the bar
    grupos = {}
    for k, n in enumerate(tab):
        bi = n[0] / 4 + 4                       # posición en beats del audio (con COUNT)
        c = int(np.clip(np.searchsorted(inicios, bi + 1e-6, side="right") - 1, 0, len(compases) - 1))
        b, nb = compases[c]
        compas_de[k] = c
        pos = int(round((bi - b) * 4))          # semicorchea dentro del compás
        unidades = {0: nb * 4, 1: (nb * 2 if nb % 2 == 0 else nb * 4), 2: 4, 3: 2}
        metrica[k] = next((d for d, u in unidades.items() if pos % u == 0), 4)
        posicion[k] = pos
        for d, u in unidades.items():
            if d < DD_MUERTA_DESDE and es_nota_muerta(n[0]):
                continue                        # B3: a dead note never stands for its bar, half bar or beat
            clave = (d, c, pos // u)
            # importancia: estar al principio de la unidad; si no, la que caiga en el pulso más fuerte
            fuerza = 0 if pos % u == 0 else (1 if pos % 4 == 0 else (2 if pos % 2 == 0 else 3))
            mejor = grupos.get(clave)
            if mejor is None or (fuerza, n[0]) < mejor[0]:
                grupos[clave] = ((fuerza, n[0]), k)
    for (d, _, _), (_, k) in grupos.items():
        nivel[k] = min(nivel[k], d)
    if (grado or DD_GRADO) == "hand" and len(tab):
        t = np.array([tiempo_de_slot(completo, n[0]) for n in tab])
        limites = [float(completo[min(b, len(completo) - 1)]) for b, _ in compases] \
            + [float(completo[min(compases[-1][0] + compases[-1][1], len(completo) - 1)])]
        dur = np.diff(np.array(limites))
        nivel = graduar_por_mano(t, [(int(n[4]),) for n in tab], [(int(n[3]),) for n in tab], metrica, compas_de,
                                 nivel, dur)
    elif (grado or DD_GRADO) == "riff" and len(tab):
        puntos = puntuar_riff(tab, compases, metrica, posicion, compas_de)
        return puntos - 100.0 * np.array([es_nota_muerta(n[0]) for n in tab]), compas_de   # dead notes last
    return nivel, compas_de


def versiones_riff(idx, puntos, compas_de, params=None):
    """dd = riff: the conditions (as escribir_xml_rs's steps) of one phrase's levels, from easiest to all of idx:
    each one takes the share DD_RIFF curva of the phrase's notes with the highest score (puntuar_riff; ties, the
    earlier one), so the levels are nested; with por_compas the first ones also have each bar's best note."""
    p = dict(DD_RIFF, **(params or {}))
    rango = sorted(idx, key=lambda i: (-puntos[i], i))
    fijas = set()
    if p.get("por_compas"):
        mejor = {}
        for i in rango:
            mejor.setdefault(int(compas_de[i]), i)
        fijas = set(mejor.values())
    pasos = []
    for f in p["curva"]:
        dentro = set(rango[:int(np.ceil(f * len(rango) - 1e-9))]) | fijas
        pasos.append(lambda i, dentro=dentro: i in dentro)
    pasos.append(lambda i: True)
    return pasos


def puntuar_riff(tab, compases, metrica, posicion, compas_de, params=None):
    """dd = riff: how early each note enters the easy levels (higher first). The official charts keep the riff's
    rhythm in their easy levels, off the beat too (bench, 07-12-2026: 81 % of their easiest notes on a beat against
    our 93 %), so the score adds up (weights in DD_RIFF):
      ritmo     how many of the neighbouring bars (DD_RIFF vecinos each side) have a note at the same place in the
                bar: the rhythm that repeats is the riff's
      pulso     metric strength (1 downbeat ... 0 sixteenth)
      duracion  time to the next note, in beats (up to 1): long notes are the riff's landmarks and easy to play
      tono      a note whose pitch differs from the one before (a run of the same note keeps its first)
      silencio  the first note after a rest of a beat or more
    Ties: the earlier note. Returns the scores."""
    p = dict(DD_RIFF, **(params or {}))
    n = len(tab)
    orden = sorted(range(n), key=lambda k: tab[k][0])
    lugares = {}
    for k in range(n):
        lugares.setdefault(int(compas_de[k]), set()).add(int(posicion[k]))
    con_notas = sorted(lugares)
    puntos = np.zeros(n)
    v = int(p.get("vecinos", 2))
    for j, k in enumerate(orden):
        c = int(compas_de[k])
        i = con_notas.index(c)
        cerca = [b for b in con_notas[max(0, i - v):i + v + 1] if b != c]
        ritmo = sum(int(posicion[k]) in lugares[b] for b in cerca) / len(cerca) if cerca else 1.0
        sig = tab[orden[j + 1]][0] if j + 1 < n else tab[k][1]
        duracion = min(1.0, (sig - tab[k][0]) / 4)               # slots are sixteenths: 4 per beat
        ant = orden[j - 1] if j else None
        tono = 1.0 if ant is None or int(tab[ant][2]) != int(tab[k][2]) else 0.0
        silencio = 1.0 if ant is None or tab[k][0] - tab[ant][1] >= 4 else 0.0
        puntos[k] = (p["ritmo"] * ritmo + p["pulso"] * (1 - metrica[k] / 4) + p["duracion"] * duracion
                     + p["tono"] * tono + p["silencio"] * silencio)
    return puntos


def graduar_por_mano(t, trastes, cuerdas, metrica, compas_de, nivel_ritmo, dur_compas, params=None):
    """B11b: levels by how hard the hand works. Events (notes now; chords later, idea C5) with their time t (s), the
    frets and the strings they press (tuples: one of each for a bass note; a chord's frets and strummed strings),
    metric strength (0 downbeat ... 4 sixteenth), bar and beat level (niveles_dd: 0 bar, 1 half bar, 2 beat,
    3 eighth, 4 all).
    Step 0 (one event per bar, on the strongest beat: one strum per bar with chords) is kept as it is. At each step d
    = 1-3, the events new to that step join the ones already in, bar by bar, while the bar stays within DD_MANO[d]:
    notes per second and hand moves per second under that share of B11a's demanding thresholds, and no two notes
    closer than hueco_s. Otherwise the new event that costs most waits for the next step: first one too close to
    another, then the one whose removal saves most hand work, with being off the strong beat as a tie-break
    (DD_MANO_PULSO per step). The hand work of a stretch of events is that of B6's hand model on them alone
    (posiciones_mano: moves and their frets) plus the strings crossed, so a note far up the neck costs a move in an
    easy level even when the complete line is already up there. Levels stay nested (each one has every note of the
    easier ones). Returns the level of each event."""
    params = params or DD_MANO
    n = len(t)
    nivel = np.full(n, 4)
    nivel[np.asarray(nivel_ritmo) == 0] = 0
    orden = sorted(range(n), key=lambda k: t[k])
    # the fret that places the hand: a chord's lowest pressed fret (open strings don't place it)
    mano = [min([f for f in fs if f > 0] or [0]) for fs in trastes]

    def trabajo(cadena):
        """(hand work, hand moves) of playing these events in a row."""
        if len(cadena) < 2:
            return 0.0, 0
        hs = posiciones_mano([mano[k] for k in cadena])
        coste, mov = 0.0, 0
        for (a, ha), (b, hb) in zip(zip(cadena, hs), zip(cadena[1:], hs[1:])):
            if ha != hb:
                coste += MANO_CAMBIO + MANO_CAMBIO_TRASTE * abs(ha - hb); mov += 1
            coste += MANO_CUERDA * min(abs(x - y) for x in cuerdas[a] for y in cuerdas[b])
        return coste, mov

    for d in (1, 2, 3):
        p = params.get(d) or {}
        max_n_s = p.get("densidad", 1.0) * UMBRAL_NOTAS_S
        max_c_s = p.get("cambios", 1.0) * UMBRAL_CAMBIOS_S
        hueco = p.get("hueco_s", 0.0)
        dentro = {}                                   # bar -> events already in, in time order
        candidatas = {}
        for k in orden:
            if nivel[k] < d:
                dentro.setdefault(int(compas_de[k]), []).append(k)
            elif nivel[k] == 4 and nivel_ritmo[k] <= d:
                candidatas.setdefault(int(compas_de[k]), []).append(k)
        previos = sorted(dentro)
        for c, nuevas in sorted(candidatas.items()):
            nuevas = list(nuevas)
            dc = max(float(dur_compas[c]) if c < len(dur_compas) else 0.0, 1e-3)
            # the events just before and after the bar (already in) count for the moves and the gaps
            j = int(np.searchsorted(previos, c))
            antes = dentro[previos[j - 1]][-1] if j >= 1 else None
            sig = next((previos[x] for x in range(j, len(previos)) if previos[x] > c), None)
            despues = dentro[sig][0] if sig is not None else None
            while nuevas:
                sec = sorted(dentro.get(c, []) + nuevas, key=lambda k: t[k])
                cadena = ([antes] if antes is not None else []) + sec + ([despues] if despues is not None else [])
                total, cambios = trabajo(cadena)
                # moves into the bar's notes (the one to the next bar belongs to that bar)
                cambios_compas = trabajo(cadena[:-1] if despues is not None else cadena)[1]
                rapidas = set()
                for a, b in zip(cadena, cadena[1:]):
                    if t[b] - t[a] < hueco:
                        rapidas.update(x for x in (a, b) if x in nuevas)
                sobra_n = len(sec) > max_n_s * dc + 1e-9
                sobra_c = cambios_compas > max_c_s * dc + 1e-9
                if not (rapidas or sobra_n or sobra_c):
                    break
                peso = {}
                for k in nuevas:
                    sin, sin_mov = trabajo([x for x in cadena if x != k])
                    peso[k] = (3.0 * (k in rapidas) + (total - sin) + DD_MANO_PULSO * metrica[k], cambios - sin_mov)
                validas = list(nuevas) if (rapidas or sobra_n) else [k for k in nuevas if peso[k][1] > 0]
                if not validas:
                    break
                espera = max(validas, key=lambda k: (peso[k][0], t[k]))
                nuevas.remove(espera)                 # it waits: candidate again at the next step
            for k in nuevas:
                nivel[k] = d
            if nuevas:
                dentro[c] = sorted(dentro.get(c, []) + nuevas, key=lambda k: t[k])
                if c not in previos:
                    previos = sorted(previos + [c])
    return nivel


def atributos_tecnica(tecs, notas, idx, j, sus):
    """XML attributes (and bend curve) of note j of a difficulty level. idx: the indices in notas of the level's
    notes. A legato needs the note it comes from right before it in the level, a link the note it goes to right
    after; slides, bends and vibrato need the note's own sustain (the easy levels lengthen some notes: there they
    go). Returns ({attribute: value}, [(time, step)])."""
    i = idx[j]
    tec = tecs[i]
    if not tec:
        return {}, []
    t, _, _, sus_propio = notas[i]
    igual = abs(sus - sus_propio) < 1e-6
    antes = j > 0 and idx[j - 1] == i - 1
    despues = j + 1 < len(idx) and idx[j + 1] == i + 1
    out, curva = {}, []
    if tec.get("mute"):
        return {"mute": 1}, []           # dead note (B3): in every level it is in
    if tec.get("hopo") and antes:
        out.update({k: 1 for k in ("hammerOn", "pullOff", "hopo") if tec.get(k)})
    if igual and sus > 0.004:
        if "slideTo" in tec:
            if tec.get("linkNext") and despues:
                out["linkNext"] = 1
            out["slideTo"] = tec["slideTo"]
        if "slideUnpitchTo" in tec:
            out["slideUnpitchTo"] = tec["slideUnpitchTo"]
        if "vibrato" in tec:
            out["vibrato"] = tec["vibrato"]
        if "bend" in tec:
            # the curve was measured on the real note; the written one can be a little longer or shorter
            escala = sus / max(float(tec.get("dur") or sus), 1e-3)
            previo = None
            for rel, paso in tec["bendValues"]:
                tb = round(min(max(t + float(rel) * escala, t), t + sus - 0.001), 3)
                if previo is not None and tb <= previo:
                    tb = round(previo + 0.001, 3)
                if tb >= t + sus:
                    break
                curva.append((tb, float(paso))); previo = tb
            if any(p > 0 for _, p in curva):
                out["bend"] = f'{max(p for _, p in curva):g}'
            else:
                curva = []
    return out, curva


def escribir_xml_rs(ruta, completo, compases, tab, cuerdas, cents, pua, meta, duracion_audio, principal=True,
                    estructura=None):
    """estructura: the named sections of estructura_cancion (A12), or None for the fixed layout (a riff every
    8 bars). ruta None: nothing is written; the returned dict still has the levels (niveles_idx: for each difficulty
    level, the indices of its notes in the returned tab, sorted by time), for the viewer's level view."""
    from xml.sax.saxutils import escape
    E = lambda x: escape(str(x), {'"': "&quot;"})
    offsets = [c - base for c, base in zip(cuerdas, [28, 33, 38, 43])]
    estandar = int(all(o == 0 for o in offsets))
    tab = sorted(tab, key=lambda n: n[0])
    notas, tecs = [], []
    previo = -1.0
    acortadas = 0
    for s0, s1, _, cuerda_gp, traste in tab:
        # techniques (B2) only in the main arrangement; slides, bends and vibrato happen over the sustain
        tec = TECNICAS.get(s0) if principal else None
        con_sustain = bool(tec) and any(k in tec for k in ("slideTo", "bend", "vibrato", "slideUnpitchTo"))
        if principal and not con_sustain:
            fin = fin_escrito(s0, s1)            # B14: where the note's loudness falls (durations = on)
            acortadas += int(fin < s1)
            s1 = fin
        t0, t1 = tiempo_de_slot(completo, slot_escrito(s0) if principal else s0), tiempo_de_slot(completo, s1)
        t0 = max(t0, previo + 0.01); previo = t0          # soft positions never change the order
        cuerda = 4 - cuerda_gp            # XML: 0 = la más grave
        minimo = sustain_minimo_slots() if principal else 4
        sustain = (t1 - t0) if (s1 - s0) >= minimo or con_sustain else 0.0
        if tec and tec.get("mute"):
            sustain = 0.0                 # a dead note (B3) is only the hit
        notas.append((t0, cuerda, traste, sustain)); tecs.append(tec)
    for k, tec in enumerate(tecs):
        # a linked note ends exactly where the next one starts (the game checks it to the millisecond)
        if tec and tec.get("linkNext") and k + 1 < len(notas):
            t, cu, f, _ = notas[k]
            notas[k] = (t, cu, f, round(notas[k + 1][0], 3) - round(t, 3))
    anclas = calcular_anclas([(t, f) for t, _, f, _ in notas])
    beats = completo
    t_count, t_musica = beats[0], beats[4]
    ultima = max(t + max(sus, 0.05) for t, _, _, sus in notas)
    inicios = [b for b, _ in compases] + [compases[-1][0] + compases[-1][1]]
    t_end = next((beats[b] for b in inicios if beats[b] > ultima + 0.05), beats[-1])
    if t_end >= duracion_audio - 0.01:
        t_end = min(ultima + 0.5, duracion_audio - 0.1)
    medida = {b: i + 1 for i, b in enumerate(inicios)}
    tempo_medio = 60.0 / float(np.median(np.diff(beats)))
    L = []
    w = L.append
    w("<?xml version='1.0' encoding='UTF-8'?>")
    w('<song version="7">')
    w(f"<!-- auto-cdlc {VERSION} -->")
    w(f"  <title>{E(meta['titulo'])}</title>")
    w("  <arrangement>Bass</arrangement>")
    w("  <part>1</part>")
    w("  <offset>0.000</offset>")
    w(f"  <centOffset>{int(round(cents))}</centOffset>")
    w(f"  <songLength>{duracion_audio:.3f}</songLength>")
    w(f"  <lastConversionDateTime>{time.strftime('%m-%d-%y %H:%M')}</lastConversionDateTime>")
    w(f"  <startBeat>{t_count:.3f}</startBeat>")
    w(f"  <averageTempo>{tempo_medio:.3f}</averageTempo>")
    w('  <tuning ' + ' '.join(f'string{i}="{o}"' for i, o in enumerate(afinacion_bajo6(offsets))) + ' />')
    w("  <capo>0</capo>")
    w(f"  <artistName>{E(meta['artista'])}</artistName>")
    w(f"  <artistNameSort>{E(meta['artista'][len(_articulo(meta['artista'])):])}</artistNameSort>")
    w(f"  <albumName>{E(meta['album'])}</albumName>")
    w(f"  <albumYear>{meta['year']}</albumYear>")
    w("  <crowdSpeed>1</crowdSpeed>")
    hay = lambda clave: int(any(t and clave in t for t in tecs))
    w(f'  <arrangementProperties represent="{int(principal)}" bonusArr="0" standardTuning="{estandar}" nonStandardChords="0" '
      'barreChords="0" powerChords="0" dropDPower="0" openChords="0" fingerPicking="0" pickDirection="0" '
      f'doubleStops="0" palmMutes="0" harmonics="0" pinchHarmonics="0" hopo="{hay("hopo")}" tremolo="0" '
      f'slides="{hay("slideTo")}" unpitchedSlides="{hay("slideUnpitchTo")}" bends="{hay("bend")}" tapping="0" '
      f'vibrato="{hay("vibrato")}" fretHandMutes="{hay("mute")}" slapPop="0" twoFingerPicking="0" '
      f'fifthsAndOctaves="0" syncopation="0" bassPick="{int(pua)}" sustain="1" pathLead="0" pathRhythm="0" pathBass="1" />')
    # ---- frases y niveles de dificultad ----
    if DD_MODO == "dlcbuilder":
        # una sola frase musical: DLC Builder crea las frases y la DD a su manera
        frases = [("COUNT", 0), ("riff", 0), ("END", 0)]
        iteraciones = [(t_count, 0), (t_musica, 1), (t_end, 2)]
        secciones = [(t_musica, "riff")]
        niveles = [notas]
        niveles_idx = [list(range(len(notas)))]
        nivel_frase = None
        # 4-bar blocks, only for the playability index (DLC Builder makes its own phrases)
        bloques = [b for b, _ in compases[1:] if beats[b] < t_end - 0.05][::4] or [compases[min(1, len(compases) - 1)][0]]
        lim = [beats[b] for b in bloques] + [t_end]
        lim[0] = t_musica
    else:
        # frases de 4 compases (8 si la canción es muy larga; Rocksmith admite 100)
        compases_musica = [b for b, _ in compases[1:] if beats[b] < t_end - 0.05]
        paso = 4 if len(compases_musica) / 4 <= 96 else 8
        secs = [s for s in ((estructura or {}).get("secciones") or []) if beats[s["beat"]] < t_end - 0.05]
        if secs:
            secs[0] = {**secs[0], "beat": compases_musica[0]}

        def bloques_por_secciones(paso):
            # A12: a phrase starts at each section start, then every `paso` bars inside the section (a last
            # piece shorter than 2 bars goes with the phrase before)
            pos = {b: k for k, b in enumerate(compases_musica)}
            inicios = [pos[s["beat"]] for s in secs if s["beat"] in pos] + [len(compases_musica)]
            out = []
            for a, e in zip(inicios[:-1], inicios[1:]):
                trozos = list(range(a, e, paso))
                if len(trozos) > 1 and e - trozos[-1] < 2:
                    trozos.pop()
                out += [compases_musica[i] for i in trozos]
            return out
        if secs and len(bloques_por_secciones(4)) > 96:
            paso = 8

        def firmas_de(bl):
            lim_ = [beats[x] for x in bl] + [t_end]
            out = []
            for k in range(len(bl)):
                s0 = (bl[k] - 4) * 4
                out.append({(int(n[0] - s0), int(n[2])) for n, nt in zip(tab, notas)
                            if lim_[k] - 1e-4 <= nt[0] < lim_[k + 1] - 1e-4})
            return out

        def distintas(fs):
            reps = []
            for f in fs:
                if not any((not f and not g) or (f and g and sum(1 for a_, b_ in f if any((a_ + d, b_) in g for d in (-1, 0, 1)))
                                                 / max(len(f), len(g)) >= 0.8) for g in reps):
                    reps.append(f)
            return len(reps)

        # Las estrofas no siempre empiezan en el compás 1, 5, 9...: se prueba a desplazar el corte de las
        # frases 0-3 compases y se queda el que más repeticiones encuentra (más progreso compartido)
        opciones = []
        for o in range(paso):
            bl = compases_musica[::paso] if o == 0 else [compases_musica[0]] + compases_musica[o::paso]
            fs = firmas_de(bl)
            opciones.append((distintas(fs) / max(len(fs), 1), o, bl))
        _, desplazamiento, bloques = min(opciones, key=lambda x: (x[0], x[1]))
        if secs:
            bloques, desplazamiento = bloques_por_secciones(paso), None
        if principal:
            DIAG.setdefault("frases", {})["desplazamiento_compases"] = desplazamiento
            DIAG["frases"]["por_secciones"] = bool(secs)
        cortes = [beats[b] for b in bloques]
        cortes[0] = t_musica
        lim = cortes + [t_end]
        if DD_MODO == "propia":
            nivel_nota, compas_nota = niveles_dd(tab, compases, completo)
        else:
            nivel_nota, compas_nota = np.full(len(notas), 0), np.zeros(len(notas), dtype=int)
        frases, iteraciones, firmas = [("COUNT", 0)], [(t_count, 0)], {}
        conjuntos_por_iter = []
        for k in range(len(cortes)):
            idx = [i for i, n in enumerate(notas) if lim[k] - 1e-4 <= n[0] < lim[k + 1] - 1e-4]
            # Versiones de la frase de más fácil a completa, como en las canciones oficiales: se empieza con
            # muy pocas notas y se van añadiendo poco a poco. Cada paso rítmico (compás, medio compás,
            # tiempo, corchea, semicorchea) se parte en dos: primero entran las notas nuevas de los
            # compases 1 y 3 de la frase y luego las de los compases 2 y 4 (como hace DDC). Hasta 10 niveles.
            versiones = []
            c0 = min((compas_nota[i] for i in idx), default=0)
            pasos = []
            if DD_MODO == "propia" and DD_GRADO == "riff":
                # dd = riff: the phrase's best-scored notes (puntuar_riff) along the DD_RIFF density curve
                pasos = versiones_riff(idx, nivel_nota, compas_nota)
            for d in range(len(NIVELES_DD)) if DD_MODO == "propia" and DD_GRADO != "riff" else \
                    ([] if pasos else [0]):
                pasos.append(lambda i, d=d: nivel_nota[i] < d or (nivel_nota[i] == d and (compas_nota[i] - c0) % 2 == 0))
                pasos.append(lambda i, d=d: nivel_nota[i] <= d)
            for cond in pasos:
                v = [i for i in idx if cond(i)]
                if v and (not versiones or v != versiones[-1]):
                    versiones.append(v)
            if DD_INICIAL > 0 and versiones:
                # dificultad inicial: se quitan los niveles con menos notas que el % pedido de la frase
                minimo = DD_INICIAL / 100 * len(versiones[-1])
                versiones = [v for v in versiones[:-1] if len(v) >= minimo] + [versiones[-1]]
            if not versiones:
                versiones = [[]]
            # frases que se repiten (estribillo, estrofa...) comparten nombre y Rocksmith suma su progreso.
            # Se comparan con tolerancia: la transcripción nunca sale idéntica en dos repeticiones.
            slot0 = (bloques[k] - 4) * 4
            firma = {(int(tab[i][0] - slot0), int(tab[i][2])) for i in idx}
            pid = None
            for ref, (fid, _) in firmas.items():
                otra = set(ref)
                if not firma and not otra:
                    pid = fid; break
                if firma and otra:
                    # misma nota con una semicorchea de margen: la transcripción de dos repeticiones nunca
                    # sale clavada (una nota que cae en el "y" en una vuelta y en la "a" en la otra)
                    iguales = sum(1 for s_, p_ in firma if any((s_ + d, p_) in otra for d in (-1, 0, 1)))
                    if iguales / max(len(firma), len(otra)) >= 0.8:
                        pid = fid; break
            if pid is None:
                pid = len(frases)
                firmas[frozenset(firma)] = (pid, None)
                frases.append((f"p{len(frases)}", len(versiones) - 1))
            else:
                nombre, maxd = frases[pid]
                frases[pid] = (nombre, max(maxd, len(versiones) - 1))
            iteraciones.append((lim[k], pid))
            conjuntos_por_iter.append(versiones)
        frases.append(("END", 0)); iteraciones.append((t_end, len(frases) - 1))
        n_niveles = max(len(v) for v in conjuntos_por_iter)
        # the level from which each note's phrase is complete (its own hardest version)
        completa = {i: len(v) - 1 for v in conjuntos_por_iter for i in v[-1]}
        alargar_completa = DURACIONES_MODO != "on" or DUR_PARAMS.get("alargar_max")
        niveles, niveles_idx = [], []
        for d in range(n_niveles):
            sel = sorted(i for v in conjuntos_por_iter for i in v[min(d, len(v) - 1)])
            niveles_idx.append(sel)
            nivel_notas = []
            for j, i in enumerate(sel):
                t, cu, f, sus = notas[i]
                if d < n_niveles - 1 and len(sel) < 0.45 * len(notas) and j + 1 < len(sel) \
                        and not (tecs[i] or {}).get("mute") and (alargar_completa or d < completa.get(i, n_niveles)):
                    # en los niveles de pocas notas, la nota se mantiene hasta la siguiente (máx. medio compás)
                    hueco = notas[sel[j + 1]][0] - t
                    medio = 2 * 60.0 / max(tempo_medio_aprox(beats, t), 1)
                    if hueco > 0.4:
                        sus = max(sus, min(hueco - 0.1, medio))
                nivel_notas.append((t, cu, f, sus))
            niveles.append(nivel_notas)
        if secs:
            secciones = [(t_musica if k == 0 else beats[s["beat"]], s["nombre"]) for k, s in enumerate(secs)]
        else:
            secciones = [(lim[k], "riff") for k in range(0, len(cortes), 2)]
        nivel_frase = [len(v) - 1 for v in conjuntos_por_iter]
    w(f'  <phrases count="{len(frases)}">')
    for nombre, maxd in frases:
        w(f'    <phrase name="{nombre}" maxDifficulty="{maxd}" />')
    w("  </phrases>")
    w(f'  <phraseIterations count="{len(iteraciones)}">')
    for t, pid in iteraciones:
        maxd = frases[pid][1]
        if maxd == 0:
            w(f'    <phraseIteration time="{t:.3f}" phraseId="{pid}"/>')
            continue
        # niveles "héroe" (fácil/medio/difícil): el difícil es el máximo de la frase. Sin ellos el juego
        # cree que el nivel 0 ya es el máximo (100 % de dominio al momento y puntuación mal contada)
        facil, medio = (maxd, maxd) if maxd == 1 else (int(maxd / 4 + 0.5), int(maxd / 2 + 0.5))
        w(f'    <phraseIteration time="{t:.3f}" phraseId="{pid}">')
        w('      <heroLevels count="3">')
        for heroe, dif in ((1, facil), (2, medio), (3, maxd)):
            w(f'        <heroLevel hero="{heroe}" difficulty="{dif}"/>')
        w("      </heroLevels>")
        w("    </phraseIteration>")
    w("  </phraseIterations>")
    for etiqueta in ("newLinkedDiffs", "linkedDiffs", "phraseProperties", "chordTemplates", "fretHandMuteTemplates"):
        w(f'  <{etiqueta} count="0"/>')
    w(f'  <ebeats count="{len(beats)}">')
    for i, t in enumerate(beats):
        w(f'    <ebeat time="{t:.3f}" measure="{medida[i]}" />' if i in medida else f'    <ebeat time="{t:.3f}" />')
    w("  </ebeats>")
    w(f'  <sections count="{len(secciones)}">')
    numeros = {}
    for t, nombre in secciones:
        # numbered per name, as in the official charts (verse 1, verse 2...); the game shows "Verse 2"
        numeros[nombre] = numeros.get(nombre, 0) + 1
        w(f'    <section name="{nombre}" number="{numeros[nombre]}" startTime="{t:.3f}"/>')
    w("  </sections>")
    eventos, previo = [], None
    for b, n in compases:
        if n != previo:
            eventos.append((beats[b], f"TS:{n}/4")); previo = n
    w(f'  <events count="{len(eventos)}">')
    for t, code in eventos:
        w(f'    <event time="{t:.3f}" code="{code}"/>')
    w("  </events>")
    w('  <transcriptionTrack difficulty="-1">')
    for etiqueta in ("notes", "chords", "anchors", "handShapes"):
        w(f'      <{etiqueta} count="0"/>')
    w("  </transcriptionTrack>")
    # a linked note can't have a phrase starting on its sustain (DLC Builder's check): then the link goes
    inicios_frase = [t for t, _ in iteraciones]
    for k, tec in enumerate(tecs):
        if tec and tec.get("linkNext"):
            t, _, _, sus = notas[k]
            if any(t + 1e-4 < x <= t + sus + 1e-4 for x in inicios_frase):
                tecs[k] = {a: b for a, b in tec.items() if a != "linkNext"}
    escritas = {"slideTo": 0, "hopo": 0, "bend": 0, "vibrato": 0, "slideUnpitchTo": 0, "mute": 0}
    w(f'  <levels count="{len(niveles)}">')
    for d, nivel_notas in enumerate(niveles):
        anclas_d = calcular_anclas([(t, f) for t, _, f, _ in nivel_notas]) or [(t_musica, 1, MANO_ANCHO)]
        idx = niveles_idx[d]
        w(f'    <level difficulty="{d}">')
        w(f'      <notes count="{len(nivel_notas)}">')
        for j, (t, cuerda, traste, sus) in enumerate(nivel_notas):
            extra = f' sustain="{sus:.3f}"' if sus > 0 else ""
            atributos, curva = atributos_tecnica(tecs, notas, idx, j, sus)
            if d == len(niveles) - 1:
                for clave in escritas:
                    escritas[clave] += int(clave in atributos)
            extra += "".join(f' {a}="{v}"' for a, v in atributos.items())
            if not curva:
                w(f'        <note time="{t:.3f}" string="{cuerda}" fret="{traste}"{extra} />')
                continue
            w(f'        <note time="{t:.3f}" string="{cuerda}" fret="{traste}"{extra}>')
            w(f'          <bendValues count="{len(curva)}">')
            for tb, paso in curva:
                w(f'            <bendValue time="{tb:.3f}" step="{paso:.3f}" />')
            w("          </bendValues>")
            w("        </note>")
        w("      </notes>")
        w('      <chords count="0"/>')
        w('      <fretHandMutes count="0"/>')
        w(f'      <anchors count="{len(anclas_d)}">')
        for t, f, ancho in anclas_d:
            w(f'        <anchor time="{t:.3f}" fret="{f}" width="{ancho:.3f}"/>')
        w("      </anchors>")
        w('      <handShapes count="0"/>')
        w("    </level>")
    w("  </levels>")
    w("</song>")
    if ruta is not None:                      # None: only the levels and phrases (the viewer's level view)
        Path(ruta).write_text("\n".join(L) + "\n", encoding="utf-8")
    if principal and any(not t.get("mute") for t in TECNICAS.values()):
        DIAG.setdefault("tecnicas", {})["en_el_xml"] = {k: v for k, v in escritas.items() if k != "mute"}
    if principal and escritas["mute"]:
        DIAG.setdefault("muertas", {})["en_el_xml"] = escritas["mute"]
        DIAG["muertas"]["por_nivel"] = [sum(1 for i in idx if (tecs[i] or {}).get("mute")) for idx in niveles_idx]
    DIAG["dificultad" if principal else "dificultad_arreglo_simple"] = {"modo": DD_MODO, "inicial_pct": DD_INICIAL,
                          "grado": DD_GRADO, "niveles": len(niveles),
                          "anclas_estiradas": sum(1 for a in anclas if a[2] > MANO_ANCHO),
                          "notas_por_nivel": [len(n) for n in niveles],
                          "frases_distintas": len(frases) - 2, "repeticiones_de_frase": len(iteraciones) - 2,
                          "secciones": len(secciones),
                          "niveles_por_frase": " ".join(str(x) for x in nivel_frase) if nivel_frase else None}
    # B14: each note's sustain as the game plays it at 100 % (in its phrase's complete version), and in each level
    sus_completo = [n[3] for n in notas]
    if nivel_frase is not None and DD_MODO != "dlcbuilder":
        for d, (idx, nv) in enumerate(zip(niveles_idx, niveles)):
            for i, n in zip(idx, nv):
                if d == completa.get(i):
                    sus_completo[i] = n[3]
    if principal:
        DIAG["duraciones"] = {"modo": DURACIONES_MODO, "params": DUR_PARAMS if DURACIONES_MODO == "on" else None,
                              "medidas": len(DURACIONES), "acortadas": acortadas,
                              "con_sustain": sum(1 for x in sus_completo if x > 0), "notas": len(notas)}
    return {"notas": notas, "anclas": anclas, "t_count": t_count, "t_musica": t_musica, "t_end": t_end,
            "niveles": [len(n) for n in niveles], "frases": len(iteraciones) - 2,
            "frases_lim": lim, "frases_compas": [medida[b] for b in bloques],
            "tab": tab, "niveles_idx": niveles_idx, "niveles_sus": [[n[3] for n in nv] for nv in niveles],
            "sus_completo": sus_completo}


def tempo_medio_aprox(beats, t):
    i = int(np.clip(np.searchsorted(beats, t), 1, len(beats) - 1))
    return 60.0 / max(beats[i] - beats[i - 1], 1e-3)


# ---------------- letra (arreglo de voz) ----------------
LETRA_CHARSET = set(""" !"#$%&'()*+,-./0123456789:;<=>?@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_abcdefghijklmnopqrstuvwxyz{|}~¡¢¥¦§¨ª«°²³´•¸¹º»¼½¾¿ÀÁÂÄÅÆÇÈÉÊËÌÎÏÑÒÓÔÖØÙÚÛÜÞßàáâäåæçèéêëìíîïñòóôöøùúûüŒœŠšž„…€™""")


def _limpiar_letra(palabra):
    """Solo caracteres que tiene la fuente de letras de Rocksmith (la Í, las comillas tipográficas... no)."""
    import unicodedata
    cambios = {"’": "'", "‘": "'", "´": "'", "“": '"', "”": '"', "«": '"', "»": '"', "—": "-", "–": "-"}
    out = ""
    for ch in palabra:
        ch = cambios.get(ch, ch)
        if ch not in LETRA_CHARSET:
            ch = "".join(c for c in unicodedata.normalize("NFD", ch) if c in LETRA_CHARSET)
        out += ch
    while len(out.encode("utf-8")) > 46:
        out = out[:-1]
    return out


def leer_lrc(ruta):
    """A .lrc file of the user's as plain "[m:ss.mmm]text" lines sorted by time, or "" if it has no times (a .lrc without
    them can't be placed in the song). Takes UTF-8, UTF-16 and Windows-1252, [mm:ss:xx] and [mm:ss,xx], several times in
    one line, the [offset:ms] tag (positive = earlier) and word times (<mm:ss.xx>, left out: only the lines' are used)."""
    datos = Path(ruta).read_bytes()
    if datos[:2] in (b"\xff\xfe", b"\xfe\xff"):
        texto = datos.decode("utf-16", "replace")
    else:
        try:
            texto = datos.decode("utf-8-sig")
        except UnicodeDecodeError:
            texto = datos.decode("cp1252", "replace")
    m = re.search(r"\[offset:\s*([+-]?\d+)\s*\]", texto, flags=re.I)
    antes = int(m.group(1)) / 1000 if m else 0.0
    lineas = []
    for l in texto.splitlines():
        marcas = re.findall(r"\[(\d+):(\d+)(?:[.:,](\d+))?\]", l)
        frase = re.sub(r"<\d+:\d+(?:[.:,]\d+)?>", " ", re.sub(r"\[[^\]]*\]", "", l))
        for mm, ss, dec in marcas:
            lineas.append((max(0.0, int(mm) * 60 + int(ss) + float(f"0.{dec or 0}") - antes), " ".join(frase.split())))
    if not any(x for _, x in lineas):
        return ""
    return "\n".join(f"[{int(s // 60)}:{s % 60:06.3f}]{x}" for s, x in sorted(lineas, key=lambda y: y[0]))


def buscar_lrc(carpeta, audio=None, archivo=None):
    """The user's own lyrics for a song: a .lrc with the audio's name next to it (or, without the audio, with the name
    `archivo` in the input folder), or any .lrc in the song's own folder. Path or None."""
    sitios = [Path(audio)] if audio else []
    if archivo:
        sitios.append(AQUI / "input" / archivo)
    sitios += [x.parent / "processed" / x.name for x in sitios]      # where mover_entradas puts the audio
    for s in sitios:
        for ext in (".lrc", ".LRC", ".Lrc"):
            if s.with_suffix(ext).is_file():
                return s.with_suffix(ext)
    suyas = [x for x in Path(carpeta).glob("*") if x.suffix.lower() == ".lrc" and x.is_file()] if Path(carpeta).is_dir() else []
    return max(suyas, key=lambda x: x.stat().st_mtime) if suyas else None


def texto_sin_lrc():
    return T("la letra no cambia: no hay ningún .lrc con el nombre del archivo de audio junto a él, ni en la carpeta de la "
             "canción", "lyrics unchanged: there's no .lrc with the audio file's name next to it, nor in the song's folder")


def cambiar_letra(carpeta, nombre, an, quiere, diag):
    """--regenerate --lyrics: "own" (the user's .lrc, buscar_lrc), "online" (LRCLIB again) or "no". Writes or removes the
    vocals XML and puts it in an (not saved here). Returns the text of the change; raises RuntimeError with the reason
    when there is nothing to put."""
    carpeta = Path(carpeta)
    xml = carpeta / f"{nombre}_vocals_RS2.xml"
    if quiere == "no":
        an["letra"] = None                 # regenerar removes the XML once the project doesn't name it
        _anotar_diag(carpeta, letra={"origen": "no"})
        return T("letra: no", "lyrics: no")
    if an.get("pad") is None:
        raise RuntimeError(T("esta canción se procesó antes de la 0.7: para cambiar la letra hay que volver a procesarla "
                             "(--force)", "this song was processed before 0.7: to change its lyrics it has to be "
                             "processed again (--force)"))
    pad, fin, meta = float(an["pad"]), float(an["duracion_ogg"]), an.get("meta") or {}
    if quiere == "own":
        ruta = buscar_lrc(carpeta, an.get("entrada"), (diag or {}).get("archivo"))
        if ruta is None:
            raise RuntimeError(texto_sin_lrc())
        lrc, info, de = leer_lrc(ruta), {"origen": "lrc", "archivo": ruta.name}, ruta.name
        if not lrc:
            raise RuntimeError(T(f"{ruta.name} no tiene tiempos ([mm:ss.xx]): no se puede usar",
                                 f"{ruta.name} has no times ([mm:ss.xx]): it can't be used"))
    else:
        if SIN_INTERNET:
            raise RuntimeError(T("sin internet no se puede buscar la letra", "the lyrics can't be looked up offline"))
        duracion = ((diag or {}).get("entrada") or {}).get("duracion_s") or fin - pad - 3      # the .ogg has 3 s more
        rec, _ = buscar_letra(meta.get("artista"), meta.get("titulo"), meta.get("album"), float(duracion))
        if not rec:
            raise RuntimeError(T("letra no encontrada en LRCLIB con la misma duración",
                                 "lyrics not found on LRCLIB with the same length"))
        lrc, de = rec["syncedLyrics"], "LRCLIB"
        info = {"origen": "lrclib", "lrclib_id": rec.get("id"), "album": rec.get("albumName"), "duracion": rec.get("duration")}
    n = escribir_letra(xml, lrc, pad, fin)
    if not n:
        raise RuntimeError(T(f"la letra de {de} está vacía", f"the lyrics from {de} are empty"))
    an["letra"] = xml.name
    _anotar_diag(carpeta, letra={**info, "lineas": n})
    return T(f"letra: {n} líneas de {de}", f"lyrics: {n} lines from {de}")


def buscar_letra(artista, titulo, album, duracion):
    """Letra sincronizada por líneas (formato LRC) de LRCLIB, una base libre de letras. Solo vale si la
    duración coincide con la del mp3 (+-2 s): cada versión de una canción tiene sus tiempos."""
    import json, urllib.parse, urllib.request
    ua = {"User-Agent": UA}

    def pedir(ruta, **params):
        url = "https://lrclib.net/api/" + ruta + "?" + urllib.parse.urlencode({k: v for k, v in params.items() if v})
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=ua), timeout=15) as r:
                return json.load(r)
        except Exception:
            return None
        finally:
            time.sleep(0.3)

    titulo_corto = re.sub(r"\s*[\(\[].*?[\)\]]", "", titulo).strip() or titulo
    dur = int(round(duracion))
    intentos = []
    for t in dict.fromkeys([titulo, titulo_corto]):
        for alb in ([album, None] if album else [None]):
            r = pedir("get", track_name=t, artist_name=artista, album_name=alb, duration=dur)
            intentos.append(f"get '{t}'" + (f" / '{alb}'" if alb else ""))
            if r and r.get("syncedLyrics"):
                return r, intentos
    for t in dict.fromkeys([titulo, titulo_corto]):
        res = pedir("search", track_name=t, artist_name=artista) or []
        intentos.append(f"search '{t}'")
        buenos = [x for x in res if x.get("syncedLyrics") and x.get("duration")
                  and abs(float(x["duration"]) - duracion) <= 2.0]
        if buenos:
            return min(buenos, key=lambda x: abs(float(x["duration"]) - duracion)), intentos
    return None, intentos


def escribir_letra(ruta, lrc, desplazamiento, fin_cancion):
    """Arreglo de voz de Rocksmith a partir del LRC. El LRC solo da cuándo empieza cada línea: las palabras
    se reparten dentro de la línea según su largo (cantadas a un ritmo normal, no estiradas hasta la línea
    siguiente). Devuelve el número de líneas."""
    from xml.sax.saxutils import quoteattr
    lineas = []
    for l in lrc.splitlines():
        marcas = re.findall(r"\[(\d+):(\d+(?:\.\d+)?)\]", l)
        texto = INVISIBLES.sub("", re.sub(r"\[[^\]]*\]", "", l)).strip()
        for mm, ss in marcas:
            lineas.append((int(mm) * 60 + float(ss) + desplazamiento, texto))
    lineas.sort()
    vocales = []
    lineas = [x for x in lineas if 0 <= x[0] < fin_cancion - 0.5]
    for k, (t, texto) in enumerate(lineas):
        palabras = [w for w in (_limpiar_letra(p) for p in texto.split()) if w]
        if not palabras:
            continue
        fin = lineas[k + 1][0] if k + 1 < len(lineas) else min(t + 6.0, fin_cancion)
        hueco = max(0.2, fin - t - 0.1)
        pesos = np.array([len(w) + 2 for w in palabras], dtype=float)
        largo = min(hueco, pesos.sum() * 0.075 + 0.4)       # ~ 3 sílabas por segundo
        bordes = t + largo * np.concatenate([[0], np.cumsum(pesos) / pesos.sum()])
        for j, w in enumerate(palabras):
            dur = max(0.05, (bordes[j + 1] - bordes[j]) * 0.9)
            vocales.append((float(bordes[j]), dur, w + ("+" if j == len(palabras) - 1 else "")))
    if not vocales:
        return 0
    L = ["<?xml version='1.0' encoding='UTF-8'?>", f'<vocals count="{len(vocales)}">']
    L += [f'  <vocal time="{t:.3f}" note="254" length="{d:.3f}" lyric={quoteattr(w)} />' for t, d, w in vocales]
    L.append("</vocals>")
    Path(ruta).write_text("\n".join(L) + "\n", encoding="utf-8")
    return sum(1 for _, _, w in vocales if w.endswith("+"))


def tab_simplificada(tab, compases, completo, nivel_max):
    """Para el arreglo alternativo: solo las notas de los niveles rítmicos hasta nivel_max (0 = una por
    compás, 1 = medio compás, 2 = una por tiempo, 3 = corcheas). Cada nota se mantiene hasta la siguiente
    (como mucho medio compás) para que el bajo no quede a saltos."""
    tab = [n for n in tab if not es_nota_muerta(n[0])]                  # no dead notes (B3) in the simple one
    nivel, _ = niveles_dd(tab, compases, completo, grado="notes")      # by the beat: bar, half bar, beat, eighth
    sel = sorted((n for n, d in zip(tab, nivel) if d <= nivel_max), key=lambda n: n[0])
    out = []
    for k, (s0, s1, p, cu, tr) in enumerate(sel):
        sig = sel[k + 1][0] if k + 1 < len(sel) else s1
        if sig - s1 > 1:
            s1 = max(s1, min(sig - 1, s0 + 8))
        out.append((s0, s1, p, cu, tr))
    return out


def _clave_nueva(meta):
    """'cb' + 5 letters of the artist + 5 of the title + a 6-character hash of artist, album and title.
    Before 0.5.1 there was no hash, so 'Song' and 'Song (Live)', or any two titles starting with the same
    five letters, got the same key and the game took them for the same song."""
    import zlib
    base = "cb" + StringValidator_dlckey(a_ascii(meta["artista"]))[:5] + StringValidator_dlckey(a_ascii(meta["titulo"]))[:5]
    h = zlib.crc32(f"{meta['artista']}|{meta.get('album', '')}|{meta['titulo']}".lower().encode())
    sufijo = ""
    for _ in range(6):
        h, r = divmod(h, 36)
        sufijo += "0123456789abcdefghijklmnopqrstuvwxyz"[r]
    return base + sufijo


def clave_dlc(ruta, meta):
    """The song's DLC key. A song that already has one keeps it (the game keys its scores and stats by it),
    unless another processed song has the same key: then it gets a new one."""
    import json
    ruta = Path(ruta)
    vieja = None
    if ruta.exists():
        try:
            vieja = json.loads(ruta.read_text(encoding="utf-8")).get("DLCKey")
        except Exception:
            vieja = None
    if not vieja:
        return _clave_nueva(meta)
    for otro in ruta.parent.parent.glob("*/*.rs2dlc"):
        if otro.parent == ruta.parent:
            continue
        try:
            if json.loads(otro.read_text(encoding="utf-8")).get("DLCKey") == vieja:
                log(T(f"  La clave {vieja} la comparte con {otro.parent.name}: le doy una nueva. Borra su .psarc\n"
                      f"  anterior de la carpeta dlc si lo tenías, o se verán las dos.",
                      f"  Key {vieja} is shared with {otro.parent.name}: giving it a new one. Delete its old\n"
                      f"  .psarc from the dlc folder if you had it, or both will show up."))
                return _clave_nueva(meta)
        except Exception:
            pass
    return vieja


def _ids(semilla_txt):
    import uuid, zlib
    s = zlib.crc32(semilla_txt.encode())
    return int(s % 2_000_000_000) + 1, str(uuid.UUID(int=(s << 96) | (s << 32) | 0xC0FFEE))


def poner_ids(proyecto, clave):
    """Sets the project's DLC key and derives the arrangements' IDs from it, as escribir_proyecto does."""
    proyecto["DLCKey"] = clave
    for a in proyecto.get("Arrangements", []):
        f = a["Fields"][0]
        semilla = clave + ("letra" if a["Case"] == "Vocals" else "simple" if f.get("Priority") == 1
                           else "guitarra" if f.get("RouteMask", 4) != 4 else "")
        f["MasterID"], f["PersistentID"] = _ids(semilla)


def claves_repetidas(salida):
    """Groups of processed songs that share a DLC key (possible before 0.5.2): the game shows only one."""
    import json
    por_clave = {}
    for p in Path(salida).glob("*/*.rs2dlc"):
        try:
            por_clave.setdefault(json.loads(p.read_text(encoding="utf-8")).get("DLCKey"), []).append(p.parent)
        except Exception:
            pass
    return [sorted(v) for k, v in por_clave.items() if k and len(v) > 1]


def avisar_claves_repetidas(salida):
    grupos = claves_repetidas(salida)
    if not grupos:
        return
    log(T("\nEstas canciones tienen la misma clave y en el juego solo se ve una de cada grupo:",
          "\nThese songs share the same key, so the game shows only one of each group:"))
    for g in grupos:
        log("  - " + " | ".join(d.name for d in g))
    log(T("  Para arreglarlo, regenera una de cada grupo (le doy una clave nueva) y copia su .psarc nuevo:\n"
          "    process.bat --regenerate \"output\\<carpeta>\"   (o la tecla e en auto-cdlc.bat)",
          "  To fix it, regenerate one of each group (it gets a new key) and copy its new .psarc:\n"
          "    process.bat --regenerate \"output\\<folder>\"   (or key e in auto-cdlc.bat)"))


def poner_autor(ruta):
    """Writes the package's author in a project that doesn't have one (roadmap Q7): without it cdlc-pack writes its own
    default, the program's old name. An author put by hand (DLC Builder) stays. Returns True if it wrote it."""
    import json
    try:
        pr = json.loads(Path(ruta).read_text(encoding="utf-8-sig"))
        if pr.get("Author"):
            return False
        pr = {"Version": pr.pop("Version", "1"), "Author": AUTOR_PSARC, **{k: v for k, v in pr.items() if k != "Author"}}
        Path(ruta).write_text(json.dumps(pr, ensure_ascii=False, indent=2), encoding="utf-8")
        return True
    except Exception:
        return False                    # a project that can't be read: cdlc-pack says why


def escribir_proyecto(ruta, meta, xml, ogg, preview, inicio_preview, portada, cuerdas, cents, pua, tono=None,
                      xml_simple=None, xml_letra=None, velocidad=None):
    import json, uuid, zlib
    clave = clave_dlc(ruta, meta)
    semilla = zlib.crc32(clave.encode())
    offsets = afinacion_bajo6([c - base for c, base in zip(cuerdas, [28, 33, 38, 43])])
    proyecto = {
        "Version": "1",
        "Author": AUTOR_PSARC,
        "DLCKey": clave,
        "ArtistName": {"Value": meta["artista"], "SortValue": orden_artista(meta["artista"])},
        "Title": {"Value": meta["titulo"], "SortValue": a_ascii(meta["titulo"])},
        "AlbumName": {"Value": meta["album"], "SortValue": a_ascii(meta["album"])},
        "Year": int(meta["year"]),
        "AlbumArtFile": Path(portada).name,
        "AudioFile": {"Path": Path(ogg).name, "Volume": volumen_rocksmith(ogg)},
        "AudioPreviewFile": {"Path": Path(preview).name, "Volume": volumen_rocksmith(preview)},
        "AudioPreviewStartTime": round(inicio_preview, 3),
        "Arrangements": [{
            "Case": "Instrumental",
            "Fields": [{
                "XML": Path(xml).name,
                "Name": 3, "RouteMask": 4, "Priority": 0, "ScrollSpeed": velocidad or VELOCIDAD_SCROLL,
                "BassPicked": bool(pua),
                "Tuning": offsets,
                "TuningPitch": round(440 * 2 ** (cents / 1200), 2),
                "BaseTone": "bass", "Tones": [],
                "MasterID": int(semilla % 2_000_000_000) + 1,
                "PersistentID": str(uuid.UUID(int=(semilla << 96) | (semilla << 32) | 0xC0FFEE)),
            }],
        }],
        "Tones": [tono or TONO_BAJO],
    }
    bajo = proyecto["Arrangements"][0]["Fields"][0]
    if xml_simple:
        # arreglo alternativo ("Alt. Bass" en el juego): mismos datos, otro XML, otros identificadores
        s2 = zlib.crc32((clave + "simple").encode())
        proyecto["Arrangements"].append({"Case": "Instrumental", "Fields": [{
            **bajo, "XML": Path(xml_simple).name, "Priority": 1,
            "MasterID": int(s2 % 2_000_000_000) + 1,
            "PersistentID": str(uuid.UUID(int=(s2 << 96) | (s2 << 32) | 0xC0FFEE))}]})
    if xml_letra:
        s3 = zlib.crc32((clave + "letra").encode())
        proyecto["Arrangements"].append({"Case": "Vocals", "Fields": [{
            "XML": Path(xml_letra).name, "Japanese": False, "CustomFont": None,
            "MasterID": int(s3 % 2_000_000_000) + 1,
            "PersistentID": str(uuid.UUID(int=(s3 << 96) | (s3 << 32) | 0xC0FFEE))}]})
    Path(ruta).write_text(json.dumps(proyecto, ensure_ascii=False, indent=2), encoding="utf-8")
    return proyecto


# ---------------- guitar (roadmap G0) ----------------
# The guitar goes in the same .psarc as the bass, as a Combo arrangement (chords where the guitar strums, notes
# where it plays a line), so two players can pick bass and guitar. G0 is only the plumbing: a hand-made test part
# (--regenerate "output\..." --guitar test) laid on the song's own bars, to check in the game that cdlc-pack's
# guitar arrangements load and play: chords repeated inside one hand shape, an arpeggio and a single-note line.
# The real guitar parts come with G1 (chords) and G2 (single-note parts).
SUFIJO_GUITARRA = "_guitar_RS2.xml"
TONO_GUITARRA = {   # clean guitar tone (Rush - The Spirit of Radio, from DLC Builder's official tone database)
    "GearList": {
        "Rack1": {"Type": "Racks", "KnobValues": {
            "Rack_StudioEQ_BassFreq": 265, "Rack_StudioEQ_HiMidFreq": 1.4, "Rack_StudioEQ_TrebleFreq": 3.2,
            "Rack_StudioEQ_LoMidFreq": 500, "Rack_StudioEQ_Treble": 3.5, "Rack_StudioEQ_LoMidQ": 0,
            "Rack_StudioEQ_Bass": 0, "Rack_StudioEQ_HiMid": -0.5, "Rack_StudioEQ_LoMid": -5.5, "Rack_StudioEQ_HiMidQ": 1},
            "Key": "Rack_StudioEQ"},
        "Rack2": {"Type": "Racks", "KnobValues": {
            "Rack_StudioChorus_LoFilter": 13, "Rack_StudioChorus_Mix": 31, "Rack_StudioChorus_Depth": 88,
            "Rack_StudioChorus_HiFilter": 35, "Rack_StudioChorus_Delay": 40, "Rack_StudioChorus_Rate": 0.4,
            "Rack_StudioChorus_Stereo": 61}, "Key": "Rack_StudioChorus", "Category": "30788"},
        "Amp": {"Type": "Amps", "KnobValues": {"Amp_GB50_Gain": 1, "Amp_GB50_Mid": 68, "Amp_GB50_Pres": 79,
                                               "Amp_GB50_Bass": 40, "Amp_GB50_Treble": 76}, "Key": "Amp_GB50"},
        "Cabinet": {"Type": "Cabinets", "KnobValues": {}, "Key": "Cab_GB412CMKI_57_Edge"},
    },
    "ToneDescriptors": ["$[35720]CLEAN"],
    "NameSeparator": " - ", "IsCustom": True, "Volume": "-19.500", "Key": "guitar", "Name": "guitar",
}
# chord shapes of the test part: frets and fingers per string (0 = low E ... 5 = high E; -1 = not played)
ACORDES_PRUEBA = [
    ("G", "G", [3, 2, 0, 0, 0, 3], [2, 1, -1, -1, -1, 3]),
    ("C", "C", [-1, 3, 2, 0, 1, 0], [-1, 3, 2, -1, 1, -1]),
    ("Am", "Am-arp", [-1, 0, 2, 2, 1, 0], [-1, -1, 2, 3, 1, -1]),   # "-arp": the game draws it as an arpeggio
]
LINEA_PRUEBA = [(0, 5), (0, 8), (1, 5), (1, 7), (2, 5), (2, 7), (3, 5), (3, 7)]   # A minor pentatonic, 5th position


def afinacion_bajo6(offsets_bajo):
    """The 6 tuning offsets of a bass arrangement: the 4 strings, and strings 5 and 6 like the 4th (G). Rocksmith
    names the tuning by matching all 6 against its list, so D standard written as -2 -2 -2 -2 0 0 showed no name;
    DLC Builder does the same when it imports a bass XML."""
    o = [int(x) for x in list(offsets_bajo)[:4]]
    o += [0] * (4 - len(o))
    return o + [o[3], o[3]]


def afinacion_con_nombre(carpeta, proyecto_path):
    """Songs written before afinacion_bajo6: strings 5 and 6 of the bass tuning set like the 4th in the bass XMLs and
    in the project's bass arrangements, so the game shows the tuning's name and groups the song with it. Only the
    tuning changes (no notes, no IDs). True if anything was changed."""
    import json, re
    cambiado = False
    for xml in sorted(Path(carpeta).glob("*_bass*_RS2.xml")):
        texto = xml.read_text(encoding="utf-8")
        m = re.search(r"<tuning\b([^>]*?)/>", texto)
        if not m:
            continue
        off = dict(re.findall(r'string(\d)="(-?\d+)"', m.group(1)))
        if not all(str(i) in off for i in range(4)):
            continue
        bien = afinacion_bajo6([off[str(i)] for i in range(4)])
        if [int(off.get(str(i), 0)) for i in range(6)] != bien:
            nueva = "<tuning " + " ".join(f'string{i}="{o}"' for i, o in enumerate(bien)) + " />"
            xml.write_text(texto[:m.start()] + nueva + texto[m.end():], encoding="utf-8")
            cambiado = True
    try:
        datos = json.loads(Path(proyecto_path).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return cambiado
    tocado = False
    for a in datos.get("Arrangements") or []:
        for f in a.get("Fields") or []:
            if f.get("RouteMask") == 4 and isinstance(f.get("Tuning"), list) and len(f["Tuning"]) >= 4:
                bien = afinacion_bajo6(f["Tuning"][:4])
                if f["Tuning"] != bien:
                    f["Tuning"] = bien
                    tocado = True
    if tocado:
        Path(proyecto_path).write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    return cambiado or tocado


def artista_ordenado(carpeta, proyecto_path):
    """Songs written before 1.0.4: "The ..." out of the name the game sorts the artist by, in the project and in the
    arrangement XMLs (orden_artista). Nothing else changes, not even the .psarc's name (compilar_psarc). True if changed."""
    import json
    try:
        datos = json.loads(Path(proyecto_path).read_text(encoding="utf-8-sig"))
        artista = datos["ArtistName"]
        quiere = orden_artista(artista["Value"])
    except (OSError, ValueError, KeyError, TypeError):
        return False
    if not _articulo(artista["Value"]) or artista.get("SortValue") != a_ascii(artista["Value"]):
        return False                       # no "The", already right, or a name somebody chose in DLC Builder
    artista["SortValue"] = quiere
    Path(proyecto_path).write_text(json.dumps(datos, ensure_ascii=False, indent=2), encoding="utf-8")
    for xml in sorted(Path(carpeta).glob("*_RS2.xml")):
        texto = xml.read_text(encoding="utf-8")
        nuevo = re.sub(r"(<artistNameSort>)the\s+(?=\S)", r"\1", texto, count=1, flags=re.I)
        if nuevo != texto:
            xml.write_text(nuevo, encoding="utf-8")
    return True


def afinacion_guitarra(offsets_bajo):
    """A guitar tuned like the bass: the bass's 4 offsets for E A D G, and its G string's for B and E (so Drop D
    stays Drop D and E flat stays E flat)."""
    o = list(offsets_bajo[:4]) + [0] * (4 - len(offsets_bajo[:4]))
    return o + [o[3], o[3]]


def eventos_guitarra_prueba(compases_t):
    """The test part on the song's bars [(start, end, beats in the bar)], a 4-bar cycle: G strummed on every beat
    (one hand shape: the game draws the shape once and repeats it), the same with C, an A minor arpeggio in eighths
    (one hand shape with the arpeggio template) and an A minor pentatonic line in eighths at the 5th fret.
    Returns (chords, notes, hand shapes, anchors): chords (time, template, first in its shape?), notes (time,
    string, fret), hand shapes (template, start, end), anchors (time, fret)."""
    acordes, notas, formas, anclas = [], [], [], []
    am = [(1, 0), (2, 2), (3, 2), (4, 1), (5, 0), (4, 1), (3, 2), (2, 2)]
    for k, (t0, t1, n) in enumerate(compases_t):
        paso = (t1 - t0) / n
        fin = t1 - min(0.05, paso / 4)
        tipo = k % 4
        if tipo in (0, 1):
            anclas.append((t0, 1))
            for b in range(n):
                acordes.append((t0 + b * paso, tipo, b == 0))
            formas.append((tipo, t0, fin))
        elif tipo == 2:
            anclas.append((t0, 1))
            for j in range(2 * n):
                notas.append((t0 + j * paso / 2,) + am[j % len(am)])
            formas.append((2, t0, fin))
        else:
            anclas.append((t0, 5))
            for j in range(2 * n):
                notas.append((t0 + j * paso / 2,) + LINEA_PRUEBA[j % len(LINEA_PRUEBA)])
    return acordes, notas, formas, anclas


def base_xml_guitarra(xml_bajo):
    """The guitar arrangement's skeleton from the song's bass XML: the same beats, bars, sections, phrases and events, so
    it lines up with the bass; Combo, tuned like the bass (afinacion_guitarra), one difficulty level (cdlc-pack, with
    DLC Builder's generator, makes the levels) and no hero levels. Returns (tree, root, bars, beats, offsets): bars
    [(start, end, beats in the bar)] from the first phrase after COUNT to the END phrase, beats [(time, starts a bar)]
    inside that span."""
    import xml.etree.ElementTree as ET
    arbol = ET.parse(xml_bajo)
    raiz = arbol.getroot()
    raiz.find("arrangement").text = "Combo"
    tun = raiz.find("tuning")
    offsets = afinacion_guitarra([int(tun.get(f"string{i}", 0)) for i in range(4)])
    for i, o in enumerate(offsets):
        tun.set(f"string{i}", str(o))
    props = raiz.find("arrangementProperties")
    for k in list(props.attrib):
        props.set(k, "0")
    props.set("represent", "1")
    props.set("standardTuning", str(int(all(o == 0 for o in offsets))))
    props.set("pathRhythm", "1")
    # phrases with one level (the levels come from DLC Builder's generator) and no hero levels
    for ph in raiz.find("phrases"):
        ph.set("maxDifficulty", "0")
    for it in raiz.find("phraseIterations"):
        for h in it.findall("heroLevels"):
            it.remove(h)
        it.text = None       # an empty element with only whitespace inside trips Rocksmith2014.NET's reader
    # the music: from the first phrase after COUNT to the END phrase
    iters = [(float(it.get("time")), int(it.get("phraseId"))) for it in raiz.find("phraseIterations")]
    nombres = [ph.get("name") for ph in raiz.find("phrases")]
    t_musica = iters[1][0] if len(iters) > 1 else iters[0][0]
    t_end = next((t for t, pid in iters if nombres[pid].upper() == "END"), float(raiz.findtext("songLength")))
    beats = [(float(b.get("time")), b.get("measure") not in (None, "-1")) for b in raiz.find("ebeats")]
    inicios = [i for i, (_, m) in enumerate(beats) if m]
    compases_t = []
    for a, b in zip(inicios, inicios[1:]):
        t0, t1 = beats[a][0], beats[b][0]
        if t0 >= t_musica - 1e-3 and t1 <= t_end + 1e-3:
            compases_t.append((t0, t1, b - a))
    dentro = [(t, m) for t, m in beats if t_musica - 1e-3 <= t <= t_end + 1e-3]
    return arbol, raiz, compases_t, dentro, offsets


def rellenar_xml_guitarra(arbol, raiz, ruta, plantillas, acordes, notas, formas, anclas):
    """Writes the guitar music into the skeleton of base_xml_guitarra and saves it. plantillas [(chordName,
    displayName, frets[6], fingers[6])] (-1 = not played / no finger), acordes [(time, template, first in its hand
    shape?)], notas [(time, string, fret)], formas [(template, start, end)], anclas [(time, fret)]."""
    import xml.etree.ElementTree as ET
    ct = raiz.find("chordTemplates")
    for c in list(ct):
        ct.remove(c)
    for nombre, mostrar, trastes, dedos in plantillas:
        e = ET.SubElement(ct, "chordTemplate", chordName=nombre, displayName=mostrar)
        for i in range(6):
            if dedos[i] >= 0:
                e.set(f"finger{i}", str(dedos[i]))
            if trastes[i] >= 0:
                e.set(f"fret{i}", str(trastes[i]))
    ct.set("count", str(len(plantillas)))
    niveles = raiz.find("levels")
    for nv in list(niveles):
        niveles.remove(nv)
    niveles.set("count", "1")
    nivel = ET.SubElement(niveles, "level", difficulty="0")
    en = ET.SubElement(nivel, "notes", count=str(len(notas)))
    for t, cuerda, traste in notas:
        ET.SubElement(en, "note", time=f"{t:.3f}", string=str(cuerda), fret=str(traste))
    ec = ET.SubElement(nivel, "chords", count=str(len(acordes)))
    for t, cid, primero in acordes:
        c = ET.SubElement(ec, "chord", time=f"{t:.3f}", chordId=str(cid), strum="down")
        if primero:          # the shape is drawn whole the first time; the repeats inside it are "high density"
            for i, f in enumerate(plantillas[cid][2]):
                if f >= 0:
                    ET.SubElement(c, "chordNote", time=f"{t:.3f}", string=str(i), fret=str(f))
        else:
            c.set("highDensity", "1")
    ET.SubElement(nivel, "fretHandMutes", count="0")
    ea = ET.SubElement(nivel, "anchors", count=str(len(anclas)))
    for t, f in anclas:
        ET.SubElement(ea, "anchor", time=f"{t:.3f}", fret=str(f), width="4.000")
    eh = ET.SubElement(nivel, "handShapes", count=str(len(formas)))
    for cid, t0, t1 in formas:
        ET.SubElement(eh, "handShape", chordId=str(cid), startTime=f"{t0:.3f}", endTime=f"{t1:.3f}")
    ET.indent(arbol, "  ")
    arbol.write(ruta, encoding="UTF-8", xml_declaration=True)


def escribir_xml_guitarra_prueba(xml_bajo, ruta):
    """Writes the guitar test arrangement (Combo, G0) from the song's bass XML. Returns the number of chords, notes
    and hand shapes written."""
    arbol, raiz, compases_t, _, _ = base_xml_guitarra(xml_bajo)
    raiz.find("arrangementProperties").set("openChords", "1")
    acordes, notas, formas, anclas = eventos_guitarra_prueba(compases_t)
    rellenar_xml_guitarra(arbol, raiz, ruta, ACORDES_PRUEBA, acordes, notas, formas, anclas)
    return {"acordes": len(acordes), "notas": len(notas), "formas": len(formas), "compases": len(compases_t)}


def arreglo_guitarra(proyecto):
    """The project's guitar arrangement (its Fields dict), or None."""
    for a in proyecto.get("Arrangements", []):
        if a["Case"] == "Instrumental" and a["Fields"][0].get("RouteMask", 4) != 4:
            return a["Fields"][0]
    return None


def nombre_tono_guitarra(modo):
    """The guitar tone's name, the one text of the guitar arrangement the game can show (the arrangement's own name is
    fixed: Combo on the Rhythm path). The accompaniment says it is experimental there too (roadmap G5, H11, 18-12-2026);
    its key ("guitar"), the arrangement order, the DLC key and the .psarc name don't change."""
    if modo == "chords":
        return T("Acompañamiento (experimental)", "Accompaniment (experimental)")
    if modo == "muscriptor":
        return T("Guitarra MuScriptor (experimental)", "MuScriptor guitar (experimental)")
    return TONO_GUITARRA["Name"]


def poner_guitarra(proyecto_path, quitar=False, modo="test"):
    """Adds the guitar arrangement to a processed song's project (rewriting its XML from the bass XML) or, with
    quitar, removes it. modo: "test", the hand-made test part (G0), or "chords", madmom's chords with the G1 rules.
    Called again by every regeneration while the song has a guitar XML, since the bass project is written from
    scratch. Returns the counts of the written XML, or None."""
    import json, zlib
    proyecto_path = Path(proyecto_path)
    carpeta, nombre = proyecto_path.parent, proyecto_path.stem
    xml_g = carpeta / f"{nombre}{SUFIJO_GUITARRA}"
    pr = json.loads(proyecto_path.read_text(encoding="utf-8"))
    pr["Arrangements"] = [a for a in pr["Arrangements"]
                          if not (a["Case"] == "Instrumental" and a["Fields"][0].get("RouteMask", 4) != 4)]
    pr["Tones"] = [t for t in pr["Tones"] if t.get("Key") != TONO_GUITARRA["Key"]]
    cuenta = None
    if quitar:
        if xml_g.exists():
            xml_g.unlink()
        if (carpeta / SUFIJO_ACORDES).exists():
            _anotar_modo_guitarra(carpeta, None)
    else:
        bajo = next(a["Fields"][0] for a in pr["Arrangements"] if a["Case"] == "Instrumental")
        if modo == "chords":
            cuenta = escribir_xml_guitarra_acordes(carpeta / bajo["XML"], xml_g, carpeta, nombre)
        elif modo == "muscriptor":
            cuenta = escribir_xml_guitarra_muscriptor(carpeta / bajo["XML"], xml_g, carpeta, nombre)
        else:
            cuenta = escribir_xml_guitarra_prueba(carpeta / bajo["XML"], xml_g)
        if modo in ("chords", "muscriptor") or (carpeta / SUFIJO_ACORDES).exists():
            _anotar_modo_guitarra(carpeta, modo)
        s = zlib.crc32((pr["DLCKey"] + "guitarra").encode())
        _, pid = _ids(pr["DLCKey"] + "guitarra")
        guitarra = {**bajo, "XML": xml_g.name, "Name": 1, "RouteMask": 2, "Priority": 0, "BassPicked": False,
                    "Tuning": afinacion_guitarra(bajo["Tuning"]), "BaseTone": TONO_GUITARRA["Key"], "Tones": [],
                    "MasterID": int(s % 2_000_000_000) + 1, "PersistentID": pid}
        # after the bass arrangements, before the lyrics
        i = max(k for k, a in enumerate(pr["Arrangements"]) if a["Case"] == "Instrumental") + 1
        pr["Arrangements"].insert(i, {"Case": "Instrumental", "Fields": [guitarra]})
        pr["Tones"].append({**TONO_GUITARRA, "Name": nombre_tono_guitarra(modo)})
    proyecto_path.write_text(json.dumps(pr, ensure_ascii=False, indent=2), encoding="utf-8")
    return cuenta


def comprobar_guitarra(proyecto_path):
    """DLC Builder's checks that matter for the guitar arrangement (the bass ones are in comprobar_dlc_builder)."""
    import json, xml.etree.ElementTree as ET
    problemas = []
    pr = json.loads(Path(proyecto_path).read_text(encoding="utf-8"))
    g = arreglo_guitarra(pr)
    if g is None:
        return problemas
    base = Path(proyecto_path).parent
    if g["BaseTone"] not in {t["Key"] for t in pr["Tones"]}:
        problemas.append(T("guitarra: el tono base no existe", "guitar: the base tone doesn't exist"))
    if not (base / g["XML"]).exists():
        return problemas + [T(f"guitarra: falta {g['XML']}", f"guitar: {g['XML']} is missing")]
    raiz = ET.parse(base / g["XML"]).getroot()
    nivel = raiz.find("levels")[0]
    n_ct = len(raiz.find("chordTemplates"))
    if any(not 0 <= int(c.get("chordId")) < n_ct for c in nivel.find("chords")):
        problemas.append(T("guitarra: acorde sin plantilla", "guitar: chord without a template"))
    if any(not 0 <= int(h.get("chordId")) < n_ct for h in nivel.find("handShapes")):
        problemas.append(T("guitarra: forma sin plantilla", "guitar: hand shape without a template"))
    if any(not 0 <= int(n.get("string")) <= 5 for n in nivel.find("notes")):
        problemas.append(T("guitarra: cuerda fuera de la guitarra de 6", "guitar: string outside a 6-string guitar"))
    formas = [(float(h.get("startTime")), float(h.get("endTime"))) for h in nivel.find("handShapes")]
    if any(t0 + 1e-4 < float(a.get("time")) < t1 - 1e-4 for a in nivel.find("anchors") for t0, t1 in formas):
        problemas.append(T("guitarra: cambio de posición dentro de una forma", "guitar: anchor inside a hand shape"))
    fin = float(raiz.findtext("songLength"))
    if any(float(e.get("time")) >= fin for e in list(nivel.find("notes")) + list(nivel.find("chords"))):
        problemas.append(T("guitarra: notas más allá del final", "guitar: notes after the end"))
    return problemas


# ---------------- guitar chords (roadmap G1, step 1; since C1 the "guitar accompaniment") ----------------
# Roadmap C1 (13-12-2026): after the bench showed that the rules below don't help and the chord kind stays at ~42 %,
# this is offered as an experimental *guitar accompaniment* (guitar_accompaniment in config.txt, --guitar
# accompaniment for a batch or with --regenerate; "chords" is the old name), not as a transcription of the guitar.
# --regenerate "output\..." --guitar chords: madmom's chord recognizer (CNN features + CRF, major/minor, already a
# dependency) on the song's mix, put on the song's beat grid (the bass XML's beats: one chord per beat, the one that
# covers most of it), then two rules on top (G1_PARAMS) and real chord shapes, written as the Combo arrangement in the
# same .psarc. Experimental and off by default: only with --regenerate. The single-note parts (riffs, melodies, solos)
# are G2: the beats this step gives to single notes get nothing yet.
#
# The two rules and the results that keep them on were written on 12-12-2026, BEFORE any bench data (roadmap, G1):
#  1. Fifth against triad. madmom only knows major and minor, and 49 % of the official chord beats are fifths or
#     "other". A run of the same chord (consecutive beats) becomes a fifth (root and fifth, power chord) when the song
#     is distorted (rasgos_saturacion on the whole mix: highs 800-5000 Hz against lows 40-300 Hz, 'agudos_vs_graves_db'
#     >= saturada_db) and the run's third is weak: in the chroma of the guitar register (C3-C7) averaged over the run,
#     max(minor third, major third) / max(root, fifth) < tercera_max. A distorted power chord makes its own major third
#     (the root's 5th harmonic), so the threshold is not 0.
#     Stays on if, on the bench (songs with chords on 20 %+ of their beats), the pooled ch_type gains >= 5 points over
#     madmom as it is on the same grid, at most 10 % of the major/minor beats madmom got right are lost, and no such song
#     loses more than 10 points of ch_type.
#  2. Chord or single notes per beat. Two measures from the same chroma, for each beat: 'ajuste', the share of the
#     beat's chroma on the chord's tones (root, the chord's third, fifth; random notes give about 25 %), and 'cambio',
#     the mean change of the chroma between frames 4 apart (~93 ms) inside the beat (1 - cosine; a held chord changes
#     little, a line of notes changes with every note). Both are smoothed as the median of the beat's bar. The beat is
#     single notes (no chord written) when ajuste < ajuste_min or cambio > cambio_max. cambio_max was first 0.25; the
#     synthetic case (desarrollo/pruebas/acordes.py, before any bench data) showed the measure's scale is smaller (held
#     chords 0.03-0.06, a line of eighths 0.04-0.17, median 0.13), so it went to 0.08; 0.25 stays as a bench variant.
#     Stays on if, on top of rule 1 (as decided), the pooled ch_prec gains >= 10 points, the pooled ch_type loses at
#     most 3 points, and the F of the two (pooled) goes up.
# Measured on 12-12-2026 (banco.py chordrules on the 0.9.2-b3 run, 17 gate songs): both rules fail their criteria and
# are OFF ("quintas" and "notas" False; their thresholds stay for the bench). Rule 1: ch_type 42.2 -> 41.2 (-0.9), 6.7 %
# of madmom's right major/minor beats lost, Ramones -10.8; the mix's 'agudos_vs_graves_db' is -11.4 to +0.5 dB in all 20
# songs (every master counts as distorted). Rule 2: ch_prec +18.4 but ch_type -38.4 (it took 7,355 of 7,778 chords).
#
# Roadmap G5, phase E1 (18-12-2026): three more rules, written BEFORE any bench data, all OFF here until the bench
# measures them (banco.py chordrules, variants H7, H7+H6, H7+H6+H1). Strong beats: the first beat of every bar and, in
# a bar of an even number of 4 or more beats, its middle beat (4/4: beats 1 and 3; 3/4 and 5/4: only beat 1). A
# "half bar" is a strong beat and the beats up to the next strong beat.
#  H7 "bajo", the bass guides the root. The bass note of a beat (bajo_por_pulso, from our own transcription in
#     analisis.json) is the note attacked on the beat (within an eighth of the beat), else the note that still sounds
#     across it; else none. For each half bar with madmom's chord e on its strong beat and bass pitch class p there:
#     - nothing changes when e is no chord (H7 never adds a chord), when the bass has no note on the strong beat (it
#       rests or plays only off the beat), or when p is e's root, third or fifth (an inversion such as C/E stays C:
#       the official chord is still C, ch_type leaves the inversion aside);
#     - otherwise the root becomes p on every beat of the half bar that madmom gave e (beats where madmom changes to
#       another chord keep it), and the kind comes from the half bar's chroma: minor if the minor third of p is
#       stronger than its major third, else major.
#  H6 "quinta_dudosa", a fifth on the doubtful beats (on top of H7; judged with ch_compat, never with ch_type, because a
#     fifth is compatible with major and minor). Per run of the same chord (consecutive beats), on the run's mean
#     chroma: the run is doubtful when its third is weak (max(minor 3rd, major 3rd) / max(root, fifth) < tercera_max,
#     0.35, as rule 1 but with no distortion condition) or when the two thirds are close (the weaker one >= tercera_par
#     x the stronger, 0.75: major or minor can't be told). A doubtful run becomes a fifth (root and fifth).
#  H1 "ritmo_armonico", harmonic rhythm (only as a variant to measure): every half bar takes the label held by most of
#     its beats (no chord counts as a label; a tie goes to the strong beat's), so chords change only on a strong beat;
#     then a chord that lasts one beat (bars of odd length) joins the chord before it (the one after it at the start).
# The decision for phase E1, written before the data: a variant passes E1's gate when the median per song of our
# chord changes per bar is within +-30 % of the official one (H2, chg_bar) and the pooled ch_compat loses at most 1
# point against madmom as it is. Of H7 and H7+H6 that pass, the winner is the one with the higher ch_compat (H7+H6 only
# if it is higher than H7's); H1 is measured, not chosen. Validation (rule 6) must move the same way. The winner goes
# on here only after that measure.
G1_PARAMS = {"saturada_db": -14.0, "tercera_max": 0.35, "quinta_por": "tramo", "quintas": False,
             "ajuste_min": 0.45, "cambio_max": 0.08, "suavizar": "compas", "notas": False,
             "bajo": False, "bajo_cada_pulso": False, "bajo_sostenida": True, "bajo_tipo": "croma",
             "bajo_notas_acorde": False,
             "quinta_dudosa": False, "tercera_par": 0.75,
             "ritmo_armonico": False}
G1_FMIN = 130.81            # C3: the chroma of the guitar register leaves most of the bass's fundamentals out
G1_OCTAVAS = 4
G1_HOP = 512                # at 22050 Hz: 23 ms
G1_SALTO = 4                # frames apart for 'cambio' (~93 ms)
SUFIJO_ACORDES = "acordes.json"
NOMBRES_NOTA_G = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]


def acordes_madmom_cnn(audio):
    """[(start, end, (root, 'maj'|'min') or None)] from madmom's CNN chord recognizer (the best variant of the bench's
    baseline, 12-12-2026). madmom reads .wav by itself but needs ffmpeg in the PATH for anything else, so the audio goes
    through our ffmpeg to a 44.1 kHz mono .wav first."""
    from madmom.features.chords import CNNChordFeatureProcessor, CRFChordRecognitionProcessor
    tmp = Path(tempfile.mkdtemp(prefix="auto-cdlc-acordes-"))
    try:
        wav = tmp / "mezcla.wav"
        ffmpeg("-i", str(audio), "-ac", "1", "-ar", "44100", "-c:a", "pcm_s16le", str(wav))
        seg = CRFChordRecognitionProcessor()(CNNChordFeatureProcessor()(str(wav)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out = []
    for ini, fin, lab in seg:
        e = None
        if lab not in ("N", "X") and ":" in lab:
            raiz, q = lab.split(":")
            raiz = {"Db": "C#", "Eb": "D#", "Gb": "F#", "Ab": "G#", "Bb": "A#"}.get(raiz, raiz)
            e = (NOMBRES_NOTA_G.index(raiz), "min" if q.startswith("min") else "maj")
        out.append((round(float(ini), 4), round(float(fin), 4), e))
    return out


def acorde_por_pulso(segmentos, beats):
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


def croma_guitarra(y, sr):
    """Chroma (magnitudes, not normalized) of the guitar register, G1_OCTAVAS octaves from G1_FMIN, one frame every
    G1_HOP samples. Returns (chroma 12 x frames, frame times)."""
    import librosa
    C = np.abs(librosa.cqt(y, sr=sr, hop_length=G1_HOP, fmin=G1_FMIN, n_bins=12 * 3 * G1_OCTAVAS, bins_per_octave=36))
    # fold the 3 bins per semitone and the octaves into 12 pitch classes, starting at C
    C = C.reshape(G1_OCTAVAS * 12, 3, -1).sum(1)
    croma = C.reshape(G1_OCTAVAS, 12, -1).sum(0)
    return croma, librosa.frames_to_time(np.arange(croma.shape[1]), sr=sr, hop_length=G1_HOP)


def rasgos_acordes(y, sr, beats, etiquetas):
    """What the G1 rules look at, for each beat [beats[i], beats[i+1]) with the chord etiquetas[i] (or None):
    'croma' (12 values, the beat's mean chroma), 'ajuste' and 'cambio' (see the block comment), and for the song
    'saturacion' (rasgos_saturacion's measures on the whole mix)."""
    croma, tt = croma_guitarra(y, sr)
    por_pulso = []
    for (a, b), e in zip(zip(beats[:-1], beats[1:]), etiquetas):
        i0, i1 = np.searchsorted(tt, a), np.searchsorted(tt, b)
        bloque = croma[:, i0:max(i1, i0 + 1)]
        media = bloque.mean(1) if bloque.size else np.zeros(12)
        ajuste = None
        if e is not None and media.sum() > 0:
            r = e[0]
            tonos = {r, (r + (3 if e[1] == "min" else 4)) % 12, (r + 7) % 12}
            ajuste = float(sum(media[k] for k in tonos) / media.sum())
        cambio = None
        if bloque.shape[1] > G1_SALTO:
            n = bloque / (np.linalg.norm(bloque, axis=0, keepdims=True) + 1e-12)
            cambio = float(np.mean(1 - (n[:, G1_SALTO:] * n[:, :-G1_SALTO]).sum(0)))
        por_pulso.append({"croma": [round(float(x), 5) for x in media],
                          "ajuste": None if ajuste is None else round(ajuste, 4),
                          "cambio": None if cambio is None else round(cambio, 4)})
    return {"pulsos": por_pulso, "saturacion": rasgos_saturacion_senal(y, sr)}


def rasgos_saturacion_senal(y, sr):
    """rasgos_saturacion on a signal already loaded (the whole mix, for the guitar)."""
    if sr != 22050:
        import librosa
        y = librosa.resample(y, orig_sr=sr, target_sr=22050)
    return rasgos_saturacion(y=y)


def tercera_relativa(croma):
    """max(minor third, major third) / max(root, fifth) of a chroma for each possible root (12 values)."""
    c = np.asarray(croma, dtype=float)
    return [float(max(c[(r + 3) % 12], c[(r + 4) % 12]) / (max(c[r], c[(r + 7) % 12]) + 1e-12)) for r in range(12)]


def tiempos_fuertes(compas_de_pulso):
    """True for each strong beat (see the E1 block above G1_PARAMS): the first beat of every bar and, in a bar of an even
    number of 4 or more beats, its middle beat."""
    n = len(compas_de_pulso)
    fuerte = [False] * n
    k = 0
    while k < n:
        j = k
        while j + 1 < n and compas_de_pulso[j + 1] == compas_de_pulso[k]:
            j += 1
        largo = j - k + 1
        fuerte[k] = True
        if largo >= 4 and largo % 2 == 0:
            fuerte[k + largo // 2] = True
        k = j + 1
    return fuerte


def medios_compases(fuerte, cada_pulso=False):
    """[(first beat, last beat)] of each half bar: a strong beat and the beats up to the next strong beat (every beat on
    its own with cada_pulso)."""
    n = len(fuerte)
    if cada_pulso:
        return [(k, k) for k in range(n)]
    inicios = [k for k in range(n) if fuerte[k]] or [0]
    if inicios[0] != 0:
        inicios = [0] + inicios
    return [(a, (inicios[i + 1] - 1) if i + 1 < len(inicios) else n - 1) for i, a in enumerate(inicios)]


def notas_bajo_de_analisis(an, restar_pad=False):
    """Our bass notes from a song's analisis.json, with the viewer's corrections: [(start, end, pitch class)] in the
    arrangement's time (the bass XML's), or in song time with restar_pad. Dead notes (B3) are left out."""
    compases = [tuple(c) for c in an["compases"]]
    tab, tec, _ = aplicar_correcciones([tuple(x) for x in an["tab"]], compases, an.get("correcciones") or {},
                                       {int(k): v for k, v in (an.get("tecnicas") or {}).items()})
    completo = np.array(an["completo"])
    pad = float(an.get("pad") or 0.0) if restar_pad else 0.0
    out = []
    for x in tab:
        s0, s1, midi = int(x[0]), int(x[1]), int(x[2])
        if (tec.get(s0) or {}).get("mute"):
            continue
        out.append((tiempo_de_slot(completo, s0) - pad, tiempo_de_slot(completo, max(s1, s0 + 1)) - pad, midi % 12))
    return sorted(out)


def bajo_por_pulso(notas, beats, sostenida=True):
    """The bass pitch class of each beat [beats[i], beats[i+1]) (H7): the note attacked on the beat (start within an
    eighth of a beat of it), else, with sostenida, the note that still sounds across it (started before, ends more than
    an eighth after the beat); else None. notas [(start, end, pitch class)] in the beats' time."""
    import bisect
    inicios = [a for a, _, _ in notas]
    out = []
    for a, b in zip(beats[:-1], beats[1:]):
        tol = (b - a) / 8
        i = bisect.bisect_left(inicios, a - tol)
        golpe = [x for x in notas[i:i + 4] if abs(x[0] - a) <= tol]
        if golpe:
            out.append(min(golpe, key=lambda x: abs(x[0] - a))[2])
            continue
        sonando = [x for x in notas[max(0, i - 4):i] if x[0] < a and x[1] > a + tol] if sostenida else []
        out.append(sonando[-1][2] if sonando else None)
    return out


def _tipo_por_croma(croma, r):
    """'min' if the minor third of root r is stronger than its major third in a chroma, else 'maj'."""
    return "min" if croma[(r + 3) % 12] > croma[(r + 4) % 12] else "maj"


def decidir_acordes(etiquetas, rasgos, compas_de_pulso, params=None, bajo=None):
    """The G1 rules on madmom's chord per beat. etiquetas [(root, 'maj'|'min') or None] per beat, rasgos from
    rasgos_acordes, compas_de_pulso [bar number of each beat], bajo [bass pitch class or None per beat] (bajo_por_pulso;
    only for H7). Returns (labels per beat: (root, 'maj'|'min'|'5') or None, counts)."""
    p = {**G1_PARAMS, **(params or {})}
    n = len(etiquetas)
    out = list(etiquetas)
    cuenta = {"pulsos": n, "madmom": sum(e is not None for e in etiquetas), "quintas_pulsos": 0, "notas": 0,
              "bajo_cambia": 0, "bajo_igual": 0, "bajo_sin_nota": 0, "quinta_dudosa": 0, "ritmo_cambia": 0}
    pulsos = rasgos["pulsos"]
    fuerte = tiempos_fuertes(compas_de_pulso)
    # H7: the bass note on the strong beat rules the root of its half bar (see the E1 block above G1_PARAMS)
    if p["bajo"] and bajo is not None:
        for k0, k1 in medios_compases(fuerte, p["bajo_cada_pulso"]):
            e, b0 = etiquetas[k0], bajo[k0]
            if e is None:
                continue
            if b0 is None:
                cuenta["bajo_sin_nota"] += 1
                continue
            tonos = {e[0]} if p["bajo_notas_acorde"] else {e[0], (e[0] + (3 if e[1] == "min" else 4)) % 12,
                                                            (e[0] + 7) % 12}
            if b0 in tonos:
                cuenta["bajo_igual"] += 1
                continue
            ks = [k for k in range(k0, k1 + 1) if etiquetas[k] == e]
            if p["bajo_tipo"] == "madmom":
                tipo = e[1]
            else:
                tipo = _tipo_por_croma(np.mean([pulsos[k]["croma"] for k in ks], axis=0), b0)
            for k in ks:
                out[k] = (b0, tipo)
            cuenta["bajo_cambia"] += 1
    # 1. fifth against triad, per run of the same chord (quinta_por = "tramo") or per beat ("pulso")
    sat = (rasgos.get("saturacion") or {}).get("agudos_vs_graves_db")
    saturada = p["saturada_db"] is None or (sat is not None and sat >= p["saturada_db"])
    if p["quintas"] and saturada:
        i = 0
        while i < n:
            j = i
            while p["quinta_por"] == "tramo" and j + 1 < n and etiquetas[j + 1] == etiquetas[i]:
                j += 1
            e = etiquetas[i]
            if e is not None:
                c = np.mean([pulsos[k]["croma"] for k in range(i, j + 1)], axis=0)
                if tercera_relativa(c)[e[0]] < p["tercera_max"]:
                    for k in range(i, j + 1):
                        out[k] = (e[0], "5")
                    cuenta["quintas_pulsos"] += j - i + 1
            i = j + 1
    # H6: a fifth on the doubtful runs (weak third, or the two thirds too close to tell major from minor)
    if p["quinta_dudosa"]:
        i = 0
        while i < n:
            j = i
            while j + 1 < n and out[j + 1] == out[i]:
                j += 1
            e = out[i]
            if e is not None and e[1] in ("maj", "min"):
                c = np.mean([pulsos[k]["croma"] for k in range(i, j + 1)], axis=0)
                r = e[0]
                menor, mayor = c[(r + 3) % 12], c[(r + 4) % 12]
                debil = max(menor, mayor) / (max(c[r], c[(r + 7) % 12]) + 1e-12) < p["tercera_max"]
                par = max(menor, mayor) > 0 and min(menor, mayor) >= p["tercera_par"] * max(menor, mayor)
                if debil or par:
                    for k in range(i, j + 1):
                        out[k] = (r, "5")
                    cuenta["quinta_dudosa"] += j - i + 1
            i = j + 1
    # 2. chord or single notes per beat, smoothed over the beat's bar (or not, or over two bars)
    if p["notas"]:
        def suave(clave):
            v = [pulsos[k][clave] for k in range(n)]
            if p["suavizar"] in (None, "pulso"):
                return v
            ancho = 2 if p["suavizar"] == "dos_compases" else 1
            grupos = {}
            for k in range(n):
                if v[k] is not None:
                    grupos.setdefault(compas_de_pulso[k] // ancho, []).append(v[k])
            return [float(np.median(grupos[compas_de_pulso[k] // ancho])) if compas_de_pulso[k] // ancho in grupos
                    else None for k in range(n)]
        aj, ca = suave("ajuste"), suave("cambio")
        for k in range(n):
            if out[k] is None:
                continue
            if (p["ajuste_min"] is not None and aj[k] is not None and aj[k] < p["ajuste_min"]) or \
                    (p["cambio_max"] is not None and ca[k] is not None and ca[k] > p["cambio_max"]):
                out[k] = None
                cuenta["notas"] += 1
    # H1: harmonic rhythm, chords change only on a strong beat; a one-beat chord joins its neighbour
    if p["ritmo_armonico"]:
        antes = list(out)
        for k0, k1 in medios_compases(fuerte):
            votos = {}
            for k in range(k0, k1 + 1):
                votos[out[k]] = votos.get(out[k], 0) + 1
            mas = max(votos.values())
            gana = out[k0] if votos[out[k0]] == mas else next(out[k] for k in range(k0, k1 + 1) if votos[out[k]] == mas)
            for k in range(k0, k1 + 1):
                out[k] = gana
        k = 0
        while k < n:
            j = k
            while j + 1 < n and out[j + 1] == out[k]:
                j += 1
            if j == k and out[k] is not None:
                if k > 0 and out[k - 1] is not None:
                    out[k] = out[k - 1]
                elif k + 1 < n and out[k + 1] is not None:
                    out[k] = out[k + 1]
            k = j + 1
        cuenta["ritmo_cambia"] = sum(1 for a, b in zip(antes, out) if a != b)
    cuenta["pulsos_acorde"] = sum(e is not None for e in out)
    return out, cuenta


# ---- chord shapes (G1, step 4): open, barre on the 6th string or on the 5th, in the song's tuning
GUITARRA_ABIERTAS = [40, 45, 50, 55, 59, 64]      # E2 A2 D3 G3 B3 E4
# movable shapes: (kind, name, root string, interval from the root on each string or None, fingers in E standard)
FORMAS_MOVILES = [
    ("maj", "cejilla6", 0, [0, 7, 12, 16, 19, 24], [1, 3, 4, 2, 1, 1]),
    ("min", "cejilla6", 0, [0, 7, 12, 15, 19, 24], [1, 3, 4, 1, 1, 1]),
    ("maj", "cejilla5", 1, [None, 0, 7, 12, 16, 19], [-1, 1, 3, 3, 3, 1]),
    ("min", "cejilla5", 1, [None, 0, 7, 12, 15, 19], [-1, 1, 3, 4, 2, 1]),
    ("5", "quinta6", 0, [0, 7, 12, None, None, None], [1, 3, 4, -1, -1, -1]),
    ("5", "quinta5", 1, [None, 0, 7, 12, None, None], [-1, 1, 3, 4, -1, -1]),
]
# open shapes: frets and fingers in E standard; in another tuning they sound what they sound (checked by etiqueta)
FORMAS_ABIERTAS = [
    ([0, 2, 2, 1, 0, 0], [-1, 2, 3, 1, -1, -1]), ([-1, 0, 2, 2, 2, 0], [-1, -1, 1, 2, 3, -1]),
    ([-1, -1, 0, 2, 3, 2], [-1, -1, -1, 1, 3, 2]), ([3, 2, 0, 0, 0, 3], [2, 1, -1, -1, -1, 3]),
    ([-1, 3, 2, 0, 1, 0], [-1, 3, 2, -1, 1, -1]),                                          # E A D G C
    ([0, 2, 2, 0, 0, 0], [-1, 2, 3, -1, -1, -1]), ([-1, 0, 2, 2, 1, 0], [-1, -1, 2, 3, 1, -1]),
    ([-1, -1, 0, 2, 3, 1], [-1, -1, -1, 2, 3, 1]),                                         # Em Am Dm
    ([0, 2, 2, -1, -1, -1], [-1, 1, 2, -1, -1, -1]), ([-1, 0, 2, 2, -1, -1], [-1, -1, 1, 2, -1, -1]),
    ([-1, -1, 0, 2, 3, -1], [-1, -1, -1, 1, 3, -1]), ([0, 0, 0, -1, -1, -1], [-1, -1, -1, -1, -1, -1]),  # E5 A5 D5, drop
]
INTERVALOS_G = {"maj": (0, 4, 7), "min": (0, 3, 7)}


def etiqueta_acorde(alturas):
    """(root, kind, bass) of sounding MIDI pitches as pitch classes: kind 'maj', 'min', '5' (root and fifth only) or
    'other'. The same reading as the guitar bench (banco.py etiqueta_acorde), so what we write reads back as meant."""
    if not alturas:
        return None
    bajo = min(alturas) % 12
    pcs = {p % 12 for p in alturas}
    if len(pcs) == 2:
        a, b = sorted(pcs, key=lambda x: (x - bajo) % 12)
        iv = (b - a) % 12
        if iv in (5, 7):
            return (a if iv == 7 else b, "5", bajo)
        if a == bajo and iv in (3, 4):
            return (a, "min" if iv == 3 else "maj", bajo)
    cand = [(r, q) for r in range(12) for q, ivs in INTERVALOS_G.items() if all((r + i) % 12 in pcs for i in ivs)]
    if cand:
        cand.sort(key=lambda rq: (rq[0] != bajo, len(pcs) - 3, rq[0], rq[1]))
        return (cand[0][0], cand[0][1], bajo)
    return (bajo, "other", bajo)


def dedos_genericos(trastes):
    """Fingers for frets that don't keep a template's E-standard layout (drop tunings): the lowest fret with the index
    (a barre if it holds several strings), then the next fingers by fret; None if more than 4 fingers are needed or
    a finger would be more than one fret behind its place."""
    pisadas = sorted((f, s) for s, f in enumerate(trastes) if f > 0)
    dedos = [-1] * 6
    if not pisadas:
        return dedos
    m = pisadas[0][0]
    siguiente = 2
    for f, s in pisadas:
        if f == m:
            dedos[s] = 1
            continue
        mismos = [x for x in pisadas if x[0] == f]
        if len(mismos) >= 3:                       # a small barre with one finger
            d = max(siguiente, f - m + 1)
            for _, s2 in mismos:
                dedos[s2] = d
            siguiente = d + 1
            if d > 4:
                return None
            continue
        if dedos[s] >= 0:
            continue
        d = max(siguiente, f - m + 1)
        if d > 4:
            return None
        dedos[s] = d
        siguiente = d + 1
    return dedos


def formas_posibles(raiz, tipo, offsets):
    """Shapes that sound (root, kind) on a guitar with these 6 tuning offsets: [(frets, fingers, shape name, base
    fret)], open shapes first. A movable shape is tried with its root on the 6th or 5th string at frets 0-14; it needs
    all frets >= 0 and the fretted ones within 4 frets."""
    abiertas = [b + o for b, o in zip(GUITARRA_ABIERTAS, offsets)]
    out, vistas = [], set()
    for trastes, dedos in FORMAS_ABIERTAS:
        alturas = [abiertas[s] + f for s, f in enumerate(trastes) if f >= 0]
        e = etiqueta_acorde(alturas)
        if e and e[0] == raiz and e[1] == tipo and e[2] == raiz and tuple(trastes) not in vistas:
            if not any(f > 0 for f in trastes) and tipo != "5":
                continue
            vistas.add(tuple(trastes))
            out.append((list(trastes), list(dedos), "abierta", 0))
    for q, nombre, cuerda, ivs, dedos_std in FORMAS_MOVILES:
        if q != tipo:
            continue
        f0 = (raiz - abiertas[cuerda]) % 12
        for f_raiz in (f0, f0 + 12):
            if f_raiz > 14:
                continue
            base = abiertas[cuerda] + f_raiz
            trastes = [-1 if iv is None else base + iv - abiertas[s] for s, iv in enumerate(ivs)]
            if any(iv is not None and f < 0 for iv, f in zip(ivs, trastes)):
                continue
            pisadas = [f for f in trastes if f > 0]
            if pisadas and max(pisadas) - min(pisadas) > 3:
                continue
            if tuple(trastes) in vistas:
                continue
            # the template's fingers if the shape keeps its E-standard layout; else work them out
            std = [-1 if iv is None else GUITARRA_ABIERTAS[cuerda] + ((raiz - GUITARRA_ABIERTAS[cuerda]) % 12)
                   + iv - GUITARRA_ABIERTAS[s] for s, iv in enumerate(ivs)]
            rel = lambda tt: [None if f < 0 else f - min(x for x in tt if x >= 0) for f in tt]
            dedos = list(dedos_std) if rel(std) == rel(trastes) and min(pisadas or [0]) > 0 else dedos_genericos(trastes)
            if dedos is None:
                continue
            dedos = [-1 if f <= 0 else d for f, d in zip(trastes, dedos)]
            e = etiqueta_acorde([abiertas[s] + f for s, f in enumerate(trastes) if f >= 0])
            if not e or e[:2] != (raiz, tipo):
                continue
            vistas.add(tuple(trastes))
            out.append((trastes, dedos, nombre if pisadas else "abierta", min(pisadas) if pisadas else 0))
    return out


def coste_forma(forma):
    trastes, _, nombre, base = forma
    return 0.08 * base + {"abierta": 0.0, "quinta6": 0.1, "quinta5": 0.1}.get(nombre, 0.4)


def elegir_formas(tramos, offsets):
    """One shape for each run of the same chord [(root, kind)], with a Viterbi over the runs: the shape's own cost
    (higher frets and barres cost more, open shapes nothing) and moving the hand between runs (0.15 per fret)."""
    cands = [formas_posibles(r, q, offsets) or [None] for r, q in tramos]
    if not tramos:
        return []
    costes = [[0.0 if f is None else coste_forma(f) for f in cands[0]]]
    atras = [[None] * len(cands[0])]
    for k in range(1, len(tramos)):
        fila, at = [], []
        for f in cands[k]:
            base = 0 if f is None else f[3]
            mejor = min(range(len(cands[k - 1])), key=lambda j: costes[-1][j] + 0.15 * abs(
                base - (0 if cands[k - 1][j] is None else cands[k - 1][j][3])))
            prev = cands[k - 1][mejor]
            fila.append(costes[-1][mejor] + 0.15 * abs(base - (0 if prev is None else prev[3]))
                        + (0.0 if f is None else coste_forma(f)))
            at.append(mejor)
        costes.append(fila)
        atras.append(at)
    j = min(range(len(costes[-1])), key=lambda x: costes[-1][x])
    elegidas = []
    for k in range(len(tramos) - 1, -1, -1):
        elegidas.append(cands[k][j])
        j = atras[k][j] if atras[k][j] is not None else 0
    return elegidas[::-1]


def nombre_acorde_g(raiz, tipo):
    return NOMBRES_NOTA_G[raiz] + {"maj": "", "min": "m", "5": "5"}[tipo]


def eventos_guitarra_acordes(pulsos, etiquetas, offsets):
    """Chords, hand shapes and anchors from one label per beat (None: nothing). pulsos: the beat times, one more than
    etiquetas (the end of the last beat). A strum (down) on every beat with a chord; one hand shape per run of the same
    chord, with its shape (elegir_formas); an anchor at the start of every hand shape. Returns (templates, chords,
    shapes, anchors, counts)."""
    tramos = []
    for k, e in enumerate(etiquetas):
        if e is None:
            continue
        if tramos and tramos[-1][2] == k - 1 and tramos[-1][0] == e:
            tramos[-1][2] = k
        else:
            tramos.append([e, k, k])
    elegidas = elegir_formas([t[0] for t in tramos], offsets)
    plantillas, ids = [], {}
    acordes, formas, anclas = [], [], []
    cuenta = {"tramos": len(tramos), "sin_forma": 0, "abiertas": 0, "cejillas": 0, "quintas": 0}
    for (e, k0, k1), forma in zip(tramos, elegidas):
        if forma is None:
            cuenta["sin_forma"] += 1
            continue
        trastes, dedos, nombre, base = forma
        clave = (e, tuple(trastes))
        if clave not in ids:
            ids[clave] = len(plantillas)
            plantillas.append((nombre_acorde_g(*e), nombre_acorde_g(*e), trastes, dedos))
        cid = ids[clave]
        cuenta["quintas" if e[1] == "5" else "abiertas" if nombre == "abierta" else "cejillas"] += 1
        t0, t1 = pulsos[k0], pulsos[k1 + 1]
        paso = (pulsos[k1 + 1] - pulsos[k1])
        for k in range(k0, k1 + 1):
            acordes.append((pulsos[k], cid, k == k0))
        formas.append((cid, t0, t1 - min(0.05, paso / 4)))
        anclas.append((t0, max(1, base)))
    cuenta["acordes"] = len(acordes)
    cuenta["plantillas"] = len(plantillas)
    return plantillas, acordes, formas, anclas, cuenta


def analizar_acordes(carpeta, nombre, beats):
    """madmom's segments for the song's mix (<name>.ogg, in the arrangement's time) and the G1 measures on the beats,
    kept in acordes.json (madmom runs once per song: about a minute; the measures, a few seconds, are made again when
    the beats change). Returns (segments, rasgos)."""
    import json, librosa
    ogg = carpeta / f"{nombre}.ogg"
    ruta = carpeta / SUFIJO_ACORDES
    guardado = {}
    if ruta.exists():
        try:
            guardado = json.loads(ruta.read_text(encoding="utf-8"))
        except Exception:
            guardado = {}
    huella = [ogg.stat().st_size, int(ogg.stat().st_mtime)]
    if guardado.get("huella") == huella and guardado.get("segmentos") is not None:
        seg = [(a, b, tuple(e) if e else None) for a, b, e in guardado["segmentos"]]
    else:
        log(T("  Acordes del acompañamiento (madmom, alrededor de un minuto)...",
              "  Accompaniment chords (madmom, about a minute)..."))
        seg = acordes_madmom_cnn(ogg)
        guardado = {"huella": huella, "segmentos": seg}
    clave_beats = [round(b, 3) for b in beats]
    if guardado.get("beats") == clave_beats and guardado.get("rasgos"):
        rasgos = guardado["rasgos"]
    else:
        y, sr = librosa.load(str(ogg), sr=22050, mono=True)
        rasgos = rasgos_acordes(y, sr, beats, acorde_por_pulso(seg, beats))
        guardado.update(beats=clave_beats, rasgos=rasgos)
    guardado.setdefault("modo", "chords")
    ruta.write_text(json.dumps(guardado, ensure_ascii=False), encoding="utf-8")
    return seg, rasgos


def escribir_xml_guitarra_acordes(xml_bajo, ruta, carpeta, nombre, params=None):
    """G1: writes the guitar chords (Combo) from the song's bass XML and its mix. Returns the counts."""
    arbol, raiz, compases_t, dentro, offsets = base_xml_guitarra(xml_bajo)
    beats = [t for t, _ in dentro]
    compas = []
    n = -1
    for _, m in dentro:
        n += bool(m)
        compas.append(max(n, 0))
    seg, rasgos = analizar_acordes(carpeta, nombre, beats)
    etiquetas = acorde_por_pulso(seg, beats)
    bajo = None
    if {**G1_PARAMS, **(params or {})}["bajo"]:          # H7 (roadmap G5, E1): off until the bench measures it
        import json
        try:
            an = json.loads((carpeta / "analisis.json").read_text(encoding="utf-8"))
            bajo = bajo_por_pulso(notas_bajo_de_analisis(an), beats,
                                  {**G1_PARAMS, **(params or {})}["bajo_sostenida"])
        except Exception:
            bajo = None
    decididas, c1 = decidir_acordes(etiquetas, rasgos, compas[:-1], params, bajo)
    plantillas, acordes, formas, anclas, c2 = eventos_guitarra_acordes(beats, decididas, offsets)
    props = raiz.find("arrangementProperties")
    props.set("powerChords", str(int(c2["quintas"] > 0)))
    props.set("barreChords", str(int(c2["cejillas"] > 0)))
    props.set("openChords", str(int(any(0 in p[2] for p in plantillas))))
    rellenar_xml_guitarra(arbol, raiz, ruta, plantillas, acordes, [], formas, anclas)
    sat = (rasgos.get("saturacion") or {}).get("agudos_vs_graves_db")
    return {**c1, **c2, "formas": len(formas), "compases": len(compases_t), "saturacion_db": sat}


def texto_guitarra_acordes(c, con_nombre=True):
    """One line for the report and the regeneration log (roadmap C1: it is an accompaniment, not a transcription).
    con_nombre=False for the report, whose line already says GUITAR ACCOMPANIMENT."""
    reglas = ""
    if c.get("quintas_pulsos") or c.get("notas"):      # only when the G1 rules are switched on (G1_PARAMS)
        reglas = T(f"; de {c['madmom']} pulsos con acorde de madmom, {c['quintas_pulsos']} pasan a quinta y {c['notas']} "
                   f"quedan para notas sueltas (sin escribir)",
                   f"; of {c['madmom']} beats with a madmom chord, {c['quintas_pulsos']} become fifths and {c['notas']} "
                   f"are left to single notes (not written)")
    return T(("guitarra de acompañamiento " if con_nombre else "sí ") +
             f"(experimental, camino Rítmica): {c['acordes']} acordes en {c['tramos']} formas "
             f"({c['abiertas']} abiertas, {c['cejillas']} con cejilla, {c['quintas']} quintas), un rasgueo por tiempo; "
             f"no es una transcripción de la guitarra de la canción y falla en las de riffs y quintas (pone acordes "
             f"mayores o menores, que pueden cambiar en cada tiempo); en el juego, tono «{nombre_tono_guitarra('chords')}»"
             + reglas,
             ("guitar accompaniment " if con_nombre else "yes ") +
             f"(experimental, Rhythm path): {c['acordes']} chords in {c['tramos']} shapes "
             f"({c['abiertas']} open, {c['cejillas']} barre, {c['quintas']} fifths), one strum per beat; it is not a "
             f"transcription of the song's guitar and it fails on songs built on riffs and power chords (it puts major "
             f"or minor chords there, which can change on every beat); in the game, tone \"{nombre_tono_guitarra('chords')}\""
             + reglas)


def modo_guitarra(carpeta, nombre):
    """'test', 'chords' or None: what guitar the song has (the guitar XML is the state; acordes.json says which)."""
    import json
    if not (carpeta / f"{nombre}{SUFIJO_GUITARRA}").exists():
        return None
    try:
        return json.loads((carpeta / SUFIJO_ACORDES).read_text(encoding="utf-8")).get("modo") or "test"
    except Exception:
        return "test"


def _anotar_modo_guitarra(carpeta, modo):
    import json
    ruta = carpeta / SUFIJO_ACORDES
    try:
        d = json.loads(ruta.read_text(encoding="utf-8")) if ruta.exists() else {}
    except Exception:
        d = {}
    d["modo"] = modo
    ruta.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def modo_guitarra_tanda(carpeta, nombre):
    """The guitar a batch gives a song: guitar_accompaniment's, or the one it had from an earlier run (or None)."""
    if GUITARRA_ACOMP:
        return GUITARRA_ACOMP if GUITARRA_ACOMP in ("chords", "muscriptor") else "chords"
    return modo_guitarra(carpeta, nombre)


def guitarra_en_tanda(proyecto):
    """Roadmap C1: in a batch, puts the guitar accompaniment into the song's fresh project when guitar_accompaniment
    is on, or when the song already had a guitar from an earlier run (it is kept, in its mode). Never stops the
    song: if madmom fails, the song goes on without guitar. Returns the report line."""
    carpeta, nombre = proyecto.parent, proyecto.stem
    modo = modo_guitarra_tanda(carpeta, nombre)
    if not modo:
        DIAG["guitarra"] = None
        return T("no (actívala con guitar_accompaniment = yes en config.txt, o con --regenerate --guitar accompaniment)",
                 "no (turn it on with guitar_accompaniment = yes in config.txt, or --regenerate --guitar accompaniment)")
    if modo != "muscriptor":
        log(T("  Guitarra de acompañamiento (experimental)...", "  Guitar accompaniment (experimental)..."))
    try:
        with fase("guitarra"):
            cuenta = poner_guitarra(proyecto, modo=modo)
    except Exception as ex:
        DIAG["guitarra"] = {"modo": modo, "error": str(ex)[:300]}
        log(T(f"  (sin guitarra de acompañamiento: {ex})", f"  (no guitar accompaniment: {ex})"))
        return T(f"no se pudo hacer: {ex}", f"couldn't be made: {ex}")
    DIAG["guitarra"] = {"modo": modo, **{k: v for k, v in (cuenta or {}).items() if isinstance(v, (int, float))}}
    if modo == "test":
        return T("guitarra de prueba (G0), de una tanda anterior", "test part (G0), from an earlier run")
    if modo == "muscriptor":
        return texto_guitarra_muscriptor(cuenta, con_nombre=False)
    return texto_guitarra_acordes(cuenta, con_nombre=False)


# ---------------- guitar from MuScriptor (roadmap G4, I8, 21-12-2026) ----------------
# An experimental option, off by default (guitar_accompaniment = muscriptor in config.txt, --guitar muscriptor for a
# batch or with --regenerate): MuScriptor (Kyutai x Mirelo; code MIT, weights CC-BY-NC 4.0 on Hugging Face after
# accepting their licence) transcribes the song's mix into notes; its guitar notes become the Combo arrangement. It runs
# apart with uv's tool runner (its own pinned environment, downloaded the first time; the installer doesn't grow) on the
# CPU, about 800 s for a 4-minute song, and is kept in muscriptor.json in the song's folder. On the bench (G4 stages 2
# and 2c, 21-12-2026) it gave a guitar score of 49 against madmom's 28 (validation 43 against 16), chord kind 60 % and
# single notes F 0.34; it doesn't win the stage-2 gate (ch_compat -7 points) but passes the I7 one (ch_f 0.546 against
# 0.335). How it is written:
#   - MuScriptor's notes with "guitar" (not "bass") in their instrument; notes starting within MUSC_JUNTAS_S are one
#     event, a chord with 2+ pitches (as the bench reads it).
#   - Chords: each run of chord events with the same root and kind (no single note in between) is one hand shape with
#     a real shape (formas_posibles / elegir_formas, as the accompaniment), a strum at every event, from the first one
#     to where the last one stops ringing; chords that are not major, minor or a fifth ("other": sus, octaves...) keep
#     their own pitches, fingered within four frets (digitar_acorde).
#   - Single notes: fingered on the 6 strings with the hand-position Viterbi of the bass (digitar_mano, B6), moved by
#     octaves into the guitar's range, with an anchor wherever the hand moves (never inside a hand shape).
MUSC_VERSION = "0.4.0"
MUSC_MODELO = "small"
MUSC_JUNTAS_S = 0.04
MUSC_SUENA_S = 2.0               # an event with no sustain rings until the next one, at most this long (the bench's)
# Playability (21-12-2026, seen in the game file of a real song, Jorge Drexler - Cerca del mar: 349 hand shapes in 3.5
# minutes, median 0.16 s, the hand moving at almost every one; MuScriptor hears two notes of a picked line as a two-note
# chord). Measured on the bench with 'muscriptor --stage i8' (the same criterion as I8; see I8_TOCABLE in banco.py):
#   dobles_a_nota  a two-note chord that is neither a fifth (or a fourth, its inversion) nor an octave is written as a
#                  single note (the higher one,
#                  usually the picked melody), not as a hand shape
#   unir_s         a run of one chord event that rings less than this, next to a hand shape with no single note in
#                  between, whose pitch classes are all in that shape's but one at most, becomes one more strum of that
#                  shape (the one before; if not, the one after)
# Also (a fix, not a choice): a barre can't hold strings with a played string at a lower fret between them
# (dedos_posibles); such a chord gets one finger per fretted note, or no shape if that takes more than four.
# On since 27-12-2026 (roadmap J4, 26-12-2026; measured with 'muscriptor --stage j4', see J4_PUERTA in banco.py):
#   juntar_anclas  an anchor whose frets, until the next one, fit with the anchor before it under one hand of four frets
#                  is not written: the hand stays (juntar_anclas). Notes, chords and fingers don't change. Measured the
#                  same day: 62 % fewer anchors per minute (52 % in validation), same score and ch_f; it passes, and the
#                  user saw fewer moves in the game. config.txt: guitar_join_anchors
MUSC_TOCABLE = {"dobles_a_nota": True, "unir_s": 0.25, "juntar_anclas": True}
SUFIJO_MUSCRIPTOR = "muscriptor.json"
MUSC_LICENCIA = f"https://huggingface.co/MuScriptor/muscriptor-{MUSC_MODELO}"
INTERACTIVO = False              # main: True with a terminal and questions on (never from the interface)
MUSC_REPO = f"MuScriptor/muscriptor-{MUSC_MODELO}"
MUSC_HF_CUENTA = "https://huggingface.co/join"
# Since mid-2026 'hf auth login' opens with a menu (log in with the browser / paste a token), and a token pasted into the
# menu is lost. The minimum version makes everyone see that menu, the one our instructions describe.
MUSC_HUB = "huggingface_hub>=2.8"
MUSC_HUB_PYTHON = "3.13"          # the one auto-cdlc installs: an old system Python couldn't run that version


def pasos_login_hf():
    """What to do in Hugging Face's login window, line by line. Plain text without accents: it is also echoed by a .bat."""
    return T(["NO pegues nada todavia. Deja marcado 'Log in with your browser' y pulsa Intro.",
              "Abre en el navegador el enlace que sale, entra en tu cuenta de Hugging Face y autoriza.",
              "Cuando aqui salga 'Login successful', vuelve a auto-cdlc."],
             ["Do NOT paste anything yet. Leave 'Log in with your browser' selected and press Enter.",
              "Open the link it shows in your browser, log in to your Hugging Face account and authorize.",
              "When it says 'Login successful' here, go back to auto-cdlc."])
MUSC_LISTO = Path("models") / "muscriptor_ok.json"   # under AQUI: written when the 10-second test passed


def orden_uvx():
    """The command that runs a tool with uv (uvx, or 'uv tool run'), or None."""
    import shutil
    for nombre in ("uvx", "uv"):
        p = shutil.which(nombre)
        if not p:
            casa = Path.home() / ".local" / "bin" / (nombre + (".exe" if os.name == "nt" else ""))
            p = str(casa) if casa.exists() else None
        if p:
            return [p] if nombre == "uvx" else [p, "tool", "run"]
    return None


def entrar_hugging_face():
    """MuScriptor's weights need the user's yes to their licence and a Hugging Face login, once. Explains it, opens the
    licence page and runs Hugging Face's own login (in the browser; its token stays on this PC, auto-cdlc never sees
    it). Only with a terminal and questions on. Returns True if the login ran."""
    import subprocess, webbrowser
    uvx = orden_uvx()
    if not INTERACTIVO or uvx is None:
        return False
    log(T(f"MuScriptor necesita, una vez: (1) aceptar la licencia de sus pesos (CC-BY-NC 4.0: uso no comercial) en\n"
          f"  {MUSC_LICENCIA}\n  con tu cuenta de Hugging Face, y (2) entrar en Hugging Face en este PC (con el "
          f"navegador; auto-cdlc no ve tu contraseña ni tu token).",
          f"MuScriptor needs, once: (1) accepting its weights' licence (CC-BY-NC 4.0: non-commercial use) at\n"
          f"  {MUSC_LICENCIA}\n  with your Hugging Face account, and (2) logging in to Hugging Face on this PC (with "
          f"your browser; auto-cdlc never sees your password or token)."))
    try:
        webbrowser.open(MUSC_LICENCIA)
    except Exception:
        pass
    try:
        input(T("Cuando hayas aceptado la licencia, pulsa Intro para entrar en Hugging Face... ",
                "Once you have accepted the licence, press Enter to log in to Hugging Face... "))
    except EOFError:
        return False
    for k, paso in enumerate(pasos_login_hf(), 1):
        log(f"  {k}. {paso}")
    r = subprocess.run(uvx + ["--python", MUSC_HUB_PYTHON, "--from", MUSC_HUB, "hf", "auth", "login"])
    return r.returncode == 0


def orden_uv():
    """uv's own executable (for 'uv run'), or None."""
    import shutil
    p = shutil.which("uv")
    if not p:
        casa = Path.home() / ".local" / "bin" / ("uv.exe" if os.name == "nt" else "uv")
        p = str(casa) if casa.exists() else None
    return p


# Checks the Hugging Face side with huggingface_hub's own functions, in a throwaway uv environment, on this PC: who is
# logged in (the name only) and whether that account may download MuScriptor's weights. The token never leaves
# huggingface_hub: auto-cdlc only reads the one-line JSON this prints.
_SCRIPT_HF = r"""
import json, sys
r = {"usuario": None, "acceso": "error", "detalle": ""}
def tipo(e):
    n = type(e).__name__
    txt = (n + " " + str(e)).lower()
    if any(w in txt for w in ("connection", "timeout", "offline", "resolve", "unreachable", "ssl", "proxy")):
        return "red"
    if " 401" in txt or "unauthorized" in txt or "invalid" in txt:
        return "token"
    return None
try:
    from huggingface_hub import whoami, auth_check
    from huggingface_hub.utils import GatedRepoError
except Exception as e:
    r["detalle"] = repr(e)[:300]
else:
    try:
        r["usuario"] = whoami()["name"]
    except Exception as e:
        r["acceso"] = tipo(e) or "sin_sesion"
        r["detalle"] = repr(e)[:300]
    else:
        try:
            auth_check(sys.argv[1])
            r["acceso"] = "ok"
        except GatedRepoError as e:
            r["acceso"] = "licencia"
            r["detalle"] = repr(e)[:300]
        except Exception as e:
            r["acceso"] = tipo(e) or "error"
            r["detalle"] = repr(e)[:300]
print("AUTOCDLC-HF " + json.dumps(r))
"""


def comprobar_hugging_face():
    """The Hugging Face steps for MuScriptor: {'uv': bool, 'usuario': name or None, 'acceso': 'ok' | 'sin_sesion' |
    'token' (the saved token is not valid) | 'licencia' (licence not accepted, or not approved yet) | 'red' | 'error',
    'detalle': text}. Uses the token huggingface_hub saved on this PC; never reads it."""
    import json, subprocess
    uv = orden_uv()
    if uv is None:
        return {"uv": False, "usuario": None, "acceso": "error", "detalle": "uv"}
    try:
        r = subprocess.run([uv, "run", "--no-project", "--quiet", "--python", MUSC_HUB_PYTHON, "--with", MUSC_HUB,
                            "python", "-c", _SCRIPT_HF, MUSC_REPO], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        return {"uv": True, "usuario": None, "acceso": "red", "detalle": repr(e)[:300]}
    for linea in (r.stdout or "").splitlines():
        if linea.startswith("AUTOCDLC-HF "):
            d = json.loads(linea[len("AUTOCDLC-HF "):])
            d["uv"] = True
            return d
    txt = ((r.stderr or "") + (r.stdout or "")).strip()
    red = any(w in txt.lower() for w in ("connect", "dns", "timed out", "network", "resolve"))
    return {"uv": True, "usuario": None, "acceso": "red" if red else "error", "detalle": txt[-300:]}


def que_hacer_hugging_face(acceso):
    """What the user does next for each result of comprobar_hugging_face, in one or two sentences."""
    return {
        "ok": T("Todo listo en Hugging Face.", "All set on Hugging Face."),
        "sin_sesion": T("No has entrado en Hugging Face en este PC. Si no tienes cuenta, créala (gratis). Luego pulsa "
                        "«Entrar»: en la ventana que se abre no pegues nada, deja «Log in with your browser», pulsa "
                        "Intro y abre en el navegador el enlace que sale.",
                        "You're not logged in to Hugging Face on this PC. If you have no account, create one (free). "
                        "Then press 'Log in': in the window that opens don't paste anything, leave 'Log in with "
                        "your browser', press Enter and open the link it shows in your browser."),
        "token": T("La sesión guardada en este PC ya no vale (caducada o borrada). Pulsa «Cambiar de cuenta» y entra "
                   "otra vez con el navegador.",
                   "The session saved on this PC no longer works (expired or deleted). Press 'Switch account' and log "
                   "in again with your browser."),
        "licencia": T("Tu cuenta todavía no puede bajar los pesos: abre la licencia, entra con la misma cuenta y "
                      "acéptala. Si ya la aceptaste, comprueba que es la misma cuenta (o espera unos minutos).",
                      "Your account can't download the weights yet: open the licence, log in with the same account "
                      "and accept it. If you already did, check it's the same account (or wait a few minutes)."),
        "red": T("No se llega a Hugging Face: mira la conexión a internet (en España, durante los partidos de fútbol "
                 "algunas webs se bloquean) y comprueba otra vez.",
                 "Hugging Face can't be reached: check the internet connection and try again."),
        "error": T("Algo no ha ido bien al comprobar Hugging Face; el detalle está debajo. Comprueba otra vez y, si "
                   "sigue, cuéntanoslo en GitHub.",
                   "Something went wrong checking Hugging Face; the detail is below. Check again and, if it goes on, "
                   "tell us on GitHub."),
    }.get(acceso, "")


def bat_login_hf(hf, avisos, cambiar=False):
    """The Windows login window's .bat, as text. Every argument with a character special to cmd goes in quotes: until
    1.0.1 'huggingface_hub>=0.34' went bare, cmd read its '>' as a redirection and the login's text never showed."""
    q = lambda a: f'"{a}"' if any(x in a for x in " <>&|^=()") else a
    lineas = ["@echo off", "chcp 65001 >nul", "title Hugging Face - auto-cdlc"]
    if cambiar:
        lineas.append(" ".join(q(a) for a in hf + ["logout"]))
    lineas += [f"echo {a}" for a in avisos] + ["echo.", " ".join(q(a) for a in hf + ["login"]), "echo.", "pause"]
    return "\r\n".join(lineas) + "\r\n"


def abrir_login_hf(cambiar=False):
    """Opens Hugging Face's own login in a window of its own (with the browser, or pasting a token; it stays on this PC,
    auto-cdlc never sees it). With cambiar, logs out first. Returns None if the window opened, or the command to run by hand."""
    import shlex, subprocess
    uvx = orden_uvx()
    if uvx is None:
        return T("no se encuentra uv: vuelve a ejecutar install", "uv not found: run install again")
    hf = uvx + ["--python", MUSC_HUB_PYTHON, "--from", MUSC_HUB, "hf", "auth"]
    avisos = [f"{k}. {paso}" for k, paso in enumerate(pasos_login_hf(), 1)]
    carpeta = AQUI / "models"
    carpeta.mkdir(exist_ok=True)
    if os.name == "nt":
        bat = carpeta / "hf_login.bat"
        bat.write_bytes(bat_login_hf(hf, avisos, cambiar).encode("utf-8"))
        try:
            subprocess.Popen(["cmd", "/c", str(bat)], creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
            return None
        except OSError:
            return str(bat)
    lineas = ["#!/bin/sh"] + ([shlex.join(hf + ["logout"])] if cambiar else []) + [
        f"echo {shlex.quote(a)}" for a in avisos] + [shlex.join(hf + ["login"]), "echo", "printf 'Enter... '; read x"]
    sh = carpeta / ("hf_login.command" if sys.platform == "darwin" else "hf_login.sh")
    sh.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    sh.chmod(0o755)
    import shutil
    if sys.platform == "darwin":
        intentos = [["open", "-a", "Terminal", str(sh)]]
    else:
        intentos = [[t, "-e", str(sh)] for t in ("x-terminal-emulator", "konsole", "xfce4-terminal", "xterm")
                    if shutil.which(t)]
        if shutil.which("gnome-terminal"):
            intentos.insert(0, ["gnome-terminal", "--", str(sh)])
    for orden in intentos:
        try:
            subprocess.Popen(orden)
            return None
        except OSError:
            continue
    return str(sh)


def audio_prueba_muscriptor(ruta, segundos=10.0):
    """A short guitar-like clip (C, G, A minor and F, strummed, with harmonics) to check that MuScriptor runs."""
    import numpy as np, soundfile as sf
    sr = 44100
    y = np.zeros(int(sr * segundos))
    acordes = [[48, 52, 55, 60, 64], [43, 47, 50, 55, 59], [45, 52, 57, 60, 64], [41, 48, 53, 57, 60]]
    paso = segundos / 8
    for k in range(8):
        for j, p in enumerate(acordes[(k // 2) % 4]):
            t0 = int(sr * (k * paso + 0.012 * j))
            n = int(sr * paso) - int(0.012 * j * sr)
            tt = np.arange(n) / sr
            f = 440.0 * 2 ** ((p - 69) / 12)
            nota = sum(np.sin(2 * np.pi * f * h * tt) / h ** 1.5 for h in range(1, 7)) * np.exp(-3.0 * tt)
            y[t0:t0 + n] += 0.12 * nota[:len(y) - t0]
    sf.write(str(ruta), np.stack([y, y], axis=1).astype(np.float32), sr)


def ejecutar_muscriptor(audio, salida):
    """Runs MuScriptor on an audio file into a JSON file. Returns (ok, its last lines, closed by Hugging Face?)."""
    import subprocess
    uvx = orden_uvx()
    if uvx is None:
        return False, T("no se encuentra uv (lo instala auto-cdlc): vuelve a ejecutar install",
                        "uv not found (auto-cdlc installs it): run install again"), False
    orden = uvx + ["--from", f"muscriptor=={MUSC_VERSION}", "muscriptor", "transcribe", str(audio), "--model",
                   MUSC_MODELO, "--device", "cpu", "--format", "json", "--output", str(salida)]
    r = subprocess.run(orden, capture_output=True, text=True, encoding="utf-8", errors="replace")
    txt = (r.stderr or "") + (r.stdout or "")
    ultimas = " | ".join(l.strip() for l in txt.strip().splitlines()[-3:] if l.strip())[-500:]
    cerrado = any(w in txt.lower() for w in ("401 client error", "403 client error", "gatedrepoerror",
                                             "gated repo", "access to model", "not logged in", "token"))
    return r.returncode == 0 and Path(salida).exists(), ultimas, cerrado


def probar_muscriptor():
    """The wizard's last step: MuScriptor on a 10-second clip (the first time it also downloads its environment and
    weights, several minutes). Returns (ok, message); when ok, writes MUSC_LISTO."""
    import json, tempfile, time
    with tempfile.TemporaryDirectory() as tmp:
        audio, salida = Path(tmp) / "prueba.wav", Path(tmp) / "prueba.json"
        try:
            audio_prueba_muscriptor(audio)
        except Exception as e:
            return False, repr(e)[:300]
        ok, ultimas, cerrado = ejecutar_muscriptor(audio, salida)
        if ok:
            try:
                n = sum(1 for e in json.loads(salida.read_text(encoding="utf-8")) if e.get("type") == "start")
            except Exception:
                n = 0
            (AQUI / MUSC_LISTO).parent.mkdir(exist_ok=True)
            (AQUI / MUSC_LISTO).write_text(json.dumps({"version": MUSC_VERSION, "modelo": MUSC_MODELO, "notas": n,
                                                       "fecha": time.strftime("%Y-%m-%d %H:%M")}), encoding="utf-8")
            return True, T(f"MuScriptor funciona ({n} notas en la prueba).", f"MuScriptor works ({n} notes in the test).")
    if cerrado:
        return False, T("Hugging Face no deja bajar los pesos: revisa los pasos de arriba. ",
                        "Hugging Face won't let the weights download: check the steps above. ") + ultimas
    return False, T("MuScriptor falló: ", "MuScriptor failed: ") + ultimas


def muscriptor_listo():
    """True if the wizard's test passed with this MuScriptor version and model."""
    import json
    try:
        d = json.loads((AQUI / MUSC_LISTO).read_text(encoding="utf-8"))
        return d.get("version") == MUSC_VERSION and d.get("modelo") == MUSC_MODELO
    except Exception:
        return False


def _eventos_muscriptor_guardados(ogg, cache):
    """What MuScriptor wrote for this audio, if the cache has it (same audio and version), or None. Never runs it."""
    import json
    try:
        d = json.loads(cache.read_text(encoding="utf-8"))
        if d.get("huella") == [ogg.stat().st_size, int(ogg.stat().st_mtime)] and d.get("version") == MUSC_VERSION:
            return d["eventos"]
    except Exception:
        pass
    return None


def notas_muscriptor_cancion(ogg, cache):
    """MuScriptor's notes [(start, end, MIDI pitch, instrument)] of the song's audio, in its own time, run once with uv
    and kept in cache (with the audio's size and date: a new audio runs it again). Raises RuntimeError with what to do
    when it can't run."""
    import json, subprocess, tempfile
    huella = [ogg.stat().st_size, int(ogg.stat().st_mtime)]
    eventos = _eventos_muscriptor_guardados(ogg, cache)
    if eventos is None:
        uvx = orden_uvx()
        if uvx is None:
            raise RuntimeError(T("no se encuentra uv (lo instala auto-cdlc): vuelve a ejecutar install",
                                 "uv not found (auto-cdlc installs it): run install again"))
        log(T("  MuScriptor (CPU; unos 15 minutos con una canción de 4 minutos; la primera vez baja su "
              "entorno y sus pesos)...",
              "  MuScriptor (CPU; about 15 minutes for a 4-minute song; the first time it downloads its "
              "environment and weights)..."))
        for intento in (1, 2):
            with tempfile.TemporaryDirectory() as tmp:
                salida = Path(tmp) / "muscriptor.json"
                ok, ultimas, cerrado = ejecutar_muscriptor(ogg, salida)
                if ok:
                    eventos = json.loads(salida.read_text(encoding="utf-8"))
                    break
            if cerrado and intento == 1 and entrar_hugging_face():
                continue
            if cerrado:
                raise RuntimeError(T(f"Hugging Face no deja bajar los pesos de MuScriptor. Abre auto-cdlc > Ajustes > "
                                     f"«Configurar MuScriptor…»: te dice qué falta y lo arregla paso a paso. "
                                     f"Mensaje: {ultimas}",
                                     f"Hugging Face won't let MuScriptor's weights download. Open auto-cdlc > "
                                     f"Settings > 'Set up MuScriptor…': it tells you what's missing and fixes it step "
                                     f"by step. Message: {ultimas}"))
            raise RuntimeError(T(f"MuScriptor falló: {ultimas}", f"MuScriptor failed: {ultimas}"))
        cache.write_text(json.dumps({"version": MUSC_VERSION, "modelo": MUSC_MODELO, "huella": huella,
                                     "eventos": eventos}, ensure_ascii=False), encoding="utf-8")
        if not muscriptor_listo():           # it ran: it is set up (the wizard's test would pass too)
            try:
                (AQUI / MUSC_LISTO).parent.mkdir(exist_ok=True)
                (AQUI / MUSC_LISTO).write_text(json.dumps({"version": MUSC_VERSION, "modelo": MUSC_MODELO,
                                                           "notas": len(eventos), "fecha": "cancion"}), encoding="utf-8")
            except OSError:
                pass
    inicios, notas = {}, []
    for e in eventos:
        if e.get("type") == "start":
            inicios[e["index"]] = e
        elif e.get("type") == "end" and e.get("start_event_index") in inicios:
            st = inicios.pop(e["start_event_index"])
            notas.append((float(st["start_time"]), float(e["end_time"]), int(st["pitch"]), str(st.get("instrument"))))
    for st in inicios.values():
        notas.append((float(st["start_time"]), float(st["start_time"]) + 0.5, int(st["pitch"]), str(st.get("instrument"))))
    return sorted(notas)


def eventos_de_muscriptor(notas):
    """MuScriptor's guitar notes as events [(time, sorted pitches, sustain, is a chord)] (the bench's reading)."""
    g = [n for n in notas if "guitar" in n[3].lower() and "bass" not in n[3].lower()]
    eventos = []
    for t0, t1, p, _ in sorted(g):
        if eventos and t0 - eventos[-1][0] <= MUSC_JUNTAS_S:
            t, ps, fin = eventos[-1]
            eventos[-1] = (t, ps | {p}, max(fin, t1))
        else:
            eventos.append((t0, {p}, t1))
    return [(t, sorted(ps), max(fin - t, 0.0), len(ps) > 1) for t, ps, fin in eventos]


def digitar_acorde(alturas, abiertas):
    """Frets [6] (-1 = not played) that sound these pitches, one per string, lower pitches on lower strings, the
    fretted ones within four frets and up to fret 17; the most compact and lowest. None if they don't fit."""
    import itertools
    ps = sorted(set(alturas))[:6]
    mejor = None
    for cuerdas in itertools.combinations(range(6), len(ps)):
        trastes = [p - abiertas[s] for p, s in zip(ps, cuerdas)]
        if any(f < 0 or f > 17 for f in trastes):
            continue
        pisadas = [f for f in trastes if f > 0]
        if pisadas and max(pisadas) - min(pisadas) > 3:
            continue
        coste = (max(pisadas) - min(pisadas) if pisadas else 0) + 0.2 * (min(pisadas) if pisadas else 0)
        if mejor is None or coste < mejor[0]:
            out = [-1] * 6
            for s, f in zip(cuerdas, trastes):
                out[s] = f
            if dedos_posibles(out) is None:              # no hand can hold it
                continue
            mejor = (coste, out)
    return None if mejor is None else mejor[1]


def dedos_validos(trastes, dedos):
    """False if one finger holds different frets, or holds strings of one fret with a played string at a lower fret
    (or open) between them (a barre can't skip it)."""
    if dedos is None:
        return False
    for d in {x for x in dedos if x > 0}:
        cs = [s for s in range(6) if dedos[s] == d]
        if len({trastes[s] for s in cs}) > 1:
            return False
        f = trastes[cs[0]]
        if any(0 <= trastes[s] < f for s in range(min(cs) + 1, max(cs))):
            return False
    return True


def dedos_posibles(trastes, dedos=None):
    """The fingers given (or dedos_genericos') if a hand can do them; else one finger per fretted note, by fret and
    then string; None if that takes more than four."""
    dedos = dedos if dedos is not None else dedos_genericos(trastes)
    if dedos is not None:
        dedos = [-1 if f <= 0 else d for f, d in zip(trastes, dedos)]
        if dedos_validos(trastes, dedos):
            return dedos
    pisadas = sorted((f, s) for s, f in enumerate(trastes) if f > 0)
    if len(pisadas) > 4:
        return None
    out = [-1] * 6
    for d, (f, s) in enumerate(pisadas, 1):
        out[s] = d
    return out


def juntar_anclas(anclas, pisadas):
    """J4: the anchors [(time, fret)] with those the hand doesn't need left out. pisadas: [(time, fret)] of every fretted
    note, chords' too (open strings ask for no position). Each anchor holds the frets played until the next one; going
    forward, an anchor joins the one before while all their frets fit in MANO_ANCHO frets. The joined anchor keeps its
    first fret if that covers them, else it moves the least that does. An anchor whose own frets don't fit in one hand
    (a stretch) is left as it is and nothing joins it. No anchor is added or changes its time, so none falls inside a
    hand shape that had none."""
    import bisect
    anclas, pisadas = sorted(anclas), sorted(pisadas)
    tiempos = [t for t, _ in pisadas]
    out = []                                       # [time, fret, lowest fret held, highest]
    for k, (t, f) in enumerate(anclas):
        i = bisect.bisect_left(tiempos, t - 1e-4)
        j = bisect.bisect_left(tiempos, anclas[k + 1][0] - 1e-4) if k + 1 < len(anclas) else len(pisadas)
        fs = [x for _, x in pisadas[i:j]]
        bajo, alto = (min(fs), max(fs)) if fs else (None, None)
        if out:
            a = out[-1]
            lo = min((x for x in (a[2], bajo) if x is not None), default=None)
            hi = max((x for x in (a[3], alto) if x is not None), default=None)
            if lo is None or hi - lo < MANO_ANCHO:
                a[2], a[3] = lo, hi
                if lo is not None:
                    a[1] = max(1, min(max(a[1], hi - MANO_ANCHO + 1), lo))
                continue
        out.append([t, f, bajo, alto])
    return [(t, f) for t, f, _, _ in out]


def eventos_guitarra_muscriptor(eventos, offsets, t_ini, t_fin, tocable=None):
    """Chord templates, chords, single notes, hand shapes and anchors (rellenar_xml_guitarra's lists) from MuScriptor's
    events between t_ini and t_fin (see above), and the counts. tocable: MUSC_TOCABLE's switches (the bench turns them
    off to compare)."""
    tocable = MUSC_TOCABLE if tocable is None else tocable
    abiertas = [b + o for b, o in zip(GUITARRA_ABIERTAS, offsets)]
    ev = [e for e in eventos if t_ini - 1e-3 <= e[0] < t_fin - 0.05]
    dobles = 0
    if tocable.get("dobles_a_nota"):
        nuevos = []
        for t, ps, sus, ac in ev:
            if ac and len(ps) == 2 and (ps[1] - ps[0]) % 12 not in (0, 7, 5):
                nuevos.append((t, [ps[1]], sus, False))
                dobles += 1
            else:
                nuevos.append((t, ps, sus, ac))
        ev = nuevos
    tramos = []                                   # [label (root, kind), [event indices]]
    for k, (t, ps, sus, ac) in enumerate(ev):
        e = etiqueta_acorde(ps) if ac else None
        if e is None:
            continue
        clave = e[:2]
        if tramos and tramos[-1][0] == clave and tramos[-1][1][-1] == k - 1:
            tramos[-1][1].append(k)
        else:
            tramos.append([clave, [k]])
    unidas = 0
    if tocable.get("unir_s"):
        def suena(k):
            sig = ev[k + 1][0] if k + 1 < len(ev) else t_fin
            return min(max(ev[k][2], min(sig - ev[k][0], MUSC_SUENA_S)), sig - ev[k][0])
        pcs = lambda k: {p % 12 for p in ev[k][1]}
        i = 0
        while i < len(tramos):
            clave, ks = tramos[i]
            if len(ks) == 1 and suena(ks[0]) < tocable["unir_s"]:
                k = ks[0]
                antes = tramos[i - 1] if i > 0 and tramos[i - 1][1][-1] == k - 1 else None
                despues = tramos[i + 1] if i + 1 < len(tramos) and tramos[i + 1][1][0] == k + 1 else None
                for vecino, delante in ((antes, False), (despues, True)):
                    if vecino is not None and len(pcs(k) - pcs(vecino[1][0])) <= 1:
                        if delante:
                            vecino[1].insert(0, k)
                        else:
                            vecino[1].append(k)
                        del tramos[i]
                        unidas += 1
                        break
                else:
                    i += 1
                continue
            i += 1
        # neighbours that are now one chord again, back to back
        juntos = []
        for c, ks in tramos:
            if juntos and juntos[-1][0] == c and juntos[-1][1][-1] == ks[0] - 1:
                juntos[-1][1] += ks
            else:
                juntos.append([c, ks])
        tramos = juntos
    elegidas = elegir_formas([c if c[1] in ("maj", "min", "5") else (c[0], "other") for c, _ in tramos], offsets)
    plantillas, ids = [], {}
    acordes, formas, anclas, notas_sueltas = [], [], [], []
    cuenta = {"tramos": len(tramos), "sin_forma": 0, "abiertas": 0, "cejillas": 0, "quintas": 0, "otros": 0,
              "dobles_a_nota": dobles, "unidas": unidas}
    ocupado = []                                  # hand-shape spans, to keep anchors out of them
    for (clave, ks), forma in zip(tramos, elegidas):
        primero = ev[ks[0]]
        if forma is not None and dedos_posibles(forma[0], forma[1]) is None:
            forma = None
        if forma is not None:
            trastes, dedos, nombre, base = forma
            dedos = dedos_posibles(trastes, dedos)
            mostrar = nombre_acorde_g(*clave) if clave[1] in ("maj", "min", "5") else ""
        else:
            trastes = digitar_acorde(primero[1], abiertas)
            dedos = dedos_posibles(trastes) if trastes else None
            if trastes is None or dedos is None:
                cuenta["sin_forma"] += 1
                continue
            pisadas = [f for f in trastes if f > 0]
            nombre, base = "otro", (min(pisadas) if pisadas else 0)
            mostrar = ""
        cid = ids.setdefault((clave, tuple(trastes)), len(plantillas))
        if cid == len(plantillas):
            plantillas.append((mostrar, mostrar, list(trastes), list(dedos)))
        cuenta["otros" if nombre == "otro" else "quintas" if clave[1] == "5" else
               "abiertas" if nombre == "abierta" else "cejillas"] += 1
        ult = ks[-1]
        sig = ev[ult + 1][0] if ult + 1 < len(ev) else t_fin
        fin = min(ev[ult][0] + max(ev[ult][2], min(sig - ev[ult][0], MUSC_SUENA_S)), sig, t_fin)
        t0 = primero[0]
        for k in ks:
            acordes.append((ev[k][0], cid, k == ks[0]))
        formas.append((cid, t0, max(fin, t0 + 0.05)))
        ocupado.append((t0, fin))
        anclas.append((t0, max(1, base)))
    # single notes, moved into the guitar's range and fingered with the hand-position Viterbi (B6)
    bajo, alto = abiertas[0], abiertas[5] + TRASTE_MAX
    for k, (t, ps, sus, ac) in enumerate(ev):
        if ac:
            continue
        p = ps[0]
        while p < bajo:
            p += 12
        while p > alto:
            p -= 12
        notas_sueltas.append((-1 - k, t, p))
    notas_xml = []
    r = digitar_mano(notas_sueltas, abiertas[::-1]) if notas_sueltas else None
    if r is not None:
        tab, _, manos = r
        notas_xml = [(t, 6 - cuerda_gp, traste) for _, t, _, cuerda_gp, traste in tab]   # GP string 1 = the highest
        previa = None
        for (t, _, _), h in zip(notas_xml, manos):
            if h != previa and not any(a - 1e-4 < t < b + 1e-4 for a, b in ocupado):
                anclas.append((t, h))
                previa = h
    cuenta.update(acordes=len(acordes), notas=len(notas_xml), plantillas=len(plantillas))
    vistas, anclas_u = set(), []
    for t, f in sorted(anclas):
        if round(t, 3) not in vistas:
            vistas.add(round(t, 3))
            anclas_u.append((t, f))
    if tocable.get("juntar_anclas"):
        pisadas = [(t, f) for t, _, f in notas_xml if f > 0]
        pisadas += [(t, f) for t, cid, _ in acordes for f in plantillas[cid][2] if f > 0]
        cuenta["anclas_antes"] = len(anclas_u)
        anclas_u = juntar_anclas(anclas_u, pisadas)
    return plantillas, acordes, notas_xml, formas, anclas_u, cuenta


def escribir_xml_guitarra_muscriptor(xml_bajo, ruta, carpeta, nombre, notas=None, tocable=None):
    """I8: writes the guitar from MuScriptor (Combo) from the song's bass XML and its mix (<name>.ogg, MuScriptor once,
    kept in muscriptor.json); notas: MuScriptor's notes already in the arrangement's time (the bench). Returns counts."""
    arbol, raiz, compases_t, dentro, offsets = base_xml_guitarra(xml_bajo)
    if notas is None:
        notas = notas_muscriptor_cancion(carpeta / f"{nombre}.ogg", carpeta / SUFIJO_MUSCRIPTOR)
    t_ini = dentro[0][0] if dentro else 0.0
    t_fin = dentro[-1][0] if dentro else float(raiz.findtext("songLength"))
    plantillas, acordes, notas_xml, formas, anclas, cuenta = eventos_guitarra_muscriptor(
        eventos_de_muscriptor(notas), offsets, t_ini, t_fin, tocable)
    props = raiz.find("arrangementProperties")
    props.set("powerChords", str(int(cuenta["quintas"] > 0)))
    props.set("barreChords", str(int(cuenta["cejillas"] > 0)))
    props.set("openChords", str(int(any(0 in p[2] for p in plantillas))))
    props.set("doubleStops", "0")
    rellenar_xml_guitarra(arbol, raiz, ruta, plantillas, acordes, notas_xml, formas, anclas)
    return {**cuenta, "formas": len(formas), "compases": len(compases_t)}


def texto_guitarra_muscriptor(c, con_nombre=True):
    """One line for the report and the regeneration log."""
    return T(("guitarra de MuScriptor " if con_nombre else "sí, de MuScriptor ") +
             f"(experimental, camino Rítmica): {c['acordes']} acordes en {c['tramos']} formas ({c['abiertas']} "
             f"abiertas, {c['cejillas']} con cejilla, {c['quintas']} quintas, {c['otros']} otras) y {c['notas']} notas "
             f"sueltas; transcrita por un modelo, sin revisar; en el juego, tono «{nombre_tono_guitarra('muscriptor')}»",
             ("MuScriptor guitar " if con_nombre else "yes, from MuScriptor ") +
             f"(experimental, Rhythm path): {c['acordes']} chords in {c['tramos']} shapes ({c['abiertas']} open, "
             f"{c['cejillas']} barre, {c['quintas']} fifths, {c['otros']} other) and {c['notas']} single notes; "
             f"transcribed by a model, not checked; in the game, tone \"{nombre_tono_guitarra('muscriptor')}\"")


# ---------------- bass notes from MuScriptor (roadmap J5c, 22-12-2026) ----------------
# J5b measured it on the bench (variant V4, rules written before the data): MuScriptor's bass instead of ours, on our
# grid, takes the bass score from 73.0 to 78.2 on the development songs and from 68.1 to 77.8 on the validation ones
# (notes F 0.655 -> 0.751 and 0.590 -> 0.761); it is worse on 5 of the 20 development songs. bass_notes in config.txt,
# --bass-notes, Settings, Batch and Retouch:
#   own          our notes; what "auto" means since 1.0.5: MuScriptor can leave long stretches without a note (seen on
#                01-01-2027 in a song with a near-silent start: none until second 62, where we write 165), so its bass
#                is only used when asked for
#   with_guitar  MuScriptor's bass on the songs whose guitar is MuScriptor's (same muscriptor.json: no extra time), ours
#                on the rest; what "auto" meant in 1.0.3 and 1.0.4
#   muscriptor   MuScriptor's bass always (about 15 minutes more per song on the CPU without that guitar)
# Beats, bars, tuning, cents, pick and tone are always ours, and so are the notes when MuScriptor fails or writes fewer
# than BAJO_MUSC_MIN bass notes. The bench's V4 calls bajo_de_muscriptor and bajo_en_slots, so it measures this code.
# In analisis.json the "tab" is always the one in use; "bajo_notas" says whose it is and "bajo_otro" keeps the other one
# with everything that goes with those notes (BAJO_CLAVES and the viewer's corrections of notes and bars), so changing
# back gives exactly what there was. Named sections belong to the song and stay.
BAJOS_MUSC = ("acoustic_bass", "electric_bass", "contrabass")     # exact names: "bass" alone also takes bassoon
BAJO_MUSC_MIN = 8
BAJO_CLAVES = ("tab", "tecnicas", "tecnicas_modo", "micro", "muertas_modo", "duraciones_modo", "alturas", "tab_auto", "partidas")
BAJO_CORRECCIONES = ("notas", "mover", "mal")


def leer_bajo_notas(valor):
    """config.txt's (or --bass-notes') value: own, with_guitar or muscriptor; auto and anything else, the default."""
    v = (valor or "auto").strip().lower()
    return v if v in ("own", "with_guitar", "muscriptor") else BAJO_NOTAS_POR_DEFECTO


def bajo_de_muscriptor(notas):
    """MuScriptor's notes of real bass instruments (BAJOS_MUSC), by their exact name (spaces and capitals don't count)."""
    import re as _re
    return [n for n in notas if _re.sub(r"[^a-z0-9]+", "_", str(n[3]).lower()).strip("_") in BAJOS_MUSC]


def bajo_en_slots(bajo, completo, cents):
    """MuScriptor's bass notes [(start, end, MIDI, instrument)] as our quantized line [start slot, end slot, MIDI] on
    completo (the beats with the COUNT bar's 4 first, in the notes' time): each onset to the nearest sixteenth, one note
    at a time (of those starting within MUSC_JUNTAS_S the lowest; two in one sixteenth, the longest, as in cuantizar),
    each ending where the next starts at the latest. Also returns how many notes fell outside the grid."""
    grupos = []
    for n in sorted(bajo):
        if grupos and n[0] - grupos[-1][0][0] <= MUSC_JUNTAS_S:
            grupos[-1].append(n)
        else:
            grupos.append([n])
    n_slots = 4 * (len(completo) - 1 - 4)
    slot = lambda t: int(np.floor(4 * posicion_en_grid(completo, t) - 16 + 0.5))
    q, fuera = {}, 0
    for t0, t1, p, _ in (min(g, key=lambda x: x[2]) for g in grupos):
        s0 = slot(t0)
        s1 = min(max(s0 + 1, slot(t1)), n_slots)
        if not 0 <= s0 < n_slots:
            fuera += 1
        elif s0 not in q or s1 - s0 > q[s0][1] - q[s0][0]:
            q[s0] = [s0, s1, int(np.floor(p - cents / 100.0 + 0.5))]
    q = [q[s] for s in sorted(q)]
    for x, y in zip(q, q[1:]):
        x[1] = min(x[1], y[0])
    return q, fuera


def tab_de_muscriptor(carpeta, nombre, completo, cuerdas, cents, digitacion):
    """The song's bass tab with MuScriptor's notes, fingered on its tuning, and its counts. Raises RuntimeError (with what
    to do) when MuScriptor can't run or hardly wrote any bass."""
    carpeta = Path(carpeta)
    notas = notas_muscriptor_cancion(carpeta / f"{nombre}.ogg", carpeta / SUFIJO_MUSCRIPTOR)
    q, fuera = bajo_en_slots(bajo_de_muscriptor(notas), np.array(completo, float), float(cents or 0))
    if len(q) < BAJO_MUSC_MIN:
        raise RuntimeError(T(f"MuScriptor casi no oye bajo en esta canción ({len(q)} notas)",
                             f"MuScriptor hardly hears any bass in this song ({len(q)} notes)"))
    qa, movidas = ajustar_a_rango(q, cuerdas)
    ALTURAS_MOVIDAS.clear(); ALTURAS_MOVIDAS.update(alturas_movidas(q, qa))
    tab, _ = digitar(qa, list(reversed(cuerdas)), digitacion)
    return [[int(x) for x in n] for n in tab], {"notas": len(tab), "movidas": int(movidas), "fuera_de_rejilla": fuera}


def bajo_en_tanda(dest, nombre, tab, completo, cuerdas, cents, digitacion):
    """In a batch: (MuScriptor's tab or None, the report's line). Never stops the song: if it fails, our notes stay."""
    con_guitarra = modo_guitarra_tanda(dest, nombre) == "muscriptor"
    if BAJO_NOTAS != "muscriptor" and not (BAJO_NOTAS == "with_guitar" and con_guitarra):
        DIAG["bajo"] = {"notas_de": "own", "modo": BAJO_NOTAS}
        return None, T("las de auto-cdlc (las de MuScriptor, con bass_notes en config.txt o --regenerate --bass-notes "
                       "muscriptor)", "auto-cdlc's (MuScriptor's with bass_notes in config.txt or --regenerate "
                       "--bass-notes muscriptor)")
    try:
        with fase("bajo_muscriptor"):
            nueva, cuenta = tab_de_muscriptor(dest, nombre, completo, cuerdas, cents, digitacion)
    except Exception as ex:
        DIAG["bajo"] = {"notas_de": "own", "modo": BAJO_NOTAS, "error": str(ex)[:300]}
        log(T(f"  (el bajo se queda con las notas de auto-cdlc: {ex})", f"  (the bass keeps auto-cdlc's notes: {ex})"))
        return None, T(f"las de auto-cdlc; no se pudieron usar las de MuScriptor: {ex}",
                       f"auto-cdlc's; MuScriptor's couldn't be used: {ex}")
    DIAG["bajo"] = {"notas_de": "muscriptor", "modo": BAJO_NOTAS, **cuenta, "propias": len(tab)}
    return nueva, texto_bajo_notas(DIAG["bajo"])


def texto_bajo_notas(b):
    return T(f"las de MuScriptor (experimental): {b['notas']} notas (las de auto-cdlc eran {b['propias']}"
             + (f"; {b['movidas']} cambiadas de octava para que quepan" if b.get("movidas") else "")
             + "). El pulso, los compases y la afinación siguen siendo de auto-cdlc",
             f"MuScriptor's (experimental): {b['notas']} notes (auto-cdlc's were {b['propias']}"
             + (f"; {b['movidas']} moved an octave to fit" if b.get("movidas") else "")
             + "). Beats, bars and tuning are still auto-cdlc's")


def bajo_corregido(an):
    """Whether the song has corrections by hand that belong to its notes (they block an automatic change of bass)."""
    return any((an.get("correcciones") or {}).get(k) for k in BAJO_CORRECCIONES)


def cambiar_bajo(carpeta, nombre, an, quiere, diag):
    """--regenerate --bass-notes: puts the other bass ("own" / "muscriptor") in an (analisis.json's contents, not saved
    here) and keeps the one there was in "bajo_otro". Returns (what DIAG["bajo"] says, the text of the change)."""
    ahora = {k: an.get(k) for k in BAJO_CLAVES}
    corr = an.get("correcciones") or {}
    ahora["correcciones"] = {k: corr[k] for k in BAJO_CORRECCIONES if corr.get(k)}
    ahora["jugabilidad"] = (diag or {}).get("jugabilidad")
    otro, cuenta = an.get("bajo_otro"), {}
    if otro is None:
        if quiere != "muscriptor":
            raise RuntimeError(T("no están guardadas las notas de auto-cdlc de esta canción: vuelve a procesarla",
                                 "auto-cdlc's notes of this song aren't kept: process it again"))
        digitacion = ((diag or {}).get("afinacion") or {}).get("digitacion") or "classic"
        tab, cuenta = tab_de_muscriptor(carpeta, nombre, an["completo"], an["cuerdas"], an.get("cents"), digitacion)
        otro = {"tab": tab, "tecnicas": {}, "tecnicas_modo": "off", "micro": None, "muertas_modo": "off",
                "duraciones_modo": "off", "alturas": dict(ALTURAS_MOVIDAS)}
    for k in BAJO_CLAVES:
        an[k] = otro.get(k)
    # sections stay with the song; the corrections of notes and bars go with the notes they were made on
    corr = {**{k: v for k, v in corr.items() if k not in BAJO_CORRECCIONES and v}, **(otro.get("correcciones") or {})}
    an["correcciones"] = corr if any(k != "sin_aplicar" for k in corr) else None
    an["bajo_notas"], an["bajo_otro"] = quiere, ahora
    n, m = len(an["tab"]), len(ahora["tab"])
    if quiere == "muscriptor":
        info = {"notas_de": "muscriptor", "notas": n, "propias": m, **cuenta}
        texto = T(f"notas del bajo: las de MuScriptor ({n}; las de auto-cdlc, {m}, quedan guardadas)",
                  f"bass notes: MuScriptor's ({n}; auto-cdlc's, {m}, are kept)")
    else:
        info = {"notas_de": "own", "notas": n}
        texto = T(f"notas del bajo: las de auto-cdlc ({n})", f"bass notes: auto-cdlc's ({n})")
    if ahora["correcciones"]:
        texto += T(" [las correcciones hechas a mano se guardan con las notas de antes]",
                   " [the corrections made by hand are kept with the notes there were]")
    return info, texto


# ---------------- tuning chosen by hand (roadmap L1, asked for by a user on 01-01-2027) ----------------
# --regenerate --tuning and Retouch. The notes heard stay; only where they are played changes: a note under the new lowest
# string goes up an octave, and one that had been moved because it didn't fit goes back to its real pitch ("alturas", kept
# since 1.0.4; for songs from before, MuScriptor's come from its cache and auto-cdlc's stay moved). In analisis.json
# "cuerdas" is always the tuning in use; "cuerdas_auto" is the one detected, only while another is set. Both basses
# (J5c) are written again, and "tab_auto" keeps each one's tab in the detected tuning, so "auto" gives back what there was.
def _reafinar_notas(conj, detectada, antes, nuevas, digitacion):
    """One set of notes (analisis.json itself or its "bajo_otro") from the tuning `antes` to `nuevas`. Returns how many
    notes had to move an octave."""
    tab = [[int(x) for x in n] for n in conj["tab"]]
    alturas = {int(k): int(v) for k, v in (conj.get("alturas") or {}).items()}
    q = [[n[0], n[1], alturas.get(n[0], n[2])] for n in tab]
    qa, _ = ajustar_a_rango(q, nuevas)
    abiertas = list(reversed(nuevas))
    guardado = conj.get("tab_auto") if nuevas == detectada else None
    if antes == detectada and not conj.get("tab_auto"):
        conj["tab_auto"] = {"tab": conj["tab"], "tecnicas": conj.get("tecnicas") or {}}
    if guardado:
        conj["tab"], conj["tecnicas"] = guardado["tab"], guardado["tecnicas"]
    else:
        conj["tab"] = digitar(qa, abiertas, digitacion)[0]
        # slides, hammer-ons and bends belong to strings and frets that are no longer these; a dead note stays dead
        conj["tecnicas"] = {k: v for k, v in (conj.get("tecnicas") or {}).items() if v.get("mute")}
    if nuevas == detectada:
        conj["tab_auto"] = None
    conj["alturas"] = alturas_movidas(q, conj["tab"])
    # the notes corrected by hand in the viewer: their pitch is kept (p0 while it doesn't fit) and they are fingered again
    notas = (conj.get("correcciones") or {}).get("notas") or {}
    tocadas = {int(k): e for k, e in notas.items() if "p" in e and int(k) < len(q)}
    if tocadas:
        reales = {i: int(e.get("p0", e["p"])) for i, e in tocadas.items()}
        q2 = [[s0, s1, reales.get(i, p)] for i, (s0, s1, p) in enumerate(q)]
        tab2 = digitar(ajustar_a_rango(q2, nuevas)[0], abiertas, digitacion)[0]
        for i, e in tocadas.items():
            if antes == detectada:
                e["auto"] = [e["p"], e["c"], e["f"]]
            e["p"], e["c"], e["f"] = (int(x) for x in tab2[i][2:5])
            if nuevas == detectada and e.get("auto"):
                e["p"], e["c"], e["f"] = e.pop("auto")
            e.pop("p0", None)
            if e["p"] != reales[i]:
                e["p0"] = reales[i]
    return len(conj["alturas"])


def segunda_afinacion(an, diag):
    """The tuning that came second when the song's was detected (diagnostico.json's "candidatas": the lowest points win), as
    an AFINACIONES name; None if only one was in the running, which is the usual thing, or if there is no record (Q8)."""
    af = (diag or {}).get("afinacion") or {}
    nombres = {a[0]: list(a[1]) for a in AFINACIONES}
    detectada = [int(x) for x in (an or {}).get("cuerdas_auto") or (an or {}).get("cuerdas") or []]
    otras = [x for x in af.get("candidatas") or [] if x.get("afinacion") in nombres and x.get("puntos") is not None]
    if len(otras) < 2 or detectada not in [nombres[x["afinacion"]] for x in otras]:
        return None                     # the candidates aren't those of the tuning the song has
    otras = [x for x in otras if nombres[x["afinacion"]] != detectada]
    return min(otras, key=lambda x: x["puntos"])["afinacion"] if otras else None


def cambiar_afinacion(carpeta, nombre, an, quiere, diag):
    """Puts the tuning `quiere` (an AFINACIONES name, or "auto" for the one detected) in an (analisis.json's contents, not
    saved here). Returns the text of the change, or None if the song already has it."""
    antes = [int(x) for x in an["cuerdas"]]
    detectada = [int(x) for x in an.get("cuerdas_auto") or antes]
    nuevas = detectada if quiere == "auto" else next(list(a[1]) for a in AFINACIONES if a[0] == quiere)
    if nuevas == antes:
        return None
    digitacion = ((diag or {}).get("afinacion") or {}).get("digitacion") or "classic"
    otro = an.get("bajo_otro")
    de_musc = an if an.get("bajo_notas") == "muscriptor" else otro
    if de_musc and de_musc.get("alturas") is None:      # from before 1.0.4: MuScriptor's real pitches are in its cache
        ogg = Path(carpeta) / f"{nombre}.ogg"
        ev = _eventos_muscriptor_guardados(ogg, Path(carpeta) / SUFIJO_MUSCRIPTOR) if ogg.exists() else None
        if ev is not None:
            q, _ = bajo_en_slots(bajo_de_muscriptor(notas_muscriptor_cancion(ogg, Path(carpeta) / SUFIJO_MUSCRIPTOR)),
                                 np.array(an["completo"], float), float(an.get("cents") or 0))
            real = {x[0]: x[2] for x in q}
            de_musc["alturas"] = {str(n[0]): real[n[0]] for n in de_musc["tab"]
                                  if n[0] in real and real[n[0]] != n[2] and (real[n[0]] - n[2]) % 12 == 0}
    movidas = _reafinar_notas(an, detectada, antes, nuevas, digitacion)
    if otro:
        _reafinar_notas(otro, detectada, antes, nuevas, digitacion)
    an["cuerdas"], an["cuerdas_auto"] = nuevas, None if nuevas == detectada else detectada
    nom = lambda cs: next((afin_txt(a[0]) for a in AFINACIONES if list(a[1]) == cs), " ".join(NOTAS_AFIN[p % 12] for p in cs))
    return (T(f"afinación: {nom(nuevas)} ", f"tuning: {nom(nuevas)} ")
            + (T("(la detectada)", "(the one detected)") if nuevas == detectada else
               T(f"(a mano; la detectada era {nom(detectada)})", f"(by hand; the one detected was {nom(detectada)})"))
            + (T(f", {movidas} notas cambiadas de octava para que quepan", f", {movidas} notes moved an octave to fit")
               if movidas else ""))


def _anotar_diag(carpeta, **campos):
    """Updates some fields of a song's diagnostico.json (if it has one)."""
    import json
    ruta = Path(carpeta) / "diagnostico.json"
    try:
        d = json.loads(ruta.read_text(encoding="utf-8"))
        d.update(campos)
        ruta.write_text(json.dumps(d, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    except Exception:
        pass


# ---------------- no-bass version (roadmap A1) ----------------
def es_proyecto_sin_bajo(ruta):
    return Path(ruta).stem.endswith(SUFIJO_SIN_BAJO)


def escribir_proyecto_sin_bajo(proyecto_path):
    """Writes <name>_nobass.rs2dlc next to the song's project: the same arrangements, art, tone and lyrics with the
    audio without bass, its own title ('... (sin bajo)') and its own DLC key, so the game lists it as a song of
    its own (with its own scores) and you can play the bass line over the rest of the band. Returns its path."""
    import json
    proyecto_path = Path(proyecto_path)
    ogg = proyecto_path.with_name(proyecto_path.stem + SUFIJO_SIN_BAJO + ".ogg")
    if not ogg.exists():
        return None
    destino = proyecto_path.with_name(proyecto_path.stem + SUFIJO_SIN_BAJO + ".rs2dlc")
    pr = json.loads(proyecto_path.read_text(encoding="utf-8"))
    titulo = quitar_marca_fiabilidad(pr["Title"]["Value"]) + T(" (sin bajo)", " (no bass)")   # never the C3 tag
    pr["Title"] = {"Value": titulo, "SortValue": a_ascii(titulo)}
    pr["AudioFile"] = {"Path": ogg.name, "Volume": volumen_rocksmith(ogg)}
    meta = {"artista": pr["ArtistName"]["Value"], "titulo": titulo, "album": (pr.get("AlbumName") or {}).get("Value", "")}
    poner_ids(pr, clave_dlc(destino, meta))
    destino.write_text(json.dumps(pr, ensure_ascii=False, indent=2), encoding="utf-8")
    return destino


def compilar_sin_bajo(proyecto_sb, conservar_fecha=False):
    """Builds the no-bass version's .psarc, keeping the main one's build details in DIAG['psarc']."""
    if proyecto_sb is None:
        return [], None
    if not COMPILAR:
        return [], T("desactivada (--no-psarc)", "disabled (--no-psarc)")
    problemas = comprobar_dlc_builder(proyecto_sb)
    if problemas:
        return [], T("el proyecto tiene problemas: ", "the project has problems: ") + "; ".join(problemas)
    principal = DIAG.get("psarc")
    log(T("  Compilando la versión sin bajo...", "  Building the no-bass version..."))
    rutas, error = compilar_psarc(proyecto_sb, CARPETA_PSARC, WWISE, conservar_fecha)
    DIAG["psarc_sin_bajo"] = DIAG.pop("psarc", None)
    if principal is not None:
        DIAG["psarc"] = principal
    _anotar_analisis(Path(proyecto_sb).parent, psarc_sin_bajo=[str(x) for x in rutas])
    return rutas, error


def quitar_version_sin_bajo(proyecto_path, con_psarc=True):
    """Removes the no-bass version of a song: its project, audio and converted audio in the song's folder and,
    with con_psarc, the .psarc files it built (their paths are kept in analisis.json). Returns what it removed."""
    import json
    proyecto_path = Path(proyecto_path)
    base = proyecto_path.with_name(proyecto_path.stem + SUFIJO_SIN_BAJO)
    quitados = []
    for ext in (".rs2dlc", ".ogg", ".wem"):
        f = base.with_suffix(ext)
        if f.exists():
            f.unlink(); quitados.append(f.name)
    an = proyecto_path.parent / ANALISIS
    if con_psarc and an.exists():
        try:
            datos = json.loads(an.read_text(encoding="utf-8"))
        except Exception:
            datos = {}
        for x in datos.get("psarc_sin_bajo") or []:
            if Path(x).suffix == ".psarc" and Path(x).exists():
                Path(x).unlink(); quitados.append(Path(x).name)
        if datos.get("psarc_sin_bajo"):
            _anotar_analisis(proyecto_path.parent, psarc_sin_bajo=[])
    return quitados


def crear_ogg_sin_bajo(carpeta, nombre):
    """For a song processed without the no-bass version: separates its game audio (<name>.ogg, which already has
    the lead-in silence) again and keeps the rest of the mix as <name>_nobass.ogg. Takes as long as separating
    the bass of a new song."""
    import tempfile
    ogg = Path(carpeta) / f"{nombre}.ogg"
    if not ogg.exists():
        return None
    destino = Path(carpeta) / f"{nombre}{SUFIJO_SIN_BAJO}.ogg"
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        wav = tmp / "mezcla.wav"
        ffmpeg("-i", str(ogg), "-ac", "2", "-ar", "44100", str(wav))
        log(T("  Separando el bajo otra vez para la versión sin bajo...", "  Separating the bass again for the no-bass version..."))
        _, resto = separar_bajo(wav, tmp)
        wav_sb = pista_sin_bajo(resto, tmp / "sin_bajo.wav")
        if wav_sb is None:
            return None
        ffmpeg("-i", str(wav_sb), "-ar", "44100", "-ac", "2", "-c:a", "libvorbis", "-q:a", "6", str(destino))
    return destino


def texto_sin_bajo(proyecto_sb, psarcs_sb, error_sb):
    if proyecto_sb is None:
        return (T("no (actívala con no_bass_version = yes en config.txt, o con --regenerate --no-bass-version yes)",
                  "no (turn it on with no_bass_version = yes in config.txt, or --regenerate --no-bass-version yes)")
                if not VERSION_SIN_BAJO else T("no (no se pudo separar el resto de la mezcla)",
                                               "no (the rest of the mix couldn't be separated)"))
    import json
    try:
        titulo = json.loads(Path(proyecto_sb).read_text(encoding="utf-8"))["Title"]["Value"]
    except Exception:
        titulo = Path(proyecto_sb).stem
    txt = T(f"sí, '{titulo}' en el juego", f"yes, '{titulo}' in the game")
    if psarcs_sb:
        return txt + " (" + ", ".join(Path(x).name for x in psarcs_sb) + ")"
    return txt + T(f"; .psarc no generado ({error_sb})", f"; .psarc not built ({error_sb})") if error_sb else txt


def _anotar_analisis(carpeta, **campos):
    """Updates some fields of a song's analisis.json (if it has one)."""
    import json
    an = Path(carpeta) / ANALISIS
    if not an.exists():
        return
    try:
        datos = json.loads(an.read_text(encoding="utf-8"))
        datos.update(campos)
        guardar_analisis(carpeta, datos)
    except Exception:
        pass


def comprobar_tecnicas_xml(raiz, iters):
    """DLC Builder's checks on techniques (InstrumentalChecker), in every level: a linked note has its next note
    on the same string right where its sustain ends, on its fret or the one it slides to; slides and vibrato have
    a sustain; a bend has a step; a hammer-on or pull-off comes from another fret of the same string; no phrase
    starts on a linked note's sustain. Returns the problems found (each kind once)."""
    ms = lambda x: int(round(float(x) * 1000))
    problemas = []
    def mal(texto):
        if texto not in problemas:
            problemas.append(texto)
    for nivel in raiz.find("levels"):
        notas = list(nivel.find("notes"))
        for k, n in enumerate(notas):
            t, cu, f, sus = ms(n.get("time")), n.get("string"), int(n.get("fret")), ms(n.get("sustain", 0))
            if n.get("linkNext") == "1":
                sig = next((m for m in notas[k + 1:] if m.get("string") == cu), None)
                if sig is None:
                    mal("nota enlazada sin nota siguiente")
                elif ms(sig.get("time")) - (t + sus) > 1:
                    mal("nota enlazada que no acaba donde empieza la siguiente")
                elif int(sig.get("fret")) != f and int(n.get("slideTo", -1)) != int(sig.get("fret")):
                    mal("nota enlazada con otro traste")
                if any(t < ti <= t + sus for ti, _ in iters):
                    mal("frase que empieza en el sustain de una nota enlazada")
            if (n.get("slideTo") or n.get("slideUnpitchTo") or n.get("vibrato")) and sus < 5:
                mal("técnica sin sustain")
            if n.get("bend"):
                pasos = [float(b.get("step", 0)) for b in n.iter("bendValue")]
                if not any(p > 0 for p in pasos):
                    mal("bend sin valores")
            if n.get("hopo") == "1":
                prev = next((m for m in reversed(notas[:k]) if m.get("string") == cu), None)
                if prev is None or int(prev.get("fret")) == f:
                    mal("ligado sin nota anterior en otro traste de la cuerda")
    return problemas


def comprobar_dlc_builder(proyecto_path):
    """Repite las comprobaciones de DLC Builder (BuildValidator + InstrumentalChecker) sobre lo generado.
    Devuelve la lista de problemas (vacía si todo pasaría)."""
    import json, xml.etree.ElementTree as ET
    problemas = []
    base = Path(proyecto_path).parent
    pr = json.loads(Path(proyecto_path).read_text(encoding="utf-8"))
    if len(pr.get("DLCKey", "")) < 5: problemas.append("DLCKey demasiado corta")
    if not pr["Title"]["Value"]: problemas.append("título vacío")
    if not pr["ArtistName"]["Value"]: problemas.append("artista vacío")
    for campo in ("AlbumArtFile",):
        if not (base / pr[campo]).exists(): problemas.append(f"falta {pr[campo]}")
    for campo in ("AudioFile", "AudioPreviewFile"):
        if not (base / pr[campo]["Path"]).exists(): problemas.append(f"falta {pr[campo]['Path']}")
    tonos = {t["Key"] for t in pr["Tones"]}
    arr = pr["Arrangements"][0]["Fields"][0]
    if arr["BaseTone"] not in tonos: problemas.append("el tono base no existe")
    if len(arr["Tuning"]) != 6: problemas.append("afinación mal formada")
    raiz = ET.parse(base / arr["XML"]).getroot()
    tiempo = lambda e, a="time": round(float(e.get(a)) * 1000)
    frases = [p.get("name") for p in raiz.find("phrases")]
    iters = [(tiempo(i), int(i.get("phraseId"))) for i in raiz.find("phraseIterations")]
    notas = [(tiempo(n), int(n.get("string")), int(n.get("fret")), float(n.get("sustain", 0)))
             for n in raiz.find("levels")[0].find("notes")]
    anclas = [tiempo(a) for a in raiz.find("levels")[0].find("anchors")]
    beats = [tiempo(b) for b in raiz.find("ebeats")]
    if not notas: problemas.append("no hay notas")
    else:
        if len(iters) >= 2 and notas[0][0] < iters[1][0]: problemas.append("la primera frase contiene notas")
        if "END" not in [f.upper() for f in frases]: problemas.append("falta la frase END")
        fin = next((t for t, pid in iters if frases[pid].upper() == "END"), None)
        if fin is not None and any(t >= fin for t, *_ in notas): problemas.append("hay notas después de END")
        if any(not 0 <= c <= 3 for _, c, _, _ in notas): problemas.append("cuerda fuera del bajo de 4")
        if any(f > 24 for _, _, f, _ in notas): problemas.append("traste mayor que 24")
        if not anclas or anclas[0] > notas[0][0]: problemas.append("falta posición de mano al empezar")
        if notas[-1][0] / 1000 >= float(raiz.findtext("songLength")): problemas.append("notas más allá del final")
    problemas += comprobar_tecnicas_xml(raiz, iters)
    if len(iters) > 100: problemas.append("más de 100 frases")
    if any(b2 <= b1 for b1, b2 in zip(beats, beats[1:])): problemas.append("beats desordenados")
    if any(t2 < t1 for (t1, _), (t2, _) in zip(iters, iters[1:])): problemas.append("frases desordenadas")
    return problemas + comprobar_guitarra(proyecto_path)


def StringValidator_dlckey(texto):
    import re
    return re.sub(r"[^0-9a-zA-Z]", "", texto or "")


def info_audio(ruta):
    """Formato del archivo de entrada (para saber si la calidad de origen limita el resultado)."""
    try:
        import mutagen
        f = mutagen.File(str(ruta))
        i = f.info
        return {"formato": type(f).__name__, "duracion_s": round(float(i.length), 1),
                "kbps": round(getattr(i, "bitrate", 0) / 1000) or None,
                "hz": getattr(i, "sample_rate", None), "canales": getattr(i, "channels", None),
                "tamaño_kb": round(Path(ruta).stat().st_size / 1024)}
    except Exception as ex:
        return {"error": str(ex)[:200]}


def sonoridades(mezcla, bajo):
    """LUFS de la mezcla y del bajo separado: cuanto más bajo el bajo respecto a la mezcla, más difícil."""
    try:
        import soundfile as sf, pyloudnorm
        out = {}
        for nombre, ruta in (("mezcla_lufs", mezcla), ("bajo_lufs", bajo)):
            d, sr = sf.read(str(ruta))
            v = pyloudnorm.Meter(sr).integrated_loudness(d)
            out[nombre] = round(float(v), 1) if np.isfinite(v) else None
        if out["mezcla_lufs"] is not None and out["bajo_lufs"] is not None:
            out["bajo_respecto_mezcla_db"] = round(out["bajo_lufs"] - out["mezcla_lufs"], 1)
        return out
    except Exception as ex:
        return {"error": str(ex)[:200]}


def versiones():
    import importlib.metadata as md, platform
    v = {"auto-cdlc": VERSION, "python": platform.python_version(), "sistema": platform.platform()}
    for paquete in ("numpy", "scipy", "librosa", "madmom", "audio-separator", "onnxruntime", "torch",
                    "PyGuitarPro", "pyloudnorm", "pillow"):
        try:
            v[paquete] = md.version(paquete)
        except Exception:
            v[paquete] = None
    return v


def resumen_tablatura(tab, compases, info_xml):
    """Estadísticas de la tablatura final y mapa de notas por compás (para localizar tramos vacíos)."""
    from collections import Counter
    inicios = [b for b, _ in compases]
    por_compas = np.bincount(np.searchsorted(inicios, np.array([n[0] / 4 + 4 for n in tab]), side="right") - 1,
                             minlength=len(compases))
    duraciones = Counter(int(n[1] - n[0]) for n in tab)
    nombres = Counter(_nombre_nota(n[2]) for n in tab)
    vacios = [i + 1 for i in range(1, len(compases)) if por_compas[i] == 0]
    return {
        "notas": len(tab), "compases": len(compases),
        "notas_por_compas": " ".join(str(int(x)) for x in por_compas),
        "compases_vacios": vacios,
        "duraciones_en_semicorcheas": {str(k): v for k, v in sorted(duraciones.items())},
        "notas_mas_frecuentes": dict(nombres.most_common(8)),
        "notas_con_sustain": sum(1 for n in info_xml["notas"] if n[3] > 0),
        "posiciones_de_mano": len(info_xml["anclas"]),
        "frase_musica_s": round(info_xml["t_musica"], 2), "frase_END_s": round(info_xml["t_end"], 2),
    }


# ---------------- playability index (roadmap B11a) ----------------
UMBRAL_NOTAS_S = 6.0       # notes per second from which a phrase counts as demanding (16ths at 90 BPM)
UMBRAL_CAMBIOS_S = 1.0     # hand position changes per second from which a phrase counts as demanding
UMBRAL_ALT_BASS = 0.25     # share of demanding phrases from which the report suggests the simplified arrangement
UMBRAL_REATAQUE_PCT = 40   # share of split repeated notes in the demanding phrases that gets a warning


def jugabilidad(tab, compases, completo, info_xml, slots_reataque, pad):
    """Notes per second and hand position changes per second in each phrase of the arrangement (4 bars, 8 in
    very long songs), and how many of its notes came from splitting repeated notes (partir_reataques).
    That last figure helps tell a really dense line from one where long notes were split too much."""
    lim, primero = info_xml["frases_lim"], info_xml["frases_compas"]
    t_notas = np.array([n[0] for n in info_xml["notas"]])
    reat = np.array([n[0] in slots_reataque for n in sorted(tab, key=lambda n: n[0])], dtype=bool)
    t_anclas = np.array([a[0] for a in info_xml["anclas"][1:]])
    inicios = np.array([completo[b] for b, _ in compases])
    frases = []
    for k in range(len(lim) - 1):
        a, b = lim[k], lim[k + 1]
        dur = max(b - a, 1e-3)
        dentro = (t_notas >= a - 1e-4) & (t_notas < b - 1e-4)
        n = int(dentro.sum())
        cambios = int(((t_anclas >= a - 1e-4) & (t_anclas < b - 1e-4)).sum()) if len(t_anclas) else 0
        ultimo = max(int(primero[k]), int((inicios < b - 1e-4).sum()))
        frases.append({"compases": f"{primero[k]}-{ultimo}" if ultimo > primero[k] else str(primero[k]),
                       "t": mmss(a - pad), "notas": n, "notas_s": round(n / dur, 2),
                       "cambios_posicion_s": round(cambios / dur, 2),
                       "por_reataque_pct": int(round(100 * float(reat[dentro].mean()))) if n else 0})
    con_notas = [f for f in frases if f["notas"]] or frases[:1]
    exigentes = [f for f in con_notas if f["notas_s"] >= UMBRAL_NOTAS_S or f["cambios_posicion_s"] >= UMBRAL_CAMBIOS_S]
    densa = max(con_notas, key=lambda f: f["notas_s"]) if con_notas else None
    movida = max(con_notas, key=lambda f: f["cambios_posicion_s"]) if con_notas else None
    n_exig = sum(f["notas"] for f in exigentes)
    return {
        "umbral_notas_s": UMBRAL_NOTAS_S, "umbral_cambios_posicion_s": UMBRAL_CAMBIOS_S,
        "notas_s_mediana": round(float(np.median([f["notas_s"] for f in con_notas])), 2) if con_notas else 0,
        "notas_s_max": densa["notas_s"] if densa else 0, "frase_mas_densa": densa and (densa["compases"], densa["t"]),
        "cambios_posicion_s_mediana": round(float(np.median([f["cambios_posicion_s"] for f in con_notas])), 2)
                                      if con_notas else 0,
        "cambios_posicion_s_max": movida["cambios_posicion_s"] if movida else 0,
        "frase_mas_movida": movida and (movida["compases"], movida["t"]),
        "frases": len(con_notas), "frases_exigentes": len(exigentes),
        "por_reataque_pct": int(round(100 * float(reat.mean()))) if len(reat) else 0,
        "por_reataque_en_exigentes_pct": int(round(sum(f["notas"] * f["por_reataque_pct"] for f in exigentes)
                                                   / max(n_exig, 1))),
        "sugerir_alt_bass": bool(exigentes) and len(exigentes) >= UMBRAL_ALT_BASS * len(con_notas),
        "por_frase": frases,
    }


def texto_muertas(info):
    """The report's line on dead notes (B3)."""
    info = info or {}
    elegidas = (info.get("por_motivo") or {}).get("elegida", 0)
    if MUERTAS_MODO != "on":
        return (T("no (desactivadas: mutes = off)", "no (off: mutes = off)")
                + (T(f"; con mutes = on se marcarían {elegidas}", f"; with mutes = on {elegidas} would be marked")
                   if info.get("candidatas") else ""))
    n = info.get("en_el_xml", info.get("en_la_tablatura", 0))
    return (T(f"{n} en la tablatura (una x; solo en los niveles altos de dificultad)",
              f"{n} in the tab (an x; only in the harder difficulty levels)")
            + ("" if info.get("con_resto", True) else T(" [sin el resto de la mezcla para descartar la batería]",
                                                         " [without the rest of the mix to rule out the drums]"))
            + T(". Si alguna no te cuadra al tocar, quítala en el visor (tecla d)",
                ". If one doesn't feel right when playing, remove it in the viewer (key d)"))


def texto_duraciones(info):
    """The report's line on note durations (B14)."""
    info = info or {}
    if DURACIONES_MODO != "on":
        return T("como hasta la 0.9.1 (durations = off): cada nota hasta la siguiente; sustain desde un tiempo",
                 "as up to 0.9.1 (durations = off): each note up to the next; a sustain from one beat on")
    p = info.get("params") or DUR_PARAMS
    return T(f"por la energía del bajo (durations = on): {info.get('acortadas', 0)} notas acortadas, "
             f"{info.get('con_sustain', 0)} de {info.get('notas', 0)} con sustain (corte {p.get('corte_db')} dB bajo "
             f"la nota, silencio {p.get('silencio_db')} dB, sustain desde {p.get('min_tiempos')} tiempos)",
             f"by the bass loudness (durations = on): {info.get('acortadas', 0)} notes shortened, "
             f"{info.get('con_sustain', 0)} of {info.get('notas', 0)} with a sustain (cut {p.get('corte_db')} dB under "
             f"the note, silence {p.get('silencio_db')} dB, sustain from {p.get('min_tiempos')} beats)")


def texto_tecnicas(info):
    """The report's line on techniques (B2): how many of each went into the tab, and with which setting."""
    if TECNICAS_MODO == "off" or not info:
        return T("no (desactivadas en la configuración: techniques = off)",
                 "no (disabled in the configuration: techniques = off)")
    e = info.get("en_el_xml") or {}
    nombres = [("slideTo", "slides", "slides"), ("hopo", "ligados (hammer-on / pull-off)", "hammer-ons / pull-offs"),
               ("bend", "bends", "bends"), ("vibrato", "vibratos", "vibratos"),
               ("slideUnpitchTo", "slides al aire al final", "slides to nowhere")]
    partes = [f"{e[k]} {T(es, en)}" for k, es, en in nombres if e.get(k)]
    modo = T("seguras", "safe") if TECNICAS_MODO == "safe" else T("todas", "all")
    if not partes:
        return T(f"ninguna marcada ({modo})", f"none marked ({modo})")
    return (", ".join(partes) + f" ({modo})"
            + T(". Si alguna no te cuadra al tocar, quítalas con techniques = off y vuelve a procesar",
                ". If one doesn't feel right when playing, turn them off with techniques = off and process again"))


NOMBRES_SECCION_ES = {"intro": "intro", "verse": "estrofa", "prechorus": "preestribillo", "chorus": "estribillo",
                      "bridge": "puente", "solo": "solo", "riff": "riff", "outro": "final"}


def texto_secciones(info):
    """The report's line on the song's structure (A12)."""
    if SECCIONES_MODO != "named":
        return T("fijas, un riff cada 8 compases (sections = fixed)", "fixed, a riff every 8 bars (sections = fixed)")
    if not info or not info.get("secciones"):
        motivo = (info or {}).get("error") or T("canción demasiado corta", "song too short")
        return T(f"no se pudieron buscar ({motivo}); fijas", f"couldn't be found ({motivo}); fixed")
    nombre = (lambda n: NOMBRES_SECCION_ES.get(n, n)) if IDIOMA == "es" else (lambda n: n)
    mmss = lambda t: f"{int(max(t, 0) // 60)}:{int(max(t, 0) % 60):02d}"
    partes = [f"{nombre(s['nombre'])} {mmss(s.get('t', 0.0))}" for s in info["secciones"]]
    origen = T("con la letra", "with the lyrics") if info["info"].get("letra") else T(
        "sin letra: solo intro, riff y final", "without lyrics: only intro, riff and outro")
    prev = info.get("preview")
    txt_prev = T(f"; vista previa desde {mmss(prev)}", f"; preview from {mmss(prev)}") if prev is not None else ""
    return ", ".join(partes) + f" ({origen}{txt_prev})"


def texto_jugabilidad(j, con_alt_bass):
    """The playability block of informe.txt."""
    if not j or not j.get("frases"):
        return ""
    d, m = j["frase_mas_densa"], j["frase_mas_movida"]
    txt = (T("JUGABILIDAD (por frase)", "PLAYABILITY (per phrase)")
           + T(f": {j['notas_s_mediana']:.1f} notas/s de mediana, máx. {j['notas_s_max']:.1f} (compases {d[0]}, {d[1]})",
               f": {j['notas_s_mediana']:.1f} notes/s median, max {j['notas_s_max']:.1f} (bars {d[0]}, {d[1]})")
           + T(f" | cambios de posición: {j['cambios_posicion_s_mediana']:.1f}/s de mediana, "
               f"máx. {j['cambios_posicion_s_max']:.1f}/s (compases {m[0]}, {m[1]})\n",
               f" | position changes: {j['cambios_posicion_s_mediana']:.1f}/s median, "
               f"max {j['cambios_posicion_s_max']:.1f}/s (bars {m[0]}, {m[1]})\n"))
    exig = [f for f in j["por_frase"] if f["notas"] and (f["notas_s"] >= j["umbral_notas_s"]
                                                         or f["cambios_posicion_s"] >= j["umbral_cambios_posicion_s"])]
    if not exig:
        return txt + T("  Ninguna frase exigente (desde {0:.0f} notas/s o {1:.0f} cambio de posición/s).\n",
                       "  No demanding phrase (from {0:.0f} notes/s or {1:.0f} position change/s).\n").format(
                           j["umbral_notas_s"], j["umbral_cambios_posicion_s"])
    lista = ", ".join(f"{f['compases']} ({f['t']})" for f in exig[:8]) + (
        T(f" y {len(exig) - 8} más", f" and {len(exig) - 8} more") if len(exig) > 8 else "")
    txt += T(f"  Frases exigentes (desde {j['umbral_notas_s']:.0f} notas/s o {j['umbral_cambios_posicion_s']:.0f} cambio "
             f"de posición/s): {len(exig)} de {j['frases']}, compases {lista}\n",
             f"  Demanding phrases (from {j['umbral_notas_s']:.0f} notes/s or {j['umbral_cambios_posicion_s']:.0f} position "
             f"change/s): {len(exig)} of {j['frases']}, bars {lista}\n")
    if j["sugerir_alt_bass"]:
        txt += (T("  -> Si se te atragantan, prueba el arreglo simplificado ('Alt. Bass' en el juego).\n",
                  "  -> If they're too hard, try the simplified arrangement ('Alt. Bass' in the game).\n")
                if con_alt_bass else
                T("  -> Si se te atragantan, crea el arreglo simplificado ('Alt. Bass'): tecla e en auto-cdlc.bat, o\n"
                  "     process.bat --regenerate \"output\\<carpeta>\" --simple beat\n",
                  "  -> If they're too hard, add the simplified arrangement ('Alt. Bass'): key e in auto-cdlc.bat, or\n"
                  "     process.bat --regenerate \"output\\<folder>\" --simple beat\n"))
    if j["por_reataque_en_exigentes_pct"] >= UMBRAL_REATAQUE_PCT:
        txt += T(f"  -> En esas frases, el {j['por_reataque_en_exigentes_pct']} % de las notas sale de partir notas repetidas. "
                 "Si en el disco\n     suena una nota larga, prueba split_repeated = no o sube reattack_threshold_db en config.txt.\n",
                 f"  -> In those phrases, {j['por_reataque_en_exigentes_pct']} % of the notes come from splitting repeated notes. "
                 "If the record\n     has one long note there, try split_repeated = no or raise reattack_threshold_db in config.txt.\n")
    return _lanzadores(txt)


# ---------------- per-bar confidence map (roadmap A4) ----------------
MOTIVOS_COMPAS = {"pulso": ("pulso dudoso", "unsure beat"), "tiempo1": ("tiempo 1 dudoso", "doubtful downbeat"),
                  "irregular": ("compás irregular", "odd bar"), "rejilla": ("notas fuera de la rejilla", "notes off the grid"),
                  "tono": ("tono del bajo poco claro", "unclear bass pitch")}
COMPAS_IBI_DESVIO = 0.2     # a beat interval more than 20 % off the local one: unsure beat
COMPAS_AMBIGUAS = 0.6       # 60 % of a bar's notes (at least 3) halfway between two 16ths: notes off the grid
COMPAS_SIN_TONO = 0.5      # half of a bar's notes (at least 2) with no measured pitch: unclear bass pitch


def motivo_compas_txt(codigo):
    return T(*MOTIVOS_COMPAS.get(codigo, (codigo, codigo)))


def confianza_compases(grid, compases, completo, pad, metro, notas, desfase, act, fase_aplicada, extra_notas, beats):
    """The song-level warnings of motivos_revisar, bar by bar: where the beat was guessed or is uneven, where the
    downbeat isn't the strongest beat of its bar, odd bars, bars whose notes don't sit on the 16th grid and bars
    where the bass pitch could hardly be measured. Bar numbers are the .gp5's (bar 1 = the empty COUNT bar)."""
    puestos = np.array((DIAG.get("deteccion_pulso") or {}).get("beats_puestos_s") or [])
    ibi = np.diff(completo)
    pos_notas = np.array([posicion_en_grid(grid, t0 + desfase) + 4 for t0, _, _ in notas])   # beats, with COUNT
    err = (pos_notas * 4) - np.round(pos_notas * 4)
    sin_tono = set((extra_notas or {}).get("sin_tono") or [])
    nota_sin_tono = np.array([t0 in sin_tono for t0, _, _ in notas], dtype=bool)
    # the grid is extended before the first detected beat and after the last one: bars out there are guessed
    primero_real, ultimo_real = (float(beats[0]), float(beats[-1])) if len(beats) else (np.inf, -np.inf)
    por_compas, mapa = [], [" "]
    for i in range(1, len(compases)):
        b, n = compases[i]
        ta, tb = completo[b] - pad, completo[min(b + n, len(completo) - 1)] - pad
        en_compas = (pos_notas >= b - 1e-6) & (pos_notas < b + n - 1e-6)
        n_notas = int(en_compas.sum())
        motivos = []
        local = float(np.median(ibi[max(0, b - 8):b + n + 8]))
        desvio = np.abs(ibi[b:b + n] / max(local, 1e-6) - 1)
        sin_beats = tb <= primero_real or ta >= ultimo_real
        rellenado = len(puestos) and bool(((puestos >= ta - 0.01) & (puestos < tb - 0.01)).any())
        if (len(desvio) and desvio.max() > COMPAS_IBI_DESVIO) or rellenado or (sin_beats and n_notas):
            motivos.append("pulso")
        if act is not None and not fase_aplicada and n >= 2 and not sin_beats:
            fr = [int(round((completo[b + k] - pad) * 100)) for k in range(n)]
            if all(0 <= f < len(act) for f in fr):
                a_ = [float(act[max(0, f - 2):f + 3, 1].max()) for f in fr]
                if int(np.argmax(a_)) != 0:
                    motivos.append("tiempo1")
        if n != metro:
            motivos.append("irregular")
        if n_notas >= 3 and float(np.mean(np.abs(err[en_compas]) > 0.35)) >= COMPAS_AMBIGUAS:
            motivos.append("rejilla")
        if n_notas >= 2 and float(nota_sin_tono[en_compas].mean()) >= COMPAS_SIN_TONO:
            motivos.append("tono")
        mapa.append(str(min(2, len(motivos))))
        if motivos:
            por_compas.append({"compas": i + 1, "t": mmss(ta), "notas": n_notas, "motivos": motivos})
    return {"compases": len(compases) - 1, "dudosos": len(por_compas), "mapa": "".join(mapa),
            "por_compas": por_compas}


def texto_compases(cc, maximo=12):
    """The 'bars worth checking' block of informe.txt: consecutive bars with the same warnings go together."""
    if not cc:
        return ""
    if not cc["dudosos"]:
        return T("COMPASES QUE CONVIENE REVISAR: ninguno\n", "BARS WORTH CHECKING: none\n")
    grupos = []
    for d in cc["por_compas"]:
        g = grupos[-1] if grupos else None
        if g and g["motivos"] == d["motivos"] and d["compas"] == g["hasta"] + 1:
            g["hasta"] = d["compas"]
        else:
            grupos.append({"desde": d["compas"], "hasta": d["compas"], "t": d["t"], "motivos": d["motivos"]})
    txt = T(f"COMPASES QUE CONVIENE REVISAR: {cc['dudosos']} de {cc['compases']}\n",
            f"BARS WORTH CHECKING: {cc['dudosos']} of {cc['compases']}\n")
    for g in grupos[:maximo]:
        cuales = (T(f"compás {g['desde']}", f"bar {g['desde']}") if g["desde"] == g["hasta"]
                  else T(f"compases {g['desde']}-{g['hasta']}", f"bars {g['desde']}-{g['hasta']}"))
        txt += f"  {cuales} ({g['t']}): " + ", ".join(motivo_compas_txt(m) for m in g["motivos"]) + "\n"
    if len(grupos) > maximo:
        txt += T(f"  ... y {len(grupos) - maximo} más (todos en diagnostico.json)\n",
                 f"  ... and {len(grupos) - maximo} more (all in diagnostico.json)\n")
    txt += T("  -> Compruébalos con _clics.mp3 (pulso y compases) y _AB.mp3 (notas). El minuto es el de la canción original.\n",
             "  -> Check them with _clics.mp3 (beat and bars) and _AB.mp3 (notes). The minute is the original song's.\n")
    return txt


def procesar(ruta, salida, forzar):
    import librosa, pretty_midi, soundfile as sf
    global BUSQUEDA_ARTISTA, DURACIONES_MODO
    BUSQUEDA_ARTISTA = None
    a0, t0, f0, _ = metadatos(ruta)
    if f0 == "mixta" and a0 in ("Desconocido", "Unknown"):
        buscar_artista_en_linea(ruta, t0)    # if found, metadatos (and so destino) gives it from now on
    nombre, dest, artista, titulo, fuente, etiquetas = destino(ruta, salida)
    if (dest / f"{nombre}.gp5").exists() and not forzar:
        log(T("  (ya procesada, la salto; usa --force para repetir)", "  (already processed, skipping; use --force to redo it)"))
        return "saltada", ""
    dest.mkdir(parents=True, exist_ok=True)
    global STEMS_CANCION
    STEMS_CANCION = dest if GUARDAR_STEMS else None
    if GUARDAR_STEMS and (dest / "stems").is_dir():
        shutil.rmtree(dest / "stems", ignore_errors=True)    # a song processed again keeps only this run's stems
    (dest / VALORACION).unlink(missing_ok=True)       # roadmap C2: a rating was for the tab that is being replaced
    log(f"  {artista} - {titulo}  ({T('de', 'from')} {fuente_txt(fuente)})")
    t_ini = time.time()
    DIAG.clear()
    DIAG.update({"version": VERSION, "archivo": ruta.name, "huella": _huella(ruta), "artista": artista,
                 "titulo": titulo, "titulo_original": metadatos(ruta)[1],
                 "metadatos": {"fuente": fuente, "carpeta": nombre, "etiquetas": etiquetas},
                 "fecha": time.strftime("%Y-%m-%d %H:%M"), "tiempos_s": {}})
    if BUSQUEDA_ARTISTA:
        DIAG["metadatos"]["artista_en_linea"] = BUSQUEDA_ARTISTA
    reloj = [time.time()]

    def marca(etapa):
        DIAG["tiempos_s"][etapa] = round(time.time() - reloj[0], 1); reloj[0] = time.time()

    DIAG["entrada"] = info_audio(ruta)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        tmp = Path(tmp)
        mezcla = tmp / "mezcla.wav"
        decodificar(ruta, mezcla)
        mezcla_mono = tmp / "mezcla_mono.wav"
        ffmpeg("-i", str(mezcla), "-ac", "1", str(mezcla_mono))
        duracion = sf.info(str(mezcla)).duration
        marca("decodificar")

        # Los beats solo dependen de la mezcla: se detectan en otro hilo mientras se separa el bajo
        # (las dos cosas tardan; a la vez se ahorra casi todo el tiempo de los beats)
        import threading
        precargar_modulos()
        pulso = {}

        def _beats():
            try:
                with fase("pulso"):
                    pulso["r"] = detectar_beats(mezcla_mono)
            except BaseException as ex:      # se relanza en el hilo principal
                pulso["e"] = ex
        hilo = threading.Thread(target=_beats, daemon=True)
        hilo.start()
        log(T("  [1/6] Separando el bajo y detectando beats...", "  [1/6] Separating the bass and detecting beats..."))
        try:
            bajo, resto_mezcla = separar_bajo(mezcla, tmp)
        finally:
            with fase("pulso_en_total"):     # the beats run alongside the separation: only the wait adds up
                hilo.join()                  # nunca dejarlo vivo: escribe en DIAG y usa la carpeta temporal
        marca("separar_bajo_y_beats")
        DIAG["modelo_separacion"] = MODELO_BAJO
        DIAG["sonoridad"] = sonoridades(mezcla, bajo)
        dif = DIAG["sonoridad"].get("bajo_respecto_mezcla_db")
        # measured only (0.8.4): to learn from the bench whether a one-sided low end tells the 1960s mixes apart
        balance = equilibrio_graves(mezcla)
        DIAG["sonoridad"]["graves_izq_menos_der_db"] = balance
        if dif is not None and dif < -35:
            # old stereo mixes put the bass on one side only (the Ramones' first album): before giving up, each
            # channel is separated on its own (doubled to stereo) and the louder bass is kept
            log(T("  Casi no sale bajo; pruebo a separar cada canal por su lado...",
                  "  Hardly any bass came out; trying each channel on its own..."))
            otro = separar_por_canal(mezcla, tmp, dif)
            if otro:
                bajo, resto_mezcla, canal, dif2 = otro
                DIAG["sonoridad"] = {**sonoridades(mezcla, bajo), "graves_izq_menos_der_db": balance,
                                     "canal_separado": canal, "bajo_estereo_db": dif}
                dif = DIAG["sonoridad"].get("bajo_respecto_mezcla_db")
                log(T(f"  Con el canal {canal} sale bajo ({-dif:.0f} dB por debajo de la mezcla).",
                      f"  The {canal} channel has bass ({-dif:.0f} dB below the mix)."))
            marca("separar_por_canal")
        if dif is not None and dif < -35:
            # en las canciones normales el bajo separado queda entre 6 y 18 dB por debajo de la mezcla;
            # a -35 dB o menos lo que se ha separado es ruido: la tablatura saldría inventada
            raise SinBajo(T(f"no parece tener bajo (lo separado está {-dif:.0f} dB por debajo de la mezcla); "
                                 "no genero tablatura",
                                 f"there seems to be no bass (the separated track is {-dif:.0f} dB below the mix); "
                                 "no tab generated"))
        log(T("  [2/6] Compases...", "  [2/6] Bars..."))
        if "e" in pulso:
            raise pulso["e"]
        beats, act, act_alt = pulso["r"]
        with fase("pulso", "pulso_en_total"):
            grid, barras, bpm, conf, irregulares, metro = construir_grid(beats, act, duracion, act_alt)
        marca("beats_y_compases")
        log(T("  [3/6] Transcribiendo notas...", "  [3/6] Transcribing notes..."))
        with fase("transcripcion"):
            y, notas, n_ataques, n_cqt, cents, pua, pitches_pyin, extra_notas = transcribir(bajo, 60.0 / bpm / 4)
        marca("transcribir")
        if SEPARACION_AUTO and notas and "canal_separado" not in DIAG["sonoridad"]:
            otra = probar_demucs(mezcla, tmp, len(notas), 60.0 / bpm / 4, balance)
            if otra:
                bajo, resto_mezcla, (y, notas, n_ataques, n_cqt, cents, pua, pitches_pyin, extra_notas) = otra
            marca("separacion_auto")
        if not notas:
            raise RuntimeError(T("no se ha detectado ninguna nota de bajo", "no bass notes detected"))
        grid, barras, corridos, info_fase = fase_por_bajo(grid, barras, metro, notas, conf)
        DIAG["fase_por_bajo"] = info_fase
        if corridos:
            irregulares = [(i + 1, n) for i, n in irregulares]
            log(T(f"  Tiempo 1 dudoso: los compases se corren {corridos} tiempo(s) para que empiecen donde cambia el bajo",
                  f"  Doubtful downbeat: bars shifted {corridos} beat(s) to start where the bass changes"))
        log(T("  [4/6] Cuantizando y digitando...", "  [4/6] Quantising and fingering..."))
        notas_transcritas, contorno = notas, extra_notas.get("contorno")
        # B3: the low attacks of the rest of the mix (kick, snare) tell the dead notes from the drums leaking in
        resto_graves = graves_del_resto(resto_mezcla)
        notas, q, desfase, ambiguas, afin_nombre, cuerdas, tab, movidas, nota_grave = tab_desde_notas(
            notas, grid, pitches_pyin, contorno, resto_graves)
        alturas = dict(ALTURAS_MOVIDAS)          # real pitches of the notes moved an octave: for --tuning
        guardar_muertas(dest / "muertas.json")
        guardar_duraciones(dest / "duraciones.json")
        if TECNICAS_MODO != "off" and contorno is not None:
            # for banco.py techniques: other thresholds can be tried on this song without the audio
            guardar_contorno(dest / "contorno.npz", contorno, notas_transcritas, grid, pitches_pyin)
        elif (dest / "contorno.npz").exists():
            (dest / "contorno.npz").unlink()
        marca("cuantizar_y_digitar")

        # compás COUNT delante + silencio inicial
        med = float(np.median(np.diff(grid)))
        ibi0 = float(np.mean(np.diff(grid[:5])))
        completo = np.concatenate([[grid[0] - k * ibi0 for k in (4, 3, 2, 1)], grid])
        pad = MARGEN_INICIAL - completo[0]
        completo = completo + pad
        # L2: more silence in front of an early first note; everything below takes it from pad and completo
        extra_ini = silencio_extra(min(tiempo_de_slot(completo, slot_escrito(n[0])) for n in tab))
        pad, completo = pad + extra_ini, completo + extra_ini
        inicios_c = [0] + [4 + int(b) for b in barras]          # inicios de compás (el último = fin)
        fin_notas = max(n[1] for n in tab) / 4 + 4                # en beats, con el COUNT delante
        n_compases = max(2, sum(1 for b in inicios_c[:-1] if b < fin_notas))
        compases = [(inicios_c[i], inicios_c[i + 1] - inicios_c[i]) for i in range(n_compases)]
        completo = completo[:inicios_c[n_compases] + 1]
        tempos = [int(round(60 / np.mean(np.diff(completo[b:b + n + 1])))) for b, n in compases]
        etiquetas = np.zeros(len(completo), dtype=int)
        for b, n in compases:
            etiquetas[b:b + n] = np.arange(1, n + 1)
        etiquetas[-1] = 1
        irregulares = [(i + 2, n) for i, n in irregulares if i + 1 < n_compases]   # nº de compás en el .gp5

        log(T("  [5/6] Escribiendo archivos...", "  [5/6] Writing files..."))
        escribir_svl(dest / f"{nombre}.svl", completo, etiquetas)
        n_gp = escribir_gp5(dest / f"{nombre}.gp5", tab, compases, tempos, artista, titulo, cuerdas)
        cola = max(3.0, completo[-1] - (duracion + pad) + 1.0)
        pad_ms = int(round(pad * 1000))
        ffmpeg("-i", str(mezcla), "-af", f"adelay={pad_ms}|{pad_ms},apad=pad_dur={cola:.2f}",
               "-ar", "44100", "-c:a", "libvorbis", "-q:a", "6", str(dest / f"{nombre}.ogg"))
        # J5c: MuScriptor's bass notes instead of ours; everything written from here on uses the tab in use
        cents_aplicado = cents if abs(cents) >= UMBRAL_CENTS else 0.0
        tab_musc, txt_bajo = bajo_en_tanda(dest, nombre, tab, completo, cuerdas, cents_aplicado, DIGITACION)
        bajo_otro = None
        if tab_musc is not None:
            bajo_otro = {"tab": tab, "tecnicas": {str(k): dict(v) for k, v in TECNICAS.items()},
                         "tecnicas_modo": TECNICAS_MODO,
                         "micro": {str(k): v for k, v in MICRO.items()} if CUANTIZACION == "soft" else None,
                         "muertas_modo": MUERTAS_MODO, "duraciones_modo": DURACIONES_MODO, "alturas": alturas}
            alturas = dict(ALTURAS_MOVIDAS)      # MuScriptor's, from tab_de_muscriptor
            tab, movidas = tab_musc, DIAG["bajo"]["movidas"]
            TECNICAS.clear(); MICRO.clear(); DURACIONES.clear()     # they are measures of our notes
            DURACIONES_MODO = "off"                                 # for this song: the batch puts it back
            n_gp = escribir_gp5(dest / f"{nombre}.gp5", tab, compases, tempos, artista, titulo, cuerdas)
        ogg_sin_bajo = dest / f"{nombre}{SUFIJO_SIN_BAJO}.ogg"
        if VERSION_SIN_BAJO:
            # the song without bass, with the same lead-in silence so it fits the same arrangement
            wav_sb = pista_sin_bajo(resto_mezcla, tmp / "sin_bajo.wav")
            if wav_sb is not None:
                ffmpeg("-i", str(wav_sb), "-af", f"adelay={pad_ms}|{pad_ms},apad=pad_dur={cola:.2f}",
                       "-ar", "44100", "-ac", "2", "-c:a", "libvorbis", "-q:a", "6", str(ogg_sin_bajo))
        elif quitar_version_sin_bajo(dest / f"{nombre}.rs2dlc", con_psarc=False):
            log(T("  (quito la versión sin bajo anterior: no_bass_version está desactivada)",
                  "  (removing the earlier no-bass version: no_bass_version is off)"))

        # proyecto listo para DLC Builder: XML del arreglo, preview, portada y .rs2dlc
        meta = {"artista": artista, "titulo": titulo, **album_y_anio(ruta)}
        caratula = None
        if not SIN_INTERNET:
            if meta.get("album") and _etiqueta_valida(meta["album"]):
                caratula = buscar_album(artista, meta["album"], meta.get("year") if meta.get("year_de_etiqueta") else None)
            if caratula is None:
                caratula = buscar_caratula(artista, titulo)
        if caratula:
            # carátula, álbum y año salen del mismo disco (el original que eligió la búsqueda), para que no
            # aparezca la portada de un disco con el nombre y el año de otro (p. ej. un recopilatorio)
            DIAG.setdefault("caratula", {})["album_de_etiqueta"] = f'{meta["album"]} ({meta["year"]})'
            if caratula["album"]:
                meta["album"] = caratula["album"]
                if caratula["year"]:
                    meta["year"] = caratula["year"]
            elif meta.get("year_de_etiqueta") is False and caratula["year"]:
                meta["year"] = caratula["year"]
        duracion_ogg = sf.info(str(dest / f"{nombre}.ogg")).duration
        # letra (arreglo de voz) de LRCLIB
        lineas_letra = None
        xml_letra, txt_letra = None, T("no (desactivada en la configuración)", "no (disabled in the configuration)")
        # the user's own .lrc goes before LRCLIB, also offline; one without times is left out, and the report says so
        propia, lrc_propio, aviso_lrc = buscar_lrc(dest, ruta) if LETRA else None, "", ""
        if propia is not None:
            try:
                lrc_propio = leer_lrc(propia)
            except OSError:
                pass
            if lrc_propio:
                xml_letra = dest / f"{nombre}_vocals_RS2.xml"
                n_lineas = escribir_letra(xml_letra, lrc_propio, pad, duracion_ogg)
                if n_lineas:
                    lineas_letra = lineas_de_lrc(lrc_propio, pad)
                    DIAG["letra"] = {"origen": "lrc", "archivo": propia.name, "lineas": n_lineas}
                    txt_letra = T(f"sí, {n_lineas} líneas de tu archivo {propia.name}. Sincronizada por líneas: dentro de "
                                  "cada línea las palabras van repartidas, no clavadas",
                                  f"yes, {n_lineas} lines from your file {propia.name}. Synced by line: words within each "
                                  "line are spread out, not exact")
                else:
                    xml_letra, lrc_propio = None, ""
            if not lrc_propio:
                aviso_lrc = T(f" [{propia.name} no se ha usado: no tiene tiempos ([mm:ss.xx]) o está vacío]",
                              f" [{propia.name} wasn't used: it has no times ([mm:ss.xx]) or it's empty]")
                log("  " + aviso_lrc.strip(" []"))
        if lrc_propio:
            pass
        elif LETRA and SIN_INTERNET:
            txt_letra = T("no (sin internet)", "no (offline)")
        elif LETRA:
            rec, intentos = buscar_letra(meta["artista"], meta["titulo"], meta.get("album"), duracion)
            DIAG["letra"] = {"intentos": intentos}
            if rec:
                xml_letra = dest / f"{nombre}_vocals_RS2.xml"
                n_lineas = escribir_letra(xml_letra, rec["syncedLyrics"], pad, duracion_ogg)
                lineas_letra = lineas_de_lrc(rec["syncedLyrics"], pad)
                DIAG["letra"].update({"lrclib_id": rec.get("id"), "album": rec.get("albumName"),
                                      "duracion": rec.get("duration"), "lineas": n_lineas})
                if n_lineas:
                    txt_letra = T(f"sí, {n_lineas} líneas de LRCLIB (disco '{rec.get('albumName')}'). Sincronizada "
                                  "por líneas: dentro de cada línea las palabras van repartidas, no clavadas",
                                  f"yes, {n_lineas} lines from LRCLIB (album '{rec.get('albumName')}'). Synced "
                                  "by line: words within each line are spread out, not exact")
                else:
                    xml_letra, txt_letra = None, T("no: la letra encontrada está vacía", "no: the lyrics found are empty")
            else:
                txt_letra = T("no encontrada en LRCLIB con la misma duración", "not found on LRCLIB with the same length")
        txt_letra += aviso_lrc
        # song structure (A12): named sections, phrases at their starts and the preview at the first chorus
        estructura = None
        if SECCIONES_MODO == "named":
            if lineas_letra is None and not LETRA and not SIN_INTERNET:
                # lyrics off: they are still looked up for the structure (the chorus), not shown in the game
                rec, _ = buscar_letra(meta["artista"], meta["titulo"], meta.get("album"), duracion)
                if rec and rec.get("syncedLyrics"):
                    lineas_letra = lineas_de_lrc(rec["syncedLyrics"], pad)
            try:
                estructura = estructura_cancion(dest / f"{nombre}.ogg", completo, compases, lineas_letra)
            except Exception as e:
                DIAG["estructura"] = {"error": f"{type(e).__name__}: {e}"}
            if estructura:
                for sec in estructura["secciones"]:
                    sec["t"] = round(float(completo[sec["beat"]]) - pad, 2)     # song time (the mp3's), for the report
                DIAG["estructura"] = estructura
            marca("estructura")
        xml_path = dest / f"{nombre}_bass_RS2.xml"
        # Tuning Pitch: sólo si el desvío es grande (si no, 440 para no reafinar en cada canción): cents_aplicado
        info_xml = escribir_xml_rs(xml_path, completo, compases, tab, cuerdas, cents_aplicado,
                                   es_pua(pua), meta, duracion_ogg, estructura=estructura)
        # playability per phrase (B11a) and the per-bar confidence map (A4)
        de_cortes = {int(round(posicion_en_grid(grid, t + desfase) * 4)) for t in extra_notas["cortes"]}
        slots_reataque = set() if bajo_otro else de_cortes
        # Q6: our notes that come from a split, the only ones "fewer notes" joins
        partidas = sorted(de_cortes & {int(n[0]) for n in (bajo_otro["tab"] if bajo_otro else tab)})
        if bajo_otro:
            bajo_otro["partidas"] = partidas
        DIAG["jugabilidad"] = jugabilidad(tab, compases, completo, info_xml, slots_reataque, pad)
        act_usada = act_alt if (DIAG.get("beats") or {}).get("activacion_tiempo_1") == "beat_this_doble" else act
        DIAG["compases_dudosos"] = confianza_compases(grid, compases, completo, pad, metro, notas, desfase, act_usada,
                                                      info_fase.get("aplicada"), extra_notas, beats)
        con_pua = es_pua(pua)
        if VELOCIDAD_AUTO:
            # proporcional al tempo: a 120 BPM la base; a 60 la mitad, a 180 vez y media (con límites para
            # que una canción lentísima no se arrastre ni una rapidísima pase volando)
            velocidad = round(float(np.clip(VELOCIDAD_SCROLL * bpm / 120, *VELOCIDAD_LIMITES)), 2)
            txt_vel = T(f"{velocidad} (automática: {VELOCIDAD_SCROLL} a 120 BPM, esta va a {bpm:.0f})",
                        f"{velocidad} (auto: {VELOCIDAD_SCROLL} at 120 BPM, this one is at {bpm:.0f})")
        else:
            velocidad, txt_vel = VELOCIDAD_SCROLL, f"{VELOCIDAD_SCROLL} ({T('fija', 'fixed')})"
        DIAG["velocidad_scroll"] = velocidad
        # segundo arreglo, simplificado ("Alt. Bass" en el juego)
        xml_simple, txt_simple = None, T("no (desactivado en la configuración)", "no (disabled in the configuration)")
        if ARREGLO_SIMPLE is not None:
            tab_s = tab_simplificada(tab, compases, completo, ARREGLO_SIMPLE)
            if len(tab_s) >= 8 and len(tab_s) <= 0.85 * len(tab):
                xml_simple = dest / f"{nombre}_bass2_RS2.xml"
                escribir_xml_rs(xml_simple, completo, compases, tab_s, cuerdas, cents_aplicado, con_pua, meta,
                                duracion_ogg, principal=False, estructura=estructura)
                txt_simple = T(f"sí, 'Alt. Bass' en el juego: {len(tab_s)} de {len(tab)} notas "
                               f"({NOMBRES_SIMPLE[ARREGLO_SIMPLE]})",
                               f"yes, 'Alt. Bass' in the game: {len(tab_s)} of {len(tab)} notes "
                               f"({NOMBRES_SIMPLE_EN[ARREGLO_SIMPLE]})")
            else:
                txt_simple = T(f"no: simplificado quedaría con {len(tab_s)} de {len(tab)} notas, "
                               "casi igual que el completo (o casi vacío)",
                               f"no: it would have {len(tab_s)} of {len(tab)} notes, "
                               "almost the same as the full one (or almost empty)")
            DIAG["arreglo_simple"] = {"nivel": NOMBRES_SIMPLE[ARREGLO_SIMPLE], "notas": len(tab_s),
                                      "notas_completo": len(tab), "incluido": xml_simple is not None}
        inicio_prev = escribir_preview(dest / f"{nombre}.ogg", dest / f"{nombre}_preview.ogg", duracion_ogg,
                                       inicio_preview(estructura, completo, duracion_ogg), desde=10.0 + extra_ini)
        if estructura:
            DIAG["estructura"]["preview"] = round(inicio_prev - pad, 2)
        portada, origen_portada = crear_portada(ruta, dest / "portada.png", artista, titulo, caratula)
        tono, origen_tono = elegir_tono(meta["artista"], meta["titulo"],
                                        es_pua(pua), bajo)
        escribir_proyecto(dest / f"{nombre}.rs2dlc", meta, xml_path, dest / f"{nombre}.ogg",
                          dest / f"{nombre}_preview.ogg", inicio_prev, portada, cuerdas, cents_aplicado,
                          es_pua(pua), tono,
                          xml_simple=xml_simple, xml_letra=xml_letra, velocidad=velocidad)
        if MARCA_FIABILIDAD:                     # roadmap C3: "[?]" / "[??]" at the end of the title in the game
            poner_marca_fiabilidad(dest / f"{nombre}.rs2dlc", True, nivel_fiabilidad(motivos_revisar(DIAG)))
        txt_guitarra = guitarra_en_tanda(dest / f"{nombre}.rs2dlc")
        problemas = comprobar_dlc_builder(dest / f"{nombre}.rs2dlc")
        proyecto_sb = escribir_proyecto_sin_bajo(dest / f"{nombre}.rs2dlc") if ogg_sin_bajo.exists() else None
        guardar_analisis(dest, {
            "version": VERSION, "nombre": nombre, "completo": completo, "compases": compases, "tab": tab,
            "cuerdas": cuerdas, "alturas": alturas, "cents": cents_aplicado, "indice_pua": pua, "entrada": str(Path(ruta).resolve()), "pua": con_pua, "meta": meta,
            "duracion_ogg": duracion_ogg, "bpm": bpm, "inicio_preview": inicio_prev,
            "portada": Path(portada).name, "letra": xml_letra.name if xml_letra else None,
            "tono": tono, "origen_tono": origen_tono, "velocidad": velocidad,
            "arreglo_simple": ARREGLO_SIMPLE, "dd_inicial": DD_INICIAL, "dd_modo": DD_MODO, "dd_grado": DD_GRADO,
            "pad": pad, "sin_bajo": proyecto_sb is not None,
            "micro": {str(k): v for k, v in MICRO.items()} if CUANTIZACION == "soft" else None,
            "tecnicas_modo": "off" if bajo_otro else TECNICAS_MODO, "tecnicas": {str(k): v for k, v in TECNICAS.items()},
            "bajo_notas": "muscriptor" if bajo_otro else "own", "bajo_otro": bajo_otro,
            "partidas": None if bajo_otro else partidas,
            "muertas_modo": "off" if bajo_otro else MUERTAS_MODO, "duraciones_modo": DURACIONES_MODO, "marca_fiabilidad": MARCA_FIABILIDAD,
            "estructura": {"secciones": estructura["secciones"]} if estructura else None})
        marca("escribir_archivos")
        psarcs, error_psarc = [], T("desactivada (--no-psarc)", "disabled (--no-psarc)")
        if COMPILAR and not problemas:
            log(T("  [6/6] Compilando el .psarc (Wwise + DD)...", "  [6/6] Building the .psarc (Wwise + DD)..."))
            psarcs, error_psarc = compilar_psarc(dest / f"{nombre}.rs2dlc", CARPETA_PSARC, WWISE)
            marca("compilar_psarc")
        psarcs_sb, error_sb = compilar_sin_bajo(proyecto_sb)
        if proyecto_sb is not None:
            marca("compilar_psarc_sin_bajo")
        elif problemas:
            error_psarc = T("no se compila: el proyecto tiene problemas", "not built: the project has problems")

        # MIDI en tiempo real (notas cuantizadas) + A/B
        def t_slot(s):
            b = s / 4; i = int(np.clip(np.floor(b), 0, len(grid) - 2))
            return grid[i] + (b - i) * (grid[i + 1] - grid[i])
        pm = pretty_midi.PrettyMIDI(); inst = pretty_midi.Instrument(program=33, name="Bajo")
        for s0, s1, p, _, _ in tab:
            d = 0.0 if bajo_otro else desfase        # MuScriptor's onsets go to the grid with no lag (J5c)
            inst.notes.append(pretty_midi.Note(velocity=95, pitch=p, start=max(0.0, t_slot(s0) - d),
                                               end=max(0.01, t_slot(s1) - d)))
        pm.instruments.append(inst); pm.write(str(dest / f"{nombre}.mid"))
        sint = pm.synthesize(fs=SR, wave=lambda x: np.sin(x) + 0.35 * np.sin(2 * x) + 0.15 * np.sin(3 * x))
        sint = sint / (np.abs(sint).max() + 1e-9) * 0.9
        n = min(len(y), len(sint))
        sf.write(str(tmp / "ab.wav"), np.stack([y[:n] / (np.abs(y).max() + 1e-9) * 0.9, sint[:n]], axis=1), SR)
        ffmpeg("-i", str(tmp / "ab.wav"), "-b:a", "192k", str(dest / f"{nombre}_AB.mp3"))

        # pista de clics
        yc, _ = librosa.load(str(dest / f"{nombre}.ogg"), sr=44100, mono=True)
        yc = yc * 0.7; tt = np.arange(int(0.03 * 44100)) / 44100
        for i, b in enumerate(completo):
            c = 0.5 * np.sin(2 * np.pi * (1800 if etiquetas[i] == 1 else 1200) * tt) * np.exp(-tt * 120)
            s = int(b * 44100)
            if s + len(c) < len(yc): yc[s:s + len(c)] += c
        sf.write(str(tmp / "clics.wav"), yc / (np.abs(yc).max() + 1e-9) * 0.95, 44100)
        ffmpeg("-i", str(tmp / "clics.wav"), "-b:a", "192k", str(dest / f"{nombre}_clics.mp3"))

    inicio_notas = np.array([n[0] / 4 + 4 for n in tab])
    per = np.bincount(np.searchsorted([b for b, _ in compases], inicio_notas, side="right") - 1)
    nom = lambda m: pretty_midi.note_number_to_name(int(m)).replace("#", "#")
    # --- afinación ---
    txt_afin = (T("AFINACIÓN", "TUNING") + f": {afin_txt(afin_nombre)}  ({T('cuerdas', 'strings')} {' '.join(nom(c) for c in cuerdas)})\n"
                + T(f"  Nota grave repetida más baja: {nom(nota_grave)}", f"  Lowest repeated low note: {nom(nota_grave)}")
                + (T(f" | {movidas} notas sueltas cambiadas de octava para que quepan",
                     f" | {movidas} stray notes moved an octave to fit") if movidas else "") + "\n")
    if afin_nombre == BEAD:
        txt_afin += T("  -> Con un bajo de 5 cuerdas, toca en las cuatro graves (B, E, A, D) sin reafinar; con uno de 4,\n"
                      "     afínalo así (mejor con cuerdas más gruesas). El afinador de Rocksmith te la pedirá al empezar.\n",
                      "  -> On a 5-string bass, play it on the four low strings (B, E, A, D) without retuning; on a 4-string,\n"
                      "     tune it like this (heavier strings help). Rocksmith's tuner will ask for it when the song starts.\n")
    elif afin_nombre != "E estándar":
        txt_afin += T("  -> Ya va en el proyecto (y en el .gp5). Reafina el bajo antes de tocar;\n"
                      "     el afinador de Rocksmith te la pedirá al empezar la canción.\n",
                      "  -> It's already in the project (and in the .gp5). Retune your bass before playing;\n"
                      "     Rocksmith's tuner will ask for it when the song starts.\n")
    # --- desvío en cents ---
    la = 440 * 2 ** (cents / 1200)
    txt_cents = T("REFERENCIA DE AFINACIÓN DE LA GRABACIÓN", "RECORDING'S TUNING REFERENCE") + \
        f": {cents:+.0f} cents ({T('La', 'A')} = {la:.1f} Hz)\n"
    if cents_aplicado:
        txt_cents += T(f"  -> Desvío grande (>= {UMBRAL_CENTS:.0f} cents): va en el proyecto como Tuning Pitch {la:.2f}.\n"
                       "     El afinador de Rocksmith te pedirá afinar así para empastar con el disco.\n",
                       f"  -> Large deviation (>= {UMBRAL_CENTS:.0f} cents): set in the project as Tuning Pitch {la:.2f}.\n"
                       "     Rocksmith's tuner will ask you to tune like this to match the record.\n")
    elif abs(cents) >= 5:
        txt_cents += T(f"  -> Por debajo del umbral ({UMBRAL_CENTS:.0f} cents): se deja en 440 para no reafinar.\n"
                       "     (Sí se ha tenido en cuenta al reconocer las notas.)\n",
                       f"  -> Below the threshold ({UMBRAL_CENTS:.0f} cents): left at 440 so you don't need to retune.\n"
                       "     (It was taken into account when recognising the notes.)\n")
    else:
        txt_cents += T("  -> Prácticamente a 440 Hz: no hace falta tocar nada.\n",
                       "  -> Practically at 440 Hz: nothing to change.\n")
    # --- púa ---
    if np.isnan(pua):
        veredicto = T("sin datos suficientes", "not enough data")
    elif pua >= PUA_UMBRAL_DB:
        veredicto = T("PROBABLEMENTE CON PÚA", "PROBABLY WITH A PICK")
    else:
        veredicto = T("probablemente con dedos", "probably with fingers")
    if not np.isnan(pua) and abs(pua - PUA_UMBRAL_DB) < PUA_MARGEN_DB:
        veredicto += T(" (cerca del umbral: compruébalo de oído)", " (close to the threshold: check by ear)")
    if PUA_FORZADA is not None:
        veredicto = ((T("CON PÚA", "WITH A PICK") if PUA_FORZADA else T("con dedos", "with fingers"))
                     + T(" (fijado para el disco; la detección decía: ", " (set for the album; detection said: ") + veredicto + ")")
    con_pua = es_pua(pua)
    txt_pua = (T("PÚA O DEDOS", "PICK OR FINGERS") + f": {veredicto}  "
               + T(f"[índice {pua:.1f} dB; púa a partir de {PUA_UMBRAL_DB:.0f}]", f"[index {pua:.1f} dB; pick from {PUA_UMBRAL_DB:.0f}]") + "\n"
               + (T("  -> Ya va marcado 'Picked' en el proyecto.\n", "  -> Already marked 'Picked' in the project.\n") if con_pua else
                  T("  -> Si en realidad es con púa, marca 'Picked' en la ficha del arreglo en DLC Builder.\n",
                    "  -> If it's actually played with a pick, tick 'Picked' in the arrangement in DLC Builder.\n")))
    txt_proyecto = (T("PROYECTO DE DLC BUILDER: ", "DLC BUILDER PROJECT: ")
                    + (T(f"{nombre}.rs2dlc listo (pasa las comprobaciones)\n", f"{nombre}.rs2dlc ready (passes the checks)\n")
                       if not problemas else T("con problemas: ", "with problems: ") + "; ".join(problemas) + "\n")
                    + T("  -> Ábrelo en DLC Builder (Project > Open Project, o arrástralo a la ventana) y pulsa Build.\n",
                        "  -> Open it in DLC Builder (Project > Open Project, or drag it onto the window) and press Build.\n"))
    txt_psarc = ("PSARC: " + (", ".join(Path(x).name for x in psarcs) + f"  ({T('en', 'in')} {CARPETA_PSARC})" if psarcs
                  else T("no generado", "not built") + f" ({error_psarc})") + "\n"
                 + ("" if psarcs else T("  -> Puedes compilarlo a mano abriendo el .rs2dlc en DLC Builder.\n",
                                        "  -> You can build it by hand by opening the .rs2dlc in DLC Builder.\n")))
    txt_portada = (T("PORTADA", "ALBUM ART") + f": {origen_portada}" + (f" | {T('álbum', 'album')}: {meta['album']}" if meta['album'] else "")
                   + f" | {T('año', 'year')}: {meta['year']}\n")
    if irregulares:
        txt_irreg = (T(f"Compases irregulares (cambian el {metro}/4): ", f"Odd bars (changing the {metro}/4): ") + ", ".join(
                         T(f"compás {c} en {n}/4", f"bar {c} in {n}/4") + f" ({mmss(completo[compases[c - 1][0]] - pad)})"
                         for c, n in irregulares)
                     + T("\n  -> El minuto es el de la canción original. Ya van en el proyecto y en el .gp5\n"
                         "     (si montas por EOF, acepta importar los compases / time signatures).\n",
                         "\n  -> The minute is the original song's. They're already in the project and in the .gp5\n"
                         "     (if you use EOF, accept importing the time signatures).\n"))
    else:
        txt_irreg = T(f"Compases irregulares: ninguno (todo {metro}/4)\n", f"Odd bars: none (all {metro}/4)\n")
    informe = (T("Canción", "Song") + f": {artista} - {titulo}  ({T('nombre tomado de', 'name taken from')} {fuente_txt(fuente)})\n"
               + T("Archivo", "File") + f": {ruta.name}\n\n" + txt_psarc + txt_proyecto + txt_portada + "\n"
               + txt_afin + txt_cents + txt_pua + T("TONO DEL BAJO EN EL JUEGO", "IN-GAME BASS TONE") + f": {origen_tono}\n"
               + T("NOTAS DEL BAJO", "BASS NOTES") + f": {txt_bajo}\n"
               + T("VELOCIDAD DE SCROLL", "SCROLL SPEED") + f": {txt_vel}\n"
               + T("ARREGLO SIMPLIFICADO", "SIMPLIFIED ARRANGEMENT") + f": {txt_simple}\n"
               + T("SEPARACIÓN DEL BAJO", "BASS SEPARATION") + f": {texto_separacion()}\n"
               + T("VERSIÓN SIN BAJO", "NO-BASS VERSION") + f": {texto_sin_bajo(proyecto_sb, psarcs_sb, error_sb)}\n"
               + T("GUITARRA DE ACOMPAÑAMIENTO", "GUITAR ACCOMPANIMENT") + f": {txt_guitarra}\n"
               + T("LETRA", "LYRICS") + f": {txt_letra}\n"
               + T("TÉCNICAS", "TECHNIQUES") + f": {texto_tecnicas(DIAG.get('tecnicas'))}\n"
               + T("NOTAS MUERTAS", "DEAD NOTES") + f": {texto_muertas(DIAG.get('muertas'))}\n"
               + T("DURACIÓN DE LAS NOTAS", "NOTE DURATIONS") + f": {texto_duraciones(DIAG.get('duraciones'))}\n"
               + T("SECCIONES", "SECTIONS") + f": {texto_secciones(DIAG.get('estructura'))}\n"
               + T("NIVELES DE DIFICULTAD", "DIFFICULTY LEVELS") + f": {texto_dd(DIAG.get('dificultad'))}\n"
               + texto_jugabilidad(DIAG.get("jugabilidad"), xml_simple is not None)
               + texto_compases(DIAG.get("compases_dudosos")) + "\n"
               + T("Tempo mediano", "Median tempo") + f": {bpm:.1f} BPM | {T('compás', 'time signature')}: {metro}/4"
               + (T(" (ternario: 3/4 o 6/8)", " (triple: 3/4 or 6/8)") if metro == 3 else "")
               + f" | {T('confianza del tiempo 1', 'downbeat confidence')}: {conf*100:.0f}%\n"
               + T(f"Ataques detectados: {n_ataques} | notas: {len(notas)} (resueltas por CQT: {n_cqt}) | en la tablatura: {n_gp}\n",
                   f"Onsets detected: {n_ataques} | notes: {len(notas)} (resolved by CQT: {n_cqt}) | in the tab: {n_gp}\n")
               + T(f"Desfase de ataques corregido: {desfase*1000:.0f} ms | notas dudosas al cuantizar: {ambiguas*100:.0f}%\n",
                   f"Onset offset corrected: {desfase*1000:.0f} ms | doubtful notes when quantising: {ambiguas*100:.0f}%\n")
               + T(f"Notas por compás (mediana): {np.median(per):.0f}\n", f"Notes per bar (median): {np.median(per):.0f}\n")
               + T(f"Silencio inicial añadido: {pad:.3f} s | compases: {n_compases} (el 1 es el COUNT, vacío)\n",
                   f"Lead-in silence added: {pad:.3f} s | bars: {n_compases} (bar 1 is the empty COUNT bar)\n")
               + (T(f"  -> {extra_ini:.3f} s son de long_lead_in: la primera nota caía muy pronto\n",
                    f"  -> {extra_ini:.3f} s of it come from long_lead_in: the first note was very early\n") if extra_ini else "")
               + txt_irreg
               + T("TIEMPO POR FASE", "TIME PER PHASE") + f": {texto_fases(cerrar_fases(time.time() - t_ini))}\n"
               + T(f"Tiempo de proceso: {time.time()-t_ini:.0f} s\n", f"Processing time: {time.time()-t_ini:.0f} s\n"))
    (dest / "informe.txt").write_text(informe, encoding="utf-8")
    # diagnóstico completo (para depurar): diagnostico.json en la carpeta y en el registro general
    DIAG["tablatura"] = resumen_tablatura(tab, compases, info_xml)
    DIAG["resultado"] = {"afinacion": afin_nombre, "cents_aplicados": round(cents_aplicado, 1),
                         "pua": es_pua(pua), "pua_fijada": PUA_FORZADA, "indice_pua": round(float(pua), 2),
                         "tempo": round(bpm, 1), "silencio_inicial_s": round(pad, 3), "silencio_extra_s": extra_ini,
                         "portada": origen_portada,
                         "album": meta["album"], "año": meta["year"], "problemas_proyecto": problemas,
                         "psarc": [Path(x).name for x in psarcs], "error_psarc": None if psarcs else error_psarc,
                         "psarc_sin_bajo": [Path(x).name for x in psarcs_sb], "error_psarc_sin_bajo": error_sb,
                         "compases_irregulares": [f"{c}:{n}/4" for c, n in irregulares]}
    DIAG["tiempos_s"]["total"] = round(time.time() - t_ini, 1)
    cerrar_fases(time.time() - t_ini)
    motivos = motivos_revisar(DIAG)
    DIAG["fiabilidad"] = {"nivel": nivel_fiabilidad(motivos), "motivos": motivos,
                          "en_el_titulo": MARCA_FIABILIDAD and bool(motivos)}
    import json
    (dest / "diagnostico.json").write_text(json.dumps(DIAG, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    _PROCESADAS.clear()
    aviso = T("  ¡OJO! tiempo 1 dudoso, revisa con el archivo de clics",
              "  CAREFUL! doubtful downbeat, check it with the clicks file") if conf < 0.6 else ""
    extra = f" | {afin_txt(afin_nombre)}" + (T(" | compás 3/4", " | 3/4 time") if metro == 3 else "") + \
            (f" | Tuning Pitch {cents_aplicado:+.0f} cents" if cents_aplicado else "") + \
            (T(" | púa", " | pick") if es_pua(pua) else "") + \
            (T(f" | {len(irregulares)} compases irregulares", f" | {len(irregulares)} odd bars") if irregulares else "")
    if problemas:
        aviso += T("  ¡OJO! el proyecto tiene problemas, mira el informe", "  CAREFUL! the project has problems, see the report")
    if COMPILAR and not psarcs:
        SIN_PSARC.append((ruta.name, error_psarc))
    extra += " | psarc OK" if psarcs else (T(" | sin psarc: ", " | no psarc: ") + f"{error_psarc}" if COMPILAR else "")
    if psarcs_sb:
        extra += T(" | + versión sin bajo", " | + no-bass version")
    if bajo_otro:
        extra += T(" | notas del bajo de MuScriptor", " | MuScriptor's bass notes")
    if (DIAG.get("guitarra") or {}).get("acordes"):
        extra += T(" | + guitarra de acompañamiento", " | + guitar accompaniment")
    if motivos:
        nivel = {"media": T("media", "medium"), "baja": T("baja", "low")}[DIAG["fiabilidad"]["nivel"]]
        extra += T(f" | fiabilidad {nivel}: ", f" | {nivel} reliability: ") + ", ".join(motivos)
        REVISAR.append((ruta.name, DIAG["fiabilidad"]["nivel"], motivos))
    resumen = T(f"{n_gp} notas, {bpm:.0f} BPM, dudosas {ambiguas*100:.0f}%", f"{n_gp} notes, {bpm:.0f} BPM, doubtful {ambiguas*100:.0f}%") + f"{extra}{aviso}"
    log(f"  OK: {resumen}")
    return "ok", resumen


# ---------------- 7. compilación a .psarc (cdlc-pack, librerías de DLC Builder) ----------------
# ---------------- configuration and folder layout ----------------
# Since 0.5 the user-facing names are in English. Old names are still understood (keys, values and
# command-line options) and an existing install is migrated once (see migrar_instalacion).
CONFIG = AQUI / "config.txt"
CONFIG_VIEJA = AQUI / "configuracion.txt"           # up to 0.4.x
CLAVES_VIEJAS = {                                    # Spanish key (<= 0.4.x) -> English key
    "idioma": "language", "carpeta_psarc": "psarc_folder", "compilar_psarc": "build_psarc",
    "buscar_caratulas": "online", "umbral_cents": "cents_threshold", "dificultad": "difficulty",
    "dificultad_inicial": "start_difficulty", "partir_repetidas": "split_repeated",
    "umbral_reataque_db": "reattack_threshold_db", "tono_crepe": "crepe_pitch", "tono_bajo": "bass_tone",
    "velocidad_scroll": "scroll_speed", "arreglo_simple": "simple_arrangement", "letra": "lyrics",
    "espera_preguntas": "question_timeout", "buscar_actualizaciones": "check_updates",
    "servidor_envios": "upload_server", "enviar_resultados": "send_results",
}
VALORES_VIEJOS = {                                   # Spanish value -> English value, per key
    "*": {"si": "yes", "sí": "yes"},
    "difficulty": {"propia": "own", "ninguna": "none"},
    "simple_arrangement": {"tiempo": "beat", "medio": "half", "medio compas": "half", "medio compás": "half",
                           "compas": "bar", "compás": "bar", "corchea": "eighth", "ninguno": "no"},
    "bass_tone": {"limpio": "clean", "limpio_pua": "clean_pick", "saturado": "overdrive",
                  "distorsion": "distortion", "distorsión": "distortion"},
    "send_results": {"preguntar": "ask"},
}
CARPETAS_VIEJAS = [("entrada", "input"), ("salida", "output"), ("modelos", "models"),
                   ("herramientas", "tools"), ("envios_pendientes", "pending_uploads")]


def _leer_pares(ruta):
    """'key = value' lines of a config file (# starts a comment); keys lower-case, empty values skipped."""
    conf = {}
    if ruta.exists():
        for linea in ruta.read_text(encoding="utf-8-sig").splitlines():
            linea = linea.split("#", 1)[0].strip()
            if "=" in linea:
                k, v = linea.split("=", 1)
                if v.strip().strip('"'):
                    conf[k.strip().lower()] = v.strip().strip('"')
    return conf


def _traducir(clave, valor):
    """English key and value for a (possibly old, Spanish) key and value."""
    clave = CLAVES_VIEJAS.get(clave, clave)
    v = valor.strip()
    nuevo = VALORES_VIEJOS.get(clave, {}).get(v.lower()) or VALORES_VIEJOS["*"].get(v.lower())
    return clave, nuevo or v


def leer_configuracion():
    """config.txt next to the script (or the old configuracion.txt), with keys and values in English."""
    ruta = CONFIG if CONFIG.exists() else CONFIG_VIEJA
    return dict(_traducir(k, v) for k, v in _leer_pares(ruta).items())


def plantilla_config(idioma):
    return AQUI / "templates" / f"config.{'en' if idioma == 'en' else 'es'}.txt"


def escribir_config(valores, idioma):
    """Creates config.txt from the template in the given language, filling in the given values."""
    texto = plantilla_config(idioma).read_text(encoding="utf-8-sig")
    hechas = set()

    def poner(m):
        k = m.group(1).lower()
        if k in valores:
            hechas.add(k)
            return f"{m.group(1)} = {valores[k]}"
        return m.group(0)
    texto = re.sub(r"(?m)^([A-Za-z_]+) *=[^\r\n]*", poner, texto)
    resto = [k for k in valores if k not in hechas]
    if resto:                                        # keys not in the template (e.g. upload_server)
        texto = texto.rstrip() + "\n\n" + "\n".join(f"{k} = {valores[k]}" for k in resto) + "\n"
    CONFIG.write_text(texto.replace("\r\n", "\n").replace("\n", "\r\n"), encoding="utf-8")


def entorno_basico():
    """Settings needed outside a batch (the interface, --regenerate): language, psarc folder, Wwise and
    whether .psarc files can be built. Migrates an old install first. Returns the configuration."""
    global IDIOMA, CARPETA_PSARC, WWISE, COMPILAR, SIN_INTERNET
    IDIOMA = "en" if leer_configuracion().get("language", "es").strip().lower()[:2] == "en" else "es"
    migrar_instalacion()
    conf = leer_configuracion()
    IDIOMA = "en" if conf.get("language", "es").strip().lower()[:2] == "en" else "es"
    no = ("no", "false", "0", "off")
    CARPETA_PSARC = Path(conf.get("psarc_folder") or (AQUI / "psarc"))
    WWISE = buscar_wwise(conf.get("wwise"))
    SIN_INTERNET = conf.get("online", "yes").strip().lower() in no
    COMPILAR = conf.get("build_psarc", "yes").strip().lower() not in no and ruta_cdlc_pack().exists()
    if COMPILAR:
        CARPETA_PSARC.mkdir(parents=True, exist_ok=True)
    global UMBRAL_CENTS, CENTS_DISCO, BAJO_NOTAS
    BAJO_NOTAS = leer_bajo_notas(conf.get("bass_notes"))
    CENTS_DISCO = conf.get("album_cents", "yes").strip().lower() not in no
    try:
        UMBRAL_CENTS = float(conf.get("cents_threshold", UMBRAL_CENTS))
    except ValueError:
        pass
    return conf


def poner_clave(clave, valor):
    """Sets 'clave = valor' in config.txt (replacing the line if the key is there, appending it if not)."""
    texto = CONFIG.read_text(encoding="utf-8-sig")
    linea = f"{clave} = {valor}"
    nuevo, n = re.subn(rf"(?m)^{re.escape(clave)} *=[^\r\n]*", lambda m: linea, texto)
    if not n:
        nuevo = texto.rstrip("\r\n") + f"\r\n\r\n{linea}\r\n"
    CONFIG.write_text(nuevo, encoding="utf-8")


def _raices_steam():
    """Steam's install folder(s), from the registry and the usual place."""
    raices = []
    try:
        import winreg
        for raiz, sub, valor in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", "SteamPath"),
                                 (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", "InstallPath"),
                                 (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", "InstallPath")):
            try:
                with winreg.OpenKey(raiz, sub) as k:
                    raices.append(Path(winreg.QueryValueEx(k, valor)[0]))
            except OSError:
                pass
    except ImportError:
        pass
    if SISTEMA == "win":
        raices.append(Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / "Steam")
    elif SISTEMA == "mac":
        raices.append(Path.home() / "Library" / "Application Support" / "Steam")
    else:   # native, Flatpak and Snap Steam
        h = Path.home()
        raices += [h / ".steam" / "steam", h / ".local" / "share" / "Steam",
                   h / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
                   h / "snap" / "steam" / "common" / ".local" / "share" / "Steam"]
    return raices


def _unidades_locales():
    """Fixed local drives (C:, D:...). Network, CD and USB-stick drives are left out: slow to walk."""
    if SISTEMA == "mac":
        return [Path.home(), Path("/Volumes")]
    if SISTEMA == "linux":
        return [p for p in (Path.home(), Path("/mnt"), Path("/media"), Path("/run/media")) if p.is_dir()]
    import ctypes, string
    unidades = []
    mascara = ctypes.windll.kernel32.GetLogicalDrives()
    for i, letra in enumerate(string.ascii_uppercase):
        if mascara >> i & 1 and ctypes.windll.kernel32.GetDriveTypeW(f"{letra}:\\") == 3:   # 3 = DRIVE_FIXED
            unidades.append(Path(f"{letra}:\\"))
    return unidades


SALTAR_AL_BUSCAR = {"windows", "$recycle.bin", "system volume information", "programdata", "appdata",
                    "recovery", "$windows.~bt", "$windows.~ws", "windowsapps", "node_modules", ".git",
                    "msocache", "perflogs", "intel", "amd", "nvidia", ".cache", ".local", "library", "proc",
                    ".var", "snap", ".npm", ".cargo", ".rustup", "site-packages", ".venv"}


def carpetas_rocksmith(limite_s=30, profundidad=5):
    """Rocksmith 2014 installs on this PC, as their dlc folders: first the Steam libraries (registry and
    libraryfolders.vdf), then a quick walk of the local drives (limited in depth and time) for copies
    elsewhere. A folder counts if it has Rocksmith2014.exe or a dlc folder with .psarc files."""
    import time
    vistas, halladas = set(), []

    def anotar(juego):
        try:
            clave = str(juego.resolve()).lower()
        except OSError:
            return
        if clave in vistas:
            return
        vistas.add(clave)
        dlc = juego / "dlc"
        if (juego / "Rocksmith2014.exe").exists() or (juego / "Rocksmith2014.app").exists() or \
                (dlc.is_dir() and any(dlc.glob("*.psarc"))):
            halladas.append(dlc)

    for raiz in _raices_steam():
        libs = [raiz]
        vdf = raiz / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            texto = vdf.read_text(encoding="utf-8", errors="replace")
            libs += [Path(m.replace("\\\\", "\\")) for m in re.findall(r'"path"\s*"([^"]+)"', texto)]
        for lib in libs:
            anotar(lib / "steamapps" / "common" / "Rocksmith2014")
    fin = time.monotonic() + limite_s
    for unidad in _unidades_locales():
        pila = [(unidad, 0)]
        while pila and time.monotonic() < fin:
            carpeta, nivel = pila.pop()
            try:
                with os.scandir(carpeta) as it:
                    for e in it:
                        if not e.is_dir(follow_symlinks=False) or e.name.lower() in SALTAR_AL_BUSCAR:
                            continue
                        if e.name.lower().replace(" ", "") == "rocksmith2014":     # also "Rocksmith 2014"
                            anotar(Path(e.path))
                        elif nivel < profundidad:
                            pila.append((Path(e.path), nivel + 1))
            except OSError:
                pass
    return halladas


# ---- Q5, from the mp3 to the game: with psarc_folder empty the songs stay in auto-cdlc's psarc folder. When Rocksmith's dlc folder is found,
# the person is asked whether to use it and to copy there the songs it doesn't have. Only copies, only with a yes: nothing is overwritten,
# moved or deleted.
def psarc_que_faltan(origen, dlc):
    """What copying the .psarc files of origen to dlc would do: {"faltan": [files that aren't there], "bytes", "iguales": how many are there with the
    same size, "distintos": [files there with another size: never touched]}. The game also reads dlc's subfolders, so they count."""
    origen, dlc = Path(origen), Path(dlc)
    plan = {"faltan": [], "bytes": 0, "iguales": 0, "distintos": []}
    if not origen.is_dir() or (dlc.is_dir() and origen.resolve() == dlc.resolve()):
        return plan
    hay = {}
    for x in dlc.rglob("*.psarc") if dlc.is_dir() else ():
        hay.setdefault(x.name.lower(), []).append(x.stat().st_size)
    for x in sorted(origen.glob("*.psarc")):
        n = x.stat().st_size
        if x.name.lower() not in hay:
            plan["faltan"].append(x); plan["bytes"] += n
        elif n in hay[x.name.lower()]:
            plan["iguales"] += 1
        else:
            plan["distintos"].append(x)
    return plan


def copiar_psarc(archivos, dlc):
    """Copies those .psarc files to dlc. Each one is written under another name, its size checked, and only then given its own, so the game never
    sees half a song; a file that is already there is left alone. Returns (copied paths, [(name, error)])."""
    dlc, copiados, errores = Path(dlc), [], []
    try:
        dlc.mkdir(parents=True, exist_ok=True)
        falta = sum(Path(x).stat().st_size for x in archivos) - shutil.disk_usage(dlc).free
    except OSError as ex:
        return [], [(dlc.name, str(ex))]
    if falta > 0:
        return [], [(dlc.name, T(f"no caben: faltan {falta / 1e6:.0f} MB libres", f"no room: {falta / 1e6:.0f} MB more are needed"))]
    for x in map(Path, archivos):
        final, parcial = dlc / x.name, dlc / (x.name + ".auto-cdlc")
        mio = False
        try:
            if final.exists():
                raise FileExistsError(T("ya estaba; no se toca", "it was already there; left alone"))
            with open(x, "rb") as f, open(parcial, "xb") as g:
                mio = True
                shutil.copyfileobj(f, g, 1 << 20)
            if parcial.stat().st_size != x.stat().st_size:
                raise OSError(T("la copia no tiene el mismo tamaño", "the copy isn't the same size"))
            if final.exists():
                raise FileExistsError(T("ya estaba; no se toca", "it was already there; left alone"))
            parcial.rename(final)
            mio = False
            if final.stat().st_size != x.stat().st_size:
                raise OSError(T("la copia no tiene el mismo tamaño", "the copy isn't the same size"))
            copiados.append(final)
        except OSError as ex:
            errores.append((x.name, str(ex)))
            if mio:
                parcial.unlink(missing_ok=True)         # only the half copy made here
    return copiados, errores


def texto_copiar_psarc(plan):
    """The plan of psarc_que_faltan in words."""
    n, m = len(plan["faltan"]), len(plan["distintos"])
    return (T(f"{n} .psarc por copiar ({plan['bytes'] / 1e6:.0f} MB)", f"{n} .psarc to copy ({plan['bytes'] / 1e6:.0f} MB)")
            + (T(f"; {plan['iguales']} ya están", f"; {plan['iguales']} already there") if plan["iguales"] else "")
            + (T(f"; {m} están con otro tamaño y no se tocan", f"; {m} there with another size, left alone") if m else ""))


def texto_copiados(copiados, errores):
    return (T(f"{len(copiados)} .psarc copiados y comprobados", f"{len(copiados)} .psarc copied and checked")
            + (T(f"; {len(errores)} no: ", f"; {len(errores)} not: ") + "; ".join(f"{n} ({e})" for n, e in errores[:3]) if errores else ""))


def elegir_carpeta_psarc():
    """Looks for Rocksmith installs and asks where the .psarc files should go. With a single dlc folder found,
    Enter chooses it (the songs show up straight in the game); 0 or, with several, Enter keeps them in the psarc
    folder next to auto-cdlc."""
    log(T("\n  Buscando instalaciones de Rocksmith 2014 (puede tardar hasta medio minuto)...",
          "\n  Looking for Rocksmith 2014 installs (can take up to half a minute)..."))
    dlcs = carpetas_rocksmith()
    if not dlcs:
        log(T("  No he encontrado ninguna; los .psarc irán a la carpeta psarc de auto-cdlc.\n"
              "  Puedes cambiarlo en config.txt, clave psarc_folder.",
              "  None found; the .psarc files will go to auto-cdlc's psarc folder.\n"
              "  You can change it in config.txt, key psarc_folder."))
        return None
    log(T("  ¿Dónde dejo los .psarc? Si eliges una carpeta dlc, las canciones aparecen directamente en el juego.",
          "  Where should the .psarc files go? With a dlc folder, the songs show up straight in the game."))
    for i, d in enumerate(dlcs, 1):
        n = len(list(d.glob("*.psarc"))) if d.is_dir() else 0
        log(f"    {i}. {d}  " + T(f"({n} .psarc)", f"({n} .psarc)"))
    log(T(f"    0. carpeta psarc de auto-cdlc ({AQUI / 'psarc'}); tendrás que copiarlos tú a la carpeta dlc",
          f"    0. auto-cdlc's psarc folder ({AQUI / 'psarc'}); you'll have to copy them to the dlc folder yourself"))
    por_defecto = "1" if len(dlcs) == 1 else "0"
    while True:
        try:
            r = input(T(f"  Número [Intro = {por_defecto}]: ", f"  Number [Enter = {por_defecto}]: ")).strip()
        except EOFError:
            r = ""
        r = r or por_defecto
        if r == "0":
            poner_clave("psarc_folder", "")
            log(T("  Hecho: los .psarc irán a la carpeta psarc de auto-cdlc.",
                  "  Done: the .psarc files will go to auto-cdlc's psarc folder."))
            return None
        if r.isdigit() and 1 <= int(r) <= len(dlcs):
            d = dlcs[int(r) - 1]
            d.mkdir(parents=True, exist_ok=True)
            poner_clave("psarc_folder", str(d))
            log(T(f"  Hecho: los .psarc irán a {d}", f"  Done: the .psarc files will go to {d}"))
            plan = psarc_que_faltan(AQUI / "psarc", d)           # Q5: the ones made before
            if plan["faltan"]:
                log(T("  En la carpeta psarc de auto-cdlc: ", "  In auto-cdlc's psarc folder: ") + texto_copiar_psarc(plan))
                try:
                    r = input(T("  ¿Los copio a esa carpeta? No se borra ni se cambia nada (s/n) [Intro = n]: ",
                                "  Copy them to that folder? Nothing is deleted or changed (y/n) [Enter = n]: ")).strip().lower()
                except EOFError:
                    r = ""
                if r in ("s", "si", "sí", "y", "yes"):
                    log("  " + texto_copiados(*copiar_psarc(plan["faltan"], d)))
            return d


def _copiar_log_a(archivo):
    """During the install, everything shown also goes to install_log.txt (sent if the user agrees)."""
    global log
    original = log

    def log_y_archivo(msg):
        original(msg)
        try:
            with open(archivo, "a", encoding="utf-8") as f:
                f.write(f"{msg}\n")
        except Exception:
            pass
    log = log_y_archivo


def preparar_instalacion(idioma):
    """Called by install.bat once the libraries are in place: migrates an old install, creates config.txt
    in the chosen language, offers Rocksmith's dlc folder for the .psarc files and checks Wwise."""
    global IDIOMA
    IDIOMA = "en" if (idioma or "")[:2].lower() == "en" else "es"
    if os.environ.get("AUTO_CDLC_INSTALL_LOG"):
        _copiar_log_a(os.environ["AUTO_CDLC_INSTALL_LOG"])
        log(f"[4/4] setup: auto-cdlc {VERSION}, {sys.platform}")
    migrar_instalacion()
    if SISTEMA != "win" and not ruta_cdlc_pack().exists():
        # install.bat downloads it with PowerShell; on Linux and macOS it's done here
        nombre = f"cdlc-pack-{rid_cdlc_pack()}.zip"
        log(T(f"  Descargando cdlc-pack ({nombre}), el compilador de .psarc...",
              f"  Downloading cdlc-pack ({nombre}), the .psarc builder..."))
        try:
            tmp = Path(tempfile.mkdtemp(prefix="auto-cdlc-pack-"))
            _bajar(f"{REPO}/releases/latest/download/{nombre}", tmp / nombre)
            instalar_cdlc_pack(tmp / nombre)
            log("[3/4] cdlc-pack: downloaded")
        except Exception as ex:
            log(T(f"  No se ha podido descargar ({ex}). Sin él no se crean los .psarc, solo los proyectos de\n"
                  f"  DLC Builder. Bájalo de {REPO}/releases y descomprímelo en tools/cdlc-pack",
                  f"  Download failed ({ex}). Without it no .psarc files are built, only the DLC Builder\n"
                  f"  projects. Get it from {REPO}/releases and unzip it into tools/cdlc-pack"))
            log("[3/4] cdlc-pack: download FAILED")
    if SISTEMA == "linux" and not shutil.which("wine"):
        log(T("  Aviso: no encuentro Wine. En Linux, Wwise (que convierte el audio) funciona con Wine:\n"
              "  instálalo con el gestor de paquetes (por ejemplo: sudo apt install wine).",
              "  Warning: Wine not found. On Linux, Wwise (which converts the audio) runs through Wine:\n"
              "  install it with your package manager (for example: sudo apt install wine)."))
    if not CONFIG.exists():
        escribir_config({"language": IDIOMA}, IDIOMA)
    elif not leer_configuracion().get("language"):
        poner_clave("language", IDIOMA)
    conf = leer_configuracion()
    IDIOMA = "en" if conf.get("language", IDIOMA)[:2].lower() == "en" else "es"
    ww = buscar_wwise(conf.get("wwise"))
    if ww:
        log(T(f"  Wwise encontrado: {ww}", f"  Wwise found: {ww}"))
    elif WWISE_NO_VALIDAS:
        log("  " + T("AVISO: ", "WARNING: ") + texto_wwise_no_valida())
    else:
        log(T("  AVISO: no encuentro Wwise. Hace falta para convertir el audio al formato de Rocksmith.\n"
              "  Instala Wwise 2019, 2021, 2022 o 2023 desde https://ignition4.customsforge.com/tools/wwise\n"
              "  o pon su carpeta en config.txt, clave wwise.",
              "  WARNING: Wwise not found. It's needed to convert the audio to Rocksmith's format.\n"
              "  Install Wwise 2019, 2021, 2022 or 2023 from https://ignition4.customsforge.com/tools/wwise\n"
              "  or put its folder in config.txt, key wwise."))
        if SISTEMA == "linux":
            log(T("  En Linux: instala la versión de Windows de Wwise con Wine (en ~/.wine), como pide DLC Builder.\n"
                  "  Detalles en docs/es/instalacion.md, apartado Linux.",
                  "  On Linux: install the Windows version of Wwise with Wine (in ~/.wine), as DLC Builder does.\n"
                  "  Details in docs/en/installation.md, Linux section."))
        elif SISTEMA == "mac":
            log(T("  En Mac: instálalo con el Audiokinetic Launcher; tiene que quedar en /Applications/Audiokinetic.",
                  "  On Mac: install it with the Audiokinetic Launcher; it must end up in /Applications/Audiokinetic."))
    if not conf.get("psarc_folder"):
        elegir_carpeta_psarc()
    return 0


def _mover_contenido(viejo, nuevo):
    """Moves everything in folder 'viejo' into 'nuevo' (merging subfolders). If a file exists in both,
    the one in 'nuevo' wins (it comes from the newer release). Removes 'viejo' once empty."""
    nuevo.mkdir(parents=True, exist_ok=True)
    for x in list(viejo.iterdir()):
        y = nuevo / x.name
        if x.is_dir() and y.is_dir():
            _mover_contenido(x, y)
        elif not y.exists():
            shutil.move(str(x), str(y))
        elif x.is_file():
            x.unlink()
    try:
        viejo.rmdir()
    except OSError:
        pass


def migrar_instalacion():
    """One-off migration of a 0.4.x install to the English layout: folders (entrada -> input,
    salida -> output, modelos -> models, herramientas -> tools, envios_pendientes -> pending_uploads),
    configuracion.txt -> config.txt (keeping a .bak copy) and files that are no longer used.
    Safe to run every time: it does nothing when there is nothing to migrate."""
    hecho = []
    for viejo, nuevo in CARPETAS_VIEJAS:
        if (AQUI / viejo).is_dir():
            try:
                _mover_contenido(AQUI / viejo, AQUI / nuevo)
                hecho.append(f"{viejo} -> {nuevo}")
            except Exception as ex:
                log(f"  ! {viejo} -> {nuevo}: {ex}")
    for viejo, nuevo in (("procesadas", "processed"), ("descartadas", "discarded")):
        if (AQUI / "input" / viejo).is_dir():
            _mover_contenido(AQUI / "input" / viejo, AQUI / "input" / nuevo)
    if (AQUI / "output" / "ajustes_discos.json").exists() and not (AQUI / "output" / "album_settings.json").exists():
        (AQUI / "output" / "ajustes_discos.json").rename(AQUI / "output" / "album_settings.json")
    if CONFIG_VIEJA.exists() and not CONFIG.exists() and plantilla_config("es").exists():
        viejos = dict(_traducir(k, v) for k, v in _leer_pares(CONFIG_VIEJA).items())
        idioma = "en" if viejos.get("language", "es")[:2].lower() == "en" else "es"
        escribir_config(viejos, idioma)
        CONFIG_VIEJA.replace(AQUI / "configuracion.txt.bak")
        hecho.append("configuracion.txt -> config.txt")
    for obsoleto in ("cdlc_bajo.py", "configuracion.en.txt", "procesar.bat.nuevo", "instalar.bat.nuevo"):
        try:
            (AQUI / obsoleto).unlink()
        except OSError:
            pass
    if hecho:
        log(T("Instalación adaptada a los nombres nuevos (en inglés): ",
              "Install updated to the new (English) names: ") + ", ".join(hecho)
            + T(". Tu configuración anterior queda en configuracion.txt.bak.",
                ". Your previous configuration is kept in configuracion.txt.bak.")
            * ("configuracion.txt -> config.txt" in hecho))
    if not CONFIG.exists() and not CONFIG_VIEJA.exists() and plantilla_config(IDIOMA).exists():
        escribir_config({"language": IDIOMA} if IDIOMA == "en" else {}, IDIOMA)
    migrar_separacion()


def _bloque_clave(lineas, clave):
    """(start, end) of the comment lines just above 'clave = ...' plus that line, or None."""
    for i, l in enumerate(lineas):
        if re.match(rf"^{clave} *=", l):
            ini = i
            while ini > 0 and lineas[ini - 1].lstrip().startswith("#"):
                ini -= 1
            return ini, i + 1
    return None


def migrar_separacion():
    """0.8.7 (roadmap B8): separation_model = auto is the new default. A config.txt that still has the old
    default untouched (separation_model = mdx under the comment that called mdx the default) gets the new
    block; one where the user changed the value or the comment is left alone. Returns True if it changed it."""
    if not CONFIG.exists():
        return False
    try:
        texto = CONFIG.read_text(encoding="utf-8-sig")
        lineas = texto.splitlines()
        b = _bloque_clave(lineas, "separation_model")
        if not b or not re.match(r"^separation_model *= *mdx *$", lineas[b[1] - 1].strip()):
            return False
        viejo = [l for l in lineas[b[0]:b[1] - 1] if re.match(r"^#\s+mdx\s+->.*\((por defecto|default)\)", l.strip())]
        if not viejo:
            return False
        idioma = "es" if "por defecto" in viejo[0] else "en"
        nuevas = plantilla_config(idioma).read_text(encoding="utf-8-sig").splitlines()
        bn = _bloque_clave(nuevas, "separation_model")
        if not bn:
            return False
        lineas[b[0]:b[1]] = nuevas[bn[0]:bn[1]]
        salto = "\r\n" if b"\r\n" in CONFIG.read_bytes() else "\n"
        CONFIG.write_bytes((salto.join(lineas) + salto).encode("utf-8"))   # bytes: no newline translation
    except Exception:
        return False
    log(T("config.txt: la separación del bajo pasa a 'auto' (MDX y Demucs, el nuevo valor por defecto). Para la "
          "vía rápida de siempre, pon separation_model = mdx.",
          "config.txt: bass separation is now 'auto' (MDX and Demucs, the new default). For the usual fast way, "
          "set separation_model = mdx."))
    return True


def rid_cdlc_pack():
    """Which cdlc-pack build this machine needs (the release has one zip per system)."""
    import platform
    if SISTEMA == "win":
        return "win-x64"
    if SISTEMA == "mac":
        return "osx-arm64" if platform.machine() == "arm64" else "osx-x64"
    return "linux-x64"


def instalar_cdlc_pack(zip_path):
    """Unzips a cdlc-pack build into tools/cdlc-pack. zipfile doesn't keep the 'executable' bit, so on Linux
    and macOS it's set again (and macOS's download quarantine is lifted)."""
    import zipfile
    destino = AQUI / "tools" / "cdlc-pack"
    destino.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as z:
        z.extractall(destino)
    if SISTEMA != "win":
        for f in [destino / "cdlc-pack", *(destino / "Tools").glob("*")]:
            if f.is_file() and f.suffix not in (".bin", ".zip", ".txt"):
                f.chmod(0o755)
        if SISTEMA == "mac":
            subprocess.run(["xattr", "-dr", "com.apple.quarantine", str(destino)], capture_output=True)


def ruta_cdlc_pack():
    if os.environ.get("CDLC_PACK"):
        return Path(os.environ["CDLC_PACK"])
    return AQUI / "tools" / "cdlc-pack" / ("cdlc-pack.exe" if SISTEMA == "win" else "cdlc-pack")


WWISE_SUBRUTA = Path("Authoring") / "x64" / "Release" / "bin" / "WwiseConsole.exe"


WWISE_VALIDAS = (2019, 2021, 2022, 2023)       # what Rocksmith2014.NET has project templates for
WWISE_NO_VALIDAS = []                           # [(path, version)] found but not usable, for the messages


def version_wwise(exe):
    """Major version (year) of a WwiseConsole.exe, read from the file's version info like cdlc-pack does;
    from the folder name if that fails. None if unknown."""
    exe = str(exe)
    if os.name == "nt":
        try:
            import ctypes
            from ctypes import wintypes
            v = ctypes.windll.version
            n = v.GetFileVersionInfoSizeW(exe, None)
            if n:
                buf = ctypes.create_string_buffer(n)
                p, largo = ctypes.c_void_p(), wintypes.UINT()
                if v.GetFileVersionInfoW(exe, 0, n, buf) and \
                        v.VerQueryValueW(buf, "\\", ctypes.byref(p), ctypes.byref(largo)) and largo.value >= 52:
                    info = ctypes.cast(p, ctypes.POINTER(ctypes.c_uint32 * 13)).contents
                    return info[4] >> 16          # VS_FIXEDFILEINFO.dwProductVersionMS, high word
        except Exception:
            pass
    m = re.search(r"(20[12]\d)", exe)
    return int(m.group(1)) if m else None


def texto_sin_wwise():
    """Short reason for a song without .psarc because Wwise isn't installed, with what to do (shown per song,
    in the log line, the report and the interface)."""
    lanzador = "process.bat" if SISTEMA == "win" else "process.sh"
    return T(f"Wwise no está instalado (hace falta 2019, 2021, 2022 o 2023, de "
             f"https://ignition4.customsforge.com/tools/wwise); instálalo y ejecuta {lanzador} --rebuild",
             f"Wwise isn't installed (2019, 2021, 2022 or 2023 is needed, from "
             f"https://ignition4.customsforge.com/tools/wwise); install it and run {lanzador} --rebuild")


def texto_wwise_no_valida():
    """Explains that the Wwise found is a version Rocksmith's tools can't use, and what to do."""
    vistas = ", ".join(f"{v or '?'} ({Path(r).parents[4] if len(Path(r).parents) > 4 else r})" for r, v in WWISE_NO_VALIDAS)
    return T(f"Wwise encontrado, pero en una versión que no sirve: {vistas}.\n"
             "  Para Rocksmith hace falta la 2019, 2021, 2022 o 2023 (la 2024 y posteriores no valen).\n"
             "  En el Audiokinetic Launcher instala también la 2023.1 (pueden convivir varias versiones) y\n"
             "  después ejecuta process.bat --rebuild para crear los .psarc que faltan.",
             f"Wwise found, but in a version that won't work: {vistas}.\n"
             "  Rocksmith needs 2019, 2021, 2022 or 2023 (2024 and later don't work).\n"
             "  In the Audiokinetic Launcher also install 2023.1 (several versions can live side by side),\n"
             "  then run process.bat --rebuild to build the missing .psarc files.")


def buscar_wwise(configurado=None):
    """Path to a WwiseConsole.exe of a version Rocksmith's tools accept (2019/2021/2022/2023). The
    configuration may give the .exe or the Wwise folder; otherwise it tries WWISEROOT (on any drive, even
    if the folder name has no year) and every Wwise in the usual Program Files folders. Versions that don't
    work (2024 and later) are skipped and noted in WWISE_NO_VALIDAS. None if no usable one is found."""
    WWISE_NO_VALIDAS.clear()
    candidatas = []
    for base in (configurado, os.environ.get("WWISEROOT")):
        if base:
            b = Path(base.strip().strip('"'))
            candidatas += [b, b / WWISE_SUBRUTA]
    if SISTEMA == "win":
        sitios = [os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles")]
    elif SISTEMA == "mac":
        sitios = ["/Applications"]
    else:   # the Windows Wwise, installed with Wine (what DLC Builder does on Linux)
        prefijo = Path(os.environ.get("WINEPREFIX") or Path.home() / ".wine") / "drive_c"
        sitios = [str(prefijo / "Program Files (x86)"), str(prefijo / "Program Files")]
    for pf in sitios:
        if pf and (Path(pf) / "Audiokinetic").is_dir():
            for d in sorted((Path(pf) / "Audiokinetic").glob("Wwise*"), reverse=True):
                candidatas.append(d / WWISE_SUBRUTA)
                candidatas.append(d / "Wwise.app" / "Contents" / "Tools" / "WwiseConsole.sh")   # macOS
    for base in (configurado, os.environ.get("WWISEROOT")):    # a Mac folder given in the configuration
        if base:
            candidatas.append(Path(base.strip().strip('"')) / "Wwise.app" / "Contents" / "Tools" / "WwiseConsole.sh")
    vistas = set()
    for c in candidatas:
        if c.is_file() and c.name.lower() in ("wwiseconsole.exe", "wwiseconsole.sh") and str(c).lower() not in vistas:
            vistas.add(str(c).lower())
            v = version_wwise(c)
            if v is None or v in WWISE_VALIDAS:
                return str(c)
            WWISE_NO_VALIDAS.append((str(c), v))
    return None


def _sufijo_psarc(proyecto):
    """cdlc-pack names the .psarc 'Artist_Title_v1_p.psarc'. Two processed songs with the same artist and
    title (from before 0.5.2, when the album wasn't added to repeated titles) would overwrite each other's
    file, so the one with a new-style key gets it in the name: 'Artist_Title_v1_k3x9qa_p.psarc'."""
    import json
    try:
        pr = json.loads(Path(proyecto).read_text(encoding="utf-8"))
        clave, art, tit = pr["DLCKey"], pr["ArtistName"]["Value"], quitar_marca_fiabilidad(pr["Title"]["Value"])
    except Exception:
        return ""
    vieja = "cb" + StringValidator_dlckey(a_ascii(art))[:5] + StringValidator_dlckey(a_ascii(tit))[:5]
    if clave == vieja or len(clave) <= len(vieja):
        return ""
    yo = (_normalizar(art), _normalizar(tit))
    for otro in Path(proyecto).parent.parent.glob("*/*.rs2dlc"):
        if otro.parent == Path(proyecto).parent:
            continue
        try:
            o = json.loads(otro.read_text(encoding="utf-8"))
            if (_normalizar(o["ArtistName"]["Value"]), _normalizar(quitar_marca_fiabilidad(o["Title"]["Value"]))) == yo:
                return "_" + clave[-6:]
        except Exception:
            pass
    return ""


def _prefijo_psarc(proyecto):
    """cdlc-pack names the .psarc after the name the artist is sorted by. Without its "The" (orden_artista) the file
    would change its name and the one built by an earlier version would stay in the game's folder as a repeated song:
    'The-' is put back, so 'The-Waterboys_Title_v1_p.psarc' is still called the same."""
    import json
    try:
        a = json.loads(Path(proyecto).read_text(encoding="utf-8-sig"))["ArtistName"]
        articulo = _articulo(a["Value"])
        return articulo.strip() + "-" if articulo and a["SortValue"] == orden_artista(a["Value"]) else ""
    except Exception:
        return ""


def compilar_psarc(proyecto, carpeta, wwise=None, conservar_fecha=False):
    """Converts the audio with Wwise, generates the DD and packs the song. Returns (psarc_paths, error).
    conservar_fecha: a .psarc that replaces one with the same name keeps that one's date (roadmap Q7: the songs that are
    only regenerated don't go to the top of a folder sorted by date); one that wasn't there gets its own."""
    import tempfile
    exe = ruta_cdlc_pack()
    if not exe.exists():
        return [], T(f"no encuentro {exe}", f"{exe} not found")
    sufijo, prefijo = _sufijo_psarc(proyecto), _prefijo_psarc(proyecto)
    aparte = bool(sufijo or prefijo)
    poner_autor(proyecto)
    fechas = {}
    if conservar_fecha and Path(carpeta).is_dir():
        for x in Path(carpeta).glob("*.psarc"):
            try:
                fechas[x.name.lower()] = x.stat()
            except OSError:
                pass
    destino_final, carpeta = Path(carpeta), (Path(tempfile.mkdtemp(prefix="auto-cdlc-psarc-")) if aparte else carpeta)
    args = [str(exe), str(proyecto), "--salida", str(carpeta)]
    if wwise:
        args += ["--wwise", wwise]
    if SISTEMA == "mac":
        args += ["--solo-mac"]          # Rocksmith for Mac loads *_m.psarc
    if DD_MODO == "ninguna":
        args += ["--sin-dd"]
    t0 = time.time()
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    rutas = [l.split("PSARC:", 1)[1].strip() for l in r.stdout.splitlines() if l.startswith("PSARC:")]
    if aparte:      # built apart so it can't overwrite another song's file; moved in under its own name
        movidas = []
        for x in rutas:
            x = Path(x)
            if x.exists():
                base, _, plataforma = x.stem.rpartition("_")
                destino_final.mkdir(parents=True, exist_ok=True)
                nuevo = destino_final / f"{prefijo}{base}{sufijo}_{plataforma}{x.suffix}"
                shutil.move(str(x), str(nuevo))
                movidas.append(str(nuevo))
        rutas = movidas
        shutil.rmtree(carpeta, ignore_errors=True)
    for x in rutas if r.returncode == 0 else []:
        antes = fechas.get(Path(x).name.lower())
        if antes is not None:
            try:
                os.utime(x, ns=(antes.st_atime_ns, antes.st_mtime_ns))
            except OSError:
                pass                    # only the date: the .psarc is fine
    DIAG["psarc"] = {"codigo_salida": r.returncode, "segundos": round(time.time() - t0, 1),
                     "salida": r.stdout.strip().splitlines()[-15:], "errores": r.stderr.strip().splitlines()[-15:],
                     "tamaño_kb": [round(Path(x).stat().st_size / 1024) for x in rutas if Path(x).exists()]}
    verif = [l[6:].strip() for l in r.stdout.splitlines() if l.startswith("VERIF ")]
    if verif:  # what is really inside the psarc (DD levels, phrases, notes at the top level)
        DIAG["psarc"]["verificacion"] = verif
        for l in verif:
            if "notas_max=" in l and "niveles=" in l:
                niveles = int(l.split("niveles=")[1].split()[0])
                if niveles < 2:
                    log(T("  AVISO: el psarc solo tiene un nivel de dificultad (sin DD no habrá porcentaje)",
                          "  WARNING: the psarc has only one difficulty level (without DD there's no percentage)"))
                if "notas_puntuables=" in l:
                    puntuables = float(l.split("notas_puntuables=")[1].split()[0])
                    maximas = int(l.split("notas_max=")[1].split()[0])
                    if abs(puntuables - maximas) > 0.5:
                        log(T(f"  AVISO: el juego puntuará sobre {puntuables:.0f} notas y la canción tiene {maximas}",
                              f"  WARNING: the game will score {puntuables:.0f} notes and the song has {maximas}"))
    if r.returncode != 0 or not rutas:
        todo = (r.stderr or "") + (r.stdout or "")
        m = re.search(r"Unsupported Wwise version \(([^)]*)\)", todo)
        if m:
            return [], T(f"Wwise {m.group(1)} no vale, hace falta 2019, 2021, 2022 o 2023",
                         f"Wwise {m.group(1)} won't work, it needs 2019, 2021, 2022 or 2023")
        if re.search(r"Could not (?:find|locate) Wwise", todo):
            return [], texto_sin_wwise()
        # the real cause is the last ERROR line (the last line of the output is only the step it was in)
        detalle = [l.strip() for l in todo.strip().splitlines() if l.strip()]
        errores = [l for l in detalle if l.upper().startswith("ERROR")]
        if errores:
            return [], errores[-1].split(":", 1)[1].strip() if ":" in errores[-1] else errores[-1]
        return [], (detalle[-1] if detalle else f"código {r.returncode}")
    return rutas, None


class Registro:
    """Batch log (output/log_*.txt): one line per song + full reports + detailed errors.
    Rewritten after every song, so it's useful even if the process is cut short."""
    def __init__(self, ruta, total, forzar):
        import platform
        self.ruta, self.total, self.inicio = Path(ruta), total, time.time()
        self.cabecera = (f"{T('REGISTRO', 'LOG')} auto-cdlc {VERSION} | {time.strftime('%Y-%m-%d %H:%M')} | {T('idioma', 'language')} {IDIOMA}\n"
                         f"{T('Sistema', 'System')}: {platform.platform()} | Python {platform.python_version()}\n"
                         f"{T('Canciones en la tanda', 'Songs in the batch')}: {total}" + (" | --force" if forzar else "") + "\n")
        self.lineas, self.informes, self.errores, self.final = [], [], [], T("(tanda en curso)\n", "(batch in progress)\n")
        self.diagnosticos = []
        try:
            import json
            self.cabecera += "Versiones: " + json.dumps(versiones(), ensure_ascii=False) + "\n"
            self.cabecera += (f"Configuración: psarc={'si' if COMPILAR else 'no'} | carpeta={CARPETA_PSARC} | "
                              f"carátulas={'no' if SIN_INTERNET else 'si'} | umbral_cents={UMBRAL_CENTS} | dificultad={DD_MODO} (inicial {DD_INICIAL:.0f} %) | "
                              f"wwise={WWISE or 'automático'} | partir_repetidas={'si' if PARTIR_REPETIDAS else 'no'} | ataques={DETECTOR_ATAQUES} | digitacion={DIGITACION} "
                              f"({UMBRAL_REATAQUE_DB} dB) | tono_crepe={'si' if TONO_CREPE else 'no'} | tono_bajo={TONO_MODO} | velocidad_scroll={('auto ' if VELOCIDAD_AUTO else '') + str(VELOCIDAD_SCROLL)} | letra={'si' if LETRA else 'no'} | arreglo_simple={NOMBRES_SIMPLE.get(ARREGLO_SIMPLE, 'no')}"
                              f" | cinco_cuerdas={'si' if CINCO_CUERDAS else 'no'} | version_sin_bajo={'si' if VERSION_SIN_BAJO else 'no'}"
                              f" | guitarra_acomp={'si' if GUITARRA_ACOMP else 'no'}"
                              f" | separacion={'auto' if SEPARACION_AUTO else Path(MODELO_BAJO).stem}"
                              f" | cuantizacion={CUANTIZACION} | tecnicas={TECNICAS_MODO} | muertas={MUERTAS_MODO} | bajo_notas={BAJO_NOTAS} | duraciones={DURACIONES_MODO} | secciones={SECCIONES_MODO} | dd={DD_GRADO}\n")
        except Exception:
            pass
        self._guardar()

    def cancion(self, i, ruta, estado, resumen, segundos, informe, traza=None):
        etiqueta = {"ok": "OK", "saltada": T("SALTADA (ya procesada)", "SKIPPED (already processed)"), "error": "ERROR",
                    "sin_bajo": T("SIN BAJO", "NO BASS")}[estado]
        resumen = (resumen or "").strip().splitlines()[0][:200] if resumen else ""
        self.lineas.append(f"[{i}/{self.total}] {ruta.name} | {etiqueta} | {segundos:.0f} s"
                           + (" [auto]" if SEPARACION_AUTO else "") + (f" | {resumen}" if resumen else ""))
        if informe is not None and estado == "ok" and Path(informe).exists():
            self.informes.append(Path(informe).read_text(encoding="utf-8"))
            diag = Path(informe).with_name("diagnostico.json")
            if diag.exists():
                import json
                self.diagnosticos.append(json.dumps(json.loads(diag.read_text(encoding="utf-8")),
                                                    ensure_ascii=False, separators=(",", ":")))
        if traza:
            self.errores.append(f"--- {ruta.name} ---\n{traza}")
        self._guardar()

    def cerrar(self, ok, errores, sin_bajo=0):
        sin = len(SIN_PSARC)
        self.final = T(f"Terminado: {ok} bien" + (f" ({sin} sin .psarc)" if sin else "")
                       + (f", {sin_bajo} sin bajo" if sin_bajo else "") + f", {errores} con error, en {(time.time() - self.inicio) / 60:.1f} min\n",
                       f"Finished: {ok} OK" + (f" ({sin} without .psarc)" if sin else "")
                       + (f", {sin_bajo} with no bass" if sin_bajo else "") + f", {errores} with errors, in {(time.time() - self.inicio) / 60:.1f} min\n")
        for n, e in SIN_PSARC:
            self.final += T(f"  sin .psarc: {n}: {e}\n", f"  no .psarc: {n}: {e}\n")
        self._guardar()

    def _guardar(self):
        sep = "\n" + "=" * 78 + "\n"
        texto = (self.cabecera + "\n" + "\n".join(self.lineas) + "\n\n" + self.final
                 + (sep + T("ERRORES DETALLADOS", "DETAILED ERRORS") + sep + "\n".join(self.errores) if self.errores else "")
                 + (sep + T("INFORMES", "REPORTS") + sep + ("\n" + "-" * 78 + "\n").join(self.informes) if self.informes else "")
                 + (sep + T("DIAGNÓSTICO (una línea JSON por canción, para depurar)", "DIAGNOSTICS (one JSON line per song, for debugging)") + sep
                    + "\n".join(self.diagnosticos) + "\n" if self.diagnosticos else ""))
        self.ruta.write_text(texto, encoding="utf-8")


# ---------------- batch preparation: pending songs, albums and questions ----------------
def leer_con_espera(segundos):
    """Reads a line from the keyboard; None if nothing is typed within 'segundos' (or there's no keyboard)."""
    import sys
    if not sys.stdin or not sys.stdin.isatty():
        return None
    if os.name == "nt":
        import msvcrt
        fin, texto = time.time() + segundos, ""
        while True:
            if msvcrt.kbhit():
                ch = msvcrt.getwche()
                if ch in ("\r", "\n"):
                    print(); return texto
                if ch == "\b":
                    texto = texto[:-1]; print(" \b", end="", flush=True)
                elif ch in ("\x00", "\xe0"):
                    msvcrt.getwch()             # special key (arrows...): ignored
                else:
                    texto += ch
                fin = time.time() + segundos     # the clock stops while typing
            elif time.time() > fin:
                return texto if texto else None
            else:
                time.sleep(0.05)
    import select
    r, _, _ = select.select([sys.stdin], [], [], segundos)
    return sys.stdin.readline().rstrip("\n") if r else None


class Preguntas:
    """Questions before the batch. Enter = the default. If nobody answers within 'espera' seconds (launched
    at night and you've gone), the defaults are used for this one and all the following ones."""
    def __init__(self, espera=60, activas=True):
        import sys
        self.espera, self.desatendido = espera, not activas
        if activas and not (sys.stdin and sys.stdin.isatty()):
            log(T("(sin teclado: no pregunto, uso los valores por defecto)", "(no keyboard: not asking, using the defaults)"))
            self.desatendido = True

    def __call__(self, texto, defecto, valido=lambda v: True):
        if self.desatendido:
            log(f"{texto} [{defecto}]: {defecto}")
            return defecto
        for _ in range(3):
            print(f"{texto} [{defecto}]: ", end="", flush=True)
            r = leer_con_espera(self.espera)
            if r is None:
                print(T(f"\n  (nadie contesta en {self.espera} s: uso los valores por defecto para todo)",
                        f"\n  (no answer in {self.espera} s: using the defaults for everything)"))
                self.desatendido = True
                return defecto
            r = r.strip() or str(defecto)
            if valido(r):
                return r
            print(T("  No entiendo esa respuesta, prueba otra vez.", "  I don't understand that answer, try again."))
        return defecto


def _num_pista(t):
    m = re.match(r"\s*(\d+)", str(t or ""))
    return int(m.group(1)) if m else 999


def disco_de(ruta):
    """(album artist, album, source) used for grouping. Tags if present; otherwise iTunes/Deezer are asked
    about the song; failing that, '(sin disco)'."""
    et = leer_etiquetas(ruta)
    artista, titulo, _, _ = metadatos(ruta)
    art = et.get("albumartist") if _etiqueta_valida(et.get("albumartist", "")) else artista
    album = et.get("album") if _etiqueta_valida(et.get("album", "")) else None
    if album:
        return art, album, "etiquetas", _num_pista(et.get("tracknumber"))
    _, alb_nom, _ = partes_nombre(ruta.stem)
    m = re.search(r" - (\d{1,3}) - ", ruta.stem)
    if alb_nom:
        return art, alb_nom, "nombre del archivo", int(m.group(1)) if m else 999
    if not SIN_INTERNET:
        try:
            c = buscar_caratula(artista, titulo)
            if c and c.get("album"):
                return art, c["album"], "consulta en internet", 999
        except Exception:
            pass
    return art, T("(sin disco)", "(no album)"), "sin datos", 999


def historial(salida, completa=None):
    """From earlier batch logs: average seconds per song, files that failed and files with no bass. The average
    comes from songs done with the same separation (completa: MDX and Demucs, separation_model = auto, tagged
    "[auto]" in the log; None = the current one); with too few of those, from the others (x2 or /2)."""
    completa = SEPARACION_AUTO if completa is None else completa
    tiempos, fallidas, sin_bajo = {True: [], False: []}, set(), set()
    for reg in sorted(list(Path(salida).glob("registro_*.txt")) + list(Path(salida).glob("log_*.txt")),
                      key=lambda x: x.stat().st_mtime):
        try:
            for l in reg.read_text(encoding="utf-8", errors="replace").splitlines():
                m = re.match(r"\[\d+/\d+\] (.+?) \| (OK|ERROR|SIN BAJO|NO BASS) \| (\d+) s(.*)", l)
                if m:
                    if m.group(2) == "OK":
                        tiempos[m.group(4).startswith(" [auto]")].append(int(m.group(3)))
                        fallidas.discard(m.group(1)); sin_bajo.discard(m.group(1))
                    elif m.group(2) != "ERROR" or "no parece tener bajo" in m.group(4) \
                            or "there seems to be no bass" in m.group(4):
                        sin_bajo.add(m.group(1)); fallidas.discard(m.group(1))
                    else:
                        fallidas.add(m.group(1))
        except Exception:
            pass
    propios, otros = tiempos[completa][-200:], tiempos[not completa][-200:]
    if len(propios) >= 5:
        medio = float(np.median(propios))
    elif len(otros) >= 5:
        medio = float(np.median(otros)) * (2.0 if completa else 0.5)
    else:
        medio = None
    return medio, fallidas, sin_bajo


def alias_tono(v):
    """English names of the reference tones."""
    return TONO_ALIAS.get(v.strip().lower(), v.strip())


TONO_ALIAS = {"clean": "limpio", "clean_pick": "limpio_pua", "overdrive": "saturado", "distortion": "distorsion"}


def tono_valido(v):
    v = alias_tono(v)
    return v.lower() in TONOS_PRESET or v.lower() == "auto" or tono_oficial(nombre=v)[0] is not None \
        or base_tonos() is None


def duracion_txt(seg):
    """Readable duration: '1 h 5 min', '20 min 48 s', '45 s' (no seconds once there are hours)."""
    seg = max(0, int(round(seg)))
    h, resto = divmod(seg, 3600)
    m, s = divmod(resto, 60)
    if h:
        return f"{h} h {m} min" if m else f"{h} h"
    if m:
        return f"{m} min {s} s" if s else f"{m} min"
    return f"{s} s"


def planificar(archivos, salida, forzar, preguntar):
    """Pending songs grouped by artist > album, batch and album questions, and summary.
    Returns [(file, album settings)] in order, or None if cancelled."""
    import json
    global DD_INICIAL, ARREGLO_SIMPLE, SEPARACION_AUTO, MODELO_BAJO
    pendientes, hechas = [], 0
    for r in archivos:
        nombre, dest = destino(r, salida)[:2]
        if (dest / f"{nombre}.gp5").exists() and not forzar:
            hechas += 1
        else:
            pendientes.append(r)
    seg_cancion, fallidas, sin_bajo = historial(salida)
    sin = [] if forzar else [r for r in pendientes if r.name in sin_bajo]
    pendientes = [r for r in pendientes if r not in sin]
    avisar_claves_repetidas(salida)
    log(T(f"\nEn la entrada hay {len(archivos)} canciones: {hechas} ya procesadas, {len(pendientes)} pendientes.",
          f"\nThe input has {len(archivos)} songs: {hechas} already processed, {len(pendientes)} pending."))
    if sin:
        log(T(f"Se saltan {len(sin)} que no tenían bajo en tandas anteriores (usa --force para repetirlas).",
              f"Skipping {len(sin)} that had no bass in earlier batches (use --force to redo them)."))
    if not pendientes:
        return []
    log(T("Agrupando por disco...", "Grouping by album..."))
    discos = {}
    for r in pendientes:
        art, alb, origen, pista = disco_de(r)
        discos.setdefault((art, alb), {"origen": origen, "canciones": []})["canciones"].append((pista, r.name, r))
    orden = sorted(discos, key=lambda k: (a_ascii(k[0]).lower(), k[1] in ("(sin disco)", "(no album)"), a_ascii(k[1]).lower()))
    for k in orden:
        discos[k]["canciones"].sort(key=lambda x: (x[0], x[1].lower()))
    log("")
    for art, alb in orden:
        d = discos[(art, alb)]
        nota = "" if d["origen"] in ("etiquetas", "sin datos") else T(f"  (disco sacado de: {d['origen']})",
                                                        "  (album from: " + {"consulta en internet": "online lookup", "nombre del archivo": "file name"}
                                                        .get(d["origen"], "no data") + ")")
        n = len(d['canciones'])
        log(f"  {art} > {alb}: {n} " + (T('canción', 'song') if n == 1 else T('canciones', 'songs')) + nota)

    reintentar = True
    fallaron = [r for r in pendientes if r.name in fallidas]
    if fallaron:
        log(T(f"\n{len(fallaron)} de las pendientes dieron error en tandas anteriores:",
              f"\n{len(fallaron)} of the pending songs failed in earlier batches:"))
        for r in fallaron[:8]:
            log(f"   - {r.name}")
        if len(fallaron) > 8:
            log(T(f"   ... y {len(fallaron) - 8} más", f"   ... and {len(fallaron) - 8} more"))
        reintentar = si_no(preguntar(T("¿Reintentarlas? (s/n)", "Retry them? (y/n)"), "n", lambda x: x.lower()[:1] in "syn"))

    if not reintentar:
        # songs that won't be processed stay out of the questions and the summary
        for d in discos.values():
            d["canciones"] = [c for c in d["canciones"] if c[2].name not in fallidas]
        orden = [k for k in orden if discos[k]["canciones"]]
        if not orden:
            log(T("No queda nada que procesar.", "Nothing left to process."))
            return []

    # ---- batch questions ----
    log(T("\nPulsa Intro para dejar lo que hay entre corchetes (lo de config.txt).",
          "\nPress Enter to keep the value in brackets (the one in config.txt)."))
    v = preguntar(T("Dificultad inicial para toda la tanda (% de notas con que empieza cada frase, 0-95)",
                    "Starting difficulty for the whole batch (% of notes each phrase starts with, 0-95)"),
                  f"{DD_INICIAL:.0f}", lambda x: x.replace("%", "").strip().replace(",", ".").replace(".", "", 1).isdigit()
                  and 0 <= float(x.replace("%", "").replace(",", ".")) <= 95)
    DD_INICIAL = float(str(v).replace("%", "").replace(",", ".").strip())
    claves_simple = {"tiempo": 2, "medio": 1, "compas": 0, "compás": 0, "corchea": 3, "no": None,
                     "beat": 2, "half": 1, "bar": 0, "eighth": 3}
    if IDIOMA == "en":
        actual = {2: "beat", 1: "half", 0: "bar", 3: "eighth", None: "no"}[ARREGLO_SIMPLE]
    else:
        actual = {2: "tiempo", 1: "medio", 0: "compas", 3: "corchea", None: "no"}[ARREGLO_SIMPLE]
    v = preguntar(T("Arreglo simplificado (tiempo / medio / compas / corchea / no)",
                    "Simplified arrangement (beat / half / bar / eighth / no)"), actual,
                  lambda x: x.lower() in claves_simple)
    ARREGLO_SIMPLE = claves_simple[str(v).lower()]
    if SEPARACION_AUTO and not SEPARACION_FIJADA:
        # roadmap B8: the full separation is the default, but it takes about twice as long
        log(T("\nSeparación del bajo: 'completa' separa con MDX y con Demucs y se queda con la mejor en cada canción\n"
              "(acierta más notas, pero tarda el doble); 'rapida' usa solo MDX, como antes de la 0.8.7.",
              "\nBass separation: 'full' separates with MDX and with Demucs and keeps the better one for each song\n"
              "(gets more notes right, but takes about twice as long); 'fast' uses MDX only, as before 0.8.7."))
        claves_sep = {"completa": True, "rapida": False, "full": True, "fast": False, "auto": True, "mdx": False}
        v = preguntar(T("Separación (completa / rapida)", "Separation (full / fast)"), T("completa", "full"),
                      lambda x: a_ascii(x).strip().lower() in claves_sep)
        if not claves_sep[a_ascii(str(v)).strip().lower()]:
            SEPARACION_AUTO = False
            MODELO_BAJO = MODELOS_SEPARACION["mdx"]
    global ENVIAR
    modo_envio = CONF_ENVIO
    if ENVIOS_URL and not SIN_INTERNET and modo_envio == "preguntar":
        log(T("\nPuedes enviar los resultados de esta tanda para ayudar a mejorar auto-cdlc. Se envían solo datos\n"
              "(diagnóstico, informe y tablatura de cada canción), nunca el audio ni la letra, y sin rutas personales.",
              "\nYou can send this batch's results to help improve auto-cdlc. Only data is sent (diagnostics,\n"
              "report and tab of each song), never the audio or the lyrics, and without personal paths."))
        # Enter = yes; but if nobody answers (unattended batch) nothing is sent without permission
        ENVIAR = si_no(preguntar(T("¿Enviar los resultados? (s/n)", "Send the results? (y/n)"), T("s", "y"),
                                 lambda x: x.lower()[:1] in "syn")) and not preguntar.desatendido
    else:
        ENVIAR = bool(ENVIOS_URL) and not SIN_INTERNET and modo_envio == "si"
    # ---- album questions ----
    ruta_aj = Path(salida) / "album_settings.json"
    try:
        guardados = json.loads(ruta_aj.read_text(encoding="utf-8"))
    except Exception:
        guardados = {}
    log(T("\nSonido del bajo de cada disco: auto, clean (limpio), clean_pick (limpio con púa), overdrive (saturado), "
          "distortion, fuzz o el nombre de un tono oficial.  Púa: auto (detectar), pua o dedos.",
          "\nBass tone for each album: auto, clean, clean_pick, overdrive, distortion, fuzz or an official "
          "tone name.  Pick: auto (detect), pick or fingers."))
    ajustes = {}
    for art, alb in orden:
        clave = f"{art} ||| {alb}"
        previo = guardados.get(clave, {})
        log(f"\n  {art} > {alb}" + (T("  (ajustes recordados de la última vez)", "  (settings remembered from last time)") if previo else ""))
        tono = TONO_BATCH or preguntar(T("    tono_bajo", "    bass tone"), previo.get("tono", TONO_MODO), tono_valido)
        alias_pua = {"auto": "auto", "pua": "pua", "pick": "pua", "dedos": "dedos", "fingers": "dedos", "finger": "dedos"}
        defecto_pua = previo.get("pua", "auto")
        if IDIOMA == "en":
            defecto_pua = {"pua": "pick", "dedos": "fingers"}.get(defecto_pua, defecto_pua)
        pua = PUA_BATCH or preguntar(T("    púa", "    pick"), defecto_pua, lambda x: a_ascii(x).lower() in alias_pua)
        ajustes[(art, alb)] = {"tono": alias_tono(tono), "pua": alias_pua[a_ascii(pua).lower()]}
        guardados[clave] = ajustes[(art, alb)]
    try:
        ruta_aj.write_text(json.dumps(guardados, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass

    # ---- queue and summary ----
    cola = [(r, k, ajustes[k]) for k in orden for _, _, r in discos[k]["canciones"]]
    saltadas = [] if reintentar else fallaron
    seg_cancion = historial(salida)[0]       # again: the separation may have changed just now
    estimado = seg_cancion is None
    seg_cancion = seg_cancion or (540.0 if SEPARACION_AUTO else 270.0)
    total = len(cola) * seg_cancion
    log("\n" + "=" * 70 + "\n" + T("RESUMEN DE LA TANDA", "BATCH SUMMARY") + "\n" + "=" * 70)
    log(T(f"Dificultad inicial: {DD_INICIAL:.0f} % | arreglo simplificado: {NOMBRES_SIMPLE.get(ARREGLO_SIMPLE, 'no')} | "
          f"letra: {'si' if LETRA else 'no'} | velocidad de scroll: {('auto ' if VELOCIDAD_AUTO else '') + str(VELOCIDAD_SCROLL)}",
          f"Starting difficulty: {DD_INICIAL:.0f} % | simplified arrangement: {NOMBRES_SIMPLE_EN.get(ARREGLO_SIMPLE, 'no')} | "
          f"lyrics: {'yes' if LETRA else 'no'} | scroll speed: {('auto ' if VELOCIDAD_AUTO else '') + str(VELOCIDAD_SCROLL)}"))
    log(T("Separación del bajo: ", "Bass separation: ")
        + (T("completa (MDX y Demucs)", "full (MDX and Demucs)") if SEPARACION_AUTO
           else "Demucs" if MODELO_BAJO == MODELOS_SEPARACION["demucs"] else T("rápida (solo MDX)", "fast (MDX only)")))
    if GUITARRA_ACOMP == "muscriptor":
        log(T("Se genera: bajo + guitarra de MuScriptor (experimental, camino Rítmica; unos 15 minutos más por canción "
              "en la CPU)", "Makes: bass + MuScriptor guitar (experimental, Rhythm path; about 15 minutes more per song "
              "on the CPU)"))
        if not muscriptor_listo():
            log(T("  MuScriptor aún no está configurado: lo más fácil es auto-cdlc > Ajustes > «Configurar MuScriptor…» "
                  "(si no, en la primera canción se te pide aquí).",
                  "  MuScriptor isn't set up yet: the easiest way is auto-cdlc > Settings > 'Set up MuScriptor…' "
                  "(otherwise the first song asks for it here)."))
    elif GUITARRA_ACOMP:
        log(T("Se genera: bajo + guitarra de acompañamiento (experimental, camino Rítmica; un minuto más por canción)",
              "Makes: bass + accompaniment guitar (experimental, Rhythm path; about a minute more per song)"))
    else:
        log(T("Se genera: solo bajo", "Makes: bass only"))
    if BAJO_NOTAS == "muscriptor" or (BAJO_NOTAS == "with_guitar" and GUITARRA_ACOMP == "muscriptor"):
        log(T("Notas del bajo: las de MuScriptor (experimental", "Bass notes: MuScriptor's (experimental")
            + (")" if GUITARRA_ACOMP == "muscriptor" else
               T("; unos 15 minutos más por canción en la CPU)", "; about 15 minutes more per song on the CPU)")))
        if GUITARRA_ACOMP != "muscriptor" and not muscriptor_listo():
            log(T("  MuScriptor aún no está configurado: auto-cdlc > Ajustes > «Configurar MuScriptor…».",
                  "  MuScriptor isn't set up yet: auto-cdlc > Settings > 'Set up MuScriptor…'."))
    if MARCA_FIABILIDAD:
        log(T("Marca de fiabilidad en el título del juego: sí (\"[?]\" media, \"[??]\" baja)",
              "Reliability tag in the game's title: yes (\"[?]\" medium, \"[??]\" low)"))
    if ENVIOS_URL:
        log(T("Envío de resultados: ", "Sending results: ") + (T("sí", "yes") if ENVIAR else "no"))
    for k in orden:
        n = sum(1 for x in cola if x[1] == k)
        if n:
            pua_txt = {"pua": T("púa", "pick"), "dedos": T("dedos", "fingers")}.get(ajustes[k]["pua"], "auto")
            log(f"  {k[0]} > {k[1]}: {n} " + (T('canción', 'song') if n == 1 else T('canciones', 'songs'))
                + f" | {T('tono', 'tone')} {ajustes[k]['tono']} | {T('púa', 'pick')} {pua_txt}")
    if saltadas:
        log(T(f"Se saltan {len(saltadas)} que fallaron antes; {hechas} ya estaban hechas.",
              f"Skipping {len(saltadas)} that failed before; {hechas} were already done."))
    log(T(f"A procesar: {len(cola)} {'canción' if len(cola) == 1 else 'canciones'}, unos {duracion_txt(total)} ({duracion_txt(seg_cancion)} por canción"
          + (", aproximado)." if estimado else " en tus tandas anteriores)."),
          f"To process: {len(cola)} {'song' if len(cola) == 1 else 'songs'}, about {duracion_txt(total)} ({duracion_txt(seg_cancion)} per song"
          + (", approximate)." if estimado else " in your earlier batches).")))
    if not cola:
        return []
    if COMPILAR and not WWISE:
        log(T("\nAVISO: falta Wwise. Se analizarán las canciones, pero ninguna tendrá .psarc para jugarla en Rocksmith\n"
              "hasta que lo instales y ejecutes --rebuild (entonces no hay que analizarlas otra vez).",
              "\nWARNING: Wwise is missing. The songs will be analysed, but none will have a .psarc to play in Rocksmith\n"
              "until you install it and run --rebuild (they don't need analysing again then)."))
    if not si_no(preguntar(T("¿Empezar? (s/n)", "Start? (y/n)"), T("s", "y"), lambda x: x.lower()[:1] in "syn")):
        return None
    return cola


# ---------------- voluntary results upload ----------------
def _anonimizar(texto):
    """Removes personal paths (the user's folder and the program's)."""
    for ruta, sustituto in ((str(AQUI), "<auto-cdlc>"), (str(Path.home()), "<usuario>")):
        for variante in {ruta, ruta.replace("\\", "\\\\"), ruta.replace("\\", "/")}:
            texto = texto.replace(variante, sustituto)
    return re.sub(r"(?i)([A-Z]:(?:\\\\|\\|/)(?:Users|Usuarios)(?:\\\\|\\|/))[^\\/\"']+", r"\1<usuario>", texto)


def id_instalacion():
    """Anonymous id of this install (to group uploads; it doesn't identify the person)."""
    import uuid
    ruta = AQUI / ".instalacion"
    try:
        if ruta.exists():
            return ruta.read_text().strip()[:40]
        v = uuid.uuid4().hex
        ruta.write_text(v)
        return v
    except Exception:
        return "desconocida"


_ENVIO_FALLIDO = [False]


PENDIENTES = AQUI / "pending_uploads"


def _post_envio(cuerpo, timeout=20):
    import urllib.request
    req = urllib.request.Request(ENVIOS_URL.rstrip("/") + "/envio", data=cuerpo, method="POST",
                                 headers={"Content-Type": "application/gzip", "User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        r.read()


def _guardar_pendiente(cuerpo):
    """If the server can't be reached (e.g. Cloudflare IPs blocked in Spain on football match days), the
    upload is saved and sent in the next batch. At most 500."""
    try:
        PENDIENTES.mkdir(exist_ok=True)
        if len(list(PENDIENTES.glob("*.json.gz"))) < 500:
            (PENDIENTES / f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{time.time_ns() % 10**6}.json.gz"
             ).write_bytes(cuerpo)
            return True
    except Exception:
        pass
    return False


def reenviar_pendientes():
    """Sends the uploads saved in earlier batches; stops at the first failure."""
    if not (ENVIAR and ENVIOS_URL) or not PENDIENTES.is_dir():
        return
    archivos = sorted(PENDIENTES.glob("*.json.gz"))
    hechos = 0
    for f in archivos:
        try:
            _post_envio(f.read_bytes(), timeout=10)
            f.unlink(); hechos += 1
        except Exception:
            break
    if hechos:
        log(T(f"Enviados {hechos} resultados que estaban pendientes de tandas anteriores.",
              f"Sent {hechos} results left pending from earlier batches."))


def enviar_cancion(ruta, estado, resumen, carpeta, traza=None):
    """Uploads a song's results (never the audio or the lyrics) to the results server. If that fails,
    they are saved for the next batch."""
    if not (ENVIAR and ENVIOS_URL):
        return
    import json, gzip, platform, urllib.request
    datos = {"programa": "auto-cdlc", "version": VERSION, "idioma": IDIOMA, "instalacion": id_instalacion(),
             "sistema": platform.platform(), "fecha": time.strftime("%Y-%m-%dT%H:%M:%S"),
             "configuracion": {"dificultad": DD_MODO, "dificultad_inicial": DD_INICIAL, "tono_bajo": TONO_MODO,
                               "pua_fijada": PUA_FORZADA, "arreglo_simple": ARREGLO_SIMPLE,
                               "partir_repetidas": PARTIR_REPETIDAS, "detector_ataques": DETECTOR_ATAQUES, "digitacion": DIGITACION, "tono_crepe": TONO_CREPE, "octava_crepe": OCTAVA_CREPE, "cuantizacion": CUANTIZACION, "tecnicas": TECNICAS_MODO, "muertas": MUERTAS_MODO, "duraciones": DURACIONES_MODO, "secciones": SECCIONES_MODO, "dd": DD_GRADO,
                               "cinco_cuerdas": CINCO_CUERDAS, "version_sin_bajo": VERSION_SIN_BAJO,
                               "guitarra_acompanamiento": GUITARRA_ACOMP, "bajo_notas": BAJO_NOTAS, "marca_fiabilidad": MARCA_FIABILIDAD},
             "cancion": {"archivo": ruta.name, "estado": estado, "resumen": resumen or "", "error": traza}}
    valoracion = None
    try:
        if carpeta and Path(carpeta).is_dir():
            c = Path(carpeta)
            for clave, archivo in (("informe", "informe.txt"), ("diagnostico", "diagnostico.json")):
                if (c / archivo).exists():
                    datos["cancion"][clave] = (c / archivo).read_text(encoding="utf-8")
            datos["cancion"]["xml"] = _xml_para_envio(c)      # bass and, if it has one, guitar (never the lyrics)
            valoracion = leer_valoracion(c)                   # roadmap C2: 1-5 per arrangement, if given
            if valoracion:
                datos["valoracion"] = _valoracion_para_envio(valoracion)
        cuerpo = gzip.compress(_anonimizar(json.dumps(datos, ensure_ascii=False, default=str)).encode("utf-8"))
    except Exception:
        return
    if not _ENVIO_FALLIDO[0]:
        try:
            _post_envio(cuerpo)
            log(T("  (resultados enviados, gracias)", "  (results sent, thank you)"))
            if valoracion:
                _marcar_valoracion(carpeta, "enviada")
            return
        except Exception as ex:
            _ENVIO_FALLIDO[0] = True
            log(T(f"  Aviso: no se han podido enviar los resultados ({ex}). Se guardan y se mandarán en la "
                  "siguiente tanda.",
                  f"  Warning: couldn't send the results ({ex}). They're saved and will be sent in the next batch."))
    if _guardar_pendiente(cuerpo) and valoracion:
        _marcar_valoracion(carpeta, "pendiente")


# ---------------- ratings (roadmap C2, A15) ----------------
VALORACION = "valoracion.json"
VALORACION_COMENTARIO_MAX = 300
NOTAS_VALORACION = {1: ("mal", "bad"), 2: ("flojo", "poor"), 3: ("aceptable", "okay"), 4: ("bien", "good"),
                    5: ("muy bien", "very good")}


def _xml_para_envio(carpeta):
    """The arrangements' XML that travel in an upload: the bass ones and, if the song has it, the guitar one
    (the accompaniment's or the test part's tab). Never the lyrics."""
    c = Path(carpeta)
    return {x.name: x.read_text(encoding="utf-8")
            for x in sorted(c.glob("*_bass*_RS2.xml")) + sorted(c.glob(f"*{SUFIJO_GUITARRA}"))}


def _nota_valida(v):
    try:
        v = int(str(v).strip())
    except (TypeError, ValueError):
        return None
    return v if 1 <= v <= 5 else None


def leer_valoracion(carpeta):
    """The song's rating (valoracion.json) or None: {"bajo": 1-5 or None, "guitarra": 1-5 or None,
    "comentario", "fecha", "version", "guitarra_modo", "envio"}."""
    import json
    try:
        v = json.loads((Path(carpeta) / VALORACION).read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(v, dict):
        return None
    v["bajo"], v["guitarra"] = _nota_valida(v.get("bajo")), _nota_valida(v.get("guitarra"))
    v["comentario"] = str(v.get("comentario") or "")
    return v if (v["bajo"] or v["guitarra"] or v["comentario"]) else None


def guardar_valoracion(carpeta, bajo=None, guitarra=None, comentario=""):
    """Saves the user's rating of each arrangement (1 bad ... 5 very good; None = not rated) and an optional
    short comment in the song's folder. The guitar is only rated if the song has one. With nothing rated and
    no comment, the rating is removed. Returns the rating saved (or None)."""
    import json
    carpeta = Path(carpeta)
    proyecto = next(iter(sorted(carpeta.glob("*.rs2dlc"))), None)
    g_modo = modo_guitarra(carpeta, proyecto.stem.replace("_nobass", "")) if proyecto else None
    if g_modo is None and any(carpeta.glob(f"*{SUFIJO_GUITARRA}")):
        g_modo = "test"
    comentario = " ".join(str(comentario or "").split())[:VALORACION_COMENTARIO_MAX]
    v = {"bajo": _nota_valida(bajo), "guitarra": _nota_valida(guitarra) if g_modo else None,
         "comentario": comentario, "fecha": time.strftime("%Y-%m-%dT%H:%M:%S"), "version": VERSION,
         "guitarra_modo": g_modo, "bajo_notas": (leer_cancion(carpeta) or {}).get("bajo_notas"), "envio": None}
    ruta = carpeta / VALORACION
    if not (v["bajo"] or v["guitarra"] or v["comentario"]):
        ruta.unlink(missing_ok=True)
        return None
    ruta.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    return v


def _marcar_valoracion(carpeta, estado):
    """Notes in valoracion.json that this rating was sent ("enviada") or queued ("pendiente")."""
    import json
    try:
        ruta = Path(carpeta) / VALORACION
        v = json.loads(ruta.read_text(encoding="utf-8"))
        v["envio"] = estado
        ruta.write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _valoracion_para_envio(v):
    return {k: v.get(k) for k in ("bajo", "guitarra", "comentario", "fecha", "version", "guitarra_modo")}


def texto_valoracion(v, con_envio=False):
    """'bajo 4/5 (bien), guitarra 2/5 (flojo) · «comment»' for the panel and the batch."""
    if not v:
        return T("sin valorar", "not rated")
    partes = []
    for clave, es, en in (("bajo", "bajo", "bass"), ("guitarra", "guitarra", "guitar")):
        if v.get(clave):
            partes.append(f"{T(es, en)} {v[clave]}/5 ({T(*NOTAS_VALORACION[v[clave]])})")
    txt = ", ".join(partes) or T("sin nota", "no score")
    if v.get("comentario"):
        txt += f" · «{v['comentario']}»"
    if con_envio:
        txt += {"enviada": T(" (enviada)", " (sent)"), "pendiente": T(" (pendiente de enviar)", " (waiting to be sent)")
                }.get(v.get("envio"), T(" (sin enviar)", " (not sent)"))
    return txt


def enviar_valoracion(carpeta):
    """Uploads a rating given after the song's own upload (from Songs, or from the interface's batch): the rating,
    the arrangements' XML (bass and guitar), the diagnosis and the report. Never the audio or the lyrics. Saved
    for later if the server can't be reached. Returns "enviada", "pendiente" or None."""
    import json, gzip, platform
    carpeta = Path(carpeta)
    v = leer_valoracion(carpeta)
    if not (ENVIOS_URL and v):
        return None
    diag_txt, archivo = None, carpeta.name
    try:
        diag_txt = (carpeta / "diagnostico.json").read_text(encoding="utf-8")
        archivo = json.loads(diag_txt).get("archivo") or archivo    # the same name as the song's own upload
    except Exception:
        pass
    datos = {"programa": "auto-cdlc", "tipo": "valoracion", "version": VERSION, "idioma": IDIOMA,
             "instalacion": id_instalacion(), "sistema": platform.platform(),
             "fecha": time.strftime("%Y-%m-%dT%H:%M:%S"),
             "cancion": {"archivo": archivo, "estado": "valoracion", "resumen": texto_valoracion(v)},
             "valoracion": _valoracion_para_envio(v)}
    try:
        if diag_txt:
            datos["cancion"]["diagnostico"] = diag_txt
        if (carpeta / "informe.txt").exists():
            datos["cancion"]["informe"] = (carpeta / "informe.txt").read_text(encoding="utf-8")
        datos["cancion"]["xml"] = _xml_para_envio(carpeta)
        cuerpo = gzip.compress(_anonimizar(json.dumps(datos, ensure_ascii=False, default=str)).encode("utf-8"))
    except Exception:
        return None
    try:
        _post_envio(cuerpo)
        estado = "enviada"
    except Exception:
        estado = "pendiente" if _guardar_pendiente(cuerpo) else None
    if estado:
        _marcar_valoracion(carpeta, estado)
    return estado


def _vaciar_teclado():
    """Drops keys pressed while the song was being processed (an Enter typed minutes ago must not skip the rating)."""
    import sys
    try:
        if os.name == "nt":
            import msvcrt
            while msvcrt.kbhit():
                msvcrt.getwch()
        elif sys.stdin and sys.stdin.isatty():
            import termios
            termios.tcflush(sys.stdin, termios.TCIFLUSH)
    except Exception:
        pass


def pedir_valoracion(carpeta, espera):
    """Asks in the terminal, after a song of the batch, for a 1-5 rating of each arrangement and an optional
    comment. Enter skips. Returns the rating saved, None (skipped) or "parar" (no answer within 'espera' seconds,
    or 'no': stop asking in this batch)."""
    carpeta = Path(carpeta)
    con_guitarra = any(carpeta.glob(f"*{SUFIJO_GUITARRA}"))
    log(T("  Valoración (ayuda a mejorar auto-cdlc; 1 mal ... 5 muy bien; Intro = sin valorar, 'no' = no "
          "preguntar más en esta tanda; también se puede valorar luego desde Canciones):",
          "  Rating (helps improve auto-cdlc; 1 bad ... 5 very good; Enter = skip, 'no' = stop asking in this "
          "batch; you can also rate later from Songs):"))
    _vaciar_teclado()
    notas, parar = {}, False
    for clave, es, en in (("bajo", "Bajo", "Bass"),) + ((("guitarra", "Guitarra de acompañamiento",
                                                         "Guitar accompaniment"),) if con_guitarra else ()):
        for _ in range(3):
            print(f"    {T(es, en)} (1-5): ", end="", flush=True)
            r = leer_con_espera(espera)
            if r is None:
                print(T("\n    (sin respuesta: no pregunto más en esta tanda)", "\n    (no answer: not asking again in this batch)"))
                parar = True
                break
            r = r.strip().lower()
            if r in ("no", "n"):
                parar = True
                break
            if not r or _nota_valida(r):
                notas[clave] = _nota_valida(r)
                break
            print(T("    Escribe un número del 1 al 5, o Intro para saltar.", "    Type a number from 1 to 5, or Enter to skip."))
        if parar:
            break
    comentario = ""
    if any(notas.values()) and not parar:
        print(T("    Comentario (opcional, Intro para ninguno): ", "    Comment (optional, Enter for none): "), end="", flush=True)
        comentario = leer_con_espera(espera) or ""
    v = guardar_valoracion(carpeta, notas.get("bajo"), notas.get("guitarra"), comentario) if any(notas.values()) else None
    if v:
        log("  " + T("Valoración guardada: ", "Rating saved: ") + texto_valoracion(v))
    return "parar" if parar else v


# ---------------- updates ----------------
def _num_version(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4])


def _bajar(url, destino, intentos=3):
    """Download with retries (a one-off DNS or network failure shouldn't break the update)."""
    import urllib.request
    for k in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=60) as r, open(destino, "wb") as f:
                shutil.copyfileobj(r, f)
            return
        except Exception:
            if k == intentos - 1:
                raise
            time.sleep(3 * (k + 1))


def _bajar_codigo(rel, destino):
    """The release's code: first the source zip (codeload.github.com); if that server doesn't answer or
    can't be resolved, the Windows package attached to the release (another server) and, last, the
    tag's archive."""
    tag = rel.get("tag_name", "")
    urls = [rel.get("zipball_url")]
    urls += [a["browser_download_url"] for a in rel.get("assets", [])
             if a.get("name", "").endswith(f"-{ {'win': 'windows'}.get(SISTEMA, SISTEMA)}.zip")
             and a.get("browser_download_url")]
    urls.append(f"{REPO}/archive/refs/tags/{tag}.zip")
    error = None
    for url in [u for u in urls if u]:
        try:
            _bajar(url, destino)
            return
        except Exception as ex:
            error = ex
    raise error


def fusionar_configuracion(actual, plantilla):
    """Appends to the user's config.txt the keys of the template that it doesn't have yet (with their
    comments), leaving existing keys alone. Returns the keys added."""
    texto = actual.read_text(encoding="utf-8-sig")
    tiene = {_traducir(l.split("=", 1)[0].strip().lower(), "")[0] for l in texto.splitlines()
             if "=" in l and not l.lstrip().startswith("#")}
    bloques, comentarios = [], []
    for l in plantilla.read_text(encoding="utf-8-sig").splitlines():
        if l.lstrip().startswith("#"):
            comentarios.append(l)
        elif "=" in l:
            bloques.append((l.split("=", 1)[0].strip().lower(), comentarios + [l])); comentarios = []
        else:
            comentarios = []
    nuevas = [(k, b) for k, b in bloques if k not in tiene and k != "language"]
    if nuevas:
        extra = "\r\n\r\n" + "\r\n\r\n".join("\r\n".join(b) for _, b in nuevas) + "\r\n"
        actual.write_text(texto.rstrip("\r\n") + extra, encoding="utf-8")
    return [k for k, _ in nuevas]


# Folders and files of a user's install that an update must never overwrite (old names included, in case
# an install that hasn't been migrated yet is updated).
CONSERVAR = {"config.txt", "input", "output", "models", "psarc", "pending_uploads", ".venv", ".git",
             "configuracion.txt", "entrada", "salida", "modelos", "envios_pendientes"}
BATS_EN_MARCHA = {"process.bat", "procesar.bat", "auto-cdlc.bat"}    # may be running: replaced by process.bat after exiting


def comprobar_actualizacion(preguntar):
    """Checks whether a new version has been published and, if the user agrees, installs it without
    touching the configuration, the songs or the models. Returns True if it updated (relaunch needed)."""
    import json, urllib.request, zipfile, tempfile
    try:
        req = urllib.request.Request(f"https://api.github.com/repos/{REPO.split('github.com/')[1]}/releases/latest",
                                     headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            rel = json.load(r)
    except Exception:
        return False                      # offline or GitHub down: carry on
    nueva = str(rel.get("tag_name", "")).lstrip("v")
    if not nueva or _num_version(nueva) <= _num_version(VERSION):
        return False
    log("\n" + "=" * 70)
    log(T(f"Hay una versión nueva de auto-cdlc: {nueva} (tienes la {VERSION})",
          f"A new version of auto-cdlc is available: {nueva} (you have {VERSION})"))
    # release notes: English first, then "### Español"; show the part in the user's language
    cuerpo = str(rel.get("body") or "")
    partes = re.split(r"(?m)^#{2,3} Español\s*$", cuerpo)
    cuerpo = (partes[1] if len(partes) > 1 else partes[0]) if IDIOMA == "es" else partes[0]
    cuerpo = re.split(r"(?m)^#{2,3} (?:Install|Instalar)", cuerpo)[0]
    notas = [l for l in cuerpo.splitlines() if l.strip().startswith(("-", "*")) and "**English**" not in l]
    for l in notas[:12]:
        log("  " + l.strip()[:110])
    log(f"  {rel.get('html_url', REPO + '/releases')}")
    log("=" * 70)
    if (AQUI / ".git").exists():
        log(T("Esta copia es un repositorio git: actualízala con 'git pull'.",
              "This copy is a git repository: update it with 'git pull'."))
        return False
    if preguntar.desatendido:
        log(T("(tanda desatendida: no actualizo ahora)", "(unattended batch: not updating now)"))
        return False
    if not si_no(preguntar(T("¿Actualizar ahora? (s/n)", "Update now? (y/n)"), T("s", "y"),
                           lambda x: x.lower()[:1] in "syn")) or preguntar.desatendido:
        return False
    log(T("Descargando la versión nueva...", "Downloading the new version..."))
    tmp = Path(tempfile.mkdtemp(prefix="auto-cdlc-act-"))
    try:
        _bajar_codigo(rel, tmp / "codigo.zip")
        with zipfile.ZipFile(tmp / "codigo.zip") as z:
            z.extractall(tmp / "codigo")
        raiz = next((tmp / "codigo").iterdir())
        for org in raiz.rglob("*"):
            rel_path = org.relative_to(raiz)
            if not org.is_file() or rel_path.parts[0] in CONSERVAR or rel_path.parts[0].startswith(".git"):
                continue
            # the compiled cdlc-pack comes from its own release asset (below), only its source is copied here
            if rel_path.parts[:2] == ("tools", "cdlc-pack") and rel_path.parts[2:3] != ("codigo",):
                continue
            dst = AQUI / rel_path
            if rel_path.as_posix() in BATS_EN_MARCHA:
                dst = AQUI / (rel_path.name + ".nuevo")   # process.bat swaps it in once this program exits
            dst.parent.mkdir(parents=True, exist_ok=True)
            if SISTEMA == "win":
                shutil.copy2(org, dst)
            else:
                # a new file swapped in, never written over: the running .sh keeps reading its old copy
                tmp_dst = dst.with_name(dst.name + ".tmp-upd")
                shutil.copy2(org, tmp_dst)
                if dst.suffix in (".sh", ".command"):
                    tmp_dst.chmod(0o755)
                os.replace(tmp_dst, dst)
        plantilla = raiz / "templates" / f"config.{'en' if IDIOMA == 'en' else 'es'}.txt"
        if CONFIG.exists() and plantilla.exists():
            nuevas = fusionar_configuracion(CONFIG, plantilla)
            if nuevas:
                log(T("Opciones nuevas añadidas a config.txt: ", "New options added to config.txt: ")
                    + ", ".join(nuevas))
        # the compiler is only downloaded when the release has a different one from yours
        nombre_pack = f"cdlc-pack-{rid_cdlc_pack()}.zip"
        asset = next((a for a in rel.get("assets", []) if a.get("name") == nombre_pack), None)
        marca = AQUI / "tools" / "cdlc-pack" / ".release"
        # the asset is attached again to every release, so it's compared by content (digest), not by date
        huella = str(asset.get("digest") or asset.get("size")) if asset else ""
        anterior = marca.read_text().strip() if marca.exists() else ""
        if asset and anterior == str(asset.get("updated_at")):
            marca.write_text(huella)           # marker from before 0.6 (a date) for this same file: keep it
        elif asset and anterior != huella:
            log(T("Actualizando cdlc-pack...", "Updating cdlc-pack..."))
            _bajar(asset["browser_download_url"], tmp / "pack.zip")
            instalar_cdlc_pack(tmp / "pack.zip")
            marca.write_text(huella)
    except Exception as ex:
        log(T(f"No se ha podido actualizar ({ex}). Sigue la versión {VERSION}; puedes bajar la nueva de {REPO}/releases",
              f"Couldn't update ({ex}). Staying on {VERSION}; you can download the new one from {REPO}/releases"))
        return False
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    log(T(f"Actualizado a la {nueva}.", f"Updated to {nueva}."))
    return True


def main():
    ap = argparse.ArgumentParser(description="auto-cdlc: audio files -> bass CDLC for Rocksmith 2014. "
                                             "Old Spanish option names (--forzar, --salida...) still work.")
    ap.add_argument("entradas", nargs="*", metavar="FILES",
                    help="audio files or folders (default: the 'input' folder)")
    ap.add_argument("--output", "--salida", dest="salida", metavar="FOLDER", default=str(AQUI / "output"),
                    help="results folder (default: 'output')")
    ap.add_argument("--force", "--forzar", dest="forzar", action="store_true",
                    help="process again songs that already have results")
    ap.add_argument("--psarc", metavar="FOLDER", help="folder for the .psarc files (default: psarc_folder in config.txt, or 'psarc')")
    ap.add_argument("--wwise", metavar="PATH", help="Wwise folder or path to WwiseConsole.exe (usually found automatically)")
    ap.add_argument("--no-psarc", "--sin-psarc", dest="sin_psarc", action="store_true",
                    help="don't build the .psarc: leave only the .rs2dlc project")
    ap.add_argument("--keep-stems", dest="guardar_stems", action="store_true",
                    help="keep every separated stem (MDX and Demucs) as .ogg in the song's stems folder (the bench uses it)")
    ap.add_argument("--offline", "--sin-internet", dest="sin_internet", action="store_true",
                    help="don't go online (no album art, official tones, lyrics or updates)")
    ap.add_argument("--no-update", "--sin-actualizar", dest="sin_actualizar", action="store_true",
                    help="don't check for new versions")
    ap.add_argument("--rebuild", "--reempaquetar", dest="reempaquetar", action="store_true",
                    help="rebuild the .psarc of already processed songs after hand-editing their XMLs or "
                         ".rs2dlc project: pass their folders in 'output' or their .rs2dlc files")
    ap.add_argument("--no-questions", "--sin-preguntas", dest="sin_preguntas", action="store_true",
                    help="ask nothing: use config.txt (and what was remembered for each album)")
    ap.add_argument("--regenerate", dest="regenerar", action="store_true",
                    help="rewrite processed songs with the settings below and rebuild their .psarc, without "
                         "analysing the audio again: pass their folders in 'output', or 'all' for every song in it")
    g = ap.add_argument_group("settings for this run (override config.txt; with --regenerate, what to change)")
    g.add_argument("--tone", help="bass tone: auto, clean, clean_pick, overdrive, distortion, fuzz or an official tone")
    g.add_argument("--pick", choices=["yes", "no"], help="played with a pick or with fingers")
    g.add_argument("--scroll", type=float, metavar="SPEED", help="scroll speed (0.5-5)")
    g.add_argument("--simple", choices=["no", "bar", "half", "beat", "eighth"], help="simplified arrangement")
    g.add_argument("--start-difficulty", type=float, metavar="PCT", help="starting difficulty in %%")
    g.add_argument("--no-bass-version", choices=["yes", "no"],
                   help="also build a .psarc with the song without bass ('... (no bass)' in the game)")
    g.add_argument("--send", choices=["yes", "no"], help="send the anonymous results of this batch")
    g.add_argument("--onset-detector", choices=["auto", "mixed", "neural", "librosa"],
                   help="how note attacks are found (see onset_detector in config.txt)")
    g.add_argument("--fingering", choices=["auto", "classic", "hand"],
                   help="how strings and frets are chosen (see fingering in config.txt)")
    g.add_argument("--quantize", choices=["auto", "hard", "soft"],
                   help="how notes are placed on the grid in Rocksmith (see quantize in config.txt)")
    g.add_argument("--techniques", choices=["auto", "off", "safe", "all"],
                   help="slides, hammer-ons, pull-offs and bends in the tab (see techniques in config.txt)")
    g.add_argument("--mutes", choices=["auto", "off", "on"],
                   help="dead notes (fret-hand mutes) in the tab (see mutes in config.txt). With --regenerate it marks or "
                        "unmarks them without analysing again (songs processed with 0.9.2 or later)")
    g.add_argument("--fewer-notes", choices=["yes", "no", "count"],
                   help="only with --regenerate: join the notes in a row with the same pitch and no gap between them; no gives back the tab "
                        "there was; count only says how many it would join and writes nothing")
    g.add_argument("--durations", choices=["auto", "off", "on"],
                   help="note durations: each note up to the next (off) or cut where the bass loudness falls (on; see "
                        "durations in config.txt). With --regenerate it changes them without analysing again (songs "
                        "processed with 0.9.2 or later)")
    g.add_argument("--guitar", choices=["accompaniment", "chords", "muscriptor", "test", "no"],
                   help="guitar accompaniment (experimental, roadmap C1): a rhythm guitar part (Combo, Rhythm path) in "
                        "the song's .psarc with the chords madmom hears in the mix, one strum per beat; not a "
                        "transcription of the song's guitar. For a batch: 'accompaniment' or 'no' (see "
                        "guitar_accompaniment in config.txt). With --regenerate: 'accompaniment' adds it, 'no' removes "
                        "it and 'test' puts the hand-made test part (roadmap G0). 'chords' is the old name of "
                        "'accompaniment'. 'muscriptor' (roadmap G4, I8): the guitar transcribed by MuScriptor instead "
                        "(chords and single notes; about 15 minutes per song on the CPU; its weights need accepting their "
                        "licence on Hugging Face and logging in once)")
    g.add_argument("--bass-notes", choices=["auto", "own", "with_guitar", "muscriptor"],
                   help="whose bass notes (roadmap J5c, experimental; see bass_notes in config.txt): auto-cdlc's (own), "
                        "MuScriptor's on songs with the MuScriptor guitar (with_guitar) or always (muscriptor, about 15 "
                        "minutes per song on the CPU without that guitar). With --regenerate it changes them without "
                        "analysing again, and 'own' gives back exactly the notes there were")
    g.add_argument("--tuning", metavar="TUNING",
                   help="only with --regenerate: the song's tuning, chosen by hand: E, Eb, \"Drop D\", D, \"Drop C#\", C#, "
                        "\"Drop C\", C, \"Drop B\" or BEAD; auto = the one detected. The same notes on other strings and "
                        "frets, without analysing again; those that don't fit go up an octave")
    g.add_argument("--lyrics", choices=["own", "online", "no"],
                   help="only with --regenerate: the song's lyrics: your own synced .lrc file (with the audio file's name next "
                        "to it, or in the song's folder in 'output'), LRCLIB's, or none. In a batch the .lrc next to the "
                        "audio is used by itself")
    g.add_argument("--reliability-mark", choices=["yes", "no"],
                   help="tag the songs of medium or low reliability at the end of their title in the game: "
                        "'Title [?]' (medium) or 'Title [??]' (low); the alphabetical order doesn't change (see "
                        "reliability_mark in config.txt). With --regenerate it puts or removes the tag without "
                        "analysing again")
    g.add_argument("--long-lead-in", choices=["yes", "no"],
                   help="more silence in front of the songs whose first bass note comes before second 8, so that it comes "
                        "at second 10 (see long_lead_in in config.txt). Only for songs being processed, not with --regenerate")
    g.add_argument("--sections", choices=["auto", "fixed", "named"],
                   help="named sections (intro, verse, chorus...) and the preview at the chorus (see sections in config.txt)")
    g.add_argument("--dd", choices=["auto", "notes", "hand", "riff"],
                   help="how the difficulty levels are graded: by the beat (notes), also by the hand's work (hand) or "
                        "by the riff's rhythm with a density curve (riff; see dd in config.txt). With --regenerate it changes the song's levels without analysing again")
    g.add_argument("--crepe-octave", choices=["auto", "crepe", "pyin"],
                   help="who decides the octave when CREPE and pYIN differ by one (see crepe_octave in config.txt)")
    g.add_argument("--separation", choices=["mdx", "demucs", "auto"],
                   help="bass separation model for this batch (see separation_model in config.txt)")
    ap.add_argument("--setup", metavar="LANG", help=argparse.SUPPRESS)   # used by install.bat
    ap.add_argument("--update-only", action="store_true",
                    help="only check for a new version and install it (used by auto-cdlc.bat)")
    ap.add_argument("--album-cents", dest="cents_disco", action="store_true",
                    help="give the songs of each album that measure alike the same Tuning Pitch (the album's), "
                         "rewriting only that and rebuilding their .psarc; pass song folders or nothing for all of output")
    ap.add_argument("--find-rocksmith", action="store_true",
                    help="look for Rocksmith installs on this PC and choose where the .psarc files go")
    a = ap.parse_args()
    global INTERACTIVO
    INTERACTIVO = not getattr(a, "sin_preguntas", False) and bool(sys.stdin and sys.stdin.isatty())
    if a.setup is not None:
        sys.exit(preparar_instalacion(a.setup))
    if a.fewer_notes and not a.regenerar:
        ap.error("--fewer-notes only works with --regenerate")
    if (a.tuning or a.lyrics) and not a.regenerar:
        ap.error("--tuning and --lyrics only work with --regenerate")
    if a.tuning and leer_afinacion(a.tuning) is None:
        ap.error('--tuning: E, Eb, "Drop D", D, "Drop C#", C#, "Drop C", C, "Drop B", BEAD or auto')
    if a.find_rocksmith:
        entorno_basico()
        elegir_carpeta_psarc()
        sys.exit(0)
    global COMPILAR, CARPETA_PSARC, WWISE, SIN_INTERNET, UMBRAL_CENTS, DD_MODO, DD_INICIAL
    global PARTIR_REPETIDAS, UMBRAL_REATAQUE_DB, TONO_CREPE, TONO_MODO, VELOCIDAD_SCROLL, LETRA, ARREGLO_SIMPLE
    global VELOCIDAD_AUTO, IDIOMA
    # the language is read first so that the migration messages come out in the right one
    IDIOMA = "en" if leer_configuracion().get("language", "es").strip().lower()[:2] == "en" else "es"
    migrar_instalacion()
    conf = leer_configuracion()
    IDIOMA = "en" if conf.get("language", "es").strip().lower()[:2] == "en" else "es"
    global ENVIOS_URL, CONF_ENVIO
    ENVIOS_URL = conf.get("upload_server", ENVIOS_URL).strip()
    CONF_ENVIO = {"yes": "si", "no": "no"}.get(conf.get("send_results", "ask").strip().lower(), "preguntar")
    no = ("no", "false", "0", "off")

    def si(clave):                                   # yes/no keys, yes by default
        return conf.get(clave, "yes").strip().lower() not in no
    PARTIR_REPETIDAS = si("split_repeated")
    global DETECTOR_ATAQUES
    DETECTOR_ATAQUES = conf.get("onset_detector", "auto").strip().lower()
    if DETECTOR_ATAQUES not in ("mixed", "neural", "librosa"):
        DETECTOR_ATAQUES = DETECTOR_POR_DEFECTO
    TONO_CREPE = si("crepe_pitch")
    global CINCO_CUERDAS, VERSION_SIN_BAJO
    CINCO_CUERDAS = conf.get("five_string", "no").strip().lower() not in no
    global CENTS_DISCO
    CENTS_DISCO = si("album_cents")
    VERSION_SIN_BAJO = conf.get("no_bass_version", "no").strip().lower() not in no
    global GUITARRA_ACOMP
    _g = conf.get("guitar_accompaniment", "no").strip().lower()
    GUITARRA_ACOMP = False if _g in no else ("muscriptor" if _g == "muscriptor" else "chords")
    global BAJO_NOTAS
    BAJO_NOTAS = leer_bajo_notas(conf.get("bass_notes"))
    global MUSC_TOCABLE
    MUSC_TOCABLE = {**MUSC_TOCABLE, "juntar_anclas": conf.get("guitar_join_anchors", "yes").strip().lower() not in no}
    global MARCA_FIABILIDAD
    MARCA_FIABILIDAD = conf.get("reliability_mark", "no").strip().lower() not in no
    global ENTRADA_LARGA
    ENTRADA_LARGA = conf.get("long_lead_in", "yes").strip().lower() not in no
    global DIGITACION
    DIGITACION = conf.get("fingering", "auto").strip().lower()
    if DIGITACION not in ("classic", "hand"):
        DIGITACION = DIGITACION_POR_DEFECTO
    global CUANTIZACION
    CUANTIZACION = conf.get("quantize", "auto").strip().lower()
    if CUANTIZACION not in ("hard", "soft"):
        CUANTIZACION = CUANTIZACION_POR_DEFECTO
    global TECNICAS_MODO
    TECNICAS_MODO = conf.get("techniques", "auto").strip().lower()
    if TECNICAS_MODO not in ("off", "safe", "all"):
        TECNICAS_MODO = TECNICAS_POR_DEFECTO
    global MUERTAS_MODO
    MUERTAS_MODO = conf.get("mutes", "auto").strip().lower()
    if MUERTAS_MODO not in ("off", "on"):
        MUERTAS_MODO = MUERTAS_POR_DEFECTO
    global DURACIONES_MODO
    DURACIONES_MODO = conf.get("durations", "auto").strip().lower()
    if DURACIONES_MODO not in ("off", "on"):
        DURACIONES_MODO = DURACIONES_POR_DEFECTO
    global SECCIONES_MODO
    SECCIONES_MODO = conf.get("sections", "auto").strip().lower()
    if SECCIONES_MODO not in ("fixed", "named"):
        SECCIONES_MODO = SECCIONES_POR_DEFECTO
    global DD_GRADO
    DD_GRADO = conf.get("dd", "auto").strip().lower()
    if DD_GRADO not in ("notes", "hand", "riff"):
        DD_GRADO = DD_GRADO_POR_DEFECTO
    global OCTAVA_CREPE
    OCTAVA_CREPE = conf.get("crepe_octave", "auto").strip().lower()
    if OCTAVA_CREPE not in ("crepe", "pyin"):
        OCTAVA_CREPE = OCTAVA_POR_DEFECTO
    global MODELO_BAJO, SEPARACION_AUTO
    m = conf.get("separation_model", "auto").strip()
    SEPARACION_AUTO = m.lower() == "auto"
    MODELO_BAJO = MODELOS_SEPARACION["mdx"] if SEPARACION_AUTO else \
        MODELOS_SEPARACION.get(m.lower(), m or MODELOS_SEPARACION["mdx"])
    TONO_MODO = alias_tono(conf.get("bass_tone", "auto").strip() or "auto")
    LETRA = si("lyrics")
    ARREGLO_SIMPLE = {"no": None, "none": None, "bar": 0, "half": 1, "beat": 2, "eighth": 3}.get(
        conf.get("simple_arrangement", "beat").strip().lower(), 2)
    v = conf.get("scroll_speed", "1.3").strip().lower()
    VELOCIDAD_AUTO = v.startswith("auto")
    try:
        v = v[4:].strip() if VELOCIDAD_AUTO else v
        VELOCIDAD_SCROLL = min(5.0, max(0.5, float(v.replace(",", ".")))) if v else 1.3
    except ValueError:
        pass
    try:
        UMBRAL_REATAQUE_DB = float(conf.get("reattack_threshold_db", UMBRAL_REATAQUE_DB))
    except ValueError:
        log(T("Aviso: reattack_threshold_db no es un número en config.txt; uso 3",
              "Warning: reattack_threshold_db is not a number in config.txt; using 3"))
    try:
        UMBRAL_CENTS = float(conf.get("cents_threshold", UMBRAL_CENTS))
        dd = conf.get("difficulty", "own").strip().lower()
        DD_MODO = {"own": "propia", "dlcbuilder": "dlcbuilder", "dlc builder": "dlcbuilder",
                   "none": "ninguna", "no": "ninguna"}.get(dd, "propia")
        DD_INICIAL = min(95.0, max(0.0, float(str(conf.get("start_difficulty", DD_INICIAL)).replace("%", "").strip())))
    except ValueError:
        log(T("Aviso: cents_threshold o start_difficulty no es un número en config.txt; uso los valores por defecto",
              "Warning: cents_threshold or start_difficulty is not a number in config.txt; using the defaults"))
    global TONO_BATCH, PUA_BATCH, SEPARACION_FIJADA
    if not a.regenerar:            # with --regenerate these flags say what to change, not defaults
        if a.start_difficulty is not None:
            DD_INICIAL = min(95.0, max(0.0, a.start_difficulty))
        if a.simple is not None:
            ARREGLO_SIMPLE = {"no": None, "bar": 0, "half": 1, "beat": 2, "eighth": 3}[a.simple]
        if a.scroll is not None:
            VELOCIDAD_SCROLL, VELOCIDAD_AUTO = min(5.0, max(0.5, a.scroll)), False
        if a.tone:
            TONO_BATCH = alias_tono(a.tone)
        if a.pick:
            PUA_BATCH = "pua" if a.pick == "yes" else "dedos"
        if a.send:
            CONF_ENVIO = "si" if a.send == "yes" else "no"
        if a.no_bass_version:
            VERSION_SIN_BAJO = a.no_bass_version == "yes"
        if a.guitar == "test":
            log(T("--guitar test solo vale con --regenerate (la guitarra de prueba de G0)",
                  "--guitar test only works with --regenerate (G0's test part)"))
            sys.exit(2)
        if a.guitar:
            GUITARRA_ACOMP = {"no": False, "muscriptor": "muscriptor"}.get(a.guitar, "chords")
        if a.bass_notes:
            BAJO_NOTAS = leer_bajo_notas(a.bass_notes)
        if a.reliability_mark:
            MARCA_FIABILIDAD = a.reliability_mark == "yes"
        if a.long_lead_in:
            ENTRADA_LARGA = a.long_lead_in == "yes"
        if a.onset_detector:
            DETECTOR_ATAQUES = DETECTOR_POR_DEFECTO if a.onset_detector == "auto" else a.onset_detector
        if a.separation:
            SEPARACION_FIJADA = True
            SEPARACION_AUTO = a.separation == "auto"
            MODELO_BAJO = MODELOS_SEPARACION["mdx" if SEPARACION_AUTO else a.separation]
        if a.fingering:
            DIGITACION = DIGITACION_POR_DEFECTO if a.fingering == "auto" else a.fingering
        if a.crepe_octave:
            OCTAVA_CREPE = OCTAVA_POR_DEFECTO if a.crepe_octave == "auto" else a.crepe_octave
        if a.quantize:
            CUANTIZACION = CUANTIZACION_POR_DEFECTO if a.quantize == "auto" else a.quantize
        if a.techniques:
            TECNICAS_MODO = TECNICAS_POR_DEFECTO if a.techniques == "auto" else a.techniques
        if a.sections:
            SECCIONES_MODO = SECCIONES_POR_DEFECTO if a.sections == "auto" else a.sections
        if a.mutes:
            MUERTAS_MODO = MUERTAS_POR_DEFECTO if a.mutes == "auto" else a.mutes
        if a.durations:
            DURACIONES_MODO = DURACIONES_POR_DEFECTO if a.durations == "auto" else a.durations
        if a.dd:
            DD_GRADO = DD_GRADO_POR_DEFECTO if a.dd == "auto" else a.dd
    CARPETA_PSARC = Path(a.psarc or conf.get("psarc_folder") or (AQUI / "psarc"))
    configurado = a.wwise or conf.get("wwise") or None
    WWISE = buscar_wwise(configurado)
    if configurado and not WWISE:
        log(T(f"Aviso: la ruta de Wwise de la configuración no existe o no contiene WwiseConsole.exe: {configurado}",
              f"Warning: the Wwise path in the configuration doesn't exist or has no WwiseConsole.exe: {configurado}"))
    COMPILAR = not (a.sin_psarc or not si("build_psarc"))
    global GUARDAR_STEMS
    GUARDAR_STEMS = bool(getattr(a, "guardar_stems", False))
    SIN_INTERNET = a.sin_internet or not si("online")
    if COMPILAR and not ruta_cdlc_pack().exists():
        log(T(f"Aviso: no encuentro {ruta_cdlc_pack()}; sólo se generarán los proyectos .rs2dlc",
              f"Warning: {ruta_cdlc_pack()} not found; only the .rs2dlc projects will be created"))
        COMPILAR = False
    if COMPILAR:
        CARPETA_PSARC.mkdir(parents=True, exist_ok=True)
        if COMPILAR and not WWISE and WWISE_NO_VALIDAS:
            log(T("AVISO: ", "WARNING: ") + texto_wwise_no_valida())
        elif COMPILAR and not WWISE:
            log(T("AVISO: ", "WARNING: ") + texto_sin_wwise() + ".\n" +
                T("  Si ya lo tienes en otra carpeta, pon en config.txt, clave wwise, esa carpeta o la ruta de WwiseConsole.exe.",
                  "  If it's already in another folder, set the wwise key in config.txt to it or to WwiseConsole.exe."))
    if a.reempaquetar:
        sys.exit(reempaquetar(a.entradas, a.salida))
    if a.cents_disco:
        carpetas = [Path(e) for e in a.entradas] or None
        cambios = igualar_cents_discos(Path(a.salida), carpetas, compilar=COMPILAR, todas=True)
        sys.exit(1 if any(e for _, _, e in cambios) else 0)
    if a.regenerar:
        if not a.entradas:
            log(T('Indica las carpetas de las canciones. Ejemplo: process.bat --regenerate "output\\Artista - Título" --tone overdrive (o all para todas)',
                  'Give the songs\' folders. Example: process.bat --regenerate "output\\Artist - Title" --tone overdrive (or all for every song)'))
            sys.exit(2)
        if [e.lower() for e in a.entradas] in (["all"], ["todas"]):
            a.entradas = canciones_de_salida(Path(a.salida))
            log(T(f"Regenerar todas las canciones de {a.salida}: {len(a.entradas)}",
                  f"Regenerating every song in {a.salida}: {len(a.entradas)}"))
            if not a.entradas:
                sys.exit(0)
        simple = "igual" if a.simple is None else {"no": None, "bar": 0, "half": 1, "beat": 2, "eighth": 3}[a.simple]
        mal = iguales = viejas = 0
        for e in a.entradas:
            log(f"{Path(e).name}:")
            if a.fewer_notes == "count":
                info = leer_cancion(e)
                an = (info or {}).get("analisis")
                if an is None:
                    mal += 1
                    log("  " + (T("no hay proyecto .rs2dlc en esa carpeta", "no .rs2dlc project in that folder") if info is None else
                                T("procesada antes de la 0.5.1", "processed before 0.5.1")))
                else:
                    log("  " + T("uniría ", "it would join ") + texto_menos_notas(*cuenta_menos_notas(e, an))
                        + (T(" (ya está puesto)", " (already on)") if an.get("menos_notas") else ""))
                continue
            try:
                rutas, error, cambios = regenerar_desde_linea(a, e, simple)
            except Exception as ex:       # one song that fails doesn't stop the others
                rutas, error, cambios = [], f"{type(ex).__name__}: {ex}", []
            if cambios:
                log("  " + "; ".join(cambios))
            for r in rutas:
                log(f"  -> {r}")
            if not error and not rutas and cambios in ([texto_sin_cambios()], [texto_sin_cambios(vieja=True)],
                                                         [texto_sin_lrc()]):
                iguales += 1
                viejas += cambios == [texto_sin_cambios(vieja=True)]
            if error and (COMPILAR or not cambios):
                mal += 1; log(f"  ERROR: {error}")
        if len(a.entradas) > 1 and a.fewer_notes != "count":
            bien = len(a.entradas) - mal - iguales
            log(T(f"Regeneradas: {bien} bien, {mal} con error.", f"Regenerated: {bien} fine, {mal} with errors.")
                + (T(f" Sin cambios: {iguales}", f" No changes: {iguales}")
                   + (T(f" ({viejas} de ellas, procesadas antes de la 0.5.1)", f" ({viejas} of them processed before 0.5.1)")
                      if viejas else "") + "." if iguales else ""))
        sys.exit(1 if mal else 0)
    espera = 60
    try:
        espera = int(conf.get("question_timeout", 60))
    except ValueError:
        pass
    preguntas = Preguntas(espera, activas=not a.sin_preguntas)
    if not (a.sin_actualizar or SIN_INTERNET or not si("check_updates")):
        if comprobar_actualizacion(preguntas):
            if os.environ.get("AUTO_CDLC_BAT"):
                raise SystemExit(10)        # the .bat installs the new libraries and relaunches
            log(T("Vuelve a lanzar el programa para usar la versión nueva (antes: uv sync --frozen).",
                  "Launch the program again to use the new version (first: uv sync --frozen)."))
            return
    if a.update_only:
        return
    entradas = [Path(e) for e in a.entradas] or [AQUI / "input"]
    archivos = []
    for e in entradas:
        if e.is_dir():
            archivos += sorted(p for p in e.iterdir() if p.suffix.lower() in EXTENSIONES)
        elif e.suffix.lower() in EXTENSIONES and e.exists():
            archivos.append(e)
        else:
            log(T(f"Ignoro {e} (no existe o no es audio)", f"Ignoring {e} (doesn't exist or isn't audio)"))
    if not archivos:
        log(T("No hay canciones que procesar. Mete los mp3 en la carpeta 'input'.",
              "No songs to process. Put your mp3s in the 'input' folder."))
        return
    salida = Path(a.salida); salida.mkdir(parents=True, exist_ok=True)
    ffmpeg_bin()
    global PUA_FORZADA
    cola = planificar(archivos, salida, a.forzar, preguntas)
    if cola is None:
        log(T("Cancelado: no se procesa nada.", "Cancelled: nothing is processed."))
        return
    if not cola:
        log(T("No hay nada pendiente. (Para repetir canciones ya hechas, usa --force.)",
              "Nothing pending. (To redo songs already processed, use --force.)"))
        return
    reenviar_pendientes()
    registro = Registro(salida / time.strftime("log_%Y-%m-%d_%H-%M.txt"), len(cola), a.forzar)
    registro.cabecera += T("Discos: ", "Albums: ") + " || ".join(
        f"{k[0]} > {k[1]} (tono {aj['tono']}, púa {aj['pua']})"
        for k, aj in dict((k, aj) for _, k, aj in cola).items()) + "\n"
    ok, fallos, sin_bajo = 0, [], []
    rutas_ok, rutas_descartadas = [], []
    valorar_en_tanda = True
    for i, (r, disco, aj) in enumerate(cola, 1):
        TONO_MODO = aj["tono"]
        PUA_FORZADA = {"pua": True, "dedos": False}.get(aj["pua"])
        log(f"\n[{i}/{len(cola)}] {r.name}  ({disco[0]} > {disco[1]})")
        t0 = time.time()
        try:
            dur_conf = DURACIONES_MODO
            try:
                estado, resumen = procesar(r, salida, True)
            finally:
                DURACIONES_MODO = dur_conf       # a song with MuScriptor's bass notes turns it off for itself (J5c)
            ok += estado == "ok"
            if estado == "ok" and not any(n == r.name for n, _ in SIN_PSARC):
                rutas_ok.append(r)
            registro.cancion(i, r, estado, resumen, time.time() - t0, destino(r, salida)[1] / "informe.txt")
            if estado == "ok":
                if valorar_en_tanda and not preguntas.desatendido:     # roadmap C2: optional, never blocks
                    if pedir_valoracion(destino(r, salida)[1], min(preguntas.espera, 60)) == "parar":
                        valorar_en_tanda = False
                enviar_cancion(r, estado, resumen, destino(r, salida)[1])
        except SinBajo as ex:
            sin_bajo.append(r.name); rutas_descartadas.append(r); log(f"  {T('SIN BAJO', 'NO BASS')}: {ex}")
            carpeta = destino(r, salida)[1]
            if carpeta.is_dir() and not any(carpeta.iterdir()):
                carpeta.rmdir()
            registro.cancion(i, r, "sin_bajo", str(ex), time.time() - t0, None)
            enviar_cancion(r, "sin_bajo", str(ex), None)
        except Exception as ex:
            import traceback
            primera = str(ex).strip().splitlines()[0] if str(ex).strip() else type(ex).__name__
            fallos.append((r.name, primera)); rutas_descartadas.append(r); log(f"  ERROR: {primera}")
            try:
                carpeta = destino(r, salida)[1]
            except Exception:
                carpeta = salida / r.stem
            if carpeta.is_dir() and not any(carpeta.iterdir()):
                carpeta.rmdir()
            import json
            traza = traceback.format_exc() + "\nDiagnóstico hasta el fallo: " + json.dumps(
                DIAG, ensure_ascii=False, separators=(",", ":"), default=str)
            registro.cancion(i, r, "error", str(ex), time.time() - t0, None, traza)
            enviar_cancion(r, "error", str(ex), carpeta if carpeta.is_dir() else None, traza)
    if CENTS_DISCO and ok:
        try:      # the album's songs that measure alike get one Tuning Pitch (also those of earlier batches)
            hechas = [destino(r, salida)[1] for r, _, _ in cola]
            igualar_cents_discos(salida, [c for c in hechas if (c / ANALISIS).exists()], compilar=COMPILAR)
        except Exception as ex:
            log(T(f"Aviso: no se pudo igualar el Tuning Pitch de los discos: {ex}",
                  f"Warning: couldn't even out the albums' Tuning Pitch: {ex}"))
    registro.cerrar(ok, len(fallos), len(sin_bajo))
    sin = len(SIN_PSARC)
    nb = len(sin_bajo)
    log(T(f"\nTerminado: {ok} bien" + (f" ({sin} sin .psarc)" if sin else "") + (f", {nb} sin bajo" if nb else "")
          + f", {len(fallos)} con error. Resultados en: {salida}",
          f"\nFinished: {ok} OK" + (f" ({sin} without .psarc)" if sin else "") + (f", {nb} with no bass" if nb else "")
          + f", {len(fallos)} with errors. Results in: {salida}"))
    for n, e in fallos:
        log(f"  - {n}: {e}")
    if REVISAR:
        log(T("Conviene revisar (la tablatura puede salir floja):", "Worth checking (the tab may be weak):"))
        for n, nivel, ms in REVISAR:
            log(f"  - {n}: " + ", ".join(ms))
    if sin:
        log(T("Sin .psarc (los archivos para editar sí están en su carpeta):",
              "No .psarc (the editable files are still in each song's folder):"))
        for n, e in SIN_PSARC:
            log(f"  - {n}: {e}")
        if any("2019, 2021" in (e or "") for _, e in SIN_PSARC):
            log(T("  -> Esa versión de Wwise no sirve para Rocksmith. En el Audiokinetic Launcher instala también la\n"
                  "     2023.1 (pueden convivir) y luego ejecuta process.bat --rebuild para crear los .psarc.",
                  "  -> That Wwise version doesn't work for Rocksmith. In the Audiokinetic Launcher also install\n"
                  "     2023.1 (they can live side by side), then run process.bat --rebuild to build the .psarc files."))
        elif any("wwise" in (e or "").lower() for _, e in SIN_PSARC):
            log(T("  -> Parece un problema con Wwise: pon su carpeta o la ruta de WwiseConsole.exe en config.txt\n"
                  "     (clave wwise) y luego ejecuta process.bat --rebuild para crear los .psarc.",
                  "  -> Looks like a Wwise problem: set its folder or the path to WwiseConsole.exe in config.txt\n"
                  "     (wwise key), then run process.bat --rebuild to build the .psarc files."))
    log(T(f"Registro de esta tanda (el que me puedes pasar): {registro.ruta.name}",
          f"Log of this batch (attach it if something goes wrong): {registro.ruta.name}"))
    if COMPILAR:
        log(T(f"Los .psarc están en: {CARPETA_PSARC}", f"The .psarc files are in: {CARPETA_PSARC}"))
        if not a.psarc and not conf.get("psarc_folder"):
            log(T("  Para llevarlos a Rocksmith: process.bat --find-rocksmith", "  To take them to Rocksmith: process.bat --find-rocksmith"))
    informar_problemas_tanda(registro, len(cola), ok, fallos)
    if not _ENVIO_FALLIDO[0]:
        reenviar_pendientes()
    mover_entradas(preguntas, rutas_ok, rutas_descartadas)


def _informe_sistema(etapa, estado, resumen, registro_txt=""):
    """System report through informe.py (anonymous; same consent as the song results)."""
    if not (ENVIAR and ENVIOS_URL):
        return
    try:
        import informe
        if informe.enviar(etapa, estado, resumen, registro_txt, url=ENVIOS_URL):
            log(T("  (informe del problema enviado, gracias)", "  (problem report sent, thank you)"))
    except Exception:
        pass


def informar_problemas_tanda(registro, total, ok, fallos):
    """When a batch goes wrong as a whole (no .psarc at all, every song failed), the log goes with a
    system report: that's usually the install (Wwise, cdlc-pack), not the songs."""
    problemas = []
    if total and len(fallos) == total:
        problemas.append(T(f"las {total} canciones han fallado", f"all {total} songs failed"))
    if ok and len(SIN_PSARC) >= ok:
        motivos = sorted({(e or "?")[:120] for _, e in SIN_PSARC})
        problemas.append(T("ningún .psarc: ", "no .psarc at all: ") + " / ".join(motivos[:3]))
    if not problemas:
        return
    try:
        texto = registro.ruta.read_text(encoding="utf-8")
    except Exception:
        texto = ""
    _informe_sistema("batch", "error", "; ".join(problemas), texto)


# ---------------- regenerating a processed song ----------------
ANALISIS = "analisis.json"   # saved in each song's folder since 0.5.1: what's needed to rewrite its files


def _a_json(o):
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, Path):
        return str(o)
    raise TypeError(type(o))


def guardar_analisis(carpeta, datos):
    import json
    try:
        (Path(carpeta) / ANALISIS).write_text(json.dumps(datos, default=_a_json, ensure_ascii=False),
                                              encoding="utf-8")
    except Exception as ex:
        log(T(f"  Aviso: no se pudo guardar {ANALISIS}: {ex}", f"  Warning: couldn't save {ANALISIS}: {ex}"))


def canciones_de_salida(salida):
    """The folders of the processed songs in `salida` (with their .rs2dlc project), sorted (for --regenerate all)."""
    salida = Path(salida)
    if not salida.is_dir():
        return []
    return [str(d) for d in sorted(salida.iterdir(), key=lambda d: d.name.lower())
            if d.is_dir() and any(not es_proyecto_sin_bajo(p) for p in d.glob("*.rs2dlc"))]


def texto_sin_cambios(vieja=False):
    """What regenerar answers for a song that --bass-notes leaves as it is (not written nor built again)."""
    return T("sin cambios", "no changes") + (T(" (procesada antes de la 0.5.1)", " (processed before 0.5.1)") if vieja else "")


def regenerar_desde_linea(a, e, simple):
    """regenerar() for one folder with the command line's settings (--regenerate)."""
    return regenerar(e, tono=a.tone, pua=None if a.pick is None else a.pick == "yes",
                     velocidad=a.scroll, simple=simple, dd_inicial=a.start_difficulty,
                     compilar=COMPILAR, sin_bajo=None if a.no_bass_version is None
                     else a.no_bass_version == "yes",
                     dd=None if a.dd is None else (DD_GRADO_POR_DEFECTO if a.dd == "auto" else a.dd),
                     muertas=None if a.mutes is None else
                     (MUERTAS_POR_DEFECTO if a.mutes == "auto" else a.mutes),
                     duraciones=None if a.durations is None else
                     (DURACIONES_POR_DEFECTO if a.durations == "auto" else a.durations),
                     guitarra="chords" if a.guitar == "accompaniment" else a.guitar,
                     marca=None if a.reliability_mark is None else a.reliability_mark == "yes",
                     bajo=None if a.bass_notes is None else leer_bajo_notas(a.bass_notes),
                     afinacion=a.tuning, letra=a.lyrics, menos=None if a.fewer_notes is None else a.fewer_notes == "yes")


def leer_cancion(carpeta):
    """What can be changed in a processed song and its current values. Works for songs from any version;
    without analisis.json (before 0.5.1) only tone, pick and scroll speed can be changed."""
    import json
    carpeta = Path(carpeta)
    pr = next(iter(sorted(p for p in carpeta.glob("*.rs2dlc") if not es_proyecto_sin_bajo(p))), None)
    if pr is None:
        return None
    proyecto = json.loads(pr.read_text(encoding="utf-8"))
    bajos = [a["Fields"][0] for a in proyecto["Arrangements"]
             if a["Case"] == "Instrumental" and a["Fields"][0].get("RouteMask", 4) == 4]
    an = carpeta / ANALISIS
    analisis = json.loads(an.read_text(encoding="utf-8")) if an.exists() else None
    diag = {}
    if (carpeta / "diagnostico.json").exists():
        try:
            diag = json.loads((carpeta / "diagnostico.json").read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"carpeta": carpeta, "proyecto": pr, "datos": proyecto, "analisis": analisis, "diag": diag,
            "pua": bool(bajos[0].get("BassPicked")) if bajos else False,
            "velocidad": bajos[0].get("ScrollSpeed") if bajos else None,
            "simple": analisis.get("arreglo_simple") if analisis else (len(bajos) > 1 or None),
            "dd_inicial": analisis.get("dd_inicial") if analisis else None,
            "dd_grado": (analisis.get("dd_grado") or "notes") if analisis else None,
            "muertas": (analisis.get("muertas_modo") or "off") if analisis else None,
            "bajo_notas": (analisis.get("bajo_notas") or "own") if analisis else None,
            # dead notes and durations are measures of our notes: not for MuScriptor's (J5c)
            "muertas_medidas": (carpeta / "muertas.json").exists() and (analisis or {}).get("bajo_notas") != "muscriptor",
            "duraciones": (analisis.get("duraciones_modo") or "off") if analisis else None,
            "duraciones_medidas": ((carpeta / "duraciones.json").exists()
                                   and (analisis or {}).get("bajo_notas") != "muscriptor"),
            "tono": (analisis or {}).get("origen_tono") or (diag.get("tono") or {}).get("elegido"),
            "completo": analisis is not None,
            "menos": bool((analisis or {}).get("menos_notas")),
            "afinacion": afinacion_cancion(carpeta, analisis or {}, diag),
            "afinacion_a_mano": bool((analisis or {}).get("cuerdas_auto")),
            "letra": bool((analisis or {}).get("letra")),
            "sin_bajo": pr.with_name(pr.stem + SUFIJO_SIN_BAJO + ".rs2dlc").exists(),
            "guitarra": (carpeta / f"{pr.stem}{SUFIJO_GUITARRA}").exists(),
            "guitarra_modo": modo_guitarra(carpeta, pr.stem),
            "valoracion": leer_valoracion(carpeta),
            "fiabilidad": fiabilidad_cancion(carpeta, diag or None),
            "marca": marca_de_cancion(carpeta, analisis, proyecto)}


# ---------------- corrections from the tab viewer (roadmap A2+A3) ----------------
# Saved in analisis.json under "correcciones"; the original "tab" is never changed, so every correction can be
# undone and the marked bars can be sent as labelled data. Indices are those of the original tab.
#   notas:     {"<note index>": {"p": pitch, "c": GP string (1 = highest), "f": fret}} or {"borrar": true};
#              either can carry "muerta": true / false (B3: the note made a dead note or a plucked one)
#   mover:     {"<bar index>": sixteenths}  the bar's notes moved earlier (<0) or later (>0)
#   mal:       [bar index, ...]             bars the player marked as wrong
#   secciones: [{"compas": bar index, "nombre": name}, ...]  sections named by hand (None/absent: automatic)
#   sin_aplicar: true while the XML and the .psarc don't have them yet
# Bar index = position in compases (0 = the empty COUNT bar), the same numbering minus one as the .gp5 and the
# per-bar map (bar k of the report = index k - 1).
SECCIONES_A_MANO = ("intro", "verse", "prechorus", "chorus", "bridge", "solo", "riff", "outro")


def leer_tiempo(texto):
    """Seconds of a time typed by the user ("2:14", "1:02:03", "2:14.5" or plain seconds, "134"); None if it isn't one."""
    partes = str(texto).strip().replace(",", ".").split(":")
    if not 1 <= len(partes) <= 3 or not all(p.isascii() and p.isdigit() for p in partes[:-1]):
        return None
    if not re.fullmatch(r"\d+(\.\d*)?", partes[-1], re.ASCII):
        return None
    valores = [float(p) for p in partes]
    if any(v >= 60 for v in valores[1:]):
        return None
    t = 0.0
    for v in valores:
        t = 60 * t + v
    return t


def compas_mas_cercano(compases, completo, t):
    """Index (1 on: 0 is the count-in) of the bar that starts nearest to the instant t of the .ogg, which is the game's
    time: completo has the silence in front (pad) in it. On a tie, the earlier one."""
    return min(range(1, len(compases)), key=lambda b: (abs(float(completo[compases[b][0]]) - t), b))


def compas_de_slot(compases, s):
    """Index in compases of the bar a sixteenth (grid slot, without the COUNT) falls in."""
    import bisect
    return max(0, bisect.bisect_right([b for b, _ in compases], s / 4 + 4) - 1)


def cuerdas_gp(cuerdas):
    """Open-string pitch of each Guitar Pro string number (1 = highest), from cuerdas (low to high)."""
    return {k + 1: o for k, o in enumerate(reversed(list(cuerdas)))}


def nota_otra_octava(p, cuerda, traste, cuerdas, d):
    """The note an octave up (d = 1) or down (d = -1) where the hand is: on the string whose fret is closest to
    the current one (the usual octave shape, two strings over), the same string on a tie. None if it doesn't fit."""
    abiertas = cuerdas_gp(cuerdas)
    p2 = p + 12 * d
    opciones = [(abs(p2 - o - traste), abs(c - cuerda), c, p2 - o) for c, o in abiertas.items()
                if 0 <= p2 - o <= TRASTE_MAX]
    if not opciones:
        return None
    _, _, c, f = min(opciones)
    return p2, c, f


def nota_otra_cuerda(p, cuerda, cuerdas, d):
    """The same note on the next higher string (d = -1, GP numbers go down) or lower string (d = 1). None if it
    doesn't fit there."""
    abiertas = cuerdas_gp(cuerdas)
    c2 = cuerda + d
    if c2 not in abiertas or not 0 <= p - abiertas[c2] <= TRASTE_MAX:
        return None
    return p, c2, p - abiertas[c2]


def aplicar_correcciones(tab, compases, corr, tecnicas=None, micro=None):
    """The tab with the viewer's corrections. Returns (tab, techniques, micro): the techniques (B2) and soft
    positions (B7) follow moved notes and are dropped for changed or deleted notes and the note before them; a dead
    note (B3, {"mute": 1}) follows its note and is set or taken away by "muerta"."""
    tecnicas, micro = tecnicas or {}, micro or {}
    if not corr:
        return [list(n) for n in tab], dict(tecnicas), dict(micro)
    notas = corr.get("notas") or {}
    mover = {int(k): int(v) for k, v in (corr.get("mover") or {}).items() if int(v)}
    tocadas = {int(k) for k, e in notas.items() if "p" in e or e.get("borrar")}
    out, tec, mic = [], {}, {}
    for i, (s0, s1, p, cu, f) in enumerate(tab):
        e = notas.get(str(i)) or {}
        if e.get("borrar"):
            continue
        if "p" in e:
            p, cu, f = int(e["p"]), int(e["c"]), int(e["f"])
        k = mover.get(compas_de_slot(compases, s0), 0)
        if s0 + k < 0:
            k = -s0
        limpia = i not in tocadas and (i + 1) not in tocadas
        if s0 in tecnicas and (limpia or tecnicas[s0].get("mute")):
            tec[s0 + k] = tecnicas[s0]
        if "muerta" in e:
            if e["muerta"]:
                tec[s0 + k] = {"mute": 1}
            elif (tec.get(s0 + k) or {}).get("mute"):
                del tec[s0 + k]
        if s0 in micro and limpia and not k:
            mic[s0] = micro[s0]
        out.append([s0 + k, s1 + k, p, cu, f, bool(k)])
    # a moved bar: same start as another note -> the moved one stays; overlaps -> the earlier note is cut
    out.sort(key=lambda n: (n[0], not n[5]))
    unicas = []
    for n in out:
        if unicas and unicas[-1][0] == n[0]:
            if n[5] or not unicas[-1][5]:
                continue
        unicas.append(n)
    for a, b in zip(unicas, unicas[1:]):
        if (a[5] or b[5]) and a[1] > b[0]:
            a[1] = max(a[0] + 1, b[0])
    return [n[:5] for n in unicas], tec, mic


# ---- Q6, "fewer notes": notes in a row with the same pitch and no gap between them become one long note. Nothing is changed in "tab": only
# "menos_notas" is saved in analisis.json and the notes are joined every time the song is written (after the corrections by hand), so turning it
# off gives back exactly the tab there was. "partidas" has the slots of the notes that came from splitting a long one (songs processed since
# 1.0.5, our own notes): then only those are joined to the note before. Without it, every repeated note is.
def partidas_de(an, compases, corr=None):
    """The slots of the notes that come from a split, where the corrections left them; None when the song doesn't say."""
    if an.get("partidas") is None:
        return None
    mover = {int(k): int(v) for k, v in ((corr or {}).get("mover") or {}).items()}
    return {int(s) + max(mover.get(compas_de_slot(compases, int(s)), 0), -int(s)) for s in an["partidas"]}


def buscar_uniones(tab, tecnicas, partidas=None, fines=None):
    """{slot of a note: [slots of the ones after it that join it]}. Notes in a row, same pitch, the first one lasting (as written, fin_escrito, or
    fines) until the second; dead notes and notes with a technique stay as they are."""
    fines = fines or [fin_escrito(int(n[0]), int(n[1])) for n in tab]
    orden = sorted(range(len(tab)), key=lambda i: tab[i][0])
    uniones, primera = {}, None
    for i, j in zip(orden, orden[1:]):
        a, b = tab[i], tab[j]
        if (a[2] == b[2] and a[0] < b[0] <= fines[i] and not tecnicas.get(int(a[0])) and not tecnicas.get(int(b[0]))
                and (partidas is None or int(b[0]) in partidas)):
            primera = int(a[0]) if primera is None else primera
            uniones.setdefault(primera, []).append(int(b[0]))
        else:
            primera = None
    return uniones


def aplicar_uniones(tab, uniones):
    """The tab with those notes joined: the first one keeps its string and fret and ends where the last one did."""
    if not uniones:
        return [tuple(n) for n in tab]
    fin = {int(n[0]): int(n[1]) for n in tab}
    fuera = {s for v in uniones.values() for s in v}
    return [(n[0], fin[uniones[int(n[0])][-1]], *n[2:]) if int(n[0]) in uniones else tuple(n) for n in tab if int(n[0]) not in fuera]


def duraciones_unidas(uniones):
    """With durations = on, a joined note ends where its last one was heard to end."""
    for s, v in (uniones or {}).items():
        ultima = DURACIONES.pop(v[-1], None)
        DURACIONES.pop(s, None)
        if ultima is not None:
            DURACIONES[s] = ultima


def cuenta_menos_notas(carpeta, an):
    """(how many notes "fewer notes" takes away, how many there are) for a song, without writing anything."""
    global DURACIONES_MODO
    guardado = DURACIONES_MODO, dict(DURACIONES)
    try:
        DURACIONES_MODO = preparar_duraciones(Path(carpeta), an.get("duraciones_modo") or "off")
        compases, corr = [tuple(c) for c in an["compases"]], an.get("correcciones") or {}
        tab, tec, _ = aplicar_correcciones([tuple(n) for n in an["tab"]], compases, corr,
                                           {int(k): v for k, v in (an.get("tecnicas") or {}).items()})
        return sum(len(v) for v in buscar_uniones(tab, tec, partidas_de(an, compases, corr)).values()), len(tab)
    finally:
        DURACIONES_MODO = guardado[0]
        DURACIONES.clear(); DURACIONES.update(guardado[1])


def texto_menos_notas(unidas, total):
    return T(f"{unidas} de {total} notas", f"{unidas} of {total} notes")


def secciones_de_correcciones(corr, compases):
    """The hand-named sections as the XML writer takes them (estructura["secciones"]), or None. A first section
    that doesn't start at the first bar gets a "riff" before it (the game needs a section from the start)."""
    secs = (corr or {}).get("secciones")
    if not secs:
        return None
    out = sorted(({"compas": int(s["compas"]), "beat": int(compases[int(s["compas"])][0]), "nombre": s["nombre"]}
                  for s in secs if 1 <= int(s["compas"]) < len(compases) and s.get("nombre") in NOMBRES_SECCION),
                 key=lambda s: s["compas"])
    if not out:
        return None
    if out[0]["compas"] > 1:
        out.insert(0, {"compas": 1, "beat": int(compases[1][0]), "nombre": "riff"})
    return out


def resumen_correcciones(corr):
    """Counts for messages: (changed notes, deleted notes, moved bars, bars marked wrong, named sections, notes made
    dead or plucked)."""
    corr = corr or {}
    notas = list((corr.get("notas") or {}).values())
    return (sum(1 for e in notas if "p" in e), sum(1 for e in notas if e.get("borrar")),
            sum(1 for v in (corr.get("mover") or {}).values() if int(v)), len(corr.get("mal") or []),
            len(corr.get("secciones") or []), sum(1 for e in notas if "muerta" in e and not e.get("borrar")))


def guardar_correcciones(carpeta, corr):
    """Saves the viewer's corrections in analisis.json as not applied yet (any regeneration applies them)."""
    import json
    ruta = Path(carpeta) / ANALISIS
    an = json.loads(ruta.read_text(encoding="utf-8"))
    corr = {k: v for k, v in (corr or {}).items() if v and k != "sin_aplicar"}
    an["correcciones"] = {**corr, "sin_aplicar": True} if corr else (
        {"sin_aplicar": True} if an.get("correcciones") else None)
    guardar_analisis(carpeta, an)


def texto_correcciones(corr):
    cambiadas, borradas, movidos, mal, secs, muertas = resumen_correcciones(corr)
    def n(k, es1, esn, en1, enn):
        return T(f"{k} {es1 if k == 1 else esn}", f"{k} {en1 if k == 1 else enn}")
    partes = []
    if cambiadas:
        partes.append(n(cambiadas, "nota cambiada", "notas cambiadas", "note changed", "notes changed"))
    if borradas:
        partes.append(n(borradas, "nota quitada", "notas quitadas", "note removed", "notes removed"))
    if movidos:
        partes.append(n(movidos, "compás movido", "compases movidos", "bar moved", "bars moved"))
    if mal:
        partes.append(n(mal, "compás marcado como mal", "compases marcados como mal", "bar marked wrong",
                        "bars marked wrong"))
    if secs:
        partes.append(n(secs, "sección con nombre", "secciones con nombre", "named section", "named sections"))
    if muertas:
        partes.append(n(muertas, "nota muerta puesta o quitada", "notas muertas puestas o quitadas",
                        "dead note set or unset", "dead notes set or unset"))
    return ", ".join(partes) or T("ninguna", "none")


def enviar_correcciones(carpeta):
    """Uploads the corrections and the bars marked wrong of a song (labelled data to improve the detection):
    the original tab, the corrections, the bars and the diagnosis. Never the audio. Saved for later if the
    server can't be reached. Returns True if sent or queued."""
    import json, gzip, platform
    if not ENVIOS_URL:
        return False
    carpeta = Path(carpeta)
    try:
        an = json.loads((carpeta / ANALISIS).read_text(encoding="utf-8"))
    except Exception:
        return False
    corr = an.get("correcciones") or {}
    if not any(resumen_correcciones(corr)):
        return False
    datos = {"programa": "auto-cdlc", "tipo": "correcciones", "version": VERSION, "idioma": IDIOMA,
             "instalacion": id_instalacion(), "sistema": platform.platform(),
             "fecha": time.strftime("%Y-%m-%dT%H:%M:%S"),
             "cancion": {"archivo": carpeta.name, "estado": "correcciones", "resumen": texto_correcciones(corr),
                         "version_procesada": an.get("version")},
             "correcciones": corr,
             "analisis": {k: an.get(k) for k in ("tab", "compases", "completo", "cuerdas", "cents", "bpm", "pad",
                                                  "estructura", "tecnicas_modo", "dd_modo", "bajo_notas")}}
    try:
        if (carpeta / "diagnostico.json").exists():
            datos["cancion"]["diagnostico"] = (carpeta / "diagnostico.json").read_text(encoding="utf-8")
        cuerpo = gzip.compress(_anonimizar(json.dumps(datos, ensure_ascii=False, default=str)).encode("utf-8"))
    except Exception:
        return False
    try:
        _post_envio(cuerpo)
        return True
    except Exception:
        return _guardar_pendiente(cuerpo)


def regenerar(carpeta, tono=None, pua=None, velocidad=None, simple="igual", dd_inicial=None, compilar=True,
              sin_bajo=None, correcciones=None, dd=None, muertas=None, duraciones=None, guitarra=None, cents=None,
              marca=None, bajo=None, afinacion=None, letra=None, menos=None):
    """Rewrites a processed song's arrangement and project with other settings and rebuilds its .psarc,
    without analysing the audio again (seconds instead of minutes).
      tono:       bass_tone value (auto, clean, overdrive... or an official tone name)
      pua:        True / False
      velocidad:  scroll speed (0.5-5)
      simple:     simplified arrangement: None (none), 0 bar, 1 half, 2 beat, 3 eighth  [needs analisis.json]
      dd_inicial: starting difficulty in %                                           [needs analisis.json]
      dd:         how the levels are graded, notes or hand (B11b); None keeps the song's  [needs analisis.json]
      muertas:    dead notes (B3) "on" / "off", from the candidates in muertas.json (the notes keep their fingering);
                  None keeps the song's                              [needs analisis.json and muertas.json]
      duraciones: note durations (B14) "on" / "off", from the note ends in duraciones.json; None keeps the song's
                                                                [needs analisis.json and duraciones.json]
      sin_bajo:   True / False: add or remove the no-bass version (adding it separates the song again
                  when it has no _nobass.ogg). None: keep it as it is (and rebuild it along with the song)
      guitarra:   "accompaniment" (or "chords", its old name): add the guitar accompaniment (C1: G1's chords, madmom
                  on the mix; madmom runs once and is kept in acordes.json); "test": the hand-made test part (G0);
                  "no": remove it;
                  None: keep it as it is (it is rewritten from the bass XML, so it follows the song's bars)
      correcciones: the tab viewer's corrections (see aplicar_correcciones), saved in analisis.json; {} removes
                  them. Saved corrections not applied yet are applied by any regeneration  [needs analisis.json]
      cents:      Tuning Pitch to write, in cents (the album's, see cents_del_disco). None: with album_cents on, the
                  album's when the song measures like it, else the song's own              [needs analisis.json]
      marca:      True / False: the reliability tag in the game's title (C3: "[?]" medium, "[??]" low; see
                  MARCAS_FIABILIDAD). None keeps the song's
      bajo:       whose bass notes (J5c): "own", "muscriptor" (it runs once and is kept in muscriptor.json) or
                  "with_guitar" (MuScriptor's if the song has or gets its guitar, ours if not; a song with notes
                  corrected by hand stays as it is). None keeps the song's, except when the MuScriptor guitar is being
                  added and bass_notes says it brings the bass            [needs analisis.json]
      afinacion:  tuning chosen by hand (leer_afinacion: "E", "Drop D"...), or "auto" for the one detected: the same notes
                  on other strings and frets (cambiar_afinacion). None keeps the song's      [needs analisis.json]
      letra:      "own" (the user's .lrc, see buscar_lrc), "online" (LRCLIB) or "no"; None keeps them [needs analisis.json]
      menos:      True / False: "fewer notes" (Q6), the repeated notes with no gap joined in one (see buscar_uniones); False gives
                  back the tab there was. None keeps the song's                              [needs analisis.json]
    Returns (psarc_paths, error, changes)."""
    import json, re as _re
    global PUA_FORZADA, DD_INICIAL, ARREGLO_SIMPLE, DD_GRADO, DURACIONES_MODO
    info = leer_cancion(carpeta)
    if info is None:
        return [], T("no hay proyecto .rs2dlc en esa carpeta", "no .rs2dlc project in that folder"), []
    carpeta, proyecto, an = info["carpeta"], info["datos"], info["analisis"]
    if (simple != "igual" or dd_inicial is not None or correcciones is not None or dd is not None) and an is None:
        return [], T("esta canción se procesó con una versión anterior a la 0.5.1: para cambiar el arreglo "
                     "simplificado o la dificultad hay que volver a procesarla (--force)",
                     "this song was processed with a version older than 0.5.1: to change the simplified "
                     "arrangement or the difficulty it has to be processed again (--force)"), []
    if (afinacion is not None or letra is not None) and an is None:
        return [], T("esta canción se procesó con una versión anterior a la 0.5.1: para cambiar la afinación o la letra "
                     "hay que volver a procesarla (--force)",
                     "this song was processed with a version older than 0.5.1: to change its tuning or its lyrics it has "
                     "to be processed again (--force)"), []
    if menos is not None and an is None:
        return [], T("esta canción se procesó con una versión anterior a la 0.5.1: para tener menos notas hay que volver a procesarla "
                     "(--force)",
                     "this song was processed with a version older than 0.5.1: to have fewer notes it has to be processed again "
                     "(--force)"), []
    if menos is not None and bool(menos) == bool(an.get("menos_notas")):
        menos = None                                # already like that
        if all(x is None for x in (tono, pua, velocidad, dd_inicial, sin_bajo, correcciones, dd, muertas, duraciones, guitarra, cents,
                                   marca, bajo, afinacion, letra)) and simple == "igual" \
                and not (an.get("correcciones") or {}).get("sin_aplicar"):
            return [], None, [texto_sin_cambios()]
    if afinacion is not None:
        quiere_afin = leer_afinacion(afinacion)
        if quiere_afin is None:
            return [], T(f"afinación desconocida: {afinacion}", f"unknown tuning: {afinacion}"), []
    cambios = []
    DIAG.clear()
    if correcciones is not None:
        corr = {k: v for k, v in correcciones.items() if v and k != "sin_aplicar"}
        an["correcciones"] = {**corr, "sin_aplicar": True} if corr else None
        cambios.append(T("correcciones: ", "corrections: ") + texto_correcciones(corr))
    nombre = info["proyecto"].stem
    nada_mas = simple == "igual" and all(x is None for x in (
        tono, pua, velocidad, dd_inicial, sin_bajo, correcciones, dd, muertas, duraciones, guitarra, cents, marca, menos))
    solo_bajo = bajo is not None and nada_mas and afinacion is None and letra is None
    info_afin = txt_letra = None
    info_bajo, otro_bajo = None, (an or {}).get("bajo_otro")
    if bajo == "with_guitar" and an is None and (guitarra or modo_guitarra(carpeta, nombre)) != "muscriptor":
        bajo = None                     # an old song without that guitar: its bass stays, nothing to say no to
        if solo_bajo:
            return [], None, [texto_sin_cambios(vieja=True)]
    if bajo is not None and an is None:
        return [], T("esta canción se procesó con una versión anterior a la 0.5.1: para cambiar las notas del bajo hay "
                     "que volver a procesarla (--force)",
                     "this song was processed with a version older than 0.5.1: to change the bass notes it has to be "
                     "processed again (--force)"), []
    if an is not None:
        bajo_ahora = an.get("bajo_notas") or "own"
        if bajo is None and guitarra == "muscriptor" and BAJO_NOTAS != "own":
            bajo = "with_guitar"
        con_la_guitarra = bajo == "with_guitar" and not solo_bajo
        if bajo == "with_guitar":
            con = (guitarra or modo_guitarra(carpeta, nombre)) == "muscriptor"
            bajo = bajo_ahora if bajo_corregido(an) else "muscriptor" if con else "own"
        if bajo is not None and bajo != bajo_ahora:
            try:
                info_bajo, texto = cambiar_bajo(carpeta, nombre, an, bajo, info["diag"])
            except Exception as ex:
                if not con_la_guitarra:
                    return [], T(f"no se pudieron cambiar las notas del bajo: {ex}",
                                 f"couldn't change the bass notes: {ex}"), []
                # it only came along with the guitar: the guitar goes on and our bass stays
                texto = T(f"el bajo se queda con las notas de auto-cdlc: {ex}", f"the bass keeps auto-cdlc's notes: {ex}")
            cambios.append(texto)
        if an.get("bajo_notas") == "muscriptor" and "on" in (muertas, duraciones):
            return [], T("las notas muertas y la duración de las notas se miden sobre las notas de auto-cdlc: esta "
                         "canción lleva las de MuScriptor (--bass-notes own para volver)",
                         "dead notes and note durations are measured on auto-cdlc's notes: this song has MuScriptor's "
                         "(--bass-notes own to go back)"), []
        # "--regenerate all --bass-notes with_guitar": the songs it doesn't change aren't written or built again
        if solo_bajo and not info_bajo and not (an.get("correcciones") or {}).get("sin_aplicar"):
            return [], None, [texto_sin_cambios()]
        if afinacion is not None:
            info_afin = cambiar_afinacion(carpeta, nombre, an, quiere_afin, info["diag"])
            if info_afin:
                cambios.append(info_afin)
        if letra is not None:
            try:
                txt_letra = cambiar_letra(carpeta, nombre, an, letra, info["diag"])
                cambios.append(txt_letra)
            except RuntimeError as ex:
                # alone ("--regenerate all --lyrics own"), a song without its .lrc is just left as it is
                if str(ex) == texto_sin_lrc() and nada_mas and bajo is None and not info_afin:
                    return [], None, [texto_sin_lrc()]
                return [], str(ex), []
        if nada_mas and bajo is None and afinacion is not None and not info_afin and letra is None \
                and not (an.get("correcciones") or {}).get("sin_aplicar"):
            return [], None, [texto_sin_cambios()]      # "--regenerate all --tuning E": the songs already in E
    corregir = an is not None and bool(info_bajo or info_afin or (an.get("correcciones") or {}).get("sin_aplicar") or correcciones is not None
                                      or menos is not None)
    if an is not None:
        disco = None
        if cents is None and CENTS_DISCO:
            try:
                disco = cents_del_disco(carpeta)
            except Exception:
                disco = None
            if disco is not None:
                cents = disco["objetivo"]
        if cents is not None and abs(float(cents) - float(an.get("cents") or 0)) < 0.5:
            cents = None                            # already written like that
        if cents is not None:
            antes = float(an.get("cents") or 0)
            an["cents"] = round(float(cents), 1)
            cambios.append(T(f"Tuning Pitch del disco: {texto_cents(an['cents'])} (antes {texto_cents(antes)})",
                             f"album's Tuning Pitch: {texto_cents(an['cents'], 'en')} (before {texto_cents(antes, 'en')})"))
            _poner_cents_diag(carpeta, an["cents"])
    marca_antes = marca_de_cancion(carpeta, an, proyecto)
    titulo_antes = (proyecto.get("Title") or {}).get("Value")
    # written from scratch below when the XMLs are: then artista_ordenado finds nothing left to do
    artista_pr = proyecto.get("ArtistName") or {}
    orden_antes = bool(_articulo(artista_pr.get("Value") or "")) and artista_pr.get("SortValue") == a_ascii(artista_pr["Value"])
    meta = (an or {}).get("meta") or {"artista": proyecto["ArtistName"]["Value"],
                                      "titulo": quitar_marca_fiabilidad(proyecto["Title"]["Value"])}
    if pua is None:
        pua = info["pua"]
    elif pua != info["pua"]:
        cambios.append(T(f"púa: {si_no_txt(pua)}", f"pick: {si_no_txt(pua)}"))
    if tono is not None:
        obj, origen = _resolver_tono(alias_tono(tono), meta["artista"], meta["titulo"], pua)
        proyecto["Tones"] = [obj]
        cambios.append(T(f"tono: {origen}", f"tone: {origen}"))
        if an is not None:
            an["tono"], an["origen_tono"] = obj, origen
    if velocidad is not None:
        velocidad = round(min(5.0, max(0.5, float(velocidad))), 2)
        cambios.append(T(f"velocidad: {velocidad}", f"scroll speed: {velocidad}"))
    if an is not None and dd is not None and dd == (an.get("dd_grado") or "notes"):
        dd = None                                   # already graded that way
    if muertas is not None and an is not None and muertas == (an.get("muertas_modo") or "off"):
        muertas = None                              # already like that
    if muertas is not None:
        if an is None or not (carpeta / "muertas.json").exists():
            return [], T("esta canción se procesó antes de la 0.9.2 (no tiene muertas.json): para las notas muertas hay "
                         "que volver a procesarla (--force)",
                         "this song was processed before 0.9.2 (it has no muertas.json): for dead notes it has to be "
                         "processed again (--force)"), []
        n = marcar_muertas_guardadas(carpeta, an, muertas)
        cambios.append(T(f"notas muertas: {n}", f"dead notes: {n}") if muertas == "on" else
                       T("notas muertas: ninguna", "dead notes: none"))
    if duraciones is not None and an is not None and duraciones == (an.get("duraciones_modo") or "off"):
        duraciones = None                           # already like that
    if duraciones is not None and (an is None or not (carpeta / "duraciones.json").exists()):
        return [], T("esta canción se procesó antes de la 0.9.2 (no tiene duraciones.json): para la duración de las "
                     "notas hay que volver a procesarla (--force)",
                     "this song was processed before 0.9.2 (it has no duraciones.json): for the note durations it has "
                     "to be processed again (--force)"), []
    if an is not None and (simple != "igual" or dd_inicial is not None or pua != info["pua"] or corregir
                           or dd is not None or muertas is not None or duraciones is not None or cents is not None
                           or txt_letra):
        # rewrite the XMLs from the saved analysis with the new settings
        guardados = PUA_FORZADA, DD_INICIAL, ARREGLO_SIMPLE, DD_GRADO, DURACIONES_MODO
        try:
            # the note durations (B14) as when the song was processed (songs from before 0.9.2: off)
            DURACIONES_MODO = preparar_duraciones(carpeta, duraciones or an.get("duraciones_modo") or "off")
            PUA_FORZADA = pua
            # the levels are graded as when the song was processed (songs from before 0.9.1: by the beat)
            DD_GRADO = dd or an.get("dd_grado") or "notes"
            DD_INICIAL = float(dd_inicial) if dd_inicial is not None else float(an.get("dd_inicial") or 0)
            ARREGLO_SIMPLE = an.get("arreglo_simple") if simple == "igual" else simple
            completo = np.array(an["completo"]); compases = [tuple(c) for c in an["compases"]]
            # the viewer's corrections (A2+A3) go on top of the analysed tab, which is kept as it was
            corr = an.get("correcciones") or {}
            tab, tec, mic = aplicar_correcciones([tuple(n) for n in an["tab"]], compases, corr,
                                                 {int(k): v for k, v in (an.get("tecnicas") or {}).items()},
                                                 {int(k): tuple(v) for k, v in (an.get("micro") or {}).items()})
            if menos is not None:
                an["menos_notas"] = bool(menos)
            uniones = buscar_uniones(tab, tec, partidas_de(an, compases, corr)) if an.get("menos_notas") else {}
            if menos is not None:
                unidas = sum(len(v) for v in uniones.values())
                cambios.append(T(f"menos notas: {unidas} unidas a la anterior, quedan {len(tab) - unidas}",
                                 f"fewer notes: {unidas} joined to the one before, {len(tab) - unidas} left") if menos else
                               T(f"menos notas: no, vuelven las {len(tab)}", f"fewer notes: no, the {len(tab)} are back"))
            tab = aplicar_uniones(tab, uniones)
            duraciones_unidas(uniones)
            MICRO.clear(); MICRO.update(mic)
            TECNICAS.clear(); TECNICAS.update(tec)
            secs_mano = secciones_de_correcciones(corr, compases)
            estructura = {"secciones": secs_mano} if secs_mano else an.get("estructura")
            xml_path = carpeta / f"{nombre}_bass_RS2.xml"
            info_xml = escribir_xml_rs(xml_path, completo, compases, tab, an["cuerdas"], an["cents"], pua, meta,
                                       an["duracion_ogg"], estructura=estructura)
            if info_bajo:                        # J5c: what the report and the panel say about the tab in use
                guardada = (otro_bajo or {}).get("jugabilidad")
                _anotar_diag(carpeta, bajo=info_bajo, tablatura=resumen_tablatura(tab, compases, info_xml),
                             jugabilidad=guardada or jugabilidad(tab, compases, completo, info_xml, set(),
                                                                 float(an.get("pad") or 0)))
            if info_afin:                        # L1: the tab's numbers, and that the tuning was chosen by hand
                _anotar_diag(carpeta, tablatura=resumen_tablatura(tab, compases, info_xml),
                             afinacion={**((info["diag"] or {}).get("afinacion") or {}),
                                        "a_mano": afinacion_cancion(carpeta, an)["nombre"] if an.get("cuerdas_auto") else None})
            if menos is not None and not (info_bajo or info_afin):
                _anotar_diag(carpeta, tablatura=resumen_tablatura(tab, compases, info_xml))
            if corregir or muertas is not None:
                tempos = [int(round(60 / np.mean(np.diff(completo[b:b + n + 1])))) for b, n in compases]
                try:
                    escribir_gp5(carpeta / f"{nombre}.gp5", tab, compases, tempos, meta["artista"], meta["titulo"],
                                 an["cuerdas"])
                except Exception as ex:
                    log(T(f"  Aviso: no se pudo reescribir el .gp5: {ex}", f"  Warning: couldn't rewrite the .gp5: {ex}"))
                # preview at the first hand-named chorus; back where it was when those sections go
                inicio = inicio_preview(estructura, completo, an["duracion_ogg"]) if secs_mano else None
                if inicio is None and an.get("inicio_preview_antes") is not None:
                    inicio = float(an["inicio_preview_antes"])
                if (inicio is not None and (carpeta / f"{nombre}.ogg").exists()
                        and abs(inicio - float(an.get("inicio_preview") or 0)) > 0.05):
                    an.setdefault("inicio_preview_antes", an.get("inicio_preview"))
                    an["inicio_preview"] = escribir_preview(carpeta / f"{nombre}.ogg", carpeta / f"{nombre}_preview.ogg",
                                                            an["duracion_ogg"], inicio)
                    cambios.append(T("vista previa en el estribillo", "preview at the chorus") if secs_mano else
                                   T("vista previa como estaba", "preview back where it was"))
                if not secs_mano:
                    an.pop("inicio_preview_antes", None)
                if an.get("correcciones"):
                    an["correcciones"]["sin_aplicar"] = False
                    if correcciones is None:
                        cambios.append(T("correcciones aplicadas: ", "corrections applied: ") + texto_correcciones(corr))
            xml_simple = None
            if ARREGLO_SIMPLE is not None:
                tab_s = tab_simplificada(tab, compases, completo, ARREGLO_SIMPLE)
                if 8 <= len(tab_s) <= 0.85 * len(tab):
                    xml_simple = carpeta / f"{nombre}_bass2_RS2.xml"
                    escribir_xml_rs(xml_simple, completo, compases, tab_s, an["cuerdas"], an["cents"], pua,
                                    meta, an["duracion_ogg"], principal=False, estructura=estructura)
            if xml_simple is None and (carpeta / f"{nombre}_bass2_RS2.xml").exists():
                (carpeta / f"{nombre}_bass2_RS2.xml").unlink()
            if dd_inicial is not None:
                cambios.append(T(f"dificultad inicial: {DD_INICIAL:.0f} %", f"starting difficulty: {DD_INICIAL:.0f} %"))
                an["dd_inicial"] = DD_INICIAL
            if dd is not None:
                cambios.append(T("niveles de dificultad: ", "difficulty levels: ") + texto_dd_grado(dd))
            an["dd_grado"] = DD_GRADO
            if duraciones is not None:
                d_ = DIAG.get("duraciones") or {}
                cambios.append(T("duración de las notas: ", "note durations: ") + (
                    T(f"por la energía ({d_.get('acortadas', 0)} acortadas)",
                      f"by the loudness ({d_.get('acortadas', 0)} shortened)") if duraciones == "on" else
                    T("como antes", "as before")))
            an["duraciones_modo"] = DURACIONES_MODO
            if simple != "igual":
                cambios.append(T("arreglo simplificado: ", "simplified arrangement: ")
                               + ((NOMBRES_SIMPLE if IDIOMA == "es" else NOMBRES_SIMPLE_EN)[ARREGLO_SIMPLE]
                                  if xml_simple else "no"))
                an["arreglo_simple"] = ARREGLO_SIMPLE
            an["pua"] = pua
            vel = velocidad if velocidad is not None else info["velocidad"]
            escribir_proyecto(info["proyecto"], meta, xml_path, carpeta / f"{nombre}.ogg",
                              carpeta / f"{nombre}_preview.ogg", an["inicio_preview"], carpeta / an["portada"],
                              an["cuerdas"], an["cents"], pua, an["tono"], xml_simple=xml_simple,
                              xml_letra=carpeta / an["letra"] if an.get("letra") else None, velocidad=vel)
            if velocidad is not None:
                an["velocidad"] = velocidad
            guardar_analisis(carpeta, an)
            if letra == "no":
                (carpeta / f"{nombre}_vocals_RS2.xml").unlink(missing_ok=True)
        finally:
            PUA_FORZADA, DD_INICIAL, ARREGLO_SIMPLE, DD_GRADO, DURACIONES_MODO = guardados
    else:
        # older songs (or only tone / speed): edit the project and the XMLs in place
        for a in proyecto["Arrangements"]:
            if a["Case"] == "Instrumental" and a["Fields"][0].get("RouteMask", 4) == 4:
                f = a["Fields"][0]
                f["BassPicked"] = bool(pua)
                if velocidad is not None:
                    f["ScrollSpeed"] = velocidad
                x = carpeta / f["XML"]
                if x.exists():
                    t = x.read_text(encoding="utf-8")
                    x.write_text(_re.sub(r'bassPick="\d"', f'bassPick="{int(pua)}"', t), encoding="utf-8")
        clave = clave_dlc(info["proyecto"], {"album": (proyecto.get("AlbumName") or {}).get("Value", ""), **meta})
        if clave != proyecto.get("DLCKey"):
            poner_ids(proyecto, clave)
            cambios.append(T(f"clave nueva {clave}", f"new key {clave}"))
        info["proyecto"].write_text(json.dumps(proyecto, ensure_ascii=False, indent=2), encoding="utf-8")
        if an is not None:
            if velocidad is not None:
                an["velocidad"] = velocidad
            an["pua"] = pua
            guardar_analisis(carpeta, an)
    # C3: the reliability tag in the title, put again after the bass project (it may have been written from scratch)
    marca_ahora = marca_antes if marca is None else bool(marca)
    nivel = fiabilidad_cancion(carpeta, info["diag"] or None)
    titulo_juego = poner_marca_fiabilidad(info["proyecto"], marca_ahora, nivel)
    if marca_ahora != marca_antes or (marca_ahora and titulo_juego != titulo_antes):
        cambios.append(T("marca de fiabilidad en el título: ", "reliability tag in the title: ")
                       + (T(f"sí ('{titulo_juego}' en el juego", f"yes ('{titulo_juego}' in the game")
                          + (T(", fiabilidad alta: sin marca)", ", high reliability: no tag)") if nivel == "alta" else
                             T(", fiabilidad desconocida: sin marca)", ", unknown reliability: no tag)") if nivel is None
                             else ")") if marca_ahora else "no"))
    if an is not None and an.get("marca_fiabilidad") != marca_ahora:
        _anotar_analisis(carpeta, marca_fiabilidad=marca_ahora)
    if afinacion_con_nombre(carpeta, info["proyecto"]):     # songs made before strings 5 and 6 went like the 4th
        cambios.append(T("afinación con su nombre en el juego", "tuning with its name in the game"))
    if artista_ordenado(carpeta, info["proyecto"]) or orden_antes:     # songs made before 1.0.4
        cambios.append(T(f"el artista se ordena por «{orden_artista(meta['artista'])}» en el juego",
                         f"the game sorts the artist by '{orden_artista(meta['artista'])}'"))
    # G0 / G1 / C1: the guitar, rewritten after the bass (the bass project may have been written from scratch)
    if guitarra == "accompaniment":          # C1's name for G1's chords
        guitarra = "chords"
    modo_g = modo_guitarra(carpeta, nombre)
    if guitarra == "no" and modo_g:
        poner_guitarra(info["proyecto"], quitar=True)
        cambios.append(T("guitarra quitada", "guitar removed"))
    elif guitarra in ("chords", "muscriptor") or (modo_g in ("chords", "muscriptor") and guitarra not in ("no", "test")):
        modo_n = guitarra if guitarra in ("chords", "muscriptor") else modo_g
        try:
            cuenta = poner_guitarra(info["proyecto"], modo=modo_n)
        except Exception as ex:
            return [], T(f"no se pudo hacer la guitarra ({modo_n}): {ex}",
                         f"couldn't make the guitar ({modo_n}): {ex}"), cambios
        if guitarra == "chords":
            cambios.append(texto_guitarra_acordes(cuenta))
        elif guitarra == "muscriptor":
            cambios.append(texto_guitarra_muscriptor(cuenta))
    elif guitarra == "test" or (modo_g == "test" and guitarra != "no"):
        cuenta = poner_guitarra(info["proyecto"])
        if guitarra == "test":
            cambios.append(T(f"guitarra de prueba: {cuenta['acordes']} acordes, {cuenta['notas']} notas y "
                             f"{cuenta['formas']} formas en {cuenta['compases']} compases",
                             f"guitar test part: {cuenta['acordes']} chords, {cuenta['notas']} notes and "
                             f"{cuenta['formas']} hand shapes over {cuenta['compases']} bars"))
    proyecto_sb = None
    if sin_bajo is False and info["sin_bajo"]:
        quitados = quitar_version_sin_bajo(info["proyecto"])
        cambios.append(T("versión sin bajo quitada", "no-bass version removed")
                       + (f" ({', '.join(q for q in quitados if q.endswith('.psarc'))})" if any(
                           q.endswith(".psarc") for q in quitados) else ""))
    elif sin_bajo or info["sin_bajo"]:
        if not (carpeta / f"{nombre}{SUFIJO_SIN_BAJO}.ogg").exists():
            crear_ogg_sin_bajo(carpeta, nombre)
        proyecto_sb = escribir_proyecto_sin_bajo(info["proyecto"])   # follows the changes made to the song
        if sin_bajo and not info["sin_bajo"]:
            cambios.append(T("versión sin bajo añadida", "no-bass version added") if proyecto_sb else
                           T("no se pudo crear la versión sin bajo", "couldn't create the no-bass version"))
        _anotar_analisis(carpeta, sin_bajo=proyecto_sb is not None)
    if not cambios:
        cambios.append(T("sin cambios", "no changes"))
    try:
        with open(carpeta / "informe.txt", "a", encoding="utf-8") as f:
            f.write(f"\n{time.strftime('%Y-%m-%d %H:%M')} " + T("Regenerada: ", "Regenerated: ") + "; ".join(cambios) + "\n")
    except OSError:
        pass
    problemas = comprobar_dlc_builder(info["proyecto"])
    if problemas:
        return [], T("el proyecto tiene problemas: ", "the project has problems: ") + "; ".join(problemas), cambios
    if not compilar:
        return [], None, cambios
    rutas, error = compilar_psarc(info["proyecto"], CARPETA_PSARC, WWISE, conservar_fecha=True)
    if proyecto_sb is not None:
        rutas_sb, error_sb = compilar_sin_bajo(proyecto_sb, conservar_fecha=True)
        rutas = list(rutas) + list(rutas_sb)
        if error_sb and not error:
            error = T("versión sin bajo: ", "no-bass version: ") + error_sb
    return rutas, error, cambios


def texto_cents(cents, idioma=None):
    """'-30 cents' / '440 (0 cents)' for a Tuning Pitch."""
    if not round(float(cents)):
        return "440 (0 cents)"
    return f"{float(cents):+.0f} cents"


def _poner_cents_diag(carpeta, cents):
    """diagnostico.json -> resultado.cents_aplicados, so the report and the interface read the written Tuning Pitch."""
    import json
    ruta = Path(carpeta) / "diagnostico.json"
    try:
        d = json.loads(ruta.read_text(encoding="utf-8"))
        d.setdefault("resultado", {})["cents_aplicados"] = round(float(cents), 1)
        ruta.write_text(json.dumps(d, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    except Exception:
        pass


def _cancion_disco(carpeta):
    """(artist, album, measured cents, written cents) of a processed song, or None (no analisis.json, no album or no
    measured cents: songs from old versions keep their own)."""
    import json
    carpeta = Path(carpeta)
    try:
        an = json.loads((carpeta / ANALISIS).read_text(encoding="utf-8"))
        d = json.loads((carpeta / "diagnostico.json").read_text(encoding="utf-8"))
    except Exception:
        return None
    meta = an.get("meta") or {}
    album = normalizar_txt(meta.get("album") or "")
    medido = (d.get("transcripcion") or {}).get("cents")
    if not album or medido is None:
        return None
    return normalizar_txt(meta.get("artista") or ""), album, float(medido), float(an.get("cents") or 0)


def normalizar_txt(t):
    import unicodedata
    t = unicodedata.normalize("NFKD", str(t)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def discos_de(salida, carpetas=None):
    """{(artist, album): [(folder, measured, written)]} of the processed songs in `salida`; with `carpetas`, only the
    albums of those songs (their siblings are found among the folders of the same artist, 'Artist - ...')."""
    salida = Path(salida)
    if carpetas is None:
        candidatas = [d for d in salida.iterdir() if d.is_dir()] if salida.is_dir() else []
    else:
        prefijos = {Path(c).name.split(" - ")[0] + " - " for c in carpetas}
        candidatas = [d for d in salida.iterdir() if d.is_dir() and any(d.name.startswith(p) for p in prefijos)]
        candidatas += [Path(c) for c in carpetas if Path(c).parent.resolve() != salida.resolve()]
    discos = {}
    for d in candidatas:
        x = _cancion_disco(d)
        if x:
            discos.setdefault((x[0], x[1]), []).append((d, x[2], x[3]))
    if carpetas is not None:
        quiero = {(x[0], x[1]) for x in (_cancion_disco(c) for c in carpetas) if x}
        discos = {k: v for k, v in discos.items() if k in quiero}
    return discos


def objetivo_disco(medidos, margen=CENTS_DISCO_MARGEN, umbral=None):
    """The album's Tuning Pitch: the median of its songs' measured cents (only the songs within `margen` of it count
    and get it), written when it reaches the threshold, 440 if not. Returns (objetivo, median, indices of the songs
    that take it) or None for fewer than 2 such songs."""
    umbral = UMBRAL_CENTS if umbral is None else umbral
    if len(medidos) < 2:
        return None
    m = float(np.median(medidos))
    dentro = [i for i, c in enumerate(medidos) if abs(c - m) <= margen]
    if len(dentro) < 2:
        return None
    m = float(np.median([medidos[i] for i in dentro]))
    return (round(m, 1) if abs(m) >= umbral else 0.0), round(m, 1), dentro


def cents_del_disco(carpeta, margen=CENTS_DISCO_MARGEN):
    """The Tuning Pitch a song takes from its album (album_cents): {"objetivo", "mediana", "canciones"}, or None if
    the song has no album, measures unlike it (more than `margen` from its median) or is alone."""
    carpeta = Path(carpeta)
    for (_, _), canciones in discos_de(carpeta.parent, [carpeta]).items():
        r = objetivo_disco([m for _, m, _ in canciones], margen)
        if r is None:
            return None
        nombres = [canciones[i][0].resolve() for i in r[2]]
        if carpeta.resolve() not in nombres:
            return None
        return {"objetivo": r[0], "mediana": r[1], "canciones": len(r[2])}
    return None


def igualar_cents_discos(salida, carpetas=None, compilar=True, todas=False, margen=CENTS_DISCO_MARGEN):
    """album_cents: the songs of each album (of `carpetas`, or all of `salida`) that measure alike get the album's
    Tuning Pitch (objetivo_disco), rewriting only that (regenerar(cents=...)) and rebuilding their .psarc. Songs that
    already have it are left alone. Logs one line per album changed (todas: also 'nothing to change').
    Returns [(folder, change, error)]."""
    hechos = []
    for (artista, album), canciones in sorted(discos_de(salida, carpetas).items()):
        r = objetivo_disco([m for _, m, _ in canciones], margen)
        if r is None:
            continue
        objetivo, mediana, dentro = r
        cambiar = [canciones[i] for i in dentro if abs(canciones[i][2] - objetivo) >= 0.5]
        if not cambiar:
            continue
        try:                                   # the album's name as written (the key is normalised)
            import json
            album = (json.loads((canciones[0][0] / ANALISIS).read_text(encoding="utf-8")).get("meta") or {}).get(
                "album") or album
        except Exception:
            pass
        log(T(f"Tuning Pitch del disco ({canciones[0][0].name.split(' - ')[0]} › {album}): {texto_cents(objetivo)} "
              f"(mediana de {len(dentro)} canciones: {mediana:+.0f}); se cambian {len(cambiar)}:",
              f"Album Tuning Pitch ({canciones[0][0].name.split(' - ')[0]} › {album}): {texto_cents(objetivo, 'en')} "
              f"(median of {len(dentro)} songs: {mediana:+.0f}); changing {len(cambiar)}:"))
        for d, medido, escrito in cambiar:
            rutas, error, _ = regenerar(d, compilar=compilar, cents=objetivo)
            log(f"  {d.name}: {texto_cents(escrito)} -> {texto_cents(objetivo)}"
                + T(f" (medida {medido:+.0f})", f" (measured {medido:+.0f})") + (f"  ERROR: {error}" if error and compilar else ""))
            hechos.append((d, objetivo, error if compilar else None))
    if todas and not hechos:
        log(T("Ningún disco que igualar: cada uno ya tiene un solo Tuning Pitch.",
              "No album to even out: each already has one Tuning Pitch."))
    return hechos


def preparar_duraciones(carpeta, modo):
    """B14: loads a processed song's note ends (duraciones.json) into DURACIONES and returns the durations mode to
    write it with: modo, or "off" when the song has no duraciones.json (processed before 0.9.2)."""
    import json
    DURACIONES.clear()
    ruta = Path(carpeta) / "duraciones.json"
    if modo != "on" or not ruta.exists():
        return "off"
    try:
        cargar_duraciones(json.loads(ruta.read_text(encoding="utf-8")).get("notas"))
    except Exception:
        return "off"
    return "on"


def marcar_muertas_guardadas(carpeta, an, modo):
    """--regenerate --mutes: the dead notes (B3) of a processed song from its muertas.json, with today's thresholds,
    put into (on) or taken out of (off) its analysed techniques. The notes keep the string and fret they had.
    Returns how many are marked."""
    import json
    datos = json.loads((Path(carpeta) / "muertas.json").read_text(encoding="utf-8"))
    tec = {int(k): v for k, v in (an.get("tecnicas") or {}).items() if not v.get("mute")}
    n = 0
    if modo == "on":
        slots = {int(n_[0]) for n_ in an["tab"]}
        for cand in datos.get("candidatas") or []:
            if cand.get("slot") is not None and int(cand["slot"]) in slots and es_muerta(cand)[0]:
                tec[int(cand["slot"])] = {"mute": 1}
        n = sum(1 for v in tec.values() if v.get("mute"))
    an["tecnicas"] = {str(k): v for k, v in tec.items()}
    an["muertas_modo"] = modo
    return n


def texto_dd_grado(grado):
    if grado == "riff":
        return T("por el ritmo del riff y una curva de densidad (dd = riff)",
                 "by the riff's rhythm and a density curve (dd = riff)")
    return T("por el pulso y la mano (dd = hand)", "by the beat and the hand (dd = hand)") if grado == "hand" else \
        T("por el pulso (dd = notes)", "by the beat (dd = notes)")


def texto_dd(info):
    """The report's line on the difficulty levels: how many, how they are graded, stretched hand positions (D9)."""
    if not info or DD_MODO != "propia":
        return {"dlcbuilder": T("las crea DLC Builder", "made by DLC Builder"),
                "ninguna": T("ninguna", "none")}.get(DD_MODO, "-")
    out = T(f"{info.get('niveles')} niveles, ", f"{info.get('niveles')} levels, ") + texto_dd_grado(info.get("grado"))
    if info.get("anclas_estiradas"):
        n = info["anclas_estiradas"]
        out += T(f"; {n} posiciones de mano con el meñique estirado (ancho 5)",
                 f"; {n} hand positions with the pinky stretched (width 5)")
    return out


def si_no_txt(v):
    return T("sí", "yes") if v else T("no", "no")


def reempaquetar(entradas, salida=None):
    """Rebuilds the .psarc from each song's .rs2dlc project (and the XMLs it points to) without analysing
    the audio again: for people who edit the tab by hand (EOF, an XML editor, DLC Builder).
    With no folders, it builds every song in 'output' whose .psarc couldn't be built (e.g. Wwise was
    missing or was the wrong version)."""
    import json
    if not ruta_cdlc_pack().exists():
        log(T(f"No encuentro {ruta_cdlc_pack()}.", f"{ruta_cdlc_pack()} not found."))
        return 1
    if not WWISE:     # only a warning: songs whose audio is already converted (.wem) don't need it
        log(texto_wwise_no_valida() if WWISE_NO_VALIDAS else
            T("Aviso: no encuentro Wwise; solo se podrán crear los .psarc de canciones con el audio ya convertido.",
              "Warning: Wwise not found; only songs whose audio is already converted can be built."))
    if not entradas:
        for diag in sorted(Path(salida or AQUI / "output").glob("*/diagnostico.json")):
            try:
                ps = json.loads(diag.read_text(encoding="utf-8")).get("psarc")
            except Exception:
                continue
            if not ps or ps.get("codigo_salida") or not ps.get("tamaño_kb"):
                entradas.append(diag.parent)
        if not entradas:
            log(T("Todas las canciones de output tienen ya su .psarc. Para una en concreto:\n"
                  '  process.bat --rebuild "output\\Artista - Título"',
                  "Every song in output already has its .psarc. For a particular one:\n"
                  '  process.bat --rebuild "output\\Artist - Title"'))
            return 0
        log(T(f"Canciones sin .psarc: {len(entradas)}", f"Songs without a .psarc: {len(entradas)}"))
    CARPETA_PSARC.mkdir(parents=True, exist_ok=True)
    proyectos = []
    for e in entradas:
        e = Path(e)
        if e.is_file() and e.suffix.lower() == ".rs2dlc":
            proyectos.append(e)
        elif e.is_dir():
            encontrados = sorted(e.glob("*.rs2dlc")) or sorted(e.glob("*/*.rs2dlc"))
            proyectos += encontrados
            if not encontrados:
                log(T(f"  {e}: no hay ningún .rs2dlc", f"  {e}: no .rs2dlc in it"))
        else:
            log(T(f"  {e}: no existe", f"  {e}: doesn't exist"))
    bien = 0
    for k, pr in enumerate(proyectos, 1):
        log(T(f"[{k}/{len(proyectos)}] Empaquetando {pr.stem}...", f"[{k}/{len(proyectos)}] Packing {pr.stem}..."))
        rutas, error = compilar_psarc(pr, CARPETA_PSARC, WWISE, conservar_fecha=True)
        if rutas:
            bien += 1
            for r in rutas:
                log(f"  -> {r}")
            diag = pr.parent / "diagnostico.json"     # so a later --rebuild doesn't count it as missing
            try:
                d = json.loads(diag.read_text(encoding="utf-8"))
                d["psarc_sin_bajo" if es_proyecto_sin_bajo(pr) else "psarc"] = DIAG.get("psarc")
                if es_proyecto_sin_bajo(pr):
                    _anotar_analisis(pr.parent, psarc_sin_bajo=[str(x) for x in rutas])
                diag.write_text(json.dumps(d, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            except Exception:
                pass
        else:
            log(f"  ERROR: {error}")
    log(T(f"Terminado: {bien} de {len(proyectos)} .psarc creados en {CARPETA_PSARC}",
          f"Finished: {bien} of {len(proyectos)} .psarc built in {CARPETA_PSARC}"))
    return 0 if bien == len(proyectos) else 1


def mover_entradas(preguntar, hechas, descartadas):
    """Offers to move the batch's files out of the input folder: processed ones to 'processed', errors and
    songs with no bass to 'discarded'. Files are moved, never deleted (redoing a song with --force needs
    its audio). Subfolders are not scanned when looking for pending songs. The default answer is no."""
    if not hechas and not descartadas:
        return
    try:
        if not si_no(preguntar(T(f"\n¿Sacar de input los archivos de esta tanda? {len(hechas)} a 'processed', "
                                 f"{len(descartadas)} a 'discarded' (s/n)",
                                 f"\nMove this batch's files out of input? {len(hechas)} to 'processed', "
                                 f"{len(descartadas)} to 'discarded' (y/n)"), "n",
                               lambda x: x.lower()[:1] in "syn")) or preguntar.desatendido:
            return
    except Exception:
        return
    movidas = 0
    for rutas, sub in ((hechas, "processed"), (descartadas, "discarded")):
        for r in rutas:
            try:
                dest_dir = r.parent / sub
                dest_dir.mkdir(exist_ok=True)
                dest = dest_dir / r.name
                k = 2
                while dest.exists():
                    dest = dest_dir / f"{r.stem} ({k}){r.suffix}"; k += 1
                propia = buscar_lrc(r.parent / r.stem, r) if r.suffix.lower() != ".lrc" else None
                shutil.move(str(r), str(dest)); movidas += 1
                if propia is not None and propia.parent == r.parent:        # the song's own lyrics go with it
                    shutil.move(str(propia), str(dest.with_suffix(propia.suffix)))
            except Exception as ex:
                log(T(f"  No se pudo mover {r.name}: {ex}", f"  Couldn't move {r.name}: {ex}"))
    log(T(f"Movidos {movidas} archivos (subcarpetas 'processed' y 'discarded' de input).",
          f"Moved {movidas} files (subfolders 'processed' and 'discarded' of input)."))


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as ex:
        import traceback
        traza = traceback.format_exc()
        log(T(f"\nERROR: {ex}\n", f"\nERROR: {ex}\n") + traza)
        _informe_sistema("batch", "error", f"{type(ex).__name__}: {ex}"[:300], traza)
        raise SystemExit(1)
