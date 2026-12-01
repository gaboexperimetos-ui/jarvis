#!/usr/bin/env python3
"""TTS neuronal local con Kokoro (gratis, sin nube).

Uso:
  kokoro-tts.py "texto" -o salida.wav [-v ef_dora] [--speed 1.0]
  kokoro-tts.py --list
"""
from __future__ import annotations

import argparse
import sys
import wave
from pathlib import Path

MODELS = Path.home() / ".local" / "share" / "kokoro"
ONNX = MODELS / "kokoro-v1.0.onnx"
VOICES = MODELS / "voices-v1.0.bin"

# voces en español de Kokoro v1.0
ES = {
    "ef_dora": "es · mujer · suave",
    "em_alex": "es · hombre · grave",
    "em_santa": "es · hombre · cálido",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?")
    ap.add_argument("-o", "--out", default="out.wav")
    ap.add_argument("-v", "--voice", default="ef_dora")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()

    if a.list:
        for k, d in ES.items():
            print(f"{k:10} {d}")
        return 0
    if not a.text:
        ap.error("falta texto")

    from kokoro_onnx import Kokoro

    import numpy as np

    k = Kokoro(str(ONNX), str(VOICES))
    samples, sr = k.create(a.text, voice=a.voice, speed=a.speed, lang="es")
    samples = np.asarray(samples, dtype=np.float32)
    peak = float(np.max(np.abs(samples))) or 1.0
    pcm = (np.clip(samples / max(peak, 0.99), -1.0, 1.0) * 32767.0).astype("<i2")
    out = Path(a.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    print(f"{out} · {sr} Hz · {len(samples)/sr:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())