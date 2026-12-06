#!/usr/bin/env python3
"""Puente JARVIS: el celular como micrófono y altavoz del PC.

- Push-to-talk: el navegador graba un audio y lo manda a POST /ask.
- Manos libres: el navegador manda PCM por WebSocket; el PC detecta «jarvis»
  con Vosk y responde con la misma voz (Piper) y el mismo cerebro (router
  free-auto) que el JARVIS de escritorio.

No instala nada: reutiliza ~/.hermes/scripts/jarvis-voice.py y sus motores.
Se sirve solo en 127.0.0.1; el celular llega por `adb reverse` (localhost).
"""

from __future__ import annotations

import asyncio
import base64
import hmac
import importlib.util
import io
import json
import logging
import os
import secrets
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from contextlib import asynccontextmanager
from pathlib import Path

import av
import numpy as np
from fastapi import FastAPI, File, Request, UploadFile, WebSocket
from fastapi.responses import HTMLResponse, JSONResponse

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
VOICE_SCRIPT = HERMES_HOME / "scripts" / "jarvis-voice.py"
HTML_FILE = HERMES_HOME / "scripts" / "jarvis-bridge.html"
HOST = os.environ.get("JARVIS_BRIDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("JARVIS_BRIDGE_PORT", "3020"))
SAMPLE_RATE = 16000
FRAME = 1280

BASE_TMP = Path("/tmp/opencode")
if not BASE_TMP.is_dir():
    BASE_TMP = Path(tempfile.gettempdir())
WORKDIR = Path(tempfile.mkdtemp(prefix="jarvis-bridge-", dir=BASE_TMP))

log = logging.getLogger("jarvis-bridge")


def _setup_logging() -> None:
    log.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    stream = logging.StreamHandler(sys.stderr)
    stream.setFormatter(fmt)
    log.addHandler(stream)
    logdir = HERMES_HOME / "logs"
    logdir.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(logdir / "jarvis-bridge.log", encoding="utf-8")
    fh.setFormatter(fmt)
    log.addHandler(fh)


def _load_voice():
    spec = importlib.util.spec_from_file_location("jarvis_voice_bridge", VOICE_SCRIPT)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"no encuentro {VOICE_SCRIPT}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


_setup_logging()
jv = _load_voice()

TOKEN_FILE = HERMES_HOME / "jarvis-bridge.token"


def _load_token() -> str:
    try:
        tok = TOKEN_FILE.read_text(encoding="utf-8").strip()
        if tok:
            return tok
    except OSError:
        pass
    tok = secrets.token_urlsafe(24)
    TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
    TOKEN_FILE.write_text(tok + "\n", encoding="utf-8")
    try:
        TOKEN_FILE.chmod(0o600)
    except OSError:
        pass
    return tok


_TOKEN = _load_token()


def _token_ok(value: str | None) -> bool:
    return bool(value) and hmac.compare_digest(value, _TOKEN)


def _request_ok(request: Request) -> bool:
    return _token_ok(request.query_params.get("k")) or _token_ok(
        request.cookies.get("jarvis_token")
    )

_whisper = None
_whisper_lock = threading.Lock()
_tts_lock = threading.Lock()
_history: list[dict] = []
_history_lock = threading.Lock()


def _get_whisper():
    global _whisper
    if _whisper is None:
        with _whisper_lock:
            if _whisper is None:
                log.info("cargando oído (faster-whisper base)…")
                _whisper = jv.WhisperModel("base", device="cpu", compute_type="int8")
                log.info("oído listo")
    return _whisper


def _warm() -> None:
    try:
        _get_whisper()
    except Exception as exc:
        log.warning("no pude precargar el oído: %s", exc)
    try:
        jv._ensure_tts()
        log.info("voz lista")
    except Exception as exc:
        log.warning("no pude precargar la voz: %s", exc)


def _pcm_to_wav(pcm: np.ndarray) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(np.ascontiguousarray(pcm, dtype="<i2").tobytes())
    return buf.getvalue()


def _decode_to_pcm16(data: bytes) -> np.ndarray:
    """webm/opus/ogg/mp4/wav -> int16 mono 16 kHz, sin archivos temporales."""
    try:
        with av.open(io.BytesIO(data)) as container:
            stream = next((s for s in container.streams if s.type == "audio"), None)
            if stream is None:
                raise RuntimeError("el archivo no tiene pista de audio")
            rs = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
            parts = []
            for frame in container.decode(stream):
                for out in rs.resample(frame):
                    parts.append(out.to_ndarray().reshape(-1))
            for out in rs.resample(None):
                parts.append(out.to_ndarray().reshape(-1))
        if not parts:
            raise RuntimeError("audio vacío")
        return np.concatenate(parts).astype("<i2", copy=False)
    except Exception as exc:
        log.warning("PyAV no pudo decodificar (%s); pruebo ffmpeg", exc)
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0",
         "-f", "s16le", "-ac", "1", "-ar", str(SAMPLE_RATE), "pipe:1"],
        input=data, capture_output=True, timeout=90,
    )
    if proc.returncode != 0 or not proc.stdout:
        err = proc.stderr.decode("utf-8", "replace").strip()[-300:]
        raise RuntimeError("no pude decodificar el audio" + (f": {err}" if err else ""))
    return np.frombuffer(proc.stdout, dtype="<i2").copy()


