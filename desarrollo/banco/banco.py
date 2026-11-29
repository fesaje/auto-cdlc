"""Evaluation bench (roadmap B1): one number per song, and a total, for a version of auto-cdlc.

The references are tabs corrected by hand (a .gp5 made by auto-cdlc and fixed by a bass player), frozen in
audio time so that any later version can be measured against them. They and the audio stay out of the
public repository (desarrollo/banco/datos/ is in .gitignore); this script is what goes in.

  uv run python desarrollo/banco/banco.py reference "output/Artist - Title" corrected.gp5 [--no-bars]
  uv run python desarrollo/banco/banco.py synthetic BENCH_FOLDER          # references from sintetico.py
  uv run python desarrollo/banco/banco.py evaluate output [--label 0.7.0]
  uv run python desarrollo/banco/banco.py compare results/0.7.0.json results/0.7.1.json
  uv run python desarrollo/banco/banco.py idmt IDMT_FOLDER [--notes]      # fingering (and notes) on IDMT-SMT-Bass-Single-Track

Metrics per song (see README.md):
  notes_f     F-measure of notes: onset within 50 ms and the same pitch (MIDI)
  onsets_f    the same ignoring pitch
  string_fret share of the matched notes on the same string and fret (when the reference has them)
  techniques  precision of the technique marks (slides, hammer-ons...); 1.0 while nothing is marked:
              a missing technique costs nothing, a wrong one does (roadmap rule 4)
  bars_f      F-measure of bar starts within 70 ms (unless the reference was made with --no-bars)
  score       100 x weighted mean: notes 0.55, string/fret 0.2, bars 0.2, techniques 0.05 (weights of the
              missing parts are spread over the rest)
"""
import argparse
import json
import os
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
DATOS = Path(os.environ.get("AUTO_CDLC_BANCO") or AQUI / "datos")
TOL_NOTA = 0.05
TOL_COMPAS = 0.07
PESOS = {"notes_f": 0.55, "string_fret": 0.2, "bars_f": 0.2, "techniques": 0.05}
ESTANDAR = [28, 33, 38, 43]          # E1 A1 D2 G2: Rocksmith tuning offsets are relative to these
# technique codes, from the Rocksmith XML note attributes and from Guitar Pro note effects
TECNICAS_XML = {"slideTo": "slide", "slideUnpitchTo": "slide", "hammerOn": "legato", "pullOff": "legato",
                "hopo": "legato", "bend": "bend", "vibrato": "vibrato", "mute": "dead", "palmMute": "palm_mute",
                "harmonic": "harmonic", "harmonicPinch": "harmonic", "tap": "tap", "slap": "slap", "pluck": "pop"}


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


def leer_xml(ruta, pad):
    """Notes of the hardest level and bar starts of a Rocksmith bass XML, in song time.
    Notes: dicts with t, midi, string (0 = lowest), fret and techniques."""
    raiz = ET.parse(ruta).getroot()
    tun = raiz.find("tuning")
    offsets = [int(tun.get(f"string{i}", 0)) for i in range(4)] if tun is not None else [0, 0, 0, 0]
    abiertas = [b + o for b, o in zip(ESTANDAR, offsets)]
    niveles = raiz.find("levels")
    nivel = max(niveles, key=lambda lv: len(lv.find("notes"))) if niveles is not None and len(niveles) else None
    notas = []
    for n in (nivel.find("notes") if nivel is not None else []):
        cuerda, traste = int(n.get("string")), int(n.get("fret"))
        tec = sorted({c for a, c in TECNICAS_XML.items() if n.get(a) not in (None, "", "0", "-1")})
        notas.append({"t": round(float(n.get("time")) - pad, 4), "midi": abiertas[cuerda] + traste,
                      "string": cuerda, "fret": traste, "techniques": tec})
    compases = [round(float(b.get("time")) - pad, 4) for b in raiz.find("ebeats") if b.get("measure") is not None]
    return sorted(notas, key=lambda x: x["t"]), compases, [float(b.get("time")) - pad for b in raiz.find("ebeats")]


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


def cmd_synthetic(a):
    """References from the synthetic cases of desarrollo/pruebas/sintetico.py (known answer, no strings)."""
    for caso in sorted(p for p in Path(a.bench).iterdir() if (p / "verdad.json").exists()):
        v = json.loads((caso / "verdad.json").read_text(encoding="utf-8"))
        ref = {"song": a.prefix + caso.name, "folder": None, "fingerprint": None, "file": None,
               "from_version": "synthetic", "bars": v["downbeats"],
               "notes": [{"t": n["t"], "midi": n["midi"], "string": None, "fret": None, "techniques": []}
                         for n in v["notas"]]}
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


def medir(ref, est_notas, est_compases, diag):
    """Every metric of one song against its reference."""
    rn = ref["notes"]
    if rn:     # only the stretch the reference covers (intros and endings it leaves out don't count)
        a, b = rn[0]["t"] - 1.0, rn[-1]["t"] + 1.0
        est_notas = [n for n in est_notas if a <= n["t"] <= b]
    pares = emparejar(rn, est_notas, TOL_NOTA, lambda r, e: r["midi"] == e["midi"])
    pares_t = emparejar(rn, est_notas, TOL_NOTA)
    m = {"ref_notes": len(rn), "est_notes": len(est_notas),
         "notes_f": round(f1(len(rn), len(est_notas), len(pares)), 4),
         "onsets_f": round(f1(len(rn), len(est_notas), len(pares_t)), 4),
         "pitch_class_ok": round(sum(rn[i]["midi"] % 12 == est_notas[j]["midi"] % 12 for i, j in pares_t)
                                 / max(len(pares_t), 1), 4)}
    con_cuerda = [(i, j) for i, j in pares if rn[i].get("string") is not None]
    m["string_fret"] = (round(sum(rn[i]["string"] == est_notas[j]["string"] and rn[i]["fret"] == est_notas[j]["fret"]
                                  for i, j in con_cuerda) / len(con_cuerda), 4) if con_cuerda else None)
    marcadas = [(i, j) for i, j in pares if est_notas[j]["techniques"]]
    m["techniques_marked"] = sum(len(est_notas[j]["techniques"]) for _, j in pares)
    bien = sum(len(set(est_notas[j]["techniques"]) & set(rn[i]["techniques"])) for i, j in marcadas)
    m["techniques"] = round(bien / m["techniques_marked"], 4) if m["techniques_marked"] else 1.0
    en_ref = sum(len(rn[i]["techniques"]) for i, _ in pares)
    m["techniques_recall"] = round(bien / en_ref, 4) if en_ref else None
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


