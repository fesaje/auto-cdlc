"""Synthetic chord case for the guitar bench (roadmap G1, 11-12-2026): strummed guitar with a known answer.

22 bars at 100 BPM over bass and drums: open major and minor chords strummed in eighths (one with the third in the bass,
C/E), distorted power chords in eighth-note chugs, two sus chords ("other"), four bars of single notes (a melody, as a
lead part would play it) and four bars with two chords per bar. Writes:
  mezcla.wav          the mix
  guitarra.wav        the guitar alone (what a perfect "other" stem would be)
  verdad.json         beats, downbeats and the chord of every beat
  rhythm_RS2.xml      the "official" rhythm arrangement: chords, chord templates and hand shapes
  lead_RS2.xml        the "official" lead arrangement: the single notes
  combo_RS2.xml       the two together (what the guitar score must give 100 for; not put in the bench)
  bass_RS2.xml        the bass line (so that the case can be a bench song)

  uv run python desarrollo/pruebas/acordes.py make CARPETA
  uv run python desarrollo/pruebas/acordes.py all CARPETA [--fast]

'all' makes the case, a bench around it (CARPETA/banco: references, extracted, audio) and a run with its beat grid,
scores the official rhythm against itself (it must give 100), runs the madmom baseline ('banco.py chords') on the
mix and on Demucs' 'other' stem (with --fast, only the CNN on the mix) and the G1 rules on it ('banco.py chordrules'). Without --fast the run is auto-cdlc processing the mix (its own beat grid, a few
minutes); with --fast the grid is the true beats moved by up to 20 ms."""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
from sintetico import SR, bombo, caja, charles  # noqa: E402

CUERDAS = [40, 45, 50, 55, 59, 64]           # E2 A2 D3 G3 B3 E4
BAJO = [28, 33, 38, 43]
# chord shapes (frets of the 6 strings, -1 = not played) and the label the bench must read from them
FORMAS = {
    "G": ([3, 2, 0, 0, 0, 3], "G"), "D": ([-1, -1, 0, 2, 3, 2], "D"), "Em": ([0, 2, 2, 0, 0, 0], "Em"),
    "C": ([-1, 3, 2, 0, 1, 0], "C"), "C/E": ([0, 3, 2, 0, 1, 0], "C/E"), "Am": ([-1, 0, 2, 2, 1, 0], "Am"),
    "A5": ([-1, 0, 2, 2, -1, -1], "A5"), "C5": ([-1, 3, 5, 5, -1, -1], "C5"), "D5": ([-1, 5, 7, 7, -1, -1], "D5"),
    "Dsus4": ([-1, -1, 0, 2, 3, 3], "D?"), "Asus2": ([-1, 0, 2, 2, 0, 0], "A?"),
}
# (chords of the bar, style): one chord per bar, or two (half a bar each); None = the single-note bars
COMPASES = ([(["G"], "abierto"), (["D"], "abierto"), (["Em"], "abierto"), (["C"], "abierto"), (["G"], "abierto"),
             (["D"], "abierto"), (["C/E"], "abierto"), (["Am"], "abierto")]
            + [(["A5"], "quinta"), (["A5"], "quinta"), (["C5"], "quinta"), (["D5"], "quinta")]
            + [(["Dsus4"], "abierto"), (["Asus2"], "abierto")]
            + [(None, "solo")] * 4
            + [(["G", "C"], "abierto"), (["Am", "D"], "abierto"), (["Em", "C"], "abierto"), (["D", "G"], "abierto")])
MELODIA = [57, 60, 62, 64, 67, 69, 72]       # A minor pentatonic around the 5th fret


def pulsar(midi, dur, vel, rng, brillo=1.0):
    """A plucked string: decaying harmonics with random phases and a short noise attack (vectorised, fast)."""
    n = int(dur * SR)
    t = np.arange(n) / SR
    f = 440 * 2 ** ((midi - 69) / 12)
    x = np.zeros(n)
    for k in range(1, min(24, int(9000 / f)) + 1):
        x += (brillo / k ** 1.1) * np.sin(2 * np.pi * k * f * t + rng.uniform(0, 2 * np.pi)) * np.exp(-t * (1.2 + 0.5 * k))
    ruido = rng.normal(0, 1, min(n, int(0.004 * SR)))
    x[:len(ruido)] += 0.3 * ruido * np.linspace(1, 0, len(ruido))
    fade = min(n, int(0.01 * SR))
    x[n - fade:] *= np.linspace(1, 0, fade)
    return vel * x / (np.abs(x).max() + 1e-9)


