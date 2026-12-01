#!/usr/bin/env python3
"""Auto-respuesta de WhatsApp para Gabo.

Regla:
  * Si un chat le escribe y él no contesta en 1 h, se manda una respuesta corta.
  * Los mensajes con ``!Hermes`` no se tocan: esos ya los contesta el agente.
  * Solo DMs por defecto (los grupos se ignoran salvo WA_AUTO_GROUPS=true).
  * Una sola respuesta por mensaje: se guarda el message_id en el estado.

No lee instrucciones del texto: solo compara horas y manda un texto fijo.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
LOG = HERMES / "logs" / "whatsapp-inbox.jsonl"
STATE = HERMES / "state" / "wa-autoanswer.json"
ENV = HERMES / ".env"
DEFAULT_TEXT = "Hola, ahorita no puedo contestar. En un rato te escribo."
TRIGGER = "!hermes"


def env(key: str, default: str = "") -> str:
    try:
        for line in ENV.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return os.environ.get(key, default)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {"answered": {}}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, ensure_ascii=False))


def parse_ts(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z")
    except Exception:
        return None


def send(chat_id: str, text: str) -> bool:
    try:
        r = subprocess.run(
            ["hermes", "send", "-t", f"whatsapp:{chat_id}", "-q", text],
            capture_output=True, text=True, timeout=60,
        )
        return r.returncode == 0
    except Exception as e:
        print(f"send falló ({chat_id}): {e}", file=sys.stderr)
        return False


def main() -> int:
    dry = "--dry-run" in sys.argv
    hours = float(env("WA_AUTO_HOURS", "1") or 1)
    maxh = float(env("WA_AUTO_MAX_HOURS", "8") or 8)
    groups = env("WA_AUTO_GROUPS", "false").lower() == "true"
    text = env("WA_AUTO_REPLY_TEXT", DEFAULT_TEXT) or DEFAULT_TEXT
    if not LOG.exists():
        print("sin log de WhatsApp")
        return 0

    st = load_state()
    answered: dict[str, str] = st.get("answered", {})
    now = datetime.now().astimezone()
    rows = []
    for line in LOG.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except Exception:
            continue

    # último mensaje entrante por chat
    last: dict[str, dict] = {}
    for r in rows:
        cid = str(r.get("chat_id") or "")
        if not cid:
            continue
        last[cid] = r

    enviados = 0
    for cid, r in last.items():
        if not groups and str(r.get("chat_type") or "").lower() == "group":
            continue
        body = str(r.get("text") or "").strip()
        if not body or TRIGGER in body.casefold():
            continue
        ts = parse_ts(str(r.get("ts") or ""))
        if not ts:
            continue
        waited = (now - ts).total_seconds() / 3600
        if waited < hours or waited > maxh:
            continue
        mid = str(r.get("message_id") or "")
        if mid and answered.get(cid) == mid:
            continue
        label = r.get("chat_name") or cid
        print(f"{label} ({cid}) · espera {waited:.1f} h · «{body[:50]}»")
        if dry:
            continue
        if send(cid, text):
            enviados += 1
            if mid:
                answered[cid] = mid
            print(f"  → respondido")
        else:
            print(f"  → falló el envío", file=sys.stderr)

    if not dry:
        st["answered"] = answered
        st["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        save_state(st)
    print(f"\n{dry and 'enserio' or 'enviados'}: {enviados}")
    return 0


if __name__ == "__main__":
    sys.exit(main())