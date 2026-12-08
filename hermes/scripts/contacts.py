#!/usr/bin/env python3
"""Contactos de Google (People API). Solo lectura.

Uso:
  contacts.py list [n]
  contacts.py search <texto>
  contacts.py --json
"""
import sys
import os
import json
import time
import urllib.request
import urllib.parse
import urllib.error

CRED = os.path.expanduser("~/.config/mcp-google-gmail/credentials.json")
API = "https://people.googleapis.com/v1"
FIELDS = "names,emailAddresses,phoneNumbers"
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


def shape(p):
    return {
        "nombre": (p.get("names") or [{}])[0].get("displayName"),
        "emails": [e.get("value") for e in p.get("emailAddresses", [])],
        "telefonos": [t.get("value") for t in p.get("phoneNumbers", [])],
    }


def list_contacts(n=50):
    url = API + "/people/me/connections?" + urllib.parse.urlencode(
        {"pageSize": n, "personFields": FIELDS})
    return [shape(p) for p in get(url).get("connections", [])]


def search(q):
    url = API + "/people:searchContacts?" + urllib.parse.urlencode(
        {"query": q, "readMask": FIELDS, "pageSize": 10})
    return [shape(r.get("person", {})) for r in get(url).get("results", [])]


def main():
    a = sys.argv[1:]
    try:
        if a and a[0] == "search":
            res = search(" ".join(a[1:]))
        else:
            n = int(a[1]) if len(a) > 1 and a[0] == "list" and a[1].isdigit() else 50
            res = list_contacts(n)
    except Exception as e:
        print("ERROR contactos:", e, file=sys.stderr)
        sys.exit(1)
    if "--json" in sys.argv:
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return
    for c in res:
        print(f"{c['nombre'] or '(sin nombre)'} · {', '.join(c['emails']) or '-'} · "
              f"{', '.join(c['telefonos']) or '-'}")


if __name__ == "__main__":
    main()
