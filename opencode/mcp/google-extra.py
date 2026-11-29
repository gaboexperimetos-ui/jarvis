#!/usr/bin/env python3
"""MCP local para las APIs de Google sin servidor propio instalado.

Cubre Calendar, Tasks, Contacts (People), Classroom y YouTube (solo lectura).
Usa el mismo OAuth que los MCP de Gmail/Drive: ~/.hermes/.env o el
credentials.json que escribe el MCP de Gmail. Solo biblioteca estándar.
"""

import datetime
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

CRED_FILE = "/home/gabo/.config/mcp-google-gmail/credentials.json"
ENV_FILE = os.environ.get("HERMES_ENV", "/home/gabo/.hermes/.env")

_token = {"value": None, "exp": 0}


def _load_creds():
    if os.path.exists(CRED_FILE):
        try:
            with open(CRED_FILE, encoding="utf-8") as fh:
                d = json.load(fh)
            if d.get("client_id") and d.get("client_secret") and d.get("refresh_token"):
                return d["client_id"], d["client_secret"], d["refresh_token"]
        except Exception:
            pass
    cid = sec = rt = None
    with open(ENV_FILE, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in "\"'":
                val = val[1:-1]
            if key == "GOOGLE_GMAIL_CLIENT_ID":
                cid = val
            elif key == "GOOGLE_GMAIL_CLIENT_SECRET":
                sec = val
            elif key == "GOOGLE_GMAIL_REFRESH_TOKEN":
                rt = val
    if not (cid and sec and rt):
        raise RuntimeError("faltan credenciales de Google en %s" % ENV_FILE)
    return cid, sec, rt


def access_token():
    if _token["value"] and time.time() < _token["exp"] - 60:
        return _token["value"]
    cid, sec, rt = _load_creds()
    data = urllib.parse.urlencode({
        "client_id": cid,
        "client_secret": sec,
        "refresh_token": rt,
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data)
    with urllib.request.urlopen(req, timeout=30) as resp:
        d = json.loads(resp.read().decode())
    _token["value"] = d["access_token"]
    _token["exp"] = time.time() + int(d.get("expires_in", 3600))
    return _token["value"]


def api(method, url, params=None, body=None):
    if params:
        url += ("&" if "?" in url else "?") + urllib.parse.urlencode(params)
    headers = {"Authorization": "Bearer " + access_token()}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode()
            return json.loads(raw) if raw.strip() else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode()
        try:
            msg = json.loads(raw)["error"].get("message", raw)
        except Exception:
            msg = raw
        raise RuntimeError("HTTP %s: %s" % (exc.code, str(msg)[:300]))


def _q(value, safe=""):
    return urllib.parse.quote(str(value), safe=safe)


def _now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z")


# --- Calendar ---------------------------------------------------------------

def calendar_list_calendars():
    return api("GET", "https://www.googleapis.com/calendar/v3/users/me/calendarList")


def calendar_list_events(calendar_id="primary", time_min=None, time_max=None,
                         max_results=20, q=None):
    params = {
        "singleEvents": "true",
        "orderBy": "startTime",
        "maxResults": int(max_results),
        "timeMin": time_min or _now(),
    }
    if time_max:
        params["timeMax"] = time_max
    if q:
        params["q"] = q
    cid = _q(calendar_id)
    return api("GET", "https://www.googleapis.com/calendar/v3/calendars/%s/events" % cid,
               params=params)


def _when(value, tz):
    value = str(value)
    if len(value) == 10:
        return {"date": value}
    out = {"dateTime": value}
    if tz:
        out["timeZone"] = tz
    return out


def calendar_create_event(summary, start, end, calendar_id="primary",
                          description=None, location=None, timezone=None):
    body = {"summary": summary, "start": _when(start, timezone),
            "end": _when(end, timezone)}
    if description:
        body["description"] = description
    if location:
        body["location"] = location
    cid = _q(calendar_id)
    return api("POST", "https://www.googleapis.com/calendar/v3/calendars/%s/events" % cid,
               body=body)


# --- Tasks ------------------------------------------------------------------

def tasks_list_tasklists():
    return api("GET", "https://tasks.googleapis.com/tasks/v1/users/@me/lists")


def tasks_list_tasks(tasklist="@default", show_completed=False, max_results=50):
    tl = _q(tasklist, safe="@")
    params = {
        "showCompleted": "true" if show_completed else "false",
        "maxResults": int(max_results),
    }
    return api("GET", "https://tasks.googleapis.com/tasks/v1/lists/%s/tasks" % tl,
               params=params)


def tasks_create_task(title, tasklist="@default", notes=None, due=None):
    tl = _q(tasklist, safe="@")
    body = {"title": title}
    if notes:
        body["notes"] = notes
    if due:
        due = str(due)
        body["due"] = due if len(due) > 10 else due + "T00:00:00.000Z"
    return api("POST", "https://tasks.googleapis.com/tasks/v1/lists/%s/tasks" % tl,
               body=body)


def tasks_complete_task(task_id, tasklist="@default"):
    tl = _q(tasklist, safe="@")
    tid = _q(task_id)
    return api("PATCH", "https://tasks.googleapis.com/tasks/v1/lists/%s/tasks/%s" % (tl, tid),
               body={"status": "completed"})


# --- Contacts (People API) --------------------------------------------------

def contacts_list(max_results=50, page_token=None):
    params = {"personFields": "names,emailAddresses,phoneNumbers",
              "pageSize": int(max_results)}
    if page_token:
        params["pageToken"] = page_token
    return api("GET", "https://people.googleapis.com/v1/people/me/connections",
               params=params)


def contacts_search(query, max_results=20):
    params = {"query": query,
              "readMask": "names,emailAddresses,phoneNumbers",
              "pageSize": int(max_results)}
    return api("GET", "https://people.googleapis.com/v1/people:searchContacts",
               params=params)


# --- Classroom --------------------------------------------------------------

def classroom_courses(max_results=50):
    return api("GET", "https://classroom.googleapis.com/v1/courses",
               params={"courseStates": "ACTIVE", "pageSize": int(max_results)})


def _course_part(part, course_id, max_results):
    cid = _q(course_id)
    return api("GET", "https://classroom.googleapis.com/v1/courses/%s/%s" % (cid, part),
               params={"pageSize": int(max_results)})


def classroom_coursework(course_id, max_results=50):
    return _course_part("courseWork", course_id, max_results)


def classroom_announcements(course_id, max_results=50):
    return _course_part("announcements", course_id, max_results)


def classroom_students(course_id, max_results=50):
    return _course_part("students", course_id, max_results)


# --- YouTube (solo lectura) -------------------------------------------------

def youtube_search(query, max_results=10):
    params = {"part": "snippet", "type": "video", "q": query,
              "maxResults": int(max_results)}
    data = api("GET", "https://www.googleapis.com/youtube/v3/search", params=params)
    items = []
    for it in data.get("items", []):
        sn = it.get("snippet", {})
        items.append({
            "video_id": (it.get("id") or {}).get("videoId"),
            "title": sn.get("title"),
            "channel": sn.get("channelTitle"),
            "published_at": sn.get("publishedAt"),
        })
    return {"items": items}


def youtube_video_details(video_id):
    params = {"part": "snippet,statistics,contentDetails", "id": video_id}
    return api("GET", "https://www.googleapis.com/youtube/v3/videos", params=params)


HANDLERS = {
    "calendar_list_calendars": calendar_list_calendars,
    "calendar_list_events": calendar_list_events,
    "calendar_create_event": calendar_create_event,
    "tasks_list_tasklists": tasks_list_tasklists,
    "tasks_list_tasks": tasks_list_tasks,
    "tasks_create_task": tasks_create_task,
    "tasks_complete_task": tasks_complete_task,
    "contacts_list": contacts_list,
    "contacts_search": contacts_search,
    "classroom_courses": classroom_courses,
    "classroom_coursework": classroom_coursework,
    "classroom_announcements": classroom_announcements,
    "classroom_students": classroom_students,
    "youtube_search": youtube_search,
    "youtube_video_details": youtube_video_details,
}


def _tool(name, description, properties=None, required=None):
    schema = {"type": "object", "properties": properties or {}}
    if required:
        schema["required"] = required
    return {"name": name, "description": description, "inputSchema": schema}


TOOLS = [
    _tool("calendar_list_calendars", "Lista los calendarios de la cuenta de Google."),
    _tool("calendar_list_events",
          "Lista eventos de un calendario. Fechas en RFC3339, por ejemplo 2026-11-29T00:00:00-05:00.",
          {"calendar_id": {"type": "string", "description": "Id del calendario; por defecto primary."},
           "time_min": {"type": "string", "description": "Inicio del rango en RFC3339."},
           "time_max": {"type": "string", "description": "Fin del rango en RFC3339."},
           "max_results": {"type": "integer", "description": "Máximo de eventos (1-250)."},
           "q": {"type": "string", "description": "Texto a buscar."}}),
    _tool("calendar_create_event",
          "Crea un evento. start y end aceptan fecha (YYYY-MM-DD) o fecha-hora RFC3339.",
          {"summary": {"type": "string", "description": "Título del evento."},
           "start": {"type": "string", "description": "Inicio (fecha o RFC3339)."},
           "end": {"type": "string", "description": "Fin (fecha o RFC3339)."},
           "calendar_id": {"type": "string", "description": "Calendario destino; por defecto primary."},
           "description": {"type": "string", "description": "Descripción."},
           "location": {"type": "string", "description": "Lugar."},
           "timezone": {"type": "string", "description": "Zona horaria, por ejemplo America/Guayaquil."}},
          ["summary", "start", "end"]),
    _tool("tasks_list_tasklists", "Lista las listas de tareas de Google Tasks."),
    _tool("tasks_list_tasks",
          "Lista tareas de una lista (por defecto @default).",
          {"tasklist": {"type": "string", "description": "Id de la lista; por defecto @default."},
           "show_completed": {"type": "boolean", "description": "Incluir completadas."},
           "max_results": {"type": "integer", "description": "Máximo de tareas (1-100)."}}),
    _tool("tasks_create_task",
          "Crea una tarea.",
          {"title": {"type": "string", "description": "Título de la tarea."},
           "tasklist": {"type": "string", "description": "Lista destino; por defecto @default."},
           "notes": {"type": "string", "description": "Notas."},
           "due": {"type": "string", "description": "Vencimiento (YYYY-MM-DD o RFC3339)."}},
          ["title"]),
    _tool("tasks_complete_task",
          "Marca una tarea como completada.",
          {"task_id": {"type": "string", "description": "Id de la tarea."},
           "tasklist": {"type": "string", "description": "Lista; por defecto @default."}},
          ["task_id"]),
    _tool("contacts_list",
          "Lista contactos de Google Contacts.",
          {"max_results": {"type": "integer", "description": "Máximo de contactos (1-1000)."},
           "page_token": {"type": "string", "description": "Token de página."}}),
    _tool("contacts_search",
          "Busca contactos por nombre, correo o teléfono.",
          {"query": {"type": "string", "description": "Texto a buscar."},
           "max_results": {"type": "integer", "description": "Máximo de resultados."}},
          ["query"]),
    _tool("classroom_courses", "Lista los cursos activos de Google Classroom."),
    _tool("classroom_coursework",
          "Lista las tareas de un curso de Classroom.",
          {"course_id": {"type": "string", "description": "Id del curso."},
           "max_results": {"type": "integer", "description": "Máximo de resultados."}},
          ["course_id"]),
    _tool("classroom_announcements",
          "Lista los anuncios de un curso de Classroom.",
          {"course_id": {"type": "string", "description": "Id del curso."},
           "max_results": {"type": "integer", "description": "Máximo de resultados."}},
          ["course_id"]),
    _tool("classroom_students",
          "Lista los alumnos de un curso de Classroom.",
          {"course_id": {"type": "string", "description": "Id del curso."},
           "max_results": {"type": "integer", "description": "Máximo de resultados."}},
          ["course_id"]),
    _tool("youtube_search",
          "Busca videos en YouTube (solo lectura).",
          {"query": {"type": "string", "description": "Texto a buscar."},
           "max_results": {"type": "integer", "description": "Máximo de resultados."}},
          ["query"]),
    _tool("youtube_video_details",
          "Devuelve detalles y estadísticas de un video.",
          {"video_id": {"type": "string", "description": "Id del video."}},
          ["video_id"]),
]


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def handle(req):
    method = req.get("method")
    rid = req.get("id")
    if method == "initialize":
        proto = (req.get("params") or {}).get("protocolVersion", "2024-11-05")
        send({"jsonrpc": "2.0", "id": rid, "result": {
            "protocolVersion": proto,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "google-extra", "version": "1.0.0"},
        }})
    elif method == "notifications/initialized":
        return
    elif method == "ping":
        send({"jsonrpc": "2.0", "id": rid, "result": {}})
    elif method == "tools/list":
        send({"jsonrpc": "2.0", "id": rid, "result": {"tools": TOOLS}})
    elif method == "tools/call":
        params = req.get("params") or {}
        name = params.get("name")
        args = params.get("arguments") or {}
        fn = HANDLERS.get(name)
        if fn is None:
            send({"jsonrpc": "2.0", "id": rid, "error": {
                "code": -32602, "message": "herramienta desconocida: %s" % name}})
            return
        try:
            result = fn(**args)
            send({"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False, indent=2)}],
                "isError": False}})
        except Exception as exc:
            send({"jsonrpc": "2.0", "id": rid, "result": {
                "content": [{"type": "text", "text": "ERROR: %s" % exc}],
                "isError": True}})
    elif rid is not None:
        send({"jsonrpc": "2.0", "id": rid, "error": {
            "code": -32601, "message": "método no soportado: %s" % method}})


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except Exception:
            continue
        handle(req)


if __name__ == "__main__":
    main()
