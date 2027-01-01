"""Automatic checks (roadmap A2): light tests that need no separation, no models and no game data, run by the GitHub Action
on every push to main (.github/workflows/pruebas.yml) and by hand:

    uv run --frozen python desarrollo/pruebas/automaticas.py            # everything that can run here
    uv run --frozen python desarrollo/pruebas/automaticas.py chords dd  # only the tests whose name has one of those words

They need only numpy, scipy, soundfile, pyloudnorm, mutagen and PyGuitarPro (no torch, no librosa). The cdlc-pack test runs
when the environment variable CDLC_PACK points to a cdlc-pack (the Action downloads it) or tools/cdlc-pack has one; otherwise
it is skipped. Fixture: desarrollo/pruebas/datos/sintetico, a synthetic song (sintetico.py, case 0 at 118 BPM) processed with
auto-cdlc on 12-12-2026: its analisis.json, its bass XMLs as they came out and the G0 test guitar written from them.

When a change to the program is meant to change the bass XML or the test guitar, write the fixture again with
`automaticas.py --update` (and say so in the commit)."""
import argparse
import contextlib
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import xml.etree.ElementTree as ET
from pathlib import Path

AQUI = Path(__file__).resolve().parent
RAIZ = AQUI.parents[1]
FIXTURE = AQUI / "datos" / "sintetico"
NOMBRE = "auto-cdlc - Synthetic test"
sys.path.insert(0, str(RAIZ))
sys.path.insert(0, str(RAIZ / "desarrollo" / "banco"))
_argv, sys.argv = sys.argv, ["auto_cdlc.py"]
import auto_cdlc as c        # noqa: E402
import banco as b            # noqa: E402
sys.argv = _argv
c.IDIOMA = "en"
ACTUALIZAR = False


class Saltada(Exception):
    """A test that can't run here (and says why)."""


def lineas_xml(ruta):
    """An arrangement XML's lines without the conversion date and the version comment (each release changes it), and
    with any line ending."""
    return [l for l in Path(ruta).read_text(encoding="utf-8").splitlines()
            if "lastConversionDateTime" not in l and not l.strip().startswith("<!-- auto-cdlc ")]


def escribir_ogg(ruta, y, sr):
    """An .ogg written a second at a time: libsndfile overflows the stack on Windows with a long one in a single write."""
    import soundfile as sf
    with sf.SoundFile(str(ruta), "w", sr, 1 if y.ndim == 1 else y.shape[1], format="OGG", subtype="VORBIS") as f:
        for i in range(0, len(y), sr):
            f.write(y[i:i + sr])


def cancion_de_prueba():
    """A copy of the fixture song in a temporary folder, with an .ogg and a preview of the song's length (generated: the
    audio isn't in the repository; only its length matters for the XML)."""
    import numpy as np
    import soundfile as sf
    d = Path(tempfile.mkdtemp(prefix="auto-cdlc-pruebas-")) / NOMBRE
    d.mkdir(parents=True)
    for f in FIXTURE.iterdir():
        if f.name not in ("guitar_test_RS2.xml", "verdad.json"):
            shutil.copy(f, d / f.name)
    an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
    sr = 44100
    t = np.arange(int(float(an["duracion_ogg"]) * sr)) / sr
    y = (0.2 * np.sin(2 * np.pi * 55 * t))[:, None].repeat(2, axis=1)
    escribir_ogg(str(d / f"{NOMBRE}.ogg"), y, sr)
    escribir_ogg(str(d / f"{NOMBRE}_preview.ogg"), y[: 30 * sr], sr)
    return d


def regenerar(d, **cambios):
    with contextlib.redirect_stdout(io.StringIO()):
        psarcs, error, hechos = c.regenerar(d, compilar=False, **cambios)
    assert error is None, error
    return hechos


# ---------------------------------------------------------------- the tests
def prueba_xml_bajo_sin_cambios():
    """The bass XML (and the Alt. Bass) written again from analisis.json, with every option off as the song had them,
    is the same as the one in the fixture (lastConversionDateTime aside)."""
    d = cancion_de_prueba()
    regenerar(d, correcciones={})          # 'no corrections' rewrites the XMLs from the saved analysis
    for suf in ("_bass_RS2.xml", "_bass2_RS2.xml"):
        nuevo, viejo = d / f"{NOMBRE}{suf}", FIXTURE / f"{NOMBRE}{suf}"
        if ACTUALIZAR:
            shutil.copy(nuevo, viejo)
        a, n = lineas_xml(viejo), lineas_xml(nuevo)
        if a != n:
            k = next(i for i, (x, y) in enumerate(zip(a + [""], n + [""])) if x != y)
            raise AssertionError(f"{suf} changed at line {k + 1}:\n  before: {a[k] if k < len(a) else '(end)'}\n"
                                 f"  now:    {n[k] if k < len(n) else '(end)'}")


def prueba_guitarra_g0_identica():
    """--guitar test (G0) writes the same test guitar as the one in the fixture."""
    d = cancion_de_prueba()
    regenerar(d, guitarra="test")
    nuevo = d / f"{NOMBRE}_guitar_RS2.xml"
    if ACTUALIZAR:
        shutil.copy(nuevo, FIXTURE / "guitar_test_RS2.xml")
    assert lineas_xml(nuevo) == lineas_xml(FIXTURE / "guitar_test_RS2.xml"), "the G0 test guitar changed"


def prueba_banco_guitarra_contra_si_misma():
    """The guitar bench gives 100 to an official arrangement scored against itself (here the G0 test guitar), and less to
    a different one; the same for H2's chord changes and strums per bar (phase E0's gate 0)."""
    g = b.leer_guitarra(FIXTURE / "guitar_test_RS2.xml", 0.0)
    m = b.medir_guitarra(g, g, g)
    assert m["score"] == 100.0, m
    for k in ("ch_root", "ch_compat", "ch_type", "ch_prec"):
        assert m[k] == 1.0, (k, m[k])
    # the same part one beat late is not 100
    raiz = ET.parse(FIXTURE / "guitar_test_RS2.xml").getroot()
    for e in raiz.iter():
        for k in ("time", "startTime", "endTime"):
            if e.get(k) is not None and e.tag not in ("ebeat",):
                e.set(k, f"{float(e.get(k)) + 0.5:.3f}")
    tmp = Path(tempfile.mkdtemp()) / "late_RS2.xml"
    ET.ElementTree(raiz).write(tmp, encoding="utf-8")
    m2 = b.medir_guitarra(g, g, b.leer_guitarra(tmp, 0.0))
    assert m2["score"] < 95.0, m2["score"]
    # H2 (phase E0): chord changes and strums per bar give 100 against itself, and less when they differ
    assert m["chg_sim"] == 100.0 and m["strum_sim"] == 100.0, m
    assert m["chg_bar"] == m["chg_bar_ref"] and m["strum_bar"] == m["strum_bar_ref"] == 4.0, m
    doble = {**g, "eventos": sorted(g["eventos"] + [(t + 0.25, ps, 0.0, True) for t, ps, _, ac in g["eventos"] if ac])}
    m3 = b.medir_guitarra(g, g, doble)
    assert m3["strum_bar"] == 8.0 and m3["strum_sim"] < 70, (m3["strum_bar"], m3["strum_sim"])
    G, C, Am = (7, "maj", 7), (0, "maj", 0), (9, "min", 9)
    assert b.cambios_por_compas([G, G, None, G, "mono", C, C, Am, Am], [0, 0, 0, 0, 1, 1, 1, 1, 2])[:3] == (2 / 3, 2, 3)
    assert b.cambios_por_compas([G, C, G, C], [0, 0, 0, 0])[:2] == (3.0, 3)
    assert b.cambios_por_compas([None, "mono"], [0, 0])[0] is None
    assert b.parecido_ritmo(None, 2.0) == 0.0 and b.parecido_ritmo(1.0, None) is None and b.parecido_ritmo(1.0, 3.0) == 50.0


def prueba_reglas_e1_acompanamiento():
    """Phase E1 of G5 (H7 the bass guides the root, H6 a fifth on doubtful runs, H1 harmonic rhythm), as written above
    G1_PARAMS: all off by default (the accompaniment doesn't change), the strong beats and half bars, the bass note of
    each beat from analisis.json (on the fixture: our bass XML's note times), and each rule on hand-made beats."""
    assert not any(c.G1_PARAMS[k] for k in ("quintas", "notas", "bajo", "quinta_dudosa", "ritmo_armonico"))
    assert c.tiempos_fuertes([0, 0, 0, 0, 1, 1, 1, 2, 2, 2, 2, 2, 2]) == \
        [True, False, True, False, True, False, False, True, False, False, True, False, False]
    assert c.medios_compases([True, False, True, False, True, False, False]) == [(0, 1), (2, 3), (4, 6)]
    # the bass notes of the fixture fall where our bass XML has them
    an = json.loads((FIXTURE / "analisis.json").read_text(encoding="utf-8"))
    notas = c.notas_bajo_de_analisis(an)
    xml = sorted(float(n.get("time")) for n in ET.parse(FIXTURE / f"{NOMBRE}_bass_RS2.xml").getroot()
                 .find("levels")[-1].find("notes"))
    assert all(any(abs(t - x) < 0.002 for x in xml) for t, _, _ in notas[:20]), (notas[:5], xml[:5])
    assert abs(c.notas_bajo_de_analisis(an, restar_pad=True)[0][0] - (notas[0][0] - an["pad"])) < 1e-9
    # bass per beat: attacked on the beat, held across it, or none
    beats = [0.0, 0.5, 1.0, 1.5, 2.0]
    assert c.bajo_por_pulso([(0.01, 0.9, 4), (1.2, 1.4, 7)], beats) == [4, 4, None, None]
    assert c.bajo_por_pulso([(0.01, 0.9, 4)], beats, sostenida=False) == [4, None, None, None]
    # a 4/4 bar and a half: C C C C | C C C C with the bass E (third: inversion, kept), then F (not a chord tone)
    C, Am = (0, "maj"), (9, "min")
    croma_f = [0.0] * 12
    for k, v in ((5, 1.0), (9, 0.6), (0, 0.8)):          # F A C: F major
        croma_f[k] = v
    rasgos = {"pulsos": [{"croma": croma_f, "ajuste": None, "cambio": None}] * 8}
    compas = [0, 0, 0, 0, 1, 1, 1, 1]
    et = [C] * 8
    bajo = [4, 4, 4, 4, 5, 5, 0, 0]
    igual, _ = c.decidir_acordes(et, rasgos, compas)
    assert igual == et                                     # everything off: madmom as it is
    h7, n7 = c.decidir_acordes(et, rasgos, compas, {"bajo": True}, bajo)
    assert h7 == [C] * 4 + [(5, "maj")] * 2 + [C] * 2, h7    # E under C stays C; F on beat 1 of bar 2 rules its half bar
    assert n7["bajo_cambia"] == 1 and n7["bajo_igual"] == 3, n7
    assert c.decidir_acordes([None] * 8, rasgos, compas, {"bajo": True}, bajo)[0] == [None] * 8   # never adds a chord
    assert c.decidir_acordes(et, rasgos, compas, {"bajo": True}, [None] * 8)[0] == et              # bass silent
    # H6: a run whose two thirds are equal, or whose third is weak, becomes a fifth; a clear one stays
    dudoso = [0.0] * 12
    for k, v in ((0, 1.0), (7, 0.8), (3, 0.5), (4, 0.5)):
        dudoso[k] = v
    claro = [0.0] * 12
    for k, v in ((9, 1.0), (4, 0.8), (0, 0.7)):           # A C E: A minor
        claro[k] = v
    debil = [0.0] * 12
    for k, v in ((9, 1.0), (4, 0.9), (0, 0.1)):
        debil[k] = v
    r6 = {"pulsos": [{"croma": x, "ajuste": None, "cambio": None} for x in [dudoso] * 4 + [claro] * 2 + [debil] * 2]}
    h6, _ = c.decidir_acordes([C] * 4 + [Am] * 4, r6, compas, {"quinta_dudosa": True})
    assert h6 == [(0, "5")] * 4 + [Am] * 4, h6            # the A minor run: mean of clear and weak is still clear
    # H1: chords change only on a strong beat (majority of the half bar, ties to the strong beat), one-beat chords join
    G = (7, "maj")
    h1, _ = c.decidir_acordes([C, G, G, G, C, C, Am, None], rasgos, compas, {"ritmo_armonico": True})
    assert h1 == [C, C, G, G, C, C, Am, Am], h1
    assert all(h1[k] == h1[k - 1] for k in (1, 3, 5, 7)), h1   # no change off a strong beat
    assert c.decidir_acordes([C, G, C], {"pulsos": rasgos["pulsos"][:3]}, [0, 0, 0], {"ritmo_armonico": True})[0] \
        == [C, C, C]                                       # a 3/4 bar: one half bar, the majority


AFINACIONES = {"E": [0, 0, 0, 0], "Eb": [-1, -1, -1, -1], "Drop D": [-2, 0, 0, 0], "D": [-2, -2, -2, -2],
               "Drop C#": [-3, -1, -1, -1], "C#": [-3, -3, -3, -3], "Drop C": [-4, -2, -2, -2]}


def prueba_formas_se_leen_como_se_quiere():
    """etiqueta_acorde / formas_posibles: in several tunings, every shape auto-cdlc offers for a chord (12 roots; major,
    minor and fifth) reads back, with the guitar bench's own reading, as that chord; and every chord has a shape."""
    sin_forma, mal = [], []
    for nombre, bajo in AFINACIONES.items():
        offsets = c.afinacion_guitarra(bajo)
        abiertas = [e + o for e, o in zip(b.GUITARRA_ESTANDAR, offsets)]
        for raiz in range(12):
            for tipo in ("maj", "min", "5"):
                formas = c.formas_posibles(raiz, tipo, offsets)
                if not formas:
                    sin_forma.append(f"{nombre} {b.NOMBRES_NOTA[raiz]}{tipo}")
                for trastes, dedos, forma, base in formas:
                    alturas = [abiertas[s] + f for s, f in enumerate(trastes) if f >= 0]
                    e = b.etiqueta_acorde(alturas)
                    if e is None or e[0] != raiz or e[1] != tipo:
                        mal.append(f"{nombre} {b.NOMBRES_NOTA[raiz]}{tipo} {forma} {trastes} reads as {e}")
                    assert len(trastes) == 6 and len(dedos) == 6, (trastes, dedos)
    assert not sin_forma, "chords without a shape: " + ", ".join(sin_forma)
    assert not mal, "\n".join(mal[:10])


def prueba_etiqueta_acorde_igual_en_programa_y_banco():
    """The program's etiqueta_acorde and the bench's read 3000 random sets of pitches the same way."""
    rng = random.Random(7)
    for _ in range(3000):
        alturas = rng.sample(range(40, 80), rng.randint(1, 6))
        assert c.etiqueta_acorde(alturas) == b.etiqueta_acorde(alturas), alturas


def niveles_por_frase(ruta):
    """{phrase iteration: [set of note times of level 0, 1, ... up to the phrase's maxDifficulty]} of an arrangement."""
    raiz = ET.parse(ruta).getroot()
    frases = [int(p.get("maxDifficulty")) for p in raiz.find("phrases")]
    its = [(float(p.get("time")), int(p.get("phraseId"))) for p in raiz.find("phraseIterations")]
    niveles = {int(lv.get("difficulty")): lv for lv in raiz.find("levels")}
    out = {}
    for k, (t0, pid) in enumerate(its):
        t1 = its[k + 1][0] if k + 1 < len(its) else 1e9
        out[k] = []
        for d in range(frases[pid] + 1):
            lv = niveles.get(d)
            tiempos = set()
            if lv is not None:
                for n in lv.find("notes") if lv.find("notes") is not None else []:
                    t = float(n.get("time"))
                    tiempos.add((round(t, 3), int(n.get("string"))) if t0 <= t < t1 else None)
                for ch in lv.find("chords") if lv.find("chords") is not None else []:
                    t = float(ch.get("time"))
                    tiempos.add((round(t, 3), -1) if t0 <= t < t1 else None)
            tiempos.discard(None)
            out[k].append(tiempos)
    return out


def prueba_niveles_dd_anidados():
    """niveles_dd: with the levels graded by the beat (notes), by the hand (hand, the default) and by the riff, every
    phrase's levels are nested (each note of a level is in the next one) and its hardest level has every note."""
    for grado in ("notes", "hand", "riff"):
        d = cancion_de_prueba()
        an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
        if (an.get("dd_grado") or "notes") == grado:
            regenerar(d, correcciones={})
        else:
            regenerar(d, dd=grado)
        frases = niveles_por_frase(d / f"{NOMBRE}_bass_RS2.xml")
        total = 0
        for k, nv in frases.items():
            for i in range(len(nv) - 1):
                faltan = {t for t, _ in nv[i]} - {t for t, _ in nv[i + 1]}
                assert not faltan, f"{grado}: phrase {k}, level {i} has notes level {i + 1} hasn't: {sorted(faltan)[:3]}"
            total += len(nv[-1]) if nv else 0
        assert total == len(an["tab"]), f"{grado}: {total} notes in the hardest levels, {len(an['tab'])} in the tab"


def prueba_semilla_demucs():
    """The Demucs seed (A2): on by default, AUTO_CDLC_DEMUCS_SEED overrides it, and con_semilla gives the same random
    numbers every time and puts Python's random state back."""
    viejo = os.environ.pop("AUTO_CDLC_DEMUCS_SEED", None)
    try:
        assert c.semilla_demucs() == c.DEMUCS_SEMILLA is not None
        os.environ["AUTO_CDLC_DEMUCS_SEED"] = "off"
        assert c.semilla_demucs() is None
        os.environ["AUTO_CDLC_DEMUCS_SEED"] = "7"
        assert c.semilla_demucs() == 7
        os.environ.pop("AUTO_CDLC_DEMUCS_SEED")
        random.seed(123)
        antes = random.random()
        random.seed(123)
        with c.con_semilla():
            x = [random.randint(0, 22050) for _ in range(4)]
        with c.con_semilla():
            y = [random.randint(0, 22050) for _ in range(4)]
        assert x == y, (x, y)
        assert random.random() == antes, "con_semilla didn't put the random state back"
    finally:
        if viejo is not None:
            os.environ["AUTO_CDLC_DEMUCS_SEED"] = viejo


def prueba_banco_validacion_solo_totales():
    """Banco 2 (rule 6): a validation result loses everything song by song, and the screen filter leaves out the lines that
    name a validation song."""
    res = {"label": "x", "total": {"score": 70.0, "songs": 47}, "songs": [{"song": "A - B", "score": 1}],
           "variants": [{"variant": "v", "total": {"score": 1}, "songs": [{"song": "A - B"}]}],
           "classic_songs": {"A - B": 0.5}, "gate_songs": ["A - B"]}
    limpio = b.sin_canciones(res)
    assert "A - B" not in json.dumps(limpio), limpio
    assert limpio["total"] == {"score": 70.0, "songs": 47} and limpio["variants"][0]["total"] == {"score": 1}
    salida = io.StringIO()
    f = b.SoloTotales(salida, ["Muse - Hysteria"])
    f.write("TOTAL score 70\n  Muse - Hysteria   71.2\nlast")
    f.write(" line\n")
    assert salida.getvalue() == "TOTAL score 70\nlast line\n" and f.quitadas == 1, salida.getvalue()


def prueba_afinacion_de_la_carpeta():
    """D8: the tuning the interface shows is read from what the song's folder has, without analysing: analisis.json, else
    the bass XML, else diagnostico.json, else None ("?"); the cents go with it; the sort order goes from the highest
    tuning to the lowest with each tuning together."""
    import re
    d = Path(tempfile.mkdtemp(prefix="auto-cdlc-afin-")) / NOMBRE
    shutil.copytree(FIXTURE, d)
    a = c.afinacion_cancion(d)
    assert (a["corta"], a["nombre"], a["fuente"], a["cents"]) == ("E", "E estándar", "analisis", 0), a
    an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
    for cuerdas, cents, esperado in (([25, 32, 37, 42], -32.4, "Drop C# -32¢"), ([23, 28, 33, 38], 0, "BEAD"),
                                     ([26, 31, 36, 43], 0, "D G C G")):
        (d / "analisis.json").write_text(json.dumps({**an, "cuerdas": cuerdas, "cents": cents}), encoding="utf-8")
        assert c.afinacion_cancion(d)["corta"] == esperado, (c.afinacion_cancion(d), esperado)
    # without analisis.json (or without its strings): the XML's <tuning> and <centOffset>
    (d / "analisis.json").write_text(json.dumps({k: v for k, v in an.items() if k != "cuerdas"}), encoding="utf-8")
    xml = d / f"{NOMBRE}_bass_RS2.xml"
    texto = xml.read_text(encoding="utf-8")
    texto = re.sub(r"<tuning [^>]*/>", '<tuning string0="-1" string1="-1" string2="-1" string3="-1" string4="0" '
                   'string5="0" />', texto)
    xml.write_text(re.sub(r"<centOffset>-?\d+</centOffset>", "<centOffset>45</centOffset>", texto), encoding="utf-8")
    a = c.afinacion_cancion(d)
    assert (a["corta"], a["nombre"], a["fuente"]) == ("Eb +45¢", "Eb estándar", "xml"), a
    # without the XML: diagnostico.json (an old song); its analisis.json, if given already read, is used as it is
    (d / "analisis.json").unlink()
    for x in d.glob("*_bass*_RS2.xml"):
        x.unlink()
    diag = json.loads((d / "diagnostico.json").read_text(encoding="utf-8"))
    diag["afinacion"]["elegida"] = "Drop D"
    (d / "diagnostico.json").write_text(json.dumps(diag), encoding="utf-8")
    a = c.afinacion_cancion(d)
    assert (a["corta"], a["fuente"]) == ("Drop D", "diagnostico"), a
    assert c.afinacion_cancion(d, analisis={}, diag={}) is None
    (d / "diagnostico.json").unlink()
    assert c.afinacion_cancion(d) is None
    assert c.afinacion_cancion(d.parent / "does not exist") is None
    # order: highest first, the cents between their neighbours, each tuning together
    afins = []
    for nombre, cuerdas, _ in c.AFINACIONES:
        for cents in (0, 45):
            (d / "analisis.json").write_text(json.dumps({"cuerdas": cuerdas, "cents": cents}), encoding="utf-8")
            afins.append(c.afinacion_cancion(d))
    orden = [x["corta"] for x in sorted(afins, key=lambda x: x["orden"])]
    assert orden[:6] == ["E +45¢", "E", "Drop D +45¢", "Drop D", "Eb +45¢", "Eb"], orden
    assert orden[-2:] == ["BEAD +45¢", "BEAD"], orden
    c.IDIOMA = "es"
    txt, n = c.texto_afinaciones([afins[0], afins[0], afins[2], None])
    c.IDIOMA = "en"
    assert (txt, n) == ("2 afinaciones distintas: E 2, Eb 1", 2), (txt, n)
    # tunings within 10 cents of their group's highest count as one (no retuning between them)
    e = []
    for cents in (-30, -30, -31, -33, -38, -43, 0, 8):
        (d / "analisis.json").write_text(json.dumps({"cuerdas": [28, 33, 38, 43], "cents": cents}), encoding="utf-8")
        e.append(c.afinacion_cancion(d))
    c.IDIOMA = "es"
    grupos = [g["corta"] for g in c.agrupar_afinaciones(e + [None])[:-1]]
    txt, n = c.texto_afinaciones(e + [None])
    c.IDIOMA = "en"
    assert grupos == ["E -30 a -38¢"] * 5 + ["E -43¢", "E +8 a 0¢", "E +8 a 0¢"], grupos
    assert (txt, n) == ("3 afinaciones distintas: E +8 a 0¢ 2, E -30 a -38¢ 5, E -43¢ 1", 3), (txt, n)
    shutil.rmtree(d.parent, ignore_errors=True)


def prueba_cents_del_disco():
    """album_cents: the songs of an album that measure within 10 cents of its median take one Tuning Pitch (the median
    if it reaches the threshold, 440 if not), written in analisis.json, the XML, the project and diagnostico.json;
    a song that measures unlike the album keeps its own; an album below the threshold stays at 440."""
    import re
    base = Path(tempfile.mkdtemp(prefix="auto-cdlc-disco-")) / "output"
    base.mkdir()
    molde = cancion_de_prueba()
    canciones = {"Sexy Zebras - A": ("Bravo", -38, -38.2), "Sexy Zebras - B": ("Bravo", -29, 0),
                 "Sexy Zebras - C": ("Bravo", -31, -31), "Sexy Zebras - D": ("Bravo", -27, 0),
                 "Sexy Zebras - E": ("Bravo", -30, -30.2), "Sexy Zebras - F": ("Bravo", -60, -60),
                 "Sexy Zebras - G": ("Otro", -20, 0), "Sexy Zebras - H": ("Otro", -25, 0)}
    for carpeta, (album, medido, escrito) in canciones.items():
        d = base / carpeta
        shutil.copytree(molde, d)
        an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
        an["meta"].update({"artista": "Sexy Zebras", "album": album})
        an["cents"] = escrito
        (d / "analisis.json").write_text(json.dumps(an), encoding="utf-8")
        diag = json.loads((d / "diagnostico.json").read_text(encoding="utf-8"))
        diag.setdefault("transcripcion", {})["cents"] = medido
        diag.setdefault("resultado", {})["cents_aplicados"] = escrito
        (d / "diagnostico.json").write_text(json.dumps(diag), encoding="utf-8")
    assert c.cents_del_disco(base / "Sexy Zebras - B") == {"objetivo": -30.0, "mediana": -30.0, "canciones": 5}
    assert c.cents_del_disco(base / "Sexy Zebras - F") is None          # 30 cents from the album: keeps its own
    assert c.cents_del_disco(base / "Sexy Zebras - G")["objetivo"] == 0.0
    with contextlib.redirect_stdout(io.StringIO()):
        hechos = c.igualar_cents_discos(base, None, compilar=False)
    assert sorted(d.name for d, _, _ in hechos) == ["Sexy Zebras - A", "Sexy Zebras - B", "Sexy Zebras - C",
                                                    "Sexy Zebras - D"], hechos
    tp = round(440 * 2 ** (-30 / 1200), 2)
    for carpeta, (_, _, escrito) in canciones.items():
        d = base / carpeta
        quiere = -30.0 if carpeta[-1] in "ABCD" else escrito       # E (-30.2) is close enough: left alone
        an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
        assert an["cents"] == quiere, (carpeta, an["cents"])
        if carpeta[-1] in "ABCD":         # rewritten (the others' fixture XML was never written with their cents)
            xml = (d / f"{NOMBRE}_bass_RS2.xml").read_text(encoding="utf-8")
            assert re.search(r"<centOffset>(-?\d+)</centOffset>", xml).group(1) == "-30", carpeta
        diag = json.loads((d / "diagnostico.json").read_text(encoding="utf-8"))
        assert diag["resultado"]["cents_aplicados"] == quiere, carpeta
        assert c.afinacion_cancion(d)["cents"] == round(quiere)
        if carpeta[-1] in "ABCD":
            proy = json.loads((d / f"{NOMBRE}.rs2dlc").read_text(encoding="utf-8"))
            tps = [a["Fields"][0].get("TuningPitch") for a in proy["Arrangements"] if a["Case"] == "Instrumental"]
            assert tps and all(t == tp for t in tps), (carpeta, tps)
    # a second pass changes nothing; a retouch of a song that lost the album's value gets it back (album_cents on)
    with contextlib.redirect_stdout(io.StringIO()):
        assert c.igualar_cents_discos(base, None, compilar=False) == []
    d = base / "Sexy Zebras - B"
    an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
    an["cents"] = 0
    (d / "analisis.json").write_text(json.dumps(an), encoding="utf-8")
    guardado, c.CENTS_DISCO = c.CENTS_DISCO, False
    try:
        regenerar(d, correcciones={})
        assert json.loads((d / "analisis.json").read_text(encoding="utf-8"))["cents"] == 0      # off: untouched
        c.CENTS_DISCO = True
        hechos = regenerar(d)
        assert json.loads((d / "analisis.json").read_text(encoding="utf-8"))["cents"] == -30.0, hechos
    finally:
        c.CENTS_DISCO = guardado
    shutil.rmtree(base.parent, ignore_errors=True)
    shutil.rmtree(molde.parent, ignore_errors=True)


