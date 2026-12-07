#!/usr/bin/env python3
"""Estado del sistema: CPU, RAM, disco, temperatura y servicios.

Uso:
  sys-snapshot.py          -> texto
  sys-snapshot.py --json   -> JSON
"""
import os
import sys
import json
import shutil
import subprocess

SERVICES = [
    "hermes-gateway", "hermes-free-router", "jarvis-bridge",
    "jarvis-voice", "llama-router", "study-platform",
]


def mem():
    d = {}
    for line in open("/proc/meminfo"):
        k, v = line.split(":", 1)
        d[k.strip()] = v.strip()

    def kb(k):
        return int(d.get(k, "0 kB").split()[0])

    total = kb("MemTotal")
    avail = kb("MemAvailable")
    return {
        "total_mb": total // 1024,
        "usado_mb": (total - avail) // 1024,
        "pct": round(100 * (total - avail) / total, 1) if total else 0,
    }


def temps():
    out = []
    for base in ("/sys/class/thermal", "/sys/class/hwmon"):
        for root, _, files in os.walk(base):
            for f in files:
                if f.startswith("temp") and f.endswith("_input"):
                    try:
                        v = int(open(os.path.join(root, f)).read().strip()) / 1000
                        if 10 < v < 120:
                            out.append(round(v, 1))
                    except Exception:
                        pass
    return sorted(set(out))[-3:]


def main():
    load = os.getloadavg()
    du = shutil.disk_usage("/")
    svc = {}
    for s in SERVICES:
        try:
            svc[s] = subprocess.run(
                ["systemctl", "--user", "is-active", s],
                capture_output=True, text=True, timeout=5,
            ).stdout.strip()
        except Exception:
            svc[s] = "?"
    r = {
        "load": load,
        "mem": mem(),
        "disco": {
            "total_gb": round(du.total / 1e9, 1),
            "libre_gb": round(du.free / 1e9, 1),
            "pct": round(100 * du.used / du.total, 1),
        },
        "temp_c": temps(),
        "servicios": svc,
    }
    if "--json" in sys.argv:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return
    print(f"CPU load: {load[0]:.2f} {load[1]:.2f} {load[2]:.2f}")
    print(f"RAM: {r['mem']['usado_mb']} / {r['mem']['total_mb']} MB ({r['mem']['pct']}%)")
    print(f"Disco /: {r['disco']['libre_gb']} GB libres de {r['disco']['total_gb']} GB "
          f"({r['disco']['pct']}% usado)")
    print("Temp: " + (", ".join(f"{t}°C" for t in r["temp_c"]) or "n/d"))
    print("Servicios:")
    for k, v in svc.items():
        print(f"  {k}: {v}")


if __name__ == "__main__":
    main()
