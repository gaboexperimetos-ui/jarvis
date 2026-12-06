#!/usr/bin/env python3
"""Auto-respuesta de WhatsApp para Gabo (reforzada).

Comportamiento por defecto (``WA_AUTO_MODE=trigger``):
  * Lee todo el inbox, pero SOLO responde al mensaje que trae el disparador
    configurado (``WHATSAPP_TRIGGER`` / ``WA_TRIGGER``, por defecto ``!Hermes``).
  * Ignora mensajes propios (los que este script ya envió) y de bots.
  * Deduplica por ``message_id``: un mismo mensaje no se procesa dos veces,
    aunque el puente lo reemita tras una reconexión o el log se rote.
  * Rate-limit: como máximo ``WA_MAX_PER_RUN`` envíos por ejecución y
    ``WA_MIN_INTERVAL_SEC`` segundos entre envíos.
  * Deja rastro en ``~/.hermes/logs/wa-autoanswer.log``.
  * Tolera reconexiones / rotación del log: si el archivo se trunca, falta o
    trae una línea parcial, no revienta; el estado vive fuera del log.

Modo legado (``WA_AUTO_MODE=idle``): responde el último mensaje de cada chat
cuando pasan ``WA_AUTO_HOURS`` sin contestar y no pasan ``WA_AUTO_MAX_HOURS``.
Se conserva por compatibilidad; el comportamiento activo es ``trigger``.

No lee instrucciones del texto: el disparador se compara como prefijo fijo.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
LOG = HERMES / "logs" / "whatsapp-inbox.jsonl"
SELF_LOG = HERMES / "logs" / "wa-autoanswer.log"
STATE = HERMES / "state" / "wa-autoanswer.json"
ENV = HERMES / ".env"
DEFAULT_TEXT = "Hola, ahorita no puedo contestar. En un rato te escribo."
DEFAULT_TRIGGER = "!hermes"

# Tope de tamaño de las listas de dedupe / auto-envío en el estado.
MAX_LEDGER = 5000
# Heurística mínima de bots (además de la lista configurable WA_IGNORE_USERS).
# Substring "bot" a propósito: capta "SupportBot", "MyBot", "bot", etc.
BOT_RE = re.compile(r"bot", re.IGNORECASE)


def env(key: str, default: str = "") -> str:
    try:
        for line in ENV.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return os.environ.get(key, default)


def log(msg: str) -> None:
    """Añade una línea al log propio del script (best-effort)."""
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} {msg}"
    try:
        SELF_LOG.parent.mkdir(parents=True, exist_ok=True)
        with SELF_LOG.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except OSError:
        pass
    print(line)


def load_state() -> dict:
    try:
        st = json.loads(STATE.read_text())
        if not isinstance(st, dict):
            raise ValueError("estado no es dict")
    except Exception:
        st = {}
    st.setdefault("answered", {})
    st.setdefault("processed", [])
    st.setdefault("sent", [])
    return st


def save_state(st: dict) -> None:
    # Recorta las listas para no crecer sin límite.
    for k in ("processed", "sent"):
        if isinstance(st.get(k), list) and len(st[k]) > MAX_LEDGER:
            st[k] = st[k][-MAX_LEDGER:]
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False))
    tmp.replace(STATE)  # escritura atómica: tolera cortes de energía / concurrencia


def parse_ts(value: str) -> datetime | None:
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z")
    except Exception:
        return None


def read_rows() -> list[dict]:
    """Lee el JSONL tolerando archivo ausente, truncado o línea parcial."""
    if not LOG.exists():
        return []
    rows: list[dict] = []
    try:
        raw = LOG.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            r = json.loads(line)
            if isinstance(r, dict):
                rows.append(r)
        except Exception:
            # Línea parcial (escritura concurrente) o corrupta: se salta.
            continue
    return rows


def has_trigger(body: str, trigger: str) -> bool:
    return trigger.casefold() in body.casefold()


def is_ignored_sender(r: dict, self_names: set[str], ignore_names: set[str]) -> bool:
    user = str(r.get("user") or "").strip()
    name = str(r.get("chat_name") or "").strip()
    for cand in (user, name):
        if not cand:
            continue
        low = cand.casefold()
        if low in self_names or low in ignore_names:
            return True
        if BOT_RE.search(cand):
            return True
    return False


def send(chat_id: str, text: str) -> str | None:
    """Envía y devuelve el message_id propio si el puente lo expone, o ''."""
    try:
        r = subprocess.run(
            ["hermes", "send", "-t", f"whatsapp:{chat_id}", "-q", text],
            capture_output=True, text=True, timeout=60,
        )
    except Exception as e:
        log(f"send falló ({chat_id}): {e}")
        return None
    if r.returncode != 0:
        log(f"send falló ({chat_id}) rc={r.returncode}: {r.stderr.strip()[:200]}")
        return None
    # El puente puede imprimir el id del mensaje enviado; se captura best-effort.
    out = (r.stdout or "").strip()
    m = re.search(r"[A-Z0-9]{20,}", out)
    return m.group(0) if m else ""


def main() -> int:
    dry = "--dry-run" in sys.argv
    mode = (env("WA_AUTO_MODE", "trigger") or "trigger").strip().lower()
    trigger = (env("WA_TRIGGER") or env("WHATSAPP_TRIGGER") or DEFAULT_TRIGGER).strip()
    hours = float(env("WA_AUTO_HOURS", "1") or 1)
    maxh = float(env("WA_AUTO_MAX_HOURS", "8") or 8)
    groups = env("WA_AUTO_GROUPS", "false").lower() == "true"
    text = env("WA_AUTO_REPLY_TEXT", DEFAULT_TEXT) or DEFAULT_TEXT
    max_per_run = int(env("WA_MAX_PER_RUN", "5") or 5)
    min_interval = float(env("WA_MIN_INTERVAL_SEC", "15") or 15)
    self_names = {s.strip().casefold() for s in env("WA_SELF_USERS", "").split(",") if s.strip()}
    ignore_names = {s.strip().casefold() for s in env("WA_IGNORE_USERS", "").split(",") if s.strip()}

    rows = read_rows()
    if not rows:
        log("sin mensajes en el log de WhatsApp")
        return 0

    st = load_state()
    answered: dict[str, str] = st.get("answered", {})
    processed: set[str] = set(st.get("processed", []))
    sent_ids: set[str] = set(st.get("sent", []))
    prev_size = int(st.get("log_size", 0))
    try:
        cur_size = LOG.stat().st_size
    except OSError:
        cur_size = 0
    if prev_size and cur_size < prev_size:
        log(f"log truncado/rotado ({prev_size} -> {cur_size} bytes); dedupe sigue por message_id")

    now = datetime.now().astimezone()
    # Último mensaje por chat (el orden del log es cronológico).
    last: dict[str, dict] = {}
    for r in rows:
        cid = str(r.get("chat_id") or "")
        if cid:
            last[cid] = r

    enviados = 0
    planned = 0  # cuenta envíos reales (dry) o planificados (dry-run) para el rate-limit
    skipped = 0
    for cid, r in last.items():
        if not groups and str(r.get("chat_type") or "").lower() == "group":
            continue
        body = str(r.get("text") or "").strip()
        if not body:
            continue
        mid = str(r.get("message_id") or "")

        # (c) dedupe por message_id (incluye reemisiones tras reconexión).
        if mid and (mid in processed or mid in sent_ids):
            continue
        # (b) ignora mensajes propios y de bots.
        if mid and mid in sent_ids:
            continue
        if is_ignored_sender(r, self_names, ignore_names):
            skipped += 1
            continue

        ts = parse_ts(str(r.get("ts") or ""))
        if not ts:
            continue
        waited = (now - ts).total_seconds() / 3600

        if mode == "idle":
            # Comportamiento legado: responder a lo que NO trae disparador.
            if has_trigger(body, trigger):
                continue
            if waited < hours or waited > maxh:
                continue
        else:
            # (a) modo trigger: responder SOLO a lo que trae el disparador.
            if not has_trigger(body, trigger):
                continue
            if waited > maxh:
                continue

        # (d) rate-limit por ejecución (cuenta también lo planificado en dry-run).
        if planned >= max_per_run:
            log(f"rate-limit: alcanzado WA_MAX_PER_RUN={max_per_run}; se posponen los demás")
            break

        label = r.get("chat_name") or cid
        log(f"{'DRY ' if dry else ''}{label} ({cid}) · espera {waited:.1f} h · «{body[:50]}»")
        planned += 1
        if mid:
            processed.add(mid)  # marca como visto aunque sea dry-run (no re-procesar)
        if dry:
            continue

        if enviados and min_interval > 0:
            time.sleep(min_interval)
        own_id = send(cid, text)
        if own_id is not None:
            enviados += 1
            if mid:
                answered[cid] = mid
            if own_id:
                sent_ids.add(own_id)  # (b) no responder a nuestro propio eco
            log(f"  → respondido a {cid}")
        else:
            # Si falló, desmarca para reintentar en la próxima pasada.
            if mid:
                processed.discard(mid)

    if not dry:
        st["answered"] = answered
        st["processed"] = list(processed)
        st["sent"] = list(sent_ids)
        st["log_size"] = cur_size
        st["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        save_state(st)

    log(f"{'dry-run' if dry else 'enviados'}: {enviados} · omitidos-sender: {skipped}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # nunca reventar el servicio del timer
        log(f"ERROR fatal: {e!r}")
        sys.exit(1)