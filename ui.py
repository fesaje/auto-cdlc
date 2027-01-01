"""
ui.py - Text interface for auto-cdlc (launched by auto-cdlc.bat).

Three tabs:
  Songs     processed songs with their reliability, tempo, tuning, tone...; retouch them (tone, pick,
            scroll speed, simplified arrangement, starting difficulty) and rebuild the .psarc in seconds,
            open their folder or listen to the click / A-B tracks. v (or Enter) opens the tab viewer
            (visor.py): play along, fix notes and bars, name the sections.
  Batch     pick songs from 'input', choose the settings and process them, watching the progress.
  Settings  edit config.txt with proper fields.

The heavy lifting is done by auto_cdlc.py: batches run as a separate process (the same as
process.bat --no-questions), retouching calls auto_cdlc.regenerar in a background thread.
"""
import json
import os
import subprocess
import sys
import threading
from pathlib import Path

from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import (Button, ContentSwitcher, DataTable, Footer, Header, Input, Label, ProgressBar,
                             RichLog, Select, Static, Switch, TabbedContent, TabPane, Tree)

import auto_cdlc as c
from rich.markup import escape

CONF = c.entorno_basico()        # language first: the labels below depend on it
T = c.T
TONOS = ["auto", "clean", "clean_pick", "overdrive", "distortion", "fuzz"]
SIMPLE = {"no": None, "bar": 0, "half": 1, "beat": 2, "eighth": 3}
NOMBRE_SIMPLE = {"no": ("no", "no"), "bar": ("bar (1 nota por compás)", "bar (1 note per bar)"),
                 "half": ("half (1 nota cada 2 pulsos)", "half (1 note every 2 beats)"),
                 "beat": ("beat (1 nota por pulso)", "beat (1 note per beat)"),
                 "eighth": ("eighth (1 nota por corchea)", "eighth (1 note per eighth)")}
SIMPLE_INV = {v: k for k, v in SIMPLE.items()}
NIVEL = {"alta": ("high", "green"), "media": ("medium", "yellow"), "baja": ("low", "red")}
# Roadmap C3 (A16): the reliability traffic light. The bars read without colour too (full = high, empty = low);
# ■ and □ are in every console font (WGL4), the same ■ as the per-bar map.
SIMBOLO_FIAB = {"alta": "■■■", "media": "■■□", "baja": "■□□"}
# Reliability filter (key f, and the "Rel." button): all -> to check (medium and low) -> low -> high -> all
FILTROS_FIAB = [None, "revisar", "baja", "alta"]
NOMBRE_FILTRO_FIAB = {None: ("todas", "all"), "revisar": ("media y baja", "medium and low"),
                      "baja": ("solo baja", "low only"), "alta": ("solo alta", "high only")}


def fiab_txt(nivel, palabra=True):
    """Reliability as the table and the tree show it: coloured bars (and the word), '?' when unknown."""
    if nivel not in SIMBOLO_FIAB:
        return "[dim]?[/dim]"
    color = NIVEL[nivel][1]
    return f"[{color}]{SIMBOLO_FIAB[nivel]}" + (f" {T(nivel, NIVEL[nivel][0])}" if palabra else "") + f"[/{color}]"


def pasa_fiab(nivel, filtro):
    """True if a song of this reliability passes the reliability filter."""
    if filtro is None:
        return True
    if filtro == "revisar":
        return nivel in ("media", "baja")
    return nivel == filtro


def palabras_fiab(nivel):
    """Words the text filters accept for a reliability: 'fiab:baja' / 'rel:low' (and the other levels)."""
    if nivel not in NIVEL:
        return ""
    return f" fiab:{nivel} rel:{NIVEL[nivel][0]}"


def abrir(ruta):
    """Opens a file or folder with the system's default program."""
    try:
        if os.name == "nt":
            os.startfile(str(ruta))                                  # noqa: S606
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(ruta)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def canciones(salida, progreso=None):
    """Processed songs in the output folder, newest first, with what the songs table shows.
    progreso(done, total), if given, is called for each folder read (the loading line at the bottom)."""
    filas = []
    carpetas = [d for d in Path(salida).iterdir() if d.is_dir()] if Path(salida).is_dir() else []
    for k, carpeta in enumerate(carpetas):
        if progreso:
            progreso(k, len(carpetas))
        info = c.leer_cancion(carpeta)
        if info is None:
            continue
        d = info["diag"]
        b = d.get("beats", {})
        afin = c.afinacion_cancion(carpeta, info["analisis"], d)
        pr = info["datos"]
        campo = lambda k: ((pr.get(k) or {}).get("Value") or "").strip()
        filas.append({
            "carpeta": carpeta, "info": info,
            "nombre": carpeta.name,
            "artista": campo("ArtistName") or carpeta.name.split(" - ")[0],
            "album": campo("AlbumName"),
            "titulo": c.quitar_marca_fiabilidad(campo("Title")) or carpeta.name.split(" - ", 1)[-1],
            "titulo_juego": campo("Title"),                   # C3: with the reliability tag when it is on
            "fiabilidad": (d.get("fiabilidad") or {}).get("nivel"),
            "motivos": (d.get("fiabilidad") or {}).get("motivos") or [],
            "bpm": b.get("tempo_mediano"),
            "metro": b.get("compas_de_base"),
            "afinacion": afin["nombre"] if afin else None,   # AFINACIONES name (the viewer's header)
            "afin": afin,                                     # D8: short label, cents and sort key; None = "?"
            "tono": info["tono"],
            "pua": info["pua"],
            "velocidad": info["velocidad"],
            "simple": info["simple"],
            "fecha": d.get("fecha") or "",
            "completo": info["completo"],
        })
    return filas


def mapa_compases(cc, ancho=30):
    """Per-bar confidence map (diagnostico.json, since 0.7): one square per bar, green if nothing looks wrong,
    yellow with one warning, red with two or more. Bar 1 is the empty COUNT bar. Lines start with their bar."""
    if not cc or not cc.get("mapa"):
        return ""
    colores = {"0": "green", "1": "yellow", "2": "red"}
    m = cc["mapa"]
    lineas = [T(f"[b]Compases[/b]: {cc.get('dudosos', 0)} de {cc.get('compases', len(m) - 1)} para revisar "
                "[dim](verde bien, amarillo y rojo: mira el informe)[/dim]",
                f"[b]Bars[/b]: {cc.get('dudosos', 0)} of {cc.get('compases', len(m) - 1)} worth checking "
                "[dim](green fine, yellow and red: see the report)[/dim]")]
    for i in range(0, len(m), ancho):
        celdas = ""
        for k, ch in enumerate(m[i:i + ancho]):
            if k and k % 10 == 0:
                celdas += " "
            celdas += f"[{colores[ch]}]■[/]" if ch in colores else "[dim]·[/]"
        lineas.append(f"{i + 1:>4} {celdas}")
    return "\n".join(lineas)


# Songs table columns: (key, Spanish label, English label). The key is also what the column sorts by.
COLUMNAS = [("elegida", "✓", "✓"), ("artista", "Artista", "Artist"), ("album", "Álbum", "Album"), ("titulo", "Canción", "Song"),
            ("fiabilidad", "Fiab.", "Rel."), ("bpm", "BPM", "BPM"), ("metro", "Compás", "Time"),
            ("afinacion", "Afinación", "Tuning"), ("tono", "Tono", "Tone"), ("pua", "Púa", "Pick"),
            ("velocidad", "Scroll", "Scroll"), ("simple", "Simpl.", "Simple"), ("fecha", "Fecha", "Date")]
ANCHO = {"elegida": 3, "artista": 22, "album": 22, "titulo": 28}   # long names are cut so the other columns stay visible
ORDEN_FIABILIDAD = {"alta": 0, "media": 1, "baja": 2}


def normal(texto):
    """Lowercase without accents, for sorting and filtering ("Álbum" == "album")."""
    import unicodedata
    return unicodedata.normalize("NFKD", texto or "").encode("ascii", "ignore").decode().lower().strip()


def clave_orden(col):
    """Sort key for a column: text case- and accent-insensitive, numbers as numbers, blanks last."""
    def k(f):
        v = f.get(col)
        if col == "fiabilidad":                  # unknown ("?") is a blank: last both ways
            v = ORDEN_FIABILIDAD.get(v)
        elif col == "afinacion":                 # D8: by pitch, highest first (E, Drop D, Eb, Drop C#, D...)
            v = (f.get("afin") or {}).get("orden")
        elif col == "tono":
            v = (v or "").split(" (")[0]
        elif col == "simple":
            v = -1 if v is None else (v if isinstance(v, int) else 9)
        if v is None or v == "":
            return (1, "")
        if isinstance(v, (int, float, bool)):
            return (0, float(v))
        return (0, normal(str(v)))
    return k


def afin_corta(afin):
    """Short tuning label for a table or tree ("Eb", "Drop D", "E +45¢"), "?" when the song has no tuning data."""
    return afin["corta"] if afin else "?"


def afin_larga(afin):
    """Tuning in words for the song's panel and the filter: name, and the cents if the recording is out of tune."""
    if not afin:
        return T("? (sin dato: canción procesada con una versión antigua)", "? (no data: song processed with an old version)")
    nombre = c.afin_txt(afin["nombre"]) if afin["nombre"] else afin["base"] + " " + \
        T("(afinación poco común)", "(unusual tuning)")
    if afin["cents"]:
        nombre += T(f", {afin['cents']:+d} cents (la grabación está desafinada: Tuning Pitch en el juego)",
                    f", {afin['cents']:+d} cents (the recording is out of tune: Tuning Pitch in the game)")
    return nombre


def coincide(f, palabras):
    """True if every word of the filter appears in the song's artist, album, title, tuning or tone."""
    texto = normal(" ".join(str(f.get(k) or "") for k in ("artista", "album", "titulo", "tono"))
                   + " " + afin_corta(f.get("afin")) + " " + (c.afin_txt(f["afinacion"]) if f.get("afinacion") else "")
                   + palabras_fiab(f.get("fiabilidad")))
    return all(p in texto for p in palabras)


# ---------------------------------------------------------------- batch: songs in input as a tree
CARPETAS_HECHAS = {"processed", "discarded", "procesadas", "descartadas"}   # mover_entradas() puts them there
ESTADOS = {"nueva": ("nueva", "new"), "procesada": ("procesada", "processed"),
           "fallo": ("falló antes", "failed before"), "sin_bajo": ("sin bajo", "no bass")}
ESTADOS_PLURAL = {"nueva": ("nuevas", "new"), "procesada": ("procesadas", "processed"),
                  "fallo": ("fallaron antes", "failed before"), "sin_bajo": ("sin bajo", "no bass")}


def archivos_input():
    """Audio files in input and its subfolders, leaving out the ones already moved to processed/discarded."""
    entrada = c.AQUI / "input"
    if not entrada.is_dir():
        return []
    return sorted(p for p in entrada.rglob("*") if p.is_file() and p.suffix.lower() in c.EXTENSIONES
                  and not (set(x.lower() for x in p.relative_to(entrada).parts[:-1]) & CARPETAS_HECHAS))


GIRO = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"          # spinner of the loading line


def duracion_audio(p):
    try:
        from mutagen import File
        return float(File(str(p)).info.length)
    except Exception:
        return None


def leer_archivos(salida, progreso=None):
    """Reads input (and its subfolders): artist, album and title of each file from its tags, and whether it
    is new, already processed, failed before or had no bass. New ones come ticked. progreso(done, total)."""
    _, fallidas, sin_bajo = c.historial(salida)
    items = []
    archivos = archivos_input()
    for n_, p in enumerate(archivos):
        if progreso:
            progreso(n_, len(archivos))
        carpeta, afin, fiab = None, None, None
        try:
            artista, titulo, _, et = c.metadatos(p)
            album = c._album_de(p, et)
            nombre, carpeta = c.destino(p, salida)[:2]
            hecha = (carpeta / f"{nombre}.gp5").exists()
            afin = c.afinacion_cancion(carpeta) if hecha else None     # D8: read from its folder, no analysis
            fiab = c.fiabilidad_cancion(carpeta) if hecha else None    # C3: its reliability, from diagnostico.json
        except Exception:
            artista, titulo, album, hecha = T("Desconocido", "Unknown"), p.stem, "", False
        estado = ("procesada" if hecha else "sin_bajo" if p.name in sin_bajo
                  else "fallo" if p.name in fallidas else "nueva")
        items.append({"ruta": p, "artista": artista, "album": album or T("(sin álbum)", "(no album)"),
                      "titulo": titulo, "estado": estado, "marcada": estado == "nueva",
                      "dur": duracion_audio(p), "resultado": None, "carpeta": carpeta, "afin": afin,
                      "fiab": fiab})
    return items


class ArbolTanda(Tree):
    """Artist > album > song, with a tick box on each line. Space ticks the line under the cursor (a whole
    album or artist at once); the other keys act on the whole list."""
    BINDINGS = [
        Binding("space", "marcar", T("Marcar", "Tick")),
        Binding("t", "app.marcar_todas", T("Todas", "All")),
        Binding("n", "app.marcar_ninguna", T("Ninguna", "None")),
        Binding("v", "app.marcar_nuevas", T("Solo nuevas", "Only new")),
        Binding("i", "app.marcar_invertir", T("Invertir", "Invert")),
        Binding("m", "app.ver_marcadas", T("Ver solo marcadas", "Show only ticked")),
        Binding("a", "app.por_afinacion", T("Por afinación", "By tuning")),
        Binding("f", "app.filtro_fiab", T("Fiabilidad", "Reliability")),
    ]

    def action_marcar(self):
        if self.cursor_node is not None:
            self.app.marcar_nodo(self.cursor_node)


# ---------------------------------------------------------------- Rocksmith folder chooser
class ElegirDlc(ModalScreen):
    """Lists the Rocksmith installs found and returns the chosen dlc folder ("" = auto-cdlc's psarc folder)."""
    BINDINGS = [Binding("escape", "cancelar", T("Cancelar", "Cancel"))]

    def __init__(self, dlcs):
        super().__init__()
        self.dlcs = dlcs

    def compose(self) -> ComposeResult:
        from textual.widgets import OptionList
        opciones = [T(f"Carpeta psarc de auto-cdlc ({c.AQUI / 'psarc'})",
                      f"auto-cdlc's psarc folder ({c.AQUI / 'psarc'})")]
        for d in self.dlcs:
            n = len(list(d.glob("*.psarc"))) if d.is_dir() else 0
            opciones.append(f"{d}  ({n} .psarc)")
        with Vertical(id="dialogo"):
            yield Label(T("¿Dónde dejo los .psarc? Con una carpeta dlc, las canciones aparecen directamente en el juego.",
                          "Where should the .psarc files go? With a dlc folder, the songs show up straight in the game.")
                        if self.dlcs else
                        T("No he encontrado ninguna instalación de Rocksmith.", "No Rocksmith install found."))
            yield OptionList(*opciones, id="dlcs")

    def on_option_list_option_selected(self, ev):
        self.dismiss("" if ev.option_index == 0 else str(self.dlcs[ev.option_index - 1]))

    def action_cancelar(self):
        self.dismiss(None)


