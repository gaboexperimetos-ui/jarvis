#!/usr/bin/env python3
"""vault-ingest.py — extrae conocimiento duradero de conversaciones al Segundo Cerebro.

Lee las conversaciones nuevas de:
  - OpenCode: ~/.local/share/opencode/opencode.db (session_v2, session_message, session_part)
  - Hermes:   ~/.hermes/state.db (sessions, messages)

Pide al modelo local del router (http://127.0.0.1:8004/v1) que extraiga solo
conocimiento duradero (decisiones, preferencias, rutas/servicios, tareas,
aprendizajes) en JSON, y escribe notas nuevas en ~/SegundoCerebro con
frontmatter YAML. No borra ni mueve notas existentes; si el título ya existe,
añade solo las líneas nuevas bajo "## Actualizado".

Estado: ~/.hermes/state/vault-ingest.json  (marca de agua por fuente, en ms)
Log:    ~/.hermes/logs/vault-ingest.log

Uso:
  vault-ingest.py                      ejecución normal (escribe notas)
  vault-ingest.py --dry-run            muestra lo que escribiría, sin tocar nada
  vault-ingest.py --since-hours 48     ventana del primer arranque (sin estado)
  vault-ingest.py --max-batches 30     tope de lotes por ejecución
"""

from __future__ import annotations

import argparse
import ast
import fcntl
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

HOME = Path.home()
VAULT = HOME / "SegundoCerebro"
STATE = HOME / ".hermes" / "state" / "vault-ingest.json"
LOG = HOME / ".hermes" / "logs" / "vault-ingest.log"
LOCK = HOME / ".hermes" / "state" / "vault-ingest.lock"
OC_DB = HOME / ".local/share/opencode" / "opencode.db"
HE_DB = HOME / ".hermes" / "state.db"

ROUTER = os.environ.get("VAULT_INGEST_URL", "http://127.0.0.1:8004/v1")
MODEL = os.environ.get("VAULT_INGEST_MODEL", "deepseek-4.1")

SETTLE_S = 600            # no procesar lo de los últimos 10 min (conversación en curso)
FIRST_RUN_HOURS = 24
BATCH_CHARS = 5500
MAX_BATCHES = 30

RESERVED = {
    "readme", "inicio", "estudio", "proyectos", "ia-local", "personal",
    "whatsapp", "bandeja-de-entrada", "horario", "calendario",
    "resumen-diario", "agentes",
}

AREA_TAG = {
    "estudio": ["estudio"],
    "proyectos": ["proyectos"],
    "ia local": ["ia", "local"],
    "personal": ["personal"],
    "whatsapp": ["whatsapp"],
    "bandeja de entrada": ["inbox"],
}

SYSTEM_PROMPT = """Eres el archivista del Segundo Cerebro personal de Gabo (Ecuador; estudiante de 10mo; proyectos locales de IA/Linux). Recibes fragmentos de conversaciones entre Gabo y sus agentes (OpenCode y Hermes).

Extrae SOLO conocimiento duradero y útil para recordar en el futuro:
- decisiones y acuerdos tomados
- preferencias de Gabo
- datos concretos de proyectos: rutas, servicios, comandos, configuraciones, versiones
- tareas, fechas y compromisos
- personas, relaciones y datos académicos
- aprendizajes o conclusiones

NO extraigas saludos, charla trivial, preguntas sin respuesta, salidas de herramientas, ni detalles efímeros.

Responde ÚNICAMENTE un JSON válido (sin markdown ni texto extra) con una lista de objetos:
[{"titulo":"...","area":"Estudio|Proyectos|IA local|Personal|WhatsApp|Bandeja de entrada","tags":["..."],"contenido":"- hecho\\n- hecho"}]

Reglas:
- titulo: corto, específico y estable (será nombre de archivo; si ya existe se reutiliza).
- contenido: Markdown breve en español, solo hechos presentes en el texto, en viñetas.
- tags en minúsculas, sin espacios.
- Máximo 6 notas por lote. Si no hay nada duradero, devuelve []."""


