#!/usr/bin/env python3
"""Extrae texto de un PDF con pdftotext (sin dependencias nuevas).

Uso:
  pdf-text.py archivo.pdf
  pdf-text.py archivo.pdf --pages 1-3
  pdf-text.py archivo.pdf --max 2000
"""
import sys
import subprocess


def main():
    a = sys.argv[1:]
    if not a or a[0].startswith("--"):
        print(__doc__)
        return
    path = a[0]
    pages = None
    if "--pages" in a:
        spec = a[a.index("--pages") + 1]
        pages = spec.split("-") if "-" in spec else [spec, spec]
    limit = None
    if "--max" in a:
        limit = int(a[a.index("--max") + 1])
    cmd = ["pdftotext", "-layout"]
    if pages:
        cmd += ["-f", pages[0], "-l", pages[1]]
    cmd += [path, "-"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print("ERROR pdftotext:", r.stderr.strip(), file=sys.stderr)
        sys.exit(1)
    text = r.stdout.strip()
    if limit:
        text = text[:limit]
    print(text)


if __name__ == "__main__":
    main()
