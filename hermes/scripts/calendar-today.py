#!/usr/bin/env python3
"""Eventos de hoy (o de N dias) en Google Calendar (solo lectura).

Uso:
  calendar-today.py
  calendar-today.py --days 3
"""
import sys
import os
import json
import time
import urllib.request
import urllib.parse
from datetime import datetime, time as dtime, timedelta

CRED = os.path.expanduser("~/.config/mcp-google-gmail/credentials.json")
_cache = {"token": None, "exp": 0}


def access_token():
    if _cache["token"] and time.time() < _cache["exp"]:
        return _cache["token"]
    c = json.load(open(CRED))
    data = urllib.parse.urlencode({
        "client_id": c["client_id"], "client_secret": c["client_secret"],
        "refresh_token": c["refresh_token"], "grant_type": "refresh_token",
    }).encode()
    req = urllib.request.Request("https://oauth2.googleapis.com/token", data=data)
    with urllib.request.urlopen(req, timeout=20) as r:
        j = json.load(r)
    _cache["token"] = j["access_token"]
    _cache["exp"] = time.time() + j.get("expires_in", 3600) - 60
    return _cache["token"]


def get(url):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + access_token()})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main():
    days = 1
    if "--days" in sys.argv:
        days = int(sys.argv[sys.argv.index("--days") + 1])
    now = datetime.now().astimezone()
    start = datetime.combine(now.date(), dtime.min).astimezone()
    end = start + timedelta(days=days)
    url = "https://www.googleapis.com/calendar/v3/calendars/primary/events?" + urllib.parse.urlencode({
        "timeMin": start.isoformat(), "timeMax": end.isoformat(),
        "singleEvents": "true", "orderBy": "startTime", "maxResults": 50,
    })
    items = get(url).get("items", [])
    print(f"{len(items)} evento(s) desde {start.date()} ({days} dia(s)):")
    for e in items:
        s = e.get("start", {})
        st = s.get("dateTime") or s.get("date")
        print(f"  {st}  {e.get('summary', '(sin titulo)')}")


if __name__ == "__main__":
    main()
