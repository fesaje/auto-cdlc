"""Synthetic bass lines with known techniques (roadmap B2): slides, hammer-ons, pull-offs, bends with their curve,
vibrato and plain plucks, at a steady tempo, over a quiet drum kit. Each pluck starts a string that rings with a
time-varying pitch: a slide goes up or down fret by fret (a short step per fret, as on a fretted neck), a hammer-on
or pull-off jumps at once with a small bump in loudness and no new pluck, a bend rises smoothly.

  uv run python desarrollo/pruebas/tecnicas.py generate OUT [--seed 1] [--bars 24] [--bpm 100]
  uv run python desarrollo/pruebas/tecnicas.py evaluate OUT [--mode safe|all] [--wav bajo.wav]

'generate' writes OUT/bajo.wav (bass + a little drum bleed, like a separated stem), OUT/mezcla.wav and
OUT/verdad.json (beats, downbeats, notes with techniques written like the official charts: the slide on the note
it starts from, the legato on the note it arrives at). 'evaluate' transcribes bajo.wav with auto-cdlc, detects the
techniques and gives precision and recall of each one against the truth (onset within 50 ms and the same pitch).
"""
import argparse
import json
import sys
from pathlib import Path

import numpy as np
import soundfile as sf

SR = 44100
RAIZ = Path(__file__).resolve().parents[2]


def hz(midi):
    return 440.0 * 2 ** ((np.asarray(midi, dtype=float) - 69) / 12)


def cuerda(trayectoria, golpes, rng, brillo=0.6, ligados=()):
    """A string that rings with a pitch trajectory (MIDI per sample). golpes: [(sample, gain)] where it is plucked
    (the sound starts again, with a click); ligados: [(sample, bump)] hammer-ons and pull-offs: the sound goes on
    from where it was, a little louder and brighter, with no click. Harmonics decay faster the higher they are."""
    n = len(trayectoria)
    f = hz(trayectoria)
    fase = 2 * np.pi * np.cumsum(f) / SR
    eventos = sorted([(i, g, True) for i, g in golpes] + [(i, b, False) for i, b in ligados])
    out = np.zeros(n)
    for h in range(1, 9):
        r = 0.9 + 0.9 * h * (1.2 - brillo)
        a = np.zeros(n)
        nivel = 0.0
        for k, (i, g, pulsada) in enumerate(eventos):
            fin = eventos[k + 1][0] if k + 1 < len(eventos) else n
            t = np.arange(fin - i) / SR
            if pulsada:
                nivel = g / h ** 1.3
                a[i:fin] = nivel * np.exp(-t * r) * np.minimum(1.0, t / 0.004)
            else:
                nivel = (a[i - 1] if i > 0 else 0.0) * g * (1 + 0.05 * h)
                a[i:fin] = nivel * np.exp(-t * r)
        out += a * np.sin(h * fase) * (f * h < 5000)
    for i, g in golpes:                     # the click of the pluck: a short burst of filtered noise
        m = min(int(0.012 * SR), n - i)
        ruido = rng.normal(0, 1, m) * np.exp(-np.arange(m) / (0.003 * SR)) * 0.25 * g
        out[i:i + m] += np.convolve(ruido, np.ones(4) / 4, mode="same")
    return out


def escalera(p0, p1, dur_s, paso_s=0.008):
    """Pitch of a fretted slide from p0 to p1 lasting dur_s: on each fret a little stay, then a quick glide of
    paso_s seconds to the next one."""
    n = max(int(dur_s * SR), 1)
    trastes = abs(p1 - p0)
    if trastes == 0:
        return np.full(n, float(p1))
    por_traste = n / trastes / SR                  # seconds per fret
    t = np.arange(n) / SR
    k = np.floor(t / por_traste)
    dentro = t - k * por_traste
    sub = np.clip((dentro - (por_traste - paso_s)) / paso_s, 0, 1)   # the glide at the end of each fret
    return p0 + np.sign(p1 - p0) * np.minimum(k + sub, trastes)


