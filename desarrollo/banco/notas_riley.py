"""Riley's guitar (or bass) notes of one audio file, for the bench's lines R1 and Q15 (see R1_VARIANTES and FILOBASS_SHA256 in banco.py).

It runs in Riley's own environment, apart from auto-cdlc's:

    python notas_riley.py AUDIO MODEL.pth OUT.json [INSTRUMENT]        (guitar by default)

OUT.json: {"version", "seconds", "run_s", "notes": [[start, end, MIDI, velocity, "guitar"], ...]}, in the audio's own time. "version"
is the model file's SHA-256. Everything is as hf_midi_transcription 0.1.1 does it for the guitar (the same network, 10 s segments,
8 at a time and default thresholds), calling the library it wraps. The model is a pickle: it is opened as weights only, plus
the numpy arrays of its training record.
"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path

os.environ["TORCH_FORCE_WEIGHTS_ONLY_LOAD"] = "1"           # the library asks for a full pickle, which could run code


def main(entrada, modelo, salida, instrumento="guitar"):
    import librosa
    import numpy as np
    import torch
    from piano_transcription_inference import PianoTranscription, sample_rate
    t0 = time.time()
    torch.serialization.add_safe_globals([(np._core.multiarray._reconstruct, "numpy.core.multiarray._reconstruct"),
                                          np.ndarray, np.dtype,
                                          *{type(np.dtype(x)) for x in ("f4", "f8", "i4", "i8", "u1", "?")}])
    audio, _ = librosa.load(entrada, sr=sample_rate)
    red = PianoTranscription("Regress_onset_offset_frame_velocity_CRNN", device="cpu", checkpoint_path=modelo,
                             segment_samples=10 * sample_rate, batch_size=8)
    notas = sorted([round(float(n["onset_time"]), 4), round(float(n["offset_time"]), 4), int(n["midi_note"]), int(n["velocity"]),
                    instrumento] for n in red.transcribe(audio, None)["est_note_events"])
    tmp = Path(salida).with_suffix(".part")
    tmp.write_text(json.dumps({"version": hashlib.sha256(Path(modelo).read_bytes()).hexdigest(),
                               "seconds": round(len(audio) / sample_rate, 1), "run_s": round(time.time() - t0), "notes": notas}),
                   encoding="utf-8")
    tmp.replace(salida)


if __name__ == "__main__":
    main(*sys.argv[1:5])
