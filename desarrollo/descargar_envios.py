"""Descarga los envíos nuevos del servidor de auto-cdlc a la carpeta 'envios' (uno por archivo .json.gz).

Uso:  python descargar_envios.py
      Pide el token sin mostrarlo (mejor que escribirlo en la línea de comandos, donde caracteres como
      & o % lo rompen). También valen --url / --token o las variables de entorno AUTO_CDLC_ENVIOS_URL y
      AUTO_CDLC_ENVIOS_TOKEN.
Con --borrar, borra del servidor cada envío ya descargado (para no pasar del espacio gratuito de R2).

Al terminar escribe un resumen de lo descargado ahora (fase C2 del roadmap): envíos por tipo, versión e instalación,
fallos, fiabilidad, separador, versiones que no son publicaciones nuestras y las valoraciones (media por arreglo, por
versión y por instalación, y los comentarios). Se guarda también en envios/resumen_<fecha>.txt.
      python descargar_envios.py --resumen           solo el resumen de todo lo que hay en la carpeta, sin descargar
      python descargar_envios.py --resumen --desde 2026-12-05     solo lo enviado desde ese día
Solo usa la biblioteca estándar de Python.
"""
import argparse, collections, getpass, gzip, json, os, re, statistics, time, urllib.error, urllib.request, urllib.parse
from pathlib import Path

REPO_API = "https://api.github.com/repos/fesaje/auto-cdlc/releases?per_page=100"


def pedir(url, token, metodo="GET"):
    r = urllib.request.Request(url, method=metodo, headers={"Authorization": f"Bearer {token}",
                                                             "User-Agent": "auto-cdlc-descargas"})
    with urllib.request.urlopen(r, timeout=60) as x:
        return x.read()


# ---------------------------------------------------------------- resumen (fase C2)
def versiones_publicadas():
    """Las versiones publicadas en GitHub (sin la v); None si no se puede preguntar."""
    try:
        r = urllib.request.Request(REPO_API, headers={"User-Agent": "auto-cdlc-descargas",
                                                      "Accept": "application/vnd.github+json"})
        with urllib.request.urlopen(r, timeout=20) as x:
            return {str(e.get("tag_name", "")).lstrip("vV") for e in json.loads(x.read())}
    except Exception:
        return None


def leer_envio(ruta):
    try:
        return json.loads(gzip.decompress(Path(ruta).read_bytes()).decode("utf-8"))
    except Exception:
        return None


def _diag(c):
    try:
        d = c.get("diagnostico")
        return json.loads(d) if isinstance(d, str) else (d or {})
    except Exception:
        return {}


def tipo_de(d):
    if d.get("tipo") == "sistema":
        return f"sistema {d.get('etapa', '?')} {d.get('estado', '?')}"
    if d.get("tipo") in ("correcciones", "valoracion"):
        return d["tipo"]
    return f"canción {(d.get('cancion') or {}).get('estado', '?')}"


def separador_de(diag):
    m = str(diag.get("modelo_separacion") or "")
    if not m:
        return "?"
    nombre = re.split(r"[\\/]", m)[-1]
    if nombre.endswith(".yaml"):
        nombre = "Demucs"
    elif nombre.startswith("kuielab") or nombre.endswith(".onnx"):
        nombre = "MDX"
    elif "rofo" in nombre.lower() or "roformer" in nombre.lower():
        nombre = f"RoFormer ({nombre})"
    auto = diag.get("separacion_auto")
    return f"{nombre} (completa)" if auto else nombre


def _tabla(contador, total=None):
    total = total or sum(contador.values()) or 1
    return "\n".join(f"    {k:<40} {n:>5}  ({100 * n / total:.0f} %)" for k, n in contador.most_common())


def _media(xs):
    return f"{statistics.mean(xs):.2f} ({len(xs)})" if xs else "-"


