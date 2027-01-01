"""
visor.py - Tab viewer and corrections for the text interface (roadmap A2+A3).

Opened from the Songs tab (key v or Enter). Shows the song's bass tab bar by bar, with the per-bar confidence
map (A4) and the sections, plays the song from any bar with the tab's bass on top while the cursor follows it,
and lets the player fix what's wrong: a note an octave up or down, on another string, removed, a whole bar a
sixteenth earlier or later, a bar marked "this is wrong", the sections named by hand, and a note made a dead
note (an x, roadmap B3) or a plucked one again. The corrections are
saved in the song's analisis.json as they are made (the analysed tab is kept as it was) and the g key writes the
XML, the .gp5 and the .psarc with them, without analysing the audio again (auto_cdlc.regenerar). The bars marked
wrong and the corrections can be sent with the anonymous results: labelled data to improve the detection.
The l key shows one difficulty level as the game will have it (B11b), to check the levels while playing along;
in that view nothing can be corrected.
"""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from textual import on, work
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, Footer, Input, Label, OptionList, Static, Switch

import auto_cdlc as c

T = c.T
SR = 44100
ETIQUETA_SECCION = {"intro": ("intro", "intro"), "verse": ("estrofa", "verse"),
                    "prechorus": ("preestribillo", "pre-chorus"), "chorus": ("estribillo", "chorus"),
                    "bridge": ("puente", "bridge"), "solo": ("solo", "solo"), "riff": ("riff", "riff"),
                    "outro": ("final", "outro")}
MODOS_AUDIO = ["mezcla", "ab", "cancion"]
NOMBRE_AUDIO = {"mezcla": ("canción + bajo de la tablatura", "song + the tab's bass"),
                "ab": ("A/B: canción a la izquierda, tablatura a la derecha", "A/B: song left, tab right"),
                "cancion": ("solo la canción", "song only")}
LATENCIA = 0.08            # seconds between starting the player and hearing the sound (rough)


def min_seg(t):
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def etiqueta_seccion(nombre):
    return T(*ETIQUETA_SECCION[nombre]) if nombre in ETIQUETA_SECCION else nombre