def prueba_valoracion_en_los_envios():
    """C2: the 1-5 rating of each arrangement is saved in the song's folder (the guitar only if the song has one; nothing
    rated removes it), travels in the song's upload with the guitar tab, goes as its own "valoracion" upload when given
    later, and is queued in pending_uploads when the server can't be reached. A local server stands in for the Worker."""
    import gzip, http.server, threading
    d = cancion_de_prueba()
    recibidos = []

    class Servidor(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            recibidos.append(json.loads(gzip.decompress(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(200); self.end_headers(); self.wfile.write(b"{}")

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), Servidor)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    guardado = (c.ENVIOS_URL, c.ENVIAR, c.PENDIENTES, c._ENVIO_FALLIDO[0])
    try:
        c.ENVIOS_URL, c.ENVIAR, c._ENVIO_FALLIDO[0] = f"http://127.0.0.1:{srv.server_port}", True, False
        c.PENDIENTES = d.parent / "pending_uploads"
        assert c.leer_valoracion(d) is None and c.texto_valoracion(None)
        v = c.guardar_valoracion(d, "4", 3, "  sin   guitarra\n ")          # no guitar yet: its score is dropped
        assert (v["bajo"], v["guitarra"], v["comentario"], v["guitarra_modo"]) == (4, None, "sin guitarra", None), v
        assert c.guardar_valoracion(d, None, None, "") is None and not (d / c.VALORACION).exists()
        assert c.guardar_valoracion(d, 9, None, "") is None                  # out of range counts as not rated
        regenerar(d, guitarra="test")
        v = c.guardar_valoracion(d, 2, 5, "x" * 500)
        assert (v["bajo"], v["guitarra"], len(v["comentario"]), v["guitarra_modo"]) == (2, 5, c.VALORACION_COMENTARIO_MAX, "test")
        assert c.leer_cancion(d)["valoracion"]["guitarra"] == 5
        with contextlib.redirect_stdout(io.StringIO()):
            c.enviar_cancion(Path("prueba.mp3"), "ok", "resumen", d)
        e = recibidos[-1]
        assert e["valoracion"]["bajo"] == 2 and e["valoracion"]["guitarra"] == 5, e.get("valoracion")
        assert any(n.endswith(c.SUFIJO_GUITARRA) for n in e["cancion"]["xml"]), list(e["cancion"]["xml"])
        assert any(n.endswith("_bass_RS2.xml") for n in e["cancion"]["xml"])
        assert c.leer_valoracion(d)["envio"] == "enviada"
        c.guardar_valoracion(d, 3, 1, "luego")                              # rated again later: its own upload
        assert c.leer_valoracion(d)["envio"] is None
        assert c.enviar_valoracion(d) == "enviada"
        e = recibidos[-1]
        assert e["tipo"] == "valoracion" and e["valoracion"]["comentario"] == "luego" and "diagnostico" in e["cancion"]
        assert any(n.endswith(c.SUFIJO_GUITARRA) for n in e["cancion"]["xml"])
        c.ENVIOS_URL = "http://127.0.0.1:1"                                  # no server: queued for the next batch
        assert c.enviar_valoracion(d) == "pendiente" and len(list(c.PENDIENTES.glob("*.json.gz"))) == 1
        assert c.leer_valoracion(d)["envio"] == "pendiente" and c.texto_valoracion(c.leer_valoracion(d), con_envio=True)
    finally:
        c.ENVIOS_URL, c.ENVIAR, c.PENDIENTES, c._ENVIO_FALLIDO[0] = guardado
        srv.shutdown()
        shutil.rmtree(d.parent, ignore_errors=True)


def prueba_marca_de_fiabilidad():
    """C3: the reliability tag goes at the end of the game's title ("[?]" medium, "[??]" low, nothing high) with the
    plain title as its SortValue, so neither the alphabetical order, the DLC key nor the .psarc name change; the bass
    XML stays the same; a regeneration keeps the song's choice and follows its level; the no-bass version never
    has it; taking it away leaves the project as it was."""
    assert c.titulo_en_juego("Cerca del mar", "media") == "Cerca del mar [?]"
    assert c.titulo_en_juego("Cerca del mar [?]", "baja") == "Cerca del mar [??]"
    assert c.titulo_en_juego("Cerca del mar [??]", "alta") == "Cerca del mar"
    assert c.titulo_en_juego("Cerca del mar [?]", "media", marca=False) == "Cerca del mar"
    assert c.quitar_marca_fiabilidad("What? [??]") == "What?"
    d = cancion_de_prueba()
    proyecto = d / f"{NOMBRE}.rs2dlc"
    regenerar(d, correcciones={})                       # the project as a regeneration writes it, without the tag
    antes = json.loads(proyecto.read_text(encoding="utf-8"))
    xml_antes = lineas_xml(d / f"{NOMBRE}_bass_RS2.xml")
    titulo = antes["Title"]["Value"]
    def poner_nivel(nivel):
        diag = json.loads((d / "diagnostico.json").read_text(encoding="utf-8"))
        diag["fiabilidad"] = {"nivel": nivel, "motivos": ["x"] * ("alta", "media", "baja").index(nivel)}
        (d / "diagnostico.json").write_text(json.dumps(diag), encoding="utf-8")
    poner_nivel("media")
    assert c.leer_cancion(d)["marca"] is False and c.leer_cancion(d)["fiabilidad"] == "media"
    hechos = regenerar(d, marca=True)
    pr = json.loads(proyecto.read_text(encoding="utf-8"))
    assert pr["Title"] == {"Value": titulo + " [?]", "SortValue": antes["Title"]["SortValue"]}, (pr["Title"], hechos)
    assert pr["DLCKey"] == antes["DLCKey"]
    assert lineas_xml(d / f"{NOMBRE}_bass_RS2.xml") == xml_antes
    assert json.loads((d / "analisis.json").read_text(encoding="utf-8"))["marca_fiabilidad"] is True
    assert c.leer_cancion(d)["marca"] is True
    # kept by a regeneration that doesn't ask for it, and it follows the level
    poner_nivel("baja")
    regenerar(d, dd="notes")
    assert json.loads(proyecto.read_text(encoding="utf-8"))["Title"]["Value"] == titulo + " [??]"
    poner_nivel("alta")
    regenerar(d)
    assert json.loads(proyecto.read_text(encoding="utf-8"))["Title"]["Value"] == titulo
    poner_nivel("media")
    regenerar(d)
    # the no-bass version: its own title and key from the plain title
    shutil.copy(d / f"{NOMBRE}.ogg", d / f"{NOMBRE}{c.SUFIJO_SIN_BAJO}.ogg")
    sb = json.loads(c.escribir_proyecto_sin_bajo(proyecto).read_text(encoding="utf-8"))
    assert "[?" not in sb["Title"]["Value"] and sb["Title"]["Value"].startswith(titulo + " ("), sb["Title"]
    (d / f"{NOMBRE}{c.SUFIJO_SIN_BAJO}.ogg").unlink()
    (d / f"{NOMBRE}{c.SUFIJO_SIN_BAJO}.rs2dlc").unlink()
    # an old song (no marca_fiabilidad in analisis.json): its title says it
    an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
    del an["marca_fiabilidad"]
    (d / "analisis.json").write_text(json.dumps(an), encoding="utf-8")
    assert c.leer_cancion(d)["marca"] is True
    # taken away: the project is the same as before
    regenerar(d, marca=False)
    assert json.loads(proyecto.read_text(encoding="utf-8")) == antes
    assert c.leer_cancion(d)["marca"] is False


def prueba_afinacion_con_nombre_en_el_juego():
    """Rocksmith names a bass tuning by matching its 6 offsets against its list: strings 5 and 6 go like the 4th in the
    bass XML and in the project (D standard is -2 on all six, not -2 -2 -2 -2 0 0, which showed no name)."""
    import re
    d = cancion_de_prueba()
    an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
    for cuerdas, esperado in (([26, 31, 36, 41], [-2] * 6), ([26, 33, 38, 43], [-2, 0, 0, 0, 0, 0]),
                              ([25, 30, 35, 40], [-3] * 6), ([23, 28, 33, 38], [-5] * 6)):
        (d / "analisis.json").write_text(json.dumps({**an, "cuerdas": cuerdas}), encoding="utf-8")
        regenerar(d, correcciones={})
        m = re.search(r"<tuning ([^>]*)/>", (d / f"{NOMBRE}_bass_RS2.xml").read_text(encoding="utf-8"))
        xml = [int(v) for _, v in sorted(re.findall(r'string(\d)="(-?\d+)"', m.group(1)))]
        assert xml == esperado, (cuerdas, xml)
        proyecto = json.loads(next(d.glob("*.rs2dlc")).read_text(encoding="utf-8-sig"))
        bajo = [a["Fields"][0] for a in proyecto["Arrangements"] if a["Fields"][0].get("RouteMask") == 4]
        assert bajo and all(b["Tuning"] == esperado for b in bajo), (cuerdas, [b["Tuning"] for b in bajo])
    # a song written before (D standard as -2 -2 -2 -2 0 0) gets it fixed by a regeneration that changes nothing else
    xml = d / f"{NOMBRE}_bass_RS2.xml"
    xml.write_text(re.sub(r"<tuning [^>]*/>", '<tuning string0="-2" string1="-2" string2="-2" string3="-2" string4="0" '
                          'string5="0" />', xml.read_text(encoding="utf-8")), encoding="utf-8")
    ruta = next(d.glob("*.rs2dlc"))
    proyecto = json.loads(ruta.read_text(encoding="utf-8-sig"))
    for a in proyecto["Arrangements"]:
        if a["Fields"][0].get("RouteMask") == 4:
            a["Fields"][0]["Tuning"] = [-2, -2, -2, -2, 0, 0]
    ruta.write_text(json.dumps(proyecto, indent=2), encoding="utf-8")
    hechos = regenerar(d)
    assert any("nombre en el juego" in h or "name in the game" in h for h in hechos), hechos
    assert 'string4="-2" string5="-2"' in xml.read_text(encoding="utf-8")
    proyecto = json.loads(ruta.read_text(encoding="utf-8-sig"))
    assert all(a["Fields"][0]["Tuning"] == [-2] * 6 for a in proyecto["Arrangements"]
               if a["Fields"][0].get("RouteMask") == 4), proyecto["Arrangements"]
    assert not any("nombre en el juego" in h or "name in the game" in h for h in regenerar(d))   # only once


def prueba_regenerar_todas():
    """--regenerate all regenerates every song folder in the output folder (one with an old D standard tuning gets its
    name in the game), skips folders that aren't songs, and ends with a summary line."""
    import re
    d = cancion_de_prueba()
    salida = d.parent
    (salida / "no es una cancion").mkdir()
    xml = d / f"{NOMBRE}_bass_RS2.xml"
    xml.write_text(re.sub(r"<tuning [^>]*/>", '<tuning string0="-2" string1="-2" string2="-2" string3="-2" string4="0" '
                          'string5="0" />', xml.read_text(encoding="utf-8")), encoding="utf-8")
    assert c.canciones_de_salida(salida) == [str(d)], c.canciones_de_salida(salida)
    r = subprocess.run([sys.executable, str(RAIZ / "auto_cdlc.py"), "--regenerate", "all", "--output", str(salida),
                        "--no-psarc"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600,
                       env={**os.environ, "PYTHONUTF8": "1"})
    texto = r.stdout + r.stderr
    assert r.returncode == 0, texto[-1500:]
    assert 'string4="-2" string5="-2"' in xml.read_text(encoding="utf-8"), texto[-1500:]
    assert re.search(r"(Regenerar todas las canciones|Regenerating every song) .*: 1\b", texto), texto[-1500:]
    # --bass-notes with_guitar leaves alone the songs without the MuScriptor guitar, also those from before 0.5.1
    # (no analisis.json), which are not errors; asking for MuScriptor's bass on one of these still is
    vieja = salida / "Old - Song"
    shutil.copytree(d, vieja)
    (vieja / "analisis.json").unlink()
    antes = {f: f.read_bytes() for f in salida.rglob("*") if f.is_file()}
    for valor, rc, cuenta in (("with_guitar", 0, r"0 (bien|fine), 0 .*: 2 \(1 "), ("muscriptor", 1, r"0 (bien|fine), 2 ")):
        r = subprocess.run([sys.executable, str(RAIZ / "auto_cdlc.py"), "--regenerate", "all", "--output", str(salida),
                            "--no-psarc", "--bass-notes", valor], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=600, env={**os.environ, "PYTHONUTF8": "1", "PATH": "",
                                                               "HOME": str(salida), "USERPROFILE": str(salida)})
        texto = r.stdout + r.stderr
        assert r.returncode == rc and re.search(cuenta, texto), (valor, texto[-1500:])
        assert {f: f.read_bytes() for f in salida.rglob("*") if f.is_file()} == antes, valor


def prueba_mezcla_muscriptor_madmom():
    """G4 stage 2b (bench): the MuScriptor + madmom hybrids as written above HIB_DECIDEN in banco.py, on cases made by
    hand: H-a fills a silent beat with madmom's chord, H-b gives a chord madmom's root (a fifth keeps its shape, a major
    chord becomes madmom's), a single note stays and is never filled, and with both rules off nothing changes; also the
    diagnostic's classes."""
    C, G, Am, E5, D = (0, "maj", 0), (7, "maj", 7), (9, "min", 9), (4, "5", 4), (2, "maj", 2)
    for r in range(12):                                   # the fill's shapes read as the chord asked for
        for q in ("maj", "min", "5"):
            assert b.etiqueta_acorde(b.alturas_acorde((r, q, r)))[:2] == (r, q), (r, q)
    rejilla = [0.0, 2.5, 5.0, 7.5, 10.0, 12.5]
    madmom = [C, C, G, G, Am]
    musc = {"eventos": [(0.0, b.alturas_acorde(C), 0.1, True), (5.0, [40, 47], 0.1, True),
                        (7.5, b.alturas_acorde(D), 0.1, True), (10.0, [57], 0.1, False)],
            "formas": [], "beats": [], "compases": [], "cents": 0.0, "capo": 0, "afinacion": [0] * 6}
    assert b.etiquetas_por_pulso(musc, rejilla) == [C, None, E5, D, "mono"]
    sin, n = b.hibrida(musc, rejilla, madmom)
    assert sin["eventos"] == musc["eventos"] and n == {"changed_root": 0, "filled": 0}
    ha, n = b.hibrida(musc, rejilla, madmom, rellenar=True)
    assert n == {"changed_root": 0, "filled": 1}, n
    assert [e[:2] if b._es_acorde(e) else e for e in b.etiquetas_por_pulso(ha, rejilla)] == [(0, "maj"), (0, "maj"),
                                                                                            (4, "5"), (2, "maj"), "mono"]
    hb, n = b.hibrida(musc, rejilla, madmom, fundamental=True)
    assert n == {"changed_root": 2, "filled": 0}, n
    assert [e[:2] if b._es_acorde(e) else e for e in b.etiquetas_por_pulso(hb, rejilla)] == [(0, "maj"), None,
                                                                                            (7, "5"), (7, "maj"), "mono"]
    assert hb["eventos"][1][1] == [43, 50]               # the fifth moved up a minor third, same shape
    ab, n = b.hibrida(musc, rejilla, madmom, rellenar=True, fundamental=True)
    assert n == {"changed_root": 2, "filled": 1}, n
    assert [e[:2] if b._es_acorde(e) else e for e in b.etiquetas_por_pulso(ab, rejilla)] == [(0, "maj"), (0, "maj"),
                                                                                            (7, "5"), (7, "maj"), "mono"]
    # an 'other' chord moves with its shape; madmom with no chord leaves the event alone
    assert b.con_fundamental([40, 45, 47], b.etiqueta_acorde([40, 45, 47]), G)[0] == 43
    assert b.hibrida(musc, rejilla, [None] * 5, fundamental=True)[1]["changed_root"] == 0
    # the diagnostic: official C on every beat (and nothing on the last), MuScriptor and madmom as below
    ref = [C, C, C, C, C, None]
    mus = [C, None, "mono", (0, "min", 0), D, None]
    mad = [C, C, C, C, C, C]
    d = b.diagnostico_hibrido([(ref, mus, mad)])
    assert d["chord_beats"] == 5 and {k: v["beats"] for k, v in d["classes"].items()} == \
        {"compat": 1, "root": 1, "majmin": 1, "mono": 1, "none": 1}
    assert d["ceilings_points"]["madmom on every non-compatible beat"] == 80.0 and d["musc_compat"] == 0.2
    assert d["fill_adds_on_no_official_chord"] == {"none": 1, "mono": 0}


def prueba_etapa_2c_muscriptor():
    """G4 stage 2c (bench): I1, I2, I3 and H-c as written above PUERTA_G4_2C in banco.py, on cases made by hand: where an
    official beat's chord comes from (arpeggio shape, other shape, event) and which of MuScriptor's single notes are chord
    tones; half bars; I3 turns a triad or a fifth played as 3+ single notes into a hand shape and leaves the rest; H-c puts
    madmom's chord on the chosen beats and lets MuScriptor's chord ring on after them; the I2 labels, AUC, threshold and
    chosen beats."""
    C, G, Am, E = (0, "maj", 0), (7, "maj", 7), (9, "min", 9), (4, "maj", 4)
    nada = {"formas": [], "beats": [], "compases": [], "cents": 0.0, "capo": 0, "afinacion": [0] * 6}
    beats = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    oficial = {**nada, "beats": beats, "compases": [0.0, 4.0],
               "formas": [(0.0, 2.0, b.alturas_acorde(C), False), (2.0, 3.0, b.alturas_acorde(Am), True)],
               "eventos": [(0.0, b.alturas_acorde(C), 0.0, True), (3.0, b.alturas_acorde(G), 0.9, True),
                           (4.0, [57], 0.9, False), (5.0, [60], 0.9, False)]}
    org = b.origen_por_pulso(oficial, beats)
    assert [e for e, _, _ in org] == b.etiquetas_por_pulso(oficial, beats)
    assert [o for _, _, o in org] == ["shape", "shape", "arp", "event", "event", "event"], org
    assert org[0][1] == {0, 4, 7} and org[4][1] == {9}
    musc = {**nada, "eventos": [(0.0, [64], 0.9, False), (1.0, [65], 0.9, False), (2.0, [57], 0.9, False),
                                (3.0, [59], 0.9, False), (4.0, [45], 0.9, False), (5.0, [62], 0.9, False)]}
    d = b.diagnostico_i1(oficial, musc)
    assert d == {"chord": {"arp": [1, 1, 1], "shape": [2, 2, 1], "event": [1, 1, 1]}, "mono": [2, 2, 1]}, d
    s = b.suma_i1([d, d])
    assert s["notes"] == 8 and s["chord_tones"] == 6 and s["share"] == 0.75 and not s["builds_I3"]
    assert b.suma_i1([{"chord": {"arp": [1, 5, 4], "shape": [0, 0, 0], "event": [0, 0, 0]}, "mono": [0, 0, 0]}])[
        "builds_I3"]                                       # 80 % is enough
    # half bars: a 4/4 bar has two, a 3/4 bar one
    assert b.medios_compases([0, 1, 2, 3, 4, 5, 6, 7], [0, 4]) == [(0, 2), (2, 4), (4, 7)]
    assert b.medios_compases([0, 1, 2, 3, 4, 5, 6], [0, 3]) == [(0, 3), (3, 6)]
    assert b.clases_triada({0, 4, 7}) == (0, "maj") and b.clases_triada({9, 4}) == (9, "5")
    assert b.clases_triada({0, 4, 7, 9}) is None and b.clases_triada({0, 2}) is None
    # I3: C E G in the first half bar -> a C shape; two notes, a fourth pitch class or a chord in it -> nothing
    medios = [(0.0, 2.0), (2.0, 4.0), (4.0, 6.0), (6.0, 8.0), (8.0, 10.0)]
    arp = {**nada, "eventos": [(0.2, [48], 0.3, False), (0.6, [52], 0.3, False), (1.0, [55], 0.3, False),
                               (2.0, [48], 0.3, False), (2.5, [52], 0.3, False),
                               (4.0, [48], 0.3, False), (4.5, [52], 0.3, False), (5.0, [55], 0.3, False),
                               (5.5, [57], 0.3, False),
                               (6.0, b.alturas_acorde(G), 0.3, True), (6.5, [55], 0.3, False), (7.0, [59], 0.3, False),
                               (7.5, [62], 0.3, False),
                               (8.0, [45], 0.3, False), (8.5, [52], 0.3, False), (9.0, [57], 0.3, False)]}
    i3, n = b.arpegio_a_forma(arp, medios)
    assert n == 2 and i3["eventos"] == arp["eventos"], n
    assert [(f[0], f[1], f[2], f[3]) for f in i3["formas"]] == [(0.2, 2.0, [48, 52, 55], True),
                                                              (8.0, 10.0, [45, 52, 57], True)]
    assert [x[:2] if b._es_acorde(x) else x for x in b.etiquetas_por_pulso(i3, [0.0, 1.0, 2.0, 8.0, 9.0])] == \
        [(0, "maj"), (0, "maj"), "mono", (9, "5")]
    # H-c: a C ringing three beats, madmom's G on the middle one -> C, G, C (struck again); a beat with a single note and
    # one inside a hand shape take madmom's chord too, and the shape is cut around it
    rej = [0.0, 1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    mad = [C, G, C, E, Am, Am]
    est = {**nada, "eventos": [(0.0, b.alturas_acorde(C), 2.9, True), (3.0, [52], 0.9, False)],
           "formas": [(4.0, 6.0, b.alturas_acorde(Am), True)]}
    sel, n = b.selector_pulsos(est, rej, [1, 3, 4], mad)
    assert n == 3
    assert [x[:2] if b._es_acorde(x) else x for x in b.etiquetas_por_pulso(sel, rej)] == \
        [(0, "maj"), (7, "maj"), (0, "maj"), (4, "maj"), (9, "min"), (9, "min")]
    assert [f[:2] for f in sel["formas"]] == [(5.0, 6.0)]
    assert b.selector_pulsos(est, rej, [], mad) == (est, 0)
    # I2: groups and labels, then a measure that separates perfectly and its threshold
    mus = [C, "mono", None, C, Am, None]
    madmom = [G, C, C, C, Am, None]
    ref = [C, None, C, C, Am, None]
    assert b.grupos_desacuerdo(mus, madmom) == [(0, "root"), (1, "silent"), (2, "silent")]
    m = [{"notes_beat": k, "_instrument": "Electric Guitar"} for k in range(6)]
    assert [(i, g, y) for i, g, y, _ in b.filas_i2(rej, ref, mus, madmom, m)] == [(0, "root", 1), (1, "silent", 1),
                                                                                  (2, "silent", 0)]
    filas = [(k, "silent", 1, {"notes_beat": 3, "madmom_change": 0, "_instrument": "A"}) for k in range(60)] + \
            [(k, "silent", 0, {"notes_beat": 0, "madmom_change": 0, "_instrument": "A"}) for k in range(60, 120)] + \
            [(k, "root", 1, {"notes_beat": 1, "madmom_change": 0, "_instrument": "A"}) for k in range(120, 130)]
    d2 = b.diagnostico_i2(filas)
    assert d2["groups"]["silent"]["measures"]["notes_beat"]["auc"] == 1.0
    assert d2["groups"]["root"]["measures"]["notes_beat"]["auc"] is None          # fewer than 50 of each
    assert d2["groups"]["silent"]["measures"]["madmom_change"]["auc"] == 0.5
    ch = d2["chosen"]
    assert ch["measure"] == "notes_beat" and ch["group"] == "silent" and ch["direction"] == "below", ch
    u = b.umbral_youden(filas, ch)
    assert u == {"threshold": 1.5, "youden_j": 1.0}, u
    hc = {**ch, **u}
    assert b.elegidos_hc([(5, "silent", {"notes_beat": 0}), (6, "silent", {"notes_beat": 2}),
                          (7, "root", {"notes_beat": 0}), (8, "silent", {})], hc) == [5]


def prueba_f1_muscriptor():
    """F1 (bench): J5 and J6 as written above F1_AUC in banco.py. Functions on cases made by hand (sixteenths of the grid,
    MuScriptor's bass one note at a time, agreement, notes of unreliable pitch, Lead/Rhythm labels and the leave-one-out
    share), then 'muscriptor --stage f1' end to end on a bench made here: three copies of the fixture song whose official
    bass has every other note a tone higher, a MuScriptor cache whose bass is the official one (it must separate our right
    notes from our wrong ones: AUC 1) and whose two guitar instruments play the official Lead and Rhythm (AUC 1)."""
    import argparse
    import numpy as np
    assert b.a_semicorchea(0.13, [0.0, 0.5, 1.0]) == 0.125 and b.a_semicorchea(0.6, [0.0, 0.5, 1.0]) == 0.625
    assert b.a_semicorchea(2.0, [0.0, 0.5, 1.0]) == 2.0                   # outside the grid it stays
    bajo = b.bajo_muscriptor([(1.0, 1.4, 40, "Electric Bass"), (1.01, 1.4, 52, "Electric Bass"),
                              (1.0, 1.4, 64, "Clean Electric Guitar")])
    assert len(bajo) == 2
    assert [n["midi"] for n in b.notas_bajo_j5(bajo, [0.0, 1.0, 2.0], (0.0, 3.0), una=True)] == [40]
    assert len(b.notas_bajo_j5(bajo, [0.0, 1.0, 2.0], (1.5, 3.0))) == 0   # out of the official stretch
    nuestras = [{"t": 1.0, "midi": 40, "techniques": []}, {"t": 2.0, "midi": 45, "techniques": []}]
    musc = [{"t": 1.03, "midi": 40, "techniques": []}, {"t": 2.0, "midi": 57, "techniques": []}]
    assert b.acuerdo_j5(nuestras, musc, 0.0) == [1, 0] and b.acuerdo_j5(nuestras, musc, 0.0, octava=True) == [1, 1]
    assert b.acuerdo_j5(nuestras, musc, -60.0) == [0, 0]                 # 60 cents flat: 39.4 against 40
    assert b.poco_fiables(nuestras, [1.02, 3.0]) == {0}
    filas = [(1, 1, 1, 1, 0)] * 60 + [(0, 0, 0, 0, 1)] * 60 + [(1, 0, 1, 1, 1)] * 10
    d = b.diagnostico_j5(filas)
    assert d["all"]["auc"] == round(b.auc_de([1] * 60 + [0] * 10, [0] * 60), 4) and d["all"]["separates"]
    assert d["unreliable"]["auc"] is None and d["separates"]               # 10 right ones only: not read
    d = b.diagnostico_j5([(1, 0, 0, 0, 0)] * 60 + [(0, 0, 0, 0, 0)] * 60)
    assert d["all"]["auc"] == 0.5 and not d["separates"]
    lead, rhythm = [(1.0, 64), (2.0, 67)], [(1.0, 40), (3.0, 45)]
    assert b.etiquetas_j6([(1.01, 1.2, 64, "A"), (1.0, 1.2, 40, "B"), (2.0, 2.2, 60, "A")], lead,
                          [(1.0, 40), (1.0, 64)]) == ["both", "rhythm", "none"]
    assert b.etiquetas_j6([(2.03, 2.2, 67, "A"), (3.0, 3.2, 45, "B")], lead, rhythm) == ["lead", "rhythm"]
    canc = [("x", [("A", "lead")] * 3 + [("B", "rhythm")]), ("y", [("A", "lead"), ("C", "lead")])]
    assert b.cuentas_instrumento(canc, fuera="y") == {"A": [3, 0], "B": [0, 1]}
    d6 = b.diagnostico_j6(canc)
    assert d6["lead"] == 4 and d6["rhythm"] == 0 and d6["no_value"] == 2 and d6["auc"] is None

    # end to end
    datos = Path(tempfile.mkdtemp(prefix="auto-cdlc-f1-"))
    guardado = b.DATOS
    try:
        b.DATOS = datos
        p, x, diag = b.carpeta_cancion(FIXTURE)
        pad = b.silencio_inicial(FIXTURE, diag)
        nuestras, compases, beats = b.leer_xml(x, pad)
        oficial = [dict(n, midi=n["midi"] + (2 if k % 2 else 0)) for k, n in enumerate(nuestras)]

        def guitarra_xml(ruta, cuerda, n):
            notas = "".join(f'<note time="{1.0 + 0.5 * k:.3f}" string="{cuerda}" fret="{k % 5}" sustain="0"/>'
                            for k in range(n))
            ruta.write_text('<?xml version="1.0" encoding="utf-8"?><song><tuning string0="0" string1="0" string2="0" '
                            'string3="0" string4="0" string5="0"/><ebeats><ebeat time="0.000" measure="1"/></ebeats>'
                            '<phrases><phrase maxDifficulty="0" name="a"/></phrases><phraseIterations>'
                            '<phraseIteration time="0.000" phraseId="0"/></phraseIterations><levels><level '
                            f'difficulty="0"><notes>{notas}</notes></level></levels></song>', encoding="utf-8")
        for k in range(3):
            nombre = f"Band - Song {k}"
            carpeta = datos / "outputs" / "run1" / nombre
            shutil.copytree(FIXTURE, carpeta)
            (datos / "references").mkdir(parents=True, exist_ok=True)
            (datos / "references" / f"{nombre}.json").write_text(json.dumps(
                {"song": nombre, "folder": nombre, "dlc_key": f"key{k}", "cents": 0.0, "notes": oficial,
                 "bars": compases, "tuning": [0, 0, 0, 0]}), encoding="utf-8")
            ext = datos / "extracted" / f"key{k}"
            ext.mkdir(parents=True)
            guitarra_xml(ext / "lead_RS2.xml", 5, 40)
            guitarra_xml(ext / "rhythm_RS2.xml", 0, 40)
            ev, i = [], 0
            notas_m = [(n["t"] + 0.01, n["midi"], "Electric Bass") for n in oficial] + \
                      [(1.0 + 0.5 * j, 64 + j % 5, "Distortion Guitar") for j in range(40)] + \
                      [(1.0 + 0.5 * j, 40 + j % 5, "Clean Electric Guitar") for j in range(40)]
            for t, pitch, inst in notas_m:
                ev.append({"type": "start", "index": i, "start_time": t, "pitch": pitch, "instrument": inst})
                ev.append({"type": "end", "start_event_index": i, "end_time": t + 0.2})
                i += 2
            cache = datos / "guitar" / "muscriptor-small" / b.nombre_archivo(nombre) / "mix.json"
            cache.parent.mkdir(parents=True)
            cache.write_text(json.dumps(ev), encoding="utf-8")
        a = argparse.Namespace(run="run1", model="small", label=None, stage="f1", set="dev", show_validation=False,
                               hybrid=False, source="mix", baseline="g4-e1", ref=None, tables=False)
        texto = io.StringIO()
        with contextlib.redirect_stdout(texto):
            b.por_conjuntos(b.cmd_muscriptor)(a)
        r = json.loads((datos / "results" / "f1.json").read_text(encoding="utf-8"))["f1"]
        t5, d5 = r["j5"]["total"], r["j5"]["diagnostic"]
        assert t5["songs"] == 3 and t5["musc_f"] == 1.0 and abs(t5["ours_f"] - 30 / 59) < 0.01, t5
        assert d5["all"]["auc"] == 1.0 and d5["all"]["separates"] and d5["all"]["right"] == 90, d5
        assert all(f["unreliable"] > 0 for f in r["j5"]["songs"]), r["j5"]["songs"]
        d6 = r["j6"]["diagnostic"]
        assert d6["lead"] == 120 and d6["rhythm"] == 120 and d6["auc"] == 1.0 and d6["separates"], d6
        assert "SEPARATES -> propose" in texto.getvalue()
    finally:
        b.DATOS = guardado
        shutil.rmtree(datos, ignore_errors=True)


def prueba_j6b_muscriptor():
    """J6b (bench): the measures and the winner's rule as written above J6B_MEDIDAS in banco.py. Cases made by hand (ranks,
    top line, notes alone, a centred tone against one at a side and one doubled at both), then 'muscriptor --stage j6b'
    end to end on a bench made here: a high Lead in the centre over a low Rhythm at the left (everything separates and
    validation confirms), the same with both guitars in the same place, register and rhythm (nothing separates), and a
    validation that plays it the other way round (not confirmed). Validation songs aren't named."""
    import argparse
    import numpy as np
    import soundfile as sf
    assert list(b.rangos01([5, 1, 1, 9])) == [2 / 3, 1 / 6, 1 / 6, 1.0] and list(b.rangos01([3])) == [0.5]
    G = "clean_electric_guitar"
    guit = [(0.0, 0.9, 40, G), (0.01, 0.5, 64, G), (1.0, 1.4, 66, G), (1.2, 1.4, 45, G)]
    m, junto = b.medidas_j6b(guit, [1, 1, 1, 1])
    assert list(m["alone"]) == [-1, -1, 0, -1] and list(junto) == [True, True, False, False]
    assert list(m["line"]) == [0, 1 / 8, 1 / 8, 0]             # intervals 2 and none (12): mean 7
    sr = 22050
    t = np.arange(sr * 2) / sr
    tono = lambda p, fase=0.0: sum(np.sin(2 * np.pi * 440 * 2 ** ((p - 69) / 12) * k * t + fase * k) / k for k in (1, 2, 3))
    y = np.stack([tono(64) + tono(50) + tono(57), tono(64) + tono(57, 1.6)], 1) * 0.1
    cen = b.centro_estereo(y, sr, [(0.1, 1.0, 64, G), (0.1, 1.0, 50, G), (0.1, 1.0, 57, G)],
                           [(0.1, 1.0, 64, G), (0.1, 1.0, 50, G), (0.1, 1.0, 57, G)])
    assert cen[0] > 0.95 and abs(cen[1] - 0.5) < 0.1 and cen[2] < 0.8, cen
    assert (b.centro_estereo(y[:, :1], sr, guit, guit) == 1).all()

    datos = Path(tempfile.mkdtemp(prefix="auto-cdlc-j6b-"))
    guardado = b.DATOS
    try:
        b.DATOS = datos

        def guitarra_xml(ruta, cuerda, alturas):
            notas = "".join(f'<note time="{x:.3f}" string="{cuerda}" fret="{f}" sustain="0"/>' for x, f in alturas)
            ruta.write_text('<?xml version="1.0" encoding="utf-8"?><song><tuning string0="0" string1="0" string2="0" '
                            'string3="0" string4="0" string5="0"/><ebeats><ebeat time="0.000" measure="1"/></ebeats>'
                            '<phrases><phrase maxDifficulty="0" name="a"/></phrases><phraseIterations>'
                            '<phraseIteration time="0.000" phraseId="0"/></phraseIterations><levels><level '
                            f'difficulty="0"><notes>{notas}</notes></level></levels></song>', encoding="utf-8")

        def cancion(k, conjunto, modo):
            """modo: 'bien' (Lead high and centred), 'reves' (the Lead's chart is the low, left guitar), 'igual'."""
            nombre, clave = f"Band - {conjunto} Tune {k}", f"{conjunto}{k}"
            refs, audio = b.dir_refs(conjunto), b.dir_audio(conjunto)
            for d in (refs, audio, datos / "extracted" / clave):
                d.mkdir(parents=True, exist_ok=True)
            (refs / f"{nombre}.json").write_text(json.dumps({"song": nombre, "dlc_key": clave}), encoding="utf-8")
            if modo == "igual":                          # one guitar, note by note to one chart or the other at random
                rng = np.random.default_rng(k)
                todas = [(1.0 + 0.3 * j, int(rng.integers(0, 5))) for j in range(120)]
                a_lead = rng.permutation(120) < 60
                lead = [n for n, x in zip(todas, a_lead) if x]
                rhythm = [n for n, x in zip(todas, a_lead) if not x]
                cl = cr = 3
            else:
                lead = [(1.0 + 0.6 * j, j % 5) for j in range(40)]
                rhythm = [(1.0 + 0.6 * j, (3 * j) % 5) for j in range(40)]
                cl, cr = (5, 0) if modo == "bien" else (0, 5)
            ext = datos / "extracted" / clave
            guitarra_xml(ext / "lead_RS2.xml", cl, lead)
            guitarra_xml(ext / "rhythm_RS2.xml", cr, rhythm)
            y = np.zeros((int(sr * 40), 2))
            ev, i = [], 0
            for cuerda, notas in ((cl, lead), (cr, rhythm)):
                for x, f in notas:
                    p = (40, 45, 50, 55, 59, 64)[cuerda] + f
                    n = np.arange(int(0.28 * sr))
                    s = 0.1 * sum(np.sin(2 * np.pi * 440 * 2 ** ((p - 69) / 12) * h * n / sr) / h for h in (1, 2, 3))
                    a0 = int(x * sr)
                    y[a0:a0 + len(n), 0] += s
                    if cuerda != 0:
                        y[a0:a0 + len(n), 1] += s
                    ev.append({"type": "start", "index": i, "start_time": x, "pitch": p, "instrument": G})
                    ev.append({"type": "end", "start_event_index": i, "end_time": x + 0.28})
                    i += 2
            y += np.random.default_rng(1).normal(0, 1e-3, y.shape)
            escribir_ogg(str(audio / f"{b.nombre_archivo(nombre)}.ogg"), y, sr)
            cache = datos / "guitar" / "muscriptor-small" / b.nombre_archivo(nombre) / "mix.json"
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(ev), encoding="utf-8")

        def corre(conjunto):
            a = argparse.Namespace(run="x", model="small", label=None, stage="j6b", set=conjunto, show_validation=False,
                                   hybrid=False, source="mix", baseline="g4-e1", ref=None, tables=False)
            texto = io.StringIO()
            with contextlib.redirect_stdout(texto):
                b.por_conjuntos(b.cmd_muscriptor)(a)
            f = "j6b.json" if conjunto == "dev" else "j6b-validation.json"
            return texto.getvalue(), json.loads((datos / "results" / f).read_text(encoding="utf-8"))["j6b"]
        for k in range(4):
            cancion(k, "dev", "bien")
            cancion(k, "validation", "bien")
        texto, r = corre("dev")
        assert r["labels"] == {"lead": 160, "rhythm": 160, "both": 0, "none": 0}, r["labels"]
        assert r["measures"]["center"]["auc"] > 0.95 and r["measures"]["height"]["auc"] == 1.0, r["measures"]
        assert r["measures"]["alone"]["auc"] == 0.5 and r["measures"]["height"]["auc_overlap"] == 1.0, r["measures"]
        assert r["winner"] in ("center", "height") and "SEPARATES -> validation" in texto
        texto, v = corre("validation")
        assert v["confirmed"] and "CONFIRMED" in texto and "NOT" not in texto and "Tune" not in texto, texto
        assert "Tune" not in json.dumps(v)
        for k in range(4):
            cancion(k, "validation", "reves")
        texto, v = corre("validation")
        assert not v["confirmed"] and "NOT confirmed" in texto, texto
        for k in range(4):
            cancion(k, "dev", "igual")
        texto, r = corre("dev")
        assert r["winner"] is None and "nothing separates" in texto, texto
        shutil.rmtree(datos / "references")
        cancion(0, "dev", "bien")
        assert "CAN'T BE READ" in corre("dev")[0]            # one song is not enough
    finally:
        b.DATOS = guardado
        shutil.rmtree(datos, ignore_errors=True)


def prueba_k1_muscriptor():
    """K1, K4 and K5 (bench): as written above K1_AUC in banco.py. By hand: the chunks add up to the audio, which chords K4
    reads as mixed and which don't fit a hand. Then 'muscriptor --stage k1' end to end on a bench made here, with the
    tracks Listra92 would have left already in datos/stems (no model, no separation, no MuScriptor): each guitar in its
    track (K1 and K4 separate and are confirmed), the tracks swapped in validation (not confirmed), both guitars in both
    tracks (the line closes), a song that fails (nothing decided), Listra92 missing (nothing measured) and --plan.
    Validation songs aren't named."""
    import argparse
    import numpy as np
    import soundfile as sf
    rng = np.random.default_rng(3)
    for n in (900, 4000, 10001):
        y = rng.normal(0, 0.1, (n, 2)).astype(np.float32)
        assert np.abs(b.por_trozos(y, lambda x: x * 0.5, 4000) - y / 2).max() < 1e-6
    G = "clean_electric_guitar"
    guit = [(0.0, 1, 41, G), (0.01, 1, 78, G), (1.0, 2, 41, G), (1.02, 2, 48, G), (2.0, 3, 50, G), (3.0, 4, 41, G),
            (3.0, 4, 90, G), (4.0, 5, 41, G), (4.0, 5, 48, G), (4.0, 5, 53, G)]
    ets = ["rhythm", "lead", "rhythm", "both", "lead", "rhythm", "none", "both", "lead", "none"]
    assert b.acordes_k4(c, guit, ets, [b.GUITARRA_ESTANDAR]) == ([(True, True), (False, False), (False, False)], 1)
    assert b.diagnostico_k4([("a", [(True, True)] * 10 + [(False, False)] * 10)] * 3)["auc"] is None    # 3 songs: unread
    d = b.diagnostico_k4([("a", [(True, True)] * 6 + [(True, False)] * 4 + [(False, False)] * 10)] * 4)
    assert d["auc"] == 0.8 and d["separates"] and d["mixed_no_fit"] == 24, d

    datos = Path(tempfile.mkdtemp(prefix="auto-cdlc-k1-"))
    guardado, partir, preparar, stem = b.DATOS, b.partir_listra, b.preparar_listra, b.stem_guitarra
    sr = 22050

    def guitarra_xml(ruta, notas):
        txt = "".join(f'<note time="{x:.3f}" string="{s}" fret="{f}" sustain="0"/>' for x, s, f in sorted(notas))
        ruta.write_text('<?xml version="1.0" encoding="utf-8"?><song><tuning string0="0" string1="0" string2="0" '
                        'string3="0" string4="0" string5="0"/><ebeats><ebeat time="0.000" measure="1"/></ebeats>'
                        '<phrases><phrase maxDifficulty="0" name="a"/></phrases><phraseIterations><phraseIteration '
                        'time="0.000" phraseId="0"/></phraseIterations><levels><level difficulty="0"><notes>'
                        f'{txt}</notes></level></levels></song>', encoding="utf-8")

    def suena(notas):
        y = np.zeros(int(sr * 26))
        for x, s, f in notas:
            n = np.arange(int(0.28 * sr))
            hz = 440 * 2 ** ((b.GUITARRA_ESTANDAR[s] + f - 69) / 12)
            y[int(x * sr):int(x * sr) + len(n)] += 0.1 * sum(np.sin(2 * np.pi * hz * h * n / sr) / h for h in (1, 2, 3))
        return np.stack([y, y], 1) + rng.normal(0, 1e-4, (len(y), 2))

    def cancion(k, conjunto, modo):
        nombre, clave = f"Band - {conjunto} Tune {k}", f"{conjunto}{k}"
        refs, audio, ext, stems = b.dir_refs(conjunto), b.dir_audio(conjunto), datos / "extracted" / clave, datos / "stems"
        cache = datos / "guitar" / "muscriptor-small" / b.nombre_archivo(nombre)
        for x in (refs, audio, ext, stems, cache):
            x.mkdir(parents=True, exist_ok=True)
        (refs / f"{nombre}.json").write_text(json.dumps({"song": nombre, "dlc_key": clave}), encoding="utf-8")
        # 20 instants with a high Lead note over a low Rhythm one (no hand), 20 with a Rhythm power chord
        lead = [(1.0 + 0.6 * j, 5, 13 + j % 4) for j in range(20)]
        rhythm = [(1.0 + 0.6 * j, 0, 1 + j % 3) for j in range(20)]
        rhythm += [(13.0 + 0.6 * j, s, f) for j in range(20) for s, f in ((0, 3), (1, 5))]
        guitarra_xml(ext / "lead_RS2.xml", lead)
        guitarra_xml(ext / "rhythm_RS2.xml", rhythm)
        ev = []
        for i, (x, s, f) in enumerate(sorted(lead + rhythm)):
            ev += [{"type": "start", "index": i, "start_time": x, "pitch": b.GUITARRA_ESTANDAR[s] + f, "instrument": G},
                   {"type": "end", "start_event_index": i, "end_time": x + 0.28}]
        (cache / "mix.json").write_text(json.dumps(ev), encoding="utf-8")
        yl, yr = suena(lead), suena(rhythm)
        a = audio / f"{b.nombre_archivo(nombre)}.ogg"
        escribir_ogg(str(a), yl + yr, sr)
        sf.write(str(stems / f"{a.stem}_guitar-g6s.flac"), yl + yr, sr)
        pistas = {"bien": (yl, yr), "reves": (yr, yl), "igual": ((yl + yr) / 2,) * 2}[modo]
        for ruta, y in zip(b.rutas_listra(a, stems), pistas):
            sf.write(str(ruta), y, sr)
        return a

    def corre(conjunto, plan=False):
        a = argparse.Namespace(run="x", model="small", label=None, stage="k1", set=conjunto, show_validation=False, plan=plan,
                               hybrid=False, source="mix", baseline="g4-e1", ref=None, tables=False)
        texto = io.StringIO()
        with contextlib.redirect_stdout(texto):
            b.por_conjuntos(b.cmd_muscriptor)(a)
        f = datos / "results" / ("k1.json" if conjunto == "dev" else "k1-validation.json")
        return texto.getvalue(), json.loads(f.read_text(encoding="utf-8"))["k1"] if f.exists() else None

    def prohibido(*x, **k):
        raise RuntimeError("not in this test")
    try:
        b.DATOS, b.preparar_listra, b.stem_guitarra = datos, prohibido, \
            lambda c, au, cache, fuente: cache / f"{Path(au).stem}_guitar-{fuente}.flac"
        for k in range(4):
            ultimo = cancion(k, "dev", "bien")
            cancion(k, "validation", "bien")
        texto, r = corre("dev")
        assert r["labels"] == {"lead": 80, "rhythm": 240, "both": 0, "none": 0}, r["labels"]
        assert r["measures"]["listra"]["auc"] > 0.95 and "separates" not in r["measures"]["center_stem"], r["measures"]
        assert r["k4"]["auc"] == 1.0 and r["k1_result"] == r["k4_result"] == "separates", r["k4"]
        assert "propose (not build) K2" in texto, texto
        texto, v = corre("validation")
        assert v["confirmed"] == {"k1": True, "k4": True} and "Tune" not in texto + json.dumps(v), texto
        for k in range(4):
            cancion(k, "validation", "reves")
        texto, v = corre("validation")
        assert v["confirmed"] == {"k1": False, "k4": True} and "the Lead/Rhythm line closes" in texto, texto

        def falla(au, stem, cache):
            if au == ultimo:
                raise RuntimeError("no disk")
            return partir(au, stem, cache)
        b.partir_listra = falla
        texto, r = corre("dev")
        assert r["k1_result"] == "incomplete" and "NOT DECIDED" in texto and "line closes" not in texto, texto
        b.partir_listra = partir
        for x in (datos / "results").glob("*"):
            x.unlink()
        b.rutas_listra(ultimo, datos / "stems")[0].unlink()
        texto, r = corre("dev", plan=True)
        assert r is None and "(htdemucs_6s): 0," in texto and "(Listra92): 1," in texto, texto
        try:
            corre("dev")
            raise AssertionError("measured without Listra92")
        except SystemExit as ex:
            assert "Listra92 can't be used" in str(ex.code) and not (datos / "results" / "k1.json").exists()
        for k in range(4):
            cancion(k, "dev", "igual")
        texto, r = corre("dev")
        assert r["k1_result"] == "no" and "stop rule" in texto and r["k4_result"] == "separates", texto
        assert "only to take false chords out of the Combo" in texto
    finally:
        b.DATOS, b.partir_listra, b.preparar_listra, b.stem_guitarra = guardado, partir, preparar, stem
        shutil.rmtree(datos, ignore_errors=True)


def prueba_l4_muscriptor():
    """L4 (bench): the two signals and the gate as written above L4_AUC in banco.py. By hand: the energy of a note against
    the loud part and the minimums. Then 'muscriptor --stage l4' end to end on a bench made here, with the stems and Basic
    Pitch's output already kept (no model is run): the wrong notes silent (both signals separate and are confirmed), a
    validation where the right ones are the silent ones (not confirmed), all alike (closes) and a song that fails (nothing
    decided). Validation songs aren't named."""
    import argparse
    import numpy as np
    import soundfile as sf
    sr = 22050
    y = np.zeros((sr * 10, 2))
    y[sr:sr * 8] = 0.5
    y[int(8.5 * sr):int(9.5 * sr)] = 0.05
    e = b.energia_l4(y, sr, [2.0, 9.0, 0.3])
    assert abs(e[0]) < 0.01 and abs(e[1] + 20) < 0.01 and e[2] < -60, e
    bien = np.array([True] * 10 + [False] * 10)
    v = {"bp": np.arange(20.0)[::-1], "energy": np.zeros(20)}
    d = b.diagnostico_l4([("a", bien, v)] * 4)
    assert d["bp"]["result"] == "separates" and d["bp"]["auc"] == 1.0 and d["energy"]["auc"] == 0.5, d
    assert b.diagnostico_l4([("a", bien, v)] * 3)["bp"]["result"] == "unread"
    assert b.diagnostico_l4([("a", bien[1:], {k: x[1:] for k, x in v.items()})] * 4)["bp"]["result"] == "unread"

    datos = Path(tempfile.mkdtemp(prefix="auto-cdlc-l4-"))
    guardado, stem, bp = b.DATOS, b.stem_guitarra, b.basic_pitch
    G = "clean_electric_guitar"

    def cancion(k, conjunto, suena_bien, suena_mal):
        nombre, clave = f"Band - {conjunto} Tune {k}", f"{conjunto}{k}"
        refs, audio, ext, stems = b.dir_refs(conjunto), b.dir_audio(conjunto), datos / "extracted" / clave, datos / "stems"
        cache = datos / "guitar" / "muscriptor-small" / b.nombre_archivo(nombre)
        npz = datos / "guitar" / "basicpitch-g6s"
        for x in (refs, audio, ext, stems, cache, npz):
            x.mkdir(parents=True, exist_ok=True)
        (refs / f"{nombre}.json").write_text(json.dumps({"song": nombre, "dlc_key": clave}), encoding="utf-8")
        # 20 right notes, half in each official chart, and 20 wrong ones: another pitch, or 200 ms late
        buenas = [(1.0 + j, 45 + j % 5) for j in range(20)]
        malas = [(1.5 + j, 52) if j % 2 else (1.2 + j, 45 + j % 5) for j in range(20)]
        for papel, notas in (("lead", buenas[:10]), ("rhythm", buenas[10:])):
            txt = "".join(f'<note time="{x:.3f}" string="1" fret="{p - 45}" sustain="0"/>' for x, p in notas)
            (ext / f"{papel}_RS2.xml").write_text(
                '<?xml version="1.0" encoding="utf-8"?><song><tuning string0="0" string1="0" string2="0" string3="0" '
                'string4="0" string5="0"/><ebeats><ebeat time="0.000" measure="1"/></ebeats><phrases><phrase '
                'maxDifficulty="0" name="a"/></phrases><phraseIterations><phraseIteration time="0.000" phraseId="0"/>'
                f'</phraseIterations><levels><level difficulty="0"><notes>{txt}</notes></level></levels></song>',
                encoding="utf-8")
        y = np.zeros(sr * 23)
        times = np.arange(0, 23, 0.01, dtype=np.float32)
        note = np.zeros((len(times), 88), np.float16)
        ev, i = [], 0
        for notas, fuerza in ((buenas, suena_bien), (malas, suena_mal)):
            for x, p in notas:
                y[int(x * sr):int((x + 0.15) * sr)] = fuerza
                note[int(x * 100):int(x * 100) + 15, p - 21] = fuerza
                ev += [{"type": "start", "index": i, "start_time": x + 0.02, "pitch": p, "instrument": G},
                       {"type": "end", "start_event_index": i, "end_time": x + 0.3}]
                i += 2
        (cache / "mix.json").write_text(json.dumps(ev), encoding="utf-8")
        a = audio / f"{b.nombre_archivo(nombre)}.ogg"
        a.write_bytes(b"")                                              # only looked for, never read
        s = stems / f"{a.stem}_guitar-g6s.flac"
        sf.write(str(s), y, sr)
        np.savez_compressed(npz / f"{b.nombre_archivo(nombre)}.npz", note=note, times=times, stem=np.array(s.name))
        return s

    def corre(conjunto):
        a = argparse.Namespace(run="x", model="small", label=None, stage="l4", set=conjunto, show_validation=False,
                               hybrid=False, source="mix", baseline="g4-e1", ref=None, tables=False)
        texto = io.StringIO()
        with contextlib.redirect_stdout(texto):
            b.por_conjuntos(b.cmd_muscriptor)(a)
        f = datos / "results" / ("l4.json" if conjunto == "dev" else "l4-validation.json")
        return texto.getvalue(), json.loads(f.read_text(encoding="utf-8"))["l4"]

    def prohibido(*x, **k):
        raise RuntimeError("not in this test")
    try:
        b.DATOS, b.basic_pitch = datos, prohibido
        b.stem_guitarra = lambda c, au, cache, fuente: cache / f"{Path(au).stem}_guitar-{fuente}.flac"
        for k in range(4):
            ultimo = cancion(k, "dev", 0.5, 0.05)
            cancion(k, "validation", 0.5, 0.05)
        texto, r = corre("dev")
        assert (r["right"], r["wrong"]) == (80, 80) and r["signals"]["bp"]["auc"] == r["signals"]["energy"]["auc"] == 1.0, r
        assert texto.count("SEPARATES -> validation") == 2, texto
        texto, v = corre("validation")
        assert v["confirmed"] == {"bp": True, "energy": True} and "Tune" not in texto + json.dumps(v), texto
        for k in range(4):
            cancion(k, "validation", 0.05, 0.5)
        texto, v = corre("validation")
        assert v["confirmed"] == {"bp": False, "energy": False} and v["signals"]["bp"]["auc"] == 0.0, texto
        for k in range(4):
            cancion(k, "dev", 0.5, 0.5)
        texto, r = corre("dev")
        assert r["signals"]["bp"]["result"] == "no" and texto.count("does not separate -> closes") == 2, texto
        ultimo.unlink()
        texto, r = corre("dev")
        assert r["failed"] == 1 and texto.count("NOT DECIDED") == 2, texto
    finally:
        b.DATOS, b.stem_guitarra, b.basic_pitch = guardado, stem, bp
        shutil.rmtree(datos, ignore_errors=True)


def prueba_k1_listra92():
    """K1: Listra92's download is refused if its SHA-256 isn't the fixed one, and (only where torch and audio-separator are
    installed) the model built for it has the size of the author's file, loads with weights_only=True and refuses weights
    of another shape."""
    import urllib.request
    datos = Path(tempfile.mkdtemp(prefix="auto-cdlc-listra-"))
    guardado, abrir = b.DATOS, urllib.request.urlopen
    pedidas = []

    def falso(url, timeout=None):
        pedidas.append(url)
        return io.BytesIO(b"not the model")
    try:
        b.DATOS, urllib.request.urlopen = datos, falso
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                b.preparar_listra()
            raise AssertionError("a wrong file was accepted")
        except RuntimeError as ex:
            assert "checksum" in str(ex)
        assert b.LISTRA_REVISION in pedidas[0] and not list((datos / "listra92").iterdir())
        try:
            import torch
            from audio_separator.separator.uvr_lib_v5.roformer import mel_band_roformer as mbr
        except ImportError:
            return
        base = mbr.MelBandRoformer(**b.LISTRA_MODELO)
        entradas = tuple(4 * int(f) for f in base.num_freqs_per_band.tolist())
        base.mask_estimators = torch.nn.ModuleList([mbr.MaskEstimator(384, entradas, 2, mlp_expansion_factor=2)])
        pesos, ruta = base.state_dict(), datos / "x.ckpt"
        torch.save(pesos, ruta)
        assert abs(ruta.stat().st_size - b.LISTRA_BYTES) < 1e6
        m = b.modelo_listra(ruta)
        with torch.inference_mode():
            assert m(torch.zeros(1, 2, b.LISTRA_TROZO)).reshape(2, -1).shape == (2, b.LISTRA_TROZO)
        pesos.popitem()
        torch.save(pesos, ruta)
        try:
            b.modelo_listra(ruta)
            raise AssertionError("half a model was accepted")
        except RuntimeError:
            pass
    finally:
        b.DATOS, urllib.request.urlopen = guardado, abrir
        shutil.rmtree(datos, ignore_errors=True)


def prueba_j5b_muscriptor():
    """J5b (bench): the variants V1 to V4 as written above J5B_VARIANTES in banco.py. Cases made by hand (only real basses,
    what each variant drops or takes, our cents, V4's line, the winner's rule), then 'muscriptor --stage j5b' end to end on
    a bench made here from the fixture: the official bass differs from ours in half of the notes of unreliable pitch and
    in one of every five others, and MuScriptor plays the official one (with a bassoon that must not count), so V1 < V2 <
    V3 = 100 and V3 wins the tie with V4. Validation confirms it, and stops confirming it when MuScriptor plays something
    else there. No audio is opened, the run isn't touched and validation songs aren't named."""
    import argparse
    import numpy as np
    import soundfile as sf
    nombres = ["electric_bass", "Acoustic Bass", "contrabass", "bassoon", "clean_electric_guitar"]
    assert [n[3] for n in c.bajo_de_muscriptor([(0, 1, 40, x) for x in nombres])] == nombres[:3]
    tab = [[0, 2, 40, 3, 7], [4, 6, 41, 3, 8], [8, 10, 42, 3, 9], [12, 14, 43, 3, 10]]
    t = [0.0, 1.0, 2.0, 3.0]
    musc = [{"t": 0.0, "midi": 40}, {"t": 1.02, "midi": 45}, {"t": 1.03, "midi": 33}, {"t": 3.0, "midi": 50}]
    v = lambda x, cents=0.0: ([n[2] for n in b.variante_j5b(x, tab, {0, 4, 8}, musc, t, cents)[0]],
                              *b.variante_j5b(x, tab, {0, 4, 8}, musc, t, cents)[1].values())
    assert v("ours") == ([40, 41, 42, 43], 0, 0)
    assert v("V1") == ([40, 43], 2, 0) and v("V2") == ([40, 45, 43], 1, 1) and v("V3") == ([40, 45, 50], 1, 2)
    assert v("V3", -100.0) == ([41, 46, 51], 1, 3)          # our notes sound a semitone below what is written
    rejilla = np.arange(-4.0, 9.0)                            # the count-in bar and 8 beats of 1 s
    bajo = [(0.01, 0.9, 45, "electric_bass"), (0.03, 0.5, 33, "electric_bass"), (1.0, 1.1, 40, "electric_bass"),
            (1.06, 3.0, 41, "electric_bass"), (2.0, 2.0, 43, "electric_bass"), (9.0, 9.5, 40, "electric_bass"),
            (-1.0, 0.0, 40, "electric_bass")]
    assert c.bajo_en_slots(bajo, rejilla, 0.0) == ([[0, 2, 33], [4, 8, 41], [8, 9, 43]], 2)
    tot = lambda **k: {"ours": {"score": 70.0}, **{x: {"score": 70.0 + d} for x, d in k.items()}}
    assert b.elegir_j5b(tot(V1=0.9, V2=-1, V3=0.2, V4=0.99)) == ([], None)
    assert b.elegir_j5b(tot(V1=1.0, V2=1.6, V3=2.0, V4=2.4)) == (["V1", "V2", "V3", "V4"], "V3")
    assert b.elegir_j5b(tot(V1=0.9, V2=1.0, V3=1.0, V4=1.3))[1] == "V2"

    datos = Path(tempfile.mkdtemp(prefix="auto-cdlc-j5b-prueba-"))
    guardado, leer_audio, volumen = b.DATOS, sf.read, c.volumen_rocksmith

    def sin_audio(*x, **k):
        raise AssertionError("J5b opened an audio file")
    try:
        b.DATOS, sf.read = datos, sin_audio
        _, x, diag = b.carpeta_cancion(FIXTURE)
        an = json.loads((FIXTURE / "analisis.json").read_text(encoding="utf-8"))
        pad = an["pad"]
        _, compases, _ = b.leer_xml(x, pad)
        rejilla = np.array(an["completo"]) - pad
        malos = {k["slot"] for k in json.loads((FIXTURE / "muertas.json").read_text(encoding="utf-8"))["candidatas"]
                 if k["vivo"]}
        q, i, j = [], 0, 0
        for s0, s1, p, *_ in an["tab"]:
            if s0 in malos:
                i += 1; p += 2 * (i % 2)
            else:
                j += 1; p += 3 * (j % 5 == 0)
            q.append([s0, s1, p])
        dedos = c.digitar(q, list(reversed(an["cuerdas"])), "hand")[0]
        oficial = [{"t": round(c.tiempo_de_slot(rejilla, s0), 4), "midi": p, "string": 4 - cu, "fret": f,
                    "techniques": []} for s0, _, p, cu, f in dedos]

        def cache(nombre, sube=0):
            ev = []
            for n in oficial:
                for inst, p in (("electric_bass", n["midi"] + sube), ("bassoon", n["midi"] + 1)):
                    ev += [{"type": "start", "index": len(ev), "start_time": n["t"] + 0.01, "pitch": p, "instrument": inst},
                           {"type": "end", "start_event_index": len(ev), "end_time": n["t"] + 0.1}]
            f = datos / "guitar" / "muscriptor-small" / nombre / "mix.json"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps(ev), encoding="utf-8")
        for raiz, nombre in ((datos, "Band - Song 0"), (datos, "Band - Song 1"), (datos, "Band - No cache"),
                             (datos / "validation", "Group - Hidden")):
            shutil.copytree(FIXTURE, datos / "outputs" / "run1" / nombre)
            (raiz / "references").mkdir(parents=True, exist_ok=True)
            (raiz / "references" / f"{nombre}.json").write_text(json.dumps(
                {"song": nombre, "folder": nombre, "dlc_key": nombre, "cents": 0.0, "notes": oficial, "bars": compases,
                 "tuning": [0, 0, 0, 0]}), encoding="utf-8")
            if nombre != "Band - No cache":
                cache(nombre)
        foto = lambda: {str(f): f.read_bytes() for f in (datos / "outputs").rglob("*") if f.is_file()}
        antes = foto()

        def pasar(conjunto):
            a = argparse.Namespace(run="run1", model="small", label=None, stage="j5b", set=conjunto,
                                   show_validation=False, hybrid=False, source="mix", baseline="g4-e1", ref=None,
                                   tables=False)
            texto = io.StringIO()
            with contextlib.redirect_stdout(texto):
                b.por_conjuntos(b.cmd_muscriptor)(a)
            f = datos / "results" / ("j5b.json" if conjunto == "dev" else "j5b-validation.json")
            return (json.loads(f.read_text(encoding="utf-8"))["j5b"] if f.exists() else None), texto.getvalue()
        r, _ = pasar("validation")
        assert "winner" not in r                                # development first: nothing decided
        r, texto = pasar("dev")
        s = {k: x["score"] for k, x in r["totals"].items()}
        assert r["left_out"]["no MuScriptor cache"] == 1 and r["totals"]["ours"]["songs"] == 2, r["left_out"]
        assert r["not_the_same"] == 0 and s["run"] == s["ours"], texto       # the rewriting gives the run back
        assert s["ours"] < s["V1"] < s["V2"] < s["V3"] == s["V4"] == 100.0, s
        assert r["totals"]["V3"]["notes_f"] == r["totals"]["V3"]["string_fret"] == 1.0, r["totals"]["V3"]
        assert r["totals"]["V1"]["dropped"] == r["totals"]["V2"]["repitched"] == 2 * ((i + 1) // 2), r["totals"]
        assert r["winner"] == "V3" and "WINNER (development): V3" in texto, texto
        assert "bassoon" in texto.split("left out by the filter:")[1].splitlines()[0], texto
        r, texto = pasar("validation")
        assert r["confirmed"] is True and "V3: +" in texto and "CONFIRMED" in texto, texto
        assert "Hidden" not in texto and "per_song" not in r and "Hidden" not in json.dumps(r), r
        cache("Group - Hidden", sube=5)
        r, texto = pasar("validation")
        assert r["confirmed"] is False and "NOT confirmed" in texto, texto
        (datos / "guitar" / "muscriptor-small" / "Group - Hidden" / "mix.json").write_text("[]", encoding="utf-8")
        r, texto = pasar("validation")                          # no bass from MuScriptor: V3 and V4 leave the song as ours
        assert r["totals"]["V4"]["as_ours"] == 1 and r["totals"]["V4"]["change"] == 0.0, texto
        assert foto() == antes and c.volumen_rocksmith is volumen
    finally:
        b.DATOS, sf.read = guardado, leer_audio
        shutil.rmtree(datos, ignore_errors=True)


def prueba_bajo_muscriptor():
    """J5c: MuScriptor's bass notes in the program (--bass-notes), on the fixture with a hand-made muscriptor.json. Going
    to MuScriptor's writes the same XML as the bench's V4; going back gives the same XML and tab as before, with the
    corrections made on them; with_guitar follows the guitar and leaves corrected songs alone; dead notes and durations
    are refused on MuScriptor's notes; when MuScriptor hardly writes bass nothing in the folder changes; a batch step that
    fails keeps our notes; with cdlc-pack here, it compiles."""
    assert [c.leer_bajo_notas(x) for x in (None, "auto", "raro", "own", "With_Guitar", "muscriptor")] == \
        [c.BAJO_NOTAS_POR_DEFECTO] * 3 + ["own", "with_guitar", "muscriptor"]
    d = cancion_de_prueba()
    xml, ogg = d / f"{NOMBRE}_bass_RS2.xml", d / f"{NOMBRE}.ogg"
    leer = lambda f="analisis.json": json.loads((d / f).read_text(encoding="utf-8"))
    an0 = leer()

    def musc(notas):
        ev = []
        for t0, t1, p, inst in notas:
            ev += [{"type": "start", "index": len(ev), "start_time": t0, "pitch": p, "instrument": inst},
                   {"type": "end", "start_event_index": len(ev), "end_time": t1}]
        (d / c.SUFIJO_MUSCRIPTOR).write_text(json.dumps({"version": c.MUSC_VERSION, "modelo": c.MUSC_MODELO, "huella":
            [ogg.stat().st_size, int(ogg.stat().st_mtime)], "eventos": ev}), encoding="utf-8")
    slot = lambda s: c.tiempo_de_slot(an0["completo"], s)
    notas = [(slot(s) + 0.01, slot(s + 3), 28 + (s // 4) % 9, "electric_bass") for s in range(8, 180, 4)]
    notas += [(slot(s), slot(s + 2), 35, "bassoon") for s in range(10, 180, 8)]
    notas += [(slot(s), slot(s + 4), p, "clean_electric_guitar") for s in range(8, 180, 8) for p in (48, 52, 55)]
    musc(notas[:5])
    antes = {f.name: f.read_bytes() for f in d.iterdir()}
    with contextlib.redirect_stdout(io.StringIO()):
        r = c.regenerar(d, compilar=False, bajo="muscriptor")
    assert r[1] and {f.name: f.read_bytes() for f in d.iterdir()} == antes, r
    musc(notas)
    regenerar(d, correcciones={"notas": {"3": {"borrar": True}}})
    propio, simple = lineas_xml(xml), lineas_xml(d / f"{NOMBRE}_bass2_RS2.xml")
    regenerar(d, guitarra="muscriptor", bajo="with_guitar")            # corrected by hand: it stays
    assert leer().get("bajo_notas") != "muscriptor" and c.bajo_corregido(leer())
    hechos = regenerar(d, bajo="muscriptor")
    an = leer()
    assert any("MuScriptor" in h for h in hechos), hechos
    assert an["bajo_notas"] == "muscriptor" and an["correcciones"] is None and an["bajo_otro"]["tab"] == an0["tab"]
    assert len(an["tab"]) == 43 and an["tab"][0][:3] == [8, 11, 30], an["tab"][:3]       # the bassoon isn't there
    diag = leer("diagnostico.json")
    assert diag["bajo"]["notas_de"] == "muscriptor" and diag["bajo"]["propias"] == len(an0["tab"]), diag["bajo"]
    info = c.leer_cancion(d)
    assert info["bajo_notas"] == "muscriptor" and not info["muertas_medidas"] and not info["duraciones_medidas"]
    q, _ = c.bajo_en_slots(c.bajo_de_muscriptor([tuple(n) for n in notas]), an0["completo"], 0.0)
    x, _, _ = b.reescribir_bajo(c, FIXTURE, d.parent / "banco" / NOMBRE, q)
    assert lineas_xml(x) == lineas_xml(xml)                             # what the bench measured as V4
    with contextlib.redirect_stdout(io.StringIO()):
        assert c.regenerar(d, compilar=False, muertas="on")[1]
    regenerar(d, dd_inicial=10)                                          # another change keeps whose bass it is
    assert leer()["bajo_notas"] == "muscriptor"
    exe = os.environ.get("CDLC_PACK") or str(c.ruta_cdlc_pack())
    if Path(exe).exists():
        for o in (ogg, d / f"{NOMBRE}_preview.ogg"):
            shutil.copy(o, o.with_suffix(".wem"))
        (d.parent / "psarc").mkdir()
        rr = subprocess.run([exe, str(d / f"{NOMBRE}.rs2dlc"), "--salida", str(d.parent / "psarc")], capture_output=True,
                            text=True, encoding="utf-8", errors="replace", timeout=600)
        texto = (rr.stdout or "") + (rr.stderr or "")
        assert rr.returncode == 0 and list((d.parent / "psarc").glob("*.psarc")), texto[-1500:]
        assert not [l for l in texto.splitlines() if l.startswith(("ERROR", "AVISO"))], texto[-1500:]
    regenerar(d, dd_inicial=0)
    fecha = xml.stat().st_mtime_ns
    assert len(regenerar(d, bajo="with_guitar")) == 1 and xml.stat().st_mtime_ns == fecha     # already so: not rewritten
    regenerar(d, bajo="own")
    an = leer()
    assert an["tab"] == an0["tab"] and an["correcciones"]["notas"] == {"3": {"borrar": True}}, an["correcciones"]
    assert lineas_xml(xml) == propio and lineas_xml(d / f"{NOMBRE}_bass2_RS2.xml") == simple
    # by default the guitar doesn't bring the bass (own, since 1.0.5); with bass_notes = with_guitar it does
    regenerar(d, correcciones={}); regenerar(d, guitarra="no")
    guardado = c.BAJO_NOTAS, c.GUITARRA_ACOMP
    try:
        c.BAJO_NOTAS = c.leer_bajo_notas("auto")
        assert c.BAJO_NOTAS == "own"
        regenerar(d, guitarra="muscriptor")
        assert c.modo_guitarra(d, NOMBRE) == "muscriptor" and leer()["bajo_notas"] == "own"
        c.GUITARRA_ACOMP = "muscriptor"                                  # the same in a batch
        assert c.bajo_en_tanda(d, NOMBRE, an0["tab"], an0["completo"], an0["cuerdas"], 0.0, "hand")[0] is None
        assert c.DIAG["bajo"] == {"notas_de": "own", "modo": "own"}, c.DIAG["bajo"]
        c.BAJO_NOTAS, c.GUITARRA_ACOMP = "with_guitar", guardado[1]
        regenerar(d, guitarra="muscriptor")
        assert leer()["bajo_notas"] == "muscriptor"
        # MuScriptor hardly hears any bass: its guitar is added all the same and our bass stays
        regenerar(d, bajo="own"); regenerar(d, guitarra="no")
        an = leer(); an["bajo_otro"] = None; c.guardar_analisis(d, an)
        musc([n for n in notas if n[3] != "electric_bass"])
        for como in (None, "with_guitar"):
            regenerar(d, guitarra="no")
            hechos = regenerar(d, guitarra="muscriptor", bajo=como)
            assert c.modo_guitarra(d, NOMBRE) == "muscriptor" and leer()["bajo_notas"] == "own", hechos
            assert leer()["tab"] == an0["tab"] and any("auto-cdlc" in h for h in hechos), hechos
        musc(notas)
        regenerar(d, bajo="with_guitar")
        assert leer()["bajo_notas"] == "muscriptor"
        # the batch's step
        c.GUITARRA_ACOMP = "muscriptor"
        args = (d, NOMBRE, an0["tab"], an0["completo"], an0["cuerdas"], 0.0, "hand")
        tab, texto = c.bajo_en_tanda(*args)
        assert tab == leer()["tab"] and "MuScriptor" in texto
        musc(notas[:5])
        with contextlib.redirect_stdout(io.StringIO()):
            assert c.bajo_en_tanda(*args)[0] is None and c.DIAG["bajo"]["error"]
        c.GUITARRA_ACOMP = "chords"
        assert c.bajo_en_tanda(*args)[0] is None and "error" not in c.DIAG["bajo"]
    finally:
        c.BAJO_NOTAS, c.GUITARRA_ACOMP = guardado
        shutil.rmtree(d.parent, ignore_errors=True)


def prueba_guitarra_muscriptor():
    """G4, I8: the guitar from MuScriptor (--guitar muscriptor) on the fixture, from a hand-made muscriptor.json (so
    MuScriptor doesn't run): its chord runs become hand shapes that read as the chords asked for (an 'other' chord keeps
    its own pitches), its single notes are fingered at their pitch on 6 strings, anchors stay out of hand shapes, DLC
    Builder's guitar checks find nothing, regenerating keeps it and 'no' removes it; with cdlc-pack here, it compiles
    with no ERROR or AVISO line."""
    d = cancion_de_prueba()
    ogg = d / f"{NOMBRE}.ogg"
    raiz = ET.parse(d / f"{NOMBRE}_bass_RS2.xml").getroot()
    beats = [float(e.get("time")) for e in raiz.find("ebeats")]
    t0 = float(raiz.find("phraseIterations")[1].get("time"))
    k0 = next(i for i, t in enumerate(beats) if t >= t0)
    C, G = b.alturas_acorde((0, "maj", 0)), b.alturas_acorde((7, "maj", 7))
    notas, plan = [], []
    for j in range(8):                     # C on 4 beats, G on 2, a sus chord, then a single-note line
        t = beats[k0 + j]
        ps = C if j < 4 else G if j < 6 else [50, 57, 62, 67] if j == 6 else None
        if ps:
            notas += [(t, beats[k0 + j + 1] - 0.02, p) for p in ps]
        else:
            notas += [(t + q * 0.1, t + q * 0.1 + 0.09, p) for q, p in enumerate([45, 48, 52, 57, 64, 69])]
    eventos, k = [], 0
    for a, z, p in notas:
        eventos += [{"type": "start", "index": k, "start_time": a, "pitch": p, "instrument": "clean_electric_guitar"},
                    {"type": "end", "index": k + 1, "start_event_index": k, "end_time": z}]
        k += 2
    eventos += [{"type": "start", "index": k, "start_time": beats[k0], "pitch": 33, "instrument": "electric_bass"},
                {"type": "end", "index": k + 1, "start_event_index": k, "end_time": beats[k0 + 4]}]
    (d / c.SUFIJO_MUSCRIPTOR).write_text(json.dumps({"version": c.MUSC_VERSION, "modelo": c.MUSC_MODELO,
                                                     "huella": [ogg.stat().st_size, int(ogg.stat().st_mtime)],
                                                     "eventos": eventos}), encoding="utf-8")
    hechos = regenerar(d, guitarra="muscriptor")
    assert any("MuScriptor" in h for h in hechos), hechos
    assert c.modo_guitarra(d, NOMBRE) == "muscriptor"
    proyecto = d / f"{NOMBRE}.rs2dlc"
    assert c.comprobar_guitarra(proyecto) == []
    pr = json.loads(proyecto.read_text(encoding="utf-8"))
    assert any(t["Name"] == c.nombre_tono_guitarra("muscriptor") for t in pr["Tones"])
    xml = d / f"{NOMBRE}{c.SUFIJO_GUITARRA}"
    g = b.leer_guitarra(xml, 0.0)
    etiquetas = [b.etiqueta_acorde(f[2])[:2] for f in g["formas"]]
    assert etiquetas[:2] == [(0, "maj"), (7, "maj")] and len(g["formas"]) == 3, etiquetas
    assert sorted({p % 12 for p in g["formas"][2][2]}) == [2, 7, 9], g["formas"][2]     # D G A: its own pitches
    sueltas = [ps[0] for t, ps, s, ac in g["eventos"] if not ac]
    assert sueltas == [45, 48, 52, 57, 64, 69], sueltas
    r = ET.parse(xml).getroot()
    nivel = r.find("levels")[0]
    assert all(0 <= int(n.get("string")) <= 5 for n in nivel.find("notes"))
    # what the bench reads on the beats: C, C, C, C, G, G, the sus chord, single notes
    lab = b.etiquetas_por_pulso(g, beats[k0:k0 + 9])
    assert [x[:2] if b._es_acorde(x) else x for x in lab][:6] == [(0, "maj")] * 4 + [(7, "maj")] * 2, lab
    assert lab[7] == "mono"
    normal, suelto = xml.read_text(encoding="utf-8"), dict(c.MUSC_TOCABLE)
    try:                                       # J4 turned off (guitar_join_anchors = no): only the anchors change
        c.MUSC_TOCABLE = {**suelto, "juntar_anclas": False}
        regenerar(d)
        assert c.comprobar_guitarra(proyecto) == []
        sin_juntar = xml.read_text(encoding="utf-8")
        sin_anclas = lambda x: [l for l in x.splitlines() if "anchor" not in l and "lastConversionDateTime" not in l]
        assert sin_anclas(sin_juntar) == sin_anclas(normal)
        assert normal.count("<anchor ") <= sin_juntar.count("<anchor ")
    finally:
        c.MUSC_TOCABLE = suelto
    regenerar(d)                               # a regeneration keeps it, from the cache
    assert c.modo_guitarra(d, NOMBRE) == "muscriptor" and xml.exists()
    exe = os.environ.get("CDLC_PACK") or str(c.ruta_cdlc_pack())
    if Path(exe).exists():
        for o in (ogg, d / f"{NOMBRE}_preview.ogg"):
            shutil.copy(o, o.with_suffix(".wem"))
        destino = d.parent / "psarc"
        destino.mkdir()
        rr = subprocess.run([exe, str(proyecto), "--salida", str(destino)], capture_output=True, text=True,
                            encoding="utf-8", errors="replace", timeout=600)
        texto = (rr.stdout or "") + (rr.stderr or "")
        malas = [l for l in texto.splitlines() if l.startswith(("ERROR", "AVISO"))]
        assert rr.returncode == 0 and list(destino.glob("*.psarc")) and not malas, texto[-1500:]
    regenerar(d, guitarra="no")
    assert c.modo_guitarra(d, NOMBRE) is None and not xml.exists()
    # playability (21-12-2026): a barre can't skip a lower played string; two-note chords that are not fifths or
    # octaves become single notes; a short one-strum shape joins a neighbour that holds its notes
    assert not c.dedos_validos([3, -1, 0, 2, 3, 3], [4, -1, -1, 1, 4, 4])          # Cerca del mar's template 47
    assert c.dedos_validos([1, 3, 3, 2, 1, 1], [1, 3, 4, 2, 1, 1])                   # F with its barre
    assert c.dedos_posibles([3, -1, 0, 2, 3, 3], [4, -1, -1, 1, 4, 4]) == [2, -1, -1, 1, 3, 4]
    assert c.dedos_posibles([3, 3, 0, 2, 3, 3], [4, 4, -1, 1, 4, 4]) is None         # five fretted notes, no barre
    ab = [b + 0 for b in c.GUITARRA_ABIERTAS]
    ev = [(0.0, [48, 52, 55], 0.4, True), (0.5, [55, 59], 0.1, True), (0.6, [52, 55], 0.1, True),
          (0.7, [48, 55], 0.1, True), (0.8, [48, 52, 55], 0.1, True), (0.9, [55, 60, 64], 0.5, True)]
    *_, cuenta0 = c.eventos_guitarra_muscriptor(ev, [0] * 6, 0.0, 3.0, tocable={})
    pl, acs, notas_m, formas, anclas, cuenta = c.eventos_guitarra_muscriptor(ev, [0] * 6, 0.0, 3.0)
    assert cuenta["dobles_a_nota"] == 2 and [n[0] for n in notas_m] == [0.5, 0.6], (cuenta, notas_m)   # B-G, E-G thirds
    antes = c.eventos_guitarra_muscriptor(ev, [0] * 6, 0.0, 3.0, tocable={})[3]
    assert len(antes) == 5 and cuenta0["unidas"] == 0, antes                  # C, G-B, E-G, C5, C (0.8 and 0.9 s)
    # the C-G fifth at 0.7 s (one strum, 0.1 s, its pitch classes inside C) joins the C shape after it
    assert cuenta["unidas"] == 1 and [f[1] for f in formas] == [0.0, 0.7], (cuenta, formas)
    assert [(a[0], a[2]) for a in acs] == [(0.0, True), (0.7, True), (0.8, False), (0.9, False)], acs
    assert all(c.dedos_validos(p[2], p[3]) for p in pl)


def prueba_j4_anclas():
    """J4: the anchors the hand doesn't need, joined (on in the program). By hand: what joins and what doesn't; at random:
    no anchor added or moved in time, no fretted note left out of a hand that held it before. Then 'muscriptor --stage j4'
    end to end on a bench made here: same score, fewer anchors, validation confirms it and its songs aren't named."""
    import argparse
    j = c.juntar_anclas
    assert c.MUSC_TOCABLE["juntar_anclas"] is True
    for i in ("en", "es"):
        plantilla = (Path(c.__file__).parent / "templates" / f"config.{i}.txt").read_text(encoding="utf-8")
        assert "\nguitar_join_anchors = yes\n" in plantilla
    assert j([(0, 5), (1, 6), (2, 7)], [(0, 5), (1, 6), (2, 8)]) == [(0, 5)]                # 5 to 8: one hand
    assert j([(0, 5), (1, 4)], [(0, 5), (1, 4)]) == [(0, 4)]                                  # it moves the least
    assert j([(0, 5), (1, 6)], [(0, 5), (1, 9)]) == [(0, 5), (1, 6)]                          # 5 to 9: two hands
    assert j([(0, 5), (1, 1), (2, 5)], [(0, 6), (2, 7)]) == [(0, 5)]                          # open strings in between
    assert j([(0, 2), (1, 3)], [(0, 2), (0.5, 7), (1, 3)]) == [(0, 2), (1, 3)]                # a stretch takes nothing in
    assert j([], []) == []
    azar = random.Random(4)

    def fuera(anclas, pisadas):
        return sum(1 for t, f in pisadas if not 0 <= f - [a for a in anclas if a[0] <= t][-1][1] < c.MANO_ANCHO)
    for _ in range(200):
        anclas = [(float(t), azar.randint(1, 9)) for t in range(12)]
        pisadas = [(t + azar.random() * 0.9, min(20, f + azar.choice((0, 0, 1, 2, 3)))) for t, f in anclas]
        juntas = j(anclas, pisadas)
        assert {t for t, _ in juntas} <= {t for t, _ in anclas} and juntas[0][0] == 0.0
        assert fuera(anclas, pisadas) == fuera(juntas, pisadas) == 0, (anclas, pisadas, juntas)

    datos = Path(tempfile.mkdtemp(prefix="auto-cdlc-j4-"))
    guardado = b.DATOS
    try:
        b.DATOS = datos
        G = "clean_electric_guitar"
        for raiz, nombre in ((datos, "Band - Tune"), (datos / "validation", "Group - Hidden")):
            carpeta = datos / "outputs" / "run1" / nombre
            shutil.copytree(FIXTURE, carpeta)
            _, xml, diag = b.carpeta_cancion(carpeta)
            pad = b.silencio_inicial(carpeta, diag)
            beats = [x for x in b.leer_xml(xml, pad)[2] if x > 1.0]
            ev = []
            for k, x in enumerate(beats[:-2]):          # a chord each beat, by turns: E, A (both at the nut) and a riff
                ps = [(x, p) for p in ((40, 47, 52, 56, 59, 64), (45, 52, 57, 61, 64))[k % 2]] if k % 8 < 4 else \
                    [(x, 45 + k % 3), (x + 0.2, 57)]
                for t, p in ps:
                    ev += [{"type": "start", "index": len(ev), "start_time": t, "pitch": p, "instrument": G},
                           {"type": "end", "start_event_index": len(ev), "end_time": t + 0.15}]
            ext, refs = datos / "extracted" / nombre, raiz / "references"
            cache = datos / "guitar" / "muscriptor-small" / b.nombre_archivo(nombre)
            for x in (ext, refs, cache):
                x.mkdir(parents=True, exist_ok=True)
            (cache / "mix.json").write_text(json.dumps(ev), encoding="utf-8")
            (refs / f"{nombre}.json").write_text(json.dumps({"song": nombre, "folder": nombre, "dlc_key": nombre}),
                                                 encoding="utf-8")
            notas = [(t0 + pad, t1 + pad, p, i) for t0, t1, p, i in b.notas_muscriptor(None, cache / "mix.json", "small")]
            tmp = datos / "official.xml"
            c.escribir_xml_guitarra_muscriptor(xml, tmp, None, None, notas=notas)
            # the official chart is ours, in song time (leer_guitarra takes no lead-in off the official ones)
            arbol = ET.parse(tmp)
            for e in arbol.getroot().iter():
                for k in ("time", "startTime", "endTime"):
                    if e.get(k) is not None:
                        e.set(k, f"{float(e.get(k)) - pad:.3f}")
            arbol.write(ext / "combo_RS2.xml", encoding="utf-8")

        def corre(conjunto):
            a = argparse.Namespace(run="run1", model="small", label=None, stage="j4", set=conjunto, show_validation=False,
                                   hybrid=False, source="mix", baseline="g4-e1", ref=None, tables=False, plan=False)
            texto = io.StringIO()
            with contextlib.redirect_stdout(texto):
                b.por_conjuntos(b.cmd_muscriptor)(a)
            f = datos / "results" / ("j4.json" if conjunto == "dev" else "j4-validation.json")
            return texto.getvalue(), json.loads(f.read_text(encoding="utf-8"))["j4"]
        texto, v = corre("validation")
        assert v["confirmed"] is None and "not confirmed" in texto, texto        # development first
        texto, d = corre("dev")
        p, u = d["variants"]["program"], d["variants"]["joined"]
        assert d["passes"] and d["d_score"] == d["d_ch_f"] == 0.0 and p["score"] > 90, texto
        assert u["anchors_min"] < 0.7 * p["anchors_min"] and u["outside"] <= p["outside"] and u["fretted"] > 50, texto
        texto, v = corre("validation")
        assert v["confirmed"] is True and "CONFIRMED" in texto and "Hidden" not in texto + json.dumps(v), texto
    finally:
        b.DATOS = guardado
        shutil.rmtree(datos, ignore_errors=True)


def banco_guitarra_m(datos, oficial=None, notas_de=None):
    """A bench made in datos for the guitar stages M0 to M5: a development song and a validation one ("Hidden") on the
    fixture, whose official chart is what the program writes from their MuScriptor cache. A beat is a chord (E, A) or two
    single notes, by turns of four; the single notes on the beat last a beat and a half, the rest 0.1 s. notas_de(beats):
    other notes [(start, length, MIDI)]. oficial(root): a last change to the official XML, in song time."""
    for raiz, nombre in ((datos, "Band - Tune"), (datos / "validation", "Group - Hidden")):
        carpeta = datos / "outputs" / "run1" / nombre
        shutil.copytree(FIXTURE, carpeta)
        _, xml, diag = b.carpeta_cancion(carpeta)
        pad = b.silencio_inicial(carpeta, diag)
        beats = [x for x in b.leer_xml(xml, pad)[2] if x > 1.0]
        notas = notas_de(beats) if notas_de else []
        if not notas_de:
            for k, (x, z) in enumerate(zip(beats[:-2], beats[1:])):
                if k % 8 < 4:
                    notas += [(x, 0.1, p) for p in ((40, 47, 52, 56, 59, 64), (45, 52, 57, 61, 64))[k % 2]]
                else:
                    notas += [(x, 1.5 * (z - x), 45 + k % 3), (x + (z - x) / 2, 0.1, 57)]
        ev = []
        for t, dura, p in notas:
            ev += [{"type": "start", "index": len(ev), "start_time": t, "pitch": p, "instrument": "clean_electric_guitar"},
                   {"type": "end", "start_event_index": len(ev), "end_time": t + dura}]
        ext, refs = datos / "extracted" / nombre, raiz / "references"
        cache = datos / "guitar" / "muscriptor-small" / b.nombre_archivo(nombre)
        for x in (ext, refs, cache):
            x.mkdir(parents=True, exist_ok=True)
        (cache / "mix.json").write_text(json.dumps(ev), encoding="utf-8")
        (refs / f"{nombre}.json").write_text(json.dumps({"song": nombre, "folder": nombre, "dlc_key": nombre}), encoding="utf-8")
        crudas = [(t0 + pad, t1 + pad, p, i) for t0, t1, p, i in b.notas_muscriptor(None, cache / "mix.json", "small")]
        c.escribir_xml_guitarra_muscriptor(xml, ext / "combo_RS2.xml", None, None, notas=crudas)
        arbol = ET.parse(ext / "combo_RS2.xml")
        for e in arbol.getroot().iter():
            for k in ("time", "startTime", "endTime"):
                if e.get(k) is not None:
                    e.set(k, f"{float(e.get(k)) - pad:.3f}")
        if oficial:
            oficial(arbol.getroot())
        arbol.write(ext / "combo_RS2.xml", encoding="utf-8")


def etapa_m(datos, etapa, conjunto, **otros):
    """Runs 'muscriptor --stage <etapa>' on that bench: (what it prints, its result)."""
    import argparse
    a = argparse.Namespace(**{"run": "run1", "model": "small", "label": None, "stage": etapa, "set": conjunto, "plan": False,
                              "show_validation": False, "hybrid": False, "source": "mix", "baseline": "g4-e1", "ref": None,
                              "tables": False, **otros})
    texto = io.StringIO()
    with contextlib.redirect_stdout(texto):
        b.por_conjuntos(b.cmd_muscriptor)(a)
    f = datos / "results" / (f"{etapa}.json" if conjunto == "dev" else f"{etapa}-validation.json")
    return texto.getvalue(), json.loads(f.read_text(encoding="utf-8"))[etapa]


@contextlib.contextmanager
def banco_temporal(**constantes):
    """An empty bench folder as banco.DATOS, and some of its constants changed, while it lasts."""
    datos = Path(tempfile.mkdtemp(prefix="auto-cdlc-m-"))
    antes = {k: getattr(b, k) for k in ("DATOS", *constantes)}
    try:
        for k, v in {"DATOS": datos, **constantes}.items():
            setattr(b, k, v)
        yield datos
    finally:
        for k, v in antes.items():
            setattr(b, k, v)
        shutil.rmtree(datos, ignore_errors=True)


def prueba_m0_medidas_guitarra():
    """M0: string and fret, notes lost and long notes of the MuScriptor guitar. By hand, then the stage end to end."""
    of = [(1.0, 45, 1, 0, 0.0, False), (2.0, 45, 0, 5, 1.0, False), (3.0, 50, 2, 0, 0.5, False), (4.0, 52, 2, 2, 0.0, False)]
    otra = [(1.001, 45, 0, 5, 0.0, False)]                  # the same note in a second arrangement: it counts once
    nu = [(1.03, 45, 1, 0, 0.4, False), (2.0, 45, 1, 0, 1.0, False), (3.2, 50, 2, 0, 1.0, False)]
    oidas = [(1.0, 1.1, 45, "g"), (2.0, 2.1, 45, "g"), (3.0, 3.1, 50, "g"), (9.0, 9.1, 50, "g")]
    q = b.cuentas_m0([of, otra], nu, oidas)
    assert (q["official"], q["found"], q["same_place"]) == (4, 2, 1), q
    assert (q["heard_right"], q["written_right"]) == (3, 2), q
    assert (q["long"], q["long_right"], q["long_matched"], q["official_long"], q["official_long_found"]) == (3, 1, 2, 2, 1), q
    m = b.cifras_m0([q, q])
    assert (m["position"], m["lost"], m["long_precision"], m["long_coverage"]) == (0.5, 0.3333, 0.3333, 0.5), m
    with banco_temporal() as datos:
        banco_guitarra_m(datos)
        texto, d = etapa_m(datos, "m0", "dev")
        assert d["m0"]["position"] == 1.0 and d["m0"]["long"] == 0 and d["score"] > 90 and "Band - Tune" in texto, texto
        assert d["reproduces"] is False                       # those figures are the real bench's
        texto, v = etapa_m(datos, "m0", "validation")
        assert v["m0"]["position"] == 1.0 and "Hidden" not in texto + json.dumps(v), texto


def prueba_m2_notas_largas():
    """M2: MuScriptor's length in beats against the official sustains, end to end where it separates and where it can't."""
    assert b.en_pulsos(1.25, 2.25, [0.0, 1.0, 1.5, 2.0]) == 2.0 and b.en_pulsos(9.0, 9.5, [0.0, 1.0, 1.5]) == 1.0
    d = b.auc_por_cancion([([2, 3], [0, 1]), ([1], [5, 6])], 2, 1, 0.8)
    assert d["auc"] == 1.0 and d["songs_read"] == 1 and d["separates"], d
    assert b.auc_por_cancion([([2, 3], [0, 1])], 2, 2, 0.8)["auc"] is None

    def largas(raiz):                                         # the single notes on the 5th string's low frets: long ones
        for n in raiz.iter("note"):
            if int(n.get("fret")) + [40, 45, 50, 55, 59, 64][int(n.get("string"))] < 50:
                n.set("sustain", "0.700")
    with banco_temporal(M2_CANCIONES=1) as datos:
        banco_guitarra_m(datos, largas)
        texto, d = etapa_m(datos, "m2", "dev")
        assert d["passes"] and d["auc"] == 1.0 and "SEPARATES" in texto, texto
        texto, v = etapa_m(datos, "m2", "validation")
        assert v["confirmed"] is True and "Hidden" not in texto + json.dumps(v), texto
        b.M2_CANCIONES = 5
        texto, d = etapa_m(datos, "m2", "dev")
        assert d["auc"] is None and not d["passes"] and "CAN'T BE READ" in texto, texto


def prueba_m5_palm_mute():
    """M5: the decay and the brightness of the stem, on a made one where the muted notes die sooner and sound duller."""
    import numpy as np
    import soundfile as sf
    sr = 22050
    t = np.arange(int(0.15 * sr)) / sr
    abierta = 0.2 * (np.sin(2 * np.pi * 110 * t) + np.sin(2 * np.pi * 3000 * t))
    muda = 0.4 * np.sin(2 * np.pi * 110 * t) * np.exp(-t / 0.015)
    s = b.senales_m5(np.concatenate([muda, abierta]), sr, [0.0, 0.15, 0.29])
    assert s[0, 0] > s[1, 0] + 6 and s[0, 1] > s[1, 1] + 500 and np.isnan(s[2]).all(), s

    def mudas(raiz):
        for n in raiz.iter("note"):
            if int(n.get("fret")) + [40, 45, 50, 55, 59, 64][int(n.get("string"))] < 50:
                n.set("palmMute", "1")
    with banco_temporal(M5_CANCIONES=1, M5_MIN=5) as datos:
        banco_guitarra_m(datos, mudas)
        (datos / "stems").mkdir()
        for nombre in ("Band - Tune", "Group - Hidden"):
            notas = b.notas_escritas(datos / "extracted" / nombre / "combo_RS2.xml", 0.0)
            y = np.zeros(int((notas[-1][0] + 1) * sr))
            for x, pm in {round(n[0], 3): n[5] for n in notas}.items():
                y[int(x * sr):int(x * sr) + len(t)] = muda if pm else abierta
            sf.write(str(datos / "stems" / f"{b.nombre_archivo(nombre)}_guitar-g6s.flac"), y, sr, format="FLAC")
        texto, d = etapa_m(datos, "m5", "dev")
        assert d["passes"] and all(x["separates"] for x in d["signals"].values()), texto
        texto, v = etapa_m(datos, "m5", "validation")
        assert v["confirmed"] == {"decay": True, "brightness": True} and "Hidden" not in texto + json.dumps(v), texto


def prueba_n1_causas_posicion():
    """N1: each note in another place goes to one cause, and they add up. By hand, then the stage end to end."""
    nota = lambda t, p, s, f: (t, p, s, f, 0.0, False)
    of = [nota(1.0, 45, 1, 0), nota(2.0, 45, 0, 5), nota(3.0, 50, 1, 5), nota(3.0, 57, 2, 7), nota(4.0, 50, 2, 0), nota(5.0, 52, 2, 2)]
    otra = [nota(2.001, 45, 1, 0)]
    nu = [nota(1.0, 45, 1, 0), nota(2.0, 45, 1, 0), nota(3.0, 50, 2, 0), nota(3.0, 57, 3, 2), nota(4.0, 50, 1, 5)]
    q = b.causas_n1([of, otra], nu, True)
    assert q == {"found": 5, "same": 1, "tuning": [0, 0, 0], "arrangement": [1, 1, 0], "chord": [2, 2, 0], "single": [1, 0, 1]}, q
    q = b.causas_n1([of, otra], nu, False)
    assert q["tuning"] == [4, 3, 1] and q["chord"][0] == 0, q
    r = b.resumen_n1([q, q])
    assert r["found"] - r["same"] == sum(v["notes"] for v in r["causes"].values()) == 8 and r["largest"] == "tuning", r

    def mueve(raiz):                                          # the official single notes, on the string below
        for n in raiz.iter("note"):
            s, f = int(n.get("string")), int(n.get("fret"))
            if s > 0 and s != 4:
                n.set("string", str(s - 1))
                n.set("fret", str(f + 5))
    with banco_temporal() as datos:
        banco_guitarra_m(datos, mueve)
        texto, d = etapa_m(datos, "n1", "dev")
        assert d["largest"] == "single" and d["causes"]["single"]["notes"] == d["found"] - d["same"] > 0, texto
        assert d["causes"]["single"]["higher"] == d["causes"]["single"]["notes"] and d["passes"], texto
        texto, v = etapa_m(datos, "n1", "validation")
        assert v["clear"] == "single" and "Hidden" not in texto + json.dumps(v), texto


def prueba_n3_notas_perdidas():
    """N3: the step that takes each heard note away. By hand, then the stage end to end."""
    g = "clean_electric_guitar"
    oidas = [(1.0, 1.1, 40, g), (1.0, 1.1, 43, g),             # two notes, a third apart: the low one goes (doubles)
             (2.0, 2.1, 30, g),                                # an octave up
             (3.0, 3.1, 40, g), (3.0, 3.1, 47, g), (3.0, 3.1, 53, g),        # its shape lacks the 53
             (4.0, 4.1, 40, g), (4.0, 4.1, 46, g), (4.0, 4.1, 51, g),        # nothing is written
             (5.0, 5.1, 45, g), (5.0, 5.1, 52, g), (5.0, 5.1, 57, g),        # joined to an E
             (6.0, 6.1, 50, g), (6.03, 6.1, 57, g), (6.03, 6.1, 62, g),      # the 57, at 6.0 now, is far from 6.06
             (9.0, 9.1, 50, g)]                                # after the end
    nota = lambda t, p: (t, p, 0, 0, 0.0, False)
    escritas = [nota(*x) for x in ((1.0, 43), (2.0, 42), (3.0, 40), (3.0, 47), (3.0, 52), (5.0, 40), (5.0, 47), (5.0, 52),
                                   (6.0, 50), (6.0, 57), (6.0, 62))]
    sin_unir = [n for n in escritas if n[0] != 5.0] + [nota(5.0, p) for p in (45, 52, 57)]
    of = [nota(*x) for x in ((1.0, 40), (1.0, 43), (3.0, 53), (5.0, 45), (6.06, 57), (3.0, 52))]
    q = b.pasos_n3(c, [of], oidas, escritas, sin_unir, 0.0, 8.0)
    assert (q["right"], q["false"]) == (5, 11), q
    assert {k: q[k] for k in b.N3_PASOS} == {"grouping": [1, 0], "doubles": [1, 0], "joined": [1, 1], "no shape": [0, 3],
                                             "shape": [1, 0], "octave": [0, 1], "other": [0, 1]}, q
    assert (q["added_right"], q["added_false"]) == (1, 3), q
    with banco_temporal() as datos:
        banco_guitarra_m(datos)
        texto, d = etapa_m(datos, "n3", "dev")
        assert d["lost"] == sum(v["right"] for v in d["steps"].values()) <= d["right"] and d["right"] > 50, texto
        texto, v = etapa_m(datos, "n3", "validation")
        assert "Hidden" not in texto + json.dumps(v) and isinstance(v["candidates"], list), texto


def prueba_n5_afinacion():
    """N5: each song with another tuning goes to one cause, and the official tuning's ceiling. By hand, then end to end."""
    mi, re6 = [0] * 6, [-2, 0, 0, 0, 0, 0]
    assert b.suenan([0, 0], -100) == b.suenan([-1, -1], 0) == [-1, -1]
    casos = [("cents", mi, mi, [0] * 4, [0] * 4, []), ("guitar own", mi, re6, [0] * 4, [0] * 4, []),
             ("unplayed", mi, re6, [0] * 4, re6[:4], [-1] * 3 + [5] * 50), ("missed", mi, re6, [0] * 4, re6[:4], [-1] * 4 + [5] * 50),
             ("unplayed", mi, re6, [0] * 4, re6[:4], [-1] * 9 + [5] * 991), ("too low", re6, mi, re6[:4], [0] * 4, []),
             ("upper", mi, [0, -1, 0, 0, 0, 0], [0] * 4, [0, -1, 0, 0], [])]
    for causa, *x in casos:
        assert b.causa_n5(*x) == causa, (causa, x, b.causa_n5(*x))

    def baja(raiz):                                            # the same sound with the low string two semitones down
        s0 = int(raiz.find("tuning").get("string0"))
        raiz.find("tuning").set("string0", str(s0 - 2))
        for n in raiz.iter():
            if n.tag in ("note", "chordNote") and n.get("string") == "0":
                n.set("fret", str(int(n.get("fret")) + 2))
            if n.tag == "chordTemplate" and int(n.get("fret0", -1)) >= 0:
                n.set("fret0", str(int(n.get("fret0")) + 2))
    copiada = c.afinacion_guitarra
    with banco_temporal() as datos:
        banco_guitarra_m(datos, baja)
        texto, d = etapa_m(datos, "n5", "dev")
        assert d["wrong"] == 1 and sum(v["songs"] for v in d["causes"].values()) == 1 and "Band - Tune" in texto, texto
        assert d["cases"][0]["official"][0] == d["cases"][0]["ours"][0] - 2 and set(d["position"]) == {"now", "official"}, d
        texto, v = etapa_m(datos, "n5", "validation")
        assert sum(v["both"].values()) == 2 and v["clear"] and "Hidden" not in texto + json.dumps(v), texto
    with banco_temporal() as datos:
        banco_guitarra_m(datos)
        texto, d = etapa_m(datos, "n5", "dev")
        assert d["wrong"] == 0 and d["position"] == {"now": 1.0, "official": 1.0} and c.afinacion_guitarra is copiada, texto


def prueba_p_afinacion_bajo():
    """P1 to P3: the split, where the right tuning gets lost, and the stages end to end with a song of datos/rs1."""
    import argparse
    canciones = {f"n{k:02}": [0, 0, 0, 0, 0, 0] for k in range(40)} | {f"o{k}": [-2, 0, 0, 0, 0, 0] for k in range(9)}
    g = b.repartir_p1(canciones)
    assert g == b.repartir_p1(dict(reversed(canciones.items()))) and len(g) == 49
    assert sorted(sum(v == "decide" and k[0] == t for k, v in g.items()) for t in "no") == [5, 20], g
    af = {"candidatas": [{"afinacion": "E estándar"}], "notas_mas_graves_pyin": {"D1": 2, "E1": 40}, "notas_mas_graves_finales": {}}
    cero, re = [0] * 4, [-2, 0, 0, 0]
    assert b.causa_p3(c, af, cero, re) == "few"
    assert b.causa_p3(c, {**af, "notas_mas_graves_pyin": {"E1": 40}}, cero, re) == "not heard"
    assert b.causa_p3(c, {**af, "candidatas": [{"afinacion": "E estándar"}, {"afinacion": "Drop D"}]}, cero, re) == "lost"
    assert b.causa_p3(c, af, cero, [-2, -2, 0, 0]) == "not listed"
    assert b.causa_p3(c, af, [-3, -3, -3, -3], cero) == "lost" and b.causa_p3(c, af, re, [-1] * 4) == "other"

    def ref(raiz, nombre, tuning):
        (raiz / "references").mkdir(parents=True, exist_ok=True)
        notas = [{"string": 0, "fret": 0}] * 20 + [{"string": 1, "fret": 3}] * 80
        (raiz / "references" / f"{nombre}.json").write_text(json.dumps(
            {"song": nombre, "folder": nombre, "dlc_key": nombre, "tuning": tuning, "cents": 0, "notes": notas}), encoding="utf-8")

    with banco_temporal() as datos:
        for raiz, run, nombre, tuning in ((datos, "0.9.3-b2", "Band - Tune", [0] * 6), (datos / "validation", None, "Group - Hidden", [0] * 6),
                                          (datos / "rs1", "p2", "New - Low", [-2, 0, 0, 0, 0, 0]), (datos / "rs1", "p2", "New - Secret", [0] * 6)):
            ref(raiz, nombre, tuning)
            shutil.copytree(FIXTURE, (raiz if run else datos) / "outputs" / (run or "0.9.3-b2") / nombre)
        (datos / "rs1" / "split.json").write_text(json.dumps({"New - Low": "decide", "New - Secret": "confirm"}), encoding="utf-8")

        def etapa(etapa, grupo):
            texto = io.StringIO()
            with contextlib.redirect_stdout(texto):
                b.cmd_tuning(argparse.Namespace(stage=etapa, group=grupo, run="0.9.3-b2", new_run="p2", label=None))
            f = datos / "results" / (etapa + ("" if grupo == "decide" else "-confirm") + ".json")
            return texto.getvalue(), json.loads(f.read_text(encoding="utf-8"))[etapa]
        texto, d = etapa("p2", "decide")
        assert (d["songs_n"], d["wrong"], d["new"]["how"], d["goes_on"]) == (2, 1, {"missed": 1}, False) and "New - Low" in texto, texto
        texto, d = etapa("p2", "confirm")
        assert (d["songs_n"], d["wrong"]) == (2, 0) and "Hidden" not in texto + json.dumps(d) and "Secret" not in texto + json.dumps(d), texto
        texto, d = etapa("p3", "decide")
        assert d["clear"] == "not heard" and d["left_out"] == [], texto


def prueba_b2_afinacion_muscriptor():
    """B2: MuScriptor's bass with the tuning its own notes choose, end to end on a bench made from the fixture: the official
    bass plays a low D our tuning doesn't reach, and MuScriptor hears it. Validation isn't measured before development."""
    import numpy as np
    with banco_temporal(B2_PUERTA={"dev": {"right": 2, "spoiled": 0}, "validation": {"right": 1, "spoiled": 0}}) as datos:
        _, x, diag = b.carpeta_cancion(FIXTURE)
        an = json.loads((FIXTURE / "analisis.json").read_text(encoding="utf-8"))
        rejilla = np.array(an["completo"]) - an["pad"]
        re = [26, 33, 38, 43]                                    # Drop D
        assert list(an["cuerdas"]) == [28, 33, 38, 43]
        q = [[n[0], n[1], 26 if k % 3 == 0 else max(n[2], 28)] for k, n in enumerate(an["tab"])]
        dedos = c.digitar(q, re[::-1], (diag.get("afinacion") or {}).get("digitacion") or "classic")[0]
        oficial = [{"t": round(c.tiempo_de_slot(rejilla, s0), 4), "midi": p, "string": 4 - cu, "fret": f, "techniques": []}
                   for s0, _, p, cu, f in dedos]
        ev = []
        for n in oficial:
            ev += [{"type": "start", "index": len(ev), "start_time": n["t"], "pitch": n["midi"], "instrument": "electric_bass"},
                   {"type": "end", "start_event_index": len(ev), "end_time": n["t"] + 0.1}]
        compases = b.leer_xml(x, an["pad"])[1]
        casos = ((datos, "Band - Low 0", ev, [-2, 0, 0, 0]), (datos, "Band - Low 1", ev, [-2, 0, 0, 0]),
                 (datos, "Band - No bass", [], [0] * 4), (datos / "validation", "Group - Hidden", ev, [-2, 0, 0, 0]))
        for raiz, nombre, eventos, afinacion in casos:
            shutil.copytree(FIXTURE, datos / "outputs" / "run1" / nombre)
            (raiz / "references").mkdir(parents=True, exist_ok=True)
            (raiz / "references" / f"{nombre}.json").write_text(json.dumps(
                {"song": nombre, "folder": nombre, "dlc_key": nombre, "cents": 0.0, "notes": oficial, "bars": compases,
                 "tuning": afinacion}), encoding="utf-8")
            f = datos / "guitar" / "muscriptor-small" / b.nombre_archivo(nombre) / "mix.json"
            f.parent.mkdir(parents=True)
            f.write_text(json.dumps(eventos), encoding="utf-8")
        a = {"run": "run1"}
        try:
            etapa_m(datos, "b2", "validation", **a)
            raise AssertionError("validation was measured before development")
        except FileNotFoundError:
            pass
        texto, d = etapa_m(datos, "b2", "dev", **a)
        assert (d["songs_n"], d["changed"], d["put_right"], d["spoiled"], d["passes"]) == (3, 2, 2, 0, True), texto
        assert [f["few_notes"] for f in d["per_song"]] == [False, False, True] and d["per_song"][0]["tuning"]["new"] == [-2, 0, 0, 0], d
        assert d["per_song"][0]["new"]["score"] == 100.0 > d["per_song"][0]["now"]["score"] and d["score_interval"][0] >= 0, d
        assert d["per_song"][2]["new"] == d["per_song"][2]["now"], d
        texto, v = etapa_m(datos, "b2", "validation", **a)
        assert v["confirmed"] is True and v["put_right"] == 1 and "Hidden" not in texto + json.dumps(v), texto


def prueba_g1_guitarra_con_esa_afinacion():
    """G1: only with B2 confirmed; the guitar copies the tuning MuScriptor's bass chooses, and nothing else changes."""
    copiada, elegir = c.afinacion_guitarra, b.afinacion_b2
    with banco_temporal() as datos:
        banco_guitarra_m(datos)
        try:
            etapa_m(datos, "g1", "dev")
            raise AssertionError("G1 was measured without B2")
        except SystemExit:
            pass
        (datos / "results").mkdir(exist_ok=True)
        (datos / "results" / "b2-validation.json").write_text('{"b2": {"confirmed": true}}', encoding="utf-8")
        texto, d = etapa_m(datos, "g1", "dev")                   # no bass heard: the same tuning, the same guitar
        assert d["changed"] == 0 and d["now"] == d["new"] and d["passes"] is True, texto
        try:
            b.afinacion_b2 = lambda *x: (None, None, [26, 33, 38, 43])
            texto, d = etapa_m(datos, "g1", "dev")
        finally:
            b.afinacion_b2 = elegir
        assert d["changed"] == 1 and d["new"]["m0"]["position"] < d["now"]["m0"]["position"] and d["passes"] is False, texto
        assert c.afinacion_guitarra is copiada


def prueba_g2_guitarra_sencilla():
    """G2: which strokes stay (chords on the strong beats only), by hand, and the stage end to end."""
    beats = [float(x) for x in range(12)]                        # bars of 4 from 0, and one of 3 from 8
    g = "clean_electric_guitar"
    ac = lambda t, *ps, i=g: [(t + 0.01 * k, t + 0.5, p, i) for k, p in enumerate(ps)]
    queda = (ac(0.0, 40, 47, 52) + ac(2.1, 45, 52) + ac(3.9, 45, 57) + ac(8.0, 40, 44, 47))
    fuera = (ac(1.0, 40, 47, 52) + ac(2.0 - 0.2, 40, 47, 52) + ac(4.12, 40, 47, 52) + ac(5.0, 45, 52) + ac(6.0, 45, 49)
             + ac(6.02 + 0.1, 50) + ac(9.0, 40, 47) + ac(10.0, 40, 47, 52) + ac(0.0, 28, 35, i="electric_bass"))
    assert b.notas_g2(c, queda + fuera, beats, [0.0, 4.0, 8.0, 11.0]) == sorted(queda)
    with banco_temporal() as datos:
        banco_guitarra_m(datos)
        texto, d = etapa_m(datos, "g2", "dev")
        assert d["new"]["single"] == 0 < d["now"]["single"] and 0 < d["new"]["m0"]["written"] < d["now"]["m0"]["written"], texto
        assert d["now"]["precision"] == d["new"]["precision"] == 1.0 and d["official_lost"] > 0, texto
        limite = d["new"]["ch_f"] - d["now"]["ch_f"] >= -0.02 and d["new"]["jumps_min"] <= d["now"]["jumps_min"]
        assert d["passes"] is limite and "Band - Tune" in texto, texto
        f = datos / "results" / "g2.json"
        f.write_text(json.dumps({"g2": {**d, "passes": True}}), encoding="utf-8")
        texto, v = etapa_m(datos, "g2", "validation")
        assert "confirmed" in v and "Hidden" not in texto + json.dumps(v), texto
        f.write_text(json.dumps({"g2": {**d, "passes": False}}), encoding="utf-8")
        (datos / "results" / "g2-validation.json").unlink()
        try:
            etapa_m(datos, "g2", "validation")
            raise AssertionError("validation was measured though development doesn't pass")
        except FileNotFoundError:
            pass


def argparse_m(etapa, **otros):
    """The arguments of 'muscriptor --stage <etapa>'."""
    import argparse
    return argparse.Namespace(**{"run": "run1", "model": "small", "label": etapa, "stage": etapa, "set": "dev", "plan": False,
                                 "show_validation": False, "hybrid": False, "source": "mix", "baseline": "g4-e1", "ref": None,
                                 "tables": False, **otros})


def prueba_d1_dettato():
    """D1: Dettato's notes against the official ones and MuScriptor's, by hand, and the pilot end to end from made-up caches."""
    of = [[(1.0, 45, 0, 5, 0.0, False), (2.0, 50, 1, 5, 0.0, False), (3.0, 52, 1, 7, 0.0, False)], [(1.001, 45, 1, 0, 0.0, False)]]
    de = [(1.02, 1.5, 45, "electric_guitar"), (2.03, 2.5, 50, "piano"), (2.5, 2.6, 33, "electric_bass"), (4.0, 4.5, 60, "acoustic_guitar")]
    assert [n[2] for n in b.guitarra_d1("A", de)] == [45, 60] and [n[2] for n in b.guitarra_d1("B", de)] == [45, 50, 33, 60]
    assert all(b.es_guitarra_musc(n) for n in b.guitarra_d1("B", de))
    o = b.oido_d1(of, b.guitarra_d1("A", de))
    assert (o["heard"], o["heard_right"], o["official"], o["official_heard"]) == (2, 1, 3, 1) and o["delays"] == [0.02], o
    o = b.cifras_oido_d1([o, o])
    assert (o["right"], o["found"], o["f"], o["delay_ms"]) == (0.5, 0.3333, 0.4, 20.0), o
    mus = [(1.0, 1.1, 45, "g"), (2.0, 2.1, 50, "g"), (3.0, 3.1, 52, "g"), (4.0, 4.1, 60, "g"), (5.0, 5.1, 61, "g")]
    pares = b.acuerdo_d1(of, mus, de)                          # the piano's note agrees too; 52 isn't heard, 60 is but it is wrong
    assert pares == [(True, True), (True, True), (True, False), (False, True), (False, False)], pares
    puerta = {**b.D1_PUERTA, "min": 2, "songs": 1}
    with banco_temporal(D1_PUERTA=puerta):
        d = b.cifras_acuerdo_d1([pares])
        assert (d["auc"], d["separates"], d["right_now"], d["right_agreed"], d["right_lost"]) == (0.5833, False, 0.6, 0.6667, 0.3333), d
        assert b.cifras_acuerdo_d1([[(True, True)] * 4 + [(True, False)] + [(False, False)] * 3])["separates"] is True
        assert b.cifras_acuerdo_d1([[(True, True)] * 4])["auc"] is None
    ac = lambda x, y: {"A": {"auc": x, "separates": bool(x and x >= 0.8)}, "B": {"auc": y, "separates": bool(y and y >= 0.8)}}
    tot = lambda x, y, ch=0.5: {"now": {"score": 50.0, "ch_f": 0.5}, "A": {"score": x, "ch_f": ch}, "B": {"score": y, "ch_f": 0.5}}
    d = b.decidir_d1(tot(53.0, 40.0), ac(None, 0.7))
    assert d == {"alone": {"variant": "A", "passes": True}, "double": {"variant": "B", "passes": False}, "passes": True}, d
    assert not b.decidir_d1(tot(52.9, 52.9), ac(0.7, 0.7))["passes"] and b.decidir_d1(tot(1, 1), ac(0.8, 0.8))["double"]["variant"] == "A"
    assert not b.decidir_d1(tot(60.0, 55.0, ch=0.48), ac(0.7, 0.7))["passes"]      # the best one fails its chords: the other isn't tried
    with banco_temporal(D1_CANCIONES=("Band - Tune",), D1_PUERTA=puerta) as datos:
        banco_guitarra_m(datos)
        mus = b.notas_muscriptor(None, datos / "guitar" / "muscriptor-small" / "Band - Tune" / "mix.json", "small")

        def guardar(v, notas):
            f = b.cache_d1(v, "Band - Tune")
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps({"version": b.DETTATO_VERSION, "notes": notas}), encoding="utf-8")
        texto = io.StringIO()
        with contextlib.redirect_stdout(texto):
            assert b.cmd_muscriptor_d1(argparse_m("d1", plan=True)) is None
        assert "2 transcriptions missing" in texto.getvalue(), texto.getvalue()
        guardar("A", [[t0, t1, p, 90, "electric_guitar"] for t0, t1, p, _ in mus])
        guardar("B", [[t0, t1, p, 90, "piano"] for t0, t1, p, _ in mus[::2]])
        texto, d = etapa_m(datos, "d1", "dev")
        assert d["totals"]["A"] == d["totals"]["now"] and d["heard"]["A"]["right"] == d["heard"]["now"]["right"] == 1.0, texto
        assert d["totals"]["B"]["score"] < d["totals"]["A"]["score"] and d["double"]["B"]["right_lost"] > 0.4, texto
        assert not d["passes"] and "Dettato closes" in texto, texto
        guardar("A", [[t0, t1, p, 90, "piano"] for t0, t1, p, _ in mus])         # no guitar track at all: it scores 0
        texto, d = etapa_m(datos, "d1", "dev")
        assert d["totals"]["A"]["score"] == 0 and d["heard"]["A"]["heard"] == 0 and d["double"]["A"]["agreed"] == len(mus), texto
        try:
            etapa_m(datos, "d1", "validation")
            raise AssertionError("the pilot was measured in validation")
        except FileNotFoundError:
            pass


def prueba_r1_riley():
    """R1: D1's pilot with Riley's guitar, one variant, end to end from made-up caches; another model's cache isn't read."""
    ac, tot = {"R": {"auc": 0.8, "separates": True}}, {"now": {"score": 50.0, "ch_f": 0.5}, "R": {"score": 52.9, "ch_f": 0.5}}
    d = b.decidir_d1(tot, ac)
    assert d == {"alone": {"variant": "R", "passes": False}, "double": {"variant": "R", "passes": True}, "passes": True}, d
    with banco_temporal(D1_CANCIONES=("Band - Tune",), D1_PUERTA={**b.D1_PUERTA, "min": 2, "songs": 1}) as datos:
        banco_guitarra_m(datos)
        mus = b.notas_muscriptor(None, datos / "guitar" / "muscriptor-small" / "Band - Tune" / "mix.json", "small")
        texto = io.StringIO()
        with contextlib.redirect_stdout(texto):
            assert b.cmd_muscriptor_r1(argparse_m("r1", plan=True)) is None
        assert "R1, 1 songs, Riley on CPU; 1 transcriptions missing" in texto.getvalue(), texto.getvalue()
        f = b.cache_r1("R", "Band - Tune")
        f.parent.mkdir(parents=True, exist_ok=True)
        d = {"version": b.RILEY_SHA256, "notes": [[t0, t1, p, 90, "guitar"] for t0, t1, p, _ in mus[::2]]}
        f.write_text(json.dumps(d), encoding="utf-8")
        texto, r = etapa_m(datos, "r1", "dev")
        assert r["totals"]["R"]["score"] < r["totals"]["now"]["score"] and r["double"]["R"]["right_lost"] > 0.4, texto
        assert not r["passes"] and "Riley closes" in texto and "Dettato" not in texto, texto
        try:
            etapa_m(datos, "r1", "validation")
            raise AssertionError("the pilot was measured in validation")
        except FileNotFoundError:
            pass
        f.write_text(json.dumps({**d, "version": "0" * 64}), encoding="utf-8")
        try:
            b.notas_riley(None, f)
            raise AssertionError("it read the notes of another model")
        except RuntimeError as ex:
            assert "another model" in str(ex)


def prueba_s1_guitarra_segura():
    """S1: which notes stay and the gaps, by hand, and the stage end to end: R1's songs are left out and validation asks development."""
    g, ri = "clean_electric_guitar", [(1.04, 1.5, 45, "guitar"), (2.06, 2.5, 50, "guitar"), (3.0, 3.5, 28, "guitar")]
    mus = [(1.0, 1.5, 45, g), (1.0, 1.5, 57, g), (2.0, 2.5, 50, g), (3.0, 3.5, 28, "electric_bass")]
    assert b.notas_s1(mus, ri) == mus[:1] and b.notas_s1(mus, []) == []
    of = [[(1.0, 45), (3.0, 45), (3.1, 50)], [(1.0, 45), (9.0, 45)]]
    assert b.huecos_s1(of, mus[:1]) == (2, 4) and b.huecos_s1(of, []) == (4, 4)
    with banco_temporal() as datos:
        banco_guitarra_m(datos)

        def riley(parte):
            for r in sorted((datos / "guitar" / "muscriptor-small").glob("*/mix.json")):
                f = b.cache_r1("R", r.parent.name)
                f.parent.mkdir(parents=True, exist_ok=True)
                notas = [[t0, t1, p, 90, "guitar"] for t0, t1, p, _ in b.notas_muscriptor(None, r, "small")[::parte]]
                f.write_text(json.dumps({"version": b.RILEY_SHA256, "notes": notas}), encoding="utf-8")
        riley(1)
        texto, d = etapa_m(datos, "s1", "dev")
        assert d["new"] == d["now"] and d["official_lost"] == 0 and d["passes"] is True, texto
        texto, v = etapa_m(datos, "s1", "validation")
        assert v["passes"] is False and v["confirmed"] is False and "Hidden" not in texto + json.dumps(v), texto
        riley(2)
        texto, d = etapa_m(datos, "s1", "dev")
        assert d["new"]["m0"]["written"] < d["now"]["m0"]["written"] and d["official_lost"] > 0, texto
        assert d["passes"] is (d["new"]["ch_f"] - d["now"]["ch_f"] >= -0.02 and d["new"]["jumps_min"] <= d["now"]["jumps_min"]), texto
        (datos / "results" / "s1.json").write_text(json.dumps({"s1": {**d, "passes": False}}), encoding="utf-8")
        (datos / "results" / "s1-validation.json").unlink()
        try:
            etapa_m(datos, "s1", "validation")
            raise AssertionError("validation was measured though development doesn't pass")
        except FileNotFoundError:
            pass


def banco_bajo_q(datos, oficial, musc, casos, run="run1"):
    """A bench made in datos for the bass stages: the fixture as the bench run of each (root, song), with the official bass notes
    [[start slot, end slot, MIDI]] and MuScriptor's (the same, played 0.01 s late)."""
    import numpy as np
    _, x, diag = b.carpeta_cancion(FIXTURE)
    an = json.loads((FIXTURE / "analisis.json").read_text(encoding="utf-8"))
    rejilla = np.array(an["completo"]) - an["pad"]
    t = lambda s: c.tiempo_de_slot(rejilla, s)
    dedos = c.digitar(oficial, list(reversed(an["cuerdas"])), (diag.get("afinacion") or {}).get("digitacion") or "classic")[0]
    notas = [{"t": round(t(s0), 4), "midi": p, "string": 4 - cu, "fret": f, "techniques": []} for s0, _, p, cu, f in dedos]
    ev = []
    for s0, s1, p in musc:
        ev += [{"type": "start", "index": len(ev), "start_time": t(s0) + 0.01, "pitch": p, "instrument": "electric_bass"},
               {"type": "end", "start_event_index": len(ev), "end_time": t(s1)}]
    for raiz, nombre in casos:
        shutil.copytree(FIXTURE, datos / "outputs" / run / nombre)
        (raiz / "references").mkdir(parents=True, exist_ok=True)
        (raiz / "references" / f"{nombre}.json").write_text(json.dumps(
            {"song": nombre, "folder": nombre, "dlc_key": nombre, "cents": 0.0, "notes": notas, "bars": b.leer_xml(x, an["pad"])[1],
             "tuning": [0, 0, 0, 0]}), encoding="utf-8")
        f = datos / "guitar" / "muscriptor-small" / b.nombre_archivo(nombre) / "mix.json"
        f.parent.mkdir(parents=True)
        f.write_text(json.dumps(ev), encoding="utf-8")


def prueba_q1_dos_oidos():
    """Q1: the silences, V5's line and its counts by hand, and the stage end to end: MuScriptor goes quiet in the middle of the song and our
    notes are the official ones (it passes, validation confirms) or wrong there (it doesn't, and validation isn't measured)."""
    import numpy as np
    rejilla = np.arange(-4.0, 25.0)                          # the count-in bar and 24 beats of 1 s
    q = [[20, 24, 40], [40, 42, 41], [57, 60, 42]]           # quiet: 0-5, 6-10, 10.5-14.25, 15-24
    assert b.silencios_q1(q, rejilla) == [(0, 20), (24, 40), (60, 96)] and b.silencios_q1([], rejilla) == [(0, 96)]
    nuestras = [[2, 4, 30], [22, 26, 31], [24, 50, 32], [44, 46, 33], [95, 96, 34]]
    assert b.dos_oidos_q1(q, nuestras, rejilla) == ([[2, 4, 30], [20, 24, 40], [24, 40, 32], [40, 42, 41], [57, 60, 42], [95, 96, 34]],
                                                    {2, 24, 95})
    n = lambda t, p: {"t": float(t), "midi": p, "techniques": []}
    ref = {"notes": [n(10, 40), n(14, 41), n(15, 42), n(20, 43)]}
    v4, mas = [n(10, 40), n(20, 43)], [n(14, 41), n(15.01, 50), n(30, 41)]
    assert b.cuentas_q1(ref, v4, v4 + mas, [14.0, 15.01, 30.0], 0.0) == {
        "official": 4, "gap": 2, "gap_after": 0, "recovered": 1, "filled": 2, "filled_right": 1, "filled_outside": 1}
    an = json.loads((FIXTURE / "analisis.json").read_text(encoding="utf-8"))
    nuestro = [[int(x) for x in m[:3]] for m in an["tab"]]
    s0, s1 = nuestro[0][0], nuestro[-1][0]
    a, z = s0 + (s1 - s0) // 3, s0 + 2 * (s1 - s0) // 3
    musc = [m for m in nuestro if not a <= m[0] < z]
    for bien in (True, False):
        with banco_temporal() as datos:
            oficial = [[m[0], m[1], m[2] + (0 if bien or not a <= m[0] < z else 1)] for m in nuestro]
            banco_bajo_q(datos, oficial, musc, [(datos, "Band - Tune"), (datos / "validation", "Group - Hidden")])
            texto, d = etapa_m(datos, "q1", "dev")
            assert d["judge"] and d["counts"]["gap"] > 0 and d["counts"]["filled"] > 0, texto
            assert d["passes"] is bien and (d["recovered"], d["right"]) == ((1.0, 1.0) if bien else (0.0, 0.0)), texto
            if bien:
                texto, v = etapa_m(datos, "q1", "validation")
                assert v["confirmed"] is True and "Hidden" not in texto + json.dumps(v), texto
            else:
                try:
                    etapa_m(datos, "q1", "validation")
                    raise AssertionError("validation was measured though development doesn't pass")
                except FileNotFoundError:
                    pass
    with banco_temporal() as datos:                          # MuScriptor hears everything: nobody can judge, and the output is counted
        banco_bajo_q(datos, nuestro, nuestro, [(datos, "Band - Tune")])
        for nombre, notas in (("One", musc), ("Two", nuestro)):
            shutil.copytree(FIXTURE, datos / "mine" / nombre)
            t = lambda s: c.tiempo_de_slot(np.array(an["completo"]), s)
            ev = []
            for x0, x1, p in notas:
                ev += [{"type": "start", "index": len(ev), "start_time": t(x0), "pitch": p, "instrument": "electric_bass"},
                       {"type": "end", "start_event_index": len(ev), "end_time": t(x1)}]
            (datos / "mine" / nombre / c.SUFIJO_MUSCRIPTOR).write_text(json.dumps(ev), encoding="utf-8")
        texto, d = etapa_m(datos, "q1", "dev", output=str(datos / "mine"))
        assert d["judge"] is False and d["passes"] is False and "NO JUDGE" in texto, texto
        assert (d["own_output"]["songs"], d["own_output"]["with_gaps"]) == (2, 1), d["own_output"]


def prueba_q15_filobass():
    """Q15: FiloBass agrees with our right notes (it passes) or with any of them (it doesn't), from made-up caches; another model's
    cache isn't read, and validation isn't measured."""
    an = json.loads((FIXTURE / "analisis.json").read_text(encoding="utf-8"))
    nuestro = [[int(x) for x in m[:3]] for m in an["tab"]]
    oficial = [[s0, s1, p + (1 if k % 3 == 0 else 0)] for k, (s0, s1, p) in enumerate(nuestro)]      # one in three of ours is wrong
    for oye, pasa in ((lambda k: k % 3 != 0, True), (lambda k: k % 2 == 0, False)):
        with banco_temporal(D1_CANCIONES=("Band - Tune",), D1_PUERTA={**b.D1_PUERTA, "songs": 1}) as datos:
            banco_bajo_q(datos, oficial, nuestro, [(datos, "Band - Tune")])
            f = datos / "guitar" / "filobass" / "Band - Tune" / "bass.json"
            f.parent.mkdir(parents=True)
            mus = b.notas_muscriptor(None, datos / "guitar" / "muscriptor-small" / "Band - Tune" / "mix.json", "small")
            d = {"version": b.FILOBASS_SHA256, "notes": [[n[0], n[1], n[2], 90, "bass"] for k, n in enumerate(mus) if oye(k)]}
            f.write_text(json.dumps(d), encoding="utf-8")
            texto, r = etapa_m(datos, "q15", "dev")
            assert r["passes"] is pasa and ("-> PASSES" in texto) is pasa, texto
            assert abs(r["double"]["right_now"] - 2 / 3) < 0.02, texto
            assert r["double"]["auc"] == 1.0 and r["double"]["right_lost"] == 0 if pasa else 0.4 < r["double"]["auc"] < 0.6, texto
            assert r["per_song"][0]["filobass_right"] > 0
            f.write_text(json.dumps({**d, "version": b.RILEY_SHA256}), encoding="utf-8")
            try:
                etapa_m(datos, "q15", "dev")
                raise AssertionError("it read the notes of another model")
            except RuntimeError as ex:
                assert "another model" in str(ex)


def prueba_q16_guitab():
    """Q16: the strings chosen by hand, then the stage end to end from made-up probabilities: an official chart played elsewhere on the neck, and
    Guitab hears it there (it passes) or nowhere (everything stays as the program puts it). The pitches never change."""
    import numpy as np
    ab = list(c.GUITARRA_ABIERTAS)
    v = np.full((6, 20), np.log(1e-6))
    assert b.elegir_cuerdas([-1, 0, 2, 2, -1, -1], ab, v) == [-1, 0, 2, 2, -1, -1]                       # a tie: the program's
    v[0][5], v[1][7], v[2][7] = -0.1, -0.2, -0.3
    assert b.elegir_cuerdas([-1, 0, 2, 2, -1, -1], ab, v) == [5, 7, 7, -1, -1, -1]
    assert b.elegir_cuerdas([-1, -1, -1, 5, -1, -1], ab, v)[3] == 5                                      # no string is heard for 60

    def arriba(raiz):                                        # every single note one string down, 5 frets up when it fits
        for n in raiz.iter("note"):
            s, f = int(n.get("string")), int(n.get("fret"))
            if s > 0 and f + ab[s] - ab[s - 1] <= 19:
                n.set("string", str(s - 1)); n.set("fret", str(f + ab[s] - ab[s - 1]))
    for oye in (True, False):
        with banco_temporal() as datos:
            solas = lambda beats: [n for k, x in enumerate(beats[:-2]) for n in ([(x, 0.1, p) for p in (40, 47, 52, 56, 59, 64)] if k % 16 < 2 else
                                                                                 [(x, 0.1, 57 + k % 3)])]
            banco_guitarra_m(datos, oficial=arriba, notas_de=solas)
            fps, tab = 86.0, np.full((86 * 400, 6, 21), 1e-6, np.float16)
            if oye:
                for t, _, s, f, *_ in b.notas_escritas(datos / "extracted" / "Band - Tune" / "combo_RS2.xml", 0.0):
                    tab[int(t * fps) - 1:int(t * fps) + 8, s, f + 1] = 0.9
            d = datos / "guitar" / "guitab-e25"
            d.mkdir(parents=True)
            np.savez_compressed(d / "Band - Tune.npz", tab=tab, fps=fps, version=b.GUITAB_SHA256)
            original = c.eventos_guitarra_muscriptor
            texto, r = etapa_m(datos, "q16", "dev")
            assert c.eventos_guitarra_muscriptor is original
            antes, ahora = r["totals"]["now"], r["totals"]["guitab"]
            assert antes["m0"]["position"] < 0.72 and ahora["ch_f"] == antes["ch_f"] and ahora["m0"]["found"] == antes["m0"]["found"], texto
            assert r["passes"] is oye and (ahora["m0"]["position"] > 0.95 if oye else ahora["m0"] == antes["m0"]), texto
            np.savez_compressed(d / "Band - Tune.npz", tab=tab[:5], fps=fps, version="0" * 64)
            try:
                etapa_m(datos, "q16", "dev")
                raise AssertionError("it read another model's probabilities")
            except RuntimeError as ex:
                assert "another model" in str(ex)


def banco_grupos(datos, canciones):
    """A bench made in datos with P1's groups: canciones = [(group, new?, song, its pick index, official pick?)]; every song is the fixture."""
    an = json.loads((FIXTURE / "analisis.json").read_text(encoding="utf-8"))
    reparto = {}
    for grupo, nueva, nombre, indice, pua in canciones:
        raiz = datos / "rs1" if nueva else datos if grupo == "decide" else datos / "validation"
        base = datos / "rs1" if nueva else datos
        carpeta = base / "outputs" / ("p2" if nueva else "0.9.3-b2") / nombre
        shutil.copytree(FIXTURE, carpeta)
        (carpeta / "analisis.json").write_text(json.dumps({**an, "indice_pua": indice}), encoding="utf-8")
        (raiz / "references").mkdir(parents=True, exist_ok=True)
        (raiz / "references" / f"{nombre}.json").write_text(json.dumps(
            {"song": nombre, "folder": nombre, "dlc_key": nombre, "tuning": [0] * 6, "cents": 0, "notes": []}), encoding="utf-8")
        (base / "extracted" / nombre).mkdir(parents=True, exist_ok=True)
        (base / "extracted" / nombre / "bass_RS2.xml").write_text(
            f'<song><arrangementProperties bassPick="{int(pua)}" /></song>', encoding="utf-8")
        reparto[nombre] = grupo
    (datos / "rs1").mkdir(exist_ok=True)
    (datos / "rs1" / "split.json").write_text(json.dumps(reparto), encoding="utf-8")


def etapa_learn(datos, etapa, grupo="decide", **otros):
    """Runs 'learn --stage <etapa>': (what it prints, its result)."""
    import argparse
    texto = io.StringIO()
    with contextlib.redirect_stdout(texto):
        b.cmd_learn(argparse.Namespace(**{"stage": etapa, "group": grupo, "run": "0.9.3-b2", "new_run": "p2", "label": None, **otros}))
    f = datos / "results" / (etapa + ("" if grupo == "decide" else "-confirm") + ".json")
    return texto.getvalue(), json.loads(f.read_text(encoding="utf-8"))[etapa]


def prueba_q9_pua():
    """Q9: the classes are counted first, "confirm" waits for "decide", its songs aren't named, and few songs of a class stop it."""
    grupos = lambda sube: [(g, k % 2 == 0, f"{'Secret' if g == 'confirm' else 'Band'} - {g} {k}", 5.0 + (k % 4 >= 2) * sube + k / 100, k % 4 >= 2)
                           for g in ("decide", "confirm") for k in range(8)]
    with banco_temporal(Q9_MIN=4) as datos:
        banco_grupos(datos, grupos(3.0))
        try:
            etapa_learn(datos, "q9", "confirm")
            raise AssertionError("confirm was measured before decide")
        except SystemExit:
            pass
        texto, d = etapa_learn(datos, "q9")
        assert d["classes"]["confirm"] == {"pick": 4, "fingers": 4, "left_out": 0} and d["auc"] == 1.0 and d["passes"], texto
        assert (d["right_today"], d["right_always_fingers"]) == (8, 4), d
        texto, v = etapa_learn(datos, "q9", "confirm")
        assert v["passes"] is True and "Secret" not in texto + json.dumps(v), texto
    with banco_temporal(Q9_MIN=4) as datos:
        banco_grupos(datos, grupos(-3.0))
        assert etapa_learn(datos, "q9")[1]["passes"] is False
    with banco_temporal(Q9_MIN=5) as datos:
        banco_grupos(datos, grupos(3.0))
        texto, d = etapa_learn(datos, "q9")
        assert d["decidable"] is False and "auc" not in d and "CAN'T BE DECIDED" in texto, texto


def poner_bajo_oficial(datos, dudosas_mal=True):
    """Gives every song of banco_grupos an official bass: ours without the notes of unreliable pitch (or, with dudosas_mal False, without
    one of every five, whatever they are)."""
    import numpy as np
    _, x, _ = b.carpeta_cancion(FIXTURE)
    an = json.loads((FIXTURE / "analisis.json").read_text(encoding="utf-8"))
    malos = {k["slot"] for k in json.loads((FIXTURE / "muertas.json").read_text(encoding="utf-8"))["candidatas"] if k["vivo"]}
    escritas, compases, _ = b.leer_xml(x, an["pad"])
    ts = [c.tiempo_de_slot(np.array(an["completo"]) - an["pad"], n[0]) for n in an["tab"]]
    slot = lambda t: an["tab"][int(np.argmin(np.abs(np.array(ts) - t)))][0]
    notas = [n for k, n in enumerate(escritas) if (slot(n["t"]) not in malos if dudosas_mal else k % 5)]
    for f in datos.rglob("references/*.json"):
        f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "notes": notas, "bars": compases}), encoding="utf-8")


@contextlib.contextmanager
def en_un_proceso():
    """The bench's light pools in this process, where the temporary bench is."""
    antes = os.environ.get("AUTO_CDLC_PROCESOS")
    os.environ["AUTO_CDLC_PROCESOS"] = "1"
    try:
        yield
    finally:
        os.environ.pop("AUTO_CDLC_PROCESOS") if antes is None else os.environ.__setitem__("AUTO_CDLC_PROCESOS", antes)


def prueba_q31_notas_buenas():
    """Q31: the fifteen measures of a note by hand, parts that don't share artists, and the stage end to end: when the wrong notes are the ones of
    unreliable pitch it learns it and takes them out; when they are any notes, it doesn't pass and "confirm" isn't opened."""
    try:
        import sklearn            # noqa: F401
    except ImportError:
        raise Saltada("scikit-learn isn't here")
    an = {"tab": [[0, 4, 40, 4, 12], [8, 10, 43, 3, 10], [16, 32, 40, 4, 12]], "compases": [[0, 4], [4, 4], [8, 4]]}
    m = b.medidas_q31(an, {"candidatas": [{"slot": 8, "vivo": True, "pyin_ok": 0.1, "crepe_ok": 0.4}]},
                      {"notas": [{"slot": 16, "fin": 32.0, "n20": 24.0}]}, [5.0, None, 7.0], [1.0, 2.0, 3.0], [-10.0, -20.0, -10.0])
    d = [dict(zip(b.Q31_MEDIDAS, x)) for x in m]
    assert [x["pitch_ok"] for x in d] == [1.0, 0.4, 1.0] and [x["bar_start"] for x in d] == [1.0, 0.0, 1.0]
    assert (d[1]["length"], d[1]["since"], d[1]["until"], d[1]["rest"]) == (-1.0, 1.0, 1.0, 1.0), d[1]
    assert (d[1]["jump_in"], d[1]["jump_out"], d[0]["same_near"], d[2]["decay"]) == (3.0, 3.0, 0.5, 0.5), d
    assert (d[1]["rise"], d[2]["rise"], d[1]["drums_rise"], d[1]["level"], d[2]["pitch"]) == (0.0, 7.0, 2.0, -10.0, 40.0), d
    nombres = [f"{x} - {k}" for x in ("The One", "Two", "Three", "Four", "Five", "Six") for k in range(3)] + ["One - 9"]
    partes = b.partes_q31(nombres)
    assert partes == b.partes_q31(nombres) and len(set(partes)) == 5
    assert all(len({q for n, q in zip(nombres, partes) if b.artista_de(n) == x}) == 1 for x in map(b.artista_de, nombres))
    canciones = [("decide", k % 2 == 0, f"Band{k} - Tune", 5.0, False) for k in range(5)] + [
        ("confirm", False, "Band1 - Secret", 5.0, False), ("confirm", True, "Group - Secret 2", 5.0, False)]
    for bien in (True, False):
        with banco_temporal() as datos, en_un_proceso():
            banco_grupos(datos, canciones)
            poner_bajo_oficial(datos, bien)
            texto, d = etapa_learn(datos, "q31")
            assert d["passes"] is bien and d["songs_n"] == 5, texto
            if not bien:
                try:
                    etapa_learn(datos, "q31", "confirm")
                    raise AssertionError("confirm was opened though decide doesn't pass")
                except SystemExit:
                    assert not list((datos / "learn" / "q31").glob("confirm-*"))
                continue
            assert d["auc"] == 1.0 and d["threshold"] > 0 and d["totals"]["new"]["notes_f"] == 1.0 > d["totals"]["now"]["notes_f"], texto
            texto, v = etapa_learn(datos, "q31", "confirm")
            assert v["passes"] is True and v["songs_n"] == 2 and "Secret" not in texto + json.dumps(v), texto


def prueba_q32_costes_de_la_mano():
    """Q32: the combinations and the official line by hand, and the stage end to end: an official bass fingered with other costs is learned
    (string_fret goes up and nothing else moves), and today's own fingering leaves nothing to learn."""
    try:
        import sklearn            # noqa: F401
    except ImportError:
        raise Saltada("scikit-learn isn't here")
    import numpy as np
    combos = b.combinaciones_q32(c)
    assert combos == b.combinaciones_q32(c) and len(combos) == b.Q32_N + 1 and combos[0]["MANO_AIRE"] == c.MANO_AIRE
    assert all(r[1] - 1e-9 <= d[k] <= r[2] + 1e-9 for d in combos[1:] for k, r in b.Q32_RANGOS.items())
    n = lambda t, s, f, *tec: {"t": t, "string": s, "fret": f, "midi": 28 + 5 * s + f, "techniques": list(tec)}
    q, suyas, cuerdas = b.linea_oficial_q32(c, {"tuning": [0] * 6, "notes": [n(0.0, 2, 2), n(0.0, 1, 0), n(1.0, 0, 3), n(2.0, 0, 5, "dead"),
                                                                            n(3.0, 0, 22)]})
    assert (q, suyas, cuerdas) == ([[0, 1, 33], [2, 3, 31]], [1, 0], [28, 33, 38, 43])
    an = json.loads((FIXTURE / "analisis.json").read_text(encoding="utf-8"))
    _, x, _ = b.carpeta_cancion(FIXTURE)
    rejilla, compases = np.array(an["completo"]) - an["pad"], b.leer_xml(x, an["pad"])[1]
    # an official line low on the neck with open strings, which only other costs give
    linea = [[m[0], m[1], 28 + [0, 3, 5, 7, 10, 12, 15, 17, 5, 0][k % 10]] for k, m in enumerate(an["tab"])]
    otros = {"MANO_AIRE": 0.0, "MANO_AIRE_ALTA": 0.0, "MANO_ALTURA": 0.2, "MANO_CUERDA": 0.02, "MANO_CAMBIO": 0.25}
    assert set(otros) <= set(b.Q32_RANGOS)
    hoy = {k: getattr(c, k) for k in b.Q32_RANGOS}
    canciones = [("decide", k % 2 == 0, f"Band{k} - Tune", 5.0, False) for k in range(5)] + [("confirm", True, "Group - Secret", 5.0, False)]
    for costes in (otros, {}):
        for k, v in costes.items():
            setattr(c, k, v)
        tab = c.digitar_mano(linea, [43, 38, 33, 28])[0]
        for k, v in hoy.items():
            setattr(c, k, v)
        oficial = [{"t": round(c.tiempo_de_slot(rejilla, s0), 4), "midi": p, "string": 4 - cu, "fret": f, "techniques": []}
                   for s0, _, p, cu, f in tab]
        if costes:
            assert tab != c.digitar_mano(linea, [43, 38, 33, 28])[0]
        with banco_temporal(Q32_N=40) as datos, en_un_proceso():
            banco_grupos(datos, canciones)
            for f in datos.rglob("references/*.json"):
                f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "notes": oficial, "bars": compases}), encoding="utf-8")
            for f in datos.rglob("outputs/*/*/analisis.json"):
                f.write_text(json.dumps({**json.loads(f.read_text(encoding="utf-8")), "tab": [[*m, 1, 0] for m in linea]}), encoding="utf-8")
            texto, d = etapa_learn(datos, "q32")
            assert d["passes"] is bool(costes) and d["lower"] == [] and d["totals"]["new"]["notes_f"] == 1.0, texto
            assert {k: getattr(c, k) for k in b.Q32_RANGOS} == hoy
            if costes:
                texto, v = etapa_learn(datos, "q32", "confirm")
                assert v["passes"] is True and "Secret" not in texto + json.dumps(v), texto
            else:
                assert d["change"] == 0.0 and d["official_now"] == 1.0, texto


