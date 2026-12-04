#!/usr/bin/env python3
"""Comprueba qué proveedores free están vivos AHORA y con qué modelo.

Uso:
  python3 ~/.hermes/scripts/free-health.py            # tabla legible
  python3 ~/.hermes/scripts/free-health.py --json     # JSON para el plugin
  python3 ~/.hermes/scripts/free-health.py --quick    # solo el primario

No imprime claves. Prueba una llamada mínima con herramientas y mide latencia.
"""

from __future__ import annotations

import json
import os
import ssl
import sys
import time
import urllib.error
import urllib.request

HOME = os.path.expanduser("~")


def _read_env() -> dict:
    env = {}
    path = os.path.join(HOME, ".hermes", ".env")
    try:
        for line in open(path, encoding="utf-8"):
            line = line.strip()
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip().strip('"').strip("'")
    except OSError:
        pass
    return env


def _read(path: str) -> str:
    try:
        return open(os.path.expanduser(path), encoding="utf-8").read().strip()
    except OSError:
        return ""


ENV = _read_env()
OPENROUTER_KEY = ENV.get("OPENROUTER_API_KEY", "")
FREELMAPI_KEY = ENV.get("FREELMAPI_API_KEY", "") or _read("~/.freellmapi-key")

TOOLS = [{
    "type": "function",
    "function": {
        "name": "ping",
        "description": "Comprueba que el modelo puede llamar herramientas.",
        "parameters": {"type": "object", "properties": {}},
    },
}]

CANDIDATES = [
    {"name": "openrouter/ultra", "url": "https://openrouter.ai/api/v1/chat/completions",
     "key": OPENROUTER_KEY, "model": "nvidia/nemotron-3-ultra-550b-a55b:free",
     "headers": {"HTTP-Referer": "http://localhost", "X-Title": "hermes"}},
    {"name": "openrouter/supervl", "url": "https://openrouter.ai/api/v1/chat/completions",
     "key": OPENROUTER_KEY, "model": "nvidia/nemotron-3.5-super-vl:free",
     "headers": {"HTTP-Referer": "http://localhost", "X-Title": "hermes"}},
    {"name": "freellmapi/fusion", "url": "http://127.0.0.1:3001/v1/chat/completions",
     "key": FREELMAPI_KEY, "model": "fusion", "headers": {}},
    {"name": "bonsai/local", "url": "http://127.0.0.1:8004/v1/chat/completions",
     "key": "sk-local", "model": "bonsai-9b", "headers": {}},
]


def probe(c: dict, timeout: float = 40.0) -> dict:
    if not c.get("key"):
        return {"name": c["name"], "model": c["model"], "ok": False, "status": None,
                "error": "sin clave", "latency": None, "tools": False}
    body = json.dumps({
        "model": c["model"],
        "messages": [{"role": "user", "content": "Responde solo: OK"}],
        "tools": TOOLS, "tool_choice": "auto", "max_tokens": 64,
    }).encode()
    headers = {"Content-Type": "application/json", "Authorization": f"Bearer {c['key']}"}
    headers.update(c.get("headers") or {})
    req = urllib.request.Request(c["url"], data=body, headers=headers)
    started = time.time()
    ctx = ssl._create_unverified_context() if c["url"].startswith("https") else None
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as r:
            raw = r.read().decode("utf-8", "replace")
            data = json.loads(raw)
            msg = (data.get("choices") or [{}])[0].get("message") or {}
            return {
                "name": c["name"], "model": c["model"], "ok": True, "status": r.status,
                "error": None, "latency": round(time.time() - started, 2),
                "tools": bool(msg.get("tool_calls")),
            }
    except urllib.error.HTTPError as e:
        return {"name": c["name"], "model": c["model"], "ok": False, "status": e.code,
                "error": e.read().decode("utf-8", "replace")[:180],
                "latency": round(time.time() - started, 2), "tools": False}
    except Exception as e:  # noqa: BLE001
        return {"name": c["name"], "model": c["model"], "ok": False, "status": None,
                "error": f"{type(e).__name__}: {e}"[:180],
                "latency": round(time.time() - started, 2), "tools": False}


def main() -> int:
    quick = "--quick" in sys.argv
    candidates = CANDIDATES[:1] if quick else CANDIDATES
    results = [probe(c) for c in candidates]
    if "--json" in sys.argv:
        print(json.dumps({"checked_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                          "results": results}, ensure_ascii=False, indent=2))
        return 0
    print(f"Proveedores free — {time.strftime('%Y-%m-%d %H:%M:%S')}\n")
    print(f"{'PROVEEDOR':<20} {'ESTADO':<9} {'LAT':>6}  {'TOOLS':<5} MODELO")
    print("-" * 92)
    for r in results:
        state = "VIVO" if r["ok"] else f"CAIDO({r['status']})" if r["status"] else "CAIDO"
        lat = f"{r['latency']}s" if r["latency"] is not None else "-"
        tools = "si" if r["tools"] else "no"
        print(f"{r['name']:<20} {state:<9} {lat:>6}  {tools:<5} {r['model']}")
        if not r["ok"] and r.get("error"):
            print(f"    -> {r['error']}")
    alive = [r["name"] for r in results if r["ok"]]
    print("\nVivos:", ", ".join(alive) if alive else "ninguno")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