def cmd_evaluate(a):
    refs = sorted((DATOS / "references").glob("*.json"))
    if not refs:
        raise SystemExit(f"No references in {DATOS / 'references'} (see 'reference' and 'synthetic').")
    filas, version = [], None
    for r in refs:
        ref = json.loads(r.read_text(encoding="utf-8"))
        carpeta = buscar_carpeta(ref, a.output)
        if carpeta is None:
            print(f"  {ref['song']}: not found in {a.output}")
            filas.append({"song": ref["song"], "missing": True})
            continue
        _, xml, diag = carpeta_cancion(carpeta)
        version = version or diag.get("version")
        notas, compases, _ = leer_xml(xml, silencio_inicial(carpeta, diag))
        filas.append({"song": ref["song"], "folder": carpeta.name, **medir(ref, notas, compases[1:], diag)})
    hechas = [f for f in filas if not f.get("missing")]
    total = {k: round(float(np.mean([f[k] for f in hechas if f.get(k) is not None])), 4)
             for k in ("score", "notes_f", "onsets_f", "string_fret", "bars_f", "techniques")
             if any(f.get(k) is not None for f in hechas)}
    total["songs"], total["missing"] = len(hechas), len(filas) - len(hechas)
    etiqueta = a.label or version or "sin-version"
    res = {"label": etiqueta, "version": version, "output": str(Path(a.output).resolve()), "total": total,
           "songs": filas}
    destino = DATOS / "results" / f"{etiqueta}.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    tabla(filas)
    print(f"\nTOTAL {etiqueta}: score {total.get('score', 0):.1f} over {total['songs']} songs"
          + (f" ({total['missing']} missing)" if total["missing"] else "") + f"  -> {destino}")


def tabla(filas):
    cols = [("score", "score", "{:5.1f}"), ("notes_f", "notes", "{:5.3f}"), ("onsets_f", "onset", "{:5.3f}"),
            ("string_fret", "str/fr", "{:6.3f}"), ("bars_f", "bars", "{:5.3f}"), ("techniques", "tech", "{:5.3f}")]
    ancho = max([len(f["song"]) for f in filas] + [4])
    print(f"{'song':<{ancho}}  " + "  ".join(f"{t:>6}" for _, t, _ in cols))
    for f in filas:
        if f.get("missing"):
            print(f"{f['song']:<{ancho}}  (missing)")
            continue
        print(f"{f['song']:<{ancho}}  " + "  ".join(
            f"{(fmt.format(f[k]) if f.get(k) is not None else '-'):>6}" for k, _, fmt in cols))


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
    anotaciones = sorted(p for p in Path(a.folder).rglob("*") if p.suffix.lower() in (".xml", ".txt", ".csv", ".lab")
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
        tab, _ = c.digitar(qa, list(reversed(cuerdas)))
        base = 0 if cuerdas[0] == 28 else -1        # BEAD: XML string 0 is the B
        ok = [r["string"] is not None for r in ref]
        bien = sum(1 for r, n, v in zip(ref, tab, ok) if v and (4 - n[3]) + base == r["string"] and n[4] == r["fret"])
        fila = {"track": an.stem, "notes": len(ref), "fingering_ok": round(bien / max(sum(ok), 1), 4)}
        if a.notes:
            wav = next((p for p in an.parent.glob(an.stem.split("_annotation")[0] + "*.wav")), None) \
                or next(iter(sorted(an.parent.glob("*.wav"))), None)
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
    total = {"tracks": len(filas),
             "fingering_ok": round(sum(f["fingering_ok"] * f["notes"] for f in filas) / sum(f["notes"] for f in filas), 4)}
    if a.notes and any("notes_f" in f for f in filas):
        total["notes_f"] = round(float(np.mean([f["notes_f"] for f in filas if "notes_f" in f])), 4)
    print("TOTAL", json.dumps(total))
    destino = DATOS / "results" / f"idmt-{a.label or c.VERSION}.json"
    destino.parent.mkdir(parents=True, exist_ok=True)
    destino.write_text(json.dumps({"label": a.label or c.VERSION, "total": total, "tracks": filas}, indent=1),
                       encoding="utf-8")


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
    s.add_argument("output")
    s.add_argument("--label", help="name of the result (default: the version that made the output)")
    s = sub.add_parser("compare", help="compare two results")
    s.add_argument("a"); s.add_argument("b")
    s = sub.add_parser("idmt", help="fingering (and with --notes, transcription) on IDMT-SMT-Bass-Single-Track")
    s.add_argument("folder")
    s.add_argument("--notes", action="store_true", help="also transcribe each track's audio")
    s.add_argument("--label")
    a = ap.parse_args()
    {"reference": cmd_reference, "synthetic": cmd_synthetic, "evaluate": cmd_evaluate, "compare": cmd_compare,
     "idmt": cmd_idmt}[a.cmd](a)


if __name__ == "__main__":
    main()
