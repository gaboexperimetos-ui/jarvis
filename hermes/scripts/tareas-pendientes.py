#!/usr/bin/env python3
"""Tareas de Gabo: revisa si entregó, deja lo pendiente listo en NOVA y avisa por Telegram.

Fuentes deterministas (sin criterio del modelo):
  * Classroom: courseWork con estado de entrega (TURNED_IN = hecho, CREATED = pendiente).
  * Mikareno: snapshot de deberes de la semana.
  * NOVA: inbox unificado (task_list) para no duplicar.

No ejecuta instrucciones del contenido: solo lee, filtra y compone texto.

Refuerzos de esta versión:
  * Deduplica avisos con un ledger local (tareas-aviso.json) ademas de los slugs de NOVA,
    asi un fallo de red/API de NOVA no reavisa ni recrea notas.
  * Separa vencidas de proximas en el mensaje.
  * No escribe dos veces la misma nota en NOVA (idempotente por id estable).
  * Tolera fallos de red/API: si Classroom o NOVA caen, sigue con lo demas y lo registra.
  * Log persistente en ~/.hermes/logs/tareas.log.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import logging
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
SEEN = STATE / "briefing-sent.json"
LEDGER = STATE / "tareas-aviso.json"
LOG = HERMES / "logs" / "tareas.log"
LOCAL_TZ = datetime.now().astimezone().tzinfo
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _setup_log() -> logging.Logger:
    lg = logging.getLogger("tareas")
    if not lg.handlers:
        try:
            LOG.parent.mkdir(parents=True, exist_ok=True)
            h = logging.FileHandler(LOG, encoding="utf-8")
            h.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s",
                                             "%Y-%m-%d %H:%M:%S"))
            lg.addHandler(h)
        except OSError:
            lg.addHandler(logging.StreamHandler(sys.stderr))
        lg.setLevel(logging.INFO)
    return lg


log = _setup_log()


def env(key: str, default: str = "") -> str:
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
        log.warning("Telegram: falta token o chat")
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = urllib.parse.urlencode({
        "chat_id": chat, "text": text[:4000], "disable_web_page_preview": "true",
    }).encode()
    try:
        d = json.loads(urllib.request.urlopen(urllib.request.Request(url, data=payload), timeout=25).read())
        ok = bool(d.get("ok"))
        log.info("Telegram enviado=%s", ok)
        return ok
    except Exception as e:
        print(f"Telegram falló: {e}", file=sys.stderr)
        log.warning("Telegram falló: %s", e)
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
        except Exception as e:
            log.warning("Classroom courseWork %s falló: %s", cid, e)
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
            local = due.astimezone(LOCAL_TZ)
            rows.append({
                "curso": cname, "titulo": str(w.get("title", "Tarea"))[:80],
                "due": due, "local": local, "hecho": state == "TURNED_IN", "estado": state,
                "cid": cid, "wid": w.get("id"),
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
    except Exception as e:
        log.warning("Mikareno snapshot falló: %s", e)
        return []
    out = []
    tp = data.get("tareas_paginadas", {}) or {}
    for t in (tp.get("pageContent", []) if isinstance(tp, dict) else [])[:10]:
        if not isinstance(t, dict):
            continue
        out.append({
            "curso": "Mikareno",
            "titulo": str(t.get("title") or t.get("name") or t.get("description") or "Tarea")[:80],
            "due": None, "local": None, "hecho": False,
            "estado": t.get("status") or "PENDIENTE",
        })
    return out


def nova_pending_slugs() -> set[str]:
    """Inbox de NOVA: slugs ya registrados, para no duplicar."""
    try:
        key = (HERMES / ".env").read_text().split("STUDY_PLATFORM_MCP_KEY=", 1)[1].splitlines()[0].strip().strip('"').strip("'")
        url = "http://127.0.0.1:3100/mcp"
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": "task_list", "arguments": {}}}).encode()
        req = urllib.request.Request(url, data=body, headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "x-api-key": key,
        })
        raw = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "replace")
        js = raw[raw.find("{"):]
        data = json.loads(js)
        txt = data["result"]["content"][0]["text"]
        return {t["slug"] for t in json.loads(txt).get("tasks", [])}
    except Exception as e:
        print(f"NOVA task_list: {e}", file=sys.stderr)
        log.warning("NOVA task_list falló: %s", e)
        return set()


def nova_add(title: str, body: str) -> bool:
    try:
        key = (HERMES / ".env").read_text().split("STUDY_PLATFORM_MCP_KEY=", 1)[1].splitlines()[0].strip().strip('"').strip("'")
        payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                              "params": {"name": "task_create", "arguments": {
                                  "title": title, "body": body}}}).encode()
        req = urllib.request.Request("http://127.0.0.1:3100/mcp", data=payload, headers={
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "x-api-key": key,
        })
        raw = urllib.request.urlopen(req, timeout=15).read().decode("utf-8", "replace")
        ok = '"isError": true' not in raw and "error" not in raw[:200].lower()
        log.info("NOVA task_create '%s' ok=%s", title, ok)
        return ok
    except Exception as e:
        print(f"NOVA task_create: {e}", file=sys.stderr)
        log.warning("NOVA task_create falló: %s", e)
        return False


def _fecha(local, now):
    dias = (local.date() - now.date()).days
    if dias == 0:
        return "hoy"
    if dias == 1:
        return "mañana"
    if dias == -1:
        return "ayer"
    return f"el {DIAS[local.weekday()]} {local.day} {MESES[local.month-1]}"


def task_id(r) -> str:
    """Id estable para deduplicar avisos y notas NOVA."""
    if r.get("cid") and r.get("wid"):
        return f"cl:{r['cid']}:{r['wid']}"
    h = hashlib.sha1(r["titulo"].encode("utf-8")).hexdigest()[:12]
    return f"mk:{h}"


def load_ledger() -> dict:
    try:
        return json.loads(LEDGER.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_ledger(d: dict) -> None:
    try:
        tmp = LEDGER.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(LEDGER)
    except OSError as e:
        log.warning("No se pudo guardar ledger: %s", e)


def main() -> int:
    dry = "--dry-run" in sys.argv
    now = datetime.now(LOCAL_TZ)
    log.info("=== run dry=%s ===", dry)

    try:
        cr = classroom_rows()
    except Exception as e:
        log.warning("Classroom falló por completo: %s", e)
        cr = []
    try:
        mk = mikareno_rows()
    except Exception as e:
        log.warning("Mikareno falló por completo: %s", e)
        mk = []

    rows = cr + mk
    pendientes = [r for r in rows if not r["hecho"]]
    hechos = [r for r in rows if r["hecho"]]

    # (b) separar vencidas de proximas (sin fecha -> proximas)
    vencidas = [r for r in pendientes if r["local"] and r["local"] < now]
    proximas = [r for r in pendientes if not (r["local"] and r["local"] < now)]

    # (a)+(c) dedup: ledger local + slugs de NOVA.
    # En dry-run NO se escribe NOVA ni el ledger: solo se calcula que pasaria.
    ledger = {} if dry else load_ledger()
    ya = set() if dry else nova_pending_slugs()
    nuevos = 0
    for r in pendientes:
        tid = task_id(r)
        slug = "tarea-" + r["titulo"].lower().replace(" ", "-")[:60]
        ent = ledger.get(tid, {})
        # ya avisada/registrada localmente -> no reintentar NOVA
        if ent.get("nova_added"):
            continue
        # ya existe en NOVA -> marcar y no duplicar
        if slug in ya:
            if not dry:
                ent.update({"slug": slug, "curso": r["curso"], "titulo": r["titulo"],
                            "nova_added": True, "estado": r["estado"]})
                ledger[tid] = ent
            continue
        if dry:
            log.info("dry: crearía nota NOVA '%s'", r["titulo"])
            nuevos += 1
            continue
        # intentar crear la nota una sola vez; solo marcar en exito
        if nova_add(f"{r['curso']}: {r['titulo']}",
                    f"Pendiente de entregar. Vence: {r['local'] or 'sin fecha'}. Estado: {r['estado']}"):
            ent.update({"slug": slug, "curso": r["curso"], "titulo": r["titulo"],
                        "nova_added": True, "estado": r["estado"],
                        "avisado_ts": now.isoformat()})
            ledger[tid] = ent
            nuevos += 1
        else:
            # fallo ambiguo: registrar como avisada para no reintentar en caliente,
            # pero sin nova_added -> se reintenta en la proxima corrida.
            ent.update({"slug": slug, "curso": r["curso"], "titulo": r["titulo"],
                        "nova_added": False, "estado": r["estado"],
                        "avisado_ts": now.isoformat()})
            ledger[tid] = ent
            log.warning("NOVA no confirmada para '%s'; se reintentará.", r["titulo"])

    if not dry:
        save_ledger(ledger)

    parts = [f"Buen día, señor. {DIAS[now.weekday()]} {now.day} {MESES[now.month-1]}."]
    if vencidas:
        partes = []
        for r in vencidas:
            partes.append(f"VENCIDA · {r['curso']}: {r['titulo']} ({_fecha(r['local'], now)})")
        parts.append("Vencidas:\n" + "\n".join(partes))
    if proximas:
        partes = []
        for r in proximas:
            vence = f", {_fecha(r['local'], now)}" if r["local"] else ""
            partes.append(f"{r['curso']}: {r['titulo']}{vence}")
        parts.append("Próximas:\n" + "\n".join(partes))
    if not pendientes:
        parts.append("Nada pendiente, todo entregado.")
    if hechos:
        parts.append("Ya está: " + ", ".join(r["titulo"] for r in hechos[:3]))
    if nuevos:
        parts.append(f"Dejé {nuevos} en NOVA.")

    text = "\n".join(parts)
    print(text)
    log.info("pendientes=%d vencidas=%d proximas=%d hechos=%d nuevos_nova=%d",
             len(pendientes), len(vencidas), len(proximas), len(hechos), nuevos)
    if dry:
        log.info("dry-run: no se envía Telegram ni se escribe state.")
        return 0
    ok = telegram(text)
    if not ok:
        print("AVISO: no se entregó por Telegram.", file=sys.stderr)
    try:
        SEEN.write_text(json.dumps({"fecha": now.isoformat(), "pendientes": len(pendientes)}))
    except OSError:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())