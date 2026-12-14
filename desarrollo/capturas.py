"""
capturas.py - Screenshots of the interface with invented songs, for the documentation and the demo video.

    uv run --frozen python desarrollo/capturas.py es|en CARPETA

Builds a fake 'output' and 'input' in a temporary folder from the automatic tests' synthetic song (invented bands,
albums and titles; no real audio), opens auto-cdlc.bat's interface without a screen (Textual's run_test) and saves
SVG and PNG captures (PNG needs rsvg-convert) in CARPETA:

    canciones      Songs tab: the reliability traffic light, a song of medium reliability with its panel
    fiabilidad     Songs tab filtered by reliability (medium and low), sorted worst first
    tanda          Batch tab: new songs ticked, processed ones with their tuning and reliability
    progreso       Batch tab while it runs (the progress lines are fed by hand)
    visor          the tab viewer with a corrected note
    retocar        the Retouch dialog with the reliability tag
    valorar        the 1 to 5 rating window

The settings of the real config.txt are not touched: the language is set in memory.
"""
import asyncio
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AQUI))
import auto_cdlc as c  # noqa: E402

IDIOMA = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] in ("es", "en") else "es"
DESTINO = Path(sys.argv[2] if len(sys.argv) > 2 else "capturas").resolve()
_basico = c.entorno_basico


def entorno_basico():
    conf = _basico()
    c.IDIOMA = IDIOMA
    c.COMPILAR = False
    return conf


c.entorno_basico = entorno_basico
import ui  # noqa: E402  (after the language is set: its labels are made on import)

FIXTURE = AQUI / "desarrollo" / "pruebas" / "datos" / "sintetico"
MOLDE = "auto-cdlc - Synthetic test"
E, EB, DROP_D = [28, 33, 38, 43], [27, 32, 37, 42], [26, 33, 38, 43]
#  artist, album, year, title, reliability, reasons, strings, cents, bpm, time, tone, rating (bass), processed
CANCIONES = [
    ("Los Faros del Sur", "Mareas", 2023, "La última ola", "alta", [], E, 0, 124, "4/4", "clean", 5, True),
    ("Los Faros del Sur", "Mareas", 2023, "Puerto de invierno", "alta", [], E, 0, 118, "4/4", "clean", None, True),
    ("Los Faros del Sur", "Mareas", 2023, "Sal en la herida", "media", ["unsteady beat"], E, 0, 96, "4/4",
     "overdrive", 3, True),
    ("Nadia Vela", "Ciudad de papel", 2024, "Domingo en Lavapiés", "alta", [], EB, 0, 102, "4/4", "clean", 4, True),
    ("Nadia Vela", "Ciudad de papel", 2024, "Tranvía 28", "alta", [], EB, 0, 88, "4/4", "clean", None, True),
    ("Nadia Vela", "Ciudad de papel", 2024, "Vals de las tres", "media", ["doubtful downbeat"], EB, 0, 150, "3/4",
     "clean", None, True),
    ("The Copper Lanes", "Northbound", 2022, "Glass Highway", "baja", ["unsteady beat", "many odd bars"], DROP_D,
     0, 174, "4/4", "distortion", 2, True),
    ("The Copper Lanes", "Northbound", 2022, "Paper Moons", "alta", [], DROP_D, 0, 110, "4/4", "overdrive", None,
     True),
    ("The Copper Lanes", "Northbound", 2022, "Static Hearts", "alta", [], DROP_D, 0, 132, "4/4", "overdrive", None,
     True),
    ("Trío Almendra", "Noches de Córdoba", 2021, "Callejón del Pañuelo", "alta", [], E, 35, 84, "4/4", "clean",
     None, True),
    ("Trío Almendra", "Noches de Córdoba", 2021, "Rumba del patio", "media", ["notes off the grid"], E, 35, 128,
     "4/4", "clean", None, True),
    ("Marea Baja", "Luces de feria", 2025, "Noria", None, [], None, 0, None, None, None, None, False),
    ("Marea Baja", "Luces de feria", 2025, "Algodón de azúcar", None, [], None, 0, None, None, None, None, False),
    ("Marea Baja", "Luces de feria", 2025, "La tómbola", None, [], None, 0, None, None, None, None, False),
]
MOTIVOS = {"unsteady beat": ("pulso inestable", "unsteady beat"),
           "doubtful downbeat": ("tiempo 1 dudoso", "doubtful downbeat"),
           "many odd bars": ("muchos compases irregulares", "many odd bars"),
           "notes off the grid": ("notas fuera de la rejilla", "notes off the grid")}
