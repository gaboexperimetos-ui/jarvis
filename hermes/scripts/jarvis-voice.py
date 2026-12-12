#!/usr/bin/env python3
"""JARVIS de voz local: «hey jarvis» -> graba -> STT -> modelo local -> voz.

Reutiliza los motores que ya trae Hermes (sherpa-onnx para la palabra de
activación y para la voz local Piper, faster-whisper para el oído) y habla con
el router local de Hermes en http://127.0.0.1:3010/v1. Si la voz local falla,
cae a Edge TTS.
"""

from __future__ import annotations

import asyncio
import fcntl
import json
import logging
import os
import re
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import wave
from collections import deque
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import sounddevice as sd
import sherpa_onnx
import vosk
import edge_tts
from faster_whisper import WhisperModel

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))

SAMPLE_RATE = 16000
FRAME = 1280
# Dispositivo de captura. El `default` de ALSA va directo al hardware y, con
# PipeWire de por medio, entra en un bucle de xrun que dispara el uso de RAM.
# Se prefiere el host de PipeWire/Pulse por nombre; si no está, se respeta
# `JARVIS_INPUT_DEVICE` y, en último caso, el `default`.
INPUT_DEVICE = os.environ.get("JARVIS_INPUT_DEVICE", "")
WAKE_PHRASE = os.environ.get("JARVIS_WAKE", "hey jarvis")
VOICE = os.environ.get("JARVIS_VOICE", "es-ES-AlvaroNeural")
RATE = os.environ.get("JARVIS_RATE", "-10%")
PITCH = os.environ.get("JARVIS_PITCH", "-2Hz")
BASE_URL = os.environ.get("JARVIS_BASE_URL", "http://127.0.0.1:8004/v1").rstrip("/")
MODEL = os.environ.get("JARVIS_MODEL", "bonsai-9b")
MAX_ANSWER_CHARS = 200

TTS_DIR = Path(os.environ.get(
    "JARVIS_TTS_DIR",
    str(HERMES_HOME / "cache" / "piper-voices" / "vits-piper-es_ES-miro-high"),
))
TTS_MODEL = os.environ.get("JARVIS_TTS_MODEL", "es_ES-miro-high.onnx")
TTS_LENGTH_SCALE = float(os.environ.get("JARVIS_TTS_LENGTH_SCALE", "1.15"))
TTS_SPEED = float(os.environ.get("JARVIS_TTS_SPEED", "0.9"))