# ---------------------------------------------------------------- the song as the viewer sees it
class Cancion:
    """A processed song's analysed tab with the corrections on top, in the shape the viewer draws."""

    def __init__(self, carpeta):
        self.carpeta = Path(carpeta)
        self.an = json.loads((self.carpeta / c.ANALISIS).read_text(encoding="utf-8"))
        self.nombre = self.an.get("nombre") or self.carpeta.name
        self.completo = np.array(self.an["completo"], dtype=float)
        self.compases = [tuple(int(x) for x in b) for b in self.an["compases"]]
        self.cuerdas = list(self.an["cuerdas"])
        self.abiertas = c.cuerdas_gp(self.cuerdas)
        self.tab = [tuple(n) for n in self.an["tab"]]
        # the dead notes (B3) as analysed: slot of the analysed tab -> True
        self.muertas_an = {int(k) for k, v in (self.an.get("tecnicas") or {}).items() if (v or {}).get("mute")}
        corr = copy.deepcopy(self.an.get("correcciones") or {})
        self.pendiente = bool(corr.pop("sin_aplicar", False))
        self.corr = {"notas": corr.get("notas") or {}, "mover": corr.get("mover") or {},
                     "mal": list(corr.get("mal") or []), "secciones": corr.get("secciones")}
        self.auto_secciones = [{"compas": int(s["compas"]), "nombre": s["nombre"]}
                               for s in ((self.an.get("estructura") or {}).get("secciones") or [])]
        diag = {}
        try:
            diag = json.loads((self.carpeta / "diagnostico.json").read_text(encoding="utf-8"))
        except Exception:
            pass
        cc = diag.get("compases_dudosos") or {}
        self.mapa = cc.get("mapa") or ""
        self.motivos = {int(x["compas"]) - 1: list(x.get("motivos") or []) for x in cc.get("por_compas") or []
                        if isinstance(x, dict) and "compas" in x}
        self.historial = []
        self.filtro = None                # level view (B11b): the (slot, string, fret) of the level's notes
        self.nivel = None                 # ... and that level's index
        # note durations (B14): the song's mode and its note ends (duraciones.json), as auto_cdlc writes it
        self.dur_modo = self.an.get("duraciones_modo") or "off"
        self.fines = None
        try:
            self.fines = json.loads((self.carpeta / "duraciones.json").read_text(encoding="utf-8")).get("notas")
        except Exception:
            pass
        self._escrito = (None, None)
        self.recalcular()

    # ----- derived
    def recalcular(self):
        """Every note (deleted ones too, to restore them) where it's drawn now: dicts with the original index."""
        notas = self.corr["notas"]
        mover = {int(k): int(v) for k, v in self.corr["mover"].items()}
        self.notas = []
        for i, (s0, s1, p, cu, f) in enumerate(self.tab):
            e = notas.get(str(i)) or {}
            k = mover.get(c.compas_de_slot(self.compases, s0), 0)
            k = max(k, -s0)
            pp, cc, ff = (int(e["p"]), int(e["c"]), int(e["f"])) if "p" in e else (p, cu, f)
            muerta_an = s0 in self.muertas_an
            self.notas.append({"i": i, "s0": s0 + k, "s1": s1 + k, "p": pp, "c": cc, "f": ff,
                               "cambiada": "p" in e, "borrada": bool(e.get("borrar")), "movida": bool(k),
                               "original": (p, cu, f), "muerta": bool(e.get("muerta", muerta_an)),
                               "muerta_cambiada": "muerta" in e, "muerta_an": muerta_an})
        self.notas.sort(key=lambda n: (n["s0"], n["i"]))
        # fewer notes (Q6): the joined notes aren't in the game, so they aren't drawn nor stopped at either
        self.uniones = {}
        if self.an.get("menos_notas"):
            corr = self.para_guardar()
            tab, tec, _ = c.aplicar_correcciones(self.tab, self.compases, corr,
                                                 {int(k): v for k, v in (self.an.get("tecnicas") or {}).items()})
            self.uniones = c.buscar_uniones(tab, tec, c.partidas_de(self.an, self.compases, corr), self.fines_sonoros(tab))
        unidas = {s for v in self.uniones.values() for s in v}
        self.por_compas = {}
        for n in self.notas:
            if n["s0"] in unidas and not n["borrada"]:
                continue
            if self.filtro is not None and (n["borrada"] or (n["s0"], n["c"], n["f"]) not in self.filtro):
                continue
            self.por_compas.setdefault(c.compas_de_slot(self.compases, n["s0"]), []).append(n)
        # cursor stops: each note, or the bar itself when it has none (to mark it or name a section there)
        self.paradas = []
        for b in range(1, len(self.compases)):
            ns = self.por_compas.get(b) or []
            self.paradas += [(b, n["i"]) for n in ns] or [(b, None)]
        self.nota_por_i = {n["i"]: n for n in self.notas}
        self._colas = None

    def secciones(self):
        """{bar: name} of the sections shown: the hand-named ones if any, else the automatic ones (A12)."""
        lista = self.corr["secciones"] if self.corr["secciones"] is not None else self.auto_secciones
        return {int(s["compas"]): s["nombre"] for s in (lista or [])}

    def dudoso(self, b):
        ch = self.mapa[b] if b < len(self.mapa) else ""
        return int(ch) if ch.isdigit() else 0

    def slot_inicio(self, b):
        return (self.compases[b][0] - 4) * 4

    def tiempo(self, slot):
        return c.tiempo_de_slot(self.completo, slot)

    def slot_en(self, t):
        """Grid slot (float) at an instant of the .ogg."""
        beat = float(np.interp(t, self.completo, np.arange(len(self.completo))))
        return (beat - 4) * 4

    # ----- corrections
    def _guardar_estado(self):
        self.historial.append(copy.deepcopy(self.corr))
        del self.historial[:-200]

    def deshacer(self):
        if not self.historial:
            return False
        self.corr = self.historial.pop()
        self.recalcular()
        return True

    def _poner_nota(self, i, p, cu, f):
        orig = self.tab[i]
        e = self.corr["notas"].get(str(i)) or {}
        nuevo = {k: v for k, v in e.items() if k == "muerta"}
        if (p, cu, f) != (orig[2], orig[3], orig[4]):
            nuevo.update({"p": int(p), "c": int(cu), "f": int(f)})
        if nuevo:
            self.corr["notas"][str(i)] = nuevo
        else:
            self.corr["notas"].pop(str(i), None)

    def muerta(self, i):
        """Makes note i a dead note (B3: an x, a hit with no pitch) or a plucked one again."""
        n = self.nota_por_i[i]
        if n["borrada"]:
            return T("la nota está quitada (x para recuperarla)", "the note is removed (x to bring it back)")
        self._guardar_estado()
        e = dict(self.corr["notas"].get(str(i)) or {})
        quiere = not n["muerta"]
        if quiere == n["muerta_an"]:
            e.pop("muerta", None)
        else:
            e["muerta"] = quiere
        if e:
            self.corr["notas"][str(i)] = e
        else:
            self.corr["notas"].pop(str(i), None)
        self.recalcular()
        return None

    def octava(self, i, d):
        n = self.nota_por_i[i]
        if n["borrada"]:
            return T("la nota está quitada (x para recuperarla)", "the note is removed (x to bring it back)")
        r = c.nota_otra_octava(n["p"], n["c"], n["f"], self.cuerdas, d)
        if r is None:
            return T("esa octava no cabe en el mástil", "that octave doesn't fit on the neck")
        self._guardar_estado(); self._poner_nota(i, *r); self.recalcular()
        return None

    def cuerda(self, i, d):
        n = self.nota_por_i[i]
        if n["borrada"]:
            return T("la nota está quitada (x para recuperarla)", "the note is removed (x to bring it back)")
        r = c.nota_otra_cuerda(n["p"], n["c"], self.cuerdas, d)
        if r is None:
            return T("en esa cuerda no se puede tocar esta nota", "this note can't be played on that string")
        self._guardar_estado(); self._poner_nota(i, *r); self.recalcular()
        return None

    def borrar(self, i):
        self._guardar_estado()
        e = self.corr["notas"].get(str(i)) or {}
        if e.get("borrar"):
            self.corr["notas"].pop(str(i))
        else:
            self.corr["notas"][str(i)] = {"borrar": True}
        self.recalcular()

    def mover(self, b, d):
        """Moves bar b's notes (as analysed: the bar they were in) a sixteenth earlier (-1) or later (1)."""
        actual = int(self.corr["mover"].get(str(b), 0)) + d
        if abs(actual) > 8:
            return T("como mucho medio compás", "half a bar at most")
        self._guardar_estado()
        if actual:
            self.corr["mover"][str(b)] = actual
        else:
            self.corr["mover"].pop(str(b), None)
        self.recalcular()
        return None

    def compas_original(self, i):
        return c.compas_de_slot(self.compases, self.tab[i][0])

    def marcar(self, b):
        self._guardar_estado()
        if b in self.corr["mal"]:
            self.corr["mal"].remove(b)
        else:
            self.corr["mal"] = sorted(self.corr["mal"] + [b])

    def poner_seccion(self, b, nombre):
        """nombre None removes the section that starts at bar b. The first change starts from the automatic ones."""
        self._guardar_estado()
        secs = self.secciones()
        if nombre is None:
            secs.pop(b, None)
        else:
            secs[b] = nombre
        self.corr["secciones"] = [{"compas": k, "nombre": v} for k, v in sorted(secs.items())] or None

    def restaurar(self, b, i):
        """Undoes the corrections of note i and bar b (its move and its mark)."""
        self._guardar_estado()
        if i is not None:
            self.corr["notas"].pop(str(i), None)
        if b is not None:
            self.corr["mover"].pop(str(b), None)
            if b in self.corr["mal"]:
                self.corr["mal"].remove(b)
        self.recalcular()

    def para_guardar(self):
        return {k: v for k, v in self.corr.items() if v}

    def guardar(self):
        c.guardar_correcciones(self.carpeta, self.para_guardar())
        self.pendiente = True

    def tab_corregida(self):
        """The tab with the corrections (only the level's notes in the level view), and the slots of its dead notes."""
        tab, tec, _ = c.aplicar_correcciones(self.tab, self.compases, self.para_guardar(),
                                             {s: {"mute": 1} for s in self.muertas_an})
        tab = c.aplicar_uniones(tab, self.uniones)
        if self.filtro is not None:
            tab = [n for n in tab if (int(n[0]), int(n[3]), int(n[4])) in self.filtro]
        return tab, {s for s, v in tec.items() if v.get("mute")}

    def escrito(self):
        """The arrangement worked out as auto_cdlc writes it with the corrections (nothing is written): escribir_xml_rs's
        info (tab, levels, sustains). Kept until the corrections change."""
        corr = self.para_guardar()
        clave = json.dumps(corr, sort_keys=True)
        if self._escrito[0] == clave:
            return self._escrito[1]
        tab, tec, mic = c.aplicar_correcciones(self.tab, self.compases, corr,
                                               {int(k): v for k, v in (self.an.get("tecnicas") or {}).items()},
                                               {int(k): tuple(v) for k, v in (self.an.get("micro") or {}).items()})
        secs = c.secciones_de_correcciones(corr, self.compases)
        estructura = {"secciones": secs} if secs else self.an.get("estructura")
        guardado = (c.DD_MODO, c.DD_INICIAL, c.DD_GRADO, dict(c.TECNICAS), dict(c.MICRO), copy.deepcopy(c.DIAG),
                    c.DURACIONES_MODO, dict(c.DURACIONES))
        try:
            c.DD_MODO = self.an.get("dd_modo") or c.DD_MODO
            c.DD_INICIAL = float(self.an.get("dd_inicial") or 0)
            c.DD_GRADO = self.an.get("dd_grado") or "notes"
            c.TECNICAS.clear(); c.TECNICAS.update(tec)
            c.MICRO.clear(); c.MICRO.update(mic)
            c.DURACIONES_MODO = self.dur_modo if self.fines is not None else "off"
            c.cargar_duraciones(self.fines or [])
            tab = c.aplicar_uniones(tab, self.uniones)
            c.duraciones_unidas(self.uniones)
            info = c.escribir_xml_rs(None, self.completo, self.compases, [tuple(n) for n in tab], self.cuerdas,
                                     self.an["cents"], bool(self.an.get("pua")), self.an["meta"],
                                     self.an["duracion_ogg"], estructura=estructura)
        finally:
            c.DD_MODO, c.DD_INICIAL, c.DD_GRADO = guardado[:3]
            c.TECNICAS.clear(); c.TECNICAS.update(guardado[3])
            c.MICRO.clear(); c.MICRO.update(guardado[4])
            c.DIAG.clear(); c.DIAG.update(guardado[5])
            c.DURACIONES_MODO = guardado[6]
            c.DURACIONES.clear(); c.DURACIONES.update(guardado[7])
        self._escrito = (clave, info)
        return info

    def niveles(self):
        """The difficulty levels as the game will have them with the corrections (B11b): for each level, the (slot,
        string, fret) of its notes."""
        info = self.escrito()
        t = info["tab"]
        return [{(int(t[i][0]), int(t[i][3]), int(t[i][4])) for i in idx} for idx in info["niveles_idx"]]

    def colas(self):
        """Note durations (B14): {(slot, string, fret): slot where its sustain ends} of the notes that have a tail in
        the game: in the complete tab, as each phrase is played at 100 %; in the level view, in that level (the easy
        levels hold some notes longer)."""
        if self._colas is not None:
            return self._colas
        out = {}
        try:
            info = self.escrito()
            t, notas = info["tab"], info["notas"]
            if self.nivel is None:
                pares = [(i, info["sus_completo"][i]) for i in range(len(t))]
            else:
                d = min(self.nivel, len(info["niveles_idx"]) - 1)
                pares = list(zip(info["niveles_idx"][d], info["niveles_sus"][d]))
            for i, sus in pares:
                if sus > 0.004:
                    out[(int(t[i][0]), int(t[i][3]), int(t[i][4]))] = self.slot_en(notas[i][0] + sus)
        except Exception:
            out = {}
        self._colas = out
        return out

    def cola_de(self, n):
        """Slot where note n's tail ends, or None (no tail: a short note, a dead or removed one)."""
        if n["borrada"] or n["muerta"]:
            return None
        return self.colas().get((n["s0"], n["c"], n["f"]))

    def tramos_cola(self, b):
        """{string: set of the cells of bar b covered by a tail} (tails cross bar lines)."""
        if getattr(self, "_tramos", None) is None or self._tramos[0] is not self._colas:
            colas = self.colas()
            por = {}
            for ns in self.por_compas.values():
                for n in ns:
                    e = self.cola_de(n)
                    if e is None:
                        continue
                    for k in range(n["s0"] + 1, int(np.ceil(e - 1e-6))):
                        bb = c.compas_de_slot(self.compases, k)
                        por.setdefault(bb, {}).setdefault(n["c"], set()).add(k - self.slot_inicio(bb))
            self._tramos = (colas, por)
        return self._tramos[1].get(b, {})

    def fines_sonoros(self, tab):
        """Where each note of tab stops sounding in the viewer's audio: its quantized end or, when the song is written
        with durations = on (B14), where its loudness falls (fin_escrito)."""
        if self.dur_modo != "on" or not self.fines:
            return [int(n[1]) for n in tab]
        guardado = c.DURACIONES_MODO, dict(c.DURACIONES)
        try:
            c.DURACIONES_MODO = "on"
            c.cargar_duraciones(self.fines)
            c.duraciones_unidas(self.uniones)
            return [c.fin_escrito(int(n[0]), int(n[1])) for n in tab]
        finally:
            c.DURACIONES_MODO = guardado[0]
            c.DURACIONES.clear(); c.DURACIONES.update(guardado[1])