def _transcribe_pcm(pcm: np.ndarray) -> str:
    if pcm.size < int(0.2 * SAMPLE_RATE):
        return ""
    fd, name = tempfile.mkstemp(prefix="voz-", suffix=".wav", dir=WORKDIR)
    os.close(fd)
    path = Path(name)
    try:
        path.write_bytes(_pcm_to_wav(pcm))
        model = _get_whisper()
        with _whisper_lock:
            return jv._transcribe(model, path)
    finally:
        path.unlink(missing_ok=True)


def _remember(user: str, assistant: str) -> None:
    with _history_lock:
        _history.extend([
            {"role": "user", "content": user},
            {"role": "assistant", "content": assistant},
        ])
        del _history[:-8]


def _answer(text: str) -> str:
    fixed = jv._deterministic_answer(text)
    if fixed:
        _remember(text, fixed)
        return fixed
    system = f"{jv.SYSTEM_PROMPT}\n\nFecha y hora actuales en el equipo: {jv._now_text()}."
    with _history_lock:
        messages = [{"role": "system", "content": system}]
        messages.extend(_history[-8:])
        messages.append({"role": "user", "content": text})
    payload = {
        "model": jv.MODEL,
        "messages": messages,
        "max_tokens": 300,
        "temperature": 0.4,
    }
    req = urllib.request.Request(
        f"{jv.BASE_URL}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers=jv._req_headers(),
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    content = (data["choices"][0]["message"] or {}).get("content")
    if not content:
        raise RuntimeError("respuesta vacía del modelo")
    answer = str(content).strip()
    _remember(text, answer)
    return answer


def _synth(text: str) -> bytes | None:
    clean = jv._clean_for_speech(text)
    if not clean:
        return None
    fd, name = tempfile.mkstemp(prefix="voz-", suffix=".wav", dir=WORKDIR)
    os.close(fd)
    out = Path(name)
    mp3 = out.with_suffix(".mp3")
    edge_wav = out.with_suffix(".edge.wav")
    try:
        try:
            with _tts_lock:
                jv._synth_wav_local(clean, out)
            return out.read_bytes()
        except Exception as exc:
            log.warning("voz local falló (%s); intento Edge", exc)
        try:
            asyncio.run(
                jv.edge_tts.Communicate(
                    clean, jv.VOICE, rate=jv.RATE, pitch=jv.PITCH
                ).save(str(mp3))
            )
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp3),
                 "-ar", str(SAMPLE_RATE), "-ac", "1", "-c:a", "pcm_s16le", str(edge_wav)],
                check=True,
            )
            return edge_wav.read_bytes()
        except Exception as exc:
            log.warning("voz Edge también falló: %s", exc)
            return None
    finally:
        for p in (out, mp3, edge_wav):
            try:
                p.unlink()
            except OSError:
                pass


@asynccontextmanager
async def lifespan(_app):
    threading.Thread(target=_warm, daemon=True).start()
    yield


app = FastAPI(title="JARVIS Bridge", lifespan=lifespan)