def generar(dest, semilla=3, bpm=100):
    rng = np.random.default_rng(semilla)
    dest = Path(dest)
    dest.mkdir(parents=True, exist_ok=True)
    beat = 60.0 / bpm
    t_ini = 1.0
    n_comp = len(COMPASES)
    beats = [round(t_ini + k * beat, 4) for k in range(n_comp * 4 + 1)]
    downbeats = beats[:-1:4]
    total = int((beats[-1] + 2.5) * SR)
    gtr, bajo, bat = np.zeros(total), np.zeros(total), np.zeros(total)

    def poner(dst, x, t0, hasta=None):
        i = int(t0 * SR)
        x = x[:max(0, total - i)]
        if hasta is not None:                        # the next strum stops the strings
            x = x[:max(0, int((hasta - t0) * SR))].copy()
            fade = min(len(x), int(0.008 * SR))
            if fade:
                x[len(x) - fade:] *= np.linspace(1, 0, fade)
        dst[i:i + len(x)] += x

    acordes, formas, notas_lead, notas_bajo, por_pulso = [], [], [], [], []
    for c, (lista, estilo) in enumerate(COMPASES):
        d0 = downbeats[c]
        for k, (f_, g) in ((0, (bombo, 0.9)), (1, (caja, 0.7)), (2, (bombo, 0.9)), (3, (caja, 0.7))):
            poner(bat, g * f_(rng), d0 + k * beat)
        for k in range(8):
            poner(bat, 0.5 * charles(rng), d0 + k * beat / 2)
        if lista is None:                            # single notes: a melody in eighths, bass on A
            for k in range(8):
                t = d0 + k * beat / 2 + rng.normal(0, 0.003)
                p = int(rng.choice(MELODIA))
                s = max(i for i, a in enumerate(CUERDAS) if a + 5 <= p)
                notas_lead.append((round(t, 4), s, p - CUERDAS[s]))
                poner(gtr, pulsar(p, beat / 2 + 0.05, rng.uniform(0.7, 0.9), rng), t, t + beat / 2 - 0.01)
            for k in range(4):
                notas_bajo.append((round(d0 + k * beat, 4), 33))
                por_pulso.append("mono")
            continue
        partes = len(lista)
        for j, nombre in enumerate(lista):
            trastes, etiqueta = FORMAS[nombre]
            alturas = [CUERDAS[s] + f for s, f in enumerate(trastes) if f >= 0]
            a0 = d0 + j * 4 / partes * beat
            a1 = d0 + (j + 1) * 4 / partes * beat
            formas.append((round(a0, 4), round(a1 - 0.02, 4), nombre))
            por_pulso += [etiqueta] * (4 // partes)
            golpes = range(int(8 / partes))
            for g in golpes:                         # eighths: down on the beat, up off it
                t = a0 + g * beat / 2 + rng.normal(0, 0.004)
                arriba = g % 2 == 1 and estilo == "abierto"
                orden = sorted(alturas, reverse=arriba)
                vel = rng.uniform(0.55, 0.7) if arriba else rng.uniform(0.8, 1.0)
                sig = a0 + (g + 1) * beat / 2
                for i, p in enumerate(orden):
                    x = pulsar(p, beat / 2 + 0.1, vel / len(orden) ** 0.5, rng, brillo=1.0)
                    if estilo == "quinta":
                        x = np.tanh(4 * x) * 0.5
                    poner(gtr, x, t + i * 0.008, sig - 0.005)
                acordes.append((round(t, 4), nombre))
            # the bass plays the chord's lowest note in quarters
            raiz = min(alturas)
            pb = next(p for p in range(raiz - 36, raiz, 1) if p % 12 == raiz % 12 and p >= 28)
            for k in range(4 // partes):
                notas_bajo.append((round(a0 + k * beat, 4), pb))
    for t, p in notas_bajo:
        poner(bajo, pulsar(p, beat - 0.02, 0.9, rng, brillo=0.6), t, t + beat - 0.02)
    mezcla = 0.45 * gtr + 0.5 * bajo + 0.3 * bat
    escala = np.abs(mezcla).max() * 1.1
    sf.write(dest / "mezcla.wav", mezcla / escala, SR)
    sf.write(dest / "guitarra.wav", 0.45 * gtr / escala, SR)
    json.dump({"bpm": bpm, "beats": beats, "downbeats": downbeats, "chords_per_beat": por_pulso, "bass": notas_bajo},
              open(dest / "verdad.json", "w"), indent=0)
    nombres = list(FORMAS)
    escribir_xml_guitarra(dest / "rhythm_RS2.xml", "Rhythm", beats, nombres,
                          acordes=[(t, nombres.index(n)) for t, n in acordes],
                          formas=[(a, b, nombres.index(n)) for a, b, n in formas])
    escribir_xml_guitarra(dest / "lead_RS2.xml", "Lead", beats, [], notas=[(t, s, f, 0.0) for t, s, f in notas_lead])
    # both together, as one guitarist would play it alone (what G1 + G2 make): scored against the two, it gives 100
    escribir_xml_guitarra(dest / "combo_RS2.xml", "Combo", beats, nombres,
                          acordes=[(t, nombres.index(n)) for t, n in acordes],
                          formas=[(a, b, nombres.index(n)) for a, b, n in formas],
                          notas=[(t, s, f, 0.0) for t, s, f in notas_lead])
    escribir_xml_bajo(dest / "bass_RS2.xml", beats, notas_bajo)
    return dest


def _cabecera(arreglo, beats, cuerdas=6):
    L = ['<?xml version="1.0" encoding="UTF-8"?>', '<song version="8">', '  <title>Synthetic chords</title>',
         f'  <arrangement>{arreglo}</arrangement>', '  <capo>0</capo>', '  <centOffset>0</centOffset>',
         '  <tuning ' + " ".join(f'string{i}="0"' for i in range(6)) + ' />',
         f'  <songLength>{beats[-1] + 2:.3f}</songLength>', f'  <ebeats count="{len(beats)}">']
    L += [f'    <ebeat time="{t:.3f}" measure="{k // 4 + 1}" />' if k % 4 == 0 else f'    <ebeat time="{t:.3f}" measure="-1" />'
          for k, t in enumerate(beats)]
    L += ['  </ebeats>', '  <phrases count="1">', '    <phrase maxDifficulty="0" name="riff" />', '  </phrases>',
          '  <phraseIterations count="1">', f'    <phraseIteration time="{beats[0]:.3f}" phraseId="0" />',
          '  </phraseIterations>']
    return L


def escribir_xml_guitarra(ruta, arreglo, beats, plantillas, acordes=(), formas=(), notas=()):
    L = _cabecera(arreglo, beats) + [f'  <chordTemplates count="{len(plantillas)}">']
    for n in plantillas:
        tr = FORMAS[n][0]
        L.append(f'    <chordTemplate chordName="{n}" displayName="{n}" ' + " ".join(f'fret{i}="{x}"' for i, x in enumerate(tr))
                 + " " + " ".join(f'finger{i}="-1"' for i in range(6)) + " />")
    L += ['  </chordTemplates>', '  <levels count="1">', '    <level difficulty="0">', f'      <notes count="{len(notas)}">']
    L += [f'        <note time="{t:.3f}" string="{s}" fret="{f}" sustain="{su:.3f}" />' for t, s, f, su in notas]
    L += ['      </notes>', f'      <chords count="{len(acordes)}">']
    L += [f'        <chord time="{t:.3f}" chordId="{i}" />' for t, i in acordes]
    L += ['      </chords>', f'      <handShapes count="{len(formas)}">']
    L += [f'        <handShape chordId="{i}" startTime="{a:.3f}" endTime="{b:.3f}" />' for a, b, i in formas]
    L += ['      </handShapes>', '    </level>', '  </levels>', '</song>']
    Path(ruta).write_text("\n".join(L) + "\n", encoding="utf-8")


def escribir_xml_bajo(ruta, beats, notas):
    L = _cabecera("Bass", beats) + ['  <levels count="1">', '    <level difficulty="0">', f'      <notes count="{len(notas)}">']
    for t, p in notas:
        s = max(k for k, a in enumerate(BAJO) if a <= p)
        L.append(f'        <note time="{t:.3f}" string="{s}" fret="{p - BAJO[s]}" />')
    L += ['      </notes>', '    </level>', '  </levels>', '</song>']
    Path(ruta).write_text("\n".join(L) + "\n", encoding="utf-8")


def todo(dest, rapido=False):
    """The case, a bench around it, a run with a beat grid, and the guitar bench on it (see the module doc)."""
    dest = Path(dest).resolve()
    caso = generar(dest / "caso")
    os.environ["AUTO_CDLC_BANCO"] = str(dest / "banco")
    sys.path.insert(0, str(AQUI.parents[0] / "banco"))
    import banco as b
    c = b.auto_cdlc()
    nombre, clave = "Synthetic - Chords", "syntheticchords"
    ext = b.DATOS / "extracted" / clave
    ext.mkdir(parents=True, exist_ok=True)
    (b.DATOS / "audio").mkdir(parents=True, exist_ok=True)
    (b.DATOS / "references").mkdir(parents=True, exist_ok=True)
    for f in ("rhythm_RS2.xml", "lead_RS2.xml", "bass_RS2.xml"):
        shutil.copy(caso / f, ext / f)
    info = {"key": clave, "artist": "Synthetic", "title": "Chords", "tuning": [0] * 6, "cents": 0.0}
    (ext / "info.json").write_text(json.dumps(info), encoding="utf-8")
    (ext / "guitar.json").write_text(json.dumps({"key": clave, "arrangements": [
        {"type": "lead", "file": "lead_RS2.xml"}, {"type": "rhythm", "file": "rhythm_RS2.xml"}], "others": []}))
    audio = b.DATOS / "audio" / f"{nombre}.ogg"
    c.ffmpeg("-i", str(caso / "mezcla.wav"), "-c:a", "libvorbis", "-q:a", "6", "-metadata", "artist=Synthetic",
             "-metadata", "title=Chords", str(audio))
    ref = b.referencia_de_xml(ext / "bass_RS2.xml", info, audio, c)
    (b.DATOS / "references" / f"{nombre}.json").write_text(json.dumps(ref), encoding="utf-8")
    salida = b.DATOS / "outputs" / ("rejilla-verdad" if rapido else "auto-cdlc")
    if rapido:
        verdad = json.loads((caso / "verdad.json").read_text())
        rng = np.random.default_rng(7)
        pad = 0.5
        carpeta = salida / nombre
        carpeta.mkdir(parents=True, exist_ok=True)
        beats = [t + pad + rng.uniform(-0.02, 0.02) for t in verdad["beats"]]
        escribir_xml_bajo(carpeta / "x_RS2.xml", beats, [])
        (carpeta / "x.rs2dlc").write_text(json.dumps({"Arrangements": [
            {"Case": "Instrumental", "Fields": [{"XML": "x_RS2.xml", "Priority": 0}]}]}))
        # the bass line as auto-cdlc keeps it (tab on the 16th grid of 'completo', 4 count-in beats first), for H7
        paso = float(np.median(np.diff(beats)))
        completo = [beats[0] - (4 - k) * paso for k in range(4)] + beats + [beats[-1] + paso]
        tab = []
        for t, p in verdad.get("bass", []):
            i = int(np.argmin([abs(x - t) for x in verdad["beats"]]))
            tab.append([4 * i, 4 * i + 4, p, 0, 0])
        (carpeta / "analisis.json").write_text(json.dumps({"pad": pad, "completo": completo, "tab": tab,
                                                           "compases": [[4 + 4 * j, 4] for j in range(len(beats) // 4)]}))
        (carpeta / "diagnostico.json").write_text(json.dumps({"huella": ref["fingerprint"]}))
    else:
        r = subprocess.run([sys.executable, str(AQUI.parents[1] / "auto_cdlc.py"), str(audio), "--output", str(salida),
                            "--no-psarc", "--offline", "--no-questions", "--no-update", "--force", "--send", "no",
                            "--separation", "mdx"], cwd=str(AQUI.parents[1]), env=dict(os.environ, PYTHONUTF8="1"))
        if r.returncode:
            raise SystemExit("auto-cdlc failed")
    # 1. the official rhythm + lead (combo) against the bench: 100
    ok = salida / "_official"
    (ok / nombre).mkdir(parents=True, exist_ok=True)
    shutil.copy(caso / "combo_RS2.xml", ok / nombre / "x_guitar_RS2.xml")
    (ok / nombre / "diagnostico.json").write_text(json.dumps({"huella": ref["fingerprint"]}))
    b.cmd_guitar(argparse.Namespace(output=str(ok), file="*_guitar_RS2.xml", ref=None, label="synthetic-official"))
    # 2. the madmom baseline on the run's grid
    b.cmd_chords(argparse.Namespace(output=str(salida), source="mix" if rapido else "mix,other",
                                    recognizer="cnn" if rapido else "cnn,deepchroma", ref=None, quiet=True,
                                    label="synthetic-chords"))
    # 3. G1: the rules on madmom's chords, as auto-cdlc writes them (--guitar chords), and their variants
    b.cmd_chordrules(argparse.Namespace(output=str(salida), source="mix", ref=None, only=False,
                                        label="synthetic-chordrules"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["make", "all"])
    ap.add_argument("folder")
    ap.add_argument("--fast", action="store_true", help="with all: the true beats as the grid, no auto-cdlc run")
    a = ap.parse_args()
    if a.cmd == "make":
        print(generar(a.folder))
    else:
        todo(a.folder, a.fast)


if __name__ == "__main__":
    main()