def prueba_q33_afinacion_lineal():
    """Q33: a song's measures by hand, and the stage end to end: songs with low notes that today's rule left in E standard are put right with what
    the others teach; when the official tuning is always today's, nothing is put right and "confirm" isn't opened."""
    try:
        import sklearn            # noqa: F401
    except ImportError:
        raise Saltada("scikit-learn isn't here")
    nombres = [n for n, _, _ in c.AFINACIONES]
    an = {"tab": [[0, 2, 38, 4, 10], [4, 6, 40, 4, 12], [8, 10, 64, 1, 21], [12, 14, 28, 4, 0]], "alturas": {"0": 26}}
    m = dict(zip(nombres, b.medidas_q33(c, an, {"notas_mas_graves_pyin": {"D1": 3, "E1": 9}, "notas_mas_graves_finales": {"D1": 1, "E1": 1}})))
    e, re = (dict(zip(b.Q33_MEDIDAS, m[k])) for k in ("E estándar", "Drop D"))
    assert e["moved"] == 0.5 and re["moved"] == 0.25 and re["under_pyin"] == re["under_final"] == 0.0, (e, re)
    assert abs(e["under_pyin"] - 1.3863) < 1e-3 and abs(e["under_final"] - 0.6931) < 1e-3 and re["prior"] == 0.05 and re["open"] == 0.25, (e, re)
    nota = [("decide", k % 2 == 0, f"Band{k} - Tune", 5.0, False) for k in range(12)] + [
        ("confirm", k % 2 == 0, f"Group{k} - Secret", 5.0, False) for k in range(4)]
    for bajas in (True, False):
        with banco_temporal() as datos, en_un_proceso():
            banco_grupos(datos, nota)
            for f in datos.rglob("references/*.json"):
                baja = int(re_num(f.stem)) % 2 == 1 and bajas
                ref = json.loads(f.read_text(encoding="utf-8"))
                f.write_text(json.dumps({**ref, "tuning": [-2 if baja else 0, 0, 0, 0, 0, 0]}), encoding="utf-8")
                d = next(datos.rglob(f"outputs/*/{ref['song']}/diagnostico.json"))
                diag = json.loads(d.read_text(encoding="utf-8"))
                af = {"notas_mas_graves_finales": {"D1": 3, "E1": 20} if baja else {"E1": 20},
                      "notas_mas_graves_pyin": {"D1": 2, "E1": 20} if baja else {"E1": 20}}
                d.write_text(json.dumps({**diag, "afinacion": {**(diag.get("afinacion") or {}), **af}}), encoding="utf-8")
            texto, d = etapa_learn(datos, "q33")
            assert (d["songs_n"], d["wrong"]["now"], d["spoiled"]) == (12, 6 if bajas else 0, 0), texto
            assert d["passes"] is bajas and d["put_right"] == (6 if bajas else 0), texto
            if bajas:
                texto, v = etapa_learn(datos, "q33", "confirm")
                assert v["wrong"] == {"now": 2, "new": 0} and v["passes"] is True and "Secret" not in texto + json.dumps(v), texto


