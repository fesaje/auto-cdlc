"""Synthetic bass lines with known note lengths (roadmap B14, idea D3): plucked notes (Karplus-Strong, as sintetico.py)
that ring for a set time and are then stopped by the hand (a fast fade), over a drum kit and a pad that leak a little
into the bass stem (so the gaps are never real silence, as in a separated stem). Three styles:
  largas     whole, half and dotted notes that ring up to the next one (legato), some let go a beat early
  staccato   quarter and eighth notes stopped at once (a third of their slot): short notes with nothing to hold
  cortadas   notes that ring part of their slot and stop before the next one (a half note held 1.25 beats...)

  uv run python desarrollo/pruebas/duraciones.py generate OUT [--style cortadas] [--seed 1] [--bars 16] [--bpm 100]
  uv run python desarrollo/pruebas/duraciones.py all OUT          # the three cases, generated and evaluated
  uv run python desarrollo/pruebas/duraciones.py evaluate OUT...

'generate' writes OUT/bajo.wav (bass + bleed, like a separated stem), OUT/resto.wav, OUT/mezcla.wav, OUT/verdad.json
(beats, downbeats, notes with their length) and OUT/bass_RS2.xml, the "official" chart: each note with a sustain when
it rings a beat or more (as long as it rings), none otherwise. 'evaluate' runs auto-cdlc's transcription and
quantization on bajo.wav with the true beats, writes the arrangement with durations off and on, and measures the end
of the notes against the truth with the bench's medir_duraciones (banco.py). A synthetic case proves that the code
works, not which thresholds are right: the bench decides (banco.py durations).
"""
import argparse
import json
import sys
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
from sintetico import ks, bombo, caja, charles  # noqa: E402

# (position in sixteenths, slot length in sixteenths, sixteenths it rings, semitones from the root), per style and bar
PATRONES = {
    "largas": [
        [(0, 8, 8, 0), (8, 8, 8, 7)],
        [(0, 16, 12, 5)],
        [(0, 12, 12, 0), (12, 4, 4, 3)],
        [(0, 8, 4, 5), (8, 8, 8, 7)],
    ],
    "staccato": [
        [(0, 4, 1, 0), (4, 4, 1, 0), (8, 4, 1, 7), (12, 4, 1, 5)],
        [(0, 2, 1, 0), (2, 2, 1, 0), (4, 2, 1, 0), (6, 2, 1, 3), (8, 4, 1, 5), (12, 4, 2, 7)],
    ],
    "cortadas": [
        [(0, 8, 5, 0), (8, 8, 6, 5)],
        [(0, 4, 3, 7), (4, 4, 2, 5), (8, 8, 4, 3)],
        [(0, 12, 8, 0), (12, 4, 2, 10)],
        [(0, 16, 6, 7)],
    ],
}
ESTANDAR = [28, 33, 38, 43]