def generar(dest, semilla=1, compases=24, bpm=100):
    rng = np.random.default_rng(semilla)
    dest = Path(dest); dest.mkdir(parents=True, exist_ok=True)
    beat = 60.0 / bpm
    corchea = beat / 2
    t_ini = 1.0
    total_s = t_ini + compases * 4 * beat + 2.0
    n_total = int(total_s * SR)
    bajo = np.zeros(n_total)
    notas = []                      # truth, chart style
    beats = [t_ini + k * beat for k in range(compases * 4 + 1)]
    downbeats = beats[::4][:compases]
    escala = [28, 31, 33, 35, 36, 38, 40, 41, 43, 45]      # E minor-ish around the low strings

    def nota(t, midi, tec=None):
        notas.append({"t": round(t, 4), "midi": int(midi), "techniques": tec or []})

    # each bar: one figure, chosen in turn so every technique shows up many times
    figuras = ["slide_enlazado", "plano", "hammer", "slide_largo", "pull", "bend", "plano", "slide_bajada",
               "hammer_pull", "bend_suelta", "vibrato", "repetidas"]
    for c in range(compases):
        fig = figuras[c % len(figuras)]
        t0 = downbeats[c]
        i0 = int(t0 * SR)
        p = int(rng.choice(escala[1:7]))
        dur_compas = 4 * beat
        if fig in ("plano", "repetidas"):
            # four plucked quarter notes (repetidas: eighths on the same pitch), each its own string ring
            paso = corchea if fig == "repetidas" else beat
            for k in range(int(dur_compas / paso)):
                tk = t0 + k * paso
                pk = p if fig == "repetidas" else int(rng.choice(escala))
                n = int(paso * 0.95 * SR)
                x = cuerda(np.full(n, float(pk)), [(0, 1.0)], rng)
                bajo[int(tk * SR):int(tk * SR) + n] += x[:n_total - int(tk * SR)]
                nota(tk, pk)
            continue
        n = int(dur_compas * 0.97 * SR)
        tray = np.full(n, float(p))
        golpes = [(0, 1.0)]
        if fig in ("slide_enlazado", "slide_bajada", "slide_largo"):
            # pluck p, hold a quarter, slide (80-200 ms) 2-5 frets, hold the arrival; then a plucked note
            dp = int(rng.integers(2, 6)) * (-1 if fig == "slide_bajada" else 1)
            dur_sl = 0.08 + 0.12 * rng.random() if fig != "slide_largo" else 0.25
            i_sl = int(beat * SR)
            tray[i_sl:i_sl + int(dur_sl * SR)] = escalera(p, p + dp, dur_sl)[:n - i_sl]
            tray[i_sl + int(dur_sl * SR):] = p + dp
            llegada = t0 + beat + dur_sl
            nota(t0, p, ["slide"])
            nota(llegada, p + dp)          # the linked arrival note (official charts write it, no technique)
            i_otra = int(3 * beat * SR)
            tray = tray[:i_otra]
            x = cuerda(tray, golpes, rng)
            bajo[i0:i0 + len(x)] += x
            otra = int(rng.choice(escala))
            m = int(beat * 0.95 * SR)
            y = cuerda(np.full(m, float(otra)), [(0, 1.0)], rng)
            j = int((t0 + 3 * beat) * SR)
            bajo[j:j + m] += y
            nota(t0 + 3 * beat, otra)
            continue
        if fig in ("hammer", "pull", "hammer_pull"):
            # one string ringing through the bar: plucks and, between them, hammer-ons or pull-offs (no pluck)
            dp = int(rng.integers(2, 4))
            pasos = {"hammer": [(0, "p"), (dp, "l"), (0, "p"), (dp, "l")],
                     "pull": [(dp, "p"), (0, "l"), (dp, "p"), (0, "l")],
                     "hammer_pull": [(0, "p"), (dp, "l"), (0, "l"), (2 * dp, "p")]}[fig]
            ligados = []
            for k, (d, tipo) in enumerate(pasos):
                ik = int(k * beat * SR)
                tray[ik:] = p + d
                if tipo == "p":
                    golpes.append((ik, 1.0)) if k else None
                    nota(t0 + k * beat, p + d)
                else:
                    ligados.append((ik, 1.25 if d > pasos[k - 1][0] else 1.15))
                    nota(t0 + k * beat, p + d, ["legato"])
            x = cuerda(tray, golpes, rng, ligados=ligados)
            bajo[i0:i0 + len(x)] += x
            continue
        if fig in ("bend", "bend_suelta"):
            # pluck, after an eighth bend up a half tone or a tone in 120 ms, hold (and release)
            sube = float(rng.choice([1.0, 1.0, 0.5, 2.0]))
            i_b = int(corchea * SR); m = int(0.12 * SR)
            curva = sube * 0.5 * (1 - np.cos(np.linspace(0, np.pi, m)))
            tray[i_b:i_b + m] = p + curva
            tray[i_b + m:] = p + sube
            if fig == "bend_suelta":
                i_r = int(2 * beat * SR)
                tray[i_r:i_r + m] = p + sube - curva
                tray[i_r + m:] = p
            tray = tray[:int(3 * beat * SR)]
            nota(t0, p, ["bend"])
            x = cuerda(tray, golpes, rng)
            bajo[i0:i0 + len(x)] += x
            continue
        if fig == "vibrato":
            tt = np.arange(n) / SR
            tray = p + 0.3 * np.sin(2 * np.pi * 5.5 * tt) * np.minimum(1, tt / 0.3)
            tray = tray[:int(3 * beat * SR)]
            nota(t0, p, ["vibrato"])
            x = cuerda(tray, golpes, rng)
            bajo[i0:i0 + len(x)] += x
            continue
    # drums, quiet (bleed in a separated stem) and full (the mix)
    bat = np.zeros(n_total)
    tb = np.arange(int(0.25 * SR)) / SR
    bombo = np.sin(2 * np.pi * np.cumsum(120 * np.exp(-tb * 18) + 45) / SR) * np.exp(-tb * 14)
    tc = np.arange(int(0.2 * SR)) / SR
    caja = (rng.normal(0, 1, len(tc)) * 0.6 + np.sin(2 * np.pi * 190 * tc)) * np.exp(-tc * 22)
    for k, t in enumerate(beats[:-1]):
        i = int(t * SR)
        x = bombo if k % 2 == 0 else caja
        bat[i:i + len(x)] += x[:n_total - i] * 0.8
    bajo /= np.abs(bajo).max() + 1e-9
    stem = bajo * 0.8 + bat * 0.03
    mezcla = bajo * 0.6 + bat * 0.4
    sf.write(dest / "bajo.wav", stem / (np.abs(stem).max() + 1e-9) * 0.9, SR)
    sf.write(dest / "mezcla.wav", np.stack([mezcla, mezcla], 1) / (np.abs(mezcla).max() + 1e-9) * 0.9, SR)
    notas.sort(key=lambda x: x["t"])
    (dest / "verdad.json").write_text(json.dumps({"bpm": bpm, "beats": beats, "downbeats": downbeats, "notas": notas},
                                                 indent=0), encoding="utf-8")
    cuenta = {}
    for x in notas:
        for t in x["techniques"]:
            cuenta[t] = cuenta.get(t, 0) + 1
    print(f"{dest}: {len(notas)} notes, techniques {cuenta}")


