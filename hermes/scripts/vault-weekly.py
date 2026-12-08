#!/usr/bin/env python3
"""Notas del vault modificadas en los ultimos N dias (solo lectura).

Uso:
  vault-weekly.py            -> ultimos 7 dias
  vault-weekly.py 30         -> ultimos 30 dias
  vault-weekly.py --days 3
"""
import sys
import os
import time
from pathlib import Path

VAULT = Path(os.path.expanduser("~/SegundoCerebro"))


def main():
    days = 7
    a = sys.argv[1:]
    if "--days" in a:
        days = int(a[a.index("--days") + 1])
    elif a and a[0].isdigit():
        days = int(a[0])
    cutoff = time.time() - days * 86400
    rows = []
    for p in VAULT.rglob("*.md"):
        try:
            m = p.stat().st_mtime
        except Exception:
            continue
        if m >= cutoff:
            rows.append((m, p.relative_to(VAULT)))
    rows.sort(reverse=True)
    print(f"{len(rows)} nota(s) modificadas en {days} dia(s):")
    for m, rel in rows:
        print(f"  {time.strftime('%Y-%m-%d %H:%M', time.localtime(m))}  {rel}")


if __name__ == "__main__":
    main()
