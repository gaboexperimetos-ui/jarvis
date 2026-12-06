#!/usr/bin/env python3
"""Google Workspace para Hermes (Gmail, Calendar, Tasks, Drive, Docs, Sheets).

Uso:
  google.py gmail-list [n]                  ultimos n correos (def. 10)
  google.py gmail-send --to DEST --subject ASUNTO --body TEXTO
  google.py cal-list [dias]                 eventos de los proximos N dias (def. 7)
  google.py cal-create --summary TITULO --start INICIO --end FIN
  google.py tasks-list                      tareas pendientes
  google.py drive-list [n]                  archivos recientes de Drive (def. 10)
  google.py docs-get <documentId>           texto de un Google Doc
  google.py sheets-get <spreadsheetId> <rango>

Fechas para cal-create:
  2026-12-10T15:00        hora local (America/Guayaquil)
  2026-12-10T15:00-05:00  con offset explicito
  2026-12-10              evento de todo el dia (--end es exclusivo)

Opciones utiles:
  gmail-list --query "from:banco" --unread
  gmail-send --cc a@b.c --bcc x@y.z --html --dry-run
  cal-list --calendar ID   (def. "primary")
  cal-create --desc ... --location ... --attendees a@b.c,c@d.e --notify
  tasks-list --all --lists --list ID
  drive-list --query "name contains 'tesis'" --folder ID
  sheets-get ID "Hoja 1!A1:D20" --tsv

Requiere el refresh_token en ~/.config/mcp-google-gmail/credentials.json
con scopes de Gmail, Calendar, Tasks, Drive, Docs y Sheets.
Solo usa la libreria estandar (urllib).
"""
import argparse
import base64
import datetime as dt
import email.policy
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from email.message import EmailMessage

CRED = os.path.expanduser("~/.config/mcp-google-gmail/credentials.json")
TOKEN_URI = "https://oauth2.googleapis.com/token"
GMAIL = "https://gmail.googleapis.com/gmail/v1"
CAL = "https://www.googleapis.com/calendar/v3"
TASKS = "https://tasks.googleapis.com/tasks/v1"
DRIVE = "https://www.googleapis.com/drive/v3"
DOCS = "https://docs.googleapis.com/v1"
SHEETS = "https://sheets.googleapis.com/v4"
TIMEOUT = 30

_token_cache = {}


def tz_name():
    """Zona horaria local como nombre IANA (America/Guayaquil en esta maquina)."""
    try:
        with open("/etc/timezone", encoding="utf-8") as f:
            name = f.read().strip()
        if name:
            return name
    except OSError:
        pass
    return os.environ.get("TZ") or "UTC"


def access_token():
    if _token_cache.get("value"):
        return _token_cache["value"]
    try:
        with open(CRED, encoding="utf-8") as f:
            c = json.load(f)
        data = urllib.parse.urlencode({
            "client_id": c["client_id"],
            "client_secret": c["client_secret"],
            "refresh_token": c["refresh_token"],
            "grant_type": "refresh_token",
        }).encode()
        req = urllib.request.Request(TOKEN_URI, data=data)
        tok = json.loads(urllib.request.urlopen(req, timeout=TIMEOUT).read())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        hint = ""
        if "invalid_grant" in body:
            hint = ("\n  El refresh_token fue revocado o expiro: hay que volver a "
                    "autorizar y regenerar ~/.config/mcp-google-gmail/credentials.json")
        print(f"ERROR: no se pudo refrescar el token ({e.code}).{hint}", file=sys.stderr)
        raise SystemExit(1)
    except (OSError, KeyError, ValueError) as e:
        print(f"ERROR: credenciales invalidas en {CRED}: {e}", file=sys.stderr)
        raise SystemExit(1)
    _token_cache["value"] = tok["access_token"]
    return tok["access_token"]


