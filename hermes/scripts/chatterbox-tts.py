#!/usr/bin/env python3
"""TTS neuronal local con Chatterbox (Resemble AI), CPU o CUDA.

Uso:
  chatterbox-tts.py "texto" -o salida.wav [--device cpu|cuda] [--seed 3]
"""
from __future__ import annotations

import argparse
import sys
import wave
from pathlib import Path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("text", nargs="?")
    ap.add_argument("-o", "--out", default="out.wav")
    ap.add_argument("--device", default="cpu")
    ap.add_argument("--seed", type=int, default=3)
    a = ap.parse_args()
    if not a.text:
        ap.error("falta texto")

    import numpy as np
    import torch
    import perth

    # perth 1.0.0 no trae PerthImplicitWatermarker; se usa un stub que no marca agua
    if not hasattr(perth, "PerthImplicitWatermarker"):
        class _NoWatermark:
            def apply(self, wav, **kw):
                return wav

            def apply_watermark(self, wav, **kw):
                return wav

            def get_watermark(self, *a, **kw):
                return None

        perth.PerthImplicitWatermarker = _NoWatermark

    from chatterbox.tts import ChatterboxTTS

    model = ChatterboxTTS.from_pretrained(device=a.device)
    torch.manual_seed(a.seed)
    wav = model.generate(a.text)
    pcm = (np.asarray(wav).clip(-1, 1) * 32767).astype("<i2")
    sr = model.sr
    out = Path(a.out).expanduser()
    out.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(pcm.tobytes())
    print(f"{out} · {sr} Hz · {len(pcm)/sr:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())