class AlJuego(ModalScreen):
    """Q5: the songs are in auto-cdlc's psarc folder and Rocksmith is on this PC: offers to use its dlc folder from now on and to copy the songs it
    doesn't have. Returns (dlc folder, files to copy) or None: nothing is done without choosing it here."""
    BINDINGS = [Binding("escape", "cancelar", T("Ahora no", "Not now"))]

    def __init__(self, origen, dlcs):
        super().__init__()
        self.planes = {str(d): c.psarc_que_faltan(origen, d) for d in dlcs}
        self.origen = origen

    def compose(self) -> ComposeResult:
        primera = next(iter(self.planes))
        with Vertical(id="dialogo"):
            yield Label(T("[b]Llevar las canciones a Rocksmith[/b]", "[b]Take the songs to Rocksmith[/b]"))
            yield Label(T(f"Ahora los .psarc se quedan en {self.origen} y el juego no los ve. He encontrado su carpeta dlc:",
                          f"The .psarc files stay in {self.origen}, where the game doesn't see them. Its dlc folder is here:"), markup=False)
            yield Select([(d, d) for d in self.planes], value=primera, id="aj-dlc", allow_blank=False)
            yield Label(c.texto_copiar_psarc(self.planes[primera]), id="aj-plan", markup=False)
            yield Label("[dim]" + T("Solo se copia: no se borra, no se mueve ni se sobrescribe nada. Las canciones nuevas irán allí.",
                                    "It only copies: nothing is deleted, moved or overwritten. New songs will go there.") + "[/dim]")
            with Horizontal(id="botones"):
                yield Button(T("Ahora no", "Not now"), variant="primary", id="aj-no")
                yield Button(T("Usarla y copiar", "Use it and copy"), id="aj-copiar")
                yield Button(T("Usarla sin copiar", "Use it, don't copy"), id="aj-usar")

    @on(Select.Changed, "#aj-dlc")
    def _otra(self, ev):
        self.query_one("#aj-plan", Label).update(c.texto_copiar_psarc(self.planes[ev.value]))

    @on(Button.Pressed, "#aj-no")
    def action_cancelar(self):
        self.dismiss(None)

    @on(Button.Pressed, "#aj-copiar")
    def _copiar(self):
        d = self.query_one("#aj-dlc", Select).value
        self.dismiss((d, self.planes[d]["faltan"]))

    @on(Button.Pressed, "#aj-usar")
    def _usar(self):
        self.dismiss((self.query_one("#aj-dlc", Select).value, []))


class FaltaWwise(ModalScreen):
    """Before a batch without Wwise: says that no song will have a .psarc and lets the person stop. Returns True to go on."""
    BINDINGS = [Binding("escape", "cancelar", T("Cancelar", "Cancel"))]

    def compose(self) -> ComposeResult:
        with Vertical(id="dialogo"):
            yield Label(T("[b]Falta Wwise[/b]\n\nSin él se analizan las canciones, pero no se crea el .psarc y no podrás "
                          "jugarlas en Rocksmith.\n\n", "[b]Wwise is missing[/b]\n\nWithout it the songs are analysed, but "
                          "no .psarc is made and you can't play them in Rocksmith.\n\n"))
            yield Label((c.texto_wwise_no_valida() if c.WWISE_NO_VALIDAS else c.texto_sin_wwise()), markup=False)
            yield Label(T("\nSi sigues, al instalarlo no hará falta analizarlas otra vez.",
                          "\nIf you go on, they won't need analysing again once it's installed."))
            with Horizontal(id="botones"):
                yield Button(T("Cancelar", "Cancel"), variant="primary", id="ww-no")
                yield Button(T("Seguir sin .psarc", "Go on without .psarc"), id="ww-si")

    @on(Button.Pressed, "#ww-no")
    def action_cancelar(self):
        self.dismiss(False)

    @on(Button.Pressed, "#ww-si")
    def seguir(self):
        self.dismiss(True)


# ---------------------------------------------------------------- rating dialog (roadmap C2)
OPCIONES_NOTA = [(T("sin valorar", "not rated"), "")] + [
    (f"{n} – {T(*c.NOTAS_VALORACION[n])}", str(n)) for n in range(5, 0, -1)]


class Valorar(ModalScreen):
    """1-5 rating of each arrangement (bass and, if the song has it, guitar) and a short optional comment. Saved in
    the song's folder; sent with the anonymous results if the switch is on (queued if the server can't be reached).
    Returns {"bajo", "guitarra", "comentario", "enviar"} or None (Esc: nothing changes)."""
    BINDINGS = [Binding("escape", "cancelar", T("Sin valorar", "Skip"))]

    def __init__(self, nombre, carpeta, puede_enviar, enviar_por_defecto, de_tanda=False):
        super().__init__()
        self.nombre, self.carpeta = nombre, Path(carpeta)
        self.puede_enviar, self.por_defecto, self.de_tanda = puede_enviar, enviar_por_defecto, de_tanda

    def compose(self) -> ComposeResult:
        v = c.leer_valoracion(self.carpeta) or {}
        con_guitarra = any(self.carpeta.glob(f"*{c.SUFIJO_GUITARRA}"))
        with Vertical(id="dialogo"):
            yield Label(T("[b]Valorar:[/b]\u00a0", "[b]Rate:[/b]\u00a0") + escape(self.nombre))
            yield Label(T("[dim]¿Qué tal ha salido? 1 mal … 5 muy bien. Ayuda a mejorar la detección; sin valoración "
                          "todo sigue igual." + (" Puedes valorarla también más tarde desde Canciones (tecla p)."
                                                 if self.de_tanda else "") + "[/dim]",
                          "[dim]How did it turn out? 1 bad … 5 very good. It helps improve the detection; without a "
                          "rating nothing changes." + (" You can also rate it later from Songs (key p)."
                                                       if self.de_tanda else "") + "[/dim]"))
            yield Label(T("Bajo", "Bass"))
            yield Select(OPCIONES_NOTA, value=str(v.get("bajo") or ""), id="v-bajo", allow_blank=False)
            if con_guitarra:
                yield Label(T("Guitarra de acompañamiento (experimental)", "Guitar accompaniment (experimental)"))
                yield Select(OPCIONES_NOTA, value=str(v.get("guitarra") or ""), id="v-guitarra", allow_blank=False)
            yield Label(T("Comentario (opcional, corto)", "Comment (optional, short)"))
            yield Input(v.get("comentario", ""), id="v-comentario", max_length=c.VALORACION_COMENTARIO_MAX,
                        placeholder=T("p. ej. el estribillo va adelantado", "e.g. the chorus is early"))
            if self.puede_enviar:
                with Horizontal(classes="fila-switch"):
                    yield Switch(value=self.por_defecto, id="v-enviar")
                    yield Label(T("Enviarla (anónima, sin audio)", "Send it (anonymous, no audio)"))
            with Horizontal(id="botones"):
                yield Button(T("Guardar", "Save"), variant="primary", id="v-guardar")
                yield Button(T("Sin valorar", "Skip"), id="v-cancelar")

    def on_mount(self):
        self.query_one("#v-bajo", Select).focus()

    @on(Button.Pressed, "#v-guardar")
    def _guardar(self):
        g = self.query("#v-guitarra")
        self.dismiss({"bajo": self.query_one("#v-bajo", Select).value or None,
                      "guitarra": (g.first().value or None) if g else None,
                      "comentario": self.query_one("#v-comentario", Input).value,
                      "enviar": self.puede_enviar and self.query_one("#v-enviar", Switch).value})

    @on(Input.Submitted, "#v-comentario")
    def _intro(self):
        self._guardar()

    @on(Button.Pressed, "#v-cancelar")
    def _cancelar(self):
        self.dismiss(None)

    def action_cancelar(self):
        self.dismiss(None)


# ---------------------------------------------------------------- MuScriptor set-up wizard
def abrir_web(url):
    import webbrowser
    try:
        webbrowser.open(url)
    except Exception:
        pass


class ConfigurarMuscriptor(ModalScreen):
    """MuScriptor's one-time set-up, step by step: uv, a Hugging Face session on this PC, the weights' licence and a
    10-second test. Each step says ✓ or ✗ and what to do; buttons open the pages and Hugging Face's own login window
    (with the browser; auto-cdlc never sees the token). After any button it keeps checking by itself for a while, so
    the user only follows the steps. Returns True if MuScriptor is ready."""
    BINDINGS = [Binding("escape", "cerrar", T("Cerrar", "Close"))]

    def __init__(self):
        super().__init__()
        self.estado = None
        self.probando = False
        self.vigilar_hasta = 0.0
        self.ronda = 0

    def compose(self) -> ComposeResult:
        with Vertical(id="dialogo"):
            yield Label(T("[b]Configurar MuScriptor[/b] (guitarra transcrita, experimental)",
                          "[b]Set up MuScriptor[/b] (transcribed guitar, experimental)"))
            yield Label(T("[dim]Se hace una vez. Los pesos de MuScriptor son gratis para uso no comercial, pero Hugging "
                          "Face pide una cuenta y aceptar su licencia. Sigue los pasos en orden: esta ventana se "
                          "actualiza sola. auto-cdlc nunca ve tu token.[/dim]",
                          "[dim]Done once. MuScriptor's weights are free for non-commercial use, but Hugging Face asks "
                          "for an account and for accepting their licence. Follow the steps in order: this window "
                          "updates by itself. auto-cdlc never sees your token.[/dim]"))
            yield Label(id="mu-1", classes="paso")
            yield Label(id="mu-2", classes="paso")
            with Horizontal(classes="botones-paso"):
                yield Button(T("Crear cuenta", "Create account"), id="mu-cuenta")
                yield Button(T("Entrar", "Log in"), id="mu-entrar")
                yield Button(T("Cambiar de cuenta", "Switch account"), id="mu-cambiar")
            yield Label(id="mu-3", classes="paso")
            with Horizontal(classes="botones-paso"):
                yield Button(T("Abrir la licencia", "Open the licence"), id="mu-licencia")
            yield Label(id="mu-4", classes="paso")
            yield Label(id="mu-que")
            yield Label(id="mu-detalle")
            with Horizontal(id="botones"):
                yield Button(T("Comprobar otra vez", "Check again"), variant="primary", id="mu-comprobar")
                yield Button(T("Probar otra vez", "Test again"), id="mu-probar")
                yield Button(T("Cerrar", "Close"), id="mu-cerrar")

    def on_mount(self):
        self.pintar()
        self.comprobar()

    # ----- drawing
    def pintar(self, comprobando=False):
        e = self.estado or {}
        ok, no, gris = "[green]✓[/green]", "[red]✗[/red]", "[dim]·[/dim]"
        acc = e.get("acceso")
        uv = e.get("uv")
        sesion = acc in ("ok", "licencia") or (acc not in (None, "sin_sesion", "token") and e.get("usuario"))
        listo = c.muscriptor_listo()
        self.query_one("#mu-1", Label).update(
            f"{gris if uv is None else ok if uv else no} " + T("1. uv (lo instala auto-cdlc)", "1. uv (installed by auto-cdlc)"))
        self.query_one("#mu-2", Label).update(
            f"{gris if acc is None or acc in ('red', 'error') else ok if sesion else no} " +
            T("2. Sesión de Hugging Face en este PC", "2. Hugging Face session on this PC") +
            (f": [b]{escape(e['usuario'])}[/b]" if e.get("usuario") else ""))
        self.query_one("#mu-3", Label).update(
            f"{ok if acc == 'ok' else no if acc == 'licencia' else gris} " +
            T("3. Licencia de los pesos aceptada", "3. Weights' licence accepted") + f"  [dim]{c.MUSC_LICENCIA}[/dim]")
        self.query_one("#mu-4", Label).update(
            f"{ok if listo else ('[yellow]…[/yellow]' if self.probando else gris)} " +
            T("4. Prueba de 10 segundos", "4. 10-second test") +
            (T("  [yellow]bajando el entorno y los pesos y transcribiendo; la primera vez, varios minutos…[/yellow]",
               "  [yellow]downloading the environment and weights and transcribing; the first time, several "
               "minutes…[/yellow]") if self.probando else ""))
        if listo and not self.probando:
            que = T("[green][b]MuScriptor está listo.[/b] Ya puedes elegirlo en la Tanda.[/green]",
                    "[green][b]MuScriptor is ready.[/b] You can pick it in the Batch tab.[/green]")
        elif self.probando:
            que = T("[yellow]Hugging Face está bien. Ahora la prueba: deja esta ventana abierta hasta que salga "
                    "«MuScriptor está listo».[/yellow]",
                    "[yellow]Hugging Face is fine. Now the test: leave this window open until it says 'MuScriptor is "
                    "ready'.[/yellow]")
        elif comprobando:
            que = T("[dim]Comprobando…[/dim]", "[dim]Checking…[/dim]")
        elif acc is None:
            que = ""
        elif not uv:
            que = T("[yellow]No se encuentra uv: cierra auto-cdlc y vuelve a ejecutar install.[/yellow]",
                    "[yellow]uv not found: close auto-cdlc and run install again.[/yellow]")
        else:
            que = "[yellow]" + escape(c.que_hacer_hugging_face(acc)) + "[/yellow]"
        self.query_one("#mu-que", Label).update(que)
        det = e.get("detalle") or ""
        self.query_one("#mu-detalle", Label).update(f"[dim]{escape(det)}[/dim]" if det and acc not in ("ok",) else "")
        self.query_one("#mu-entrar", Button).variant = "primary" if acc == "sin_sesion" else "default"
        self.query_one("#mu-cambiar", Button).variant = "primary" if acc == "token" else "default"
        self.query_one("#mu-licencia", Button).variant = "primary" if acc == "licencia" else "default"
        self.query_one("#mu-probar", Button).disabled = acc != "ok" or self.probando
        self.query_one("#mu-comprobar", Button).disabled = self.probando

    # ----- checking (in a thread: uv and the network take seconds)
    def comprobar(self):
        self.ronda += 1
        self.pintar(comprobando=True)
        self._comprobar(self.ronda)

    @work(thread=True, exclusive=True, group="mu-comprobar")
    def _comprobar(self, ronda):
        import time
        while True:
            e = c.comprobar_hugging_face()
            if ronda != self.ronda:
                return
            self.app.call_from_thread(self._comprobado, e)
            if e.get("acceso") == "ok" or time.time() > self.vigilar_hasta:
                return
            time.sleep(8)          # the user is doing a step in the browser or the login window: look again

    def _comprobado(self, e):
        self.estado = e
        self.pintar()
        if e.get("acceso") == "ok" and not c.muscriptor_listo() and not self.probando:
            self.probar()

    def vigilar(self):
        import time
        self.vigilar_hasta = time.time() + 600
        self.comprobar()

    def probar(self):
        self.probando = True
        self.pintar()
        self._probar()

    @work(thread=True, exclusive=True, group="mu-probar")
    def _probar(self):
        ok, msg = c.probar_muscriptor()
        self.app.call_from_thread(self._probado, ok, msg)

    def _probado(self, ok, msg):
        self.probando = False
        if self.estado is not None:
            self.estado["detalle"] = "" if ok else msg
        self.pintar()
        if not ok:
            self.query_one("#mu-que", Label).update(
                "[yellow]" + T("La prueba no ha salido; el detalle está debajo. Pulsa «Probar otra vez».",
                               "The test didn't work; the detail is below. Press 'Test again'.") + "[/yellow]")

    # ----- buttons
    @on(Button.Pressed, "#mu-cuenta")
    def _cuenta(self):
        abrir_web(c.MUSC_HF_CUENTA)
        self.vigilar()

    @on(Button.Pressed, "#mu-entrar")
    def _entrar(self):
        self._login(False)

    @on(Button.Pressed, "#mu-cambiar")
    def _cambiar(self):
        self._login(True)

    def _login(self, cambiar):
        a_mano = c.abrir_login_hf(cambiar)
        if a_mano:
            self.query_one("#mu-detalle", Label).update(
                T("No he podido abrir una ventana. Abre una terminal y ejecuta: ", "Couldn't open a window. Open a "
                  "terminal and run: ") + f"[b]{escape(a_mano)}[/b]")
        else:
            self.notify(T("Se ha abierto la ventana de Hugging Face: no pegues nada, pulsa Intro y abre el enlace.",
                          "Hugging Face's window is open: don't paste anything, press Enter and open the link."))
        self.vigilar()

    @on(Button.Pressed, "#mu-licencia")
    def _licencia(self):
        abrir_web(c.MUSC_LICENCIA)
        self.vigilar()

    @on(Button.Pressed, "#mu-comprobar")
    def _otra_vez(self):
        self.comprobar()

    @on(Button.Pressed, "#mu-probar")
    def _probar_otra(self):
        self.probar()

    @on(Button.Pressed, "#mu-cerrar")
    def _cerrar(self):
        self.action_cerrar()

    def action_cerrar(self):
        self.ronda += 1            # stops the polling
        self.dismiss(c.muscriptor_listo())