def auto_cdlc():
    sys.argv, guardados = ["auto_cdlc.py"], sys.argv
    sys.path.insert(0, str(RAIZ))
    import auto_cdlc as c
    sys.argv = guardados
    return c


def emparejar(ref, est, tol=0.05):
    pares, usados = [], set()
    for i, r in enumerate(ref):
        mejor = None
        for j, e in enumerate(est):
            if j in usados or e["midi"] != r["midi"]:
                continue
            d = abs(e["t"] - r["t"])
            if d <= tol and (mejor is None or d < mejor[0]):
                mejor = (d, j)
        if mejor:
            usados.add(mejor[1]); pares.append((i, mejor[1]))
    return pares


def evaluar(dest, modo="safe", wav=None, mostrar=False):
    """Precision and recall of each technique on one synthetic case (transcription + detection, before the
    quantization). Returns {technique: (marked, right, in the truth, found)} and notes F."""
    c = auto_cdlc()
    dest = Path(dest)
    v = json.loads((dest / "verdad.json").read_text(encoding="utf-8"))
    c.TECNICAS_MODO = modo
    y, notas, *_, extra = c.transcribir(dest / (wav or "bajo.wav"), 60.0 / v["bpm"] / 4)
    notas2, tec = c.detectar_tecnicas(notas, extra["contorno"], modo)
    est = []
    for (t0, t1, p), t in zip(notas2, tec):
        tt = []
        if t:
            tt = [k for k in ("slide", "legato", "bend", "vibrato") if k in t]
            if "unpitched" in t:
                tt.append("slide")
        est.append({"t": t0, "midi": p, "techniques": tt, "raw": t})
    ref = v["notas"]
    pares = emparejar(ref, est)
    out = {}
    for k in ("slide", "legato", "bend", "vibrato"):
        marcadas = sum(1 for e in est if k in e["techniques"])
        bien = sum(1 for i, j in pares if k in est[j]["techniques"] and k in ref[i]["techniques"])
        en_ref = sum(1 for r in ref if k in r["techniques"])
        halladas = sum(1 for i, j in pares if k in ref[i]["techniques"] and k in est[j]["techniques"])
        out[k] = (marcadas, bien, en_ref, halladas)
    f = 2 * len(pares) / max(len(ref) + len(est), 1)
    if mostrar:
        emp = dict(pares)
        inv = {j: i for i, j in pares}
        for j, e in enumerate(est):
            r = ref[inv[j]] if j in inv else None
            if e["techniques"] or (r and r["techniques"]):
                print(f"  {e['t']:7.3f} {e['midi']:3d} est={e['techniques']} ref={r['techniques'] if r else '(no ref)'}")
        for i, r in enumerate(ref):
            if i not in emp and r["techniques"]:
                print(f"  {r['t']:7.3f} {r['midi']:3d} MISSING ref={r['techniques']}")
    return out, round(f, 3), c.DIAG.get("tecnicas_deteccion")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("generate"); s.add_argument("out"); s.add_argument("--seed", type=int, default=1)
    s.add_argument("--bars", type=int, default=24); s.add_argument("--bpm", type=float, default=100)
    s = sub.add_parser("evaluate"); s.add_argument("out", nargs="+"); s.add_argument("--mode", default="safe")
    s.add_argument("--wav"); s.add_argument("--show", action="store_true")
    a = ap.parse_args()
    if a.cmd == "generate":
        generar(a.out, a.seed, a.bars, a.bpm)
        return
    total = {}
    for d in a.out:
        r, f, desc = evaluar(d, a.mode, a.wav, a.show)
        print(f"{d}: notes F {f}  discarded {desc}")
        for k, (m, b, n, h) in r.items():
            print(f"  {k:8s} marked {m:3d}  right {b:3d}  precision {b / m if m else float('nan'):.2f}  "
                  f"in truth {n:3d}  recall {h / n if n else float('nan'):.2f}")
            T = total.setdefault(k, [0, 0, 0, 0])
            for x in range(4):
                T[x] += (m, b, n, h)[x]
    if len(a.out) > 1:
        print("TOTAL")
        for k, (m, b, n, h) in total.items():
            print(f"  {k:8s} precision {b / m if m else float('nan'):.2f} ({b}/{m})  recall {h / n if n else float('nan'):.2f} ({h}/{n})")


if __name__ == "__main__":
    main()
