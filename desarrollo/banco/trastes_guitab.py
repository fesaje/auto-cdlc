"""Guitab's string and fret probabilities of one audio file, for the bench's line Q16 (see Q16_PUERTA in banco.py).

    python trastes_guitab.py AUDIO MODEL.safetensors OUT.npz FOLDER

Runs in guitab's own environment, never in auto-cdlc's: torch, librosa, soundfile and safetensors, with Guitab's code (MIT) in FOLDER
(github.com/DanieleMorotti/guitab) and its weights (CC BY-NC-SA, non-commercial) as safetensors, which hold only numbers. OUT: 'tab'
[frame, string (0 = low E), 21 (0 = silent, k = fret k - 1)], 'fps' and 'version' (the weights' SHA-256).
"""
import hashlib
import sys
from pathlib import Path


def main(entrada, modelo, salida, carpeta):
    import numpy as np
    sys.path.insert(0, carpeta)
    from guitab.audio import FPS, compute_cqt, load_audio
    from guitab.inference import load_model, predict
    tab, _ = predict(load_model(modelo, "cpu"), compute_cqt(load_audio(entrada)), "cpu")
    tmp = Path(salida).with_suffix(".part.npz")
    np.savez_compressed(tmp, tab=tab.astype(np.float16), fps=FPS, version=hashlib.sha256(Path(modelo).read_bytes()).hexdigest())
    tmp.replace(salida)


if __name__ == "__main__":
    main(*sys.argv[1:5])