@app.get("/health")
def health(request: Request):
    if not _request_ok(request):
        return JSONResponse({"error": "no autorizado"}, status_code=403)
    return {
        "ok": True,
        "model": jv.MODEL,
        "base_url": jv.BASE_URL,
        "tts": str(jv.TTS_DIR),
        "rate": SAMPLE_RATE,
    }


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    key = request.query_params.get("k")
    cookie = request.cookies.get("jarvis_token")
    if not (_token_ok(key) or _token_ok(cookie)):
        return HTMLResponse(
            "<h1>403</h1><p>Falta la clave. Abra el enlace que imprime "
            "<code>phone bridge</code>.</p>",
            status_code=403,
        )
    resp = HTMLResponse(HTML_FILE.read_text(encoding="utf-8"))
    if _token_ok(key):
        resp.set_cookie(
            "jarvis_token", _TOKEN, max_age=31536000, httponly=True,
            secure=True, samesite="lax",
        )
    return resp


@app.post("/ask")
async def ask(request: Request, audio: UploadFile = File(...)):
    if not _request_ok(request):
        return JSONResponse({"error": "no autorizado"}, status_code=403)
    data = await audio.read()
    if not data:
        return JSONResponse({"error": "No llegó audio."}, status_code=400)
    t0 = time.monotonic()
    try:
        pcm = await asyncio.to_thread(_decode_to_pcm16, data)
        text = await asyncio.to_thread(_transcribe_pcm, pcm)
        if not text:
            return JSONResponse({"error": "No se entendió el audio."}, status_code=422)
        answer = await asyncio.to_thread(_answer, text)
        wav = await asyncio.to_thread(_synth, answer)
    except Exception as exc:
        log.exception("fallo en /ask")
        return JSONResponse({"error": str(exc)}, status_code=502)
    log.info("PTT: usted=%r jarvis=%r", text, answer)
    return {
        "text": text,
        "answer": answer,
        "audio": base64.b64encode(wav).decode("ascii") if wav else None,
        "ms": int((time.monotonic() - t0) * 1000),
    }


@app.post("/ask-text")
async def ask_text(request: Request, payload: dict):
    if not _request_ok(request):
        return JSONResponse({"error": "no autorizado"}, status_code=403)
    text = str((payload or {}).get("text", "")).strip()
    if not text:
        return JSONResponse({"error": "Escriba una pregunta."}, status_code=400)
    t0 = time.monotonic()
    try:
        answer = await asyncio.to_thread(_answer, text)
        wav = await asyncio.to_thread(_synth, answer)
    except Exception as exc:
        log.exception("fallo en /ask-text")
        return JSONResponse({"error": str(exc)}, status_code=502)
    log.info("texto: usted=%r jarvis=%r", text, answer)
    return {
        "text": text,
        "answer": answer,
        "audio": base64.b64encode(wav).decode("ascii") if wav else None,
        "ms": int((time.monotonic() - t0) * 1000),
    }