def re_num(texto):
    return re.search(r"\d+", texto).group()


def prueba_q34_pua_aprendida():
    """Q34: a synthetic bass with a click has a brighter attack and a sooner peak than one without it; the stage end to end from kept measures: it
    waits for Q9, learns what tells the songs apart, and "confirm" isn't opened when nothing does."""
    try:
        import sklearn            # noqa: F401
        import librosa            # noqa: F401
    except ImportError:
        raise Saltada("scikit-learn or librosa isn't here")
    import numpy as np
    sr, azar = c.SR, np.random.default_rng(1)
    t = np.arange(int(0.5 * sr)) / sr
    ruido = np.diff(azar.standard_normal(len(t) + 1))
    nota = lambda clic, sube: (0.3 * np.sin(2 * np.pi * 110 * t) * np.minimum(t / sube, 1) * np.exp(-3 * t) + clic * ruido * np.exp(-t / 0.004))
    pua, dedos = (b.golpes_q34(np.tile(x, 30), sr) for x in (nota(0.1, 0.004), nota(0.002, 0.05)))
    assert pua[0] > dedos[0] + 6 and pua[2] < dedos[2], (pua, dedos)
    assert b.golpes_q34(np.tile(nota(0.1, 0.004), 5), sr) is None
    canciones = [(g, k % 2 == 0, f"{'Secret' if g == 'confirm' else 'Band'}{g}{k} - Tune", 5.0 + (k * 7 % 5) / 10, k % 2 == 1)
                 for g in ("decide", "confirm") for k in range(10)]
    for bien in (True, False):
        with banco_temporal(Q9_MIN=4) as datos, en_un_proceso():
            banco_grupos(datos, canciones)
            (datos / "learn" / "q34").mkdir(parents=True)
            for k, (g, _, nombre, _, es) in enumerate(canciones):
                clic = -20.0 + (6.0 * es if bien else k * 3 % 7) + k / 100
                (datos / "learn" / "q34" / f"{g}-{nombre}.json").write_text(json.dumps([clic, -30.0, 20.0 + k % 3]), encoding="utf-8")
            try:
                etapa_learn(datos, "q34")
                raise AssertionError("Q34 was measured before Q9")
            except SystemExit:
                pass
            assert etapa_learn(datos, "q9")[1]["passes"] is False
            texto, d = etapa_learn(datos, "q34")
            assert d["passes"] is bien and d["songs_n"] == 10, texto
            if bien:
                texto, v = etapa_learn(datos, "q34", "confirm")
                assert v["auc"] == 1.0 and v["passes"] is True and "Secret" not in texto + json.dumps(v), texto