def _http(full_url, method, body):
    headers = {"Authorization": "Bearer " + access_token()}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(full_url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        raw = r.read()
    return json.loads(raw) if raw else {}


def api(url, params=None, method="GET", body=None):
    """Llama a una API de Google. Devuelve dict, o None si hubo error."""
    full = url
    if params:
        clean = {k: v for k, v in params.items() if v is not None}
        if clean:
            sep = "&" if "?" in full else "?"
            full += sep + urllib.parse.urlencode(clean, doseq=True)
    for attempt in (1, 2):
        try:
            return _http(full, method, body)
        except urllib.error.HTTPError as e:
            if e.code == 401 and attempt == 1:
                _token_cache.clear()
                continue
            _report_http(e)
            return None
        except urllib.error.URLError as e:
            print(f"ERROR de red: {e.reason}", file=sys.stderr)
            return None
    return None


def _report_http(e):
    body = e.read().decode(errors="replace")
    msg = body[:300]
    try:
        msg = json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        pass
    print(f"ERROR HTTP {e.code}: {msg}", file=sys.stderr)
    low = body.lower()
    if e.code == 403 and ("insufficient" in low or "scope" in low):
        print("  Falta un scope OAuth para esta operacion.", file=sys.stderr)
    elif e.code == 403 and "disabled" in low:
        print("  La API no esta habilitada en el proyecto de Google Cloud.", file=sys.stderr)
    elif e.code == 429:
        print("  Cuota agotada; espera un momento y reintenta.", file=sys.stderr)


def human_size(n):
    try:
        n = int(n)
    except (TypeError, ValueError):
        return ""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def fmt_when(s):
    """Formatea un dateTime/date de Google en hora local legible."""
    if not s:
        return "?"
    if len(s) == 10:
        try:
            return dt.date.fromisoformat(s).strftime("%Y-%m-%d") + " (todo el dia)"
        except ValueError:
            return s
    try:
        d = dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo:
            d = d.astimezone()
        return d.strftime("%Y-%m-%d %H:%M")
    except ValueError:
        return s


# ---------------------------------------------------------------- Gmail

def gmail_list(n=10, query=None, unread=False):
    params = {"maxResults": n}
    q = " ".join(x for x in (query, "is:unread" if unread else "") if x)
    if q:
        params["q"] = q
    d = api(f"{GMAIL}/users/me/messages", params)
    if d is None:
        return False
    msgs = d.get("messages") or []
    if not msgs:
        print("No hay correos que coincidan.")
        return True
    print(f"{len(msgs)} correo(s):\n")
    for i, m in enumerate(msgs, 1):
        mid = m["id"]
        meta = api(f"{GMAIL}/users/me/messages/{mid}", {
            "format": "metadata",
            "metadataHeaders": ["From", "Subject", "Date"],
        })
        if meta is None:
            print(f"  {i}. [no se pudo leer {mid}]")
            continue
        headers = {h["name"].lower(): h["value"]
                   for h in meta.get("payload", {}).get("headers", [])}
        unread_mark = "*" if "UNREAD" in meta.get("labelIds", []) else " "
        sender = headers.get("from", "?")
        if len(sender) > 48:
            sender = sender[:45] + "..."
        print(f" {unread_mark}{i}. {fmt_when(headers.get('date', ''))}  {sender}")
        print(f"     {headers.get('subject', '(sin asunto)')}")
        print(f"     id: {mid}")
    print("\n(* = no leido)")
    return True


def gmail_send(to, subject, body, cc=None, bcc=None, html=False, dry_run=False):
    msg = EmailMessage()
    msg["To"] = to
    if cc:
        msg["Cc"] = cc
    if bcc:
        msg["Bcc"] = bcc
    msg["Subject"] = subject
    msg.set_content(body, subtype="html" if html else "plain")

    if dry_run:
        print("--- dry-run: NO se envia ---")
        for h in ("To", "Cc", "Bcc", "Subject"):
            if msg[h]:
                print(f"{h}: {msg[h]}")
        print("\n" + body)
        print("--- fin dry-run ---")
        return True

    raw = base64.urlsafe_b64encode(
        msg.as_bytes(policy=email.policy.SMTP)).decode()
    d = api(f"{GMAIL}/users/me/messages/send", method="POST", body={"raw": raw})
    if d is None:
        return False
    print(f"Correo enviado. id={d.get('id')} thread={d.get('threadId')}")
    return True


# ---------------------------------------------------------------- Calendar

def cal_list(days=7, calendar="primary"):
    now = dt.datetime.now(dt.timezone.utc)
    end = now + dt.timedelta(days=days)
    d = api(f"{CAL}/calendars/{urllib.parse.quote(calendar, safe='')}/events", {
        "timeMin": now.isoformat().replace("+00:00", "Z"),
        "timeMax": end.isoformat().replace("+00:00", "Z"),
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": 100,
        "timeZone": tz_name(),
    })
    if d is None:
        return False
    events = d.get("items") or []
    if not events:
        print(f"Sin eventos en los proximos {days} dia(s).")
        return True
    print(f"{len(events)} evento(s) en los proximos {days} dia(s):\n")
    for i, ev in enumerate(events, 1):
        start = ev.get("start", {})
        when = start.get("dateTime") or start.get("date")
        summary = ev.get("summary", "(sin titulo)")
        line = f"  {i}. {fmt_when(when)}  {summary}"
        if ev.get("location"):
            line += f"  @ {ev['location']}"
        print(line)
        print(f"     id: {ev.get('id')}")
    return True


def _parse_start(value, is_end=False):
    """Devuelve (dict_google, datetime|date) a partir del texto del usuario."""
    v = value.strip()
    if len(v) == 10:
        try:
            day = dt.date.fromisoformat(v)
        except ValueError:
            raise ValueError(f"fecha invalida: {value!r} (usa YYYY-MM-DD o ISO 8601)")
        return {"date": day.isoformat()}, day
    try:
        when = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"fecha/hora invalida: {value!r} (usa 2026-12-10T15:00)")
    if when.tzinfo is None:
        return {"dateTime": when.isoformat(timespec="seconds"), "timeZone": tz_name()}, when
    return {"dateTime": when.isoformat(timespec="seconds")}, when


