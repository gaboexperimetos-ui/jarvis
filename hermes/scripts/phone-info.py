#!/usr/bin/env python3
"""Estado del telefono por ADB (solo lectura).

Uso:
  phone-info.py          -> texto
  phone-info.py --json   -> JSON
"""
import sys
import re
import json
import shutil
import subprocess


def adb():
    exe = shutil.which("adb") or "/home/gabo/.local/bin/adb"
    devs = subprocess.run([exe, "devices"], capture_output=True, text=True, timeout=10).stdout
    for line in devs.splitlines()[1:]:
        if "\tdevice" in line:
            return exe, line.split("\t")[0]
    return exe, None


def sh(exe, serial, *args):
    return subprocess.run([exe, "-s", serial, *args], capture_output=True, text=True, timeout=20).stdout


def main():
    exe, serial = adb()
    if not serial:
        print("Sin dispositivo ADB conectado.", file=sys.stderr)
        sys.exit(1)
    bat = sh(exe, serial, "shell", "dumpsys", "battery")
    level = re.search(r"level:\s*(\d+)", bat)
    status = re.search(r"status:\s*(\d+)", bat)
    temp = re.search(r"temperature:\s*(\d+)", bat)
    power = sh(exe, serial, "shell", "dumpsys", "power")
    screen = "ON" if "Display Power: state=ON" in power else "OFF" if "Display Power" in power else "?"
    r = {
        "serial": serial,
        "bateria_pct": int(level.group(1)) if level else None,
        "estado": status.group(1) if status else None,
        "temp_c": round(int(temp.group(1)) / 10, 1) if temp else None,
        "pantalla": screen,
    }
    if "--json" in sys.argv:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return
    print(f"Dispositivo: {serial}")
    print(f"Batería: {r['bateria_pct']}% · temp {r['temp_c']}°C · estado {r['estado']} · pantalla {screen}")
    df = sh(exe, serial, "shell", "df", "-h", "/data")
    lines = [l for l in df.splitlines() if "/data" in l]
    if lines:
        print("Almacenamiento:", " ".join(lines[0].split()[1:4]))


if __name__ == "__main__":
    main()