def prueba_banco_run_canciones():
    """'banco.py run --songs' passes the program only the songs asked for (without it, the whole folder), keeps their stems
    and refuses a text that matches no song."""
    import argparse
    base = Path(tempfile.mkdtemp(prefix="auto-cdlc-run-"))
    guardado = (b.DATOS, b.subprocess.run, b.cmd_evaluate)
    try:
        b.DATOS = base
        (base / "audio").mkdir()
        for n in ("Band - Tune", "Band - Other"):
            (base / "audio" / f"{n}.ogg").write_bytes(b"x")
        ordenes = []

        def falso(orden, **k):
            ordenes.append(orden)
            d = Path(orden[orden.index("--output") + 1]) / "x"
            d.mkdir(parents=True, exist_ok=True)
            (d / "diagnostico.json").write_text("{}", encoding="utf-8")
            return argparse.Namespace(returncode=0)
        b.subprocess.run, b.cmd_evaluate = falso, lambda a: None
        a = dict(set="dev", separation=None, fingering=None, crepe_octave=None, quantize=None, techniques=None, sections=None,
                 dd=None, mutes=None, durations=None, onset_detector="mixed", resume=False, no_stems=False,
                 long_lead_in=None, show_validation=False, label="new", songs="tune")
        with contextlib.redirect_stdout(io.StringIO()):
            b.cmd_run(argparse.Namespace(**a))
            b.cmd_run(argparse.Namespace(**{**a, "songs": None, "label": "plain"}))
        o = ordenes[0]
        assert str(base / "audio" / "Band - Tune.ogg") in o and not any("Other" in x for x in o), o
        assert "--keep-stems" in o and "--keep-stems" in ordenes[1] and str(base / "audio") in ordenes[1]
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                b.cmd_run(argparse.Namespace(**{**a, "songs": "nothing like it"}))
            raise AssertionError("accepted")
        except SystemExit:
            pass
        assert len(ordenes) == 2
    finally:
        b.DATOS, b.subprocess.run, b.cmd_evaluate = guardado
        shutil.rmtree(base, ignore_errors=True)