def cal_create(summary, start, end=None, desc=None, location=None,
               attendees=None, calendar="primary", notify=False):
    try:
        gstart, sval = _parse_start(start)
        if end:
            gend, eval_ = _parse_start(end, is_end=True)
        else:
            if isinstance(sval, dt.datetime):
                eval_ = sval + dt.timedelta(hours=1)
                gend = _parse_start(eval_.isoformat(timespec="seconds"))[0]
            else:
                eval_ = sval + dt.timedelta(days=1)
                gend = {"date": eval_.isoformat()}
        if eval_ < sval:
            print("ERROR: --end es anterior a --start.", file=sys.stderr)
            return False
        if isinstance(sval, dt.datetime) != isinstance(eval_, dt.datetime):
            print("ERROR: --start y --end deben ser ambos con hora o ambos de dia completo.",
                  file=sys.stderr)
            return False
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return False

    body = {"summary": summary, "start": gstart, "end": gend}
    if desc:
        body["description"] = desc
    if location:
        body["location"] = location
    if attendees:
        body["attendees"] = [{"email": a.strip()}
                             for a in attendees.split(",") if a.strip()]
    d = api(f"{CAL}/calendars/{urllib.parse.quote(calendar, safe='')}/events",
            {"sendUpdates": "all" if notify else "none"}, method="POST", body=body)
    if d is None:
        return False
    print(f"Evento creado: {d.get('summary')}")
    print(f"  inicio: {fmt_when(d.get('start', {}).get('dateTime') or d.get('start', {}).get('date'))}")
    print(f"  id: {d.get('id')}")
    if d.get("htmlLink"):
        print(f"  {d['htmlLink']}")
    return True


# ---------------------------------------------------------------- Tasks

