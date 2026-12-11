"""Roadmap A5: separate one song on the CPU and on the GPU and compare time and result.

Runs in an environment of its own (comparar_gpu.bat makes it under %LOCALAPPDATA%\\auto-cdlc-gpu), so the
auto-cdlc installation is left as it is: its models are copied, never written to.

  separate SONG --mode directml|cuda|cpu [--models mdx,demucs] [--out DIR]
      In the experimental environment. Separates SONG on the CPU and then on the GPU, with the same models and
      settings auto-cdlc uses (MDX kuielab_b_bass, Demucs hdemucs_mmi), and saves each bass stem with its times,
      the GPU found and the environment's size in DIR/<env>.json.
      - MDX (ONNX) runs on the GPU through ONNX Runtime (DmlExecutionProvider or CUDAExecutionProvider); the
        STFT around it stays on the CPU, as auto-cdlc would do it.
      - Demucs (PyTorch) runs on the GPU through torch-directml or CUDA. If the GPU runs out of memory it tries
        again with shorter pieces (--segments).
  compare DIR [--song OUTPUT_FOLDER]
      In auto-cdlc's own environment (it only reads): transcribes every stem with auto-cdlc and compares each GPU
      stem with its CPU one (difference in dB, notes). With --song (the song's folder in output, processed by
      auto-cdlc on the CPU) it also works out how long the whole song would take with the GPU, from its
      TIME PER PHASE, and checks the criterion written before the data (CRITERIO).

Comments and messages in English; the user-facing summary is bilingual.
"""
import argparse
import json
import os
import platform
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

MODELOS = {"mdx": "kuielab_b_bass.onnx", "demucs": "hdemucs_mmi.yaml"}
# Criterion written down before seeing any data (roadmap A5, 10-12-2026)
CRITERIO = {
    "min_ahorro": 0.30,        # the song (default full separation) must take at least 30 % less to keep going
    "por_defecto_ahorro": 0.30,  # ... and the same 30 % on the bench's median to turn it on by default
    "max_dif_db": -30.0,       # GPU stem vs CPU stem: difference at least 30 dB under the stem
    "min_notas_f": 0.97,       # notes from the GPU stem vs notes from the CPU stem (onset 50 ms, same pitch)
    "max_score_baja": 0.3,     # bench: total score may drop at most 0.3 points (and no song more than 2)
    "max_score_baja_cancion": 2.0,
}


def raiz_auto_cdlc(dada=None):
    for c in [dada, os.environ.get("AUTO_CDLC"), Path(__file__).resolve().parents[2]]:
        if c and (Path(c) / "auto_cdlc.py").exists():
            return Path(c)
    return None


def tamano(carpeta):
    total = 0
    for dp, _, fs in os.walk(carpeta):
        for f in fs:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total


def poner_ffmpeg(raiz):
    """audio-separator needs ffmpeg on the PATH: auto-cdlc's own copy (bin\\ffmpeg.exe) or imageio-ffmpeg's."""
    if shutil.which("ffmpeg"):
        return shutil.which("ffmpeg")
    if raiz and (raiz / "bin").is_dir() and any((raiz / "bin").glob("ffmpeg*")):
        os.environ["PATH"] = str(raiz / "bin") + os.pathsep + os.environ["PATH"]
        return shutil.which("ffmpeg")
    import imageio_ffmpeg
    d = Path(sys.prefix) / "ffbin"
    d.mkdir(exist_ok=True)
    exe = d / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    if not exe.exists():
        shutil.copy2(imageio_ffmpeg.get_ffmpeg_exe(), exe)
        exe.chmod(0o755)
    os.environ["PATH"] = str(d) + os.pathsep + os.environ["PATH"]
    return str(exe)