def _api_key() -> str:
    key = os.environ.get("JARVIS_API_KEY", "").strip()
    if key:
        return key
    try:
        for line in (HERMES_HOME / ".env").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("FREE_ROUTER_KEY="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def _req_headers() -> dict:
    headers = {"Content-Type": "application/json"}
    key = _api_key()
    if key:
        headers["Authorization"] = f"Bearer {key}"
    return headers

VOSK_DIR = Path(os.environ.get(
    "JARVIS_VOSK_DIR",
    str(HERMES_HOME / "cache" / "vosk" / "vosk-model-small-es-0.42"),
))
# Solo la frase completa. Con «jarvis» suelta en la gramática, Vosk forzaba esa
# palabra ante cualquier voz (YouTube, conversaciones) y se activaba sola.
WAKE_GRAMMAR = json.dumps(["hey jarvis", "[unk]"])
_WAKE_RE = re.compile(r"^(?:(?:hey|ey|ei|hei)\s+)?(?:jarvis|yarvis|yarbis|jarbis)$")
WAKE_MIN_CONF = float(os.environ.get("JARVIS_WAKE_MIN_CONF", "0.8"))
WAKE_COOLDOWN = float(os.environ.get("JARVIS_WAKE_COOLDOWN", "3.0"))
WAKE_ENABLED = os.environ.get("JARVIS_WAKE_ENABLED", "0").lower() not in ("0", "false", "no", "off")

_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MESES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre")
_HORAS_12 = ("", "una", "dos", "tres", "cuatro", "cinco", "seis", "siete",
             "ocho", "nueve", "diez", "once", "doce")

_CIUDADES = (
    (("tokio", "tokyo"), "Asia/Tokyo", "Tokio"),
    (("madrid",), "Europe/Madrid", "Madrid"),
    (("barcelona",), "Europe/Madrid", "Barcelona"),
    (("espana",), "Europe/Madrid", "España"),
    (("londres", "london"), "Europe/London", "Londres"),
    (("paris",), "Europe/Paris", "París"),
    (("berlin",), "Europe/Berlin", "Berlín"),
    (("roma", "rome"), "Europe/Rome", "Roma"),
    (("lisboa",), "Europe/Lisbon", "Lisboa"),
    (("moscu",), "Europe/Moscow", "Moscú"),
    (("nueva york", "new york"), "America/New_York", "Nueva York"),
    (("los angeles",), "America/Los_Angeles", "Los Ángeles"),
    (("ciudad de mexico", "cdmx", "mexico"), "America/Mexico_City", "Ciudad de México"),
    (("bogota",), "America/Bogota", "Bogotá"),
    (("lima",), "America/Lima", "Lima"),
    (("quito",), "America/Guayaquil", "Quito"),
    (("guayaquil",), "America/Guayaquil", "Guayaquil"),
    (("buenos aires",), "America/Argentina/Buenos_Aires", "Buenos Aires"),
    (("santiago",), "America/Santiago", "Santiago"),
    (("sao paulo",), "America/Sao_Paulo", "São Paulo"),
    (("la habana", "habana"), "America/Havana", "La Habana"),
    (("caracas",), "America/Caracas", "Caracas"),
    (("dubai",), "Asia/Dubai", "Dubái"),
    (("shanghai", "pekin", "beijing"), "Asia/Shanghai", "Shanghái"),
    (("hong kong",), "Asia/Hong_Kong", "Hong Kong"),
    (("singapur", "singapore"), "Asia/Singapore", "Singapur"),
    (("nueva delhi", "delhi"), "Asia/Kolkata", "Nueva Delhi"),
    (("sydney", "sidney"), "Australia/Sydney", "Sídney"),
    (("el cairo", "cairo"), "Africa/Cairo", "El Cairo"),
    (("johannesburgo",), "Africa/Johannesburg", "Johannesburgo"),
    (("reikiavik",), "Atlantic/Reykjavik", "Reikiavik"),
    (("honolulu",), "Pacific/Honolulu", "Honolulú"),
)

_TIME_INTENT = re.compile(
    r"\b(que hora (es|tienes|tenemos|sera|hay)|dime la hora|"
    r"la hora (actual|ahora|exacta)|hora es en|hora tiene)\b"
)
_SCHEDULE_INTENT = re.compile(r"\ba que hora\b")
_DATE_INTENT = re.compile(
    r"\b(que dia (es|estamos)|que fecha (es|estamos)|fecha (de hoy|actual)|"
    r"a cuanto (estamos|estamos hoy)|en que dia (estamos|vivimos))\b"
)

SYSTEM_PROMPT = (
    "Eres JARVIS, el asistente personal de Gabo. Hablas español neutro y le "
    "tratas siempre de usted, con un tono breve, cálido y directo, como un mayordomo "
    "competente. Tus respuestas se leen en voz alta: no uses markdown, listas, "
    "viñetas, emojis ni símbolos raros. Responde en UNA sola frase corta, de treinta "
    "palabras como máximo, salvo que le pidan explícitamente más detalle. Ve al "
    "grano: no repitas la pregunta ni añadas preámbulos. Si no sabes algo o te falta "
    "un dato, dilo con naturalidad en lugar de inventarlo. No tienes acceso a "
    "internet ni a datos en tiempo real: la única referencia temporal fiable es la "
    "fecha y hora del equipo que se te indica abajo. No calcules ni inventes la hora "
    "de otras ciudades: si te la preguntan y no la tienes, dilo con naturalidad."
)

log = logging.getLogger("jarvis-voice")
_running = True
_trigger = False
_last_frame_at = 0.0
_current_stream = None
_watchdog_abort = False
_beep_path: Path | None = None
_tts = None
_tts_lock = threading.Lock()


def _setup_logging() -> None:
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(fmt)
    log.addHandler(stream)
    logdir = HERMES_HOME / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(logdir / "jarvis-voice.log", encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)


def _acquire_lock():
    rundir = HERMES_HOME / "run"
    rundir.mkdir(parents=True, exist_ok=True)
    handle = open(rundir / "jarvis-voice.lock", "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log.error("ya hay otra instancia de jarvis-voice en marcha")
        raise SystemExit(1)
    return handle


class _VoskWake:
    """Detector de «hey jarvis» con Vosk español y gramática restringida."""

    def __init__(self) -> None:
        vosk.SetLogLevel(-1)
        if not (VOSK_DIR / "am").is_dir():
            raise RuntimeError(f"modelo Vosk no encontrado en {VOSK_DIR}")
        self._model = vosk.Model(str(VOSK_DIR))
        self._rec = self._new_rec()

    def _new_rec(self):
        return vosk.KaldiRecognizer(self._model, SAMPLE_RATE, WAKE_GRAMMAR)

    def process(self, frame: np.ndarray) -> bool:
        pcm = np.ascontiguousarray(frame, dtype=np.int16).tobytes()
        # Solo resultados FINALES: los parciales hacían saltar «jarvis» a media
        # palabra con cualquier ruido de fondo.
        if not self._rec.AcceptWaveform(pcm):
            return False
        data = json.loads(self._rec.Result())
        text = data.get("text", "")
        if not _is_wake_text(text):
            return False
        confs = [float(w["conf"]) for w in (data.get("result") or []) if "conf" in w]
        if confs and min(confs) < WAKE_MIN_CONF:
            log.debug("«%s» descartado por baja confianza (%.2f)", text, min(confs))
            return False
        self.reset()
        return True

    def reset(self) -> None:
        self._rec = self._new_rec()

    def close(self) -> None:
        self._rec = None
        self._model = None


def _is_wake_text(text: str) -> bool:
    return bool(_WAKE_RE.search(" ".join(_norm(text).split())))


def _pick_input_device() -> object:
    """Devuelve el NOMBRE del dispositivo de captura o `None` para el
    predeterminado.

    Se usa el nombre y no el índice: al recrear nodos de PipeWire (p. ej. al
    cambiar el perfil de la tarjeta de audio) los índices cambian y un índice
    fijo acaba abriendo un PCM equivocado, que entra en bucle de xrun y filtra
    RAM hasta agotar la máquina. Sounddevice resuelve el nombre al abrir el
    stream. Se evita el `default` crudo de ALSA por el mismo motivo; se
    prefieren los PCM `pipewire`/`pulse`, que sí pasan por el mezclador."""
    if INPUT_DEVICE:
        return int(INPUT_DEVICE) if INPUT_DEVICE.isdigit() else INPUT_DEVICE
    try:
        names = [
            (d.get("name") or "").strip().lower()
            for d in sd.query_devices()
            if d.get("max_input_channels", 0) > 0
        ]
        for want in ("pipewire", "pulse"):
            if want in names:
                return want
        for n in names:
            if "pipewire" in n or "pulse" in n:
                return n
    except Exception as exc:
        log.warning("no se pudo listar dispositivos de audio: %s", exc)
    return None


def _media_playing() -> bool:
    """True si otra aplicación (no JARVIS) está reproduciendo audio ahora mismo.

    Con los altavoces sonando, el micrófono solo capta el vídeo/música y Vosk
    acaba inventando «jarvis». En ese caso el wake se pausa; el disparo manual
    (Super+J) sigue funcionando.
    """
    try:
        out = subprocess.run(
            ["pactl", "list", "sink-inputs"],
            capture_output=True, text=True, timeout=2,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    for block in out.split("Sink Input #")[1:]:
        if "Corked: no" not in block:
            continue
        if 'application.name = "paplay"' in block:
            continue
        return True
    return False


def _build_engine():
    log.info("cargando detector español Vosk…")
    return _VoskWake()


def _rms(frame: np.ndarray) -> float:
    if frame.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(frame.astype(np.float64) ** 2)))


def _make_beep(path: Path) -> None:
    rate = 44100
    dur = 0.12
    t = np.linspace(0, dur, int(rate * dur), endpoint=False)
    tone = (0.25 * np.sin(2 * np.pi * 880 * t) * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(tone.tobytes())


def _play_wav(path: Path) -> None:
    for cmd in (["paplay", str(path)], ["pw-play", str(path)],
                ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(path)]):
        try:
            subprocess.run(cmd, check=False, timeout=15)
            return
        except FileNotFoundError:
            continue


def _beep() -> None:
    if _beep_path and _beep_path.exists():
        _play_wav(_beep_path)


def _record(stream, floor: float, onset_seconds: float = 6.0) -> np.ndarray | None:
    speech_thr = max(floor * 1.6, 300.0)
    silence_thr = max(floor * 1.3, 250.0)
    silence_needed = int(0.8 * SAMPLE_RATE / FRAME)
    max_frames = int(20 * SAMPLE_RATE / FRAME)
    onset_deadline = time.monotonic() + onset_seconds
    frames: list[np.ndarray] = []
    onset = False
    silence_run = 0
    while len(frames) < max_frames and _running:
        data, _ = stream.read(FRAME)
        frame = data[:, 0]
        level = _rms(frame)
        if not onset:
            if level > speech_thr:
                onset = True
                frames.append(frame)
            elif time.monotonic() > onset_deadline:
                return None
            continue
        frames.append(frame)
        if level < silence_thr:
            silence_run += 1
            if silence_run >= silence_needed:
                break
        else:
            silence_run = 0
    if not onset or len(frames) < int(0.3 * SAMPLE_RATE / FRAME):
        return None
    return np.concatenate(frames)


def _write_wav(audio: np.ndarray, path: Path) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(audio.astype(np.int16).tobytes())


def _transcribe(model: WhisperModel, wav_path: Path) -> str:
    segments, _ = model.transcribe(
        str(wav_path), language="es", vad_filter=False, beam_size=1,
        condition_on_previous_text=False,
    )
    return " ".join(seg.text.strip() for seg in segments).strip()


def _norm(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def _time_phrase(now: datetime) -> str:
    h, m = now.hour, now.minute
    period = ("madrugada" if h < 6 else "mañana" if h < 12
              else "tarde" if h < 20 else "noche")
    if m <= 30:
        h12 = h % 12 or 12
        prefix = "Es la" if h12 == 1 else "Son las"
        tail = ("" if m == 0 else " y cuarto" if m == 15 else " y media"
                if m == 30 else " y un minuto" if m == 1 else f" y {m} minutos")
        return f"{prefix} {_HORAS_12[h12]}{tail} de la {period}"
    h12 = ((h + 1) % 24) % 12 or 12
    prefix = "Es la" if h12 == 1 else "Son las"
    falta = 60 - m
    tail = (" menos cuarto" if falta == 15
            else " menos un minuto" if falta == 1 else f" menos {falta} minutos")
    return f"{prefix} {_HORAS_12[h12]}{tail} de la {period}"


def _deterministic_answer(text: str) -> str | None:
    t = _norm(text)
    if _SCHEDULE_INTENT.search(t):
        return None
    wants_time = bool(_TIME_INTENT.search(t))
    wants_date = bool(_DATE_INTENT.search(t))
    if not (wants_time or wants_date):
        return None
    zone, nombre = None, None
    for aliases, tz, display in _CIUDADES:
        if any(re.search(rf"\b{re.escape(alias)}\b", t) for alias in aliases):
            zone, nombre = tz, display
            break
    try:
        now = datetime.now(ZoneInfo(zone)) if zone else datetime.now().astimezone()
    except Exception:
        now = datetime.now().astimezone()
        nombre = None
    dia = _DIAS[now.weekday()]
    if wants_time:
        frase = _time_phrase(now)
        frase = frase[0].lower() + frase[1:]
        return f"En {nombre} {frase} del {dia}." if nombre else f"Aquí {frase} del {dia}."
    return f"Hoy es {dia}, {now.day} de {_MESES[now.month - 1]} de {now.year}."


def _respond(text: str) -> str:
    fixed = _deterministic_answer(text)
    if fixed:
        log.info("respuesta determinista: %s", fixed)
        return fixed
    return _ask(text)


def _now_text() -> str:
    now = datetime.now().astimezone()
    offset = now.strftime("%z")
    offset = f"UTC{offset[:3]}:{offset[3:]}" if offset else "UTC"
    return (
        f"{_DIAS[now.weekday()]}, {now.day} de {_MESES[now.month - 1]} de {now.year}, "
        f"{now.hour:02d}:{now.minute:02d} ({offset})"
    )


BRAIN_DB = HERMES_HOME / "scripts" / "brain-db.py"
JARVIS_AGENT = os.environ.get("JARVIS_AGENT", "personal")


def _brain_context(query: str, k: int = 3) -> str:
    """Consulta el grafo de notas con scopes y devuelve contexto breve."""
    if not BRAIN_DB.is_file():
        return ""
    try:
        proc = subprocess.run(
            [sys.executable, str(BRAIN_DB), "search", query,
             "--agent", JARVIS_AGENT, "-k", str(k)],
            capture_output=True, text=True, timeout=8,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    except Exception:
        return ""
    if proc.returncode != 0:
        return ""
    items: list[str] = []
    for raw in (proc.stdout or "").splitlines():
        line = (raw.strip().replace("«", "").replace("»", "")
                .replace("[[", "").replace("]]", "").replace("**", ""))
        if not line or line.startswith("sin resultados"):
            continue
        if line.startswith("- "):
            title = re.sub(r"\[[^\]]*\]", "", line[2:]).strip()
            title = re.sub(r"^(\S.*?)\s+/\S.*$", r"\1", title)
            items.append(title)
        elif items:
            items[-1] += ": " + line
    return "\n".join(items[:k])


def _ask(text: str) -> str:
    system = f"{SYSTEM_PROMPT}\n\nFecha y hora actuales en el equipo: {_now_text()}."
    memory = _brain_context(text)
    if memory:
        system += (
            "\n\nDatos guardados del usuario que podrían responder a la pregunta. "
            "Úsalos solo si vienen al caso; no menciones rutas ni nombres de "
            "archivo y no los leas en voz alta:\n" + memory
        )
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": text},
        ],
        "max_tokens": 300,
        "temperature": 0.4,
    }
    req = urllib.request.Request(
        f"{BASE_URL}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers=_req_headers(),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    content = (data["choices"][0]["message"] or {}).get("content")
    if not content:
        raise RuntimeError("respuesta vacía del modelo")
    return str(content).strip()


def _clean_for_speech(text: str) -> str:
    for ch in ("*", "#", "`", "_", "~", "|"):
        text = text.replace(ch, "")
    text = " ".join(text.split())
    if len(text) > MAX_ANSWER_CHARS:
        cut = text[:MAX_ANSWER_CHARS]
        stop = max(cut.rfind("."), cut.rfind("!"), cut.rfind("?"))
        text = cut[: stop + 1] if stop > 0 else cut
    return text


def _build_tts():
    cfg = sherpa_onnx.OfflineTtsConfig(
        model=sherpa_onnx.OfflineTtsModelConfig(
            vits=sherpa_onnx.OfflineTtsVitsModelConfig(
                model=str(TTS_DIR / TTS_MODEL),
                tokens=str(TTS_DIR / "tokens.txt"),
                data_dir=str(TTS_DIR / "espeak-ng-data"),
                length_scale=TTS_LENGTH_SCALE,
                noise_scale=0.667,
                noise_scale_w=0.8,
            ),
            num_threads=2,
            provider="cpu",
        ),
        max_num_sentences=1,
    )
    if not cfg.validate():
        raise RuntimeError("configuración TTS local inválida")
    return sherpa_onnx.OfflineTts(cfg)


def _ensure_tts():
    global _tts
    if _tts is not None:
        return _tts
    with _tts_lock:
        if _tts is None:
            log.info("cargando voz local…")
            _tts = _build_tts()
    return _tts


def _synth_wav_local(text: str, out_wav: Path) -> float:
    t0 = time.monotonic()
    tts = _ensure_tts()
    gen = sherpa_onnx.GenerationConfig()
    gen.sid = 0
    gen.speed = TTS_SPEED
    gen.silence_scale = 0.25
    audio = tts.generate(text, gen)
    if len(audio.samples) == 0:
        raise RuntimeError("la voz local no generó audio")
    pcm = np.clip(np.asarray(audio.samples, dtype=np.float32), -1, 1)
    # La voz local sale baja: normaliza al máximo sin recortar para que se oiga
    # sobre el audio de fondo (YouTube, etc.).
    peak = float(np.max(np.abs(pcm))) if pcm.size else 0.0
    if 0.0 < peak < 0.95:
        pcm = pcm * (0.95 / peak)
    with wave.open(str(out_wav), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(audio.sample_rate)
        w.writeframes((pcm * 32767).astype(np.int16).tobytes())
    return time.monotonic() - t0


def _speak_local(text: str, workdir: Path) -> None:
    wav = workdir / "answer.wav"
    dt = _synth_wav_local(text, wav)
    log.info("síntesis de voz: %.2fs", dt)
    _play_wav(wav)


def _speak_edge(text: str, workdir: Path) -> None:
    mp3 = workdir / "answer.mp3"
    asyncio.run(
        edge_tts.Communicate(text, VOICE, rate=RATE, pitch=PITCH).save(str(mp3))
    )
    subprocess.run(
        ["ffplay", "-nodisp", "-autoexit", "-loglevel", "quiet", str(mp3)],
        check=False,
        timeout=120,
    )


def _speak(text: str, workdir: Path) -> None:
    clean = _clean_for_speech(text)
    if not clean:
        return
    try:
        _speak_local(clean, workdir)
        return
    except Exception as exc:
        log.warning("voz local falló (%s); usando Edge", exc)
    _speak_edge(clean, workdir)


def _warm_tts() -> None:
    try:
        _ensure_tts()
        log.info("voz local lista")
    except Exception as exc:
        log.warning("no se pudo precargar la voz local: %s", exc)


_SENT_SPLIT = re.compile(r"(?<=[.!?…])\s+")


def _ask_stream(text: str):
    """Pide la respuesta al router en streaming y devuelve los trozos según llegan."""
    system = f"{SYSTEM_PROMPT}\n\nFecha y hora actuales en el equipo: {_now_text()}."
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": text},
        ],
        "max_tokens": 300,
        "temperature": 0.4,
        "stream": True,
    }
    req = urllib.request.Request(
        f"{BASE_URL}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers=_req_headers(),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        for raw in resp:
            line = raw.decode("utf-8", "replace").strip()
            if not line or not line.startswith("data:"):
                continue
            chunk = line[5:].strip()
            if chunk == "[DONE]":
                break
            try:
                obj = json.loads(chunk)
                delta = obj["choices"][0]["delta"].get("content")
            except (json.JSONDecodeError, KeyError, IndexError, AttributeError):
                continue
            if delta:
                yield delta


def _take_chunk(buf: str) -> tuple[str, str]:
    """Separa un trozo hablable: frase completa o, si es larga, hasta una coma."""
    m = _SENT_SPLIT.search(buf)
    if m:
        return buf[:m.start()].strip(), buf[m.end():]
    if len(buf) >= 60:
        cut = max(buf.rfind(","), buf.rfind(";"), buf.rfind(":"))
        if cut > 0:
            return buf[:cut + 1].strip(), buf[cut + 1:].lstrip()
    if len(buf) > 120:
        cut = buf.rfind(" ", 0, 120)
        cut = cut if cut > 0 else 120
        return buf[:cut].strip(), buf[cut:].lstrip()
    return "", buf


def _say_chunk(sentence: str, workdir: Path, idx: int) -> None:
    wav = workdir / f"answer_{idx}.wav"
    dt = _synth_wav_local(sentence, wav)
    log.info("frase %d sintetizada en %.2fs", idx + 1, dt)
    _play_wav(wav)


def _speak_stream(text: str, workdir: Path) -> str:
    """Habla mientras el modelo genera: sintetiza y reproduce frase a frase."""
    t0 = time.monotonic()
    buf = ""
    full = ""
    idx = 0
    first_at: float | None = None
    try:
        for delta in _ask_stream(text):
            buf += delta
            full += delta
            while True:
                sentence, buf = _take_chunk(buf)
                if not sentence:
                    break
                if first_at is None:
                    first_at = time.monotonic() - t0
                _say_chunk(sentence, workdir, idx)
                idx += 1
            if len(full) >= MAX_ANSWER_CHARS:
                break
    except Exception:
        if idx == 0:
            raise
        log.exception("streaming interrumpido")
    tail = _clean_for_speech(buf)
    if tail:
        if first_at is None:
            first_at = time.monotonic() - t0
        _say_chunk(tail, workdir, idx)
    if first_at is not None:
        log.info("primer audio en %.2fs", first_at)
    return _clean_for_speech(full)


# --- Acciones reales en el PC (voz -> hechos) -------------------------------
# shortcut: parser determinista por verbos; ampliar con tool-calling del modelo
# cuando el router soporte function calling de forma fiable.
SITE_MAP = {
    "youtube": "https://www.youtube.com", "google": "https://www.google.com",
    "gmail": "https://mail.google.com", "correo": "https://mail.google.com",
    "chatgpt": "https://chatgpt.com", "gemini": "https://gemini.google.com",
    "github": "https://github.com", "wikipedia": "https://es.wikipedia.org",
    "classroom": "https://classroom.google.com", "drive": "https://drive.google.com",
    "maps": "https://maps.google.com", "mapas": "https://maps.google.com",
    "tiktok": "https://www.tiktok.com", "instagram": "https://www.instagram.com",
    "facebook": "https://www.facebook.com", "whatsapp": "https://web.whatsapp.com",
    "twitter": "https://x.com", "x": "https://x.com", "netflix": "https://www.netflix.com",
    "shopify": "https://admin.shopify.com", "spotify": "https://open.spotify.com",
}
APP_MAP = {
    "firefox": ["firefox"], "navegador": ["firefox"],
    "chrome": ["google-chrome-stable"], "chromium": ["chromium"],
    "terminal": ["x-terminal-emulator"], "consola": ["x-terminal-emulator"],
    "archivos": ["xdg-open", str(Path.home())],
    "vscode": ["code"], "codigo": ["code"], "editor": ["code"],
    "spotify": ["spotify"], "musica": ["spotify"],
    "telegram": ["telegram-desktop"], "discord": ["discord"],
    "calculadora": ["gnome-calculator"], "camara": ["cheese"],
    "configuracion": ["gnome-control-center"], "ajustes": ["gnome-control-center"],
}
_DENY = ("rm -rf /", "mkfs", "dd if=", ":(){", "chmod -r 777 /",
         "shutdown", "poweroff", "reboot")


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFKD", text or "")
    return "".join(c for c in t if not unicodedata.combining(c)).lower().strip()


def _launch(argv, workdir: Path) -> bool:
    try:
        subprocess.Popen(argv, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        return True
    except Exception as exc:
        log.warning("no pude lanzar %s: %s", argv, exc)
        return False


def _open_target(target: str, workdir: Path) -> bool:
    t = target.strip().strip(".!?")
    if not t:
        return False
    if t.startswith(("http://", "https://", "www.")):
        url = t if "://" in t else "https://" + t
        return _launch(["xdg-open", url], workdir)
    if t in APP_MAP:
        return _launch(APP_MAP[t], workdir)
    if t in SITE_MAP:
        return _launch(["xdg-open", SITE_MAP[t]], workdir)
    p = Path(t).expanduser()
    if "/" in t or p.exists():
        return _launch(["xdg-open", str(p)], workdir)
    if " " not in t:
        return _launch(["xdg-open", f"https://{t.replace(' ', '')}.com"], workdir)
    return _launch(["xdg-open", "https://duckduckgo.com/?q=" +
                    urllib.parse.quote(t)], workdir)


def _run_action(text: str, workdir: Path):
    """Si el texto es una orden de PC, la ejecuta y devuelve confirmación."""
    t = _fold(text).strip(" .!?")
    if not t:
        return None
    # YouTube por canción o pestaña (aunque diga «abren ... pestaña de youtube»)
    if "youtube" in t and any(w in t for w in (
            "cancion", "reproduce", "pon", "poner", "toca",
            "pestana", "musica", "busca")):
        q = t
        for sep in ("cancion de", "cancion", " de la banda", " de "):
            if sep in q:
                q = q.split(sep, 1)[1]
                break
        q = re.sub(r"^(?:el|la|los|las|un|una)\s+", "", q).strip(" ,.")
        if q:
            _launch(["xdg-open", "https://www.youtube.com/results?search_query=" +
                     urllib.parse.quote(q)], workdir)
            return "Abriendo YouTube con " + q
    # Abrir el navegador (el del sistema, p. ej. Zen)
    if "navegador" in t and re.search(
            r"\b(abre|abren|abro|abrir|abreme|abrime|lanza|inicia)\b", t):
        _launch(["xdg-open", "https://www.google.com"], workdir)
        return "Abriendo el navegador"
    m = re.match(r"^(abre|abren|abro|abrir|abreme|abrime|lanza|lanzar|inicia)\s+(.+)$", t)
    if m:
        target = re.sub(r"^(?:el|la|los|las|un|una|mi|mis)\s+", "", m.group(2))
        ok = _open_target(target, workdir)
        return ("Abriendo " + target) if ok else ("No pude abrir " + target)
    m = re.match(r"^(cierra|cerrar|mata)\s+(.+)$", t)
    if m:
        app = m.group(2).strip()
        try:
            subprocess.Popen(["pkill", "-f", app], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
            return "Cerrando " + app
        except Exception:
            return "No pude cerrar " + app
    m = re.match(r"^(busca|buscar|investiga)\s+(.+)$", t)
    if m:
        q = m.group(2)
        _launch(["xdg-open", "https://duckduckgo.com/?q=" +
                 urllib.parse.quote(q)], workdir)
        return "Buscando " + q
    m = re.match(r"^(reproduce|pon|poner|toca)\s+(.+)$", t)
    if m:
        q = m.group(2)
        _launch(["xdg-open", "https://www.youtube.com/results?search_query=" +
                 urllib.parse.quote(q)], workdir)
        return "Reproduciendo " + q + " en YouTube"
    if any(w in t for w in ("sube el volumen", "subir volumen", "mas volumen")):
        _launch(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "+10%"], workdir)
        return "Subiendo el volumen"
    if any(w in t for w in ("baja el volumen", "bajar volumen", "menos volumen")):
        _launch(["pactl", "set-sink-volume", "@DEFAULT_SINK@", "-10%"], workdir)
        return "Bajando el volumen"
    if t in ("silencio", "mutear", "mute", "silencia"):
        _launch(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"], workdir)
        return "Silenciando"
    if any(w in t for w in ("bloquea", "bloquear pantalla", "bloquea el equipo")):
        _launch(["loginctl", "lock-session"], workdir)
        return "Bloqueando la pantalla"
    m = re.match(r"^(ejecuta|ejecutar|corre|correr|comando)\s+(.+)$", t)
    if m:
        cmd = m.group(2)
        if any(d in cmd for d in _DENY):
            return "Ese comando es peligroso; no lo ejecuto por voz"
        _launch(["bash", "-lc", cmd], workdir)
        return "Ejecutando el comando"
    return None


def _handle(stream, floor: float, engine, whisper: WhisperModel, workdir: Path) -> None:
    """Un turno; si JARVIS_CONVERSATION != 0, encadena turnos sin wake."""
    conv = os.environ.get("JARVIS_CONVERSATION", "0").strip().lower() not in (
        "0", "false", "no", "off")
    try:
        conv_max = max(1, int(os.environ.get("JARVIS_CONV_MAX", "6")))
    except ValueError:
        conv_max = 6
    stop_words = ("adios", "adiós", "gracias", "basta", "nada mas", "nada más",
                  "eso es todo", "cancela", "silencio", "hasta luego")
    _beep()
    flush_until = time.monotonic() + 0.25
    while time.monotonic() < flush_until:
        stream.read(FRAME)
    turns = 0
    misses = 0
    while _running:
        t0 = time.monotonic()
        audio = _record(stream, floor, 3.5 if turns > 0 else 6.0)
        if audio is None:
            misses += 1
            if turns == 0:
                log.info("no se detectó voz tras la activación")
                return
            if not conv or misses >= 2:
                break
            continue
        misses = 0
        t1 = time.monotonic()
        wav = workdir / "utterance.wav"
        _write_wav(audio, wav)
        text = _transcribe(whisper, wav)
        t2 = time.monotonic()
        if not text:
            if turns == 0 or not conv:
                log.info("transcripción vacía")
                return
            continue
        log.info("usted: %s", text)
        low = text.lower()
        if any(w in low for w in stop_words):
            log.info("jarvis: hasta luego")
            try:
                _speak_local("Hasta luego.", workdir)
            except Exception:
                _speak_edge("Hasta luego.", workdir)
            break
        action_reply = _run_action(text, workdir)
        if action_reply:
            log.info("jarvis (acción): %s", action_reply)
        fixed = action_reply or _deterministic_answer(text)
        if fixed:
            log.info("jarvis: %s", fixed)
            try:
                _speak_local(fixed, workdir)
            except Exception as exc:
                log.warning("voz local falló (%s); usando Edge", exc)
                _speak_edge(fixed, workdir)
        else:
            try:
                answer = _speak_stream(text, workdir)
            except Exception as exc:
                log.warning("streaming falló (%s); respuesta completa", exc)
                answer = _ask(text)
                _speak(answer, workdir)
            log.info("jarvis: %s", answer)
        log.info("tiempos: grabación %.2fs · STT %.2fs · modelo+voz %.2fs",
                 t1 - t0, t2 - t1, time.monotonic() - t2)
        turns += 1
        if not conv or turns >= conv_max:
            break
        drain = time.monotonic() + 0.3
        while time.monotonic() < drain:
            stream.read(FRAME)


def _selftest(engine, whisper: WhisperModel, workdir: Path) -> int:
    hey = workdir / "hey_jarvis.wav"
    _synth_wav("Hey Jarvis", "es-ES-AlvaroNeural", hey)
    with wave.open(str(hey), "rb") as w:
        raw = w.readframes(w.getnframes())
    audio = np.frombuffer(raw, dtype=np.int16)
    fired = False
    for i in range(0, len(audio) - FRAME + 1, FRAME):
        if engine.process(audio[i:i + FRAME]):
            fired = True
            break
    engine.reset()
    log.info("autotest activación: %s", "OK" if fired else "FALLO")
    silence = np.zeros(SAMPLE_RATE * 2, dtype=np.int16)
    false_fire = any(engine.process(silence[i:i + FRAME])
                     for i in range(0, len(silence) - FRAME + 1, FRAME))
    engine.reset()
    log.info("autotest silencio: %s", "OK (no dispara)" if not false_fire else "FALLO (disparó)")

    question = workdir / "question.wav"
    _synth_wav("¿Qué hora es en Tokio ahora mismo?", VOICE, question)
    text = _transcribe(whisper, question)
    log.info("autotest STT: %s", text or "FALLO")
    if not text:
        return 1
    answer = _respond(text)
    log.info("autotest respuesta: %s", answer or "FALLO")
    if not answer:
        return 1
    probe = _ask("Preséntese en una frase, por favor.")
    log.info("autotest modelo: %s", probe or "FALLO")
    if not probe:
        return 1
    try:
        _speak(answer, workdir)
        log.info("autotest TTS: OK (debería haber sonado)")
    except Exception as exc:
        log.warning("autotest TTS falló: %s", exc)
    return 0 if (fired and not false_fire) else 1


def _synth_wav(text: str, voice: str, out_wav: Path) -> None:
    mp3 = out_wav.with_suffix(".mp3")
    asyncio.run(edge_tts.Communicate(text, voice).save(str(mp3)))
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3), "-ar", str(SAMPLE_RATE),
         "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)],
        check=True,
    )


def _on_signal(signum, _frame) -> None:
    global _running
    _running = False
    log.info("señal %s recibida, cerrando", signum)


def _on_trigger(_signum, _frame) -> None:
    global _trigger
    _trigger = True


def _frame_watchdog() -> None:
    """Fuerza la salida si el stream deja de entregar frames.

    PortAudio puede quedarse atascado dentro de un bucle de xrun sin lanzar
    excepción; entonces `stream.read` no vuelve y el proceso queda vivo para
    siempre. Al salir, systemd reinicia el servicio con los límites del unit.
    """
    global _watchdog_abort
    while _running:
        time.sleep(5)
        if _last_frame_at and time.monotonic() - _last_frame_at > 20:
            log.warning("sin frames >20 s; reiniciando stream")
            _watchdog_abort = True
            if _current_stream is not None:
                try:
                    _current_stream.abort()
                except Exception:
                    pass


def main() -> int:
    global _beep_path, _trigger, _last_frame_at, _current_stream, _watchdog_abort
    _setup_logging()
    signal.signal(signal.SIGTERM, _on_signal)
    signal.signal(signal.SIGINT, _on_signal)
    signal.signal(signal.SIGUSR1, _on_trigger)
    _lock = _acquire_lock()

    base_tmp = Path("/tmp/opencode")
    if not base_tmp.is_dir():
        base_tmp = Path(tempfile.gettempdir())
    workdir = Path(tempfile.mkdtemp(prefix="jarvis-voice-", dir=base_tmp))
    _beep_path = workdir / "beep.wav"
    _make_beep(_beep_path)

    log.info("cargando oído (faster-whisper base)…")
    whisper = WhisperModel("base", device="cpu", compute_type="int8")
    engine = None
    if WAKE_ENABLED or "--selftest" in sys.argv:
        log.info("cargando detector «%s»…", WAKE_PHRASE)
        engine = _build_engine()

    if "--selftest" in sys.argv:
        try:
            return _selftest(engine, whisper, workdir)
        finally:
            if engine is not None:
                engine.close()

    threading.Thread(target=_warm_tts, daemon=True).start()

    if WAKE_ENABLED:
        log.info("escuchando «%s»…", WAKE_PHRASE)
    else:
        log.info("wake automático desactivado; use Super+J")
    last_wake = 0.0
    media_playing = False
    media_check_at = 0.0
    floor_hist: deque[float] = deque(maxlen=40)
    input_device = _pick_input_device()
    if input_device is not None:
        log.info("captura por dispositivo %s", input_device)
    failures = 0
    fatal = False
    _last_frame_at = time.monotonic()
    threading.Thread(target=_frame_watchdog, daemon=True).start()
    while _running and not fatal:
        try:
            with sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="int16",
                                blocksize=FRAME, device=input_device) as stream:
                _current_stream = stream
                if not stream.active:
                    raise RuntimeError("el stream de captura no quedó activo")
                failures = 0
                _last_frame_at = time.monotonic()
                while _running:
                    data, _ = stream.read(FRAME)
                    _last_frame_at = time.monotonic()
                    frame = data[:, 0]
                    floor_hist.append(_rms(frame))
                    floor = float(np.median(floor_hist)) if len(floor_hist) >= 10 else 400.0
                    now = time.monotonic()
                    if WAKE_ENABLED and now >= media_check_at:
                        was_playing = media_playing
                        media_playing = _media_playing()
                        media_check_at = now + 2.0
                        if media_playing != was_playing:
                            log.info("audio de fondo %s; wake %s",
                                     "detectado" if media_playing else "terminado",
                                     "en pausa" if media_playing else "activo")
                        if media_playing and not was_playing and engine is not None:
                            engine.reset()
                    if _trigger:
                        _trigger = False
                        log.info("activación manual (Super+J)")
                        if engine is not None:
                            engine.reset()
                        try:
                            _handle(stream, floor, engine, whisper, workdir)
                        except Exception as exc:
                            log.exception("error atendiendo la petición: %s", exc)
                        if engine is not None:
                            engine.reset()
                        if WAKE_ENABLED:
                            log.info("escuchando «%s»…", WAKE_PHRASE)
                        else:
                            log.info("listo; pulse Super+J para hablar")
                        continue
                    if WAKE_ENABLED and not media_playing and engine.process(frame):
                        now = time.monotonic()
                        if now - last_wake < WAKE_COOLDOWN:
                            continue
                        last_wake = now
                        log.info("«%s» detectado", WAKE_PHRASE)
                        if engine is not None:
                            engine.reset()
                        try:
                            _handle(stream, floor, engine, whisper, workdir)
                        except Exception as exc:
                            log.exception("error atendiendo la petición: %s", exc)
                        if engine is not None:
                            engine.reset()
                        log.info("escuchando «%s»…", WAKE_PHRASE)
        except Exception as exc:
            _current_stream = None
            if _watchdog_abort:
                _watchdog_abort = False
                failures = 0
                log.info("stream reiniciado por watchdog")
            else:
                failures += 1
                log.error("captura de audio falló (%d/5): %s", failures, exc)
                if failures >= 5:
                    fatal = True
                elif _running:
                    time.sleep(min(2 ** failures, 10))
    if engine is not None:
        engine.close()
    log.info("detenido")
    return 1 if fatal else 0


if __name__ == "__main__":
    raise SystemExit(main())