def tasks_list(show_all=False, list_id="@default", show_lists=False):
    if show_lists:
        d = api(f"{TASKS}/users/@me/lists", {"maxResults": 100})
        if d is None:
            return False
        lists = d.get("items") or []
        print(f"{len(lists)} lista(s) de tareas:\n")
        for l in lists:
            print(f"  • {l.get('title')}  id: {l.get('id')}")
        return True
    d = api(f"{TASKS}/users/@me/lists/{urllib.parse.quote(list_id, safe='@')}/tasks", {
        "maxResults": 100,
        "showCompleted": "true" if show_all else "false",
        "showHidden": "true" if show_all else "false",
    })
    if d is None:
        return False
    items = d.get("items") or []
    if not items:
        print("Sin tareas pendientes.")
        return True
    print(f"{len(items)} tarea(s):\n")
    for t in items:
        done = t.get("status") == "completed"
        mark = "x" if done else " "
        due = t.get("due", "")
        due_s = f"  vence {due[:10]}" if due else ""
        print(f"  [{mark}] {t.get('title', '(sin titulo)')}{due_s}")
        notes = (t.get("notes") or "").strip().splitlines()
        if notes:
            print(f"       {notes[0][:110]}")
        print(f"       id: {t.get('id')}")
    return True


# ---------------------------------------------------------------- Drive

_MIME = {
    "application/vnd.google-apps.folder": "carpeta",
    "application/vnd.google-apps.document": "doc",
    "application/vnd.google-apps.spreadsheet": "sheet",
    "application/vnd.google-apps.presentation": "slides",
    "application/vnd.google-apps.form": "form",
    "application/pdf": "pdf",
}


def drive_list(n=10, query=None, folder=None):
    parts = ["trashed = false"]
    if query:
        parts.append(f"({query})")
    if folder:
        parts.append(f"'{folder}' in parents")
    d = api(f"{DRIVE}/files", {
        "pageSize": n,
        "q": " and ".join(parts),
        "orderBy": "modifiedTime desc",
        "fields": "files(id,name,mimeType,modifiedTime,size,webViewLink)",
    })
    if d is None:
        return False
    files = d.get("files") or []
    if not files:
        print("Sin archivos que coincidan.")
        return True
    print(f"{len(files)} archivo(s):\n")
    for i, f in enumerate(files, 1):
        kind = _MIME.get(f.get("mimeType", ""), (f.get("mimeType") or "?").split("/")[-1])
        size = human_size(f.get("size"))
        extra = f"  {size}" if size else ""
        print(f"  {i}. {f.get('name', '(sin nombre)')}  [{kind}]{extra}")
        print(f"     modificado: {fmt_when((f.get('modifiedTime') or '')[:19])}  id: {f.get('id')}")
        if f.get("webViewLink"):
            print(f"     {f['webViewLink']}")
    return True


# ---------------------------------------------------------------- Docs

def _doc_text(elements):
    out = []
    for el in elements:
        if "paragraph" in el:
            for pe in el["paragraph"].get("elements", []):
                run = pe.get("textRun")
                if run:
                    out.append(run.get("content", ""))
        elif "table" in el:
            for row in el["table"].get("tableRows", []):
                cells = []
                for cell in row.get("tableCells", []):
                    txt = " ".join(_doc_text(cell.get("content", [])).split())
                    cells.append(txt)
                out.append(" | ".join(cells) + "\n")
        elif "tableOfContents" in el:
            out.append(_doc_text(el["tableOfContents"].get("content", [])))
    return "".join(out)


def docs_get(doc_id):
    d = api(f"{DOCS}/documents/{urllib.parse.quote(doc_id, safe='')}")
    if d is None:
        return False
    print(f"# {d.get('title', '(sin titulo)')}\n")
    text = _doc_text(d.get("body", {}).get("content", [])).rstrip()
    print(text if text.strip() else "(documento vacio)")
    return True


# ---------------------------------------------------------------- Sheets