def info_gpu():
    """What GPU this machine has, as far as the environment can tell."""
    info = {"sistema": platform.platform(), "python": platform.python_version(), "cpu": platform.processor()}
    try:
        import onnxruntime as ort
        info["onnxruntime"] = ort.__version__
        info["proveedores_onnx"] = ort.get_available_providers()
    except Exception as ex:
        info["onnxruntime"] = f"error: {ex}"[:200]
    try:
        import torch
        info["torch"] = torch.__version__
        if torch.cuda.is_available():
            p = torch.cuda.get_device_properties(0)
            info["cuda"] = {"nombre": p.name, "memoria_gb": round(p.total_memory / 2**30, 2),
                            "capacidad": f"{p.major}.{p.minor}", "arquitecturas": torch.cuda.get_arch_list(),
                            "version_cuda": torch.version.cuda}
    except Exception as ex:
        info["torch"] = f"error: {ex}"[:200]
    try:
        import torch_directml
        info["directml"] = {"disponible": torch_directml.is_available(),
                            "dispositivos": [torch_directml.device_name(i) for i in range(torch_directml.device_count())]}
    except Exception:
        pass
    if os.name == "nt":
        try:
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                "Get-CimInstance Win32_VideoController | Select-Object Name,AdapterRAM,DriverVersion | "
                                "ConvertTo-Json"], capture_output=True, text=True, timeout=30)
            info["tarjetas"] = json.loads(r.stdout) if r.stdout.strip() else None
        except Exception:
            pass
    if shutil.which("nvidia-smi"):
        r = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
                           capture_output=True, text=True)
        info["nvidia_smi"] = r.stdout.strip()
    return info


