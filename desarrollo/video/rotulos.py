"""
rotulos.py - Title cards and on-screen captions for the demo video (roadmap C3), 1920x1080, in the style of
docs/img/social-preview.png, plus a draft cut (animatic) with the interface captures of desarrollo/capturas.py and
placeholders for the shots recorded by hand.

    python desarrollo/video/rotulos.py CAPTURAS SALIDA

CAPTURAS: the folder where capturas.py left its PNGs (English ones: *-en.png). SALIDA gets:
    00-intro.png, 99-end.png                 full-screen cards
    lt-*.png                                 captions (transparent PNG, to lay over a recording)
    shot-*.png                               the stills used in the draft cut, caption included
    borrador.mp4                             the draft cut (needs ffmpeg); placeholder slates for the shots to record
Needs cairocffi (pip install cairocffi) and the Inter font.
"""
import math
import subprocess
import sys
from pathlib import Path

import cairocffi as cairo

W, H = 1920, 1080
FONDO = (0x17 / 255, 0x1b / 255, 0x22 / 255)
NARANJA = (0xf2 / 255, 0xa6 / 255, 0x4b / 255)
VERDE = (0x4c / 255, 0xc7 / 255, 0x6b / 255)
AMARILLO = (0xf0 / 255, 0xc8 / 255, 0x3c / 255)
ROJO = (0xe0 / 255, 0x45 / 255, 0x5a / 255)
BLANCO = (0.96, 0.96, 0.97)
GRIS = (0.62, 0.65, 0.70)
FUENTE = "Inter"

# (file, main line, second line or None, step number or None)
CAPTIONS = [
    ("lt-1-input", "Drop your mp3 in the input folder", None, 1),
    ("lt-2-batch", "Tick it in the Batch tab and press Start", "About 3–4 minutes per song · no graphics card needed", 2),
    ("lt-3-light", "A reliability light for every song", "SEMAFORO", 3),
    ("lt-3b-bars", "Yellow and red bars: worth a look", "Sort and filter by reliability (key f)", None),
    ("lt-4-viewer", "Listen along in the tab viewer", "Wrong octave? Press +  ·  g rebuilds the .psarc in seconds", 4),
    ("lt-5-game", "Play it in Rocksmith 2014", "Dynamic difficulty · amp tone · lyrics · album art", 5),
    ("lt-6-guitar", "Experimental: guitar accompaniment", "Rhythm path · chords of the mix, not a transcription", None),
]


def texto(cr, x, y, s, tam, color, peso=cairo.FONT_WEIGHT_NORMAL):
    cr.select_font_face(FUENTE, cairo.FONT_SLANT_NORMAL, peso)
    cr.set_font_size(tam)
    cr.set_source_rgb(*color)
    cr.move_to(x, y)
    cr.show_text(s)
    return cr.text_extents(s)[4]          # x advance


def caja_redonda(cr, x, y, w, h, r):
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def barras(cr, x, y, llenas, color, alto=26):
    """The traffic light as the interface draws it: three bars, full ones coloured, empty ones outlined."""
    for i in range(3):
        bx = x + i * 30
        if i < llenas:
            cr.set_source_rgb(*color)
            cr.rectangle(bx, y, 24, alto)
            cr.fill()
        else:
            cr.set_source_rgb(*color)
            cr.set_line_width(3)
            cr.rectangle(bx + 1.5, y + 1.5, 21, alto - 3)
            cr.stroke()
    return 90