def resumir(archivos, publicadas=None):
    """Texto del resumen de una lista de envíos (.json.gz)."""
    envios = [(a, d) for a in sorted(archivos) if (d := leer_envio(a)) and d.get("programa") == "auto-cdlc"]
    malos = len(archivos) - len(envios)
    L = [f"RESUMEN DE {len(envios)} ENVÍOS" + (f" ({malos} ilegibles)" if malos else "") +
         f" · {time.strftime('%Y-%m-%d %H:%M')}"]
    if not envios:
        return "\n".join(L + ["  (nada que resumir)"])
    fechas = sorted(str(d.get("fecha", ""))[:10] for _, d in envios if d.get("fecha"))
    if fechas:
        L.append(f"Del {fechas[0]} al {fechas[-1]}")
    inst = lambda d: str(d.get("instalacion") or "?")[:6]
    tipos, versiones = collections.Counter(), collections.Counter()
    por_inst = collections.defaultdict(lambda: {"n": 0, "versiones": set(), "sistema": "", "idioma": "", "tipos": collections.Counter()})
    fiab, separ, afin, guit = collections.Counter(), collections.Counter(), collections.Counter(), collections.Counter()
    fallos, valoraciones = [], {}
    for a, d in envios:
        t = tipo_de(d); tipos[t] += 1
        v = str(d.get("version") or "?"); versiones[v] += 1
        pi = por_inst[inst(d)]; pi["n"] += 1; pi["versiones"].add(v); pi["tipos"][t] += 1
        pi["idioma"] = d.get("idioma") or pi["idioma"]
        so = d.get("sistema")
        pi["sistema"] = (f"{so.get('so', '')} {so.get('so_version', '')}".strip() if isinstance(so, dict) else str(so or ""))[:40] or pi["sistema"]
        c = d.get("cancion") or {}
        if d.get("tipo") == "sistema" and d.get("estado") != "ok":
            fallos.append(f"{inst(d)} {v} sistema {d.get('etapa', '?')}: {str(d.get('resumen', ''))[:160]}")
        if not d.get("tipo"):
            if c.get("estado") == "error":
                err = (str(c.get("resumen") or c.get("error") or "").strip().splitlines() or ["?"])[0]
                fallos.append(f"{inst(d)} {v} {c.get('archivo', '?')}: {err[:160]}")
            diag = _diag(c)
            if c.get("estado") == "ok":
                fiab[(diag.get("fiabilidad") or {}).get("nivel", "sin diagnóstico")] += 1
                separ[separador_de(diag)] += 1
                afin[str((diag.get("resultado") or {}).get("afinacion", "?"))] += 1
                xml = c.get("xml") or {}
                guit["con guitarra" if any(n.endswith("_guitar_RS2.xml") for n in xml) else "sin guitarra"] += 1
        if d.get("valoracion"):
            val = d["valoracion"]
            diag = _diag(c)
            clave = (str(d.get("instalacion")), str(c.get("archivo")))
            fecha = str(val.get("fecha") or d.get("fecha") or "")
            if clave not in valoraciones or fecha >= valoraciones[clave]["fecha"]:
                valoraciones[clave] = {"fecha": fecha, "inst": inst(d), "archivo": str(c.get("archivo") or "?"),
                                       "version": str(diag.get("version") or val.get("version") or v),
                                       "bajo": val.get("bajo"), "guitarra": val.get("guitarra"),
                                       "comentario": str(val.get("comentario") or ""), "modo": val.get("guitarra_modo")}
    L += ["", "POR TIPO", _tabla(tipos), "", "POR VERSIÓN", _tabla(versiones)]
    if publicadas is None:
        L.append("  (no he podido preguntar a GitHub qué versiones están publicadas)")
    else:
        ajenas = sorted(x for x in versiones if x not in publicadas)
        if ajenas:
            quien = {x: sorted(i for i, pi in por_inst.items() if x in pi["versiones"]) for x in ajenas}
            L.append("  Versiones que no son publicaciones nuestras: " +
                     "; ".join(f"{x} ({versiones[x]} envíos, instalación {', '.join(quien[x])})" for x in ajenas))
        else:
            L.append("  Todas son versiones publicadas.")
    L += ["", f"POR INSTALACIÓN ({len(por_inst)})"]
    for i, pi in sorted(por_inst.items(), key=lambda x: -x[1]["n"]):
        L.append(f"    {i}  {pi['n']:>4} envíos · {', '.join(sorted(pi['versiones']))} · {pi['sistema'] or '?'} · "
                 f"{pi['idioma'] or '?'} · " + ", ".join(f"{t} {n}" for t, n in pi["tipos"].most_common()))
    L += ["", f"FALLOS ({len(fallos)})"] + ([f"    {f}" for f in fallos] or ["    ninguno"])
    if sum(fiab.values()):
        L += ["", "CANCIONES BIEN: FIABILIDAD", _tabla(fiab), "", "SEPARADOR", _tabla(separ),
              "", "AFINACIÓN", _tabla(afin), "", "GUITARRA DE ACOMPAÑAMIENTO", _tabla(guit)]
    vals = list(valoraciones.values())
    L += ["", f"VALORACIONES ({len(vals)} canciones; si una canción se valoró varias veces, cuenta la última)"]
    if vals:
        for arr in ("bajo", "guitarra"):
            notas = [x[arr] for x in vals if isinstance(x[arr], int)]
            if notas:
                dist = collections.Counter(notas)
                L.append(f"    {arr:<9} media {_media(notas)} · " + " ".join(f"{n}★ {dist[n]}" for n in range(5, 0, -1)))
        for titulo, clave in (("por versión", "version"), ("por instalación", "inst")):
            L.append(f"  {titulo} (bajo / guitarra):")
            grupos = collections.defaultdict(list)
            for x in vals:
                grupos[x[clave]].append(x)
            for g, xs in sorted(grupos.items()):
                L.append(f"    {g:<12} bajo {_media([x['bajo'] for x in xs if isinstance(x['bajo'], int)]):<12} "
                         f"guitarra {_media([x['guitarra'] for x in xs if isinstance(x['guitarra'], int)])}")
        com = [x for x in vals if x["comentario"]]
        L.append(f"  comentarios ({len(com)}):")
        for x in sorted(com, key=lambda x: x["fecha"]):
            notas = ", ".join(f"{a} {x[a]}" for a in ("bajo", "guitarra") if isinstance(x[a], int))
            L.append(f"    {x['fecha'][:10]} {x['inst']} {x['archivo'][:50]} ({notas}): «{x['comentario']}»")
    else:
        L.append("    ninguna")
    return "\n".join(L)


