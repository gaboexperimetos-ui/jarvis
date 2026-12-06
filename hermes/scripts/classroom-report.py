#!/usr/bin/env python3
"""Informe determinista de Google Classroom (solo lectura).

Lista cursos activos, tareas con vencimiento en los próximos N días con su
estado de entrega, y anuncios recientes. Solo hace GET a la API: no escribe
nada en Classroom ni toca classroom.py ni config.yaml.

Uso:
  classroom-report.py                      texto legible (10 días, anuncios 7)
  classroom-report.py --json               mismo informe en JSON
  classroom-report.py --days 14 --announce-days 3
  classroom-report.py --overdue-days 7     incluye pendientes vencidas
  classroom-report.py --no-status          sin studentSubmissions (más rápido)
  classroom-report.py --out /tmp/informe.json

Como módulo (para daily-briefing.py):
  import classroom_report
  rep = classroom_report.build_report(days=10)
  lineas = classroom_report.text_lines(rep)

Reutiliza el token OAuth de ~/.config/mcp-google-gmail/credentials.json a
través de classroom.py: misma cuenta y mismos scopes, sin credenciales nuevas.

Nota: courseWork.state solo vale PUBLISHED o DRAFT. El estado de entrega
(TURNED_IN = entregado, CREATED/NEW = pendiente) viene de studentSubmissions.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

API = "https://classroom.googleapis.com/v1"
HOME = Path.home()
CLASSROOM = Path(__file__).with_name("classroom.py")
CRED = HOME / ".config" / "mcp-google-gmail" / "credentials.json"

LOCAL_TZ = datetime.now().astimezone().tzinfo
DIAS = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]

STATUS_ES = {
    "TURNED_IN": "entregado",
    "CREATED": "pendiente",
    "NEW": "pendiente",
    "RETURNED": "devuelto",
    "RECLAIMED_BY_STUDENT": "reclamado",
    "NO_SUBMISSION": "sin entrega",
}
PENDING = {"CREATED", "NEW", "RECLAIMED_BY_STUDENT", "NO_SUBMISSION"}

_MOD = None


# ── token y API ────────────────────────────────────────────────────────────
def _classroom_module():
    """Carga classroom.py una sola vez para reutilizar su access_token()."""
    global _MOD
    if _MOD is None:
        if not CLASSROOM.is_file():
            raise RuntimeError(f"no existe {CLASSROOM}")
        spec = importlib.util.spec_from_file_location("classroom", CLASSROOM)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        _MOD = mod
    return _MOD


def access_token() -> str:
    if not CRED.is_file():
        raise RuntimeError(f"falta el token OAuth en {CRED}")
    return _classroom_module().access_token()


def _api_error(body: str) -> str:
    try:
        return json.loads(body)["error"]["message"][:180]
    except Exception:
        return body.strip()[:180]


class Api:
    """GET con reintento único en 429/5xx y errores acumulados, no silenciados."""

    def __init__(self, token: str, timeout: int = 25):
        self.token = token
        self.timeout = timeout
        self.errors: list[str] = []

    def get(self, path: str, params: dict | None = None):
        url = API + path
        if params:
            url += "?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, headers={"Authorization": f"Bearer {self.token}"})
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as r:
                    return json.loads(r.read().decode("utf-8", "replace"))
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", "replace")
                if e.code in (429, 500, 502, 503, 504) and attempt == 1:
                    time.sleep(1.5)
                    continue
                self.errors.append(f"GET {path}: HTTP {e.code} {_api_error(body)}")
                return None
            except Exception as e:
                if attempt == 1:
                    time.sleep(1.0)
                    continue
                self.errors.append(f"GET {path}: {type(e).__name__}: {e}")
                return None
        return None

    def paged(self, path: str, params: dict, key: str, max_pages: int = 5) -> list:
        out: list = []
        token = None
        for _ in range(max_pages):
            p = dict(params)
            if token:
                p["pageToken"] = token
            d = self.get(path, p)
            if not d:
                break
            out.extend(d.get(key) or [])
            token = d.get("nextPageToken")
            if not token:
                break
        return out


# ── normalización ──────────────────────────────────────────────────────────
def _due_utc(w: dict):
    """dueDate + dueTime (UTC en la API). Sin hora: 23:59 UTC, como classroom.py."""
    dd = w.get("dueDate") or {}
    if not dd.get("year") or not dd.get("month") or not dd.get("day"):
        return None
    dt_ = w.get("dueTime") or {}
    try:
        return datetime(dd["year"], dd["month"], dd["day"],
                        dt_.get("hours", 23), dt_.get("minutes", 59),
                        tzinfo=timezone.utc)
    except ValueError:
        return None


def _parse_rfc3339(value: str):
    try:
        d = datetime.fromisoformat((value or "").replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _material_label(m: dict) -> dict:
    for kind, val in (m or {}).items():
        if not isinstance(val, dict):
            continue
        url = val.get("alternateLink") or val.get("url") or ""
        title = val.get("title") or val.get("displayName") or kind
        return {"kind": kind, "title": str(title)[:120], "url": url}
    return {"kind": "?", "title": "material", "url": ""}


def _iso_local(dt: datetime | None) -> str | None:
    return dt.astimezone(LOCAL_TZ).isoformat(timespec="seconds") if dt else None


def _iso_utc(dt: datetime | None) -> str | None:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds") if dt else None


# ── informe ────────────────────────────────────────────────────────────────
def build_report(days: int = 10, announce_days: int = 7, include_status: bool = True,
                 overdue_days: int = 0, announce_limit: int = 20,
                 announcements_per_course: int = 3, now: datetime | None = None) -> dict:
    """Construye el informe en un dict listo para json.dumps. No escribe nada."""
    now_utc = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    horizon = now_utc + timedelta(days=days)
    floor = now_utc - timedelta(days=overdue_days)
    ann_since = now_utc - timedelta(days=announce_days)

    api = Api(access_token())
    raw_courses = api.paged("/courses", {"courseState": "ACTIVE", "pageSize": 100}, "courses")

    courses, tasks, announcements = [], [], []
    for c in sorted(raw_courses, key=lambda x: (x.get("name") or "").lower()):
        cid = c.get("id")
        cname = c.get("name") or "(sin nombre)"
        courses.append({
            "id": cid,
            "name": cname,
            "section": c.get("section") or "",
            "room": c.get("room") or "",
            "state": c.get("courseState") or "",
            "link": c.get("alternateLink") or "",
        })

        work = api.paged(f"/courses/{cid}/courseWork", {"pageSize": 100}, "courseWork")
        for w in work:
            if w.get("state") == "DRAFT":
                continue
            due = _due_utc(w)
            if due is None or not (floor <= due <= horizon):
                continue

            status, late, submitted = "NO_SUBMISSION", False, None
            if include_status and w.get("id"):
                subs = api.paged(
                    f"/courses/{cid}/courseWork/{w['id']}/studentSubmissions",
                    {"pageSize": 1}, "studentSubmissions", max_pages=1)
                if subs:
                    status = subs[0].get("state") or "NO_SUBMISSION"
                    late = bool(subs[0].get("late"))
                    submitted = _parse_rfc3339(subs[0].get("updateTime", ""))

            tasks.append({
                "id": w.get("id"),
                "course_id": cid,
                "course": cname,
                "title": str(w.get("title") or "Tarea")[:140],
                "work_type": w.get("workType") or "",
                "status": status,
                "status_label": STATUS_ES.get(status, status.lower()),
                "pending": status in PENDING,
                "late": late,
                "overdue": due < now_utc and status in PENDING,
                "due_utc": _iso_utc(due),
                "due_local": _iso_local(due),
                "submitted_local": _iso_local(submitted),
                "max_points": w.get("maxPoints"),
                "link": w.get("alternateLink") or "",
            })

        anns = api.paged(f"/courses/{cid}/announcements", {"pageSize": 50}, "announcements")
        recent = []
        for a in anns:
            created = _parse_rfc3339(a.get("creationTime", ""))
            if created and ann_since <= created <= now_utc + timedelta(minutes=5):
                recent.append((created, a))
        recent.sort(key=lambda x: x[0], reverse=True)
        for created, a in recent[:announcements_per_course]:
            text = " ".join((a.get("text") or "").split())
            announcements.append({
                "id": a.get("id"),
                "course_id": cid,
                "course": cname,
                "created_utc": _iso_utc(created),
                "created_local": _iso_local(created),
                "text": text[:600],
                "link": a.get("alternateLink") or "",
                "materials": [_material_label(m) for m in (a.get("materials") or [])],
            })

    tasks.sort(key=lambda t: (t["due_utc"] or "", t["course"].lower(), t["title"].lower()))
    announcements.sort(key=lambda a: a["created_utc"] or "", reverse=True)
    announcements = announcements[:announce_limit]

    pending = [t for t in tasks if t["pending"]]
    return {
        "source": "google-classroom",
        "generated_at": _iso_local(now_utc),
        "generated_at_utc": _iso_utc(now_utc),
        "window": {
            "days": days,
            "overdue_days": overdue_days,
            "from_utc": _iso_utc(floor),
            "to_utc": _iso_utc(horizon),
            "announce_days": announce_days,
        },
        "courses": courses,
        "tasks": tasks,
        "announcements": announcements,
        "summary": {
            "courses": len(courses),
            "tasks": len(tasks),
            "pending": len(pending),
            "turned_in": sum(1 for t in tasks if t["status"] == "TURNED_IN"),
            "overdue": sum(1 for t in tasks if t["overdue"]),
            "announcements": len(announcements),
        },
        "errors": api.errors,
    }


# ── texto ──────────────────────────────────────────────────────────────────
def _fmt_due(iso_local: str | None) -> str:
    if not iso_local:
        return "sin fecha"
    d = datetime.fromisoformat(iso_local)
    return f"{DIAS[d.weekday()]} {d.day:02d} {MESES[d.month-1]} {d:%H:%M}"


def _fmt_short(iso_local: str | None) -> str:
    if not iso_local:
        return "?"
    d = datetime.fromisoformat(iso_local)
    return f"{d.day:02d} {MESES[d.month-1]} {d:%H:%M}"


def task_line(t: dict) -> str:
    marca = ""
    if t["overdue"]:
        marca = " · VENCIDA"
    elif t["late"] and t["status"] == "TURNED_IN":
        marca = " · tarde"
    return (f"• {_fmt_due(t['due_local'])} · [{t['status_label'].upper()}] "
            f"{t['course']} — {t['title']}{marca}")


def text_lines(report: dict, max_tasks: int = 8) -> list[str]:
    """Líneas compactas para incrustar en el resumen diario (pendientes primero)."""
    tasks = report.get("tasks") or []
    pend = sorted([t for t in tasks if t["pending"]], key=lambda t: t["due_utc"] or "")
    hechas = [t for t in tasks if not t["pending"]]
    out = [task_line(t) for t in (pend + hechas)[:max_tasks]]
    if len(pend) + len(hechas) > max_tasks:
        out.append(f"  (+{len(pend) + len(hechas) - max_tasks} más)")
    return out


def render_text(report: dict) -> str:
    s = report["summary"]
    gen = datetime.fromisoformat(report["generated_at"])
    w = report["window"]
    out = [f"CLASSROOM · informe {gen.day:02d} {MESES[gen.month-1]} {gen:%H:%M}",
           f"{s['courses']} curso(s) activo(s) · {s['tasks']} tarea(s) en {w['days']} día(s) "
           f"({s['pending']} pendiente(s), {s['turned_in']} entregada(s)"
           + (f", {s['overdue']} vencida(s)" if s["overdue"] else "") + ")"
           + f" · {s['announcements']} anuncio(s) en {w['announce_days']} día(s)", ""]

    out.append("CURSOS ACTIVOS")
    if report["courses"]:
        for c in report["courses"]:
            extra = f" ({c['section']})" if c["section"] else ""
            out.append(f"  • {c['name']}{extra}")
    else:
        out.append("  (ninguno)")
    out.append("")

    pend = [t for t in report["tasks"] if t["pending"]]
    hechas = [t for t in report["tasks"] if not t["pending"]]
    if pend:
        out.append(f"PENDIENTES ({len(pend)})")
        out += ["  " + task_line(t) for t in pend]
        out.append("")
    if hechas:
        out.append(f"ENTREGADAS ({len(hechas)})")
        out += ["  " + task_line(t) for t in hechas]
        out.append("")
    if not report["tasks"]:
        out += ["SIN TAREAS EN LA VENTANA", ""]

    out.append(f"ANUNCIOS (últimos {w['announce_days']} días)")
    if report["announcements"]:
        for a in report["announcements"]:
            txt = a["text"] or "(sin texto)"
            out.append(f"  • {_fmt_short(a['created_local'])} · {a['course']} — {txt[:110]}")
    else:
        out.append("  (ninguno)")

    if report["errors"]:
        out += ["", f"AVISOS ({len(report['errors'])})"]
        out += [f"  ! {e}" for e in report["errors"]]
    return "\n".join(out)


# ── CLI ────────────────────────────────────────────────────────────────────
def _arg(name: str, default: str | None = None) -> str | None:
    argv = sys.argv
    if name in argv:
        i = argv.index(name)
        if i + 1 < len(argv):
            return argv[i + 1]
        raise SystemExit(f"{name} requiere un valor")
    for a in argv:
        if a.startswith(name + "="):
            return a.split("=", 1)[1]
    return default


def main() -> int:
    try:
        days = int(_arg("--days", "10"))
        announce_days = int(_arg("--announce-days", "7"))
        overdue_days = int(_arg("--overdue-days", "0"))
    except ValueError as e:
        print(f"argumento inválido: {e}", file=sys.stderr)
        return 1
    if "--help" in sys.argv or "-h" in sys.argv:
        print(__doc__)
        return 0

    try:
        report = build_report(days=days, announce_days=announce_days,
                              include_status="--no-status" not in sys.argv,
                              overdue_days=overdue_days)
    except Exception as e:
        print(f"Classroom: {type(e).__name__}: {e}", file=sys.stderr)
        return 2

    as_json = "--json" in sys.argv
    payload = json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True)
    out_path = _arg("--out")
    if out_path:
        try:
            Path(out_path).expanduser().write_text(payload + "\n", encoding="utf-8")
        except OSError as e:
            print(f"no se pudo escribir {out_path}: {e}", file=sys.stderr)
            return 1

    print(payload if as_json else render_text(report))
    for err in report["errors"]:
        print(f"AVISO: {err}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
