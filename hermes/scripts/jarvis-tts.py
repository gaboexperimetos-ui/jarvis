#!/usr/bin/env python3
"""JARVIS TTS: sintetiza texto a WAV/OGG con Piper (modelo es_MX-claude-high).

Devuelve audio para que un cliente (el puente JARVIS, un bot, etc.) lo
reproduzca. No edita ni depende de jarvis-bridge.py: es una pieza aparte.

Reutiliza el paquete `piper` ya instalado en ~/.venvs/tts (Python 3.12) y el
modelo ya descargado en la cache de Hermes. No instala dependencias nuevas.

CLI:
    jarvis-tts.py --text "Hola, soy JARVIS" --out /tmp/opencode/jarvis.wav
    jarvis-tts.py --text "Hola" --out /tmp/opencode/jarvis.ogg --format ogg
    jarvis-tts.py --list

Uso como librería (el nombre lleva guion, así que se carga por ruta):
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "jarvis_tts", "/home/gabo/.hermes/scripts/jarvis-tts.py")
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    wav_path = m.synthesize("Hola, soy JARVIS", "/tmp/opencode/jarvis.wav")

Montarlo detrás del puente (sin tocar jarvis-bridge.py):
    El puente ya expone HTTP en 127.0.0.1:3020. Este script es un ejecutable
    independiente; se puede llamar por subprocess desde cualquier handler, o
    exponerse como endpoint aparte. Ver el bloque de documentación al final.
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

# --- Configuración ---------------------------------------------------------

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))

# Modelo Piper por defecto: español mexicano, voz "claude" (alta calidad).
DEFAULT_MODEL = (
    HERMES_HOME
    / "cache"
    / "piper-voices"
    / "vits-piper-es_MX-claude-high"
    / "es_MX-claude-high.onnx"
)

# El paquete `piper` solo está disponible en este venv (Python 3.12).
PIPER_PYTHON = Path(os.environ.get("PIPER_PYTHON", Path.home() / ".venvs" / "tts" / "bin" / "python"))

# Voces conocidas (nombre corto -> ruta .onnx) para --list y --model.
KNOWN_MODELS = {
    "es_MX-claude-high": DEFAULT_MODEL,
}


# --- Núcleo reutilizable ---------------------------------------------------

def _ensure_piper_available() -> None:
    """Importa `piper` o explica por qué no puede (sin dependencias nuevas)."""
    try:
        import piper  # noqa: F401
        return
    except ModuleNotFoundError:
        pass
    # Si no está en este intérprete pero existe el venv, re-ejecuta ahí.
    if PIPER_PYTHON.exists() and Path(sys.executable) != PIPER_PYTHON:
        os.execv(str(PIPER_PYTHON), [str(PIPER_PYTHON), *sys.argv])
    raise RuntimeError(
        "no encuentro el paquete `piper`. Instálalo en el venv "
        f"{PIPER_PYTHON} o apunta Piper al intérprete correcto."
    )


def _resolve_model(model: str | os.PathLike[str]) -> Path:
    """Acepta una ruta .onnx o un nombre corto conocido."""
    p = Path(model).expanduser()
    if p.suffix == ".onnx" or p.exists():
        return p
    name = str(model)
    if name in KNOWN_MODELS:
        return KNOWN_MODELS[name]
    # Último intento: buscar en la cache de voces de Hermes.
    cand = HERMES_HOME / "cache" / "piper-voices" / f"vits-piper-{name}" / f"{name}.onnx"
    if cand.exists():
        return cand
    raise FileNotFoundError(f"no encuentro el modelo Piper: {model}")


def synthesize(
    text: str,
    out: str | os.PathLike[str] = "jarvis-tts-out.wav",
    *,
    model: str | os.PathLike[str] = DEFAULT_MODEL,
    length_scale: float = 1.0,
    fmt: str = "wav",
) -> Path:
    """Sintetiza `text` y escribe el audio en `out`. Devuelve la ruta final.

    fmt: "wav" (por defecto, sin dependencias) u "ogg" (requiere ffmpeg).
    length_scale: >1 = más lento y grave; <1 = más rápido.
    """
    if not text or not text.strip():
        raise ValueError("texto vacío")

    fmt = fmt.lower().lstrip(".")
    if fmt not in ("wav", "ogg"):
        raise ValueError(f"formato no soportado: {fmt}")

    _ensure_piper_available()
    from piper import PiperVoice
    from piper.config import SynthesisConfig

    model_path = _resolve_model(model)
    if not model_path.exists():
        raise FileNotFoundError(f"no existe el modelo: {model_path}")

    out_path = Path(out).expanduser()
    out_path.parent.mkdir(parents=True, exist_ok=True)

    voice = PiperVoice.load(str(model_path))
    cfg = SynthesisConfig(length_scale=length_scale)

    if fmt == "wav":
        with wave.open(str(out_path), "wb") as w:
            voice.synthesize_wav(text, w, syn_config=cfg)
        return out_path

    # OGG: sintetiza a WAV temporal y convierte con ffmpeg.
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("formato ogg requiere ffmpeg, que no está en el PATH")
    fd, tmp_name = tempfile.mkstemp(prefix="jarvis-tts-", suffix=".wav", dir=str(out_path.parent))
    os.close(fd)
    tmp = Path(tmp_name)
    try:
        with wave.open(str(tmp), "wb") as w:
            voice.synthesize_wav(text, w, syn_config=cfg)
        subprocess.run(
            [ffmpeg, "-y", "-loglevel", "error", "-i", str(tmp),
             "-c:a", "libvorbis", "-q:a", "4", str(out_path)],
            check=True,
        )
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    return out_path


def audio_info(path: str | os.PathLike[str]) -> dict:
    """Metadatos básicos de un WAV (para verificar la salida)."""
    with wave.open(str(path), "rb") as w:
        sr, n, ch, sw = w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()
    return {"path": str(path), "sample_rate": sr, "frames": n,
            "channels": ch, "sample_width": sw, "seconds": round(n / sr, 2)}


# --- CLI -------------------------------------------------------------------

def _list_models() -> int:
    for name, path in KNOWN_MODELS.items():
        ok = "ok" if path.exists() else "falta"
        print(f"{name:24} [{ok}] {path}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="TTS local con Piper (es_MX-claude-high).")
    ap.add_argument("--text", help="texto a sintetizar")
    ap.add_argument("--out", default="jarvis-tts-out.wav", help="ruta de salida (.wav o .ogg)")
    ap.add_argument("--model", default=str(DEFAULT_MODEL), help="ruta .onnx o nombre corto")
    ap.add_argument("--format", dest="fmt", default=None, choices=["wav", "ogg"],
                    help="formato de salida (por defecto: según extensión de --out)")
    ap.add_argument("--length-scale", type=float, default=1.0, help=">1 = más lento/grave")
    ap.add_argument("--list", action="store_true", help="lista modelos y sale")
    a = ap.parse_args(argv)

    if a.list:
        return _list_models()
    if not a.text:
        ap.error("falta --text")

    fmt = a.fmt
    if fmt is None:
        fmt = Path(a.out).suffix.lstrip(".").lower() or "wav"

    path = synthesize(a.text, a.out, model=a.model, length_scale=a.length_scale, fmt=fmt)
    size = path.stat().st_size
    print(f"{path} · {size} bytes")
    if path.suffix.lower() == ".wav":
        info = audio_info(path)
        print(f"  {info['sample_rate']} Hz · {info['channels']} ch · {info['seconds']}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# --- Documentación: montaje detrás del puente ------------------------------
#
# El puente (jarvis-bridge.py) escucha en 127.0.0.1:3020 y ya sintetiza voz
# con su propio motor (sherpa_onnx). Para devolver audio TTS con ESTE modelo
# (es_MX-claude-high) sin tocar el puente, hay tres caminos:
#
# 1) Llamada por subprocess desde donde generes la respuesta:
#        subprocess.run([sys.executable, str(HERMES_HOME/"scripts"/"jarvis-tts.py"),
#                        "--text", texto, "--out", ruta_wav], check=True)
#    El propio script re-ejecuta con el venv de Piper si hace falta.
#
# 2) Endpoint propio (FastAPI/HTTP) en otro puerto que envuelva synthesize()
#        (carga m.synthesize por importlib, ver cabecera)
#        @app.post("/tts")
#        def tts(t: TTSRequest):
#            p = synthesize(t.text, t.out, fmt=t.fmt)
#            return FileResponse(p, media_type="audio/wav")
#    Luego el cliente llama a http://127.0.0.1:<puerto>/tts en vez de al puente.
#
# 3) Import directo en un proceso que ya tenga `piper` (el venv tts):
#        (m por importlib) m.synthesize("hola", "voz.wav")
#
# Limitaciones: CPU (sin GPU), ~1 s de carga del modelo la primera vez; OGG
# depende de ffmpeg; el puente no se modifica, así que no hay integración
# automática en /ask o el WebSocket: hay que cablear la llamada (opción 1/2).