TONOS = {"clean": "clean (tono limpio de DLC Builder)", "overdrive": "overdrive (tono de DLC Builder)",
         "distortion": "distortion (tono de DLC Builder)"}


def audio(ruta, segundos, tags=None):
    """A quiet sine as audio (OGG or FLAC), with tags for the input files."""
    import numpy as np
    import soundfile as sf
    sr = 22050
    t = np.arange(int(segundos * sr)) / sr
    y = (0.1 * np.sin(2 * np.pi * 55 * t))[:, None].repeat(2, axis=1)
    sf.write(str(ruta), y, sr, format="OGG" if ruta.suffix == ".ogg" else "FLAC",
             subtype="VORBIS" if ruta.suffix == ".ogg" else "PCM_16")
    if tags:
        from mutagen.flac import FLAC
        f = FLAC(str(ruta))
        for k, v in tags.items():
            f[k] = v
        f.save()


def montar(base):
    salida, entrada = base / "output", base / "input"
    salida.mkdir(parents=True)
    entrada.mkdir()
    an0 = json.loads((FIXTURE / "analisis.json").read_text(encoding="utf-8"))
    ogg = base / "molde.ogg"
    audio(ogg, float(an0["duracion_ogg"]))
    for k, (art, alb, anio, tit, niv, mot, cuerdas, cents, bpm, metro, tono, nota, hecha) in enumerate(CANCIONES):
        nombre = f"{art} - {tit}"
        archivo = f"{nombre}.flac"
        audio(entrada / archivo, 3 + k, {"artist": art, "album": alb, "title": tit, "date": str(anio)})
        if not hecha:
            continue
        d = salida / nombre
        d.mkdir()
        for f in FIXTURE.iterdir():
            if f.name in ("guitar_test_RS2.xml", "verdad.json"):
                continue
            shutil.copy(f, d / f.name.replace(MOLDE, nombre))
        shutil.copy(ogg, d / f"{nombre}.ogg")
        shutil.copy(ogg, d / f"{nombre}_preview.ogg")
        (d / f"{nombre}.gp5").write_bytes(b"")
        an = json.loads((d / "analisis.json").read_text(encoding="utf-8"))
        an.update({"nombre": nombre, "cuerdas": cuerdas, "cents": cents, "origen_tono": TONOS[tono],
                   "marca_fiabilidad": False})
        an["meta"].update({"artista": art, "titulo": tit, "album": alb, "year": anio})
        (d / "analisis.json").write_text(json.dumps(an, ensure_ascii=False), encoding="utf-8")
        pr = d / f"{nombre}.rs2dlc"
        j = json.loads(pr.read_text(encoding="utf-8"))
        j["ArtistName"] = {"Value": art, "SortValue": c.a_ascii(art)}
        j["Title"] = {"Value": tit, "SortValue": c.a_ascii(tit)}
        j["AlbumName"] = {"Value": alb, "SortValue": c.a_ascii(alb)}
        for a in j["Arrangements"]:
            f = a["Fields"][0]
            if "XML" in f:
                f["XML"] = f["XML"].replace(MOLDE, nombre)
            if a["Case"] == "Instrumental":
                f["TuningPitch"] = round(440 * 2 ** (cents / 1200), 2)
        for clave in ("AudioFile", "AudioPreviewFile"):
            j[clave]["Path"] = j[clave]["Path"].replace(MOLDE, nombre)
        pr.write_text(json.dumps(j, ensure_ascii=False, indent=2), encoding="utf-8")
        dg = json.loads((d / "diagnostico.json").read_text(encoding="utf-8"))
        dg.update({"archivo": archivo, "artista": art, "titulo": tit, "titulo_original": tit,
                   "fecha": f"2026-12-{10 + k % 4:02d} 2{k % 4}:1{k % 6}"})
        dg.pop("huella", None)
        dg.pop("entrada", None)             # its size would not match the invented input file
        dg["fiabilidad"] = {"nivel": niv, "motivos": [c.T(*MOTIVOS[m]) for m in mot]}
        dg["beats"].update({"tempo_mediano": bpm, "compas_de_base": metro})
        if niv != "alta":                   # a few yellow and red bars on the per-bar map
            mapa = list((dg.get("compases_dudosos") or {}).get("mapa") or "")
            for i in range(3, len(mapa), 4 if niv == "baja" else 7):
                mapa[i] = "2" if niv == "baja" and i % 8 == 3 else "1"
            dg["compases_dudosos"]["mapa"] = "".join(mapa)
            dg["compases_dudosos"]["dudosos"] = sum(1 for x in mapa if x in "12")
        (d / "diagnostico.json").write_text(json.dumps(dg, ensure_ascii=False), encoding="utf-8")
        if nota:
            c.guardar_valoracion(d, bajo=nota, comentario="")
        psarc = f"{c.a_ascii(art).replace(' ', '')}_{c.a_ascii(tit).replace(' ', '')}_v1_p.psarc"
        afin = {28: "E", 27: "Eb", 26: "Drop D"}[cuerdas[0]]
        (d / "informe.txt").write_text(c.T(
            f"Canción: {nombre}  (nombre tomado de etiquetas ID3)\n\nPSARC: {psarc} (en la carpeta dlc)\n"
            f"PORTADA: incrustada en el mp3 | álbum: {alb} | año: {anio}\n\nAFINACIÓN: {afin}\n"
            f"TONO DEL BAJO EN EL JUEGO: {tono}\nARREGLO SIMPLIFICADO: sí, 'Alt. Bass' en el juego (una por pulso)\n"
            f"LETRA: sí, sincronizada (LRCLIB)\n\nTempo mediano: {bpm} BPM | compás: {metro}\n"
            f"Notas en la tablatura: {380 + 23 * k} | niveles de dificultad: 10\n",
            f"Song: {nombre}  (name taken from ID3 tags)\n\nPSARC: {psarc} (in the dlc folder)\n"
            f"ALBUM ART: embedded in the mp3 | album: {alb} | year: {anio}\n\nTUNING: {afin}\n"
            f"IN-GAME BASS TONE: {tono}\nSIMPLIFIED ARRANGEMENT: yes, 'Alt. Bass' in the game (one per beat)\n"
            f"LYRICS: yes, synced (LRCLIB)\n\nMedian tempo: {bpm} BPM | time signature: {metro}\n"
            f"Notes in the tab: {380 + 23 * k} | difficulty levels: 10\n"), encoding="utf-8")
    return salida, entrada


