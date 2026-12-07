#!/usr/bin/env python3
"""Titulares de RSS/Atom sin dependencias.

Uso:
  rss-news.py            -> 5 por fuente
  rss-news.py 8          -> 8 por fuente
  rss-news.py --json     -> JSON
  rss-news.py --only=bbc -> solo fuentes cuyo nombre contenga "bbc"
"""
import sys
import json
import urllib.request
import xml.etree.ElementTree as ET

FEEDS = {
    "BBC Mundo": "https://feeds.bbci.co.uk/mundo/rss.xml",
    "El Pais": "https://feeds.elpais.com/mrss-s/pages/ep/site/elpais.com/portada",
    "NASA": "https://www.nasa.gov/rss/dyn/breaking_news.rss",
    "Hacker News": "https://hnrss.org/frontpage",
    "Xataka": "https://www.xataka.com/feedburner.xml",
}


def parse(url, limit=5):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 Hermes/1.0"})
    with urllib.request.urlopen(req, timeout=15) as r:
        root = ET.fromstring(r.read())
    items = []
    for it in root.iter():
        tag = it.tag.split("}")[-1]
        if tag not in ("item", "entry"):
            continue

        def txt(name):
            for ch in it:
                if ch.tag.split("}")[-1] == name:
                    return (ch.text or "").strip()
            return ""

        title = txt("title")
        link = txt("link")
        if not link:
            for ch in it:
                if ch.tag.split("}")[-1] == "link":
                    link = ch.get("href") or (ch.text or "")
        if title:
            items.append({"title": title, "link": link})
        if len(items) >= limit:
            break
    return items


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    n = int(args[0]) if args and args[0].isdigit() else 5
    only = next((a for a in sys.argv[1:] if a.startswith("--only=")), None)
    out = {}
    for name, url in FEEDS.items():
        if only and only.split("=", 1)[1].lower() not in name.lower():
            continue
        try:
            out[name] = parse(url, n)
        except Exception as e:
            out[name] = [{"error": str(e)}]
    if "--json" in sys.argv:
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return
    for name, items in out.items():
        print(f"## {name}")
        for it in items:
            if "error" in it:
                print("  (error:", it["error"][:60], ")")
            else:
                print(f"  - {it['title']}")


if __name__ == "__main__":
    main()
