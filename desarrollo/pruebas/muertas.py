"""Synthetic bass lines with dead notes (roadmap B3, idea D5): plucked notes (Karplus-Strong, as sintetico.py) and
fret-hand mutes (a short thud with no pitch that stops at once), over a drum kit that leaks into the bass stem, in
three styles:
  rock    eighth-note roots, a dead note now and then before a change, kick on 1 and 3, snare on 2 and 4
  funk    sixteenth syncopation with ghost dead notes off the beat (the "e" and "a") between the kicks, a busy kick
          (some kicks fall off the beat too, with a real note or with nothing on the bass), hi-hat sixteenths
  reggae  one drop (kick and snare on 3), the bass rests on 1 and plays dead notes on the off-beat eighths

  uv run python desarrollo/pruebas/muertas.py generate OUT [--style funk] [--seed 1] [--bars 24] [--bpm 100] [--bleed 0.06]
  uv run python desarrollo/pruebas/muertas.py all OUT            # the six cases (two per style), generated and evaluated
  uv run python desarrollo/pruebas/muertas.py evaluate OUT... [--show]

'generate' writes OUT/bajo.wav (bass + drum bleed, like a separated stem), OUT/resto.wav (the rest of the mix: drums
and pad), OUT/mezcla.wav and OUT/verdad.json (beats, downbeats, notes; the dead ones with techniques ["dead"], so
'banco.py synthetic' makes a reference of it). 'evaluate' runs auto-cdlc's transcription and dead-note detection on
bajo.wav with resto.wav as the rest of the mix and gives precision and recall of the dead notes against the truth
(onset within 50 ms), and how many drum hits that leaked into the stem were taken for dead notes. A synthetic case
proves that the code works, not which thresholds are right: the bench decides (banco.py mutes).
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100
AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI))
from sintetico import ks, bombo, caja, charles  # noqa: E402


def muerta(rng, vel):
    """A fret-hand mute: the string is hit but the hand stops it at once. Low filtered noise plus a quick damped
    thump, about 60 ms, no stable pitch."""
    n = int(0.07 * SR)
    t = np.arange(n) / SR
    ruido = rng.normal(0, 1, n)
    for _ in range(3):                                    # low-pass: the thud of a muted string, not a hiss
        ruido = np.convolve(ruido, np.ones(24) / 24, mode="same")
    f = rng.uniform(55, 110) * (1 + 0.6 * np.exp(-t * 80))  # a sliding, unclear frequency
    golpe = 0.6 * np.sin(2 * np.pi * np.cumsum(f) / SR)
    x = (ruido / (np.abs(ruido).max() + 1e-9) + golpe) * np.exp(-t / 0.014)
    clic = np.zeros(n)
    m = int(0.004 * SR)
    clic[:m] = rng.normal(0, 1, m) * np.exp(-np.arange(m) / (0.001 * SR)) * 0.3
    return vel * (x + clic) / (np.abs(x).max() + 1e-9)


# (position in sixteenths, length in sixteenths, semitones from the root or "x" for a dead note), per style and bar
PATRONES = {
    "rock": [
        [(0, 2, 0), (2, 2, 0), (4, 2, 0), (6, 2, 0), (8, 2, 0), (10, 2, 0), (12, 2, 0), (14, 1, "x")],
        [(0, 2, 0), (2, 2, 0), (4, 2, 7), (6, 2, 7), (8, 2, 5), (10, 1, "x"), (12, 2, 5), (14, 2, 3)],
    ],
    "funk": [
        [(0, 2, 0), (3, 1, "x"), (4, 1, 12), (6, 1, 10), (7, 1, "x"), (8, 2, 0), (11, 1, "x"), (12, 1, 7), (14, 1, 10),
         (15, 1, "x")],
        [(0, 1, 0), (1, 1, "x"), (2, 2, 0), (5, 1, "x"), (6, 2, 3), (9, 1, "x"), (10, 2, 5), (13, 1, "x"), (14, 2, 7)],
    ],
    "reggae": [
        [(2, 1, "x"), (4, 4, 0), (10, 1, "x"), (12, 2, 7), (14, 2, 5)],
        [(2, 1, "x"), (4, 3, 3), (7, 1, 5), (10, 1, "x"), (12, 4, 0)],
    ],
}
# drums per style: (sixteenth, instrument) per bar
BATERIA = {
    "rock": [(0, "bombo"), (4, "caja"), (8, "bombo"), (12, "caja")] + [(k, "charles") for k in range(0, 16, 2)],
    # the funk kick also falls off the beat (on 3 and 10): one under a real note, the other under nothing
    "funk": [(0, "bombo"), (3, "bombo"), (4, "caja"), (8, "bombo"), (10, "bombo"), (12, "caja")]
            + [(k, "charles") for k in range(16)],
    "reggae": [(8, "bombo"), (8, "caja")] + [(k, "charles") for k in range(2, 16, 4)],
}


def generar(dest, estilo="funk", semilla=1, compases=24, bpm=100, fuga=0.06):
    rng = np.random.default_rng(semilla)
    dest = Path(dest); dest.mkdir(parents=True, exist_ok=True)
    beat = 60.0 / bpm
    semi = beat / 4
    t_ini = 1.0
    beats = [t_ini + k * beat for k in range(compases * 4 + 1)]
    downbeats = beats[:-1:4]
    fin = beats[-1] + 2.0
    total = int(fin * SR)
    bajo, bat, pad = np.zeros(total), np.zeros(total), np.zeros(total)

    def poner(dst, x, t0):
        i = int(t0 * SR); x = x[:max(0, total - i)]; dst[i:i + len(x)] += x

    instrumentos = {"bombo": (bombo, 0.9), "caja": (caja, 0.7), "charles": (charles, 0.6)}
    golpes_bombo = []
    for c in range(compases):
        for k, inst in BATERIA[estilo]:
            t = downbeats[c] + k * semi
            f, g = instrumentos[inst]
            poner(bat, g * f(rng), t)
            if inst == "bombo":
                golpes_bombo.append(round(t, 4))
    raices = [40, 45, 43, 38]
    eventos = []
    for c in range(compases):
        r = raices[(c // 2) % len(raices)] - (12 if rng.random() < 0.3 else 0)
        for pos, dur, nota in PATRONES[estilo][c % len(PATRONES[estilo])]:
            t0 = downbeats[c] + pos * semi + rng.normal(0, 0.003)
            eventos.append((t0, dur * semi, None if nota == "x" else max(28, r + nota)))
    eventos.sort()
    notas = []
    for i, (t0, d, p) in enumerate(eventos):
        sig = eventos[i + 1][0] if i + 1 < len(eventos) else t0 + d
        vel = rng.uniform(0.6, 1.0)
        if p is None:
            poner(bajo, muerta(rng, vel * 0.8), t0)
            # the dead note is written on the string and fret of the next plucked note, as transcribers do
            pn = next((e[2] for e in eventos[i + 1:] if e[2] is not None), 40)
            notas.append({"t": round(t0, 4), "midi": int(pn), "repetida": False, "techniques": ["dead"]})
            continue
        fin_nota = min(t0 + d * 0.92, sig) + 0.01
        x = ks(440 * 2 ** ((p - 69) / 12), fin_nota - t0 + 0.02, vel, rng, brillo=0.5)
        fade = int(0.02 * SR); x[-fade:] *= np.linspace(1, 0, fade)
        poner(bajo, x, t0)
        notas.append({"t": round(t0, 4), "midi": int(p), "repetida": bool(notas and notas[-1]["midi"] == p),
                      "techniques": []})
    for c, db in enumerate(downbeats):
        r = raices[(c // 2) % len(raices)] + 24
        tt = np.arange(int(4 * beat * SR)) / SR
        acorde = sum(np.sin(2 * np.pi * 440 * 2 ** ((r + k - 69) / 12) * tt) for k in (0, 4, 7))
        poner(pad, 0.04 * acorde * np.minimum(1, tt * 4), db)
    resto = 0.35 * bat + pad
    mezcla = 0.5 * bajo + resto
    escala = np.abs(mezcla).max() * 1.1
    stem = 0.5 * bajo + fuga * bat                 # the separated stem keeps a little of the drums
    sf.write(dest / "mezcla.wav", mezcla / escala, SR)
    sf.write(dest / "bajo.wav", stem / escala, SR)
    sf.write(dest / "resto.wav", resto / escala, SR)
    json.dump({"bpm": bpm, "estilo": estilo, "compases": [4] * compases, "beats": beats, "downbeats": downbeats,
               "notas": notas, "bombo": golpes_bombo, "fuga": fuga},
              open(dest / "verdad.json", "w"), indent=0)
    return dest


def auto_cdlc():
    sys.argv, guardados = ["auto_cdlc.py"], sys.argv
    sys.path.insert(0, str(AQUI.parents[1]))
    import auto_cdlc as c
    sys.argv = guardados
    return c


def emparejar(ref, est, tol=0.05):
    pares, usados = [], set()
    for i, r in enumerate(ref):
        cand = [(abs(e - r), j) for j, e in enumerate(est) if j not in usados and abs(e - r) <= tol]
        if cand:
            _, j = min(cand); usados.add(j); pares.append((i, j))
    return pares


def evaluar(dest, params=None, mostrar=False, sin_resto=False):
    c = auto_cdlc()
    dest = Path(dest)
    v = json.loads((dest / "verdad.json").read_text(encoding="utf-8"))
    c.DIAG.clear()
    _, notas, _, _, _, _, pp, extra = c.transcribir(dest / "bajo.wav", 60.0 / v["bpm"] / 4)
    resto = None if sin_resto else c.graves_del_resto([dest / "resto.wav"])
    guardado = dict(c.MUERTAS_PARAMS), c.MUERTAS_MODO
    try:
        c.MUERTAS_PARAMS.update(params or {})
        c.MUERTAS_MODO = "on"
        grid = np.array(v["beats"])
        _, _, _, _, _, _, tab, _, _ = c.tab_desde_notas(notas, grid, pp, extra["contorno"], resto)
    finally:
        c.MUERTAS_PARAMS.clear(); c.MUERTAS_PARAMS.update(guardado[0]); c.MUERTAS_MODO = guardado[1]
    cands = list(c.MUERTAS_CANDIDATAS)
    # the transcribed onsets come a little early or late: the shift that matches most notes, as evaluar.py does
    ref_t = [n["t"] for n in v["notas"]]
    desvio = max(np.arange(-0.04, 0.121, 0.004),
                 key=lambda d: len(emparejar(ref_t, [n[0] + d for n in notas], 0.03)))
    muertas_ref = [n["t"] for n in v["notas"] if "dead" in n["techniques"]]
    pulsadas_ref = [n["t"] for n in v["notas"] if "dead" not in n["techniques"]]
    marcadas = [cd for cd in cands if cd.get("elegida")]
    est = [cd["t"] + desvio for cd in marcadas]
    bien = emparejar(muertas_ref, est)
    ok_j = {j for _, j in bien}
    otras = [e for j, e in enumerate(est) if j not in ok_j]
    en_nota = len(emparejar(pulsadas_ref, otras))
    # kicks with no bass note within 50 ms: what leaks into the stem alone
    solo_bombo = [t for t in v["bombo"] if all(abs(t - x) > 0.05 for x in ref_t)]
    en_bombo = len(emparejar(solo_bombo, otras))
    cand_en_bombo = emparejar(solo_bombo, [cd["t"] + desvio for cd in cands])
    por_resto = sum(1 for _, j in cand_en_bombo if cands[j].get("motivo") == "resto")
    halladas = len(emparejar(muertas_ref, [cd["t"] + desvio for cd in cands]))
    if mostrar:
        inv = {j: i for i, j in bien}
        for k, cd in enumerate(cands):
            t = cd["t"] + desvio
            es = "DEAD" if any(abs(t - x) <= 0.05 for x in muertas_ref) else \
                ("note" if any(abs(t - x) <= 0.05 for x in pulsadas_ref) else
                 ("kick" if any(abs(t - x) <= 0.05 for x in solo_bombo) else "-"))
            print(f"  {t:7.3f} slot {cd.get('slot')}  truth {es:4s}  {'MARKED' if cd.get('elegida') else cd.get('motivo'):9s}"
                  f" pyin {cd['pyin_ok']:.2f} crepe {cd['crepe_ok']:.2f} attack {cd['ataque_db']:5.1f} level "
                  f"{cd['nivel_db']:6.1f} fall {cd['caida_db']:5.1f}/{cd['span_s']:.3f} flat {cd['plano']} rest "
                  f"{cd.get('resto_dt_ms')}ms {cd.get('resto_subida_db')}dB rel {cd.get('rel_resto_db')}")
    return {"case": dest.name, "dead": len(muertas_ref), "candidates_on_dead": halladas, "marked": len(marcadas),
            "right": len(bien), "on_note": en_nota, "on_kick": en_bombo, "kicks_alone": len(solo_bombo),
            "kicks_ruled_out_by_rest": por_resto, "in_tab": sum(1 for n in tab if c.es_nota_muerta(n[0]))}


CASOS = [("rock", 1, 110), ("rock", 2, 132), ("funk", 3, 96), ("funk", 4, 108), ("reggae", 5, 76), ("reggae", 6, 84)]


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("generate"); s.add_argument("out"); s.add_argument("--style", default="funk",
                                                                          choices=list(PATRONES))
    s.add_argument("--seed", type=int, default=1); s.add_argument("--bars", type=int, default=24)
    s.add_argument("--bpm", type=float, default=100); s.add_argument("--bleed", type=float, default=0.06)
    s = sub.add_parser("all"); s.add_argument("out"); s.add_argument("--bleed", type=float, default=0.06)
    s = sub.add_parser("evaluate"); s.add_argument("out", nargs="+"); s.add_argument("--show", action="store_true")
    s.add_argument("--no-rest", action="store_true", help="without the rest of the mix (no drum check)")
    a = ap.parse_args()
    if a.cmd == "generate":
        print(generar(a.out, a.style, a.seed, a.bars, a.bpm, a.bleed))
        return
    if a.cmd == "all":
        carpetas = [generar(Path(a.out) / f"muertas_{e}{s}_{b}bpm", e, s, 24, b, a.bleed) for e, s, b in CASOS]
    else:
        carpetas = a.out
    total = {}
    for d in carpetas:
        r = evaluar(d, mostrar=getattr(a, "show", False), sin_resto=getattr(a, "no_rest", False))
        p = r["right"] / r["marked"] if r["marked"] else float("nan")
        print(f"{r['case']}: dead {r['dead']}, candidates on them {r['candidates_on_dead']}, marked {r['marked']}, right "
              f"{r['right']} (precision {p:.2f}, recall {r['right'] / max(r['dead'], 1):.2f}), on a plucked note "
              f"{r['on_note']}, on a kick alone {r['on_kick']} (of {r['kicks_alone']}; ruled out by the rest "
              f"{r['kicks_ruled_out_by_rest']}), in the tab {r['in_tab']}", flush=True)
        for k in ("dead", "marked", "right", "on_note", "on_kick"):
            total[k] = total.get(k, 0) + r[k]
    if len(carpetas) > 1:
        print(f"TOTAL: precision {total['right'] / max(total['marked'], 1):.2f} ({total['right']}/{total['marked']}), "
              f"recall {total['right'] / max(total['dead'], 1):.2f} ({total['right']}/{total['dead']}), on a plucked "
              f"note {total['on_note']}, on a kick {total['on_kick']}")


if __name__ == "__main__":
    main()