# ---------------------------------------------------------------- drawing
def dibujar_compas(cancion, b, ancho_slot, cursor=None, slot_sonando=None):
    """Lines of bar b: header (number, section, warnings) then one line per string (highest first), all the
    same width. cursor: original index of the selected note (or -1 for the bar itself)."""
    nb = cancion.compases[b][1]
    n_slots = nb * 4
    s_ini = cancion.slot_inicio(b)
    ancho = n_slots * ancho_slot
    cuerdas = sorted(cancion.abiertas)                     # 1 = highest, drawn at the top
    celdas = {cu: [("─" * ancho_slot, "")] * n_slots for cu in cuerdas}
    # note durations (B14): a note's tail (its sustain in the game) is a thick line
    for cu, ks in cancion.tramos_cola(b).items():
        for k in ks:
            if cu in celdas and 0 <= k < n_slots:
                celdas[cu][k] = ("━" * ancho_slot, "green")
    for n in cancion.por_compas.get(b) or []:
        k = int(n["s0"] - s_ini)
        if not 0 <= k < n_slots or n["c"] not in celdas:
            continue
        # a dead note (B3) is an x, as in Guitar Pro and in the game; a removed note a dim dot
        texto = "·" if n["borrada"] else ("x" if n["muerta"] else str(n["f"]))
        relleno = "━" if cancion.cola_de(n) is not None else "─"
        texto = (texto + relleno * ancho_slot)[:max(ancho_slot, len(texto))]
        estilo = "dim" if n["borrada"] else ("bold cyan" if n["cambiada"] or n["muerta_cambiada"] else "bold")
        if n["movida"] and not n["cambiada"] and not n["borrada"]:
            estilo = "bold magenta"
        if cursor == n["i"]:
            estilo = "reverse bold"
        celdas[n["c"]][k] = (texto, estilo)
    lineas = []
    for cu in cuerdas:
        out, ocupado = "", 0
        for k, (texto, estilo) in enumerate(celdas[cu]):
            if ocupado > 0:                     # a two-digit fret in the narrow view takes the next cell's space
                ocupado -= ancho_slot
                if ocupado >= 0:
                    continue
                texto = texto[-ocupado:] if -ocupado < len(texto) else texto
            fondo = " on #2e7d32" if slot_sonando is not None and k == slot_sonando else ""
            if estilo or fondo:
                out += f"[{(estilo + fondo).strip()}]{texto}[/]"
            else:
                out += texto
            ocupado = len(texto) - ancho_slot
        lineas.append(out + "│")
    # header
    num = f"{b + 1}"
    marcas = []
    sec = cancion.secciones().get(b)
    if sec:
        marcas.append(f"[b yellow]{etiqueta_seccion(sec)}[/]")
    d = cancion.dudoso(b)
    if b in cancion.corr["mal"]:
        marcas.append("[b red]✗ " + T("mal", "wrong") + "[/]")
    elif d:
        marcas.append(f"[{'yellow' if d == 1 else 'red'}]■[/]")
    mv = int(cancion.corr["mover"].get(str(b), 0))
    if mv:
        marcas.append(f"[magenta]{'+' if mv > 0 else ''}{mv}/16[/]")
    estilo_num = "reverse bold" if cursor == -1 else ("bold green" if slot_sonando is not None else "bold")
    cab = f"[{estilo_num}]{num}[/] " + " ".join(marcas)
    largo = len(_sin_markup(cab))
    if largo > ancho + 1:
        cab = f"[{estilo_num}]{num}[/]"
        largo = len(num)
    return [cab + " " * max(0, ancho + 1 - largo)] + lineas