def caption(cr, linea1, linea2, paso):
    """Lower third: dark translucent band at the bottom left, step pill, main line and a second line."""
    alto = 150 if linea2 else 104
    y0 = H - 60 - alto
    cr.select_font_face(FUENTE, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(50)
    ancho = cr.text_extents(linea1)[4]
    if linea2 and linea2 != "SEMAFORO":
        cr.set_font_size(32)
        ancho = max(ancho, cr.text_extents(linea2)[4])
    elif linea2 == "SEMAFORO":
        ancho = max(ancho, 900)
    ancho += 80 + (96 if paso else 0)
    cr.set_source_rgba(*FONDO, 0.88)
    caja_redonda(cr, 60, y0, ancho, alto, 18)
    cr.fill()
    cr.set_source_rgb(*NARANJA)
    cr.rectangle(60, y0 + 18, 6, alto - 36)
    cr.fill()
    x = 100
    if paso:
        cr.set_source_rgb(*NARANJA)
        cr.arc(x + 32, y0 + 56, 32, 0, 2 * math.pi)
        cr.fill()
        cr.select_font_face(FUENTE, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(40)
        e = cr.text_extents(str(paso))
        texto(cr, x + 32 - e[4] / 2 - e[0], y0 + 56 + e[3] / 2, str(paso), 40, FONDO, cairo.FONT_WEIGHT_BOLD)
        x += 96
    texto(cr, x, y0 + 74, linea1, 50, BLANCO, cairo.FONT_WEIGHT_BOLD)
    if linea2 == "SEMAFORO":
        y = y0 + 98
        for llenas, color, nombre in ((3, VERDE, "high"), (2, AMARILLO, "medium"), (1, ROJO, "low")):
            x += barras(cr, x, y, llenas, color) + 14
            x += texto(cr, x, y + 23, nombre, 32, color, cairo.FONT_WEIGHT_BOLD) + 46
    elif linea2:
        texto(cr, x, y0 + 122, linea2, 32, GRIS)


def lienzo(transparente=False):
    s = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)
    cr = cairo.Context(s)
    if not transparente:
        cr.set_source_rgb(*FONDO)
        cr.paint()
    return s, cr


def tarjeta_inicio(ruta):
    s, cr = lienzo()
    texto(cr, 160, 400, "auto-cdlc", 150, BLANCO, cairo.FONT_WEIGHT_BOLD)
    texto(cr, 166, 490, "Rocksmith 2014 CDLC creator", 64, NARANJA, cairo.FONT_WEIGHT_BOLD)
    x = texto(cr, 166, 590, "mp3  →  bass .psarc", 56, BLANCO, cairo.FONT_WEIGHT_BOLD)
    texto(cr, 166, 700, "From an mp3 to playing it on your bass", 40, GRIS)
    s.write_to_png(str(ruta))


def tarjeta_final(ruta):
    s, cr = lienzo()
    texto(cr, 160, 300, "auto-cdlc", 120, BLANCO, cairo.FONT_WEIGHT_BOLD)
    y = 420
    for linea in ("Free · open source · runs on your PC", "Windows · Linux · macOS (beta)",
                  "Bass tab with dynamic difficulty, tone, lyrics and album art",
                  "For personal practice: please don't upload what it makes"):
        cr.set_source_rgb(*VERDE)
        cr.arc(180, y - 14, 9, 0, 2 * math.pi)
        cr.fill()
        texto(cr, 210, y, linea, 44, BLANCO)
        y += 80
    texto(cr, 160, 900, "github.com/fesaje/auto-cdlc", 60, NARANJA, cairo.FONT_WEIGHT_BOLD)
    s.write_to_png(str(ruta))


def lower_third(ruta, l1, l2, paso):
    s, cr = lienzo(transparente=True)
    caption(cr, l1, l2, paso)
    s.write_to_png(str(ruta))


def still(ruta, captura, l1, l2, paso):
    """A capture centred on the dark background, scaled to fit above the caption, with the caption."""
    s, cr = lienzo()
    img = cairo.ImageSurface.create_from_png(str(captura))
    esc = min((W - 160) / img.get_width(), (H - 300) / img.get_height())
    cr.save()
    x = (W - img.get_width() * esc) / 2
    cr.translate(x, 50)
    cr.scale(esc, esc)
    cr.set_source_surface(img, 0, 0)
    cr.paint()
    cr.restore()
    if l1:
        caption(cr, l1, l2, paso)
    s.write_to_png(str(ruta))


def pizarra(ruta, titulo, lineas, l1=None, l2=None, paso=None):
    """Placeholder slate for a shot recorded by hand."""
    s, cr = lienzo()
    cr.set_source_rgb(*GRIS)
    cr.set_line_width(4)
    cr.set_dash([18, 14])
    caja_redonda(cr, 120, 90, W - 240, 640, 24)
    cr.stroke()
    cr.set_dash([])
    texto(cr, 180, 200, "YOUR RECORDING", 40, NARANJA, cairo.FONT_WEIGHT_BOLD)
    texto(cr, 180, 290, titulo, 64, BLANCO, cairo.FONT_WEIGHT_BOLD)
    y = 380
    for l in lineas:
        texto(cr, 180, y, l, 38, GRIS)
        y += 60
    if l1:
        caption(cr, l1, l2, paso)
    s.write_to_png(str(ruta))


def main():
    capturas, salida = Path(sys.argv[1]), Path(sys.argv[2])
    salida.mkdir(parents=True, exist_ok=True)
    tarjeta_inicio(salida / "00-intro.png")
    tarjeta_final(salida / "99-end.png")
    cap = {k: (l1, l2, p) for k, l1, l2, p in CAPTIONS}
    for k, (l1, l2, p) in cap.items():
        lower_third(salida / f"{k}.png", l1, l2, p)
    # the draft cut: (still, seconds)
    plan = [("00-intro.png", 5)]
    pizarra(salida / "shot-1.png", "Explorer: the mp3 goes into input",
            ["Drag one mp3 into auto-cdlc's input folder.", "5–7 s."], *cap["lt-1-input"])
    plan.append(("shot-1.png", 7))
    still(salida / "shot-2a.png", capturas / "tanda-en.png", *cap["lt-2-batch"])
    still(salida / "shot-2b.png", capturas / "progreso-en.png", *cap["lt-2-batch"])
    plan += [("shot-2a.png", 5), ("shot-2b.png", 7)]
    still(salida / "shot-3a.png", capturas / "canciones-en.png", *cap["lt-3-light"])
    still(salida / "shot-3b.png", capturas / "fiabilidad-en.png", *cap["lt-3b-bars"])
    plan += [("shot-3a.png", 7), ("shot-3b.png", 6)]
    still(salida / "shot-4.png", capturas / "visor-en.png", *cap["lt-4-viewer"])
    plan.append(("shot-4.png", 18))
    pizarra(salida / "shot-5.png", "Rocksmith: the song in the list, then playing it",
            ["Song list (the new song, its album art), Learn a Song on bass,",
             "a few seconds of the highway. 20–25 s."], *cap["lt-5-game"])
    plan.append(("shot-5.png", 22))
    pizarra(salida / "shot-6.png", "Rocksmith: the Rhythm path",
            ["My career → path selector → Rhythm, the same song:", "the chord shapes going by. 12–15 s."],
            *cap["lt-6-guitar"])
    plan.append(("shot-6.png", 14))
    plan.append(("99-end.png", 8))
    lista = salida / "plan.txt"
    lista.write_text("".join(f"file '{salida / f}'\nduration {d}\n" for f, d in plan)
                     + f"file '{salida / plan[-1][0]}'\n", encoding="utf-8")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lista),
                    "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
                    str(salida / "borrador.mp4")], check=True)
    lista.unlink()
    print(f"{sum(d for _, d in plan)} s ->", salida / "borrador.mp4")


if __name__ == "__main__":
    main()
