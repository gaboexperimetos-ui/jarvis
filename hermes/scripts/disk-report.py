#!/usr/bin/env python3
"""Uso de disco y entradas mas pesadas (solo lectura).

Uso:
  disk-report.py                 -> home, top 10
  disk-report.py /ruta 15        -> ruta, top 15
"""
import sys
import os
import subprocess

UNITS = {"": 1, "K": 1024, "M": 1024 ** 2, "G": 1024 ** 3, "T": 1024 ** 4, "P": 1024 ** 5}


def human(n):
    for u in ("B", "K", "M", "G", "T", "P"):
        if n < 1024:
            return f"{n:.0f}{u}"
        n /= 1024
    return f"{n:.1f}P"


def to_bytes(s):
    mult = UNITS.get(s[-1] if s[-1] in "KMGTP" else "", 1)
    num = s[:-1] if s[-1] in "KMGTP" else s
    return float(num) * mult


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    path = os.path.expanduser(a[0]) if a else os.path.expanduser("~")
    n = int(a[1]) if len(a) > 1 and a[1].isdigit() else 10
    df = subprocess.run(["df", "-h", path], capture_output=True, text=True).stdout
    print(df.strip())
    print()
    try:
        r = subprocess.run(["du", "-xhd1", path], capture_output=True, text=True, timeout=180)
    except Exception as e:
        print("ERROR du:", e, file=sys.stderr)
        return
    rows = []
    for line in r.stdout.splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        try:
            rows.append((to_bytes(parts[0]), parts[1]))
        except Exception:
            continue
    rows.sort(reverse=True)
    for b, p in rows[:n]:
        print(f"{human(b):>8}  {p}")


if __name__ == "__main__":
    main()