def guardar(app, nombre):
    svg = DESTINO / f"{nombre}-{IDIOMA}.svg"
    app.save_screenshot(str(svg))
    if shutil.which("rsvg-convert"):
        subprocess.run(["rsvg-convert", "-w", "1600", str(svg), "-o", str(svg.with_suffix(".png"))], check=True)
    print("  ", svg.with_suffix(".png").name)


async def capturar(salida, entrada):
    ui.archivos_input = lambda: sorted(entrada.iterdir())
    app = ui.AutoCdlc()
    async with app.run_test(size=(190, 42)) as pilot:
        app.salida = salida
        app.cargar_canciones()
        await pilot.pause(1.5)
        from textual.widgets import RichLog
        app.query_one("#registro", RichLog).clear()          # the "no cdlc-pack" notice of this sandbox
        tabla = app.query_one("#tabla")
        tabla.focus()
        fila = next(i for i, f in enumerate(app.filas) if f["titulo"] == "Sal en la herida")
        tabla.move_cursor(row=fila)
        await pilot.pause(0.5)
        guardar(app, "canciones")
        # reliability: worst first, then only medium and low
        col = type("K", (), {"value": "fiabilidad"})()
        app._ordenar(type("E", (), {"column_key": col})())
        await pilot.press("f")
        await pilot.pause(0.5)
        tabla.move_cursor(row=0)
        await pilot.pause(0.3)
        guardar(app, "fiabilidad")
        # Retouch with the tag
        app.action_retocar()
        await pilot.pause(0.6)
        app.screen.query_one("#marca").value = "yes"
        app.screen.query_one("#marca").focus()
        await pilot.pause(0.5)
        guardar(app, "retocar")
        await pilot.press("escape")
        await pilot.pause(0.3)
        for _ in range(3):
            await pilot.press("f")
        app.orden = [("artista", False), ("album", False), ("titulo", False)]
        app.pintar_tabla()
        # rating window
        fila = next(i for i, f in enumerate(app.filas) if f["titulo"] == "Puerto de invierno")
        tabla.move_cursor(row=fila)
        await pilot.pause(0.3)
        await pilot.press("p")
        await pilot.pause(0.6)
        guardar(app, "valorar")
        await pilot.press("escape")
        await pilot.pause(0.3)
        # viewer with a corrected note
        fila = next(i for i, f in enumerate(app.filas) if f["titulo"] == "Sal en la herida")
        tabla.move_cursor(row=fila)
        await pilot.pause(0.3)
        app.action_visor()
        await pilot.pause(1.0)
        for _ in range(9):
            await pilot.press("right")
        await pilot.press("plus")
        await pilot.pause(0.3)
        for _ in range(4):
            await pilot.press("right")
        await pilot.pause(0.5)
        guardar(app, "visor")
        visor = app.screen
        visor.corr = {"notas": {}, "mover": {}, "mal": [], "secciones": None}      # nothing saved
        visor.dismiss(None)
        await pilot.pause(0.5)
        # batch: the new album ticked, processed songs with tuning and reliability
        app.query_one("TabbedContent").active = "tab-tanda"
        await pilot.pause(0.5)
        app.cargar_archivos()
        await pilot.pause(1.0)
        app._q("#arbol").focus()
        await pilot.pause(0.3)
        guardar(app, "tanda")
        # batch running (lines fed by hand, as auto_cdlc prints them)
        from textual.widgets import ContentSwitcher, Button
        marcadas = [i for i in app.items if i["marcada"]]
        app.tanda = {i["ruta"].name: i for i in marcadas}
        app.hechas_tanda = []
        for i in app.items:
            i["resultado"] = ("[dim]" + c.T("en cola", "queued") + "[/dim]") if i["marcada"] else None
        app._q("#tanda-derecha", ContentSwitcher).current = "tanda-progreso"
        app._q("#p-total").update(total=len(marcadas), progress=0)
        app._q("#t-empezar", Button).disabled = True
        app._q("#t-parar", Button).disabled = False
        app.valorar_tanda = False
        n = len(marcadas)
        lineas = [f"[1/{n}] {marcadas[0]['ruta'].name}  (Marea Baja > Luces de feria)",
                  f"  Marea Baja - {marcadas[0]['titulo']}  " + c.T("(de etiquetas ID3)", "(from ID3 tags)"),
                  "  [1/6] " + c.T("Separando el bajo y detectando beats...", "Separating the bass and finding the beats..."),
                  "  [2/6] " + c.T("Compases...", "Bars..."),
                  "  [3/6] " + c.T("Transcribiendo notas...", "Transcribing notes..."),
                  "  [4/6] " + c.T("Cuantizando y digitando...", "Quantising and fingering..."),
                  "  [5/6] " + c.T("Escribiendo archivos...", "Writing files..."),
                  "  [6/6] " + c.T("Compilando el .psarc (Wwise + DD)...", "Building the .psarc (Wwise + DD)..."),
                  "  OK: " + c.T("412 notas, 126 BPM, dudosas 7% | E estándar | psarc OK",
                                 "412 notes, 126 BPM, doubtful 7% | E standard | psarc OK"),
                  f"[2/{n}] {marcadas[1]['ruta'].name}  (Marea Baja > Luces de feria)",
                  "  [1/6] " + c.T("Separando el bajo y detectando beats...", "Separating the bass and finding the beats..."),
                  "  [2/6] " + c.T("Compases...", "Bars..."),
                  "  [3/6] " + c.T("Transcribiendo notas...", "Transcribing notes...")]
        noria = salida / f"Marea Baja - {marcadas[0]['titulo']}"
        shutil.copytree(salida / "Los Faros del Sur - La última ola", noria)
        for f in list(noria.iterdir()):
            f.rename(noria / f.name.replace("Los Faros del Sur - La última ola", noria.name))
        marcadas[0]["carpeta"] = noria
        app.proceso = object()
        for l in lineas:
            app._linea_tanda(l)
        await pilot.pause(0.5)
        guardar(app, "progreso")
        app.proceso = None


def main():
    DESTINO.mkdir(parents=True, exist_ok=True)
    base = Path(tempfile.mkdtemp(prefix="auto-cdlc-capturas-"))
    try:
        salida, entrada = montar(base)
        asyncio.run(capturar(salida, entrada))
    finally:
        shutil.rmtree(base, ignore_errors=True)


if __name__ == "__main__":
    main()
