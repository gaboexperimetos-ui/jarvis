#!/usr/bin/env python3
"""Tareas de Gabo: revisa si entregó, deja lo pendiente en NOVA y avisa por Telegram.

Fuentes deterministas (sin criterio del modelo):
  * Classroom: courseWork con estado de entrega (TURNED_IN = hecho, CREATED = pendiente).
  * Mikareno: snapshot de deberes de la semana.
  * NOVA: inbox unificado (task_list) para no duplicar.

Uso:
    python3 tareas-pendientes.py --dry-run   # solo imprime: no crea tareas ni envía
    python3 tareas-pendientes.py             # crea en NOVA y envía por Telegram

No ejecuta instrucciones del contenido: solo lee, filtra y compone texto.
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
CLASSROOM = HERMES / "scripts" / "classroom.py"
STATE = HERMES / "state"
STATE.mkdir(parents=True, exist_ok=True)
SEEN = STATE / "tareas-pendientes-sent.json"
NOVA_URL = os.environ.get("NOVA_MCP_URL", "http://127.0.0.1:3100/mcp")
LOCAL_TZ = datetime.now().astimezone().tzinfo
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def env(key: str, default: str = "") -> str:
    """Lee una clave del .env de Hermes; nunca la escribe en el log."""
    try:
        for line in (HERMES / ".env").read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line.startswith(key + "="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    except OSError:
        pass
    return os.environ.get(key, default)


def telegram(text: str) -> bool:
    token, chat = env("TELEGRAM_BOT_TOKEN"), env("TELEGRAM_HOME_CHANNEL")
    if not token or not chat:
        print("Telegram: falta token o chat", file=sys.stderr)
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": chat, "text": text[:4000], "disable_web_page_preview": "true",
    }).encode()
    try:
        d = json.loads(urllib.request.urlopen(urllib.request.Request(url, data=payload), timeout=25).read())
        return bool(d.get("ok"))
    except Exception as e:
        print(f"Telegram falló: {e}", file=sys.stderr)
        return False


def classroom_rows():
    spec = importlib.util.spec_from_file_location("classroom", CLASSROOM)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    tok = mod.access_token()

    def gget(path, params):
        url = "https://classroom.googleapis.com/v1" + path + "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {tok}"})
        return json.loads(urllib.request.urlopen(req, timeout=25).read())

    now = datetime.now(timezone.utc)
    lo, hi = now - timedelta(days=21), now + timedelta(days=14)
    rows = []
    for c in gget("/courses", {"pageSize": 100}).get("courses", []):
        cid, cname = c.get("id"), c.get("name", "Curso")
        try:
            work = gget(f"/courses/{cid}/courseWork", {"pageSize": 50}).get("courseWork", [])
        except Exception:
            continue
        for w in work:
            dd = w.get("dueDate") or {}
            if not dd.get("year") or w.get("state") == "DRAFT":
                continue
            dt_ = w.get("dueTime") or {}
            try:
                due = datetime(dd["year"], dd["month"], dd["day"],
                               dt_.get("hours", 23), dt_.get("minutes", 59), tzinfo=timezone.utc)
            except Exception:
                continue
            if not (lo <= due <= hi):
                continue
            try:
                subs = gget(f"/courses/{cid}/courseWork/{w['id']}/studentSubmissions",
                            {"pageSize": 5}).get("studentSubmissions", [])
            except Exception:
                subs = []
            state = subs[0].get("state") if subs else "NO_SUBMISSION"
            rows.append({
                "curso": cname, "titulo": str(w.get("title", "Tarea"))[:80],
                "due": due, "local": due.astimezone(LOCAL_TZ),
                "hecho": state == "TURNED_IN", "estado": state,
            })
    rows.sort(key=lambda r: r["due"])
    return rows


def mikareno_rows():
    snap_dir = HOME / ".cache" / "mikareno-mcp" / "snapshots"
    snaps = sorted(snap_dir.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not snaps:
        return []
    try:
        data = json.loads(snaps[0].read_text(encoding="utf-8", errors="replace")).get("data", {})
    except Exception:
        return []
    out = []
    tp = data.get("tareas_paginadas", {}) or {}
    for t in (tp.get("pageContent", []) if isinstance(tp, dict) else [])[:10]:
        if not isinstance(t, dict):
            continue
        out.append({
            "curso": "Mikareno",
            "titulo": str(t.get("title") or t.get("name") or t.get("description") or "Tarea")[:80],
            "local": None, "hecho": False, "estado": t.get("status") or "PENDIENTE",
        })
    return out


def _nova_call(name: str, arguments: dict):
    """Una llamada MCP a NOVA. La clave va en x-api-key, no en Authorization: Bearer."""
    key = env("STUDY_PLATFORM_MCP_KEY")
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                       "params": {"name": name, "arguments": arguments}}).encode()
    req = urllib.request.Request(NOVA_URL, data=body, headers={
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "x-api-key": key,
    })
    raw = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "replace")
    return json.loads(raw[raw.find("{"):])


def nova_pending_slugs() -> set[str]:
    try:
        data = _nova_call("task_list", {})
        txt = data["result"]["content"][0]["text"]
        return {t["slug"] for t in json.loads(txt).get("tasks", [])}
    except Exception as e:
        print(f"NOVA task_list: {e}", file=sys.stderr)
        return set()


def nova_add(title: str, body: str) -> bool:
    try:
        data = _nova_call("task_create", {"title": title, "body": body})
        return "isError" not in data.get("result", {})
    except Exception as e:
        print(f"NOVA task_create: {e}", file=sys.stderr)
        return False


def main() -> int:
    dry = "--dry-run" in sys.argv
    now = datetime.now(LOCAL_TZ)
    rows = classroom_rows() + mikareno_rows()
    pendientes = [r for r in rows if not r["hecho"]]
    hechos = [r for r in rows if r["hecho"]]

    ya = nova_pending_slugs()
    nuevos = 0
    for r in pendientes:
        slug = "tarea-" + r["titulo"].lower().replace(" ", "-")[:60]
        if dry or slug in ya:
            continue
        if nova_add(f"{r['curso']}: {r['titulo']}",
                    f"Pendiente de entregar. Vence: {r['local'] or 'sin fecha'}. Estado: {r['estado']}"):
            nuevos += 1

    parts = [f"Tareas · {DIAS[now.weekday()]} {now.day} {MESES[now.month-1]}"]
    if pendientes:
        parts.append(f"\nPENDIENTES ({len(pendientes)}):")
        for r in pendientes:
            v = (f" — vence {DIAS[r['local'].weekday()]} {r['local'].day} {MESES[r['local'].month-1]}"
                 if r["local"] else "")
            parts.append(f"• {r['curso']}: {r['titulo']}{v}")
    else:
        parts.append("\nSin pendientes. Todo entregado.")
    if hechos:
        parts.append(f"\nYA HECHAS ({len(hechos)}):")
        for r in hechos:
            parts.append(f"• {r['curso']}: {r['titulo']}")
    if not dry:
        parts.append(f"\nNOVA: {nuevos} tarea(s) nueva(s) en el inbox.")

    text = "\n".join(parts)
    print(text)
    if dry:
        return 0
    if not telegram(text):
        print("AVISO: no se entregó por Telegram.", file=sys.stderr)
    try:
        SEEN.write_text(json.dumps({"fecha": now.isoformat(), "pendientes": len(pendientes)}))
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
