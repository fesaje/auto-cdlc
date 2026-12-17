"""
demo.py - The whole demo video made from the interface, with invented songs, no recording needed (roadmap C3).

    python desarrollo/video/demo.py SALIDA [--juego CLIP.mp4]

Drives auto-cdlc.bat's interface without a screen (the same invented songs as desarrollo/capturas.py), takes a
screenshot after every step (cursor moving, filters, the viewer, a correction, the batch running), lays the captions
of rotulos.py over them and joins everything with ffmpeg into SALIDA/demo.mp4 (1920x1080, ~65 s, English).
With --juego, a clip recorded in the game is inserted before the end card (scaled to 1080p, its own sound muted).
Needs the repo's .venv (Textual), rsvg-convert, cairocffi, the Inter font and ffmpeg.
"""
import asyncio
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
SALIDA = Path(sys.argv[1] if len(sys.argv) > 1 else "demo").resolve()
JUEGO = Path(sys.argv[sys.argv.index("--juego") + 1]).resolve() if "--juego" in sys.argv else None
sys.argv = [sys.argv[0], "en", str(SALIDA / "frames")]       # capturas.py reads language and folder from here
sys.path.insert(0, str(AQUI))
sys.path.insert(0, str(AQUI.parent))
import capturas  # noqa: E402  (sets the language and imports ui)
import rotulos as r  # noqa: E402

c, ui = capturas.c, capturas.ui
CAP = {k: (l1, l2, p) for k, l1, l2, p in r.CAPTIONS}
CAP["batch"] = ("Put your mp3s in input, tick them in the Batch tab", None, 1)
CAP["run"] = ("Press Start and let it run", "About 3–4 minutes per song · no graphics card needed", 2)
CAP["rate"] = ("Rate each song from 1 to 5", "Bass and guitar, with a short comment (key p)", None)
CAP["fix"] = ("Fixed: an octave up, one key", "g rebuilds the .psarc in seconds, straight into Rocksmith", 4)
PLAN = []          # (png, seconds)


async def grabar(app, pilot, clave, segundos):
    """Screenshot of the interface now, with the caption of `clave`, held `segundos`."""
    await pilot.pause(0.15)
    n = len(PLAN)
    svg = SALIDA / "frames" / f"f{n:03d}.svg"
    app.save_screenshot(str(svg))
    png = svg.with_suffix(".png")
    subprocess.run(["rsvg-convert", "-w", "1600", str(svg), "-o", str(png)], check=True)
    svg.unlink()
    still = SALIDA / "frames" / f"s{n:03d}.png"
    r.still(still, png, *CAP[clave])
    png.unlink()
    PLAN.append((still, segundos))


