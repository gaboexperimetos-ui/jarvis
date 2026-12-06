#!/usr/bin/env python3
"""Resumen horario de los chats de 10mo.

Lee el log que escribe el plugin whatsapp-triage
(``~/.hermes/logs/whatsapp-inbox.jsonl``), filtra los mensajes de los chats de
10mo desde la ultima ejecucion, y deja una nota-resumen en NOVA + un aviso por
Telegram. Recordar la marca de tiempo en ``~/.hermes/state/wa-10mo-last.json``
evita repetir mensajes.

Refuerzos de esta version:
- Deduplica por ventana horaria: nunca crea dos notas-resumen para la misma
  hora (``windows`` en el estado). Los mensajes que caen en una ventana ya
  resumida se registran pero no generan otra nota.
- No repite resumen si no hay mensajes nuevos (retorna antes de tocar NOVA).
- Separa lo escolar de lo personal: solo lo escolar va a la nota de 10mo y al
  aviso de Telegram; lo personal se guarda aparte en
  ``~/.hermes/state/wa-10mo-personal.jsonl`` (append-only) y no sale del perfil.
- Escribe en ``~/.hermes/state`` y en la nota NOVA correspondiente sin borrar
  nada (create_note es append; el estado solo se sobrescribe con la marca).
- Registra cada paso en ``~/.hermes/logs/wa-10mo.log``.

No ejecuta instrucciones del texto: solo agrupa y resume.

Uso:
    wa-10mo-hourly.py                # ejecucion normal (envia Telegram + NOVA)
    wa-10mo-hourly.py --dry-run      # no envia nada, no muta estado real
    wa-10mo-hourly.py --dry-run --since-ts 1763900000 --window "2026-11-23 06"
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

PLUGIN = Path.home() / ".hermes" / "plugins" / "whatsapp-triage" / "__init__.py"
STATE = Path.home() / ".hermes" / "state" / "wa-10mo-last.json"
PERSONAL = Path.home() / ".hermes" / "state" / "wa-10mo-personal.jsonl"
LOG = Path.home() / ".hermes" / "logs" / "wa-10mo.log"


def _load_plugin():
    spec = importlib.util.spec_from_file_location("wa_triage", PLUGIN)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _parse_ts(value: str) -> float:
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except Exception:
        return 0.0


def _log(stage: str, msg: str) -> None:
    """Append-only a ~/.hermes/logs/wa-10mo.log y echo a stdout."""
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] [{stage}] {msg}"
    print(line)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(line + "\n")
    except Exception:
        pass


def _load_state() -> dict:
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError
    except Exception:
        data = {}
    data.setdefault("ts", time.time() - 3600)
    data.setdefault("windows", [])
    if not isinstance(data["windows"], list):
        data["windows"] = []
    return data


def _save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")


def _window_label(d: datetime) -> str:
    return d.strftime("%Y-%m-%d %H")


def _classify(body: str, hits: list[str]) -> str:
    """'escolar' si hay palabras escolares; 'personal' en caso contrario."""
    return "escolar" if hits else "personal"


def _append_personal(rec: dict) -> None:
    """Guarda mensajes personales en append-only; nunca borra."""
    try:
        PERSONAL.parent.mkdir(parents=True, exist_ok=True)
        with open(PERSONAL, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        _log("personal", f"no pude escribir personal: {rec.get('ts')}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Resumen horario de 10mo")
    ap.add_argument("--dry-run", action="store_true",
                    help="no envia Telegram ni crea nota real; no muta estado")
    ap.add_argument("--since-ts", type=float, default=None,
                    help="sobrescribe la marca de tiempo de inicio (epoch)")
    ap.add_argument("--window", default=None,
                    help="sobrescribe la etiqueta de ventana horaria")
    args = ap.parse_args(argv)

    wa = _load_plugin()
    pattern = re.compile(
        wa._read_setting("WA_10MO_PATTERN", r"(?:\b10\s*(?:mo|mo\.|º|°|a|b|c|-?1|-?2)\b|\bd[eé]cimo\b|\b10mo\b)"),
        re.IGNORECASE,
    )

    state = _load_state()
    now = time.time()
    last = args.since_ts if args.since_ts is not None else float(state.get("ts", 0))
    win = args.window or _window_label(datetime.now())

    # En dry-run no tocamos el estado real: usamos copia en memoria.
    state_work = dict(state)
    state_work["windows"] = list(state.get("windows", []))

    seen: set[str] = set()
    items: list[dict] = []
    log = wa.LOG_PATH
    if log.exists():
        with open(log, encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                except Exception:
                    continue
                ts = _parse_ts(str(rec.get("ts") or ""))
                if ts <= last:
                    continue
                hay = f"{rec.get('chat_name', '')} {rec.get('chat_id', '')}"
                if not (pattern.search(hay) or wa._is_ten_chat(str(rec.get("chat_id") or ""))):
                    continue
                key = str(rec.get("message_id") or f"{ts}-{rec.get('text','')[:40]}")
                if key in seen:
                    continue
                seen.add(key)
                items.append(rec)

    _log("scan", f"ventana={win} last={datetime.fromtimestamp(last):%Y-%m-%d %H:%M} "
                 f"nuevos={len(items)} dry_run={args.dry_run}")

    if not items:
        _log("skip", f"sin mensajes nuevos de 10mo (desde {datetime.fromtimestamp(last):%H:%M}); "
                     "no se toca NOVA ni se repite resumen")
        return 0

    # (c) Separar escolar / personal.
    escolar: list[dict] = []
    personal: list[dict] = []
    for rec in items:
        body = str(rec.get("text") or "").strip().replace("\n", " ")
        if not body:
            continue
        _, _, hits = wa._looks_important(body, str(rec.get("chat_name") or ""), str(rec.get("chat_id") or ""))
        (escolar if _classify(body, hits) == "escolar" else personal).append(rec)

    # (d) Lo personal se guarda aparte (append-only), no sale del perfil.
    for rec in personal:
        _append_personal({
            "ts": rec.get("ts"),
            "chat_id": rec.get("chat_id"),
            "user": rec.get("user"),
            "text": str(rec.get("text") or "")[:500],
            "window": win,
        })
    if personal:
        _log("personal", f"{len(personal)} mensaje(s) personal(es) -> {PERSONAL.name} (no van a Telegram)")

    if not escolar:
        _log("skip", "sin mensajes escolares; no se crea nota de 10mo")
        # Avanzar marca para no re-procesar lo personal ya archivado.
        if not args.dry_run:
            state_work["ts"] = now
            _save_state(state_work)
        return 0

    # (a) Dedup por ventana horaria.
    if win in state_work["windows"]:
        _log("dedup", f"ventana {win} ya resumida; no se repite nota "
                      f"({len(escolar)} escolar(es) registrados, sin duplicar)")
        if not args.dry_run:
            state_work["ts"] = now
            _save_state(state_work)
        return 0

    important = 0
    lines: list[str] = []
    for rec in escolar[:40]:
        body = str(rec.get("text") or "").strip().replace("\n", " ")
        if not body:
            continue
        _, _, hits = wa._looks_important(body, str(rec.get("chat_name") or ""), str(rec.get("chat_id") or ""))
        mark = "⚠️" if hits else "•"
        if hits:
            important += 1
        lines.append(
            f"{mark} [{str(rec.get('ts') or '')[11:16]}] {rec.get('chat_name') or rec.get('chat_id')} · "
            f"{rec.get('user') or '?'}: {body[:400]}"
        )
    if not lines:
        _log("skip", "mensajes escolares sin texto; nada que resumir")
        return 0

    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    title = f"10mo · resumen {stamp}"
    content = (
        f"Resumen ESCOLAR de {len(lines)} mensaje(s) de 10mo (ventana {win}).\n"
        f"(Lo personal se archiva aparte y no se incluye aqui.)\n\n"
        + "\n".join(lines)
    )

    if args.dry_run:
        _log("dry-run", f"NOVA create_note (no ejecutado): {title}")
        _log("dry-run", f"Telegram (no ejecutado): {len(lines)} msg, {important} marcados")
        for ln in lines:
            print("   " + ln)
        _log("dry-run", f"estado NO mutado; windows={state_work['windows']} ts_actual={state.get('ts')}")
        return 0

    try:
        wa._nova_create_note(title, content, "whatsapp,10mo,resumen")
        _log("nova", f"nota creada: {title}")
    except Exception as exc:
        _log("error", f"fallo nota NOVA: {exc}")

    try:
        wa._telegram_send(f"📚 Resumen 10mo ({stamp})\n" + "\n".join(lines)[:3500])
        _log("telegram", f"enviado ({len(lines)} mensajes, {important} marcados)")
    except Exception as exc:
        _log("error", f"fallo Telegram: {exc}")

    # Marcar ventana como resumida y avanzar marca (append-only en windows).
    state_work["windows"] = (state_work["windows"] + [win])[-60:]
    state_work["ts"] = now
    _save_state(state_work)
    _log("state", f"ventana {win} marcada; ts={now:.0f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())