def prueba_l2_entrada_larga():
    """L2 (long_lead_in, on in the program): off, nothing is added; on, a first note before second 8 goes to second 10 (never earlier) and
    one at 8 or later stays. With that silence every time of the XMLs, the lyrics and the report's bars move by exactly the
    same, and nothing else changes; 'same' in the bench reads both songs as the same one."""
    import argparse
    import numpy as np
    assert c.ENTRADA_LARGA is True
    d1, d2 = cancion_de_prueba(), cancion_de_prueba()
    try:
        c.ENTRADA_LARGA = False
        assert c.silencio_extra(2.0) == 0
        c.ENTRADA_LARGA = True
        for t in (0.0, 2.0, 2.2224, 7.9999, 3.14159):
            x = c.silencio_extra(t)
            assert 10 <= round(t + x, 9) < 10.001 + 1e-9 and abs(x * 1000 - round(x * 1000)) < 1e-9, (t, x)
        assert c.silencio_extra(8.0) == c.silencio_extra(30.0) == 0
        an = json.loads((d1 / "analisis.json").read_text(encoding="utf-8"))
        x = c.silencio_extra(min(c.tiempo_de_slot(np.array(an["completo"]), n[0]) for n in an["tab"]))
        assert x > 0
        an2 = {**an, "pad": an["pad"] + x, "completo": [t + x for t in an["completo"]], "duracion_ogg": an["duracion_ogg"] + x}
        (d2 / "analisis.json").write_text(json.dumps(an2), encoding="utf-8")
        diag = json.loads((d2 / "diagnostico.json").read_text(encoding="utf-8")) if (d2 / "diagnostico.json").exists() else {}
        for d, a in ((d1, an), (d2, an2)):
            (d / "diagnostico.json").write_text(json.dumps({**diag, "resultado": {
                **(diag.get("resultado") or {}), "silencio_inicial_s": round(a["pad"], 3)}}), encoding="utf-8")
            regenerar(d, correcciones={})
        for suf in ("_bass_RS2.xml", "_bass2_RS2.xml"):
            a, z = (ET.parse(d / f"{NOMBRE}{suf}").getroot() for d in (d1, d2))
            n = 0
            for p, q in zip(a.iter(), z.iter(), strict=True):
                assert p.tag == q.tag and p.attrib.keys() == q.attrib.keys(), (p.tag, p.attrib, q.attrib)
                for k in p.attrib:
                    if k in ("time", "startTime", "endTime"):
                        n += 1
                        assert abs(float(q.get(k)) - float(p.get(k)) - x) < 0.00101, (p.tag, k, p.get(k), q.get(k))
                    elif k == "sustain":             # the last decimal of a float: a millisecond at most
                        assert abs(float(q.get(k)) - float(p.get(k))) < 0.00101, (p.get(k), q.get(k))
                    else:
                        assert p.get(k) == q.get(k), (p.tag, k)
            assert n > 100
        lrc = "[00:12.50]one two\n[00:15.00]three"
        letras = []
        for d, a in ((d1, an), (d2, an2)):
            assert c.escribir_letra(d / "v.xml", lrc, a["pad"], a["duracion_ogg"]) == 2
            letras.append([float(v.get("time")) for v in ET.parse(d / "v.xml").getroot().iter("vocal")])
        assert len(letras[0]) == 3 and max(abs(q - p - x) for p, q in zip(*letras)) < 0.00101, letras
        texto = io.StringIO()
        with contextlib.redirect_stdout(texto):
            b.cmd_same(argparse.Namespace(a=str(d1), b=str(d2)))
        t = texto.getvalue()
        assert "techniques identical" in t and "F 1.000" in t and "not the same number" not in t, t
    finally:
        c.ENTRADA_LARGA = True
        for d in (d1, d2):
            shutil.rmtree(d.parent, ignore_errors=True)