# ---------------------------------------------------------------- retouch dialog
class Retocar(ModalScreen):
    """Dialog to change a song's settings and rebuild it."""
    BINDINGS = [Binding("escape", "cancelar", T("Cancelar", "Cancel"))]

    def __init__(self, fila):
        super().__init__()
        self.fila = fila

    def compose(self) -> ComposeResult:
        f = self.fila
        mantener = T("(no cambiar)", "(keep)")
        with Vertical(id="dialogo"):
            yield Label(f"[b]{f['nombre']}[/b]")
            yield Label(T("Tono", "Tone") + f"  ({T('ahora', 'now')}: {f['tono'] or '?'})")
            yield Select([(mantener, "")] + [(t, t) for t in TONOS], value="", id="tono", allow_blank=False)
            yield Label(T("Púa", "Pick"))
            yield Select([(T("con púa", "pick"), "yes"), (T("con dedos", "fingers"), "no")],
                         value="yes" if f["pua"] else "no", id="pua", allow_blank=False)
            yield Label(T("Velocidad de scroll (0.5-5)", "Scroll speed (0.5-5)"))
            yield Input(str(f["velocidad"] or 1.3), id="velocidad")
            completo = f["completo"]
            aviso = "" if completo else T("  (procesada con una versión anterior: vuelve a procesarla para cambiarlo)",
                                          "  (processed with an older version: process it again to change this)")
            yield Label(T("Arreglo simplificado", "Simplified arrangement") + aviso)
            actual = SIMPLE_INV.get(f["simple"], "no") if completo else ""
            yield Select([(k, k) for k in SIMPLE] + ([] if completo else [(mantener, "")]), value=actual,
                         id="simple", allow_blank=False, disabled=not completo)
            dd = (f["info"]["dd_inicial"] if completo else None)
            yield Label(T("Dificultad inicial (%)", "Starting difficulty (%)") + aviso)
            yield Input("" if dd is None else f"{dd:.0f}", id="dd", disabled=not completo)
            yield Label(T("Niveles de dificultad (B11b; riff es de prueba)", "Difficulty levels (B11b; riff is for testing)") + aviso)
            yield Select([(T("por el pulso (notes)", "by the beat (notes)"), "notes"),
                          (T("por el pulso y la mano (hand)", "by the beat and the hand (hand)"), "hand"),
                          (T("por el ritmo del riff (riff)", "by the riff's rhythm (riff)"), "riff")]
                         + ([] if completo else [(mantener, "")]),
                         value=(f["info"].get("dd_grado") or "notes") if completo else "", id="dd_grado",
                         allow_blank=False, disabled=not completo)
            medidas = bool(f["info"].get("muertas_medidas"))
            yield Label(T("Notas muertas (B3, en pruebas)", "Dead notes (B3, being tested)") + (
                "" if medidas else T("  (procesada antes de la 0.9.2: vuelve a procesarla para cambiarlo)",
                                     "  (processed before 0.9.2: process it again to change this)")))
            yield Select([(T("sí (on)", "yes (on)"), "on"), (T("no (off)", "no (off)"), "off")],
                         value=f["info"].get("muertas") or "off", id="muertas", allow_blank=False,
                         disabled=not medidas)
            con_fines = bool(f["info"].get("duraciones_medidas"))
            yield Label(T("Duración de las notas (B14, no recomendada)", "Note durations (B14, not recommended)") + (
                "" if con_fines else T("  (procesada antes de la 0.9.2: vuelve a procesarla para cambiarlo)",
                                       "  (processed before 0.9.2: process it again to change this)")))
            yield Select([(T("hasta la siguiente nota (off)", "up to the next note (off)"), "off"),
                          (T("por la energía del bajo (on)", "by the bass loudness (on)"), "on")],
                         value=f["info"].get("duraciones") or "off", id="duraciones", allow_blank=False,
                         disabled=not con_fines)
            yield Label(T("Versión sin bajo (otro .psarc; crearla vuelve a separar el bajo, tarda)",
                          "No-bass version (another .psarc; adding it separates the bass again, it takes a while)"))
            yield Select([(T("sí", "yes"), "yes"), ("no", "no")], value="yes" if f["info"].get("sin_bajo") else "no",
                         id="sin_bajo", allow_blank=False)
            # roadmap C1: the guitar accompaniment (G1's chords); the G0 test part only shows when the song has it
            g = f["info"].get("guitarra_modo")
            yield Label(T("Guitarra de acompañamiento (experimental: acordes de la mezcla, no la guitarra de la "
                          "canción; la primera vez tarda un minuto)",
                          "Guitar accompaniment (experimental: chords of the mix, not the song's guitar; the "
                          "first time takes a minute)"))
            yield Select([(T("sí (camino Rítmica)", "yes (Rhythm path)"), "chords"),
                          (T("MuScriptor (transcrita; la primera vez unos 15 minutos)",
                             "MuScriptor (transcribed; the first time about 15 minutes)"), "muscriptor"), ("no", "no")]
                         + ([(T("guitarra de prueba (G0)", "test part (G0)"), "test")] if g == "test" else []),
                         value=g or "no", id="guitarra", allow_blank=False)
            # roadmap J5c: whose bass notes
            yield Label(T("Notas del bajo (experimental; con la guitarra de MuScriptor ya hecha, segundos; si no, unos "
                          "15 minutos)",
                          "Bass notes (experimental; seconds if the song has the MuScriptor guitar, about 15 minutes "
                          "if not)") + aviso)
            yield Select([(T("las de auto-cdlc", "auto-cdlc's"), "own"),
                          (T("las de MuScriptor", "MuScriptor's"), "muscriptor")]
                         + ([] if completo else [(mantener, "")]),
                         value=(f["info"].get("bajo_notas") or "own") if completo else "", id="bajo_notas",
                         allow_blank=False, disabled=not completo)
            # roadmap L1: the tuning chosen by hand, and back to the one detected
            # roadmap Q6: how many it would join is said before anything is written
            cuenta = c.texto_menos_notas(*c.cuenta_menos_notas(f["info"]["carpeta"], f["info"]["analisis"])) if completo else ""
            yield Label(T("Menos notas: une las repetidas seguidas, sin hueco", "Fewer notes: joins the repeated ones in a row, with no gap")
                        + aviso + ("\n[dim]" + T(f"uniría {cuenta}; con «no» vuelve la tablatura de antes",
                                                 f"it would join {cuenta}; 'no' gives back the tab there was") + "[/dim]" if completo else ""))
            yield Select([(T("sí", "yes"), "yes"), ("no", "no")], value="yes" if f["info"].get("menos") else "no", id="menos",
                         allow_blank=False, disabled=not completo)
            afin = (f["info"].get("afinacion") or {}).get("nombre") or ""
            a_mano = bool(f["info"].get("afinacion_a_mano"))
            yield Label(T("Afinación", "Tuning") + (T("  (ahora: a mano)", "  (now: by hand)") if a_mano else "") + aviso
                        + "\n[dim]" + T("mismas notas en otros trastes; si no caben, octava arriba",
                                        "same notes on other frets; an octave up if they don't fit") + "[/dim]")
            yield Select(([(T("la detectada", "the one detected"), "auto")] if a_mano else [])
                         + [(c.afin_txt(a[0]), a[0]) for a in c.AFINACIONES]
                         + ([] if completo and afin else [(mantener, "")]),
                         value=afin if completo else "", id="afinacion", allow_blank=False, disabled=not completo)
            # roadmap Q8: the one that came second in the detection, one click away
            self.segunda = c.segunda_afinacion(f["info"].get("analisis"), f["info"].get("diag")) if completo else None
            if self.segunda and self.segunda != afin:
                yield Button(T(f"Usar {c.afin_txt(self.segunda)}, la segunda mejor al detectarla",
                               f"Use {c.afin_txt(self.segunda)}, the second best when it was detected"), id="segunda")
            yield Label(T("Letra", "Lyrics") + f"  ({T('ahora', 'now')}: "
                        + (T("sí", "yes") if f["info"].get("letra") else "no") + ")" + aviso + "\n[dim]"
                        + T("tu .lrc: junto al audio, con su nombre, o en output\\<canción>",
                            "your .lrc: next to the audio, same name, or in output\\<song>") + "[/dim]")
            yield Select([(mantener, ""), (T("la de mi archivo .lrc", "from my .lrc file"), "own"),
                          (T("buscarla en LRCLIB", "look it up on LRCLIB"), "online"), (T("sin letra", "no lyrics"), "no")],
                         value="", id="letra", allow_blank=False, disabled=not completo)
            # roadmap C3: the reliability tag at the end of the title in the game
            niv = f["info"].get("fiabilidad")
            yield Label(T("Marca de fiabilidad en el título del juego", "Reliability tag in the game's title") + "\n[dim]"
                        + T("[?] media, [??] baja, nada si es alta · esta canción: ",
                            "[?] medium, [??] low, none if high · this song: ")
                        + (T(niv, NIVEL[niv][0]) if niv else T("sin dato", "no data")) + "[/dim]")
            yield Select([(T("sí", "yes"), "yes"), ("no", "no")], value="yes" if f["info"].get("marca") else "no",
                         id="marca", allow_blank=False)
            with Horizontal(id="botones"):
                yield Button(T("Aplicar y crear .psarc", "Apply and build .psarc"), variant="primary", id="aplicar")
                yield Button(T("Cancelar", "Cancel"), id="cancelar")

    @on(Button.Pressed, "#segunda")
    def _segunda_afinacion(self):
        self.query_one("#afinacion", Select).value = self.segunda

    @on(Select.Changed, "#guitarra")
    def _guitarra_elegida(self, ev):
        """Adding the MuScriptor guitar brings its bass too when bass_notes says so (J5c): shown here, so it can be
        changed before applying. A song with notes corrected by hand keeps its own."""
        f = self.fila
        if (ev.value == "muscriptor" and f["info"].get("guitarra_modo") != "muscriptor" and f["completo"]
                and c.BAJO_NOTAS != "own" and not c.bajo_corregido(f["info"].get("analisis") or {})):
            self.query_one("#bajo_notas", Select).value = "muscriptor"

    def action_cancelar(self):
        self.dismiss(None)

    @on(Button.Pressed, "#cancelar")
    def _cancelar(self):
        self.dismiss(None)

    @on(Button.Pressed, "#aplicar")
    def _aplicar(self):
        f = self.fila
        cambios = {}
        tono = self.query_one("#tono", Select).value
        if tono:
            cambios["tono"] = tono
        pua = self.query_one("#pua", Select).value == "yes"
        if pua != f["pua"]:
            cambios["pua"] = pua
        try:
            v = float(self.query_one("#velocidad", Input).value.replace(",", "."))
            if f["velocidad"] is None or abs(v - float(f["velocidad"])) > 1e-6:
                cambios["velocidad"] = v
        except ValueError:
            self.notify(T("La velocidad tiene que ser un número", "The speed must be a number"), severity="error")
            return
        sin_bajo = self.query_one("#sin_bajo", Select).value == "yes"
        if sin_bajo != bool(f["info"].get("sin_bajo")):
            cambios["sin_bajo"] = sin_bajo
        guitarra = self.query_one("#guitarra", Select).value
        if guitarra != (f["info"].get("guitarra_modo") or "no"):
            cambios["guitarra"] = guitarra
        marca = self.query_one("#marca", Select).value == "yes"
        if marca != bool(f["info"].get("marca")):
            cambios["marca"] = marca
        if f["completo"]:
            s = SIMPLE[self.query_one("#simple", Select).value]
            if s != f["simple"]:
                cambios["simple"] = s
            txt = self.query_one("#dd", Input).value.replace("%", "").replace(",", ".").strip()
            if txt:
                try:
                    dd = min(95.0, max(0.0, float(txt)))
                except ValueError:
                    self.notify(T("La dificultad tiene que ser un número", "The difficulty must be a number"),
                                severity="error")
                    return
                if f["info"]["dd_inicial"] is None or abs(dd - float(f["info"]["dd_inicial"])) > 1e-6:
                    cambios["dd_inicial"] = dd
            menos = self.query_one("#menos", Select).value == "yes"
            if menos != bool(f["info"].get("menos")):
                cambios["menos"] = menos
            grado = self.query_one("#dd_grado", Select).value
            if grado and grado != (f["info"].get("dd_grado") or "notes"):
                cambios["dd"] = grado
            afin = self.query_one("#afinacion", Select).value
            if afin and afin != (f["info"].get("afinacion") or {}).get("nombre"):
                cambios["afinacion"] = afin
            letra = self.query_one("#letra", Select).value
            if letra and not (letra == "no" and not f["info"].get("letra")):
                cambios["letra"] = letra
            bajo = self.query_one("#bajo_notas", Select).value
            if bajo and (bajo != (f["info"].get("bajo_notas") or "own") or cambios.get("guitarra") == "muscriptor"):
                cambios["bajo"] = bajo
                if (bajo == "muscriptor" and cambios.get("guitarra") == "muscriptor"
                        and not c.bajo_corregido(f["info"].get("analisis") or {})):
                    cambios["bajo"] = "with_guitar"      # if it hears no bass, the guitar is still added
            if f["info"].get("muertas_medidas") and cambios.get("bajo") != "muscriptor":
                mu = self.query_one("#muertas", Select).value
                if mu and mu != (f["info"].get("muertas") or "off"):
                    cambios["muertas"] = mu
            if f["info"].get("duraciones_medidas") and cambios.get("bajo") != "muscriptor":
                du = self.query_one("#duraciones", Select).value
                if du and du != (f["info"].get("duraciones") or "off"):
                    cambios["duraciones"] = du
        self.dismiss(cambios)


# ---------------------------------------------------------------- retouching several songs at once (roadmap Q2)
def cambios_para(f, cambios):
    """The changes of a batch retouch that this song doesn't have yet: a song that is already like that isn't written nor
    built again for nothing. The tone always goes: "auto" and a tone's name can't be told apart afterwards."""
    i = f["info"]
    afin = (i.get("afinacion") or {}).get("nombre")
    ya = {"pua": f["pua"], "sin_bajo": bool(i.get("sin_bajo")), "marca": bool(i.get("marca")),
          "guitarra": i.get("guitarra_modo") or "no"}
    if f["completo"]:
        ya.update({"simple": f["simple"], "dd": i.get("dd_grado") or "notes", "muertas": i.get("muertas") or "off",
                   "duraciones": i.get("duraciones") or "off", "bajo": i.get("bajo_notas") or "own", "menos": bool(i.get("menos"))})
    quedan = {k: v for k, v in cambios.items() if k not in ya or ya[k] != v}
    if f["completo"] and "afinacion" in quedan and (
            quedan["afinacion"] == afin or quedan["afinacion"] == "auto" and not i.get("afinacion_a_mano")):
        del quedan["afinacion"]
    for clave, ahora in (("velocidad", f["velocidad"]), ("dd_inicial", i.get("dd_inicial") if f["completo"] else None)):
        if clave in quedan and ahora is not None and abs(float(ahora) - quedan[clave]) < 1e-6:
            del quedan[clave]
    if quedan.get("letra") == "no" and f["completo"] and not i.get("letra"):
        del quedan["letra"]
    return quedan


