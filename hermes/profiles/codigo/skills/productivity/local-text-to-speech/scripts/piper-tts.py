#!/usr/bin/env python3
"""TTS local con Piper (CPU, ONNX). Voces masculinas españolas.

Uso:
  piper-tts.py "texto" -o salida.wav [-m modelo] [--length-scale 1.15]
  piper-tts.py --list
"""
from __future__ import annotations

import argparse
import sys
import wave
from pathlib import Path

MODELS = Path.home() / ".local" / "share" / "piper"
VOICES = {
    "es_ES-davefx-medium": "es-ES · hombre · media (grave)",
    "es_ES-carlfm-x_low": "es-ES · hombre · baja (rápida)",
    "es_ES-mls_10246-low": "es-ES · hombre · baja",
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?")
    ap.add_argument("-o", "--out", default="out.wav")
    ap.add_argument("-m", "--model", default="es_ES-davefx-medium")
    ap.add_argument("--length-scale", type=float, default=1.0,
                    help=">1 = más lento y grave")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()

    if a.list:
        for k, d in VOICES.items():
            print(f"{k:24} {d}")
        return 0
    if not a.text:
        ap.error("falta texto")

    from piper import PiperVoice
    from piper.config import SynthesisConfig

    model = MODELS / f"{a.model}.onnx"
    if not model.exists():
        ap.error(f"no existe {model}")
    voice = PiperVoice.load(str(model))
    cfg = SynthesisConfig(length_scale=a.length_scale)
    out = Path(a.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        voice.synthesize_wav(a.text, w, syn_config=cfg)
    with wave.open(str(out), "rb") as w:
        sr, n = w.getframerate(), w.getnframes()
    print(f"{out} · {sr} Hz · {n/sr:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
