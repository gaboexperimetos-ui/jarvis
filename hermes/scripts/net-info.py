#!/usr/bin/env python3
"""Informacion de red: interfaces, IP, puerta de enlace, DNS y conectividad.

Uso:
  net-info.py           -> resumen
  net-info.py --json    -> JSON
"""
import sys
import json
import subprocess


def run(*cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return ""


def interfaces():
    out = {}
    for line in run("ip", "-4", "-o", "addr", "show").splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        name = parts[1]
        for i, tok in enumerate(parts):
            if tok == "inet" and i + 1 < len(parts):
                out.setdefault(name, []).append(parts[i + 1])
    return out


def dns():
    servers = []
    try:
        for line in open("/etc/resolv.conf"):
            if line.startswith("nameserver"):
                servers.append(line.split()[1])
    except Exception:
        pass
    return servers


def main():
    gw = ""
    for line in run("ip", "route", "show", "default").splitlines():
        gw = line
        break
    r = {
        "interfaces": interfaces(),
        "gateway": gw.strip(),
        "dns": dns(),
        "internet": subprocess.run(["ping", "-c", "1", "-W", "2", "1.1.1.1"],
                                   capture_output=True).returncode == 0,
    }
    if "--json" in sys.argv:
        print(json.dumps(r, ensure_ascii=False, indent=1))
        return
    for name, ips in r["interfaces"].items():
        print(f"{name}: {', '.join(ips)}")
    print("Puerta de enlace:", r["gateway"] or "n/d")
    print("DNS:", ", ".join(r["dns"]) or "n/d")
    print("Internet:", "sí" if r["internet"] else "no")


if __name__ == "__main__":
    main()
