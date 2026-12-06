#!/usr/bin/env python3
"""CLI unificado de Google para Hermes (Gmail, Calendar, Tasks, Drive, Docs, Sheets).

Reutiliza el refresh_token de ~/.config/mcp-google-gmail/credentials.json.
Solo stdlib (urllib). No instala dependencias.

Uso:
  google.py gmail-list [n]
  google.py gmail-send --to a@b.c --subject "S" --body "..."
  google.py cal-list [days]
  google.py cal-create --summary "S" --start 2026-12-07T09:00:00 --end 2026-12-07T10:00:00
  google.py tasks-list
  google.py drive-list [n]
  google.py docs-get <fileId>
  google.py sheets-get <spreadsheetId> <range>
"""
import sys, os, json, time, urllib.request, urllib.parse, urllib.error

CRED = os.path.expanduser("~/.config/mcp-google-gmail/credentials.json")
TOKEN_URL = "https://oauth2.googleapis.com/token"
_cache = {"token": None, "exp": 0}


def _load():
    with open(CRED) as f:
        return json.load(f)


def access_token():
    if _cache["token"] and time.time() < _cache["exp"]:
        return _cache["token"]
    c = _load()
    data = urllib.parse.urlencode({
        "client_id": c["client_id"],
        "client_secret": c["client_secret"],
        "refresh_token": c["refresh_token"],
        "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request(TOKEN_URL, data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        j = json.load(r)
    _cache["token"] = j["access_token"]
    _cache["exp"] = time.time() + j.get("expires_in", 3600) - 60
    return _cache["token"]


def api(method, url, body=None, headers=None):
    h = {"Authorization": "Bearer " + access_token()}
    if headers:
        h.update(headers)
    data = json.dumps(body).encode() if body is not None else None
    if body is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read().decode()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        print(f"HTTP {e.code}: {e.read().decode()[:300]}", file=sys.stderr)
        raise


def gmail_list(n=5):
    url = "https://gmail.googleapis.com/gmail/v1/users/me/messages?maxResults=%d" % n
    j = api("GET", url)
    out = []
    for m in j.get("messages", []):
        mid = m["id"]
        d = api("GET", f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}?format=metadata")
        hd = {x["name"]: x["value"] for x in d.get("payload", {}).get("headers", [])}
        out.append({"id": mid, "from": hd.get("From"), "subject": hd.get("Subject"), "date": hd.get("Date")})
    return out


def gmail_send(to, subject, body):
    import base64
    raw = f"To: {to}\r\nSubject: {subject}\r\nContent-Type: text/plain; charset=utf-8\r\n\r\n{body}"
    b = base64.urlsafe_b64encode(raw.encode()).decode()
    return api("POST", "https://gmail.googleapis.com/gmail/v1/users/me/messages/send", {"raw": b})


def cal_list(days=7):
    t = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    t2 = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() + days * 86400))
    url = ("https://www.googleapis.com/calendar/v3/calendars/primary/events?timeMin=%s&timeMax=%s"
           "&singleEvents=true&orderBy=startTime&maxResults=25" % (urllib.parse.quote(t), urllib.parse.quote(t2)))
    j = api("GET", url)
    return [{"summary": e.get("summary"), "start": e.get("start"), "id": e.get("id")} for e in j.get("items", [])]


def cal_create(summary, start, end):
    body = {"summary": summary, "start": {"dateTime": start}, "end": {"dateTime": end}}
    return api("POST", "https://www.googleapis.com/calendar/v3/calendars/primary/events", body)


def tasks_list():
    lists = api("GET", "https://tasks.googleapis.com/tasks/v1/users/@me/lists").get("items", [])
    if not lists:
        return []
    tid = lists[0]["id"]
    j = api("GET", f"https://tasks.googleapis.com/tasks/v1/lists/{tid}/tasks?showCompleted=false&maxResults=25")
    return [{"title": t.get("title"), "due": t.get("due"), "status": t.get("status")} for t in j.get("items", [])]


def drive_list(n=10):
    url = ("https://www.googleapis.com/drive/v3/files?pageSize=%d&fields=files(id,name,mimeType,modifiedTime)"
           "&orderBy=modifiedTime%%20desc" % n)
    return api("GET", url).get("files", [])


def docs_get(fid):
    return api("GET", f"https://docs.googleapis.com/v1/documents/{fid}")


def sheets_get(sid, rng):
    url = f"https://sheets.googleapis.com/v4/spreadsheets/{sid}/values/{urllib.parse.quote(rng)}"
    return api("GET", url)


def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__); return
    cmd = a[0]
    try:
        if cmd == "gmail-list":
            print(json.dumps(gmail_list(int(a[1]) if len(a) > 1 else 5), ensure_ascii=False, indent=1))
        elif cmd == "gmail-send":
            to = a[a.index("--to") + 1]; subj = a[a.index("--subject") + 1]; body = a[a.index("--body") + 1]
            print(json.dumps(gmail_send(to, subj, body), ensure_ascii=False)[:200])
        elif cmd == "cal-list":
            print(json.dumps(cal_list(int(a[1]) if len(a) > 1 else 7), ensure_ascii=False, indent=1))
        elif cmd == "cal-create":
            print(json.dumps(cal_create(a[a.index("--summary") + 1], a[a.index("--start") + 1], a[a.index("--end") + 1]), ensure_ascii=False)[:200])
        elif cmd == "tasks-list":
            print(json.dumps(tasks_list(), ensure_ascii=False, indent=1))
        elif cmd == "drive-list":
            print(json.dumps(drive_list(int(a[1]) if len(a) > 1 else 10), ensure_ascii=False, indent=1))
        elif cmd == "docs-get":
            print(json.dumps(docs_get(a[1]), ensure_ascii=False)[:400])
        elif cmd == "sheets-get":
            print(json.dumps(sheets_get(a[1], a[2]), ensure_ascii=False, indent=1))
        else:
            print(__doc__)
    except Exception as e:
        print("ERROR:", e, file=sys.stderr); sys.exit(1)


if __name__ == "__main__":
    main()