class RetocarVarias(ModalScreen):
    """The same changes for every ticked song. Everything starts as "(keep)": what isn't touched stays as each song has it."""
    BINDINGS = [Binding("escape", "cancelar", T("Cancelar", "Cancel"))]
    # select's id = regenerar's argument: label and choices
    SI_NO = [(T("sí", "yes"), True), ("no", False)]
    OPCIONES = [
        ("tono", T("Tono", "Tone"), [(t, t) for t in TONOS]),
        ("pua", T("Púa", "Pick"), [(T("con púa", "pick"), True), (T("con dedos", "fingers"), False)]),
        ("velocidad", T("Velocidad de scroll (0.5-5)", "Scroll speed (0.5-5)"), None),
        ("simple", T("Arreglo simplificado", "Simplified arrangement"), [(T(*NOMBRE_SIMPLE[k]), k) for k in SIMPLE]),
        ("dd_inicial", T("Dificultad inicial (%)", "Starting difficulty (%)"), None),
        ("dd", T("Niveles de dificultad", "Difficulty levels"),
         [(T("por el pulso (notes)", "by the beat (notes)"), "notes"),
          (T("por el pulso y la mano (hand)", "by the beat and the hand (hand)"), "hand")]),
        ("menos", T("Menos notas: une las repetidas seguidas, sin hueco", "Fewer notes: joins the repeated ones in a row, with no gap"), SI_NO),
        ("afinacion", T("Afinación (mismas notas en otros trastes)", "Tuning (same notes on other frets)"),
         [(T("la detectada en cada una", "the one detected in each"), "auto")] + [(c.afin_txt(a[0]), a[0]) for a in c.AFINACIONES]),
        ("letra", T("Letra", "Lyrics"),
         [(T("la del archivo .lrc de cada una", "from each song's .lrc file"), "own"),
          (T("buscarla en LRCLIB", "look it up on LRCLIB"), "online"), (T("sin letra", "no lyrics"), "no")]),
        ("guitarra", T("Guitarra (experimental; MuScriptor, la primera vez, unos 15 minutos por canción)",
                       "Guitar (experimental; MuScriptor, the first time, about 15 minutes per song)"),
         [(T("acompañamiento", "accompaniment"), "chords"), ("MuScriptor", "muscriptor"), ("no", "no")]),
        ("bajo", T("Notas del bajo (experimental; MuScriptor, la primera vez, unos 15 minutos por canción)",
                   "Bass notes (experimental; MuScriptor, the first time, about 15 minutes per song)"),
         [(T("las de auto-cdlc", "auto-cdlc's"), "own"), (T("las de MuScriptor", "MuScriptor's"), "muscriptor")]),
        ("muertas", T("Notas muertas (en pruebas)", "Dead notes (being tested)"), [(T("sí", "yes"), "on"), ("no", "off")]),
        ("duraciones", T("Duración de las notas (no recomendada)", "Note durations (not recommended)"),
         [(T("hasta la siguiente nota", "up to the next note"), "off"), (T("por la energía del bajo", "by the bass loudness"), "on")]),
        ("sin_bajo", T("Versión sin bajo (crearla separa otra vez el bajo: unos minutos por canción)",
                       "No-bass version (adding it separates the bass again: minutes per song)"), SI_NO),
        ("marca", T("Marca de fiabilidad en el título del juego", "Reliability tag in the game's title"), SI_NO),
    ]

    def __init__(self, filas):
        super().__init__()
        self.filas = filas

    def compose(self) -> ComposeResult:
        n = len(self.filas)
        nombres = [f["nombre"] for f in self.filas[:6]] + ([T(f"y {n - 6} más", f"and {n - 6} more")] if n > 6 else [])
        with Vertical(id="dialogo"):
            yield Label(T(f"[b]Retocar {n} canciones[/b]", f"[b]Retouch {n} songs[/b]"))
            yield Label("[dim]" + escape(" · ".join(nombres)) + "[/dim]\n" + T(
                "Lo que no cambies se queda como está en cada una.", "What you don't change stays as it is in each one."))
            for clave, texto, opciones in self.OPCIONES:
                if clave == "menos":
                    cuentas = [c.cuenta_menos_notas(f["info"]["carpeta"], f["info"]["analisis"]) for f in self.filas if f["completo"]]
                    total = c.texto_menos_notas(*(sum(x) for x in zip(*cuentas))) if cuentas else "0"
                    texto += "\n[dim]" + T(f"entre todas uniría {total}", f"in all of them it would join {total}") + "[/dim]"
                yield Label(texto)
                if opciones is None:
                    yield Input(placeholder=T("(no cambiar)", "(keep)"), id=f"rv-{clave}")
                else:
                    yield Select([(T("(no cambiar)", "(keep)"), "")] + opciones, value="", id=f"rv-{clave}", allow_blank=False)
            with Horizontal(id="botones"):
                yield Button(T("Aplicar a todas", "Apply to all"), variant="primary", id="rv-aplicar")
                yield Button(T("Cancelar", "Cancel"), id="rv-cancelar")

    @on(Button.Pressed, "#rv-cancelar")
    def action_cancelar(self):
        self.dismiss(None)

    @on(Button.Pressed, "#rv-aplicar")
    def _aplicar(self):
        cambios = {}
        for clave, texto, opciones in self.OPCIONES:
            if opciones is not None:
                v = self.query_one(f"#rv-{clave}", Select).value
                if v != "":
                    cambios[clave] = SIMPLE[v] if clave == "simple" else v
                continue
            v = self.query_one(f"#rv-{clave}", Input).value.replace("%", "").replace(",", ".").strip()
            if not v:
                continue
            a, b = (0.5, 5.0) if clave == "velocidad" else (0.0, 95.0)
            try:
                v = float(v)
                if not a <= v <= b:
                    raise ValueError
            except ValueError:
                self.notify(texto + ": " + T(f"tiene que ser un número entre {a:g} y {b:g}", f"it must be a number from {a:g} to {b:g}"),
                            severity="error")
                return
            cambios[clave] = v
        self.dismiss(cambios)


class TablaCanciones(DataTable):
    """The songs table, with ticks to retouch several at once."""
    BINDINGS = [
        Binding("space", "app.elegir_cancion", T("Marcar", "Tick")),
        Binding("d", "app.elegir_disco", T("Marcar disco", "Tick album")),
        Binding("t", "app.elegir_todas", T("Marcar todas", "Tick all"), show=False),
        Binding("n", "app.elegir_ninguna", T("Ninguna", "None"), show=False),
    ]


# ---------------------------------------------------------------- settings fields
CAMPOS = [  # key, kind, choices, label (es, en)
    ("language", "select", ["es", "en"], ("Idioma", "Language")),
    ("psarc_folder", "text", None, ("Carpeta de los .psarc (vacío = carpeta psarc)", "Folder for the .psarc files (empty = psarc folder)")),
    ("build_psarc", "bool", None, ("Compilar los .psarc", "Build the .psarc files")),
    ("online", "bool", None, ("Buscar en internet (carátulas, tonos, letras)", "Go online (album art, tones, lyrics)")),
    ("wwise", "text", None, ("Wwise (carpeta o WwiseConsole.exe; vacío = buscarlo solo)", "Wwise (folder or WwiseConsole.exe; empty = find it)")),
    ("difficulty", "select", ["own", "dlcbuilder", "none"], ("Dificultad dinámica", "Dynamic difficulty")),
    ("start_difficulty", "text", None, ("Dificultad inicial (%)", "Starting difficulty (%)")),
    ("dd", "select", ["auto", "notes", "hand", "riff"], ("Niveles de dificultad: por el pulso, también por la mano o por el ritmo del riff (auto = el recomendado)", "Difficulty levels: by the beat, also by the hand or by the riff's rhythm (auto = the recommended one)")),
    ("bass_tone", "select", TONOS, ("Tono del bajo por defecto", "Default bass tone")),
    ("scroll_speed", "text", None, ("Velocidad de scroll (número o 'auto 1.3')", "Scroll speed (number or 'auto 1.3')")),
    ("simple_arrangement", "select", list(SIMPLE), ("Arreglo simplificado", "Simplified arrangement")),
    ("no_bass_version", "bool", None, ("Versión sin bajo (otro .psarc)", "No-bass version (another .psarc)")),
    ("guitar_accompaniment", "select", ["no", "yes", "muscriptor"],
     ("Guitarra (experimental): yes = acompañamiento de madmom, un minuto más por canción; muscriptor = transcrita "
      "por MuScriptor, unos 15 minutos más por canción",
      "Guitar (experimental): yes = madmom's accompaniment, about a minute more per song; muscriptor = transcribed by "
      "MuScriptor, about 15 minutes more per song")),
    ("bass_notes", "select", ["auto", "own", "with_guitar", "muscriptor"],
     ("Notas del bajo (experimental): own = las de auto-cdlc; with_guitar = las de MuScriptor si la canción lleva su "
      "guitarra; muscriptor = siempre, unos 15 minutos más por canción (auto = own)",
      "Bass notes (experimental): own = auto-cdlc's; with_guitar = MuScriptor's if the song has its guitar; muscriptor "
      "= always, about 15 minutes more per song (auto = own)")),
    ("guitar_join_anchors", "bool", None,
     ("Guitarra de MuScriptor: menos cambios de mano (experimental; mismas notas)",
      "MuScriptor guitar: fewer hand moves (experimental; same notes)")),
    ("long_lead_in", "bool", None,
     ("Más silencio al empezar si la primera nota cae antes del segundo 8 (solo al procesar)",
      "More silence at the start if the first note comes before second 8 (only when processing)")),
    ("reliability_mark", "bool", None, ("Marcar en el título del juego la fiabilidad media [?] o baja [??]",
                                        "Tag medium [?] or low [??] reliability in the game's title")),
    ("lyrics", "bool", None, ("Letra en pantalla", "On-screen lyrics")),
    ("split_repeated", "bool", None, ("Partir notas repetidas", "Split repeated notes")),
    ("onset_detector", "select", ["auto", "mixed", "neural", "librosa"], ("Detector de ataques (auto = el recomendado)", "Onset detector (auto = the recommended one)")),
    ("fingering", "select", ["auto", "classic", "hand"], ("Digitación (auto = la recomendada)", "Fingering (auto = the recommended one)")),
    ("crepe_pitch", "bool", None, ("Tono de las notas con CREPE", "Note pitch with CREPE")),
    ("quantize", "select", ["auto", "hard", "soft"], ("Cuantización en Rocksmith (auto = la recomendada)", "Quantization in Rocksmith (auto = the recommended one)")),
    ("techniques", "select", ["auto", "off", "safe", "all"], ("Técnicas: slides, ligados, bends (auto = la recomendada)", "Techniques: slides, legato, bends (auto = the recommended one)")),
    ("mutes", "select", ["auto", "off", "on"], ("Notas muertas en la tablatura (auto = la recomendada)", "Dead notes in the tab (auto = the recommended one)")),
    ("durations", "select", ["auto", "off", "on"], ("Duración de las notas: hasta la siguiente o por la energía del bajo (on no recomendada; auto = off)", "Note durations: up to the next note or by the bass loudness (on not recommended; auto = off)")),
    ("sections", "select", ["auto", "fixed", "named"], ("Secciones con nombre y vista previa en el estribillo (auto = la recomendada)", "Named sections and preview at the chorus (auto = the recommended one)")),
    ("crepe_octave", "select", ["auto", "crepe", "pyin"], ("Octava si CREPE y pYIN discrepan (auto = la recomendada)", "Octave when CREPE and pYIN disagree (auto = the recommended one)")),
    ("five_string", "bool", None, ("Bajo de 5 cuerdas (BEAD sin reafinar)", "5-string bass (BEAD without retuning)")),
    ("separation_model", "select", ["auto", "mdx", "demucs"], ("Separación del bajo (modelo)", "Bass separation (model)")),
    ("cents_threshold", "text", None, ("Umbral de Tuning Pitch (cents)", "Tuning Pitch threshold (cents)")),
    ("album_cents", "bool", None, ("Mismo Tuning Pitch en todo el disco", "Same Tuning Pitch for the whole album")),
    ("question_timeout", "text", None, ("Espera de las preguntas (s)", "Question timeout (s)")),
    ("check_updates", "bool", None, ("Buscar actualizaciones", "Check for updates")),
    ("send_results", "select", ["ask", "yes", "no"], ("Enviar resultados anónimos", "Send anonymous results")),
]
SI = ("yes", "si", "sí", "true", "1", "on")
NO_POR_DEFECTO = {"five_string", "no_bass_version", "reliability_mark"}        # yes/no keys that are "no" when missing from config.txt