def sheets_get(sheet_id, rango, tsv=False):
    url = (f"{SHEETS}/spreadsheets/{urllib.parse.quote(sheet_id, safe='')}"
           f"/values/{urllib.parse.quote(rango, safe='')}")
    d = api(url, {
        "majorDimension": "ROWS",
        "valueRenderOption": "FORMATTED_VALUE",
        "dateTimeRenderOption": "FORMATTED_STRING",
    })
    if d is None:
        return False
    rows = d.get("values") or []
    if not rows:
        print(f"Sin datos en el rango {rango!r}.")
        return True
    sep = "\t" if tsv else " | "
    for row in rows:
        print(sep.join(str(c) for c in row))
    print(f"\n({len(rows)} fila(s) de {d.get('range', rango)})")
    return True


# ---------------------------------------------------------------- CLI

def main():
    p = argparse.ArgumentParser(
        description="Google Workspace para Hermes (Gmail, Calendar, Tasks, Drive, Docs, Sheets).",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gmail-list", help="ultimos correos")
    g.add_argument("n", nargs="?", type=int, default=10)
    g.add_argument("--query", "-q", help="busqueda Gmail (ej. 'from:banco')")
    g.add_argument("--unread", action="store_true", help="solo no leidos")

    g = sub.add_parser("gmail-send", help="enviar un correo")
    g.add_argument("--to", required=True)
    g.add_argument("--subject", required=True)
    g.add_argument("--body", required=True, help="texto; '-' lee de stdin")
    g.add_argument("--cc")
    g.add_argument("--bcc")
    g.add_argument("--html", action="store_true", help="el cuerpo es HTML")
    g.add_argument("--dry-run", action="store_true", help="mostrar sin enviar")

    c = sub.add_parser("cal-list", help="proximos eventos")
    c.add_argument("days", nargs="?", type=int, default=7)
    c.add_argument("--calendar", default="primary")

    c = sub.add_parser("cal-create", help="crear un evento")
    c.add_argument("--summary", required=True)
    c.add_argument("--start", required=True, help="YYYY-MM-DD o ISO 8601")
    c.add_argument("--end", help="YYYY-MM-DD o ISO 8601 (def. +1h / +1 dia)")
    c.add_argument("--desc")
    c.add_argument("--location")
    c.add_argument("--attendees", help="emails separados por coma")
    c.add_argument("--calendar", default="primary")
    c.add_argument("--notify", action="store_true", help="enviar invitaciones por correo")

    t = sub.add_parser("tasks-list", help="tareas pendientes")
    t.add_argument("--all", action="store_true", help="incluir completadas")
    t.add_argument("--list", dest="list_id", default="@default")
    t.add_argument("--lists", action="store_true", help="listar las listas de tareas")

    dr = sub.add_parser("drive-list", help="archivos recientes")
    dr.add_argument("n", nargs="?", type=int, default=10)
    dr.add_argument("--query", "-q", help="consulta Drive (ej. \"name contains 'tesis'\")")
    dr.add_argument("--folder", help="id de carpeta")

    d = sub.add_parser("docs-get", help="texto de un Google Doc")
    d.add_argument("id")

    s = sub.add_parser("sheets-get", help="valores de un rango")
    s.add_argument("id")
    s.add_argument("range")
    s.add_argument("--tsv", action="store_true", help="separar con tabuladores")

    a = p.parse_args()

    if a.cmd == "gmail-list":
        ok = gmail_list(a.n, a.query, a.unread)
    elif a.cmd == "gmail-send":
        body = sys.stdin.read() if a.body == "-" else a.body
        ok = gmail_send(a.to, a.subject, body, a.cc, a.bcc, a.html, a.dry_run)
    elif a.cmd == "cal-list":
        ok = cal_list(a.days, a.calendar)
    elif a.cmd == "cal-create":
        ok = cal_create(a.summary, a.start, a.end, a.desc, a.location,
                        a.attendees, a.calendar, a.notify)
    elif a.cmd == "tasks-list":
        ok = tasks_list(a.all, a.list_id, a.lists)
    elif a.cmd == "drive-list":
        ok = drive_list(a.n, a.query, a.folder)
    elif a.cmd == "docs-get":
        ok = docs_get(a.id)
    elif a.cmd == "sheets-get":
        ok = sheets_get(a.id, a.range, a.tsv)
    else:
        p.print_help()
        ok = False
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