def escribir_resumen(texto, carpeta):
    print("\n" + texto)
    ruta = Path(carpeta) / f"resumen_{time.strftime('%Y-%m-%d_%H-%M')}.txt"
    try:
        ruta.write_text(texto + "\n", encoding="utf-8")
        print(f"\n(resumen guardado en {ruta.resolve()})")
    except Exception:
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--url", default=os.environ.get("AUTO_CDLC_ENVIOS_URL", "https://auto-cdlc-envios.auto-cdlc.workers.dev"))
    ap.add_argument("--token", default=os.environ.get("AUTO_CDLC_ENVIOS_TOKEN"))
    ap.add_argument("--carpeta", default=str(Path(__file__).resolve().parent / "envios"))
    ap.add_argument("--borrar", action="store_true", help="borrar del servidor lo ya descargado")
    ap.add_argument("--resumen", action="store_true", help="no descargar: solo el resumen de lo que hay en la carpeta")
    ap.add_argument("--desde", help="con --resumen, solo los envíos desde este día (AAAA-MM-DD)")
    ap.add_argument("--sin-resumen", action="store_true", help="descargar sin escribir el resumen")
    a = ap.parse_args()
    if a.resumen:
        archivos = sorted(p for p in Path(a.carpeta).glob("*.json.gz") if not a.desde or p.name[:10] >= a.desde)
        escribir_resumen(resumir(archivos, versiones_publicadas()), a.carpeta)
        return
    if not a.token:
        a.token = getpass.getpass("Token de administración (no se ve al escribir; pégalo y pulsa Intro): ").strip()
    if not a.url or not a.token:
        ap.error("faltan la dirección o el token")
    base = a.url.rstrip("/")
    destino = Path(a.carpeta); destino.mkdir(parents=True, exist_ok=True)
    try:
        lista = json.loads(pedir(base + "/envios", a.token))["envios"]
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise SystemExit("El servidor rechaza el token (401). Comprueba que es el mismo que pusiste con "
                             "'npx wrangler secret put ADMIN_TOKEN'.")
        raise
    nuevos = []
    for e in lista:
        archivo = destino / e["clave"].replace("envios/", "").replace("/", "_")
        if not archivo.exists():
            archivo.write_bytes(pedir(base + "/" + urllib.parse.quote(e["clave"]), a.token))
            nuevos.append(archivo)
        if a.borrar:
            pedir(base + "/" + urllib.parse.quote(e["clave"]), a.token, "DELETE")
    print(f"{len(lista)} envíos en el servidor, {len(nuevos)} descargados ahora en {destino.resolve()}")
    if nuevos and not a.sin_resumen:
        escribir_resumen(resumir(nuevos, versiones_publicadas()), destino)


if __name__ == "__main__":
    main()
