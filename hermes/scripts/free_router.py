#!/usr/bin/env python3
"""free_router: router local OpenAI-compatible sobre los modelos free de OpenRouter.

Expone ``free-auto`` en http://127.0.0.1:3010/v1 y, por cada petición, elige el
primer modelo free sano de una lista ordenada. Si un modelo devuelve 429/5xx o
agota el tiempo, lo pone en cuarentena y prueba el siguiente. Conserva el último
modelo que funcionó durante 120 s para no cambiar de modelo en cada turno.

No guarda prompts ni respuestas. Solo escribe decisiones de ruteo en el log.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import signal
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HOME = Path.home()
HERMES = Path(os.environ.get("HERMES_HOME") or (HOME / ".hermes"))
ENV_PATH = HERMES / ".env"
LOG_PATH = HERMES / "logs" / "free-router.log"
STATE_PATH = HERMES / "state" / "free-router-state.json"

HOST = os.environ.get("FREE_ROUTER_HOST", "127.0.0.1")
PORT = int(os.environ.get("FREE_ROUTER_PORT", "3010"))
UPSTREAM = "https://openrouter.ai/api/v1/chat/completions"
MODELS_URL = "https://openrouter.ai/api/v1/models"
REQUEST_TIMEOUT = float(os.environ.get("FREE_ROUTER_TIMEOUT", "300"))
STICKY_SECONDS = float(os.environ.get("FREE_ROUTER_STICKY", "120"))

DEFAULT_MODELS = [
    "baidu/ernie-5.5-flash-preview:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "nvidia/nemotron-3.5-super-vl:free",
    "nvidia/nemotron-3.5-lightning:free",
    "particle-ai/particle-1:free",
    "google/gemma-4-31b-it:free",
]
MODELS = [m.strip() for m in os.environ.get("FREE_ROUTER_MODELS", "").split(",") if m.strip()] or DEFAULT_MODELS
MODELS = list(dict.fromkeys(MODELS))

_lock = threading.Lock()
_state = {
    m: {"cooldown_until": 0.0, "failures": 0, "last_ok": 0.0, "last_latency": None}
    for m in MODELS
}
_last_good = None
_last_good_at = 0.0

log = logging.getLogger("free-router")


def _read_env() -> dict:
    env = {}
    try:
        for line in ENV_PATH.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return env


def _openrouter_key() -> str:
    env = _read_env()
    return os.environ.get("OPENROUTER_API_KEY") or env.get("OPENROUTER_API_KEY", "")


def _router_key() -> str:
    env = _read_env()
    return os.environ.get("FREE_ROUTER_KEY") or env.get("FREE_ROUTER_KEY", "")


def _setup_logging() -> None:
    LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    try:
        if LOG_PATH.exists() and LOG_PATH.stat().st_size > 5 * 1024 * 1024:
            LOG_PATH.replace(LOG_PATH.with_suffix(".log.1"))
    except OSError:
        pass
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    fh = logging.FileHandler(LOG_PATH, encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stderr)
    sh.setFormatter(fmt)
    log.setLevel(logging.INFO)
    log.addHandler(fh)
    log.addHandler(sh)


def _cooldown_seconds(status: int | None) -> float:
    if status == 429:
        return 90.0
    if status and 500 <= status < 600:
        return 45.0
    if status is None:
        return 45.0
    return 0.0


def _cool(model: str, status: int | None, detail: str) -> None:
    secs = _cooldown_seconds(status)
    with _lock:
        st = _state.setdefault(model, {"cooldown_until": 0.0, "failures": 0, "last_ok": 0.0, "last_latency": None})
        st["failures"] += 1
        if secs:
            st["cooldown_until"] = time.time() + secs
    log.warning("fallo %s status=%s cooldown=%.0fs %s", model, status, secs, detail[:180])


def _ok(model: str, latency: float) -> None:
    global _last_good, _last_good_at
    with _lock:
        st = _state.setdefault(model, {"cooldown_until": 0.0, "failures": 0, "last_ok": 0.0, "last_latency": None})
        st["failures"] = 0
        st["cooldown_until"] = 0.0
        st["last_ok"] = time.time()
        st["last_latency"] = round(latency, 3)
        _last_good = model
        _last_good_at = time.time()


def _cooling(model: str, now: float) -> bool:
    with _lock:
        return _state.get(model, {}).get("cooldown_until", 0.0) > now


def _order(preferred: str | None = None) -> list[str]:
    now = time.time()
    out: list[str] = []
    if preferred and preferred in MODELS and not _cooling(preferred, now):
        out.append(preferred)
    if _last_good and _last_good not in out and not _cooling(_last_good, now):
        out.append(_last_good)
    for m in MODELS:
        if m not in out and not _cooling(m, now):
            out.append(m)
    if not out:
        out = sorted(MODELS, key=lambda m: _state.get(m, {}).get("cooldown_until", 0.0))
    return out


def _snapshot() -> dict:
    now = time.time()
    with _lock:
        models = []
        for m in MODELS:
            st = _state.get(m, {})
            models.append({
                "model": m,
                "cooling": st.get("cooldown_until", 0.0) > now,
                "cooldown_left_s": max(0.0, round(st.get("cooldown_until", 0.0) - now, 1)),
                "failures": st.get("failures", 0),
                "last_ok": st.get("last_ok", 0.0) or None,
                "last_latency_s": st.get("last_latency"),
            })
        return {
            "ok": True,
            "last_good": _last_good,
            "last_good_age_s": round(now - _last_good_at, 1) if _last_good else None,
            "openrouter_key": bool(_openrouter_key()),
            "router_key": bool(_router_key()),
            "models": models,
        }


def _upstream_call(payload: dict, model: str, stream: bool):
    key = _openrouter_key()
    if not key:
        raise RuntimeError("falta OPENROUTER_API_KEY")
    body = dict(payload)
    body["model"] = model
    data = json.dumps(body).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream" if stream else "application/json",
        "HTTP-Referer": "http://localhost",
        "X-Title": "hermes-free-router",
    }
    req = urllib.request.Request(UPSTREAM, data=data, headers=headers, method="POST")
    return urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "hermes-free-router/1.0"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        log.info("http %s - %s", self.address_string(), fmt % args)

    def _send_json(self, code: int, obj: dict, extra: dict | None = None) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        expected = _router_key()
        if not expected:
            return True
        got = self.headers.get("Authorization", "")
        if got.lower().startswith("bearer "):
            got = got[7:].strip()
        else:
            got = self.headers.get("x-api-key", "").strip()
        return bool(got) and hmac.compare_digest(got, expected)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") in ("/health", "/v1/health"):
            self._send_json(200, _snapshot())
            return
        if self.path.rstrip("/") == "/v1/models":
            if not self._authorized():
                self._send_json(401, {"error": {"message": "Authentication required", "type": "authentication_error"}})
                return
            data = [{
                "id": "free-auto",
                "object": "model",
                "created": int(time.time()),
                "owned_by": "hermes-free-router",
            }]
            for m in MODELS:
                data.append({"id": m, "object": "model", "created": int(time.time()), "owned_by": "openrouter"})
            self._send_json(200, {"object": "list", "data": data})
            return
        if self.path.rstrip("/") in ("", "/"):
            self._send_json(200, {"service": "hermes-free-router", "model": "free-auto", "models": MODELS})
            return
        self._send_json(404, {"error": {"message": "not found", "type": "invalid_request_error"}})

    def do_POST(self) -> None:  # noqa: N802
        try:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b""
        except Exception:  # noqa: BLE001
            raw = b""
        if self.path.rstrip("/") not in ("/v1/chat/completions", "/chat/completions"):
            self._send_json(404, {"error": {"message": "not found", "type": "invalid_request_error"}})
            return
        if not self._authorized():
            self._send_json(401, {"error": {"message": "Authentication required", "type": "authentication_error"}})
            return
        try:
            payload = json.loads(raw or b"{}")
        except Exception as exc:  # noqa: BLE001
            self._send_json(400, {"error": {"message": f"JSON inválido: {exc}", "type": "invalid_request_error"}})
            return

        requested = str(payload.get("model") or "free-auto")
        stream = bool(payload.get("stream"))
        preferred = requested if requested in MODELS else None
        candidates = _order(preferred)
        errors: list[str] = []

        for model in candidates:
            started = time.time()
            try:
                resp = _upstream_call(payload, model, stream)
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", "replace")
                except Exception:
                    pass
                _cool(model, exc.code, detail or str(exc))
                errors.append(f"{model}: HTTP {exc.code}")
                continue
            except Exception as exc:  # noqa: BLE001
                _cool(model, None, f"{type(exc).__name__}: {exc}")
                errors.append(f"{model}: {type(exc).__name__}")
                continue

            try:
                if stream:
                    self._relay_stream(resp, model)
                    _ok(model, time.time() - started)
                    return
                data = resp.read()
                try:
                    parsed = json.loads(data)
                except Exception:
                    parsed = None
                if isinstance(parsed, dict) and parsed.get("error") and not parsed.get("choices"):
                    _cool(model, None, str(parsed.get("error"))[:180])
                    errors.append(f"{model}: error en cuerpo")
                    continue
                _ok(model, time.time() - started)
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("X-Routed-Via", model)
                self.end_headers()
                self.wfile.write(data)
                return
            except (BrokenPipeError, ConnectionResetError):
                log.info("cliente desconectado durante %s", model)
                return
            except Exception as exc:  # noqa: BLE001
                _cool(model, None, f"relay: {exc}")
                errors.append(f"{model}: relay {type(exc).__name__}")
                continue
            finally:
                try:
                    resp.close()
                except Exception:
                    pass

        log.error("sin modelo sano. intentos=%s", "; ".join(errors))
        self._send_json(429, {
            "error": {
                "message": "Todos los modelos free están limitados o caídos ahora: " + "; ".join(errors[:6]),
                "type": "rate_limit_error",
                "code": "all_free_models_unavailable",
            }
        }, {"Retry-After": "60"})

    def _relay_stream(self, resp, model: str) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("X-Routed-Via", model)
        self.end_headers()
        try:
            while True:
                chunk = resp.read(4096)
                if not chunk:
                    break
                self.wfile.write(f"{len(chunk):X}\r\n".encode("ascii") + chunk + b"\r\n")
                self.wfile.flush()
            self.wfile.write(b"0\r\n\r\n")
            self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError):
            log.info("cliente cortó el stream de %s", model)
            raise


def main() -> int:
    _setup_logging()
    if not _openrouter_key():
        log.error("falta OPENROUTER_API_KEY en %s", ENV_PATH)
        return 2
    if not _router_key():
        log.warning("FREE_ROUTER_KEY vacío: el router acepta cualquier clave local")
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    server.daemon_threads = True
    log.info("free-router escuchando en http://%s:%d/v1 (modelo free-auto)", HOST, PORT)
    log.info("orden: %s", ", ".join(MODELS))

    def _stop(_sig, _frame):
        log.info("deteniendo free-router")
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    try:
        server.serve_forever(poll_interval=0.5)
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
