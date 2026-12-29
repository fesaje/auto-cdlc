"""Dettato's notes of one audio file, for the bench's line D1 (see D1_PUERTA in banco.py).

It runs in Dettato's own environment, apart from auto-cdlc's:

    python notas_dettato.py AUDIO OUT.json

OUT.json: {"version", "seconds", "run_s", "info", "notes": [[start, end, MIDI, velocity, instrument], ...]}, in the audio's own time.
Everything is as Dettato's package does it, except the drum model: it isn't run (it comes last and changes nothing of the rest).
"""
import json
import sys
import time
from importlib.metadata import version
from pathlib import Path


def main(entrada, salida):
    from dettato import Dettato, audio
    t0 = time.time()
    a = audio.load(entrada)
    _, _, info, pistas, _ = Dettato.from_pretrained("cpu").pitched(a.at(16000))
    notas = sorted([round(float(n[0]), 4), round(float(n[1]), 4), int(round(float(n[2]))), int(n[3]), str(p["instrument"])]
                   for p in pistas for n in p["notes"])
    tmp = Path(salida).with_suffix(".part")
    tmp.write_text(json.dumps({"version": version("dettato"), "seconds": round(a.seconds, 1), "run_s": round(time.time() - t0),
                               "info": {k: int(info[k]) for k in ("transcribed", "dropped", "inserted")}, "notes": notas}),
                   encoding="utf-8")
    tmp.replace(salida)


if __name__ == "__main__":
    main(*sys.argv[1:3])
