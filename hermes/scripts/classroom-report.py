#!/usr/bin/env python3
"""Informe de Classroom para Hermes (determinista, solo lectura).

Lista cursos activos, tareas con dueDate en los proximos 10 dias (TURNED_IN = entregado,
CREATED = pendiente) y anuncios recientes. Salida JSON o texto.

Reutiliza el token OAuth de ~/.config/mcp-google-gmail/credentials.json y el patron de classroom.py.
No edita classroom.py.

Uso:
  classroom-report.py            -> texto legible
  classroom-report.py --json     -> JSON
"""
import sys, os, json, time, urllib.request, urllib.parse, urllib.error
from datetime import datetime, timezone, timedelta

CRED = os.path.expanduser("~/.config/mcp-google-gmail/credentials.json")
API = "https://classroom.googleapis.com/v1"
_cache = {"token": None, "exp": 0}


def access_token():
    if _cache["token"] and time.time() < _cache["exp"]:
        return _cache["token"]
    c = json.load(open(CRED))
    data = urllib.parse.urlencode({
        "client_id": c["client_id"], "client_secret": c["client_secret"],
        "refresh_token": c["refresh_token"], "grant_type": "refresh_token",
    }).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=data), timeout=20) as r:
        j = json.load(r)
    _cache["token"] = j["access_token"]; _cache["exp"] = time.time() + j.get("expires_in", 3600) - 60
    return _cache["token"]


def get(path, params=None):
    url = API + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + access_token()})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def report():
    courses = get("/courses", {"pageSize": 30}).get("courses", [])
    seen = set(); activos = []
    for c in courses:
        if c.get("id") in seen:
            continue
        seen.add(c.get("id"))
        if c.get("state", "ACTIVE") == "ACTIVE":
            activos.append(c)
    now = datetime.now(timezone.utc)
    limite = now + timedelta(days=10)
    tareas = []
    for c in activos:
        cid = c["id"]
        try:
            cw = get(f"/courses/{cid}/courseWork").get("courseWork", [])
        except Exception:
            cw = []
        for w in cw:
            due = w.get("dueDate")
            if not due:
                continue
            try:
                dt = datetime(due.get("year", 1970), due.get("month", 1), due.get("day", 1), tzinfo=timezone.utc)
            except Exception:
                continue
            if now <= dt <= limite:
                tareas.append({"curso": c.get("name"), "titulo": w.get("title"), "due": dt.isoformat(),
                               "estado": "entregado" if w.get("state") == "TURNED_IN" else "pendiente"})
        try:
            an = get(f"/courses/{cid}/announcements").get("announcements", [])
        except Exception:
            an = []
        for a in an[:3]:
            tareas.append({"curso": c.get("name"), "anuncio": a.get("text", "")[:120], "fecha": a.get("creationTime")})
    return {"cursos": [c.get("name") for c in activos], "tareas_proximas": [t for t in tareas if "titulo" in t],
            "anuncios": [t for t in tareas if "anuncio" in t]}


def main():
    r = report()
    if "--json" in sys.argv:
        print(json.dumps(r, ensure_ascii=False, indent=1)); return
    print("CURSOS:", ", ".join(r["cursos"]) or "(ninguno)")
    print("\nTAREAS PROXIMAS (10 dias):")
    for t in r["tareas_proximas"]:
        print(f"  [{t['estado']}] {t['titulo']} — {t['curso']} (vence {t['due'][:10]})")
    if not r["tareas_proximas"]:
        print("  (ninguna)")
    print("\nANUNCIOS RECIENTES:")
    for a in r["anuncios"]:
        print(f"  {a['curso']}: {a['anuncio']}")
    if not r["anuncios"]:
        print("  (ninguno)")


if __name__ == "__main__":
    main()