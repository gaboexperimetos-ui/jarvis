#!/usr/bin/env python3
"""Correo no leido de Gmail (solo lectura).

Uso:
  gmail-unread.py        -> 10 mas recientes no leidos
  gmail-unread.py 25
"""
import sys
import os
import json
import time
import urllib.request
import urllib.parse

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
    n = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 10
    url = "https://gmail.googleapis.com/gmail/v1/users/me/messages?" + urllib.parse.urlencode(
        {"q": "is:unread", "maxResults": n})
    j = get(url)
    ids = [m["id"] for m in j.get("messages", [])]
    print(f"No leidos (estimado): {j.get('resultSizeEstimate', '?')}")
    for mid in ids:
        d = get(f"https://gmail.googleapis.com/gmail/v1/users/me/messages/{mid}?format=metadata")
        hd = {x["name"]: x["value"] for x in d.get("payload", {}).get("headers", [])}
        print(f"  {hd.get('From', '?')[:40]} | {hd.get('Subject', '?')[:60]} | {hd.get('Date', '')[:16]}")


if __name__ == "__main__":
    main()