def prueba_crepe_repetible():
    """CREPE's random noise (torchcrepe takes it from numpy) is the same whatever ran before, and numpy's own random
    numbers go on as if it hadn't run (J7)."""
    import types
    import numpy as np
    from unittest import mock
    ruidos = []

    class T:                                       # the little of a tensor retonar_crepe uses
        def __init__(self, a): self.a = np.asarray(a, dtype=float)
        def __getitem__(self, i): return T(self.a[i])
        def numpy(self): return self.a

    def predict(x, *a, **k):
        ruidos.append(np.random.rand(3).tolist())
        return T(np.full((1, 100), 220.0)), T(np.ones((1, 100)))
    torch = types.SimpleNamespace(tensor=lambda a, dtype=None: T(a), float32=None, no_grad=contextlib.nullcontext)
    librosa = types.SimpleNamespace(resample=lambda y, **k: y, hz_to_midi=lambda f: 69 + 12 * np.log2(f / 440))
    with mock.patch.dict(sys.modules, {"torch": torch, "librosa": librosa,
                                       "torchcrepe": types.SimpleNamespace(predict=predict)}):
        for s in (1, 2):
            np.random.seed(s)
            c.retonar_crepe([(0.0, 0.5, 45)], np.zeros(1000), 0.0)
            despues = np.random.rand()
            np.random.seed(s)
            assert despues == np.random.rand()
    assert ruidos[0] == ruidos[1]


def prueba_plantillas_de_configuracion():
    """Every line of the config.txt templates is empty, a comment or 'key = value', both languages have the same keys, and
    the options that are on in the program are on there."""
    claves = []
    for i in ("en", "es"):
        lineas = (Path(c.__file__).parent / "templates" / f"config.{i}.txt").read_text(encoding="utf-8-sig").splitlines()
        utiles = [l for l in lineas if l.strip() and not l.lstrip().startswith("#")]
        assert all(re.match(r"[a-z_0-9]+ *=", l) for l in utiles), [l for l in utiles if "=" not in l]
        conf = {l.split("=")[0].strip(): l.split("=", 1)[1].strip() for l in utiles}
        assert conf["guitar_join_anchors"] == conf["long_lead_in"] == "yes"
        claves.append(sorted(conf))
    assert claves[0] == claves[1]


def prueba_nota_en_silencio():
    """An attack heard in the faint noise of a silent intro gives no note, though the next note is already starting in its
    last frames; if something does sound later on, the note starts there. Real notes stay as they were, also with their
    start taken back before the attack or fading out into silence."""
    import numpy as np
    t = np.arange(0, 3, 0.0116)

    def inicio(suena, ataque):
        return c.empieza_a_sonar(np.where(suena, -25.0, -76.0), t, ataque, -62.0)
    assert inicio(t > 2.9, 0.05) is None
    assert inicio(t < 0, 0.05) is None
    assert abs(inicio(t > 2.0, 0.05) - 2.0) < 0.02
    assert inicio(t < 0.8, 0.0) == 0.0
    assert inicio((t > 1.0) & (t < 2.0), 1.0) == 1.0
    assert inicio(t > 0.1, 0.0) == 0.0


def prueba_cdlc_pack_compila():
    """cdlc-pack compiles the fixture song (bass, Alt. Bass and the G0 test guitar) into a .psarc without Wwise (the audio
    is given as .wem already), with no ERROR line."""
    exe = os.environ.get("CDLC_PACK") or str(c.ruta_cdlc_pack())
    if not Path(exe).exists():
        raise Saltada("no cdlc-pack here (CDLC_PACK, or tools/cdlc-pack)")
    d = cancion_de_prueba()
    regenerar(d, guitarra="test")
    for ogg in (d / f"{NOMBRE}.ogg", d / f"{NOMBRE}_preview.ogg"):
        shutil.copy(ogg, ogg.with_suffix(".wem"))
    destino = d.parent / "psarc"
    destino.mkdir()
    t0 = time.time()
    r = subprocess.run([exe, str(d / f"{NOMBRE}.rs2dlc"), "--salida", str(destino)], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=600)
    texto = (r.stdout or "") + (r.stderr or "")
    errores = [l for l in texto.splitlines() if l.startswith("ERROR")]
    psarcs = list(destino.glob("*.psarc"))
    assert r.returncode == 0 and psarcs and not errores, f"code {r.returncode}, {psarcs}\n{texto[-1500:]}"
    avisos = [l for l in texto.splitlines() if l.startswith("AVISO")]
    assert not avisos, "DLC Builder's checker: " + " | ".join(avisos[:5])
    print(f"    {psarcs[0].name}: {psarcs[0].stat().st_size // 1024} KB in {time.time() - t0:.0f} s")