def _sin_markup(t):
    from rich.text import Text
    return Text.from_markup(t).plain


def filas_de_compases(cancion, ancho_total, ancho_slot):
    """Bars per screen line: as many as fit. Returns a list of lists of bar indices (from bar 1, the COUNT out)."""
    filas, fila, usado = [], [], 0
    for b in range(1, len(cancion.compases)):
        w = cancion.compases[b][1] * 4 * ancho_slot + 1
        if fila and usado + w > ancho_total:
            filas.append(fila); fila, usado = [], 0
        fila.append(b); usado += w
    if fila:
        filas.append(fila)
    return filas


def dibujar_fila(cancion, bares, ancho_slot, cursor_b=None, cursor_i=None, sonando=None):
    """Markup of one line of bars: header, strings, blank line. sonando: (bar, slot in it) playing now."""
    etiquetas = [""] + [c._nombre_nota(cancion.abiertas[cu])[:-1].ljust(2) + "│" for cu in sorted(cancion.abiertas)]
    bloques = []
    for b in bares:
        cur = None
        if b == cursor_b:
            cur = -1 if cursor_i is None else cursor_i
        slot = sonando[1] if sonando and sonando[0] == b else None
        bloques.append(dibujar_compas(cancion, b, ancho_slot, cur, slot))
    lineas = []
    for k in range(len(etiquetas)):
        pre = "   " if k == 0 else f"[dim]{etiquetas[k]}[/]"
        lineas.append(pre + "".join(bl[k] for bl in bloques))
    return "\n".join(lineas) + "\n"


# ---------------------------------------------------------------- audio
def sintetizar(cancion, t0, t1, sr=SR):
    """The corrected tab as a plain synth bass (like the _AB.mp3) between t0 and t1 (times of the .ogg)."""
    y = np.zeros(max(1, int((t1 - t0) * sr)), dtype=np.float32)
    tab, muertas = cancion.tab_corregida()
    rng = np.random.default_rng(0)
    fines = cancion.fines_sonoros(tab)
    for (s0, _, p, _, _), s1 in zip(tab, fines):
        a, e = cancion.tiempo(s0), cancion.tiempo(s1)
        if e <= t0 or a >= t1:
            continue
        i0 = int((a - t0) * sr)
        if s0 in muertas:                 # a dead note: a short low thud with no pitch
            n = int(0.06 * sr)
            t = np.arange(n) / sr
            golpe = np.convolve(rng.normal(0, 1, n), np.ones(40) / 40, mode="same") * 6 * np.exp(-t * 60)
            golpe += 0.5 * np.sin(2 * np.pi * 70 * t) * np.exp(-t * 50)
            a0, a1 = max(0, i0), min(len(y), i0 + n)
            if a1 > a0:
                y[a0:a1] += golpe[a0 - i0:a1 - i0].astype(np.float32)
            continue
        n = int(max(0.06, e - a) * sr)
        t = np.arange(n) / sr
        fr = 440.0 * 2 ** ((p - 69) / 12)
        w = 2 * np.pi * fr * t
        nota = (np.sin(w) + 0.35 * np.sin(2 * w) + 0.15 * np.sin(3 * w)) * np.exp(-t * 1.5)
        nota *= np.minimum(1, t / 0.005) * np.minimum(1, (n - np.arange(n)) / (0.02 * sr))
        a0, a1 = max(0, i0), min(len(y), i0 + n)
        if a1 > a0:
            y[a0:a1] += nota[a0 - i0:a1 - i0].astype(np.float32)
    m = float(np.abs(y).max())
    return y / m * 0.8 if m > 0 else y


def pista(cancion, audio, t0, modo, sr=SR, max_s=None):
    """Stereo int16 from t0 to the end (or max_s seconds): the song (.ogg) and the tab's bass by mode."""
    t1 = len(audio) / sr if max_s is None else min(len(audio) / sr, t0 + max_s)
    seg = audio[int(t0 * sr):int(t1 * sr)]
    seg = seg / (float(np.abs(seg).max()) + 1e-9) * 0.9
    if modo == "cancion":
        izq = der = seg
    else:
        bajo = sintetizar(cancion, t0, t1, sr)[:len(seg)]
        bajo = np.pad(bajo, (0, len(seg) - len(bajo)))
        if modo == "ab":
            izq, der = seg, bajo
        else:
            izq = der = 0.65 * seg + 0.5 * bajo
    st = np.stack([izq, der], axis=1)
    return (np.clip(st, -1, 1) * 32000).astype(np.int16)