# ---------------------------------------------------------------- the app
class AutoCdlc(App):
    TITLE = "auto-cdlc"
    CSS = """
    TabPane > Vertical { height: 1fr; }
    #canciones-panel { height: 1fr; }
    #lista { width: 3fr; }
    #filtro { margin: 0 0 0 0; }
    #tabla { height: 1fr; }
    #detalle { width: 2fr; border-left: solid $primary; padding: 0 1; }
    #registro { height: 1fr; border-top: solid $primary; }
    #tanda-cuerpo { height: 1fr; }
    #tanda-lista { width: 3fr; }
    #tanda-botones { height: auto; margin: 1 0 0 0; }
    #tanda-botones Button { margin-right: 1; }
    #arbol { height: 1fr; margin-top: 1; }
    #tanda-ver { height: auto; margin-top: 1; }
    #tanda-filtro { width: 1fr; }
    #m-ver-marcadas, #m-por-afin, #m-fiab { margin-left: 1; }
    #m-ver-marcadas.activo, #m-por-afin.activo, #m-fiab.activo, #c-fiab.activo { background: $accent; color: $text; }
    #canciones-filtros { height: auto; }
    #filtro { width: 1fr; }
    #c-fiab { margin-left: 1; }
    #c-fiab, #m-fiab { width: 22; }
    #tanda-derecha { width: 2fr; border-left: solid $primary; padding: 0 1; }
    #tanda-opciones Label { margin-top: 1; }
    #tanda-opciones Select, #tanda-opciones Input { width: 100%; }
    .titulo { text-style: bold; color: $accent; }
    .fila-switch { height: auto; margin-top: 1; }
    .fila-switch Label { margin: 1 0 0 1; }
    #tanda-progreso { height: 1fr; }
    #p-total { margin: 1 0; }
    #tanda-log { height: 1fr; border-top: solid $primary; }
    #tanda-pie { height: auto; border-top: solid $primary; padding: 0 1; }
    #tanda-resumen { width: 1fr; padding: 1 0; }
    #tanda-pie Button { margin-left: 1; }
    #ajustes Horizontal { height: auto; }
    #ajustes Label { width: 50; padding: 1 1 0 0; }
    #ajustes Input, #ajustes Select { width: 1fr; }
    Retocar, RetocarVarias, ElegirDlc, Valorar, ConfigurarMuscriptor, FaltaWwise, AlJuego { align: center middle; }
    ConfigurarMuscriptor #dialogo { width: 90%; max-width: 110; max-height: 100%; overflow-y: auto; }
    ConfigurarMuscriptor Label { width: 100%; }
    ConfigurarMuscriptor .paso { margin-top: 1; }
    ConfigurarMuscriptor .botones-paso { height: auto; margin-left: 2; }
    ConfigurarMuscriptor .botones-paso Button { margin-right: 1; }
    #mu-que { margin-top: 1; }
    #t-musc-fila { height: auto; }
    #t-musc-estado { width: 1fr; }
    #dlcs { height: auto; max-height: 12; margin-top: 1; }
    ElegirDlc #dialogo, AlJuego #dialogo { width: 90%; max-width: 120; }
    Retocar #dialogo, RetocarVarias #dialogo { max-height: 100%; overflow-y: auto; }
    RetocarVarias Label { width: 100%; }
    RetocarVarias #dialogo { width: 90; }
    Valorar #dialogo Label { width: 100%; }
    Valorar .fila-switch Label { width: 1fr; }
    ElegirDlc Label, FaltaWwise Label, AlJuego Label { width: 100%; }
    #cfg-buscar-dlc, #cfg-musc-config { margin-left: 1; }
    #dialogo { width: 70; height: auto; border: thick $primary; background: $surface; padding: 1 2; }
    #botones { height: auto; margin-top: 1; }
    #botones Button { margin-right: 2; }
    #carga { dock: bottom; height: 1; background: $boost; color: $text; padding: 0 1; }
    """
    BINDINGS = [
        Binding("q", "quit", T("Salir", "Quit")),
        Binding("v", "visor", T("Ver tablatura", "View tab")),
        Binding("e", "retocar", T("Retocar", "Retouch")),
        Binding("p", "valorar", T("Valorar", "Rate")),
        Binding("b", "reempaquetar", T("Crear .psarc", "Build .psarc")),
        Binding("o", "carpeta", T("Abrir carpeta", "Open folder")),
        Binding("c", "clics", T("Oír clics", "Play clicks")),
        Binding("a", "ab", T("Oír A/B", "Play A/B")),
        Binding("r", "refrescar", T("Refrescar", "Refresh")),
        Binding("slash", "filtrar", T("Filtrar", "Filter")),
        Binding("f", "filtro_fiab", T("Fiabilidad", "Reliability")),
        Binding("escape", "quitar_filtro", T("Quitar filtro", "Clear filter"), show=False),
    ]

    def __init__(self):
        super().__init__()
        self.conf = CONF
        self.salida = c.AQUI / "output"
        self.filas = []                  # songs shown, in table order
        self.todas = []                  # every processed song
        self.elegidas = set()            # Q2: folders of the songs ticked, to retouch them together
        self.retocando = False           # ... while it runs (one at a time), and the request to stop after the song in hand
        self.parar_retoque = False
        self.orden = [("artista", False), ("album", False), ("titulo", False)]   # (column, descending)
        self.proceso = None
        self.items, self.filtro_tanda, self.actual, self.tanda, self.hechas_tanda = [], None, None, {}, []
        self.terminada = False
        self.juego_ofrecido = False
        self.solo_marcadas = False
        self.por_afinacion = False       # D8: batch tree grouped (and the batch run) by tuning
        self.filtro_fiab = None          # C3: reliability filter of the songs table and the batch tree (FILTROS_FIAB)
        self.cola_valorar, self.valorando = [], False      # C2: songs of the batch waiting for their rating
        self.envio_tanda, self.valorar_tanda = False, False
        c.log = self._log_hilo           # messages from auto_cdlc go to the log panel, not to the terminal
        self.sub_title = f"{c.VERSION}"

    def _q(self, *args):
        """query_one on the main screen (songs, batch, settings), also while the tab viewer is on top."""
        return self.screen_stack[0].query_one(*args)

    def check_action(self, action, parameters):
        # the song keys (retouch, build, open folder...) are the main screen's: not while the viewer is open
        if len(self.screen_stack) > 1 and action not in ("quit",):
            return False
        return True

    # ----- layout
    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial="tab-canciones"):
            with TabPane(T("Canciones", "Songs"), id="tab-canciones"):
                with Vertical():
                    with Horizontal(id="canciones-panel"):
                        with Vertical(id="lista"):
                            with Horizontal(id="canciones-filtros"):
                                yield Input(placeholder=T("Filtrar: artista, álbum, canción, afinación, tono…  (tecla /)",
                                                          "Filter: artist, album, song, tuning, tone…  (key /)"),
                                            id="filtro", compact=True)
                                yield Button(self.texto_boton_fiab(), id="c-fiab", compact=True)
                            yield TablaCanciones(id="tabla", cursor_type="row", zebra_stripes=True)
                        yield VerticalScroll(Static(id="informe"), id="detalle")
                    yield RichLog(id="registro", wrap=True, markup=True, max_lines=500)
            with TabPane(T("Tanda", "Batch"), id="tab-tanda"):
                with Vertical():
                    with Horizontal(id="tanda-cuerpo"):
                        with Vertical(id="tanda-lista"):
                            yield Label(id="tanda-cabecera")
                            with Horizontal(id="tanda-botones"):
                                yield Button(T("Todas", "All"), id="m-todas", compact=True)
                                yield Button(T("Ninguna", "None"), id="m-ninguna", compact=True)
                                yield Button(T("Solo nuevas", "Only new"), id="m-nuevas", compact=True)
                                yield Button(T("Invertir", "Invert"), id="m-invertir", compact=True)
                            with Horizontal(id="tanda-ver"):
                                yield Input(placeholder=T("Filtrar: artista, álbum, canción…  (tecla /)",
                                                          "Filter: artist, album, song…  (key /)"), id="tanda-filtro",
                                            compact=True)
                                yield Button(T("Solo marcadas", "Only ticked"), id="m-ver-marcadas", compact=True)
                                yield Button(T("Por afinación", "By tuning"), id="m-por-afin", compact=True)
                                yield Button(self.texto_boton_fiab(), id="m-fiab", compact=True)
                            yield ArbolTanda("input", id="arbol")
                        with ContentSwitcher(initial="tanda-opciones", id="tanda-derecha"):
                            with VerticalScroll(id="tanda-opciones"):
                                yield Label(T("OPCIONES DE LA TANDA", "BATCH OPTIONS"), classes="titulo")
                                yield Label(T("[b]Qué generar[/b]", "[b]What to make[/b]"))
                                yield Select([(T("Solo bajo", "Bass only"), "bajo"),
                                              (T("Bajo + guitarra (experimental)", "Bass + guitar (experimental)"),
                                               "bajo_guitarra")],
                                             id="t-arreglos", allow_blank=False, value="bajo")
                                yield Label(T("Guitarra", "Guitar"), id="t-guitarra-txt")
                                yield Select([(T("MuScriptor: transcrita, acordes y notas (unos 15 min más por canción)",
                                                 "MuScriptor: transcribed, chords and notes (about 15 min more per song)"),
                                               "muscriptor"),
                                              (T("Acompañamiento: acordes de madmom (un minuto más por canción)",
                                                 "Accompaniment: madmom's chords (about a minute more per song)"),
                                               "accompaniment")],
                                             id="t-guitarra", allow_blank=False, value="muscriptor")
                                yield Label(T("Notas del bajo (experimental)", "Bass notes (experimental)"))
                                yield Select([(T("las de config.txt", "config.txt's"), ""),
                                              (T("las de auto-cdlc", "auto-cdlc's"), "own"),
                                              (T("las de MuScriptor (15 min más por canción si no lleva su guitarra)",
                                                 "MuScriptor's (15 min more per song without its guitar)"),
                                               "muscriptor")],
                                             id="t-bajo", allow_blank=False, value="")
                                with Horizontal(id="t-musc-fila"):
                                    yield Label(id="t-musc-estado")
                                    yield Button(T("Configurar MuScriptor…", "Set up MuScriptor…"), id="t-musc-config")
                                yield Label(T("Tono del bajo", "Bass tone"))
                                yield Select([(T("el de cada disco / config", "each album's / config"), "")] +
                                             [(t, t) for t in TONOS], id="t-tono", allow_blank=False, value="")
                                yield Label(T("Púa", "Pick"))
                                yield Select([(T("la de cada disco / detectar", "each album's / detect"), ""),
                                              (T("con púa", "pick"), "yes"), (T("con dedos", "fingers"), "no")],
                                             id="t-pua", allow_blank=False, value="")
                                yield Label(T("Arreglo simplificado", "Simplified arrangement"))
                                yield Select([(T(*NOMBRE_SIMPLE[k]), k) for k in SIMPLE], id="t-simple",
                                             allow_blank=False, value="beat")
                                yield Label(T("Separación del bajo", "Bass separation"))
                                yield Select([(T("la de config.txt", "config.txt's"), ""),
                                              (T("completa: MDX y Demucs (el doble de lenta)",
                                                 "full: MDX and Demucs (twice as slow)"), "auto"),
                                              (T("rápida: solo MDX", "fast: MDX only"), "mdx")],
                                             id="t-sep", allow_blank=False, value="")
                                yield Label(T("Dificultad inicial (%)", "Starting difficulty (%)"))
                                yield Input(id="t-dd")
                                yield Label(T("[dim]0 = la canción empieza en el nivel más fácil[/dim]",
                                              "[dim]0 = the song starts at the easiest level[/dim]"))
                                with Horizontal(classes="fila-switch"):
                                    yield Switch(id="t-enviar", value=True)
                                    yield Label(T("Enviar resultados anónimos", "Send anonymous results"))
                                with Horizontal(classes="fila-switch"):      # roadmap C2
                                    yield Switch(id="t-valorar", value=True)
                                    yield Label(T("Pedir valoración al terminar cada canción [dim](1 a 5, "
                                                  "opcional)[/dim]",
                                                  "Ask for a rating after each song [dim](1 to 5, optional)[/dim]"))
                            with Vertical(id="tanda-progreso"):
                                yield Label(T("PROGRESO", "PROGRESS"), classes="titulo")
                                yield Label(id="p-actual")
                                yield Label(id="p-paso")
                                yield ProgressBar(id="p-total", show_eta=False)
                                yield RichLog(id="tanda-log", wrap=True, max_lines=5000, markup=True)
                    with Horizontal(id="tanda-pie"):
                        yield Label(id="tanda-resumen")
                        yield Button(T("Ver en Canciones", "Show in Songs"), id="t-ver", disabled=True)
                        yield Button(T("▶ Empezar", "▶ Start"), variant="primary", id="t-empezar")
                        yield Button(T("■ Parar", "■ Stop"), variant="error", id="t-parar", disabled=True)
            with TabPane(T("Ajustes", "Settings"), id="tab-ajustes"):
                with VerticalScroll(id="ajustes"):
                    for clave, tipo, opciones, etiqueta in CAMPOS:
                        with Horizontal():
                            yield Label(T(*etiqueta) + f"  [dim]{clave}[/dim]")
                            if tipo == "bool":
                                yield Switch(id=f"cfg-{clave}")
                            elif tipo == "select":
                                yield Select([(o, o) for o in opciones], id=f"cfg-{clave}", allow_blank=True)
                            else:
                                yield Input(id=f"cfg-{clave}")
                            if clave == "psarc_folder":
                                yield Button(T("Buscar Rocksmith…", "Find Rocksmith…"), id="cfg-buscar-dlc")
                            if clave == "guitar_accompaniment":
                                yield Button(T("Configurar MuScriptor…", "Set up MuScriptor…"), id="cfg-musc-config")
                    yield Button(T("Guardar en config.txt", "Save to config.txt"), variant="primary", id="cfg-guardar")
        yield Static(T("Cargando…", "Loading…"), id="carga")
        yield Footer()

    def on_mount(self):
        self.cargar_ajustes()
        self._q("#t-dd", Input).value = f"{float(self.conf.get('start_difficulty', 0) or 0):.0f}"
        s = c._traducir("simple_arrangement", self.conf.get("simple_arrangement", "beat"))[1].lower()
        if s in SIMPLE:
            self._q("#t-simple", Select).value = s
        envio = c._traducir("send_results", self.conf.get("send_results", "ask"))[1].lower()
        self._q("#t-enviar", Switch).value = envio != "no"
        _g = c._traducir("guitar_accompaniment", self.conf.get("guitar_accompaniment", "no"))[1].strip().lower()
        self._q("#t-arreglos", Select).value = "bajo_guitarra" if _g == "muscriptor" or _g in SI else "bajo"
        self._q("#t-guitarra", Select).value = "accompaniment" if _g in SI else "muscriptor"
        self.estado_guitarra_tanda()
        sep = self.conf.get("separation_model", "auto").strip().lower()
        if sep in ("auto", "mdx"):
            self._q("#t-sep", Select).value = sep
        if not c.COMPILAR:
            self.escribir(T("[yellow]Aviso: no se pueden crear .psarc (falta cdlc-pack o está desactivado); "
                            "se reescribirán solo los proyectos.[/yellow]",
                            "[yellow]Warning: .psarc files can't be built (cdlc-pack missing or disabled); "
                            "only the projects will be rewritten.[/yellow]"))
        elif c.COMPILAR and not c.WWISE:
            self.escribir("[yellow]" + T("Aviso: ", "Warning: ") + (
                c.texto_wwise_no_valida() if c.WWISE_NO_VALIDAS else
                c.texto_sin_wwise() + T(". Hasta entonces, cada canción deja el proyecto .rs2dlc, pero no el .psarc.",
                                        ". Until then, each song leaves the .rs2dlc project but no .psarc."))
                + "[/yellow]")
        # songs and input files are read in the background, so the window shows up at once and the line at the
        # bottom says what is being read (with hundreds of songs this takes a while)
        self._giro, self._texto_carga = 0, T("Cargando…", "Loading…")
        self._reloj_carga = self.set_interval(0.15, self._girar_carga)
        self.carga_inicial()

    def _girar_carga(self):
        self._giro = (self._giro + 1) % len(GIRO)
        self._q("#carga", Static).update(f"{GIRO[self._giro]} {self._texto_carga}")

    def _aviso_carga(self, texto):
        self._texto_carga = texto

    @work(thread=True, exclusive=True, group="carga")
    def carga_inicial(self):
        aviso = lambda t: self.call_from_thread(self._aviso_carga, t)
        try:
            todas = canciones(self.salida, lambda k, n: aviso(T(f"Leyendo las canciones procesadas… {k + 1}/{n}",
                                                                f"Reading the processed songs… {k + 1}/{n}")))
            self.call_from_thread(self._poner_canciones, todas)
            items = leer_archivos(self.salida, lambda k, n: aviso(T(f"Leyendo la carpeta input… {k + 1}/{n}",
                                                                    f"Reading the input folder… {k + 1}/{n}")))
            self.call_from_thread(self._poner_archivos, items)
        except Exception as ex:
            self.call_from_thread(self.escribir, f"[red]{T('Error al cargar', 'Error while loading')}: {ex}[/red]")
        finally:
            self.call_from_thread(self._fin_carga)

    def _poner_canciones(self, todas):
        self.todas = todas
        self.pintar_tabla()

    def _poner_archivos(self, items):
        self.items = items
        self.pintar_arbol(reconstruir=True)

    def _fin_carga(self):
        self._reloj_carga.stop()
        self._q("#carga", Static).display = False

    # ----- log helpers
    def escribir(self, texto):
        # the songs screen's log, also while the tab viewer (another screen) is on top
        self.screen_stack[0].query_one("#registro", RichLog).write(texto)

    def _log_hilo(self, msg):
        if threading.current_thread() is threading.main_thread():
            self.escribir(str(msg))
        else:
            self.call_from_thread(self.escribir, str(msg))

    # ----- songs tab
    def cargar_canciones(self):
        self.todas = canciones(self.salida)
        self.pintar_tabla()

    def pintar_tabla(self):
        """Fills the table with the songs that pass the filter, in the chosen order, keeping the selection."""
        t = self._q("#tabla", DataTable)
        antes = self.fila_actual()
        antes = antes["carpeta"] if antes else None
        self.elegidas &= {f["carpeta"] for f in self.todas}          # a song that is gone is not ticked any more
        for f in self.todas:
            f["elegida"] = f["carpeta"] in self.elegidas
        palabras = normal(self._q("#filtro", Input).value).split()
        filas = [f for f in self.todas if coincide(f, palabras) and pasa_fiab(f["fiabilidad"], self.filtro_fiab)]
        if self.filtro_tanda:                              # "Show in Songs" after a batch
            filas = [f for f in filas if normal(f["titulo"]) in self.filtro_tanda]
        for col, desc in reversed(self.orden):          # stable sorts: the first column in self.orden wins
            filas.sort(key=clave_orden(col), reverse=desc)
        principal, desc = self.orden[0]
        if desc:                                         # songs without the value ("?") stay last both ways
            k = clave_orden(principal)
            filas = [f for f in filas if k(f)[0] == 0] + [f for f in filas if k(f)[0] == 1]
        self.filas = filas
        t.clear(columns=True)
        for clave, es, en in COLUMNAS:
            nombre = T(es, en) + ((" ▼" if desc else " ▲") if clave == principal else "")
            t.add_column(nombre, key=clave, width=ANCHO.get(clave))
        for f in self.filas:
            t.add_row(self._marca(f), f["artista"], f["album"], f["titulo"], fiab_txt(f["fiabilidad"]),
                      f"{f['bpm']:.0f}" if f["bpm"] else "?", f["metro"] or "?",
                      afin_corta(f.get("afin")),
                      c.NOMBRE_PRESET.get((f["tono"] or "?").split(" (")[0], (f["tono"] or "?").split(" (")[0]),
                      T("sí", "yes") if f["pua"] else "no",
                      f"{f['velocidad']}" if f["velocidad"] else "?",
                      SIMPLE_INV.get(f["simple"], "?") if f["completo"] else ("yes" if f["simple"] else "no"),
                      f["fecha"][:10], key=str(f["carpeta"]))
        if self.filas:
            pos = next((i for i, f in enumerate(self.filas) if f["carpeta"] == antes), 0)
            t.move_cursor(row=pos)
            self.mostrar(self.filas[pos])
        elif self.todas:
            self._q("#informe", Static).update(T("Ninguna canción coincide con el filtro.",
                                                        "No song matches the filter.")
                                               + (T(" (fiabilidad: ", " (reliability: ")
                                                  + T(*NOMBRE_FILTRO_FIAB[self.filtro_fiab]) + T("; tecla f)", "; key f)")
                                                  if self.filtro_fiab else ""))
        else:
            self._q("#informe", Static).update(T("Todavía no hay canciones procesadas en output.",
                                                        "No processed songs in output yet."))
        self._poner_subtitulo()

    def _poner_subtitulo(self):
        n, m = len(self.filas), len(self.elegidas)
        self.sub_title = f"{c.VERSION} · " + (T(f"{n} canciones", f"{n} songs") if n == len(self.todas)
                                              else T(f"{n} de {len(self.todas)} canciones",
                                                     f"{n} of {len(self.todas)} songs"))
        if m:
            self.sub_title += " · " + T(f"{m} marcada{'s' * (m != 1)} (e: retocar)", f"{m} ticked (e: retouch)")

    # ----- ticks: several songs retouched together (roadmap Q2)
    def _marca(self, f):
        return "\\[x]" if f["carpeta"] in self.elegidas else ""

    def _elegir(self, filas, poner):
        for f in filas:
            (self.elegidas.add if poner else self.elegidas.discard)(f["carpeta"])
            f["elegida"] = poner
        t = self._q("#tabla", DataTable)
        for f in self.filas:
            t.update_cell(str(f["carpeta"]), "elegida", self._marca(f))
        self._poner_subtitulo()

    def action_elegir_cancion(self):
        f = self.fila_actual()
        if f is not None:
            self._elegir([f], f["carpeta"] not in self.elegidas)
            self._q("#tabla", DataTable).action_cursor_down()

    def action_elegir_disco(self):
        """Every song of the cursor's album, also the ones the filter hides; again, none of them."""
        f = self.fila_actual()
        if f is None:
            return
        clave = lambda x: (normal(x["artista"]), normal(x["album"]))
        disco = [x for x in self.todas if clave(x) == clave(f)]
        poner = not all(x["carpeta"] in self.elegidas for x in disco)
        self._elegir(disco, poner)
        self.notify((f["album"] or T("(sin álbum)", "(no album)")) + ": " + (
            T(f"{len(disco)} marcadas", f"{len(disco)} ticked") if poner else T("sin marcar", "not ticked")), markup=False)

    def action_elegir_todas(self):
        self._elegir(self.filas, True)               # the ones in sight

    def action_elegir_ninguna(self):
        self._elegir(self.todas, False)

    def retocar_varias(self):
        filas = [f for f in self.filas if f["carpeta"] in self.elegidas]
        vistas = {f["carpeta"] for f in filas}
        filas += [f for f in self.todas if f["carpeta"] in self.elegidas and f["carpeta"] not in vistas]

        def hecho(cambios):
            if cambios:
                self.retocando, self.parar_retoque = True, False
                self.regenerar_varias(filas, cambios)
            elif cambios == {}:
                self.notify(T("Sin cambios", "No changes"))
        self.push_screen(RetocarVarias(filas), hecho)

    @work(thread=True, group="regenerar-varias")
    def regenerar_varias(self, filas, cambios):
        """The same changes on each song, one after another; one that fails doesn't stop the rest. The ones that failed
        stay ticked, to see what happened and try again."""
        decir = lambda t: self.call_from_thread(self.escribir, t)
        bien, iguales, mal, hechas = 0, 0, [], set()
        try:
            for k, f in enumerate(filas, 1):
                if self.parar_retoque:
                    return
                decir(f"[b]{k}/{len(filas)} {escape(f['nombre'])}[/b]: " + T("trabajando...", "working..."))
                suyos = cambios_para(f, cambios)
                rutas, error, hechos = [], None, []
                if suyos:
                    try:
                        rutas, error, hechos = c.regenerar(f["carpeta"], compilar=c.COMPILAR, **suyos)
                    except Exception as ex:
                        error = str(ex) or type(ex).__name__
                if error:
                    mal.append((f["nombre"], error))
                    decir(f"  [red]ERROR: {escape(error)}[/red]")
                    continue
                hechas.add(f["carpeta"])
                if not suyos or hechos in ([c.texto_sin_cambios()], [c.texto_sin_lrc()]):
                    iguales += 1
                    decir("  " + escape(hechos[0] if hechos else T("ya estaba así", "already like that")))
                else:
                    bien += 1
                    decir("  " + escape("; ".join(hechos)) + "".join(f"\n  [green]-> {escape(r)}[/green]" for r in rutas))
            resumen = T(f"Retocadas {bien} de {len(filas)} canciones", f"{bien} of {len(filas)} songs retouched")
            if iguales:
                resumen += T(f", {iguales} sin cambios", f", {iguales} unchanged")
            if mal:
                resumen += T(f", {len(mal)} con error (siguen marcadas)", f", {len(mal)} failed (still ticked)")
            decir(f"[b]{resumen}[/b]" + "".join(f"\n  [red]{escape(n)}: {escape(e)}[/red]" for n, e in mal))
            self.call_from_thread(self.notify, resumen, severity="warning" if mal else "information", timeout=10)
        finally:
            self.retocando = False
            if not self.parar_retoque:
                self.elegidas -= hechas
                self.call_from_thread(self.cargar_canciones)

    def on_unmount(self):
        self.parar_retoque = True                    # closing the window: the song in hand is finished, not the rest

    def _ocupada(self):
        """Only one rewrite at a time: two would mix their settings."""
        if self.retocando:
            self.notify(T("Espera a que acabe el retoque que está en marcha", "Wait until the retouch under way is done"),
                        severity="warning")
        return self.retocando

    @on(Input.Changed, "#filtro")
    def _filtro(self, ev):
        if ev.value:
            self.filtro_tanda = None
        self.pintar_tabla()

    @on(Input.Submitted, "#filtro")
    def _filtro_hecho(self, ev):
        self._q("#tabla", DataTable).focus()

    def action_quitar_filtro(self):
        if self.filtro_tanda:
            self.filtro_tanda = None
            self.pintar_tabla()
        filtro = self._q("#filtro", Input)
        if filtro.value:
            filtro.value = ""
        self._q("#tabla", DataTable).focus()

    def action_filtrar(self):
        if self._q("TabbedContent").active == "tab-tanda":
            self._q("#tanda-filtro", Input).focus()
            return
        self._q("TabbedContent").active = "tab-canciones"
        self._q("#filtro", Input).focus()

    @on(DataTable.HeaderSelected, "#tabla")
    def _ordenar(self, ev):
        """Click a column header to sort by it; click it again to reverse. Ties keep artist/album/song order."""
        col = str(ev.column_key.value)
        principal, desc = self.orden[0]
        # dates and tempo: highest first; reliability (C3): the ones to check first
        desc = (not desc) if col == principal else col in ("fecha", "bpm", "fiabilidad")
        base = [("artista", False), ("album", False), ("titulo", False)]
        self.orden = [(col, desc)] + [o for o in base if o[0] != col]
        self.pintar_tabla()

    def fila_actual(self):
        t = self._q("#tabla", DataTable)
        if not self.filas or t.cursor_row is None or t.cursor_row >= len(self.filas):
            return None
        return self.filas[t.cursor_row]

    def mostrar(self, f):
        texto = T("[b]Afinación[/b]: ", "[b]Tuning[/b]: ") + afin_larga(f.get("afin")) + "\n"
        texto += T("[b]Fiabilidad[/b]: ", "[b]Reliability[/b]: ") + fiab_txt(f["fiabilidad"]) + (
            "" if f["fiabilidad"] else T(" [dim](sin dato: versión antigua)[/dim]", " [dim](no data: old version)[/dim]"))
        if f["info"].get("marca"):                       # C3: the tag in the game's title
            texto += T(f"  · en el juego: [b]{escape(f.get('titulo_juego') or '')}[/b]",
                       f"  · in the game: [b]{escape(f.get('titulo_juego') or '')}[/b]")
        texto += "\n\n"
        if f["motivos"]:
            texto += "[yellow]" + T("Revisar: ", "Check: ") + ", ".join(f["motivos"]) + "[/yellow]\n\n"
        corr = (f["info"]["analisis"] or {}).get("correcciones") or {}
        if any(c.resumen_correcciones(corr)):
            texto += (T("[cyan]Correcciones del visor: [/cyan]", "[cyan]Viewer corrections: [/cyan]")
                      + c.texto_correcciones(corr)
                      + (T(" [yellow](sin aplicar: ábrela con v y pulsa g)[/yellow]",
                           " [yellow](not applied: open it with v and press g)[/yellow]")
                         if corr.get("sin_aplicar") else "") + "\n\n")
        g = f["info"].get("guitarra_modo")
        if g:
            texto += (T("[b]Guitarra de acompañamiento[/b] (experimental, camino Rítmica)",
                        "[b]Guitar accompaniment[/b] (experimental, Rhythm path)") if g == "chords"
                      else T("[b]Guitarra de MuScriptor[/b] (experimental, camino Rítmica)",
                             "[b]MuScriptor guitar[/b] (experimental, Rhythm path)") if g == "muscriptor"
                      else T("[b]Guitarra de prueba[/b] (G0)", "[b]Guitar test part[/b] (G0)")) + "\n\n"
        if f["info"].get("bajo_notas") == "muscriptor":       # roadmap J5c
            texto += T("[b]Notas del bajo[/b]: las de MuScriptor (experimental; con e, Retocar, vuelves a las de auto-cdlc)",
                       "[b]Bass notes[/b]: MuScriptor's (experimental; e, Retouch, goes back to auto-cdlc's)") + "\n\n"
        val = f["info"].get("valoracion")              # roadmap C2
        texto += (T("[b]Valoración[/b]: ", "[b]Rating[/b]: ") + escape(c.texto_valoracion(val, con_envio=True))
                  if val else T("[b]Valoración[/b]: [dim]sin valorar (pulsa p)[/dim]",
                                "[b]Rating[/b]: [dim]not rated (press p)[/dim]")) + "\n\n"
        mapa = mapa_compases((f["info"]["diag"] or {}).get("compases_dudosos"))
        if mapa:
            texto += mapa + "\n\n"
        inf = f["carpeta"] / "informe.txt"
        if inf.exists():
            texto += escape(inf.read_text(encoding="utf-8", errors="replace"))
        self._q("#informe", Static).update(texto)

    @on(DataTable.RowHighlighted, "#tabla")
    def _resaltada(self, ev):
        if 0 <= ev.cursor_row < len(self.filas):
            self.mostrar(self.filas[ev.cursor_row])

    def action_refrescar(self):
        self.filtro_tanda = None
        self.cargar_canciones()
        if self.proceso is None:
            self.volver_a_opciones()

    def action_carpeta(self):
        f = self.fila_actual()
        if f:
            abrir(f["carpeta"])

    def _abrir_mp3(self, sufijo):
        f = self.fila_actual()
        if not f:
            return
        mp3 = next(iter(f["carpeta"].glob(f"*{sufijo}.mp3")), None)
        if mp3:
            abrir(mp3)
        else:
            self.notify(T("No está ese archivo", "That file isn't there"), severity="warning")

    def action_clics(self):
        self._abrir_mp3("_clics")

    def action_ab(self):
        self._abrir_mp3("_AB")

    @on(DataTable.RowSelected, "#tabla")
    def _elegida(self, ev):
        self.action_visor()

    def action_visor(self):
        """Opens the tab viewer (A2+A3) on the selected song."""
        f = self.fila_actual()
        if f is None or self._q("TabbedContent").active != "tab-canciones":
            return
        if not f["completo"]:
            self.notify(T("Esta canción se procesó con una versión anterior a la 0.5.1: vuelve a procesarla para verla",
                          "This song was processed with a version older than 0.5.1: process it again to view it"),
                        severity="warning")
            return
        from visor import Visor
        try:
            pantalla = Visor(f)
        except Exception as ex:
            self.notify(T(f"No se puede abrir: {ex}", f"Can't open it: {ex}"), severity="error")
            return
        self.push_screen(pantalla, lambda _: self.cargar_canciones())

    def action_retocar(self):
        if self._ocupada():
            return
        if self.elegidas:
            self.retocar_varias()
            return
        f = self.fila_actual()
        if f is None:
            return

        def hecho(cambios):
            if cambios:
                self.retocando = True
                self.regenerar(f, cambios)
            elif cambios == {}:
                self.notify(T("Sin cambios", "No changes"))
        self.push_screen(Retocar(f), hecho)

    # ----- ratings (roadmap C2)
    def _envio_valoracion(self):
        """(can it be sent, switch on by default) from config.txt's send_results and online."""
        conf = c.leer_configuracion()
        envio = c._traducir("send_results", conf.get("send_results", "ask"))[1].lower()
        offline = conf.get("online", "yes").strip().lower() in ("no", "false", "0", "off")
        return envio != "no" and not offline and bool(c.ENVIOS_URL), envio in ("yes", "si", "sí")

    def action_valorar(self):
        f = self.fila_actual()
        if f is None:
            return
        puede, defecto = self._envio_valoracion()
        self.push_screen(Valorar(f["nombre"], f["carpeta"], puede, defecto), lambda r: self._valorada(f["carpeta"], r))

    def _valorada(self, carpeta, r):
        if r is None:
            self._siguiente_valoracion()
            return
        try:
            v = c.guardar_valoracion(carpeta, r["bajo"], r["guitarra"], r["comentario"])
        except Exception as ex:
            self.notify(f"ERROR: {ex}", severity="error")
            self._siguiente_valoracion()
            return
        self.notify((T("Valoración guardada: ", "Rating saved: ") + c.texto_valoracion(v)) if v
                    else T("Valoración quitada", "Rating removed"))
        if v and r["enviar"]:
            self.enviar_valoracion(carpeta)
        self.cargar_canciones()
        self._siguiente_valoracion()

    @work(thread=True, group="valoracion")
    def enviar_valoracion(self, carpeta):
        estado = c.enviar_valoracion(carpeta)
        self.call_from_thread(self.notify, {
            "enviada": T("Valoración enviada, gracias", "Rating sent, thank you"),
            "pendiente": T("No se pudo enviar la valoración: se manda en la siguiente tanda",
                           "Couldn't send the rating: it goes with the next batch")}.get(
            estado, T("No se pudo enviar la valoración", "Couldn't send the rating")))
        self.call_from_thread(self.cargar_canciones)

    def _pedir_valoracion_tanda(self, it):
        """After each song of the interface's batch (switch in the batch options): queued, one dialog at a time."""
        self.cola_valorar.append(it)
        if not self.valorando:
            self._siguiente_valoracion()

    def _siguiente_valoracion(self):
        self.valorando = False
        if self.cola_valorar and len(self.screen_stack) > 1:   # another dialog or the viewer is open: wait for it
            self.valorando = True
            self.set_timer(2, self._siguiente_valoracion)
            return
        while self.cola_valorar:
            it = self.cola_valorar.pop(0)
            carpeta = it.get("carpeta")
            if carpeta is None or not Path(carpeta).is_dir():
                continue
            puede, defecto = self._envio_valoracion()
            defecto = defecto or self.envio_tanda
            self.valorando = True
            self.push_screen(Valorar(it["titulo"], carpeta, puede, defecto, de_tanda=True),
                             lambda r, carpeta=carpeta: self._valorada(carpeta, r))
            return

    def action_reempaquetar(self):
        f = self.fila_actual()
        if f and not self._ocupada():
            self.retocando = True
            self.regenerar(f, {})

    @work(thread=True, exclusive=True, group="regenerar")
    def regenerar(self, f, cambios):
        self.call_from_thread(self.escribir, f"[b]{f['nombre']}[/b]: " + T("trabajando...", "working..."))
        try:
            rutas, error, hechos = c.regenerar(f["carpeta"], compilar=c.COMPILAR, **cambios)
        except Exception as ex:
            rutas, error, hechos = [], str(ex), []
        finally:
            self.retocando = False
        if hechos and cambios:
            self.call_from_thread(self.escribir, "  " + "; ".join(hechos))
        for r in rutas:
            self.call_from_thread(self.escribir, f"  [green]-> {r}[/green]")
        if error and (c.COMPILAR or not hechos):
            self.call_from_thread(self.escribir, f"  [red]ERROR: {error}[/red]")
        self.call_from_thread(self.cargar_canciones)

    # ----- batch tab
    def cargar_archivos(self):
        self.items = leer_archivos(self.salida)
        self.pintar_arbol(reconstruir=True)

    def pintar_arbol(self, reconstruir=False):
        arbol = self._q("#arbol", ArbolTanda)
        if reconstruir:
            antes = arbol.cursor_node.data if arbol.cursor_node is not None and arbol.cursor_node.data else {}
            antes = antes.get("item") or (antes.get("grupo") or [None])[0]
            arbol.clear()
            arbol.show_root = False
            grupos = {}
            if self.por_afinacion:       # D8: tuning > artist > song, highest tuning first, "?" (not processed) last
                self.grupos_afin()
                for it in sorted(self.visibles(), key=self.clave_afinacion):
                    grupos.setdefault(self.nombre_grupo_afin(it), {}).setdefault(it["artista"], []).append(it)
            else:
                for it in sorted(self.visibles(), key=lambda x: (normal(x["artista"]), normal(x["album"]), normal(x["titulo"]))):
                    grupos.setdefault(it["artista"], {}).setdefault(it["album"], []).append(it)
            for artista, albumes in grupos.items():
                na = arbol.root.add("", data={"grupo": [i for l in albumes.values() for i in l]}, expand=True)
                na.data["nombre"] = artista
                for album, items in albumes.items():
                    nb = na.add("", data={"grupo": items, "nombre": album}, expand=True)
                    for it in items:
                        it["nodo"] = nb.add_leaf("", data={"item": it})
            if antes is not None and antes.get("nodo") is not None and antes in self.visibles():
                self.call_after_refresh(arbol.move_cursor, antes["nodo"])
        caja = lambda m: "\\[x] " if m is True else "\\[-] " if m is None else "\\[ ] "
        def pintar(nodo):
            d = nodo.data or {}
            if "item" in d:
                it = d["item"]
                est = it["resultado"] or ("[dim]" + T(*ESTADOS[it["estado"]]) + "[/dim]")
                dur = f"  [dim]{int(it['dur'] // 60)}:{int(it['dur'] % 60):02d}[/dim]" if it["dur"] else ""
                # in a tuning group the song shows its own cents only when the group spans several
                afin = f"  [cyan]{escape(it['afin']['corta'])}[/cyan]" if it.get("afin") and (
                    not self.por_afinacion or (it.get("grupo_afin") or {}).get("corta") != it["afin"]["corta"]) else ""
                fiab = f"  {fiab_txt(it['fiab'], palabra=False)}" if it.get("fiab") and not it["resultado"] else ""  # C3
                nodo.set_label(f"{caja(it['marcada'])}{escape(it['titulo'])}  {est}{fiab}{afin}{dur}")
            elif "grupo" in d:
                ms = [i["marcada"] for i in d["grupo"]]
                m = True if all(ms) else False if not any(ms) else None
                nodo.set_label(f"{caja(m)}[b]{escape(d['nombre'])}[/b]\u00a0 [dim]({len(ms)})[/dim]")
            for h in nodo.children:
                pintar(h)
        pintar(arbol.root)
        self.actualizar_resumen()

    def grupos_afin(self):
        """D8: each song's tuning group (it["grupo_afin"]): the same tuning within MARGEN_CENTS counts as one, worked
        out over all the songs in input so the tree, the summary and the batch order agree."""
        for it, g in zip(self.items, c.agrupar_afinaciones([i.get("afin") for i in self.items])):
            it["grupo_afin"] = g

    @staticmethod
    def clave_afinacion(it):
        a, g = it.get("afin"), it.get("grupo_afin")
        return (a is None or g is None, g["orden"] if g else 0, g["corta"] if g else "", a["orden"] if a else 0,
                normal(it["artista"]), normal(it["album"]), normal(it["titulo"]))

    @staticmethod
    def nombre_grupo_afin(it):
        if it.get("afin") and it.get("grupo_afin"):
            return it["grupo_afin"]["larga"]
        return T("? (sin procesar todavía o de una versión antigua)", "? (not processed yet, or from an old version)")

    # ----- C3: reliability filter, the same for the songs table and the batch tree
    def texto_boton_fiab(self):
        return T("Fiab.: ", "Rel.: ") + T(*NOMBRE_FILTRO_FIAB[getattr(self, "filtro_fiab", None)])

    def action_filtro_fiab(self):
        self.filtro_fiab = FILTROS_FIAB[(FILTROS_FIAB.index(self.filtro_fiab) + 1) % len(FILTROS_FIAB)]
        for b in ("#c-fiab", "#m-fiab"):
            boton = self._q(b, Button)
            boton.label = self.texto_boton_fiab()
            boton.set_class(self.filtro_fiab is not None, "activo")
        self.pintar_tabla()
        self.pintar_arbol(reconstruir=True)

    @on(Button.Pressed, "#c-fiab")
    @on(Button.Pressed, "#m-fiab")
    def _b_fiab(self):
        self.action_filtro_fiab()

    def action_por_afinacion(self):
        """D8: the batch tree grouped by tuning (and the batch run in that order), so the songs that share a tuning go
        together and you don't retune between them. Only processed songs have a tuning; the rest go under "?"."""
        self.por_afinacion = not self.por_afinacion
        self._q("#m-por-afin", Button).set_class(self.por_afinacion, "activo")
        self.pintar_arbol(reconstruir=True)

    @on(Button.Pressed, "#m-por-afin")
    def _b_por_afin(self):
        self.action_por_afinacion()

    def texto_afin_tanda(self, items):
        """Summary line about the tunings of these songs (D8): how many different ones, and how to group them."""
        self.grupos_afin()
        txt, n = c.texto_afinaciones([i.get("afin") for i in items], [i.get("grupo_afin") for i in items])
        if not txt:
            return ""
        sin = sum(1 for i in items if not i.get("afin"))
        txt = "\n" + ("[yellow]" if n > 1 else "") + txt + ("[/yellow]" if n > 1 else "")
        if sin:
            txt += T(f" [dim](y {sin} sin afinación todavía)[/dim]", f" [dim](and {sin} with no tuning yet)[/dim]")
        if n > 1 and not self.por_afinacion:
            txt += T(" · [b]a[/b] o [b]Por afinación[/b] las agrupa para no reafinar entre canciones",
                     " · [b]a[/b] or [b]By tuning[/b] groups them so you don't retune between songs")
        return txt

    def separacion_completa(self):
        """Whether the batch will use the full separation (MDX and Demucs): the batch option or config.txt."""
        try:
            v = self._q("#t-sep", Select).value
        except Exception:
            v = ""
        return (v or self.conf.get("separation_model", "auto").strip().lower() or "auto") == "auto"

    @on(Select.Changed, "#t-sep")
    def separacion_cambiada(self):
        self.actualizar_resumen()

    def bajo_tanda(self):
        """Whether the batch takes its bass notes from MuScriptor (J5c): the batch option or config.txt's bass_notes."""
        try:
            v = c.leer_bajo_notas(self._q("#t-bajo", Select).value or self.conf.get("bass_notes"))
        except Exception:
            return False
        return v == "muscriptor" or (v == "with_guitar" and self.guitarra_tanda() == "muscriptor")

    def usa_muscriptor(self):
        """Whether the batch runs MuScriptor, for the guitar or for the bass notes."""
        return self.guitarra_tanda() == "muscriptor" or self.bajo_tanda()

    @on(Select.Changed, "#t-bajo")
    @on(Select.Changed, "#t-guitarra")
    @on(Select.Changed, "#t-arreglos")
    def guitarra_cambiada(self):
        self.estado_guitarra_tanda()
        self.actualizar_resumen()

    def guitarra_tanda(self):
        """What the batch makes for the guitar: 'no', 'accompaniment' or 'muscriptor' (the --guitar value)."""
        try:
            if self._q("#t-arreglos", Select).value != "bajo_guitarra":
                return "no"
            return self._q("#t-guitarra", Select).value or "muscriptor"
        except Exception:
            return "no"

    def texto_arreglos(self):
        g = self.guitarra_tanda()
        de = T(" (notas de MuScriptor)", " (MuScriptor's notes)") if self.bajo_tanda() else ""
        return {"no": T("solo bajo", "bass only") + de,
                "accompaniment": T("bajo + guitarra de acompañamiento (madmom)", "bass + accompaniment guitar (madmom)") + de,
                "muscriptor": T("bajo + guitarra de MuScriptor", "bass + MuScriptor guitar") + de}[g]

    def estado_guitarra_tanda(self):
        """Shows the guitar choice only with 'Bass + guitar', and whether MuScriptor is set up."""
        try:
            con = self._q("#t-arreglos", Select).value == "bajo_guitarra"
            musc = self.usa_muscriptor()
            self._q("#t-guitarra-txt", Label).display = con
            self._q("#t-guitarra", Select).display = con
            self._q("#t-musc-fila").display = musc
            if musc:
                listo = c.muscriptor_listo()
                self._q("#t-musc-estado", Label).update(
                    T("[green]✓ listo[/green]", "[green]✓ ready[/green]") if listo else
                    T("[yellow]✗ falta configurarlo (una vez)[/yellow]",
                      "[yellow]✗ not set up yet (once)[/yellow]"))
                self._q("#t-musc-config", Button).label = (T("Revisar…", "Check…") if listo else
                                                           T("Configurar MuScriptor…", "Set up MuScriptor…"))
        except Exception:
            pass

    @on(Button.Pressed, "#t-musc-config")
    @on(Button.Pressed, "#cfg-musc-config")
    def _boton_muscriptor(self):
        self.configurar_muscriptor()

    def configurar_muscriptor(self, despues=None):
        def hecho(listo):
            self.estado_guitarra_tanda()
            if listo and despues:
                despues()
        self.push_screen(ConfigurarMuscriptor(), hecho)

    def actualizar_resumen(self):
        marcadas = [i for i in self.items if i["marcada"]]
        n = {k: sum(1 for i in self.items if i["estado"] == k) for k in ESTADOS}
        self._q("#tanda-cabecera", Label).update(
            T("[b]CANCIONES EN INPUT[/b]\u00a0 ", "[b]SONGS IN INPUT[/b]\u00a0 ") + f"({len(self.items)} · " +
            ", ".join(f"{v} {T(*(ESTADOS if v == 1 else ESTADOS_PLURAL)[k])}" for k, v in n.items() if v) + ")" +
            (T(f"  · se ven {len(self.visibles())}", f"  · showing {len(self.visibles())}")
             if len(self.visibles()) != len(self.items) else ""))
        if self.proceso is not None or self.terminada:
            return
        if not self.items:
            txt = T("No hay canciones en input. Mete los mp3 en la carpeta input (o en subcarpetas) y pulsa r.",
                    "No songs in input. Put your mp3s in the input folder (or subfolders) and press r.")
        elif not marcadas:
            txt = T("Marca las canciones que quieras procesar (espacio, o los botones de arriba).",
                    "Tick the songs to process (space, or the buttons above).")
        else:
            nuevas = sum(1 for i in marcadas if i["estado"] == "nueva")
            completa = self.separacion_completa()
            seg = (c.historial(self.salida, completa)[0] or (540.0 if completa else 270.0)) * len(marcadas)
            try:
                g = self.guitarra_tanda()                      # C1: madmom, a minute; I8: MuScriptor, ~15 min
                seg += ((60.0 if g == "accompaniment" else 0.0) + 900.0 * self.usa_muscriptor()) * len(marcadas)
            except Exception:
                pass
            txt = T(f"Se van a procesar [b]{len(marcadas)}\u00a0[/b]" + ("canción" if len(marcadas) == 1 else "canciones"),
                    f"[b]{len(marcadas)}\u00a0[/b]" + ("song" if len(marcadas) == 1 else "songs") + " to process")
            if len(marcadas) - nuevas:
                txt += T(f" ({nuevas} nuevas, {len(marcadas) - nuevas} se repiten)",
                         f" ({nuevas} new, {len(marcadas) - nuevas} redone)")
            txt += T(" · unos ", " · about ") + c.duracion_txt(seg)
            txt += T(" · se genera: [b]", " · makes: [b]") + self.texto_arreglos() + "[/b]"
            txt += self.texto_afin_tanda(marcadas)
        self._q("#tanda-resumen", Label).update(txt)
        self._q("#t-empezar", Button).disabled = not marcadas

    def marcar_nodo(self, nodo):
        d = nodo.data or {}
        if self.proceso is not None or self.terminada:
            return
        if "item" in d:
            d["item"]["marcada"] = not d["item"]["marcada"]
        elif "grupo" in d:
            nuevo = not all(i["marcada"] for i in d["grupo"])
            for i in d["grupo"]:
                i["marcada"] = nuevo
        self.pintar_arbol(reconstruir=self.solo_marcadas)

    def visibles(self):
        """Songs the tree shows: those matching the batch filter and, with "Only ticked" on, the ticked ones."""
        palabras = normal(self._q("#tanda-filtro", Input).value).split()
        return [i for i in self.items
                if (not self.solo_marcadas or i["marcada"])
                and pasa_fiab(i.get("fiab"), self.filtro_fiab)
                and all(p in normal(f"{i['artista']} {i['album']} {i['titulo']}" + palabras_fiab(i.get("fiab")))
                        for p in palabras)]

    def _marcar(self, regla):
        """All / None / Only new / Invert: they act on the songs shown (all of them when nothing filters)."""
        if self.proceso is None and not self.terminada:
            for i in self.visibles():
                i["marcada"] = regla(i)
            self.pintar_arbol(reconstruir=self.solo_marcadas)

    def action_ver_marcadas(self):
        self.solo_marcadas = not self.solo_marcadas
        self._q("#m-ver-marcadas", Button).set_class(self.solo_marcadas, "activo")
        self.pintar_arbol(reconstruir=True)

    @on(Button.Pressed, "#m-ver-marcadas")
    def _b_ver_marcadas(self):
        self.action_ver_marcadas()

    @on(Input.Changed, "#tanda-filtro")
    def _tanda_filtro(self, ev):
        self.pintar_arbol(reconstruir=True)

    @on(Input.Submitted, "#tanda-filtro")
    def _tanda_filtro_hecho(self, ev):
        self._q("#arbol", ArbolTanda).focus()

    def action_marcar_todas(self):
        self._marcar(lambda i: True)

    def action_marcar_ninguna(self):
        self._marcar(lambda i: False)

    def action_marcar_nuevas(self):
        self._marcar(lambda i: i["estado"] == "nueva")

    def action_marcar_invertir(self):
        self._marcar(lambda i: not i["marcada"])

    @on(Button.Pressed, "#m-todas")
    def _b_todas(self):
        self.action_marcar_todas()

    @on(Button.Pressed, "#m-ninguna")
    def _b_ninguna(self):
        self.action_marcar_ninguna()

    @on(Button.Pressed, "#m-nuevas")
    def _b_nuevas(self):
        self.action_marcar_nuevas()

    @on(Button.Pressed, "#m-invertir")
    def _b_invertir(self):
        self.action_marcar_invertir()

    @on(Tree.NodeSelected, "#arbol")
    def _clic_arbol(self, ev):
        if ev.node.data and "item" in ev.node.data:      # click (or Enter) on a song ticks it
            self.marcar_nodo(ev.node)

    @on(Button.Pressed, "#t-empezar")
    def _boton_empezar(self):
        self.empezar()

    def empezar(self, sin_wwise=False):
        if self.terminada:                       # after a batch the button reads "New batch"
            self.volver_a_opciones()
            return
        marcadas = [i for i in self.items if i["marcada"]]
        if not marcadas:
            self.notify(T("No hay canciones marcadas", "No songs ticked"), severity="warning")
            return
        if c.COMPILAR and not c.WWISE and not sin_wwise:
            c.WWISE = c.buscar_wwise(c.leer_configuracion().get("wwise") or None)   # it may have been installed since
            if not c.WWISE:
                self.push_screen(FaltaWwise(), lambda seguir: self.empezar(sin_wwise=True) if seguir else None)
                return
        if self.usa_muscriptor() and not c.muscriptor_listo():
            self.notify(T("Antes, configura MuScriptor (una vez): la tanda empieza al terminar.",
                          "Set up MuScriptor first (once): the batch starts when it's done."))
            self.configurar_muscriptor(despues=lambda: self.empezar(sin_wwise=sin_wwise))
            return
        if self.por_afinacion:                   # D8: processed in the tree's order, tuning by tuning
            self.grupos_afin()
            marcadas.sort(key=self.clave_afinacion)
        orden = [sys.executable, str(c.AQUI / "auto_cdlc.py"), "--no-questions", "--no-update",
                 *[str(i["ruta"]) for i in marcadas]]
        dd = self._q("#t-dd", Input).value.replace("%", "").strip()
        if dd:
            orden += ["--start-difficulty", dd]
        orden += ["--simple", self._q("#t-simple", Select).value]
        if self._q("#t-tono", Select).value:
            orden += ["--tone", self._q("#t-tono", Select).value]
        if self._q("#t-pua", Select).value:
            orden += ["--pick", self._q("#t-pua", Select).value]
        orden += ["--send", "yes" if self._q("#t-enviar", Switch).value else "no"]
        self.envio_tanda = self._q("#t-enviar", Switch).value
        self.valorar_tanda = self._q("#t-valorar", Switch).value
        orden += ["--guitar", self.guitarra_tanda()]
        if self._q("#t-bajo", Select).value:
            orden += ["--bass-notes", self._q("#t-bajo", Select).value]
        if self._q("#t-sep", Select).value:
            orden += ["--separation", self._q("#t-sep", Select).value]
        if any(i["estado"] != "nueva" for i in marcadas):
            orden.append("--force")           # a ticked song that was already done (or failed) is redone
        for i in self.items:
            i["resultado"] = ("[dim]" + T("en cola", "queued") + "[/dim]") if i["marcada"] else None
        self.tanda = {i["ruta"].name: i for i in marcadas}
        self.hechas_tanda = []
        barra = self._q("#p-total", ProgressBar)
        barra.update(total=len(marcadas), progress=0)
        self._q("#p-actual", Label).update("")
        self._q("#p-paso", Label).update("")
        self._q("#tanda-derecha", ContentSwitcher).current = "tanda-progreso"
        self._q("#t-empezar", Button).disabled = True
        self._q("#t-parar", Button).disabled = False
        self._q("#t-ver", Button).disabled = True
        self._q("#tanda-log", RichLog).clear()
        self.proceso = True                 # set before the thread starts: the list is locked from now on
        self._q("#tanda-filtro", Input).value = ""
        self.solo_marcadas = True           # while it runs, the tree shows just this batch
        self._q("#m-ver-marcadas", Button).set_class(True, "activo")
        self._q("#tanda-resumen", Label).update(
            T(f"Procesando {len(marcadas)} " + ("canción…" if len(marcadas) == 1 else "canciones…"),
              f"Processing {len(marcadas)} " + ("song…" if len(marcadas) == 1 else "songs…")))
        self.pintar_arbol(reconstruir=True)
        self.lanzar(orden)

    def _linea_tanda(self, linea):
        """Follows the batch's output: which song is running, how it ended, the current step."""
        import re
        self._q("#tanda-log", RichLog).write(linea)
        m = re.match(r"\s*\[(\d+)/(\d+)\] (.+?)  \(", linea)
        if m:
            it = self.tanda.get(m.group(3))
            if it:
                it["resultado"] = "[yellow]" + T("en marcha…", "running…") + "[/yellow]"
                self.actual = it
                self._q("#p-actual", Label).update(
                    T(f"Canción {m.group(1)} de {m.group(2)} · ", f"Song {m.group(1)} of {m.group(2)} · ") +
                    f"[b]{it['titulo']}[/b]")
                self.pintar_arbol()
            return
        it = getattr(self, "actual", None)
        if it is None:
            return
        fin = None
        paso = re.match(r"\s*\[(\d)/(\d)\] ", linea)
        if paso:                                 # steps inside a song: move the bar a little
            self._q("#p-total", ProgressBar).update(
                progress=len(self.hechas_tanda) + (int(paso.group(1)) - 1) / int(paso.group(2)))
        if linea.startswith("  OK:"):
            dudosa = re.search(r"fiabilidad|reliability|cuidado|careful", linea, re.I)
            fin = ("[green]" + T("hecha", "done") + "[/green] · " +
                   ("[yellow]" + T("revisar", "check it") + "[/yellow]" if dudosa else T("fiable", "reliable")))
            if it.get("carpeta") is not None:   # D8: the tuning it just got, from its folder
                try:
                    it["afin"] = c.afinacion_cancion(it["carpeta"])
                except Exception:
                    pass
                it["fiab"] = c.fiabilidad_cancion(it["carpeta"])     # C3: and its reliability
            if it.get("fiab"):
                fin = "[green]" + T("hecha", "done") + "[/green] · " + fiab_txt(it["fiab"])
            if self.valorar_tanda:              # roadmap C2: rating dialog, the batch keeps going meanwhile
                self._pedir_valoracion_tanda(it)
        elif linea.startswith(("  ERROR:", "  SIN BAJO:", "  NO BASS:")):
            fin = "[red]" + ("error" if "ERROR" in linea else T("sin bajo", "no bass")) + "[/red]"
        if fin:
            it["resultado"] = fin
            self.hechas_tanda.append(it)
            self.actual = None
            self._q("#p-total", ProgressBar).update(progress=len(self.hechas_tanda))
            self._q("#p-paso", Label).update("")
            self.pintar_arbol()
        elif linea.strip():
            self._q("#p-paso", Label).update("[dim]" + linea.strip()[:70] + "[/dim]")

    @work(thread=True, exclusive=True, group="tanda")
    def lanzar(self, orden):
        entorno = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
        flags = subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0
        self.proceso = subprocess.Popen(orden, cwd=str(c.AQUI), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
                                        env=entorno, creationflags=flags)
        for linea in self.proceso.stdout:
            linea = linea.rstrip()
            # progress bars of the models would flood the log
            if linea and "it/s]" not in linea and "s/it]" not in linea and "Warning" not in linea:
                self.call_from_thread(self._linea_tanda, linea)
        codigo = self.proceso.wait()
        self.call_from_thread(self._q("#tanda-log", RichLog).write,
                              T(f"--- terminado (código {codigo}) ---", f"--- finished (code {codigo}) ---"))
        self.call_from_thread(self._tanda_terminada)

    def _tanda_terminada(self):
        self.proceso = None
        self._q("#t-parar", Button).disabled = True
        hechas = len(self.hechas_tanda)
        for i in self.items:                    # songs that never started (stopped batch)
            if i["marcada"] and i not in self.hechas_tanda:
                i["resultado"] = "[dim]" + T("no procesada", "not processed") + "[/dim]"
        self._q("#tanda-resumen", Label).update(
            T(f"Tanda terminada: {hechas} de {len(self.tanda)} canciones. ", f"Batch finished: {hechas} of {len(self.tanda)} songs. ") +
            T("[b]Ver en Canciones[/b] para revisarlas, [b]Nueva tanda[/b] para otra.",
              "[b]Show in Songs[/b] to check them, [b]New batch[/b] for another one.")
            + self.texto_afin_tanda([i for i in self.hechas_tanda if i.get("afin")]))
        self._q("#t-ver", Button).disabled = not hechas
        self.terminada = True
        self._q("#t-empezar", Button).label = T("Nueva tanda", "New batch")
        self._q("#t-empezar", Button).disabled = False
        self.pintar_arbol()
        self.cargar_canciones()
        if hechas and c.COMPILAR:
            self.ofrecer_juego()

    # ----- from auto-cdlc's psarc folder to the game (Q5)
    def ofrecer_juego(self, dlc=None):
        """After a batch, once per session: with psarc_folder empty, looks for Rocksmith and, if it is here, asks. dlc: only that folder, the one
        just chosen in Settings."""
        if dlc is None:
            if self.juego_ofrecido or (c.leer_configuracion().get("psarc_folder") or "").strip():
                return
            self.juego_ofrecido = True
        self._buscar_juego(Path(c.AQUI / "psarc") if dlc else Path(c.CARPETA_PSARC), dlc)

    @work(thread=True)
    def _buscar_juego(self, origen, dlc):
        dlcs = [dlc] if dlc else [d for d in c.carpetas_rocksmith() if d.is_dir()]
        if dlcs and (not dlc or c.psarc_que_faltan(origen, dlc)["faltan"]):
            self.call_from_thread(self.push_screen, AlJuego(origen, dlcs), self._al_juego)

    def _al_juego(self, r):
        if r is None:
            return
        dlc, faltan = r
        if c.leer_configuracion().get("psarc_folder") != dlc:
            c.poner_clave("psarc_folder", dlc)
            self.conf = c.entorno_basico()
            self._q("#cfg-psarc_folder", Input).value = dlc
        self.notify(T(f"Los .psarc nuevos irán a {dlc}", f"New .psarc files will go to {dlc}"))
        if faltan:
            self.notify(T(f"Copiando {len(faltan)} .psarc…", f"Copying {len(faltan)} .psarc…"))
            self._copiar_al_juego(faltan, dlc)

    @work(thread=True)
    def _copiar_al_juego(self, faltan, dlc):
        copiados, errores = c.copiar_psarc(faltan, dlc)
        self.call_from_thread(self.notify, c.texto_copiados(copiados, errores), severity="warning" if errores else "information", timeout=15)

    @on(Button.Pressed, "#t-ver")
    def ver_en_canciones(self):
        """Songs tab filtered to this batch's songs (by title)."""
        self._q("TabbedContent").active = "tab-canciones"
        titulos = [i["titulo"] for i in self.hechas_tanda]
        self.filtro_tanda = {normal(t) for t in titulos}
        if self.por_afinacion:                   # D8: the batch sorted by tuning there too
            self.orden = [("afinacion", False), ("artista", False), ("album", False), ("titulo", False)]
        self._q("#filtro", Input).value = ""
        self.pintar_tabla()
        self._q("#tabla", DataTable).focus()

    def volver_a_opciones(self):
        self.terminada = False
        self.solo_marcadas = False
        self._q("#m-ver-marcadas", Button).set_class(False, "activo")
        self._q("#t-empezar", Button).label = T("▶ Empezar", "▶ Start")
        self._q("#tanda-derecha", ContentSwitcher).current = "tanda-opciones"
        self._q("#t-ver", Button).disabled = True
        self.cargar_archivos()

    @on(Button.Pressed, "#t-parar")
    def parar(self):
        if self.proceso not in (None, True) and self.proceso.poll() is None:
            self.proceso.terminate()
            self.notify(T("Parando la tanda (la canción en curso se pierde)", "Stopping the batch (the current song is lost)"))

    # ----- settings tab
    def cargar_ajustes(self):
        conf = c.leer_configuracion()
        for clave, tipo, opciones, _ in CAMPOS:
            v = conf.get(clave, "")
            w = self._q(f"#cfg-{clave}")
            if tipo == "bool":
                w.value = (v or ("no" if clave in NO_POR_DEFECTO else "yes")).lower() in SI
            elif tipo == "select":
                v = v.lower()
                if v in opciones:
                    w.value = v
                else:
                    w.clear()
            else:
                w.value = v

    @on(Button.Pressed, "#cfg-buscar-dlc")
    def buscar_dlc(self):
        self._q("#cfg-buscar-dlc", Button).disabled = True
        self.notify(T("Buscando instalaciones de Rocksmith (hasta medio minuto)…",
                      "Looking for Rocksmith installs (up to half a minute)…"))
        self._buscar_dlc()

    @work(thread=True)
    def _buscar_dlc(self):
        dlcs = c.carpetas_rocksmith()
        self.call_from_thread(self._dlc_encontradas, dlcs)

    def _dlc_encontradas(self, dlcs):
        self._q("#cfg-buscar-dlc", Button).disabled = False

        def elegida(r):
            if r is not None:
                self._q("#cfg-psarc_folder", Input).value = r
                self.notify(T("Pulsa Guardar para aplicarlo.", "Press Save to apply it."))
        self.push_screen(ElegirDlc(dlcs), elegida)

    @on(Button.Pressed, "#cfg-guardar")
    def guardar(self):
        conf = c.leer_configuracion()
        cambiadas = []
        for clave, tipo, opciones, _ in CAMPOS:
            w = self._q(f"#cfg-{clave}")
            if tipo == "bool":
                v = "yes" if w.value else "no"
            elif tipo == "select":
                v = "" if w.value is Select.BLANK else str(w.value)
            else:
                v = w.value.strip()
            defecto = "no" if clave in NO_POR_DEFECTO else "yes"
            if v != conf.get(clave, "") and not (tipo == "bool" and ((conf.get(clave) or defecto).lower() in SI) == w.value):
                c.poner_clave(clave, v)
                cambiadas.append(clave)
        if cambiadas:
            self.conf = c.entorno_basico()
            self.notify(T("Guardado: ", "Saved: ") + ", ".join(cambiadas) +
                        (T(" (el idioma cambia al volver a abrir)", " (the language changes when reopened)")
                         if "language" in cambiadas else ""))
            carpeta = Path(self.conf.get("psarc_folder") or "") if "psarc_folder" in cambiadas else None
            if carpeta and carpeta.name.lower() == "dlc" and carpeta.is_dir() and not (conf.get("psarc_folder") or "").strip():
                self.ofrecer_juego(carpeta)              # the songs made until now stayed in auto-cdlc's folder
        else:
            self.notify(T("No había cambios", "Nothing changed"))


def main():
    AutoCdlc().run()


if __name__ == "__main__":
    main()