def prueba_configurar_muscriptor():
    """The MuScriptor set-up wizard's checks, without the network: the Hugging Face script reads each case right (no
    token, a token that no longer works, licence not accepted, no network, all set) with a stand-in huggingface_hub,
    each case has its instructions; the 10-second test passes with a stand-in MuScriptor (and marks it ready) and fails
    clearly when Hugging Face closes the door; the login window's script runs Hugging Face's own login."""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        hf = tmp / "falso" / "huggingface_hub"
        (hf / "utils").mkdir(parents=True)
        (hf / "utils" / "__init__.py").write_text("class GatedRepoError(Exception):\n    pass\n")
        (hf / "__init__.py").write_text(
            "import os\nfrom .utils import GatedRepoError\n"
            "class LocalTokenNotFoundError(EnvironmentError):\n    pass\n"
            "class ProxyError(Exception):\n    pass\n"
            "CASO = os.environ['CASO']\n"
            "def whoami():\n"
            "    if CASO == 'sin_sesion': raise LocalTokenNotFoundError('no token found')\n"
            "    if CASO == 'token': raise Exception('401 Client Error: Unauthorized for url')\n"
            "    if CASO == 'red': raise ProxyError('403 Forbidden (proxy)')\n"
            "    return {'name': 'bajista'}\n"
            "def auth_check(repo):\n"
            "    assert repo == 'MuScriptor/muscriptor-small', repo\n"
            "    if CASO == 'licencia': raise GatedRepoError('Access to model is restricted')\n")
        for caso in ("sin_sesion", "token", "red", "licencia", "ok"):
            r = subprocess.run([sys.executable, "-c", c._SCRIPT_HF, c.MUSC_REPO], capture_output=True, text=True,
                               env={**os.environ, "PYTHONPATH": str(hf.parent), "CASO": caso})
            linea = next(l for l in r.stdout.splitlines() if l.startswith("AUTOCDLC-HF "))
            d = json.loads(linea[len("AUTOCDLC-HF "):])
            assert d["acceso"] == caso, (caso, d, r.stderr)
            assert d["usuario"] == ("bajista" if caso in ("licencia", "ok") else None), d
            assert c.que_hacer_hugging_face(caso), caso
        # the 10-second test with a stand-in MuScriptor (uvx --from muscriptor==... muscriptor transcribe AUDIO ...)
        falso = tmp / "muscriptor_falso.py"
        falso.write_text(
            "import json, os, sys\n"
            "a = sys.argv\n"
            "assert 'transcribe' in a and os.path.getsize(a[a.index('transcribe') + 1]) > 100000\n"
            "if os.environ.get('CERRADO'):\n"
            "    print('huggingface_hub.errors.GatedRepoError: 403 Client Error. Access to model is restricted')\n"
            "    sys.exit(1)\n"
            "ev = [{'type': 'start', 'index': 0, 'start_time': 0.1, 'pitch': 60, 'instrument': 'acoustic_guitar'},\n"
            "      {'type': 'end', 'index': 1, 'start_event_index': 0, 'end_time': 1.0}]\n"
            "open(a[a.index('--output') + 1], 'w').write(json.dumps(ev))\n")
        aqui, uvx = c.AQUI, c.orden_uvx
        try:
            c.AQUI = tmp / "instalacion"
            c.AQUI.mkdir()
            c.orden_uvx = lambda: [sys.executable, str(falso)]
            assert not c.muscriptor_listo()
            os.environ["CERRADO"] = "1"
            ok, msg = c.probar_muscriptor()
            assert not ok and "Hugging Face" in msg and "GatedRepoError" in msg and not c.muscriptor_listo(), msg
            del os.environ["CERRADO"]
            ok, msg = c.probar_muscriptor()
            assert ok and "1" in msg and c.muscriptor_listo(), msg
            if os.name != "nt" and sys.platform != "darwin":
                ruta, os.environ["PATH"] = os.environ["PATH"], ""          # no terminal to open: the script's path
                try:
                    sh = c.abrir_login_hf(cambiar=True)
                finally:
                    os.environ["PATH"] = ruta
                txt = Path(sh).read_text(encoding="utf-8")
                assert 0 <= txt.index("hf auth logout") < txt.index("hf auth login"), txt
                assert all(p in txt for p in ("Log in with your browser", "'" + c.MUSC_HUB + "'")), txt
            # the Windows .bat: outside quotes, the only '>' is chcp's (a bare one hid the whole login in 1.0.1)
            bat = c.bat_login_hf([r"C:\Users\A B\uvx.exe", "--from", c.MUSC_HUB, "hf", "auth"], c.pasos_login_hf(), True)
            ordenes = [l for l in bat.splitlines() if "hf auth" in l]
            assert len(ordenes) == 2 and all(f'"{c.MUSC_HUB}"' in l for l in ordenes), bat
            for l in bat.splitlines():
                fuera = "".join(l.split('"')[::2])
                assert l.startswith("chcp") or not any(x in fuera for x in "<>&|^"), l
            if os.name == "nt":          # cmd itself runs it, with a stand-in for uvx that says what it was given
                eco = tmp / "eco uvx.py"
                eco.write_text("import sys\nprint('ECO', *sys.argv[1:], flush=True)\n")
                bat = c.bat_login_hf([sys.executable, str(eco), "--from", c.MUSC_HUB, "hf", "auth"],
                                     c.pasos_login_hf(), True)
                for nombre, texto, se_ve in (("bien", bat, True),
                                             ("como_1_0_1", bat.replace(f'"{c.MUSC_HUB}"', c.MUSC_HUB), False)):
                    ruta_bat = tmp / f"{nombre}.bat"
                    ruta_bat.write_bytes(texto.encode("utf-8"))
                    r = subprocess.run(["cmd", "/c", str(ruta_bat)], cwd=tmp, stdin=subprocess.DEVNULL,
                                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
                    print(f"    cmd, {nombre}: " + " / ".join(l for l in r.stdout.splitlines() if l.strip()))
                    assert (f"ECO --from {c.MUSC_HUB} hf auth login" in r.stdout) == se_ve, (nombre, r.stdout, r.stderr)
                    assert ("ECO" in r.stdout) == se_ve, (nombre, r.stdout)
        finally:
            c.AQUI, c.orden_uvx = aqui, uvx
            os.environ.pop("CERRADO", None)


def prueba_wav_con_etiqueta_id3():
    """A WAV renamed to .mp3 with an ID3 tag in front (ffmpeg: "invalid start code ID3 in RIFF header") is decoded from the
    end of the tag, whole, and its tag is read; a plain file is decoded as always, and a broken one still fails."""
    import numpy as np
    import soundfile as sf
    if not shutil.which("ffmpeg"):
        try:
            import imageio_ffmpeg  # noqa: F401
        except ImportError:
            raise Saltada("no ffmpeg")
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        sf.write(str(tmp / "a.wav"), 0.3 * np.sin(2 * np.pi * 98 * np.arange(44100) / 44100), 44100, subtype="PCM_16")
        wav = (tmp / "a.wav").read_bytes()
        texto = b"\x03Test title"
        cuerpo = b"TIT2" + len(texto).to_bytes(4, "big") + b"\0\0" + texto + b"\0" * 300
        n = len(cuerpo)
        tag = b"ID3\x03\0\0" + bytes([n >> 21 & 127, n >> 14 & 127, n >> 7 & 127, n & 127]) + cuerpo
        for nombre, datos, salto in (("plano.mp3", wav, 0), ("tag.mp3", tag + wav, len(tag)),
                                     ("doble.mp3", tag + tag + wav, 2 * len(tag))):
            (tmp / nombre).write_bytes(datos)
            assert c.bytes_id3(tmp / nombre) == salto, nombre
            c.DIAG.clear()
            c.decodificar(tmp / nombre, tmp / "out.wav")
            info = sf.info(str(tmp / "out.wav"))
            assert info.frames == 44100 and info.channels == 2, (nombre, info)
            assert (c.DIAG.get("entrada") or {}).get("id3_saltado_bytes", 0) == salto, nombre
        assert c.leer_etiquetas(tmp / "tag.mp3").get("title") == "Test title"
        for nombre, datos in (("rota.mp3", b"nada" * 500), ("rota_tag.mp3", tag + b"nada" * 500)):
            (tmp / nombre).write_bytes(datos)
            try:
                c.decodificar(tmp / nombre, tmp / "out.wav")
            except RuntimeError:
                continue
            raise AssertionError(nombre + " should fail")


def prueba_artista_sin_the():
    """The game sorts "The Waterboys" under W: no "The" in the project's SortValue nor in the XMLs, also in the songs made
    before (any regeneration), and the .psarc keeps its name, so the one there was isn't left as a repeated song."""
    assert [c.orden_artista(x) for x in ("The Waterboys", "THE WHO", "Therapy?", "The", "Los Planetas", "Théa", "Waterboys, The")] \
        == ["Waterboys", "WHO", "Therapy?", "The", "Los Planetas", "Thea", "Waterboys, The"]
    d = cancion_de_prueba()
    pr, xml = d / f"{NOMBRE}.rs2dlc", d / f"{NOMBRE}_bass_RS2.xml"

    def poner(artista, orden):
        """The song as 1.0.3 left it."""
        x = json.loads(pr.read_text(encoding="utf-8")); x["ArtistName"] = {"Value": artista, "SortValue": orden}
        pr.write_text(json.dumps(x), encoding="utf-8")
        an = json.loads((d / "analisis.json").read_text(encoding="utf-8")); an["meta"]["artista"] = artista
        (d / "analisis.json").write_text(json.dumps(an), encoding="utf-8")
        for f in d.glob("*_RS2.xml"):
            f.write_text(re.sub(r"(<artistName(Sort)?>)[^<]*", lambda m: m.group(1) + artista, f.read_text(encoding="utf-8")),
                         encoding="utf-8")
    leer = lambda: (json.loads(pr.read_text(encoding="utf-8"))["ArtistName"],
                    re.search(r"<artistName>([^<]*)</artistName>\s*<artistNameSort>([^<]*)<", xml.read_text(encoding="utf-8")).groups())
    bien = ({"Value": "The Waterboys", "SortValue": "Waterboys"}, ("The Waterboys", "Waterboys"))
    for cambios in ({}, {"correcciones": {}}):                   # editing the project in place, and writing it from scratch
        poner("The Waterboys", "The Waterboys")
        assert c._prefijo_psarc(pr) == ""                         # not regenerated yet: cdlc-pack names it with its "The"
        hechos = regenerar(d, **cambios)
        assert leer() == bien and any("Waterboys'" in h for h in hechos), (leer(), hechos)
        assert c._prefijo_psarc(pr) == "The-"
        assert not any("Waterboys'" in h for h in regenerar(d, **cambios))     # only once
    poner("The Waterboys", "Fisherman")                            # a name chosen in DLC Builder stays
    regenerar(d)
    assert leer()[0]["SortValue"] == "Fisherman" and c._prefijo_psarc(pr) == ""
    exe = os.environ.get("CDLC_PACK") or str(c.ruta_cdlc_pack())
    if not Path(exe).exists():
        return
    for o in (d / f"{NOMBRE}.ogg", d / f"{NOMBRE}_preview.ogg"):
        shutil.copy(o, o.with_suffix(".wem"))
    nombres = []
    guardado, c.ruta_cdlc_pack = c.ruta_cdlc_pack, lambda: Path(exe)
    try:
        poner("The Waterboys", "The Waterboys")
        for k in range(2):
            rutas, error = c.compilar_psarc(pr, d.parent / f"psarc{k}")
            assert rutas and not error, error
            nombres.append(sorted(x.name for x in (d.parent / f"psarc{k}").iterdir()))
            assert [Path(x).name for x in rutas] == nombres[-1]
            regenerar(d)
    finally:
        c.ruta_cdlc_pack = guardado
    assert nombres[0] == nombres[1] and nombres[0][0].startswith("The-Waterboys_"), nombres


def textos_psarc(ruta):
    """The short texts inside a .psarc: its blocks are plain zlib (only the table of contents is encrypted)."""
    import zlib
    datos, textos = Path(ruta).read_bytes(), []
    for m in re.finditer(rb"\x78[\x01\x5e\x9c\xda]", datos):
        try:
            x = zlib.decompressobj().decompress(datos[m.start():m.start() + 70000], 70000)
        except zlib.error:
            continue
        if x and len(x) < 2000 and all(y in (9, 10, 13) or 32 <= y < 127 for y in x):
            textos.append(x.decode("ascii"))
    return textos


def prueba_q7_autor_y_fecha():
    """Q7: the package's author is auto-cdlc, also in the projects made before and in the no-bass version, unless another was
    put by hand; a .psarc built again with the same name keeps its date, and a new one has its own."""
    d = cancion_de_prueba()
    pr = d / f"{NOMBRE}.rs2dlc"
    leer = lambda: json.loads(pr.read_text(encoding="utf-8"))
    regenerar(d, correcciones={})                                    # written from scratch
    assert leer()["Author"] == "auto-cdlc"
    viejo = {k: v for k, v in leer().items() if k != "Author"}
    pr.write_text(json.dumps(viejo), encoding="utf-8")
    assert c.poner_autor(pr) and leer() == {**viejo, "Author": "auto-cdlc"} and not c.poner_autor(pr)
    pr.write_text(json.dumps({**viejo, "Author": "Somebody"}), encoding="utf-8")
    assert not c.poner_autor(pr) and leer()["Author"] == "Somebody"
    assert not c.poner_autor(d / "nothing.rs2dlc") and not (d / "nothing.rs2dlc").exists()
    exe = os.environ.get("CDLC_PACK") or str(c.ruta_cdlc_pack())
    if not Path(exe).exists():
        raise Saltada("the project is right; no cdlc-pack here to build it (CDLC_PACK, or tools/cdlc-pack)")
    pr.write_text(json.dumps(viejo), encoding="utf-8")
    for o in (d / f"{NOMBRE}.ogg", d / f"{NOMBRE}_preview.ogg"):
        shutil.copy(o, o.with_suffix(".wem"))
    destino = d.parent / "psarc"
    guardado = c.ruta_cdlc_pack, c.CARPETA_PSARC
    c.ruta_cdlc_pack, c.CARPETA_PSARC = lambda: Path(exe), destino

    def rehacer(**cambios):
        with contextlib.redirect_stdout(io.StringIO()):
            rutas, error, _ = c.regenerar(d, compilar=True, **cambios)
        assert rutas and not error, error
        return Path(rutas[0])
    try:
        t0 = time.time()
        p = rehacer()
        assert abs(p.stat().st_mtime - t0) < 120                     # new: its own date
        textos = [x for x in textos_psarc(p) if "author" in x.lower()]
        assert textos and "auto-cdlc" in textos[0] and "cdlc-bajo" not in textos[0], textos
        vieja, otra = 1_700_000_000, destino / "Another_Song_v1_p.psarc"
        os.utime(p, (vieja, vieja)); otra.write_bytes(b"x"); os.utime(otra, (vieja + 9, vieja + 9))
        antes = p.read_bytes()
        assert rehacer(velocidad=2.2) == p and p.stat().st_mtime == vieja and p.read_bytes() != antes
        assert otra.stat().st_mtime == vieja + 9 and otra.read_bytes() == b"x"
        # processed again (not regenerated), it is a new one
        rutas, error = c.compilar_psarc(pr, destino)
        assert not error and abs(Path(rutas[0]).stat().st_mtime - time.time()) < 120
    finally:
        c.ruta_cdlc_pack, c.CARPETA_PSARC = guardado


def prueba_afinacion_a_mano():
    """L1: --tuning writes the same notes on another tuning's strings; going back to the detected one gives exactly what
    there was, with the viewer's corrections; a note moved an octave goes back to its pitch where it fits."""
    d = cancion_de_prueba()
    xml, xml2, ana = d / f"{NOMBRE}_bass_RS2.xml", d / f"{NOMBRE}_bass2_RS2.xml", d / "analisis.json"
    leer = lambda: json.loads(ana.read_text(encoding="utf-8"))
    an0 = leer()
    assert an0["cuerdas"] == c.E_ESTANDAR
    suena = lambda an, tab: [list(reversed(an["cuerdas"]))[n[3] - 1] + n[4] for n in tab]
    # a note corrected by hand (an octave up), another on another string, one removed, a dead one
    i, j = 5, next(k for k, n in enumerate(an0["tab"]) if k > 8 and c.nota_otra_cuerda(n[2], n[3], an0["cuerdas"], 1))
    o = c.nota_otra_octava(an0["tab"][i][2], an0["tab"][i][3], an0["tab"][i][4], an0["cuerdas"], 1)
    m = c.nota_otra_cuerda(an0["tab"][j][2], an0["tab"][j][3], an0["cuerdas"], 1)
    notas = {str(i): dict(zip("pcf", o)), str(j): dict(zip("pcf", m)), "2": {"borrar": True}, "3": {"muerta": True}}
    regenerar(d, correcciones={"notas": notas})
    antes = lineas_xml(xml), lineas_xml(xml2)
    hechos = regenerar(d, afinacion="drop d")
    an = leer()
    assert an["cuerdas"] == [26, 33, 38, 43] and an["cuerdas_auto"] == c.E_ESTANDAR and "Drop D" in hechos[0], hechos
    assert [n[2] for n in an["tab"]] == [n[2] for n in an0["tab"]] == suena(an, an["tab"])
    for k in (i, j):
        e = an["correcciones"]["notas"][str(k)]
        assert e["p"] == notas[str(k)]["p"] == list(reversed(an["cuerdas"]))[e["c"] - 1] + e["f"], e
    assert re.search(r'<tuning string0="-2" string1="0"', xml.read_text(encoding="utf-8")) and lineas_xml(xml) != antes[0]
    pr = json.loads((d / f"{NOMBRE}.rs2dlc").read_text(encoding="utf-8"))
    assert all(a["Fields"][0]["Tuning"][:4] == [-2, 0, 0, 0] for a in pr["Arrangements"] if a["Case"] == "Instrumental")
    info = c.leer_cancion(d)
    assert info["afinacion"]["nombre"] == "Drop D" and info["afinacion_a_mano"]
    assert json.loads((d / "diagnostico.json").read_text(encoding="utf-8"))["afinacion"]["a_mano"] == "Drop D"
    import guitarpro
    gp = guitarpro.parse(str(d / f"{NOMBRE}.gp5")).tracks[0]
    assert [s.value for s in gp.strings] == [43, 38, 33, 26]
    fecha = xml.stat().st_mtime_ns
    assert regenerar(d, afinacion="Drop D") == [c.texto_sin_cambios()] and xml.stat().st_mtime_ns == fecha
    regenerar(d, afinacion="Eb"); regenerar(d, dd_inicial=10); regenerar(d, dd_inicial=an0.get("dd_inicial") or 0)
    assert leer()["cuerdas_auto"] == c.E_ESTANDAR
    for vuelta in ("auto", "E"):
        regenerar(d, afinacion=vuelta)
        an = leer()
        assert an["tab"] == an0["tab"] and an["cuerdas_auto"] is None and an["tab_auto"] is None
        assert (lineas_xml(xml), lineas_xml(xml2)) == antes
        assert {k: {x: v for x, v in e.items()} for k, e in an["correcciones"]["notas"].items()} == notas
        regenerar(d, afinacion="D")
    regenerar(d, afinacion="auto", correcciones={})
    # a song detected in Drop D with low notes: in E they go up an octave; back in D or Drop D they are where they were
    an = leer(); tab = [list(n) for n in an["tab"]]
    for k in range(0, len(tab), 7):
        tab[k] = tab[k][:2] + [26, 4, 0]
    an["tab"], an["cuerdas"], an["tecnicas"] = tab, [26, 33, 38, 43], {str(tab[9][0]): {"slideTo": 5}, str(tab[10][0]): {"mute": 1}}
    c.guardar_analisis(d, an)
    hechos = regenerar(d, afinacion="E")
    an = leer(); n = len(range(0, len(tab), 7))
    assert f"{n} notes moved" in hechos[0] and all(an["tab"][k][2] == 38 for k in range(0, len(tab), 7)), hechos
    assert an["tecnicas"] == {str(tab[10][0]): {"mute": 1}} and len(an["alturas"]) == n
    regenerar(d, afinacion="D")
    assert [x[2] for x in leer()["tab"]] == [x[2] for x in tab] and not leer()["alturas"]
    regenerar(d, afinacion="auto")
    an = leer()
    assert an["tab"] == tab and an["cuerdas"] == [26, 33, 38, 43] and set(an["tecnicas"]) == {str(tab[9][0]), str(tab[10][0])}
    # with the other bass kept (J5c): both are written for the new tuning
    an["bajo_otro"] = {"tab": [list(x) for x in tab], "tecnicas": {}, "correcciones": {}}; an["bajo_notas"] = "muscriptor"
    c.guardar_analisis(d, an)
    regenerar(d, afinacion="E"); regenerar(d, bajo="own")
    an = leer()
    assert an["bajo_notas"] == "own" and an["cuerdas"] == c.E_ESTANDAR and suena(an, an["tab"]) == [x[2] for x in an["tab"]]
    regenerar(d, afinacion="auto")
    assert leer()["tab"] == tab and leer()["bajo_otro"]["tab"] == tab
    # what the detection keeps for it: the real pitch of the notes it moved
    q = [[4 * k, 4 * k + 4, 28 + k % 9] for k in range(40)] + [[160, 164, 26]]
    nombre, cuerdas, tab, movidas, _ = c.elegir_afinacion(q, [x[2] for x in q[:-1]])
    assert nombre == "E estándar" and movidas == 1 and c.ALTURAS_MOVIDAS == {"160": 26} and tab[-1][2] == 38
    assert [c.leer_afinacion(a[0]) for a in c.AFINACIONES] == [a[0] for a in c.AFINACIONES] and c.leer_afinacion("F") is None
    with contextlib.redirect_stdout(io.StringIO()):
        assert "unknown tuning" in c.regenerar(d, compilar=False, afinacion="F")[1]


def prueba_letra_propia():
    """The user's own .lrc: how it is read, where it is looked for, and --lyrics own / no with --regenerate."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        f = tmp / "Song.lrc"
        casos = {"[ti:x]\n[00:12.50]Hello there\n[00:15]Second": "[0:12.500]Hello there\n[0:15.000]Second",
                 "[00:20.1][00:05:25]Twice": "[0:05.250]Twice\n[0:20.100]Twice",
                 "[offset:+500]\n[01:00.00]<01:00.00>Word <01:00.50>times": "[0:59.500]Word times",
                 "No times\nat all": "", "[00:01.00]\n[00:02.00]": ""}
        for entra, sale in casos.items():
            f.write_text(entra, encoding="utf-8")
            assert c.leer_lrc(f) == sale, (entra, c.leer_lrc(f))
        for cod in ("utf-8-sig", "utf-16", "cp1252"):
            f.write_bytes("[00:01.00]Canción".encode(cod))
            assert c.leer_lrc(f) == "[0:01.000]Canción", cod
        assert c.buscar_lrc(tmp / "nada", tmp / "Song.mp3") == f and c.buscar_lrc(tmp / "nada", tmp / "Other.mp3") is None
        (tmp / "out").mkdir(); shutil.copy(f, tmp / "out" / "any.LRC")
        assert c.buscar_lrc(tmp / "out", tmp / "Other.mp3") == tmp / "out" / "any.LRC"
        (tmp / "Song.mp3").write_bytes(b"x")                        # moved to processed with its audio, and found there
        preguntar = lambda *a, **k: "y"
        preguntar.desatendido = False
        with contextlib.redirect_stdout(io.StringIO()):
            c.mover_entradas(preguntar, [tmp / "Song.mp3"], [])
        assert sorted(x.name for x in (tmp / "processed").iterdir()) == ["Song.lrc", "Song.mp3"] and not f.exists()
        assert c.buscar_lrc(tmp / "nada", tmp / "Song.mp3") == tmp / "processed" / "Song.lrc"
    d = cancion_de_prueba()
    pr, voces, xml = d / f"{NOMBRE}.rs2dlc", d / f"{NOMBRE}_vocals_RS2.xml", d / f"{NOMBRE}_bass_RS2.xml"
    casos = lambda: [a["Case"] for a in json.loads(pr.read_text(encoding="utf-8"))["Arrangements"]]
    regenerar(d, correcciones={})
    base, sin = casos(), lineas_xml(xml)
    assert regenerar(d, letra="own") == [c.texto_sin_lrc()] and casos() == base                # none: left as it is
    with contextlib.redirect_stdout(io.StringIO()):
        assert c.regenerar(d, compilar=False, letra="own", dd_inicial=10)[1] == c.texto_sin_lrc()
    (d / "mine.lrc").write_text("no times", encoding="utf-8")
    with contextlib.redirect_stdout(io.StringIO()):
        assert "mine.lrc" in c.regenerar(d, compilar=False, letra="own")[1]
    (d / "mine.lrc").write_text("[00:03.00]Hello there\n[00:06.00]Second line", encoding="utf-8")
    hechos = regenerar(d, letra="own")
    an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
    v = ET.parse(voces).getroot().findall("vocal")
    assert "2 lines from mine.lrc" in hechos[0] and casos() == base + ["Vocals"] and an["letra"] == voces.name, hechos
    assert [x.get("lyric") for x in v] == ["Hello", "there+", "Second", "line+"]
    assert abs(float(v[0].get("time")) - 3 - an["pad"]) < 0.002 and lineas_xml(xml) == sin        # the bass isn't touched
    assert c.leer_cancion(d)["letra"]
    regenerar(d, dd_inicial=5)                                                                   # another change keeps them
    assert casos() == base + ["Vocals"]
    regenerar(d, letra="no")
    assert casos() == base and not voces.exists() and not c.leer_cancion(d)["letra"]


# ---------------------------------------------------------------- the interface, without a screen (Textual's run_test)
def interfaz():
    """The ui module, without reading or writing any config.txt and without building anything."""
    try:
        import textual  # noqa: F401
    except ImportError:
        raise Saltada("textual isn't here")
    if "ui" in sys.modules:
        return sys.modules["ui"]
    guardado = c.entorno_basico, c.COMPILAR, c.CARPETA_PSARC
    c.entorno_basico = dict                       # an empty configuration: every setting by default
    try:
        import ui
    finally:
        c.entorno_basico, c.COMPILAR, c.CARPETA_PSARC = guardado
    return ui


def en_pantalla(pasos, canciones=(), tamano=(190, 50)):
    """Runs the async function pasos(app, pilot) on the interface with the songs of that folder ('output')."""
    import asyncio
    ui = interfaz()
    guardado = ui.leer_archivos, c.COMPILAR, c.log, c.leer_configuracion, c.CARPETA_PSARC
    temporal = Path(tempfile.mkdtemp(prefix="auto-cdlc-psarc-"))
    ui.leer_archivos = lambda *a, **k: []         # never the real input folder
    c.COMPILAR, c.CARPETA_PSARC, c.leer_configuracion = False, temporal, lambda *a, **k: {"language": "en", "send_results": "no"}

    async def correr():
        app = ui.AutoCdlc()
        app.salida = Path(canciones) if canciones else temporal / "output"
        async with app.run_test(size=tamano) as pilot:
            for _ in range(100):                  # the songs are read in the background
                await pilot.pause(0.05)
                if not app.query_one("#carga").display:
                    break
            app.query_one("#tabla").focus()
            await pilot.pause()
            await pasos(app, pilot)
    try:
        asyncio.run(correr())
    finally:
        ui.leer_archivos, c.COMPILAR, c.log, c.leer_configuracion, c.CARPETA_PSARC = guardado
        shutil.rmtree(temporal, ignore_errors=True)


def prueba_q3_ir_a_un_tiempo():
    """Q3: the time as it is typed, the nearest bar in the game's time (with the silence in front), and the viewer's t key."""
    casos = {"2:14": 134.0, " 0:05 ": 5.0, "134": 134.0, "2:14.5": 134.5, "2:14,5": 134.5, "1:02:03": 3723.0, "0": 0.0,
             "2:60": None, "": None, "2:": None, ":14": None, "-1": None, "a": None, "1:2:3:4": None, "1.5:20": None,
             "nan": None, "1e3": None, "²": None}
    for texto, t in casos.items():
        assert c.leer_tiempo(texto) == t, (texto, c.leer_tiempo(texto))
    # 10 s of silence in front, bars of 4 beats at 120 BPM: the count-in (bar 0) starts at 8 s, bar 1 at 10 s
    completo, compases = [8 + 0.5 * k for k in range(44)], [(4 * k, 4) for k in range(10)]
    for t, compas in ((0, 1), (8, 1), (10, 1), (10.9, 1), (11, 1), (11.1, 2), (20, 6), (500, 9)):
        assert c.compas_mas_cercano(compases, completo, t) == compas, (t, compas)
    interfaz()
    d = cancion_de_prueba()
    an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
    inicio = [an["completo"][x[0]] for x in an["compases"]]
    donde = []

    async def pasos(app, pilot):
        await pilot.press("v")
        await pilot.pause(0.3)
        visor = app.screen
        compas = lambda: visor.cancion.paradas[visor.pos][0]
        for texto, espera in ((c_texto(inicio[7] + 0.1), 7), (c_texto(inicio[3] - 0.1), 3)):
            await pilot.press("t", *[{":": "colon", ".": "full_stop"}.get(x, x) for x in texto], "enter")
            await pilot.pause(0.2)
            donde.append((compas(), espera))
        await pilot.press("t", "9", "9", "colon", "0", "0", "enter")       # beyond the end: it says so and waits
        await pilot.pause(0.2)
        assert app.screen is not visor
        await pilot.press("escape")
        await pilot.pause(0.2)
        assert app.screen is visor and compas() == 3
    c_texto = lambda t: f"{int(t // 60)}:{t % 60:04.1f}"
    en_pantalla(pasos, d.parent)
    assert donde and all(a == e for a, e in donde), donde


def prueba_q5_al_juego():
    """Q5, only with made-up folders: what is missing in dlc (its subfolders count), copies checked by size, nothing overwritten, moved or deleted,
    and nothing at all without a yes, in the console and on screen."""
    import builtins
    t = Path(tempfile.mkdtemp(prefix="auto-cdlc-juego-"))
    origen, dlc = t / "psarc", t / "Rocksmith2014" / "dlc"
    (dlc / "mine").mkdir(parents=True); origen.mkdir()
    for x, n in (("new_p", 50), ("same_p", 60), ("other_p", 70), ("below_p", 80)):
        (origen / f"{x}.psarc").write_bytes(x[:1].encode() * n)
    (origen / "notes.txt").write_text("x")
    (dlc / "Same_p.psarc").write_bytes(b"s" * 60); (dlc / "other_p.psarc").write_bytes(b"z" * 7)
    (dlc / "mine" / "below_p.psarc").write_bytes(b"b" * 80)
    foto = lambda d: {str(x.relative_to(d)): (x.read_bytes(), x.stat().st_mtime_ns) for x in d.rglob("*") if x.is_file()}
    en_origen, en_dlc = foto(origen), foto(dlc)
    plan = c.psarc_que_faltan(origen, dlc)
    assert ([x.name for x in plan["faltan"]], plan["bytes"], plan["iguales"], [x.name for x in plan["distintos"]]) == (
        ["new_p.psarc"], 50, 2, ["other_p.psarc"]), plan
    assert c.psarc_que_faltan(origen, origen)["faltan"] == [] == c.psarc_que_faltan(t / "no", dlc)["faltan"]
    # asked to copy everything, it still overwrites nothing
    copiados, errores = c.copiar_psarc([origen / "new_p.psarc", origen / "other_p.psarc"], dlc)
    assert [x.name for x in copiados] == ["new_p.psarc"] and [n for n, _ in errores] == ["other_p.psarc"], (copiados, errores)
    ahora = foto(dlc)
    assert ahora.pop("new_p.psarc")[0] == en_origen["new_p.psarc"][0] and ahora == en_dlc and foto(origen) == en_origen
    # a copy cut short is noticed and leaves nothing behind
    (dlc / "new_p.psarc").unlink()
    de_verdad = shutil.copyfileobj
    shutil.copyfileobj = lambda f, g, n=0: g.write(f.read(10))
    try:
        copiados, errores = c.copiar_psarc([origen / "new_p.psarc"], dlc)
    finally:
        shutil.copyfileobj = de_verdad
    assert copiados == [] and len(errores) == 1 and foto(dlc) == en_dlc, errores
    # the console: no by default, yes copies
    puestas = {}
    guardado = c.AQUI, c.carpetas_rocksmith, c.poner_clave, builtins.input
    try:
        c.AQUI, c.carpetas_rocksmith, c.poner_clave = t, lambda *a, **k: [dlc], puestas.__setitem__
        for respuestas, esta in ((["0"], False), (["1", ""], False), (["1", "y"], True)):
            quedan = iter(respuestas)
            builtins.input = lambda *_: next(quedan)
            with contextlib.redirect_stdout(io.StringIO()):
                c.elegir_carpeta_psarc()
            assert (dlc / "new_p.psarc").exists() is esta, respuestas
        assert puestas == {"psarc_folder": str(dlc)} and foto(origen) == en_origen
    finally:
        c.AQUI, c.carpetas_rocksmith, c.poner_clave, builtins.input = guardado
    (dlc / "new_p.psarc").unlink()
    ui = interfaz()

    async def pasos(app, pilot):
        guardado = c.carpetas_rocksmith, c.poner_clave, c.entorno_basico
        puestas.clear()
        try:
            c.CARPETA_PSARC = origen
            c.carpetas_rocksmith, c.poner_clave, c.entorno_basico = (lambda *a, **k: [dlc]), puestas.__setitem__, dict
            app.ofrecer_juego(); await pilot.pause(0.5)
            assert type(app.screen) is ui.AlJuego and not puestas
            await pilot.press("escape"); await pilot.pause(0.3)
            assert not puestas and foto(dlc) == en_dlc                      # not now: nothing
            app.ofrecer_juego(); await pilot.pause(0.5)
            assert type(app.screen) is not ui.AlJuego                       # once per session
            app.juego_ofrecido = False
            app.ofrecer_juego(); await pilot.pause(0.5)
            assert "1 .psarc to copy" in str(app.screen.query_one("#aj-plan").render())
            app.screen.query_one("#aj-copiar").press(); await pilot.pause(1)
            assert puestas == {"psarc_folder": str(dlc)} and (dlc / "new_p.psarc").read_bytes() == b"n" * 50
            app.juego_ofrecido, antes = False, c.leer_configuracion
            c.leer_configuracion = lambda *a, **k: {"language": "en", "psarc_folder": "somewhere"}
            app.ofrecer_juego(); await pilot.pause(0.5)
            c.leer_configuracion = antes
            assert type(app.screen) is not ui.AlJuego                       # there is a folder set already
        finally:
            c.carpetas_rocksmith, c.poner_clave, c.entorno_basico = guardado
    en_pantalla(pasos)
    assert foto(origen) == en_origen
    shutil.rmtree(t, ignore_errors=True)


def prueba_q6_menos_notas():
    """Q6: the notes in a row with the same pitch and no gap are joined, only the ones of a split when the song says which, the count is said
    before, and turning it off leaves every file exactly as it was, corrections by hand included."""
    tab = [(0, 2, 40, 1, 0), (2, 4, 40, 1, 0), (4, 6, 40, 1, 0), (6, 8, 41, 1, 1), (8, 9, 41, 1, 1), (10, 12, 41, 1, 1), (12, 14, 41, 1, 1)]
    assert c.buscar_uniones(tab, {}) == {0: [2, 4], 6: [8], 10: [12]}                         # 9-10 is a gap
    assert c.buscar_uniones(tab, {}, {4, 10}) == {2: [4]}
    assert c.buscar_uniones(tab, {2: {"mute": 1}, 10: {"bend": 1}}) == {6: [8]}
    assert c.aplicar_uniones(tab, {0: [2, 4], 6: [8]}) == [(0, 6, 40, 1, 0), (6, 9, 41, 1, 1), (10, 12, 41, 1, 1), (12, 14, 41, 1, 1)]
    comp = [(0, 4), (4, 4), (8, 4)]
    assert c.partidas_de({}, comp) is None and c.partidas_de({"partidas": [0, 5, 17]}, comp, {"mover": {"1": -2}}) == {0, 3, 17}
    d = cancion_de_prueba()
    f = d / "analisis.json"
    an = json.loads(f.read_text(encoding="utf-8"))
    notas, largas = [], []                                   # every note of 4 slots or more, split in two; the repeated ones there were, apart
    for s0, s1, p, cu, fr in an["tab"]:
        if s1 - s0 >= 4:
            m = (s0 + s1) // 2
            notas += [[s0, m, p, cu, fr], [m, s1, p, cu, fr]]; largas.append(m)
        else:
            notas.append([s0, s1, p, cu, fr])
    assert largas
    an.update({"tab": notas, "tecnicas": {}, "duraciones_modo": "off"})
    f.write_text(json.dumps(an), encoding="utf-8")
    regenerar(d, correcciones={"notas": {"0": {"borrar": True}}, "mover": {"3": 1}})
    regenerar(d, menos=True); regenerar(d, menos=False)     # the report's numbers, written once as regenerating does
    sin_hora = lambda x: re.sub(rb"<lastConversionDateTime>[^<]*", b"", x)
    foto = lambda: {x.name: sin_hora(x.read_bytes()) for x in d.iterdir() if x.suffix in (".xml", ".json", ".rs2dlc", ".gp5")}
    antes = foto()
    todas, total = c.cuenta_menos_notas(d, c.leer_cancion(d)["analisis"])
    assert foto() == antes and total == len(notas) - 1
    hechos = regenerar(d, menos=True)
    assert todas >= len(largas) - 1 and any(f"{todas} " in x for x in hechos), (todas, hechos)
    an = json.loads(f.read_text(encoding="utf-8"))
    assert an["menos_notas"] is True and an["tab"] == notas and foto() != antes
    escritas = b.leer_xml(next(d.glob("*_bass_RS2.xml")), an["pad"])[0]
    assert len(escritas) == total - todas, (len(escritas), total, todas)
    regenerar(d, dd_inicial=an["dd_inicial"])                # another change keeps them joined
    assert len(b.leer_xml(next(d.glob("*_bass_RS2.xml")), an["pad"])[0]) == total - todas
    assert regenerar(d, menos=True) == [c.texto_sin_cambios()]
    regenerar(d, menos=False)
    ahora = foto()
    assert ahora == antes, [k for k in antes if ahora.get(k) != antes[k]]
    # a new song says which notes come from a split: only those
    an = json.loads(f.read_text(encoding="utf-8")); an["partidas"] = largas[:3]
    f.write_text(json.dumps(an), encoding="utf-8")
    pocas, _ = c.cuenta_menos_notas(d, an)
    assert 0 < pocas <= 3 < todas, (pocas, todas)
    regenerar(d, menos=True)
    assert len(b.leer_xml(next(d.glob("*_bass_RS2.xml")), an["pad"])[0]) == total - pocas
    try:
        import visor
    except ImportError:                                      # GitHub's machine has no textual
        visor = None
    if visor:
        can = visor.Cancion(d)
        dibujadas = sum(len(v) for v in can.por_compas.values()) - 1                                 # the removed one is still drawn
        assert dibujadas == total - pocas == len(can.tab_corregida()[0]) == len(can.escrito()["tab"]), (dibujadas, total, pocas)
    # with measured durations, a note that dies before the next one has a gap; joined, it ends where the last one ends
    guardado = c.DURACIONES_MODO, dict(c.DURACIONES)
    try:
        c.DURACIONES_MODO = "on"
        corte, sil = f"n{c.DUR_PARAMS.get('corte_db')}", f"a{c.DUR_PARAMS.get('silencio_db')}"
        c.cargar_duraciones([{"slot": 0, corte: 4, sil: 4}, {"slot": 4, corte: 7, sil: 7}, {"slot": 10, corte: 12, sil: 12}])
        t = [(0, 4, 40, 1, 0), (4, 10, 40, 1, 0), (10, 14, 40, 1, 0)]
        u = c.buscar_uniones(t, {})
        assert u == {0: [4]}, u
        c.duraciones_unidas(u)
        assert [c.fin_escrito(n[0], n[1]) for n in c.aplicar_uniones(t, u)] == [7, 12]
    finally:
        c.DURACIONES_MODO = guardado[0]
        c.DURACIONES.clear(); c.DURACIONES.update(guardado[1])


def prueba_q6_interfaz():
    """Q6 in Retouch: how many it would join is on screen, off by default, and choosing yes writes it."""
    interfaz()
    d = cancion_de_prueba()
    f = d / "analisis.json"
    an = json.loads(f.read_text(encoding="utf-8"))
    cuenta = c.texto_menos_notas(*c.cuenta_menos_notas(d, an))

    async def pasos(app, pilot):
        from textual.widgets import Label, Select
        await pilot.press("e"); await pilot.pause(0.3)
        assert app.screen.query_one("#menos", Select).value == "no"
        assert any(cuenta in str(x.render()) for x in app.screen.query(Label)), cuenta
        app.screen.query_one("#menos", Select).value = "yes"
        app.screen._aplicar()
        for _ in range(400):
            await pilot.pause(0.05)
            if not app.retocando:
                break
    en_pantalla(pasos, d.parent)
    assert json.loads(f.read_text(encoding="utf-8"))["menos_notas"] is True


def prueba_q8_segunda_afinacion():
    """Q8: the tuning that came second is offered in Retouch, and chosen with one click it is the one that is set; with only one
    in the running there is only the usual list."""
    cand = lambda *x: {"afinacion": {"candidatas": [{"afinacion": n, "puntos": p} for n, p in x]}}
    d_, dropd, eb = [26, 31, 36, 41], [26, 33, 38, 43], [27, 32, 37, 42]
    dos = cand(("Drop D", 0.9), ("D estándar", 0.8), ("Eb estándar", 1.2))
    for an, diag, sale in ((({"cuerdas": d_}), dos, "Drop D"), ({"cuerdas": dropd}, dos, "D estándar"),
                           ({"cuerdas": dropd, "cuerdas_auto": d_}, dos, "Drop D"), ({"cuerdas": c.E_ESTANDAR}, dos, None),
                           ({"cuerdas": d_}, cand(("D estándar", 0.8)), None), ({"cuerdas": d_}, {}, None), (None, None, None),
                           ({"cuerdas": eb}, cand(("Eb estándar", 0.8), ("made up", 0.1)), None)):
        assert c.segunda_afinacion(an, diag) == sale, (an, diag)
    interfaz()
    d = cancion_de_prueba()
    f = d / "diagnostico.json"
    diag = json.loads(f.read_text(encoding="utf-8"))

    def candidatas(*x):
        diag["afinacion"]["candidatas"] = cand(*x)["afinacion"]["candidatas"]
        f.write_text(json.dumps(diag), encoding="utf-8")

    async def pasos(app, pilot):
        from textual.widgets import Select
        await pilot.press("e"); await pilot.pause(0.3)
        boton = app.screen.query("#segunda")
        assert len(boton) == hay, hay
        if hay:
            assert "Drop D" in str(boton.first().label)
            boton.first().press(); await pilot.pause(0.2)
            assert app.screen.query_one("#afinacion", Select).value == "Drop D"
            app.screen._aplicar()
            for _ in range(400):
                await pilot.pause(0.05)
                if not app.retocando:
                    break
    for hay, x in ((0, [("E estándar", 0.5)]), (1, [("E estándar", 0.5), ("Eb estándar", 0.9), ("Drop D", 0.7)])):
        candidatas(*x)
        en_pantalla(pasos, d.parent)
    an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
    assert an["cuerdas"] == dropd and an["cuerdas_auto"] == c.E_ESTANDAR
    hay = 0                                              # already in the second one: the list, with the way back
    en_pantalla(pasos, d.parent)


def prueba_q2_retocar_varias():
    """Q2: songs and a whole album ticked in Songs, the same changes for all: what isn't touched stays as each one has it,
    one that fails doesn't stop the rest and stays ticked, and the ones already like that aren't written again."""
    ui = interfaz()
    base = Path(tempfile.mkdtemp(prefix="auto-cdlc-pruebas-")) / "output"
    molde = cancion_de_prueba()
    canciones = [("Band A", "One", "Alpha"), ("Band A", "One", "Beta"), ("Band A", "Two", "Gamma"), ("Band B", "One", "Delta")]
    for art, alb, tit in canciones:
        d = base / f"{art} - {tit}"
        shutil.copytree(molde, d)
        pr, an = d / f"{NOMBRE}.rs2dlc", d / "analisis.json"
        x = json.loads(pr.read_text(encoding="utf-8"))
        x["ArtistName"], x["AlbumName"], x["Title"] = ({"Value": v, "SortValue": v} for v in (art, alb, tit))
        x["DLCKey"] = "cb" + tit
        pr.write_text(json.dumps(x), encoding="utf-8")
        y = json.loads(an.read_text(encoding="utf-8")); y["meta"].update({"artista": art, "album": alb, "titulo": tit})
        an.write_text(json.dumps(y), encoding="utf-8")
    datos = lambda tit: c.leer_cancion(next(base.glob(f"* - {tit}")))
    regenerar(datos("Alpha")["carpeta"], velocidad=1.9, pua=True)
    regenerar(datos("Beta")["carpeta"], velocidad=2.4, pua=False, dd_inicial=30)
    regenerar(datos("Gamma")["carpeta"], dd_inicial=5)
    antes = {t: datos(t) for _, _, t in canciones}
    (antes["Gamma"]["carpeta"] / "analisis.json").rename(antes["Gamma"]["carpeta"] / "gone.json")    # as made before 0.5.1
    xml = {t: next(antes[t]["carpeta"].glob("*_bass_RS2.xml")) for t in antes}
    fechas = {t: x.stat().st_mtime_ns for t, x in xml.items()}
    visto = {}

    async def pasos(app, pilot):
        from textual.widgets import Input, Select
        elegidas = lambda: sorted(f["titulo"] for f in app.todas if f["carpeta"] in app.elegidas)
        assert [f["titulo"] for f in app.filas] == ["Alpha", "Beta", "Gamma", "Delta"]
        await pilot.press("d"); await pilot.pause()
        assert elegidas() == ["Alpha", "Beta"], elegidas()
        await pilot.press("d"); await pilot.pause()
        assert elegidas() == []
        await pilot.press("space", "space", "space"); await pilot.pause()
        assert elegidas() == ["Alpha", "Beta", "Gamma"] and "3 ticked" in app.sub_title, (elegidas(), app.sub_title)
        assert "x" in str(app.query_one("#tabla").get_row_at(0)[0]) and not app.query_one("#tabla").get_row_at(3)[0]
        app.query_one("#filtro", Input).value = "gamma"; await pilot.pause(0.2)
        assert elegidas() == ["Alpha", "Beta", "Gamma"] and len(app.filas) == 1       # the filter doesn't untick
        app.query_one("#filtro", Input).value = ""; await pilot.pause(0.2)
        app.query_one("#tabla").focus()
        await pilot.press("e"); await pilot.pause(0.3)
        dialogo = app.screen
        assert type(dialogo) is ui.RetocarVarias and len(dialogo.filas) == 3
        dialogo._aplicar(); await pilot.pause(0.2)                            # nothing chosen: nothing is done
        assert app.screen is not dialogo and not app.retocando and len(elegidas()) == 3
        await pilot.press("e"); await pilot.pause(0.3)
        dialogo = app.screen
        dialogo.query_one("#rv-dd_inicial", Input).value = "120"
        dialogo._aplicar(); await pilot.pause(0.1)
        assert app.screen is dialogo                                         # not a valid number: it says so
        dialogo.query_one("#rv-dd_inicial", Input).value = "30 %"
        dialogo.query_one("#rv-pua", Select).value = False
        dialogo._aplicar()
        for _ in range(600):
            await pilot.pause(0.05)
            if not app.retocando:
                break
        await pilot.pause(0.5)
        visto["marcadas"], visto["log"] = elegidas(), "\n".join(x.text for x in app.query_one("#registro").lines)
    en_pantalla(pasos, base)
    assert visto["marcadas"] == ["Gamma"], visto                             # the one that failed
    assert "1 of 3 songs retouched, 1 unchanged, 1 failed" in visto["log"], visto["log"]
    a, be, de = datos("Alpha"), datos("Beta"), datos("Delta")
    assert (a["dd_inicial"], a["pua"], a["velocidad"]) == (30, False, 1.9), (a["dd_inicial"], a["pua"], a["velocidad"])
    assert (be["dd_inicial"], be["pua"], be["velocidad"]) == (30, False, 2.4)
    for t, toca in (("Alpha", True), ("Beta", False), ("Gamma", False), ("Delta", False)):
        assert (xml[t].stat().st_mtime_ns != fechas[t]) == toca, t
    assert de["datos"] == antes["Delta"]["datos"]
    for k in ("simple", "dd_grado", "muertas", "duraciones", "bajo_notas", "sin_bajo", "guitarra_modo", "marca", "tono", "letra"):
        assert a[k] == antes["Alpha"][k], k
    # what each song already has isn't done again
    f = {"info": de, "pua": True, "velocidad": 1.3, "completo": True, "simple": 2}
    de.update({"afinacion": {"nombre": "Drop D"}, "afinacion_a_mano": True})
    quedan = lambda **k: sorted(ui.cambios_para(f, k))
    assert quedan(pua=True, velocidad=1.3, simple=2, afinacion="Drop D", letra="no", guitarra="no", bajo="own") == []
    assert quedan(pua=False, simple=None, afinacion="auto", tono="auto") == ["afinacion", "pua", "simple", "tono"]
    de["afinacion_a_mano"] = False
    assert quedan(afinacion="auto") == [] and quedan(afinacion="E estándar") == ["afinacion"]
    # the choices are regenerar's arguments
    import inspect
    assert {o[0] for o in ui.RetocarVarias.OPCIONES} <= set(inspect.signature(c.regenerar).parameters)


def main():
    global ACTUALIZAR
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("palabras", nargs="*", help="only the tests whose name has one of these words")
    ap.add_argument("--update", action="store_true", help="write the fixture's bass XMLs and test guitar again")
    a = ap.parse_args()
    ACTUALIZAR = a.update
    pruebas = [(n[7:], f) for n, f in globals().items() if n.startswith("prueba_") and callable(f)]
    if a.palabras:
        pruebas = [(n, f) for n, f in pruebas if any(p in n for p in a.palabras)]
    fallos = saltadas = 0
    t_total = time.time()
    for nombre, f in pruebas:
        t0 = time.time()
        c.IDIOMA = "en"                    # a test may have left another language
        try:
            f()
            print(f"ok      {nombre} ({time.time() - t0:.1f} s)", flush=True)
        except Saltada as ex:
            saltadas += 1
            print(f"skipped {nombre}: {ex}", flush=True)
        except Exception:
            fallos += 1
            print(f"FAILED  {nombre} ({time.time() - t0:.1f} s)\n" + "\n".join(
                "    " + l for l in traceback.format_exc().splitlines()), flush=True)
    print(f"\n{len(pruebas) - fallos - saltadas} ok, {fallos} failed, {saltadas} skipped in {time.time() - t_total:.0f} s")
    sys.exit(1 if fallos else 0)


if __name__ == "__main__":
    main()
