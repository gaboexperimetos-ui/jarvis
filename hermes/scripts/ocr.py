#!/usr/bin/env python3
"""OCR de una imagen con tesseract (sin dependencias nuevas).

Uso:
  ocr.py imagen.jpg
  ocr.py imagen.jpg --lang eng
  ocr.py imagen.jpg --lang spa+eng
"""
import sys
import subprocess


def langs():
    try:
        out = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, timeout=10).stdout
        return [l.strip() for l in out.splitlines()[1:] if l.strip()]
    except Exception:
        return []


def main():
    a = sys.argv[1:]
    if not a or a[0].startswith("--"):
        print(__doc__)
        return
    path = a[0]
    available = langs()
    lang = a[a.index("--lang") + 1] if "--lang" in a else ("spa+eng" if "spa" in available else "eng")
    r = subprocess.run(["tesseract", path, "stdout", "-l", lang], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        print("ERROR tesseract:", r.stderr.strip()[:300], file=sys.stderr)
        sys.exit(1)
    print(r.stdout.strip())


if __name__ == "__main__":
    main()