def log(msg: str, echo: bool = True) -> None:
    LOG.parent.mkdir(parents=True, exist_ok=True)
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    try:
        with LOG.open("a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass
    if echo:
        print(line, flush=True)


def load_state() -> dict:
    if STATE.exists():
        try:
            return json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_state(st: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(STATE)


def _rows_to_units_opencode(since_ms: int, until_ms: int) -> list[dict]:
    if not OC_DB.exists():
        return []
    con = sqlite3.connect(f"file:{OC_DB}?mode=ro", uri=True, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        sids = [r[0] for r in con.execute(
            "SELECT DISTINCT session_id FROM session_message "
            "WHERE time_created > ? AND time_created <= ? AND type IN ('user','assistant')",
            (since_ms, until_ms))]
        units = []
        for sid in sids:
            row = con.execute("SELECT title FROM session_v2 WHERE id=?", (sid,)).fetchone()
            title = (row["title"] if row else None) or "sin título"
            msgs = con.execute(
                "SELECT id, type, seq, time_created, data FROM session_message "
                "WHERE session_id=? AND time_created > ? AND time_created <= ? "
                "AND type IN ('user','assistant') ORDER BY seq",
                (sid, since_ms, until_ms)).fetchall()
            parts: dict[str, list[str]] = {}
            for p in con.execute(
                "SELECT sp.message_id AS mid, sp.data AS data FROM session_part sp "
                "JOIN session_message sm ON sm.id = sp.message_id "
                "WHERE sm.session_id=? AND sm.time_created > ? AND sm.time_created <= ? "
                "AND sp.type='text' ORDER BY sm.seq, sp.ordinal",
                (sid, since_ms, until_ms)):
                try:
                    text = json.loads(p["data"]).get("text", "")
                except Exception:
                    text = ""
                if text.strip():
                    parts.setdefault(p["mid"], []).append(text.strip())
            lines: list[str] = []
            has_user = False
            max_ts = 0
            for m in msgs:
                ts = m["time_created"] or 0
                max_ts = max(max_ts, ts)
                if m["type"] == "user":
                    try:
                        raw = m["data"]
                        data = json.loads(raw) if isinstance(raw, str) else (raw or {})
                    except Exception:
                        data = {}
                    text = (data.get("text") or "").strip()
                    if text:
                        has_user = True
                        lines.append(f"Gabo: {text}")
                else:
                    text = "\n".join(parts.get(m["id"], []))
                    if text:
                        lines.append(f"Agente: {text}")
            if not has_user:
                continue
            block = "\n\n".join(lines)
            if not block.strip():
                continue
            if len(block) > 14000:
                block = "…(mensajes anteriores omitidos)…\n" + block[-14000:]
            day = time.strftime("%Y-%m-%d", time.localtime(max_ts / 1000.0))
            head = f"### OpenCode · {title} · {day}\n"
            units.append({"ts": max_ts, "source": "opencode", "text": head + block})
        units.sort(key=lambda u: u["ts"])
        return units
    finally:
        con.close()


def _rows_to_units_hermes(since_ms: int, until_ms: int) -> list[dict]:
    if not HE_DB.exists():
        return []
    con = sqlite3.connect(f"file:{HE_DB}?mode=ro", uri=True, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute(
            "SELECT m.id, m.role, m.content, m.timestamp, s.title "
            "FROM messages m LEFT JOIN sessions s ON s.id = m.session_id "
            "WHERE m.timestamp > ? AND m.timestamp <= ? "
            "AND m.role IN ('user','assistant') AND m.content IS NOT NULL "
            "ORDER BY m.timestamp",
            (since_ms / 1000.0, until_ms / 1000.0)).fetchall()
        units = []
        for r in rows:
            content = (r["content"] or "").strip()
            if len(content) < 15:
                continue
            if content.startswith("[The user sent a voice message"):
                continue
            role = "Gabo" if r["role"] == "user" else "Agente"
            title = r["title"] or "sin título"
            ts_ms = int(float(r["timestamp"]) * 1000)
            day = time.strftime("%Y-%m-%d", time.localtime(ts_ms / 1000.0))
            body = content if len(content) <= 8000 else content[:8000] + "…"
            head = f"### Hermes · {title} · {day}\n"
            units.append({"ts": ts_ms, "source": "hermes", "text": f"{head}{role}: {body}"})
        units.sort(key=lambda u: u["ts"])
        return units
    finally:
        con.close()


def _chunk_text(text: str, budget: int) -> list[str]:
    if len(text) <= budget:
        return [text]
    chunks: list[str] = []
    buf = ""
    for ln in text.splitlines(keepends=True):
        while len(ln) > budget:
            if buf:
                chunks.append(buf)
                buf = ""
            chunks.append(ln[:budget])
            ln = ln[budget:]
        if buf and len(buf) + len(ln) > budget:
            chunks.append(buf)
            buf = ""
        buf += ln
    if buf:
        chunks.append(buf)
    return chunks


def make_batches(units: list[dict], budget: int = BATCH_CHARS) -> list[dict]:
    batches: list[dict] = []
    cur: list[str] = []
    cur_len = 0
    src_max: dict[str, int] = {}

    def flush() -> None:
        nonlocal cur, cur_len, src_max
        if not cur:
            return
        batches.append({
            "text": "\n\n".join(cur),
            "ts": max(src_max.values()),
            "source_max": dict(src_max),
        })
        cur, cur_len, src_max = [], 0, {}

    for u in units:
        for ch in _chunk_text(u["text"], budget):
            if cur and cur_len + len(ch) > budget:
                flush()
            cur.append(ch)
            cur_len += len(ch)
            src = u["source"]
            src_max[src] = max(src_max.get(src, 0), int(u["ts"]))
    flush()
    return batches


def parse_items(content: str) -> list[dict]:
    content = content.strip()
    content = re.sub(r"^```(?:json)?\s*", "", content)
    content = re.sub(r"\s*```$", "", content).strip()
    try:
        data = json.loads(content)
    except Exception:
        a, b = content.find("["), content.rfind("]")
        if a < 0 or b <= a:
            raise ValueError(f"no hay JSON en la respuesta: {content[:120]!r}")
        data = json.loads(content[a:b + 1])
    if isinstance(data, dict):
        for key in ("notas", "notes", "items", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    if not isinstance(data, list):
        return []
    return [x for x in data if isinstance(x, dict)]


def call_llm(text: str) -> list[dict]:
    last_err = None
    for attempt in range(1, 4):
        try:
            return _call_llm_once(text)
        except Exception as e:
            last_err = e
            log(f"modelo falló (intento {attempt}/3): {e}", echo=False)
            if attempt < 3:
                time.sleep(5 * attempt)
    raise last_err


def _call_llm_once(text: str) -> list[dict]:
    payload = {
        "model": MODEL,
        "messages": [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        "temperature": 0.2,
        "max_tokens": 900,
    }
    req = urllib.request.Request(
        ROUTER.rstrip("/") + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer local"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        data = json.load(resp)
    content = data["choices"][0]["message"]["content"] or ""
    return parse_items(content)


def slugify(text: str) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:70].strip("-") or "nota"


def coerce_content(value) -> str:
    if isinstance(value, list):
        return "\n".join(str(x).strip() for x in value if str(x).strip())
    s = str(value or "").strip()
    if s.startswith("[") and s.endswith("]"):
        try:
            parsed = ast.literal_eval(s)
            if isinstance(parsed, list):
                return "\n".join(str(x).strip() for x in parsed if str(x).strip())
        except Exception:
            pass
    return s


def write_item(item: dict, source_label: str, today: str, dry_run: bool) -> str:
    title = str(item.get("titulo") or item.get("title") or "").strip()
    content = coerce_content(item.get("contenido") if "contenido" in item else item.get("content"))
    content = content.strip()
    if not title or not content:
        return "skip"
    if len(content) > 4000:
        content = content[:4000].rstrip()

    area = str(item.get("area") or "").strip().lower()
    raw_tags = item.get("tags") or []
    if isinstance(raw_tags, str):
        raw_tags = re.split(r"[,\s]+", raw_tags)
    elif not isinstance(raw_tags, list):
        raw_tags = [str(raw_tags)]
    tags: list[str] = []
    for t in raw_tags:
        t = str(t).strip().lower().replace(" ", "-")
        t = re.sub(r"[^a-z0-9_-]", "", t)
        if t and t not in tags:
            tags.append(t)
    for t in AREA_TAG.get(area, []):
        if t not in tags:
            tags.append(t)
    tags = tags[:6]

    slug = slugify(title)
    if slug in RESERVED:
        slug = "nota-" + slug
    path = VAULT / f"{slug}.md"

    if path.exists():
        existing = path.read_text(encoding="utf-8", errors="replace")
        existing_norm = " ".join(existing.split()).lower()
        new_lines: list[str] = []
        for ln in content.splitlines():
            line = ln.strip()
            if not line:
                continue
            probe = " ".join(line.lstrip("-* ").split()).lower()
            if len(probe) < 4 or probe in existing_norm:
                continue
            new_lines.append(line)
        if not new_lines:
            return "dup"
        addition = (
            f"\n## Actualizado {today}\n\n"
            + "\n".join(new_lines)
            + f"\n\n## Origen\n\n- {source_label}\n"
        )
        if dry_run:
            print(f"[APPEND] {path.name}: {len(new_lines)} línea(s) nuevas")
            return "append"
        with path.open("a", encoding="utf-8") as f:
            f.write(addition)
        return "append"

    tag_line = "[" + ", ".join(tags) + "]"
    doc = (
        "---\n"
        f"title: {json.dumps(title, ensure_ascii=False)}\n"
        f"tags: {tag_line}\n"
        "---\n\n"
        f"# {title}\n\n"
        f"{content}\n\n"
        "## Origen\n\n"
        f"- {source_label}\n"
    )
    if dry_run:
        print(f"[NEW] {path.name}\n{doc}")
        return "new"
    VAULT.mkdir(parents=True, exist_ok=True)
    path.write_text(doc, encoding="utf-8")
    return "new"


def main() -> int:
    ap = argparse.ArgumentParser(description="Extrae conocimiento de las conversaciones al Segundo Cerebro.")
    ap.add_argument("--dry-run", action="store_true", help="Muestra lo que haría, sin escribir"
                    " notas ni avanzar el estado")
    ap.add_argument("--since-hours", type=float, default=FIRST_RUN_HOURS,
                    help="Ventana inicial si aún no hay estado (por defecto 24 h)")
    ap.add_argument("--max-batches", type=int, default=MAX_BATCHES,
                    help="Máximo de lotes a procesar en esta ejecución")
    args = ap.parse_args()

    STATE.parent.mkdir(parents=True, exist_ok=True)
    lock_f = open(LOCK, "w")
    try:
        fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("ya hay otra ejecución en curso; salgo")
        return 0
    try:
        now_ms = int(time.time() * 1000)
        until_ms = now_ms - SETTLE_S * 1000
        st = load_state()
        oc_wm = int(st.get("opencode", {}).get("watermark") or 0)
        he_wm = int(st.get("hermes", {}).get("watermark") or 0)
        since_oc = oc_wm if oc_wm else now_ms - int(args.since_hours * 3600 * 1000)
        since_he = he_wm if he_wm else now_ms - int(args.since_hours * 3600 * 1000)

        oc_units: list[dict] = []
        he_units: list[dict] = []
        oc_ok = he_ok = False
        if since_oc < until_ms:
            try:
                oc_units = _rows_to_units_opencode(since_oc, until_ms)
                oc_ok = True
            except Exception as e:
                log(f"error leyendo OpenCode: {e}")
        else:
            oc_ok = True
        if since_he < until_ms:
            try:
                he_units = _rows_to_units_hermes(since_he, until_ms)
                he_ok = True
            except Exception as e:
                log(f"error leyendo Hermes: {e}")
        else:
            he_ok = True

        units = sorted(oc_units + he_units, key=lambda u: u["ts"])
        batches = make_batches(units)
        fmt = lambda ms: time.strftime("%Y-%m-%d %H:%M", time.localtime(ms / 1000.0))
        log(f"unidades={len(units)} (opencode={len(oc_units)} hermes={len(he_units)}) "
            f"lotes={len(batches)} ventana={fmt(min(since_oc, since_he))}..{fmt(until_ms)}"
            + (" [dry-run]" if args.dry_run else ""))

        counts = {"new": 0, "append": 0, "dup": 0, "skip": 0, "error": 0}
        oc_processed = oc_wm
        he_processed = he_wm
        processed_batches = 0
        failed = False
        today = time.strftime("%Y-%m-%d")

        for i, b in enumerate(batches, 1):
            if processed_batches >= args.max_batches:
                break
            srcs = ",".join(sorted(b.get("source_max") or {})) or "chat"
            label = f"Conversación {srcs} · {today}"
            try:
                items = call_llm(b["text"])
            except Exception as e:
                log(f"lote {i}/{len(batches)}: error del modelo: {e}")
                counts["error"] += 1
                failed = True
                break
            log(f"lote {i}/{len(batches)}: {len(items)} nota(s)")
            for it in items:
                r = write_item(it, label, today, args.dry_run)
                counts[r] = counts.get(r, 0) + 1
            processed_batches += 1
            smax = b.get("source_max") or {}
            oc_processed = max(oc_processed, int(smax.get("opencode") or 0))
            he_processed = max(he_processed, int(smax.get("hermes") or 0))
            if not args.dry_run:
                st["opencode"] = {"watermark": oc_processed}
                st["hermes"] = {"watermark": he_processed}
                st["updated"] = time.strftime("%FT%T")
                save_state(st)

        if not args.dry_run and batches:
            all_done = processed_batches == len(batches) and not failed
            if oc_ok:
                st["opencode"] = {"watermark": until_ms if all_done else oc_processed}
            if he_ok:
                st["hermes"] = {"watermark": until_ms if all_done else he_processed}
            st["updated"] = time.strftime("%FT%T")
            save_state(st)

        # Enlaza e indexa las notas recién escritas (sin fallar si algo va mal).
        if not args.dry_run and (counts.get("new", 0) + counts.get("append", 0)) > 0:
            for name, extra in (("vault-autolink.py", []), ("vault-memory.py", ["--sync"])):
                sp = HOME / ".hermes" / "scripts" / name
                if sp.exists():
                    try:
                        subprocess.run([sys.executable, str(sp)] + extra, timeout=90,
                                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                    except Exception as e:
                        log(f"aviso: {name} falló: {e}")

        log(f"FIN nuevas={counts.get('new', 0)} actualizadas={counts.get('append', 0)} "
            f"duplicadas={counts.get('dup', 0)} vacías={counts.get('skip', 0)} "
            f"errores={counts.get('error', 0)}")
        return 0
    finally:
        lock_f.close()


if __name__ == "__main__":
    sys.exit(main())