class Reproductor:
    """Plays a WAV in the background with what the system has: winsound on Windows, afplay on macOS, paplay /
    pw-play / aplay / ffplay on Linux. No new dependencies."""

    def __init__(self):
        self.proc = None
        self.winsound = False

    @staticmethod
    def disponible():
        if os.name == "nt":
            return True
        if sys.platform == "darwin":
            return bool(shutil.which("afplay"))
        return any(shutil.which(x) for x in ("paplay", "pw-play", "aplay", "ffplay"))

    def tocar(self, wav):
        self.parar()
        if os.name == "nt":
            import winsound
            winsound.PlaySound(str(wav), winsound.SND_FILENAME | winsound.SND_ASYNC)
            self.winsound = True
            return
        if sys.platform == "darwin":
            orden = ["afplay", str(wav)]
        else:
            prog = next(x for x in ("paplay", "pw-play", "aplay", "ffplay") if shutil.which(x))
            orden = {"aplay": ["aplay", "-q", str(wav)],
                     "ffplay": ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(wav)]}.get(
                prog, [prog, str(wav)])
        self.proc = subprocess.Popen(orden, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def parar(self):
        if self.winsound:
            import winsound
            winsound.PlaySound(None, 0)
            self.winsound = False
        if self.proc is not None:
            try:
                self.proc.terminate()
            except Exception:
                pass
            self.proc = None


# ---------------------------------------------------------------- dialogs
class ElegirSeccion(ModalScreen):
    BINDINGS = [Binding("escape", "cancelar", T("Cancelar", "Cancel"))]

    def __init__(self, compas, actual):
        super().__init__()
        self.compas, self.actual = compas, actual

    def compose(self) -> ComposeResult:
        opciones = [etiqueta_seccion(n) for n in c.SECCIONES_A_MANO]
        opciones.append(T("(quitar la sección de este compás)", "(remove the section at this bar)"))
        with Vertical(id="dialogo"):
            yield Label(T(f"Sección que empieza en el compás {self.compas + 1}",
                          f"Section starting at bar {self.compas + 1}")
                        + (f" ({T('ahora', 'now')}: {etiqueta_seccion(self.actual)})" if self.actual else ""))
            yield OptionList(*opciones, id="secciones")

    def on_option_list_option_selected(self, ev):
        k = ev.option_index
        self.dismiss(("nombre", c.SECCIONES_A_MANO[k]) if k < len(c.SECCIONES_A_MANO) else ("quitar", None))

    def action_cancelar(self):
        self.dismiss(None)


class IrATiempo(ModalScreen):
    """Asks for a time of the song as the game shows it (2:14) and gives it in seconds (roadmap Q3)."""
    BINDINGS = [Binding("escape", "cancelar", T("Cancelar", "Cancel"))]

    def __init__(self, duracion):
        super().__init__()
        self.duracion = duracion

    def compose(self) -> ComposeResult:
        with Vertical(id="dialogo"):
            yield Label(T("[b]Ir a un tiempo[/b]  (minutos:segundos, como en el juego)",
                          "[b]Go to a time[/b]  (minutes:seconds, as in the game)"))
            yield Input(placeholder="2:14", id="tiempo")
            yield Label(T(f"La canción dura {min_seg(self.duracion)}. Intro: ir al compás más cercano · Esc: volver",
                          f"The song lasts {min_seg(self.duracion)}. Enter: go to the nearest bar · Esc: back"))

    def on_mount(self):
        self.query_one("#tiempo", Input).focus()

    @on(Input.Submitted, "#tiempo")
    def _ir(self, ev):
        t = c.leer_tiempo(ev.value)
        if t is None:
            self.notify(T("Escribe el tiempo así: 2:14", "Type the time like this: 2:14"), severity="warning")
            return
        if t > self.duracion:
            self.notify(T(f"La canción dura {min_seg(self.duracion)}", f"The song lasts {min_seg(self.duracion)}"),
                        severity="warning")
            return
        self.dismiss(t)

    def action_cancelar(self):
        self.dismiss(None)


class Aplicar(ModalScreen):
    """Confirms writing the corrections into the song's files, and asks whether to send them."""
    BINDINGS = [Binding("escape", "cancelar", T("Cancelar", "Cancel"))]

    def __init__(self, resumen, puede_enviar, enviar_por_defecto):
        super().__init__()
        self.resumen, self.puede_enviar, self.por_defecto = resumen, puede_enviar, enviar_por_defecto

    def compose(self) -> ComposeResult:
        with Vertical(id="dialogo"):
            yield Label(T("[b]Aplicar las correcciones[/b]", "[b]Apply the corrections[/b]"))
            yield Label(T("Correcciones: ", "Corrections: ") + self.resumen)
            yield Label(T("Se reescriben el arreglo, el .gp5 y el .psarc (unos segundos; no se vuelve a analizar el audio).",
                          "The arrangement, the .gp5 and the .psarc are rewritten (seconds; the audio isn't analysed again)."))
            if self.puede_enviar:
                with Horizontal(classes="fila-switch"):
                    yield Switch(value=self.por_defecto, id="enviar")
                    yield Label(T("Enviar las correcciones y los compases marcados (anónimo, sin audio): "
                                  "ayudan a mejorar la detección",
                                  "Send the corrections and the marked bars (anonymous, no audio): they help "
                                  "improve the detection"))
            with Horizontal(id="botones"):
                yield Button(T("Aplicar y crear .psarc", "Apply and build .psarc"), variant="primary", id="aplicar")
                yield Button(T("Cancelar", "Cancel"), id="cancelar")

    @on(Button.Pressed, "#aplicar")
    def _aplicar(self):
        enviar = self.puede_enviar and self.query_one("#enviar", Switch).value
        self.dismiss({"enviar": enviar})

    @on(Button.Pressed, "#cancelar")
    def _cancelar(self):
        self.dismiss(None)

    def action_cancelar(self):
        self.dismiss(None)


# ---------------------------------------------------------------- the viewer
class Visor(Screen):
    CSS = """
    Visor #v-cabecera { height: auto; padding: 0 1; background: $boost; }
    Visor #v-tab { height: 1fr; padding: 0 1; }
    Visor #v-estado { height: auto; padding: 0 1; border-top: solid $primary; }
    Visor .v-fila { height: auto; }
    ElegirSeccion, Aplicar, IrATiempo { align: center middle; }
    ElegirSeccion #dialogo { width: 60; }
    IrATiempo #dialogo { width: 76; }
    #secciones { height: auto; max-height: 14; margin-top: 1; }
    Aplicar #dialogo { width: 80; }
    """
    BINDINGS = [
        Binding("escape", "salir", T("Volver", "Back")),
        Binding("space", "tocar", T("Oír", "Play")),
        Binding("left", "nota(-1)", T("Nota ←", "Note ←"), show=False, priority=True),
        Binding("right", "nota(1)", T("Nota →", "Note →"), show=False, priority=True),
        Binding("up", "fila(-1)", "↑", show=False, priority=True),
        Binding("down", "fila(1)", "↓", show=False, priority=True),
        Binding("home", "extremo(0)", show=False, priority=True),
        Binding("end", "extremo(1)", show=False, priority=True),
        Binding("n", "dudoso(1)", T("Dudoso", "Doubtful")),
        Binding("p", "dudoso(-1)", T("Anterior dudoso", "Previous doubtful"), show=False),
        Binding("t", "tiempo", T("Ir a 2:14", "Go to 2:14")),
        Binding("plus", "octava(1)", T("Octava", "Octave")),
        Binding("minus", "octava(-1)", show=False),
        Binding("shift+up", "cuerda(-1)", T("⇧↑↓ Cuerda", "⇧↑↓ String"), show=False),
        Binding("shift+down", "cuerda(1)", show=False),
        Binding("k", "cuerda(-1)", show=False),
        Binding("j", "cuerda(1)", show=False),
        Binding("shift+left", "mover(-1)", T("⇧←→ Mover compás", "⇧←→ Move bar"), show=False),
        Binding("shift+right", "mover(1)", show=False),
        Binding("less_than_sign", "mover(-1)", show=False),
        Binding("greater_than_sign", "mover(1)", show=False),
        Binding("x", "borrar", T("Quitar", "Remove")),
        Binding("d", "muerta", T("Muerta", "Dead")),
        Binding("delete", "borrar", show=False),
        Binding("m", "marcar", T("Marcar mal", "Mark wrong")),
        Binding("s", "seccion", T("Sección", "Section")),
        Binding("r", "restaurar", T("Restaurar", "Restore"), show=False),
        Binding("z", "deshacer", T("Deshacer", "Undo")),
        Binding("ctrl+z", "deshacer", show=False),
        Binding("a", "modo_audio", T("Audio", "Audio"), show=False),
        Binding("w", "ancho", T("Ancho", "Width"), show=False),
        Binding("g", "aplicar", T("Aplicar", "Apply")),
        Binding("l", "nivel", T("Nivel", "Level")),
    ]
    # corrections are off while one difficulty level is shown (B11b): that view is only for looking and listening
    CORRECCIONES = {"cuerda", "borrar", "muerta", "mover", "marcar", "seccion", "restaurar", "deshacer", "aplicar"}

    def __init__(self, fila):
        super().__init__()
        self.fila = fila
        self.cancion = Cancion(fila["carpeta"])
        self.ancho_slot = 3
        b0 = next((b for b in range(1, len(self.cancion.compases)) if self.cancion.por_compas.get(b)), 1)
        self.pos = next(k for k, (b, _) in enumerate(self.cancion.paradas) if b == b0)
        self.filas = []
        self.widgets = []
        self.fila_de = {}
        self.modo_audio = "mezcla"
        self.audio = None                 # the .ogg as mono float32, loaded on first play
        self.reproductor = Reproductor()
        self.sonando = None               # (start time.monotonic, start time in the .ogg)
        self.slot_sonando = None
        self.reloj = None
        self.wav = Path(tempfile.gettempdir()) / f"auto-cdlc-visor-{os.getpid()}.wav"
        self.trabajando = False
        self.nivel = None                 # level view (B11b): the level shown, or None for the whole tab
        self.niveles = None

    def check_action(self, action, parameters):
        if self.nivel is not None and action in self.CORRECCIONES:
            return None                   # shown greyed out in the footer
        return True

    def compose(self) -> ComposeResult:
        yield Static(id="v-cabecera")
        yield VerticalScroll(id="v-tab", can_focus=False)
        yield Static(id="v-estado")
        yield Footer()

    def on_mount(self):
        self.construir()
        self.actualizar_textos()

    def on_resize(self, ev):
        self.construir()

    # ----- layout
    def construir(self):
        cont = self.query_one("#v-tab", VerticalScroll)
        ancho = max(40, (cont.size.width or self.app.size.width) - 8)
        filas = filas_de_compases(self.cancion, ancho, self.ancho_slot)
        if filas == self.filas and self.widgets:
            return
        self.filas = filas
        self.fila_de = {b: k for k, fila in enumerate(filas) for b in fila}
        cont.remove_children()
        self.widgets = [Static(classes="v-fila") for _ in filas]
        cont.mount(*self.widgets)
        self.call_after_refresh(self.pintar_todo)

    def pintar_todo(self):
        for k in range(len(self.filas)):
            self.pintar_fila(k)
        self.seguir_cursor()

    def pintar_fila(self, k):
        if k is None or not 0 <= k < len(self.filas):
            return
        b, i = self.cancion.paradas[self.pos]
        if k >= len(self.widgets):
            return
        self.widgets[k].update(dibujar_fila(self.cancion, self.filas[k], self.ancho_slot, b, i, self.slot_sonando))

    def seguir_cursor(self):
        b, _ = self.cancion.paradas[self.pos]
        k = self.fila_de.get(b)
        if k is None:
            return
        try:
            self.query_one("#v-tab", VerticalScroll).scroll_to_widget(self.widgets[k], animate=False)
        except Exception:
            pass

    def actualizar_textos(self):
        can = self.cancion
        b, i = can.paradas[self.pos]
        a = self.fila.get("afin")              # D8: tuning read from the song's folder (with the cents)
        afin = ((c.afin_txt(a["nombre"]) if a["nombre"] else a["base"]) + (f" {a['cents']:+d}¢" if a["cents"] else "")
                if a else "?")
        cab = f"[b]{self.fila['nombre']}[/b] · {afin} · " + T(f"compás {b + 1} de {len(can.compases)}",
                                                                f"bar {b + 1} of {len(can.compases)}")
        cab += f" · {min_seg(float(can.completo[can.compases[b][0]]))}"
        if self.nivel is not None:
            n = len(self.niveles)
            cab += "   [b reverse] " + T(f"NIVEL {self.nivel + 1} DE {n}", f"LEVEL {self.nivel + 1} OF {n}") + " [/]" \
                + T(f" {len(self.niveles[self.nivel])} notas · solo ver", f" {len(self.niveles[self.nivel])} notes · view only")
        if can.an.get("bajo_notas") == "muscriptor":      # roadmap J5c
            cab += "   " + T("notas de MuScriptor", "MuScriptor's notes")
        corr = can.para_guardar()
        cab += "   " + T("Correcciones: ", "Corrections: ") + c.texto_correcciones(corr)
        if can.pendiente:
            cab += T("  [yellow](sin aplicar: g)[/]", "  [yellow](not applied yet: g)[/]")
        self.query_one("#v-cabecera", Static).update(cab)
        linea = ""
        if i is not None:
            n = can.nota_por_i[i]
            nota = c._nombre_nota(n["p"])
            linea = T(f"Nota {nota}, cuerda {n['c']}, traste {n['f']}", f"Note {nota}, string {n['c']}, fret {n['f']}")
            if n["muerta"]:
                linea = T("Nota muerta (x)", "Dead note (x)") + T(f", cuerda {n['c']}, traste {n['f']}",
                                                                 f", string {n['c']}, fret {n['f']}")
                if n["muerta_cambiada"]:
                    linea += T(" [cyan](puesta a mano)[/]", " [cyan](set by hand)[/]")
            elif n["muerta_cambiada"]:
                linea += T(" [cyan](era nota muerta)[/]", " [cyan](was a dead note)[/]")
            if n["borrada"]:
                linea += T(" [red](quitada)[/]", " [red](removed)[/]")
            elif not n["muerta"]:
                e = can.cola_de(n)
                if e is None:
                    linea += T(" · corta (sin cola)", " · short (no tail)")
                else:
                    tiempos = (e - n["s0"]) / 4
                    linea += T(f" · cola de {tiempos:.2g} tiempos".replace(".", ","), f" · tail of {tiempos:.2g} beats")
            if n["cambiada"]:
                p, cu, f = n["original"]
                linea += T(f"  [cyan](antes {c._nombre_nota(p)}, cuerda {cu}, traste {f})[/]",
                           f"  [cyan](was {c._nombre_nota(p)}, string {cu}, fret {f})[/]")
        else:
            linea = T("Compás sin notas", "Bar without notes")
        motivos = self._motivos(b)
        if motivos:
            linea += "   [yellow]" + T("Revisar: ", "Check: ") + ", ".join(motivos) + "[/]"
        if self.nivel is not None:
            linea += "\n[dim]" + T(
                "Nivel de dificultad como en el juego (con las correcciones): +/- otro nivel · Espacio oír ese nivel · "
                "←→ notas · ↑↓ filas · l volver a la tablatura completa para corregir · a audio: ",
                "Difficulty level as in the game (with the corrections): +/- another level · Space play that level · "
                "←→ notes · ↑↓ rows · l back to the complete tab to correct it · a audio: ") + T(
                *NOMBRE_AUDIO[self.modo_audio]) + "[/]"
            self.query_one("#v-estado", Static).update(linea)
            return
        linea += "\n[dim]" + T(
            "←→ notas · ↑↓ filas · n/p compás dudoso · t ir a un tiempo · +/- octava · ⇧↑↓ (o k/j) cuerda · ⇧←→ (o </>) mover el "
            "compás 1/16 · x quitar · d nota muerta · m marcar mal · s sección · r restaurar · z deshacer · w ancho · "
            "l nivel · [green]━[/][dim] cola de la nota en el juego · a audio: ",
            "←→ notes · ↑↓ rows · n/p doubtful bar · t go to a time · +/- octave · ⇧↑↓ (or k/j) string · ⇧←→ (or </>) move the "
            "bar 1/16 · x remove · d dead note · m mark wrong · s section · r restore · z undo · w width · l level · "
            "[green]━[/][dim] the note's tail in the game · a audio: ") + T(
            *NOMBRE_AUDIO[self.modo_audio]) + "[/]"
        self.query_one("#v-estado", Static).update(linea)

    def _motivos(self, b):
        return [c.motivo_compas_txt(m) for m in self.cancion.motivos.get(b, [])]

    # ----- cursor
    def mover_cursor(self, pos, seguir=True):
        pos = max(0, min(len(self.cancion.paradas) - 1, pos))
        antes = self.fila_de.get(self.cancion.paradas[self.pos][0])
        self.pos = pos
        ahora = self.fila_de.get(self.cancion.paradas[self.pos][0])
        self.pintar_fila(antes)
        if ahora != antes:
            self.pintar_fila(ahora)
        if seguir:
            self.seguir_cursor()
        self.actualizar_textos()

    def ir_a_compas(self, b):
        b = max(1, min(len(self.cancion.compases) - 1, b))
        pos = next((k for k, (bb, _) in enumerate(self.cancion.paradas) if bb == b), self.pos)
        self.mover_cursor(pos)

    def action_nota(self, d):
        self.mover_cursor(self.pos + d)

    def action_fila(self, d):
        b, _ = self.cancion.paradas[self.pos]
        k = self.fila_de.get(b, 0) + d
        if 0 <= k < len(self.filas):
            fila = self.filas[k]
            col = self.filas[self.fila_de[b]].index(b)
            self.ir_a_compas(fila[min(col, len(fila) - 1)])

    def action_extremo(self, fin):
        self.mover_cursor(len(self.cancion.paradas) - 1 if fin else 0)

    def action_dudoso(self, d):
        can = self.cancion
        b, _ = can.paradas[self.pos]
        rango = range(b + 1, len(can.compases)) if d > 0 else range(b - 1, 0, -1)
        for x in rango:
            if can.dudoso(x) or x in can.corr["mal"]:
                self.ir_a_compas(x)
                return
        self.notify(T("No hay más compases dudosos en esa dirección", "No more doubtful bars that way"))

    def action_tiempo(self):
        """To the bar nearest to a typed time: the game's, which counts the silence in front (Q3)."""
        def ir(t):
            if t is not None:
                self.ir_a_compas(c.compas_mas_cercano(self.cancion.compases, self.cancion.completo, t))
        self.app.push_screen(IrATiempo(float(self.cancion.completo[-1])), ir)

    # ----- corrections
    def _hecho(self, error=None, filas=None):
        if error:
            self.notify(error, severity="warning")
            return
        try:
            self.cancion.guardar()
        except Exception as ex:
            self.notify(T(f"No se pudieron guardar las correcciones: {ex}", f"Couldn't save the corrections: {ex}"),
                        severity="error")
        b, i = self.cancion.paradas[self.pos] if self.pos < len(self.cancion.paradas) else (None, None)
        self._recolocar(b, i)
        for k in sorted(set(filas or [])):
            self.pintar_fila(k)
        self.pintar_fila(self.fila_de.get(self.cancion.paradas[self.pos][0]))
        self.actualizar_textos()

    def _recolocar(self, b, i):
        """After a change the stops may move (a moved bar): keep the cursor on the same note or bar."""
        paradas = self.cancion.paradas
        if i is not None:
            k = next((k for k, (_, ii) in enumerate(paradas) if ii == i), None)
        else:
            k = next((k for k, (bb, ii) in enumerate(paradas) if bb == b), None)
        self.pos = k if k is not None else min(self.pos, len(paradas) - 1)

    def _filas_alrededor(self, b):
        k = self.fila_de.get(b, 0)
        return [k - 1, k, k + 1]

    def _nota_actual(self):
        b, i = self.cancion.paradas[self.pos]
        if i is None:
            self.notify(T("Pon el cursor sobre una nota", "Put the cursor on a note"), severity="warning")
        return b, i

    def action_octava(self, d):
        if self.nivel is not None:                    # in the level view +/- change the level
            self.ver_nivel(max(0, min(len(self.niveles) - 1, self.nivel + d)))
            return
        b, i = self._nota_actual()
        if i is not None:
            self._hecho(self.cancion.octava(i, d), self._filas_alrededor(b))

    def action_cuerda(self, d):
        b, i = self._nota_actual()
        if i is not None:
            self._hecho(self.cancion.cuerda(i, d), self._filas_alrededor(b))

    def action_borrar(self):
        b, i = self._nota_actual()
        if i is not None:
            self.cancion.borrar(i)
            self._hecho(None, self._filas_alrededor(b))

    def action_muerta(self):
        b, i = self._nota_actual()
        if i is not None:
            self._hecho(self.cancion.muerta(i), self._filas_alrededor(b))

    def action_mover(self, d):
        b, i = self.cancion.paradas[self.pos]
        orig = self.cancion.compas_original(i) if i is not None else b
        self._hecho(self.cancion.mover(orig, d), self._filas_alrededor(b))

    def action_marcar(self):
        b, _ = self.cancion.paradas[self.pos]
        self.cancion.marcar(b)
        self._hecho(None, [self.fila_de.get(b)])
        if b in self.cancion.corr["mal"]:
            self.notify(T(f"Compás {b + 1} marcado como mal", f"Bar {b + 1} marked as wrong"))

    def action_seccion(self):
        b, _ = self.cancion.paradas[self.pos]

        def hecho(r):
            if r is None:
                return
            self.cancion.poner_seccion(b, r[1])
            self._hecho(None, list(range(len(self.filas))))
        self.app.push_screen(ElegirSeccion(b, self.cancion.secciones().get(b)), hecho)

    def action_restaurar(self):
        b, i = self.cancion.paradas[self.pos]
        orig = self.cancion.compas_original(i) if i is not None else b
        self.cancion.restaurar(orig, i)
        self._hecho(None, self._filas_alrededor(b) + [self.fila_de.get(orig)])

    def action_deshacer(self):
        if self.cancion.deshacer():
            self._hecho(None, list(range(len(self.filas))))
        else:
            self.notify(T("No hay nada que deshacer", "Nothing to undo"))

    def action_ancho(self):
        self.ancho_slot = 2 if self.ancho_slot == 3 else 3
        self.filas = []
        self.construir()

    # ----- difficulty levels (B11b)
    def action_nivel(self):
        if self.nivel is not None:
            self.ver_nivel(None)
            return
        try:
            self.niveles = self.cancion.niveles()
        except Exception as ex:
            self.notify(T(f"No se pudieron calcular los niveles: {ex}", f"Couldn't work out the levels: {ex}"),
                        severity="error")
            return
        if len(self.niveles) < 2:
            self.notify(T("Esta canción no tiene niveles de dificultad propios (difficulty = own en Ajustes)",
                          "This song has no own difficulty levels (difficulty = own in Settings)"), severity="warning")
            return
        self.ver_nivel(0)

    def ver_nivel(self, nivel):
        """Shows difficulty level nivel (None: the complete tab, with corrections again)."""
        sonaba = bool(self.sonando)
        if sonaba:
            self.parar()
        b, i = self.cancion.paradas[self.pos]
        self.nivel = nivel
        self.cancion.filtro = None if nivel is None else self.niveles[nivel]
        self.cancion.nivel = nivel
        self.cancion.recalcular()
        self._recolocar(b, i)
        if self.cancion.paradas[self.pos][0] != b:
            self.pos = next((k for k, (bb, _) in enumerate(self.cancion.paradas) if bb == b), self.pos)
        self.pintar_todo()
        self.actualizar_textos()
        self.refresh_bindings()
        if sonaba:
            self.action_tocar()

    # ----- audio
    def action_modo_audio(self):
        self.modo_audio = MODOS_AUDIO[(MODOS_AUDIO.index(self.modo_audio) + 1) % len(MODOS_AUDIO)]
        self.actualizar_textos()
        if self.sonando:
            self.action_tocar()           # stop, then play again with the new mix
            self.action_tocar()

    def action_tocar(self):
        if self.sonando:
            self.parar()
            return
        if not Reproductor.disponible():
            self.notify(T("No encuentro con qué reproducir audio en este sistema", "No audio player found on this system"),
                        severity="warning")
            return
        b, _ = self.cancion.paradas[self.pos]
        t0 = max(0.0, float(self.cancion.completo[self.cancion.compases[b][0]]) - 0.05)
        self.notify(T("Preparando el audio…", "Preparing the audio…"), timeout=2)
        self.preparar_audio(t0)

    @work(thread=True, exclusive=True, group="audio")
    def preparar_audio(self, t0):
        try:
            if self.audio is None:
                import soundfile as sf
                ogg = self.cancion.carpeta / f"{self.cancion.nombre}.ogg"
                y, sr = sf.read(str(ogg), dtype="float32", always_2d=True)
                y = y.mean(axis=1)
                if sr != SR:
                    import librosa
                    y = librosa.resample(y, orig_sr=sr, target_sr=SR)
                self.audio = y
            import soundfile as sf
            sf.write(str(self.wav), pista(self.cancion, self.audio, t0, self.modo_audio), SR, subtype="PCM_16")
            self.app.call_from_thread(self._empezar, t0)
        except Exception as ex:
            self.app.call_from_thread(self.notify, T(f"No se pudo preparar el audio: {ex}",
                                                     f"Couldn't prepare the audio: {ex}"), severity="error")

    def _empezar(self, t0):
        self.empezado = time.monotonic()
        try:
            self.reproductor.tocar(self.wav)
        except Exception as ex:
            self.notify(T(f"No se pudo reproducir: {ex}", f"Couldn't play: {ex}"), severity="error")
            return
        self.sonando = (time.monotonic() + LATENCIA, t0)
        self.reloj = self.set_interval(0.05, self._avanzar)

    def _avanzar(self):
        if not self.sonando:
            return
        inicio, t0 = self.sonando
        t = t0 + max(0.0, time.monotonic() - inicio)
        can = self.cancion
        if t >= float(can.completo[-1]) or (self.reproductor.proc is not None and self.reproductor.proc.poll() is not None):
            self.parar()
            return
        slot = can.slot_en(t)
        b = c.compas_de_slot(can.compases, slot)
        if b < 1:
            return
        k = int(slot - can.slot_inicio(b))
        nuevo = (b, k)
        if nuevo == self.slot_sonando:
            return
        antes = self.fila_de.get(self.slot_sonando[0]) if self.slot_sonando else None
        self.slot_sonando = nuevo
        # the cursor follows the note that is sounding
        pos = self.pos
        for j, (bb, ii) in enumerate(can.paradas):
            if bb > b:
                break
            if bb == b and (ii is None or can.nota_por_i[ii]["s0"] <= slot + 0.25) or bb < b:
                pos = j
        if pos != self.pos:
            self.mover_cursor(pos)
        for f in {antes, self.fila_de.get(b)}:
            self.pintar_fila(f)

    def parar(self):
        self.reproductor.parar()
        self.sonando = None
        if self.reloj is not None:
            self.reloj.stop()
            self.reloj = None
        fila = self.fila_de.get(self.slot_sonando[0]) if self.slot_sonando else None
        self.slot_sonando = None
        self.pintar_fila(fila)

    def on_unmount(self):
        self.parar()
        try:
            self.wav.unlink(missing_ok=True)       # also when the app is closed with the viewer open
        except Exception:
            pass

    # ----- apply / leave
    def action_aplicar(self):
        if self.trabajando or self.app._ocupada():
            return
        conf = c.leer_configuracion()
        envio = c._traducir("send_results", conf.get("send_results", "ask"))[1].lower()
        offline = conf.get("online", "yes").strip().lower() in ("no", "false", "0", "off")
        puede = envio != "no" and not offline and any(c.resumen_correcciones(self.cancion.para_guardar()))
        por_defecto = envio in ("yes", "si", "sí")

        def hecho(r):
            if r is not None:
                self.parar()
                self.app.retocando = True
                self.aplicar(r["enviar"])
        self.app.push_screen(Aplicar(c.texto_correcciones(self.cancion.para_guardar()), puede, por_defecto), hecho)

    @work(thread=True, exclusive=True, group="aplicar")
    def aplicar(self, enviar):
        self.trabajando = True
        nota = lambda t, **k: self.app.call_from_thread(self.notify, t, **k)
        try:
            self.cancion.guardar()
            rutas, error, cambios = c.regenerar(self.cancion.carpeta, compilar=c.COMPILAR)
            if error and (c.COMPILAR or not cambios):
                nota(f"ERROR: {error}", severity="error", timeout=10)
            else:
                self.cancion.pendiente = False
                nota(T("Hecho: ", "Done: ") + "; ".join(cambios)
                     + (f"\n-> {', '.join(Path(r).name for r in rutas)}" if rutas else ""), timeout=8)
            if enviar:
                ok = c.enviar_correcciones(self.cancion.carpeta)
                nota(T("Correcciones enviadas, gracias" if ok else "No se pudieron enviar las correcciones",
                       "Corrections sent, thank you" if ok else "Couldn't send the corrections"))
        except Exception as ex:
            nota(f"ERROR: {ex}", severity="error", timeout=10)
        finally:
            self.trabajando = self.app.retocando = False
            self.app.call_from_thread(self.actualizar_textos)

    def action_salir(self):
        if self.nivel is not None:                    # Esc first leaves the level view
            self.ver_nivel(None)
            return
        self.parar()
        try:
            self.wav.unlink(missing_ok=True)
        except Exception:
            pass
        if self.cancion.pendiente and any(c.resumen_correcciones(self.cancion.para_guardar())):
            self.app.notify(T("Correcciones guardadas, sin aplicar: ábrelo otra vez (v) y pulsa g, o usa Retocar.",
                              "Corrections saved, not applied: open it again (v) and press g, or use Retouch."),
                            timeout=6)
        self.dismiss(self.cancion.pendiente)