class WakeSession:
    """Detecta «jarvis», graba la orden, la responde y la devuelve por WS."""

    def __init__(self, ws: WebSocket, rate: int):
        self.ws = ws
        self.rate = rate
        self.engine = None
        self.resampler = None
        if rate != SAMPLE_RATE:
            self.resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
        self.pending = np.zeros(0, dtype="<i2")
        self.state = "listening"
        self.cooldown_until = 0.0
        self.buf: list[np.ndarray] = []
        self.onset = False
        self.silence = 0
        self.deadline = 0.0
        self.floor: list[float] = []
        self.base = 400.0

    async def run(self):
        self.engine = await asyncio.to_thread(jv._VoskWake)
        await self.send({"type": "status", "state": "listening"})
        while True:
            msg = await self.ws.receive()
            if msg["type"] == "websocket.disconnect":
                break
            data = msg.get("bytes")
            if data:
                if self.state == "cooldown" and time.monotonic() < self.cooldown_until:
                    continue
                pcm = self._to16k(data)
                if pcm is not None and pcm.size:
                    await self._feed(pcm)
                continue
            text = msg.get("text")
            if text:
                try:
                    obj = json.loads(text)
                except Exception:
                    continue
                if obj.get("type") == "reset" and self.engine is not None:
                    self.engine.reset()

    def _to16k(self, raw: bytes) -> np.ndarray | None:
        arr = np.frombuffer(raw, dtype="<i2")
        if arr.size == 0:
            return None
        if self.rate == SAMPLE_RATE:
            return arr
        frame = av.AudioFrame(format="s16", layout="mono", samples=arr.size)
        frame.sample_rate = self.rate
        frame.planes[0].update(arr.tobytes())
        parts = [out.to_ndarray().reshape(-1) for out in self.resampler.resample(frame)]
        if not parts:
            return None
        return np.concatenate(parts)

    async def _feed(self, pcm: np.ndarray):
        self.pending = np.concatenate([self.pending, pcm]) if self.pending.size else pcm
        while self.pending.size >= FRAME:
            frame = self.pending[:FRAME]
            self.pending = self.pending[FRAME:]
            await self._on_frame(frame)

    async def _on_frame(self, frame: np.ndarray):
        now = time.monotonic()
        if self.state == "cooldown":
            if now >= self.cooldown_until:
                self.state = "listening"
                if self.engine is not None:
                    self.engine.reset()
                await self.send({"type": "status", "state": "listening"})
            return
        rms = float(np.sqrt(np.mean(frame.astype(np.float64) ** 2)))
        if self.state == "listening":
            self.floor.append(rms)
            if len(self.floor) > 40:
                self.floor.pop(0)
        if len(self.floor) >= 10:
            self.base = float(np.median(self.floor))
        if self.state == "listening":
            if self.engine is not None and self.engine.process(frame):
                self.engine.reset()
                self.state = "await_speech"
                self.buf = []
                self.onset = False
                self.silence = 0
                self.deadline = now + 6.0
                await self.send({"type": "wake"})
            return
        if self.state == "await_speech":
            self.buf.append(frame.copy())
            if rms > max(self.base * 2.0, 500.0):
                self.onset = True
                self.state = "capturing"
            elif now > self.deadline:
                await self.send({"type": "status", "state": "listening"})
                self.state = "cooldown"
                self.cooldown_until = now + 0.5
            return
        if self.state == "capturing":
            self.buf.append(frame.copy())
            if rms < max(self.base * 1.5, 350.0):
                self.silence += 1
            else:
                self.silence = 0
            if self.silence >= int(0.8 * SAMPLE_RATE / FRAME) or len(self.buf) >= int(15 * SAMPLE_RATE / FRAME):
                await self._finalize()

    async def _finalize(self):
        pcm = np.concatenate(self.buf) if self.buf else np.zeros(0, dtype="<i2")
        self.buf = []
        self.pending = np.zeros(0, dtype="<i2")
        self.state = "cooldown"
        self.cooldown_until = time.monotonic() + 1.5
        await self.send({"type": "processing"})
        if pcm.size < int(0.3 * SAMPLE_RATE):
            await self.send({"type": "status", "state": "listening"})
            return
        try:
            text = await asyncio.to_thread(_transcribe_pcm, pcm)
            if not text:
                await self.send({"type": "error", "message": "No se entendió el audio."})
                return
            await self.send({"type": "transcript", "text": text})
            answer = await asyncio.to_thread(_answer, text)
            wav = await asyncio.to_thread(_synth, answer)
            log.info("manos libres: usted=%r jarvis=%r", text, answer)
            await self.send({
                "type": "answer",
                "text": answer,
                "audio": base64.b64encode(wav).decode("ascii") if wav else None,
            })
        except Exception as exc:
            log.exception("fallo procesando la voz")
            await self.send({"type": "error", "message": str(exc)})
        finally:
            if self.engine is not None:
                self.engine.reset()
            self.state = "cooldown"
            self.cooldown_until = time.monotonic() + 1.5

    async def send(self, obj: dict):
        try:
            await self.ws.send_text(json.dumps(obj, ensure_ascii=False))
        except Exception:
            pass

    def close(self):
        if self.engine is not None:
            try:
                self.engine.close()
            except Exception:
                pass


@app.websocket("/ws")
async def ws_endpoint(websocket: WebSocket, rate: int = SAMPLE_RATE):
    if not (
        _token_ok(websocket.query_params.get("k"))
        or _token_ok(websocket.cookies.get("jarvis_token"))
    ):
        await websocket.close(code=1008)
        return
    await websocket.accept()
    session = WakeSession(websocket, rate)
    try:
        await session.run()
    except Exception:
        log.exception("sesión de manos libres terminó con error")
    finally:
        session.close()


if __name__ == "__main__":
    import uvicorn

    ssl_cert = os.environ.get("JARVIS_TLS_CERT", "")
    ssl_key = os.environ.get("JARVIS_TLS_KEY", "")
    kwargs = {}
    if ssl_cert and ssl_key:
        kwargs["ssl_certfile"] = ssl_cert
        kwargs["ssl_keyfile"] = ssl_key
    log.info("JARVIS bridge en %s:%s%s", HOST, PORT, " (TLS)" if kwargs else "")
    uvicorn.run(app, host=HOST, port=PORT, log_level="info", **kwargs)