def generar(dest, estilo="cortadas", semilla=1, compases=16, bpm=100, fuga=0.08):
    rng = np.random.default_rng(semilla)
    dest = Path(dest); dest.mkdir(parents=True, exist_ok=True)
    beat = 60.0 / bpm
    semi = beat / 4
    t_ini = 1.0
    beats = [t_ini + k * beat for k in range(compases * 4 + 1)]
    downbeats = beats[:-1:4]
    total = int((beats[-1] + 2.0) * SR)
    bajo, bat, pad = np.zeros(total), np.zeros(total), np.zeros(total)

    def poner(dst, x, t0):
        i = int(t0 * SR); x = x[:max(0, total - i)]; dst[i:i + len(x)] += x

    for c in range(compases):
        for k, (f, g) in ((0, (bombo, 0.9)), (4, (caja, 0.7)), (8, (bombo, 0.9)), (12, (caja, 0.7))):
            poner(bat, g * f(rng), downbeats[c] + k * semi)
        for k in range(0, 16, 2):
            poner(bat, 0.5 * charles(rng), downbeats[c] + k * semi)
    raices = [40, 45, 43, 38]
    notas = []
    for c in range(compases):
        r = raices[(c // 2) % len(raices)]
        for pos, _, suena, nota in PATRONES[estilo][c % len(PATRONES[estilo])]:
            t0 = downbeats[c] + pos * semi + rng.normal(0, 0.003)
            dur = suena * semi
            p = max(28, r + nota)
            x = ks(440 * 2 ** ((p - 69) / 12), dur + 0.02, rng.uniform(0.7, 1.0), rng, brillo=0.5)
            apaga = int(0.015 * SR)                 # the hand stops the string: a fast fade, then nothing
            x[-apaga:] *= np.linspace(1, 0, apaga)
            poner(bajo, x, t0)
            notas.append({"t": round(t0, 4), "midi": int(p), "dur": round(dur, 4), "techniques": [],
                          # the "official" sustain: as long as it rings, from a beat on
                          "sus": round(dur, 4) if suena >= 4 else 0.0})
    for c, db in enumerate(downbeats):
        r = raices[(c // 2) % len(raices)] + 24
        tt = np.arange(int(4 * beat * SR)) / SR
        acorde = sum(np.sin(2 * np.pi * 440 * 2 ** ((r + k - 69) / 12) * tt) for k in (0, 4, 7))
        poner(pad, 0.04 * acorde * np.minimum(1, tt * 4), db)
    resto = 0.35 * bat + pad
    mezcla = 0.5 * bajo + resto
    escala = np.abs(mezcla).max() * 1.1
    # the separated stem keeps a little of the rest: the pad (so a gap is never silence) and less of the drums (more
    # kick makes the transcription split the long notes, which is not what these cases test)
    stem = 0.5 * bajo + fuga * pad + 0.1 * fuga * bat
    sf.write(dest / "mezcla.wav", mezcla / escala, SR)
    sf.write(dest / "bajo.wav", stem / escala, SR)
    sf.write(dest / "resto.wav", resto / escala, SR)
    json.dump({"bpm": bpm, "estilo": estilo, "compases": [4] * compases, "beats": beats, "downbeats": downbeats,
               "notas": notas}, open(dest / "verdad.json", "w"), indent=0)
    escribir_xml_oficial(dest / "bass_RS2.xml", notas, beats)
    return dest


def escribir_xml_oficial(ruta, notas, beats):
    """A minimal Rocksmith bass XML with the true notes and sustains (one level, E standard), for the bench."""
    L = ['<?xml version="1.0" encoding="UTF-8"?>', '<song version="7">',
         '  <tuning string0="0" string1="0" string2="0" string3="0" string4="0" string5="0" />',
         f'  <ebeats count="{len(beats)}">']
    L += [f'    <ebeat time="{t:.3f}" measure="{k // 4 + 1}" />' if k % 4 == 0 else f'    <ebeat time="{t:.3f}" />'
          for k, t in enumerate(beats)]
    L += ["  </ebeats>", '  <levels count="1">', '    <level difficulty="0">', f'      <notes count="{len(notas)}">']
    for n in notas:
        s = max(k for k, a in enumerate(ESTANDAR) if a <= n["midi"])
        sus = f' sustain="{n["sus"]:.3f}"' if n["sus"] > 0 else ""
        L.append(f'        <note time="{n["t"]:.3f}" string="{s}" fret="{n["midi"] - ESTANDAR[s]}"{sus} />')
    L += ["      </notes>", "    </level>", "  </levels>", "</song>"]
    Path(ruta).write_text("\n".join(L) + "\n", encoding="utf-8")


def auto_cdlc():
    sys.argv, guardados = ["auto_cdlc.py"], sys.argv
    sys.path.insert(0, str(AQUI.parents[1]))
    import auto_cdlc as c
    sys.argv = guardados
    return c


def banco():
    sys.path.insert(0, str(AQUI.parents[0] / "banco"))
    import banco as b
    return b


def evaluar(dest):
    """Transcription and quantization of bajo.wav on the true beats, the arrangement written with durations off and
    on, and the end of its notes against the truth (banco.medir_duraciones). Returns {mode: totals}."""
    c, b = auto_cdlc(), banco()
    dest = Path(dest)
    v = json.loads((dest / "verdad.json").read_text(encoding="utf-8"))
    grid = np.array(v["beats"], dtype=float)
    c.DIAG.clear()
    semi = float(np.median(np.diff(grid))) / 4
    y, notas, _, _, cents, _, pitches_pyin, extra = c.transcribir(dest / "bajo.wav", semi)
    notas, q, desfase, _, _, cuerdas, tab, _, _ = c.tab_desde_notas(notas, grid, pitches_pyin, extra.get("contorno"))
    ibi = float(np.mean(np.diff(grid[:5])))
    completo = np.concatenate([[grid[0] - k * ibi for k in (4, 3, 2, 1)], grid])
    pad = c.MARGEN_INICIAL - completo[0]
    completo = completo + pad
    compases = [(4 * k, 4) for k in range((len(completo) - 1) // 4)]
    meta = {"artista": "Synthetic", "titulo": dest.name, "album": "", "year": 2026}
    fines = list(c.DURACIONES_CANDIDATAS)
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        for modo in ("off", "on"):
            c.DURACIONES_MODO = modo
            c.cargar_duraciones(fines)
            x = Path(tmp) / f"{modo}.xml"
            c.escribir_xml_rs(x, completo, compases, tab, cuerdas, 0.0, False, meta, float(completo[-1]) + 2.0)
            est = b.leer_xml(x, pad)[0]
            filas = [{"song": dest.name, **b.medir_duraciones(v["notas"], v["beats"], est)}]
            out[modo] = b.totales_duraciones(filas)
            out[modo]["acortadas"] = (c.DIAG.get("duraciones") or {}).get("acortadas")
    c.DURACIONES_MODO = c.DURACIONES_POR_DEFECTO
    return out


def mostrar(nombre, r):
    for modo, t in r.items():
        f = lambda k, fmt="{:.2f}": "-" if t.get(k) is None else fmt.format(t[k])
        print(f"  {nombre:<22} {modo:<3}  long {t.get('dur_long', 0):3d}: |err| med {f('dur_long_med_b')} p90 "
              f"{f('dur_long_p90_b')} signed {f('dur_long_signed_b', '{:+.2f}')} beat | short {t.get('dur_short', 0):3d}: "
              f"sustain too many {f('dur_extra_share', '{:.0%}')} | too few {f('dur_missing_share', '{:.0%}')} | "
              f"shortened {t.get('acortadas')}")


def main():
    ap = argparse.ArgumentParser(description="synthetic note-length cases (roadmap B14)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("generate"); s.add_argument("out")
    s.add_argument("--style", default="cortadas", choices=list(PATRONES)); s.add_argument("--seed", type=int, default=1)
    s.add_argument("--bars", type=int, default=16); s.add_argument("--bpm", type=float, default=100)
    s = sub.add_parser("evaluate"); s.add_argument("out", nargs="+")
    s = sub.add_parser("all"); s.add_argument("out")
    a = ap.parse_args()
    if a.cmd == "generate":
        print(generar(a.out, a.style, a.seed, a.bars, a.bpm))
    elif a.cmd == "evaluate":
        for d in a.out:
            mostrar(Path(d).name, evaluar(d))
    else:
        for k, estilo in enumerate(PATRONES):
            d = generar(Path(a.out) / estilo, estilo, semilla=k + 1)
            mostrar(estilo, evaluar(d))


if __name__ == "__main__":
    main()