class PicoNvidia:
    """Peak GPU memory used while a step runs (nvidia-smi every 0.3 s); None without nvidia-smi."""
    def __init__(self):
        self.pico, self.base, self.parar = None, None, threading.Event()

    def _leer(self):
        r = subprocess.run(["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True)
        return int(r.stdout.split()[0])

    def __enter__(self):
        if shutil.which("nvidia-smi"):
            self.base = self.pico = self._leer()
            self.hilo = threading.Thread(target=self._bucle, daemon=True)
            self.hilo.start()
        return self

    def _bucle(self):
        while not self.parar.wait(0.3):
            try:
                self.pico = max(self.pico, self._leer())
            except Exception:
                pass

    def __exit__(self, *_):
        self.parar.set()


def proveedores_usados():
    """Wraps onnxruntime.InferenceSession to keep each session, so its providers can be read after the run: ONNX
    Runtime falls back to the CPU without an error when the requested provider is missing, and also halfway
    through a run when the provider fails (it rebuilds the session on the CPU: "Falling back to
    ['CPUExecutionProvider'] and retrying")."""
    import onnxruntime as ort
    usados = []
    original = ort.InferenceSession

    class Sesion(original):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            usados.append(self)
    ort.InferenceSession = Sesion
    return usados


def separar_una(wav, modelo, dispositivo, carpeta_modelos, salida, segmento=None, vuelta=1):
    """Separates wav with one model on 'cpu', 'directml' or 'cuda'. Returns a dict with times and the stem."""
    import torch
    from audio_separator.separator import Separator
    usados = proveedores_usados()
    salida.mkdir(parents=True, exist_ok=True)
    demucs = {"segment_size": segmento or "Default", "shifts": 2, "overlap": 0.25, "segments_enabled": True}
    r = {"modelo": modelo, "dispositivo": dispositivo, "segmento": segmento or "Default", "vuelta": vuelta}
    t0 = time.perf_counter()
    sep = Separator(output_dir=str(salida), model_file_dir=str(carpeta_modelos), output_format="WAV", log_level=40,
                    use_directml=(dispositivo == "directml" and modelo == "demucs"), demucs_params=demucs)
    if dispositivo == "cpu":
        sep.torch_device = torch.device("cpu")
        sep.onnx_execution_provider = ["CPUExecutionProvider"]
    elif modelo == "mdx":
        # only the ONNX network goes to the GPU; torch (the STFT) stays on the CPU, as auto-cdlc would do it
        sep.torch_device = torch.device("cpu")
        sep.onnx_execution_provider = [{"directml": "DmlExecutionProvider", "cuda": "CUDAExecutionProvider"}[
            dispositivo], "CPUExecutionProvider"]
    r["torch_device"] = str(sep.torch_device)
    with PicoNvidia() as pico:
        sep.load_model(model_filename=MODELOS[modelo])
        r["carga_s"] = round(time.perf_counter() - t0, 2)
        t1 = time.perf_counter()
        archivos = sep.separate(str(wav))
        if dispositivo == "cuda" and torch.cuda.is_available():
            torch.cuda.synchronize()
        r["separar_s"] = round(time.perf_counter() - t1, 2)
    r["total_s"] = round(r["carga_s"] + r["separar_s"], 2)
    if usados:
        r["proveedores_onnx"] = usados[-1].get_providers()     # read after the run: a fallback shows here
    if pico.pico is not None:
        r["memoria_gpu_mb"] = {"antes": pico.base, "pico": pico.pico}
    if dispositivo == "cuda" and torch.cuda.is_available():
        r["memoria_torch_pico_mb"] = round(torch.cuda.max_memory_allocated() / 2**20)
        torch.cuda.reset_peak_memory_stats()
    rutas = [Path(a) if Path(a).is_absolute() else salida / a for a in archivos]
    bajo = next(p for p in rutas if "(Bass)" in p.name)
    destino = salida / f"{modelo}_{dispositivo}{vuelta if vuelta > 1 else ''}_bajo.wav"
    bajo.replace(destino)
    for p in rutas:
        if p.exists() and p != destino:
            p.unlink()
    r["bajo"] = destino.name
    # the GPU was really used? (ONNX Runtime and torch-directml fall back to the CPU quietly)
    if dispositivo != "cpu":
        if modelo == "mdx":
            r["gpu_usada"] = bool(usados) and r["proveedores_onnx"][0] != "CPUExecutionProvider"
        else:
            r["gpu_usada"] = r["torch_device"] not in ("cpu",)
    return r


def es_sin_memoria(ex):
    t = str(ex).lower()
    return any(k in t for k in ("out of memory", "outofmemory", "not enough memory", "e_outofmemory", "887a0005",
                                "cudnn_status_alloc_failed", "failed to allocate"))


def cmd_separate(a):
    raiz = raiz_auto_cdlc(a.auto_cdlc)
    ff = poner_ffmpeg(raiz)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    modelos_dir = out / "modelos"         # a copy: the installation's models folder is never written to
    modelos_dir.mkdir(exist_ok=True)
    if raiz and (raiz / "models").is_dir():
        for f in (raiz / "models").iterdir():
            if f.is_file() and not (modelos_dir / f.name).exists() and f.suffix in (".onnx", ".yaml", ".th", ".json"):
                shutil.copy2(f, modelos_dir / f.name)
    wav = out / "mezcla.wav"
    if not wav.exists():
        subprocess.run([ff, "-y", "-v", "error", "-i", a.song, "-vn", "-ac", "2", "-ar", "44100", str(wav)], check=True)
    entorno = a.env or a.mode
    res = {"entorno": entorno, "cancion": Path(a.song).name, "fecha": time.strftime("%Y-%m-%d %H:%M"),
           "info": info_gpu(), "tamano_entorno_mb": round(tamano(sys.prefix) / 2**20), "pruebas": []}
    try:
        import soundfile as sf
        res["duracion_s"] = round(sf.info(str(wav)).duration, 1)
    except Exception:
        pass
    print(json.dumps(res["info"], ensure_ascii=False, indent=1))
    print(f"Environment: {sys.prefix} ({res['tamano_entorno_mb']} MB)")
    for modelo in a.models.split(","):
        # Demucs shifts the song at random (shifts = 2), so two CPU runs already differ: the second CPU run is the
        # yardstick for the GPU one
        dispositivos = [("cpu", 1)] + ([("cpu", 2)] if modelo == "demucs" and not a.once else []) \
            + ([(a.mode, 1)] if a.mode != "cpu" else [])
        for disp, vuelta in dispositivos:
            segmentos = [None] + ([int(s) for s in a.segments.split(",")] if disp != "cpu" and modelo == "demucs" else [])
            for seg in segmentos:
                print(f"\n== {modelo} on {disp}" + (f" (run {vuelta})" if vuelta > 1 else "")
                      + (f", pieces of {seg} s" if seg else ""), flush=True)
                try:
                    r = separar_una(wav, modelo, disp, modelos_dir, out / entorno, seg, vuelta)
                    print(f"   load {r['carga_s']} s, separate {r['separar_s']} s"
                          + (f", GPU used: {r.get('gpu_usada')}" if disp != "cpu" else "")
                          + (f", GPU memory peak {r['memoria_gpu_mb']['pico']} MB" if r.get("memoria_gpu_mb") else ""))
                    res["pruebas"].append(r)
                    break
                except Exception as ex:
                    sin_mem = es_sin_memoria(ex)
                    print(f"   FAILED{' (out of GPU memory)' if sin_mem else ''}: {str(ex)[:300]}")
                    res["pruebas"].append({"modelo": modelo, "dispositivo": disp, "segmento": seg or "Default",
                                           "error": str(ex)[:500], "sin_memoria": sin_mem})
                    if not sin_mem:
                        break
                    try:
                        import torch
                        if torch.cuda.is_available():
                            torch.cuda.empty_cache()
                    except Exception:
                        pass
    destino = out / f"{entorno}.json"
    destino.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\nSaved: {destino}")


# ---------------- compare (in auto-cdlc's own environment) ----------------
def diferencia_db(a, b):
    import numpy as np
    import soundfile as sf
    x, _ = sf.read(str(a), always_2d=True)
    y, _ = sf.read(str(b), always_2d=True)
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    return round(float(10 * np.log10(((x - y) ** 2).sum() / max((x ** 2).sum(), 1e-12) + 1e-12)), 1)


def notas_f(ref, est, tol=0.05):
    usadas, ok = set(), 0
    for t, p in ref:
        for j, (u, q) in enumerate(est):
            if j not in usadas and abs(u - t) <= tol and q == p:
                usadas.add(j); ok += 1
                break
    if not ref and not est:
        return 1.0
    return round(2 * ok / max(1, len(ref) + len(est)), 3)


def cmd_compare(a):
    raiz = raiz_auto_cdlc(a.auto_cdlc)
    if raiz is None:
        raise SystemExit("auto-cdlc not found: run this from auto-cdlc's folder or set AUTO_CDLC")
    sys.argv, guardados = ["auto_cdlc.py"], sys.argv
    sys.path.insert(0, str(raiz))
    import auto_cdlc as c
    sys.argv = guardados
    out = Path(a.dir)
    lineas, veredicto = [], {}
    fases = None
    if a.song:
        d = Path(a.song) / "diagnostico.json"
        if d.exists():
            fases = json.loads(d.read_text(encoding="utf-8")).get("fases_s")
    for js in sorted(out.glob("*.json")):
        res = json.loads(js.read_text(encoding="utf-8"))
        if "pruebas" not in res:
            continue
        carpeta = out / res["entorno"]
        lineas.append(f"\n== {res['entorno']} ({res.get('tamano_entorno_mb')} MB, song {res.get('duracion_s')} s)")
        cpu = {p["modelo"]: p for p in res["pruebas"] if p["dispositivo"] == "cpu" and p.get("vuelta", 1) == 1
               and "error" not in p}
        notas_cache = {}

        def notas(p):
            if p["bajo"] not in notas_cache:
                r = c.transcribir(carpeta / p["bajo"])
                notas_cache[p["bajo"]] = [(round(float(n[0]), 3), int(n[2])) for n in r[1]]
            return notas_cache[p["bajo"]]
        for p in res["pruebas"]:
            if p["modelo"] not in cpu or (p["dispositivo"] == "cpu" and p.get("vuelta", 1) == 1):
                continue
            base = cpu[p["modelo"]]
            if p["dispositivo"] == "cpu":      # Demucs' second CPU run: how much two CPU runs differ
                dif = diferencia_db(carpeta / base["bajo"], carpeta / p["bajo"])
                f = notas_f(notas(base), notas(p))
                lineas.append(f"  {p['modelo']:6s} CPU against CPU (Demucs is random): stem difference {dif} dB | "
                              f"notes F {f}")
                veredicto[(res["entorno"], p["modelo"], "cpu")] = {"dif_db": dif, "notas_f": f}
                continue
            if "error" in p:
                lineas.append(f"  {p['modelo']:6s} {p['dispositivo']}: FAILED" + (" (out of memory)" if p.get("sin_memoria") else "")
                              + f", pieces {p['segmento']}: {p['error'][:160]}")
                continue
            dif = diferencia_db(carpeta / base["bajo"], carpeta / p["bajo"])
            nb, ng = notas(base), notas(p)
            f = notas_f(nb, ng)
            ahorro_sep = base["total_s"] - p["total_s"]
            lineas.append(f"  {p['modelo']:6s} CPU {base['total_s']:.0f} s -> {p['dispositivo']} {p['total_s']:.0f} s "
                          f"({100 * (p['total_s'] - base['total_s']) / base['total_s']:+.0f} %; load {p['carga_s']:.0f} s)"
                          f" | GPU used: {p.get('gpu_usada')} | stem difference {dif} dB | notes {len(nb)} / {len(ng)}, F {f}"
                          + (f" | GPU memory peak {p['memoria_gpu_mb']['pico']} MB" if p.get("memoria_gpu_mb") else "")
                          + (f" | pieces of {p['segmento']} s" if p.get("segmento") != "Default" else ""))
            veredicto[(res["entorno"], p["modelo"], "gpu")] = {"ahorro_s": ahorro_sep, "dif_db": dif, "notas_f": f,
                                                        "gpu_usada": p.get("gpu_usada")}
    print("\n".join(lineas))
    if not veredicto:
        return
    print("\nCriterion (written before the data): song >= 30 % faster with the default full separation; result: "
          f"stem difference <= {CRITERIO['max_dif_db']} dB and notes F >= {CRITERIO['min_notas_f']} against the CPU, "
          "or for Demucs (random) no further from the CPU than a second CPU run (3 dB and 0.02 F of margin)")
    if not fases:
        print("  Pass --song with the song's folder in output (processed by auto-cdlc on the CPU, with the full "
              "separation) to work out the time per song.")
        return
    total = fases["total"]
    for entorno in sorted({e for e, _, _ in veredicto}):
        mdx = veredicto.get((entorno, "mdx", "gpu"))
        dem = veredicto.get((entorno, "demucs", "gpu"))
        ahorro = 0.0
        partes = []
        if mdx and mdx["gpu_usada"]:
            # what the MDX step saves, minus what comes back as waiting for the beats (they run alongside it)
            nuevo_mdx = max(0.0, fases["separacion_mdx"] - mdx["ahorro_s"])
            espera = max(0.0, fases.get("pulso", 0.0) - nuevo_mdx) - fases.get("pulso_en_total", 0.0)
            ahorro += mdx["ahorro_s"] - max(0.0, espera)
            partes.append(f"MDX saves {mdx['ahorro_s']:.0f} s (beats wait back {max(0.0, espera):.0f} s)")
        if dem and dem["gpu_usada"] and fases.get("separacion_demucs"):
            ahorro += dem["ahorro_s"]
            partes.append(f"Demucs saves {dem['ahorro_s']:.0f} s")
        pct = ahorro / total if total else 0.0
        def igual(m, v):
            ref = veredicto.get((entorno, m, "cpu"))
            if ref:
                return v["dif_db"] <= max(CRITERIO["max_dif_db"], ref["dif_db"] + 3) and \
                    v["notas_f"] >= min(CRITERIO["min_notas_f"], ref["notas_f"] - 0.02)
            return v["dif_db"] <= CRITERIO["max_dif_db"] and v["notas_f"] >= CRITERIO["min_notas_f"]
        ok_res = all(igual(m, v) for (e, m, k), v in veredicto.items() if e == entorno and k == "gpu" and v["gpu_usada"])
        print(f"  {entorno}: song {total:.0f} s -> about {total - ahorro:.0f} s ({100 * pct:.0f} % less; "
              + "; ".join(partes or ["GPU not used"]) + f"). Time: {'PASSES' if pct >= CRITERIO['min_ahorro'] else 'does not pass'}"
              f" | result: {'same' if ok_res else 'CHANGES'}")
        print("    (the separation times above are for the same song: the saving per song scales with its length)")


def main():
    ap = argparse.ArgumentParser(description="auto-cdlc A5: the bass separation on the CPU and on the GPU")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("separate")
    s.add_argument("song")
    s.add_argument("--mode", choices=["cpu", "directml", "cuda"], required=True)
    s.add_argument("--env", help="name of this environment in the results (default: the mode)")
    s.add_argument("--models", default="mdx,demucs")
    s.add_argument("--once", action="store_true", help="Demucs: only one CPU run (no yardstick for its randomness)")
    s.add_argument("--segments", default="20,10,6", help="Demucs piece lengths (s) to try when the GPU runs out of memory")
    s.add_argument("--out", default=str(Path(__file__).resolve().parent / "resultados"))
    s.add_argument("--auto-cdlc", help="auto-cdlc's folder (default: two folders up, or AUTO_CDLC)")
    s = sub.add_parser("compare")
    s.add_argument("dir", nargs="?", default=str(Path(__file__).resolve().parent / "resultados"))
    s.add_argument("--song", help="the song's folder in output, processed by auto-cdlc on the CPU")
    s.add_argument("--auto-cdlc")
    a = ap.parse_args()
    {"separate": cmd_separate, "compare": cmd_compare}[a.cmd](a)


if __name__ == "__main__":
    main()