async def rodar(salida, entrada):
    from textual.widgets import Button, ContentSwitcher, RichLog
    ui.archivos_input = lambda: sorted(entrada.iterdir())
    app = ui.AutoCdlc()
    async with app.run_test(size=(190, 42)) as pilot:
        app.salida = salida
        app.cargar_canciones()
        await pilot.pause(1.5)
        app.query_one("#registro", RichLog).clear()
        # 1. the batch: new album ticked
        app.query_one("TabbedContent").active = "tab-tanda"
        await pilot.pause(0.5)
        app.cargar_archivos()
        await pilot.pause(1.0)
        arbol = app._q("#arbol")
        arbol.focus()
        await grabar(app, pilot, "batch", 2.5)
        for _ in range(3):
            await pilot.press("down")
            await grabar(app, pilot, "batch", 0.5)
        # 2. running (the lines auto_cdlc prints, fed one by one)
        marcadas = [i for i in app.items if i["marcada"]]
        app.tanda = {i["ruta"].name: i for i in marcadas}
        app.hechas_tanda = []
        for i in app.items:
            i["resultado"] = ("[dim]queued[/dim]") if i["marcada"] else None
        app._q("#tanda-derecha", ContentSwitcher).current = "tanda-progreso"
        app._q("#p-total").update(total=len(marcadas), progress=0)
        app._q("#t-empezar", Button).disabled = True
        app._q("#t-parar", Button).disabled = False
        app.valorar_tanda = False
        primera = marcadas[0]
        nueva = salida / f"Marea Baja - {primera['titulo']}"
        shutil.copytree(salida / "Los Faros del Sur - La última ola", nueva)
        for f in list(nueva.iterdir()):
            f.rename(nueva / f.name.replace("Los Faros del Sur - La última ola", nueva.name))
        primera["carpeta"] = nueva
        app.proceso = object()
        n = len(marcadas)
        pasos = [f"[1/{n}] {primera['ruta'].name}  (Marea Baja > Luces de feria)",
                 f"  Marea Baja - {primera['titulo']}  (from ID3 tags)",
                 "  [1/6] Separating the bass and finding the beats...", "  [2/6] Bars...",
                 "  [3/6] Transcribing notes...", "  [4/6] Quantising and fingering...",
                 "  [5/6] Writing files...", "  [6/6] Building the .psarc (Wwise + DD)...",
                 "  OK: 412 notes, 126 BPM, doubtful 7% | E standard | psarc OK",
                 f"[2/{n}] {marcadas[1]['ruta'].name}  (Marea Baja > Luces de feria)",
                 "  [1/6] Separating the bass and finding the beats..."]
        for k, linea in enumerate(pasos):
            app._linea_tanda(linea)
            await grabar(app, pilot, "run", 1.6 if k in (2, 8) else 0.7)
        app.proceso = None
        shutil.rmtree(nueva)                  # a copy of another song: not shown twice in Songs
        # 3. songs: the traffic light, moving down, then the filter
        app.query_one("TabbedContent").active = "tab-canciones"
        await pilot.pause(0.5)
        app.cargar_canciones()
        await pilot.pause(1.0)
        tabla = app.query_one("#tabla")
        tabla.focus()
        tabla.move_cursor(row=0)
        await grabar(app, pilot, "lt-3-light", 2.0)
        for fila in range(1, 8):
            tabla.move_cursor(row=fila)
            await grabar(app, pilot, "lt-3-light", 0.9 if app.filas[fila]["fiabilidad"] != "alta" else 0.45)
        await pilot.press("f")
        await grabar(app, pilot, "lt-3b-bars", 2.5)
        await pilot.press("f")
        await grabar(app, pilot, "lt-3b-bars", 1.5)
        while app.filtro_fiab is not None:
            await pilot.press("f")
        await pilot.pause(0.3)
        # 4. the viewer: walk along the notes, fix an octave
        fila = next(i for i, f in enumerate(app.filas) if f["titulo"] == "Sal en la herida")
        tabla.move_cursor(row=fila)
        await pilot.pause(0.3)
        app.action_visor()
        await pilot.pause(1.0)
        await grabar(app, pilot, "lt-4-viewer", 1.5)
        for _ in range(9):
            await pilot.press("right")
            await grabar(app, pilot, "lt-4-viewer", 0.35)
        await pilot.press("plus")
        await grabar(app, pilot, "fix", 3.0)
        visor = app.screen
        visor.corr = {"notas": {}, "mover": {}, "mal": [], "secciones": None}
        visor.dismiss(None)
        await pilot.pause(0.5)
        # 5. rating
        fila = next(i for i, f in enumerate(app.filas) if f["titulo"] == "Puerto de invierno")
        tabla.move_cursor(row=fila)
        await pilot.pause(0.3)
        await pilot.press("p")
        await pilot.pause(0.6)
        await grabar(app, pilot, "rate", 2.5)
        await pilot.press("escape")


def main():
    (SALIDA / "frames").mkdir(parents=True, exist_ok=True)
    r.tarjeta_inicio(SALIDA / "frames" / "intro.png")
    r.tarjeta_final(SALIDA / "frames" / "end.png")
    PLAN.append((SALIDA / "frames" / "intro.png", 4))
    base = Path(tempfile.mkdtemp(prefix="auto-cdlc-demo-"))
    try:
        salida, entrada = capturas.montar(base)
        asyncio.run(rodar(salida, entrada))
    finally:
        shutil.rmtree(base, ignore_errors=True)
    lista = SALIDA / "frames" / "plan.txt"
    lista.write_text("".join(f"file '{f}'\nduration {d}\n" for f, d in PLAN) + f"file '{PLAN[-1][0]}'\n",
                     encoding="utf-8")
    interfaz = SALIDA / "frames" / "interfaz.mp4"
    x264 = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30"]
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista),
                    "-vf", "fps=30", *x264, str(interfaz)], check=True)
    partes = [interfaz]
    if JUEGO:
        juego = SALIDA / "frames" / "juego.mp4"
        r.lower_third(SALIDA / "frames" / "lt-juego.png", *CAP["lt-5-game"])
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(JUEGO), "-i",
                        str(SALIDA / "frames" / "lt-juego.png"), "-filter_complex",
                        "[0:v]scale=1920:1080:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:(oh-ih)/2,"
                        "fps=30[v];[v][1:v]overlay=0:0", "-an", *x264, str(juego)], check=True)
        partes.append(juego)
    fin = SALIDA / "frames" / "fin.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", "6", "-i",
                    str(SALIDA / "frames" / "end.png"), "-vf", "fps=30", *x264, str(fin)], check=True)
    partes.append(fin)
    union = SALIDA / "frames" / "partes.txt"
    union.write_text("".join(f"file '{p}'\n" for p in partes), encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(union),
                    "-c", "copy", "-movflags", "+faststart", str(SALIDA / "demo.mp4")], check=True)
    shutil.rmtree(SALIDA / "frames")
    print(f"{sum(d for _, d in PLAN) + 6} s (+ the game clip) ->", SALIDA / "demo.mp4")


if __name__ == "__main__":
    main()
