"""Comandos utiles de Telegram para Hermes: /status, /modelo, /telefono.

Solo diagnostico bajo demanda: no hace llamadas de fondo, no envia mensajes y
no toca la configuracion raiz. Cada comando devuelve un string que Hermes
renderiza como respuesta en el chat.

- ``/status``   -> servicios systemd del usuario + modelo configurado.
- ``/modelo``   -> modelo activo (config) + modelo vivo del router local.
- ``/telefono`` -> estado de ADB (dispositivos conectados).

Sin dependencias nuevas: solo stdlib + binarios ya presentes en la maquina
(``systemctl``, ``adb``, ``curl``). Fallo seguro: si algo falla, el comando
devuelve un texto explicando el fallo en vez de lanzar.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import urllib.request
from pathlib import Path
from typing import Optional

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
CONFIG_PATH = HERMES_HOME / "config.yaml"

# Servicios systemd (--user) que se muestran en /status.
STATUS_SERVICES = (
    "hermes-gateway",
    "hermes-free-router",
    "llama-router",
    "llm-unified",
    "study-platform",
    "mcp-proxy",
)

# Router local abierto (sin auth) para leer el modelo vivo.
LOCAL_ROUTER_URL = "http://127.0.0.1:8004/v1/models"

# Binarios (se resuelven por PATH o rutas conocidas).
ADB_CANDIDATES = (os.path.expanduser("~/.local/bin/adb"), "adb")


# --------------------------------------------------------------------------- #
# Lectura de config.yaml (sin PyYAML: solo el bloque top-level ``model:``)
# --------------------------------------------------------------------------- #
def _read_model_block() -> dict[str, str]:
    """Extrae default/provider/base_url del bloque ``model:`` de config.yaml.

    Parser minimo y tolerante: busca la linea ``model:`` sin indentar y lee las
    claves de 2 espacios que le siguen, hasta la siguiente clave sin indentar.
    No interpreta el resto del YAML.
    """
    out: dict[str, str] = {}
    try:
        lines = CONFIG_PATH.read_text(encoding="utf-8", errors="replace").splitlines()
    except Exception:
        return out

    in_block = False
    wanted = ("default", "provider", "base_url")
    for raw in lines:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        # Fin del bloque: una clave de nivel 0 que no sea ``model:``.
        if not raw.startswith((" ", "\t")):
            if re.match(r"^model:\s*$", raw):
                in_block = True
                continue
            if in_block:
                break
        if not in_block:
            continue
        m = re.match(r"^\s{2}([A-Za-z_]+):\s*(.+?)\s*$", raw)
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        if key in wanted and key not in out:
            out[key] = val.strip().strip('"').strip("'")
    return out


def _fmt_model() -> str:
    block = _read_model_block()
    default = block.get("default", "(sin definir)")
    provider = block.get("provider", "(sin definir)")
    base_url = block.get("base_url", "")
    lines = [
        f"Modelo configurado: {default}",
        f"Proveedor: {provider}",
    ]
    if base_url:
        lines.append(f"base_url: {base_url}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# /status
# --------------------------------------------------------------------------- #
def _service_states() -> list[tuple[str, str]]:
    states: list[tuple[str, str]] = []
    for svc in STATUS_SERVICES:
        try:
            res = subprocess.run(
                ["systemctl", "--user", "is-active", svc],
                capture_output=True, text=True, timeout=5,
            )
            state = (res.stdout or "").strip() or "desconocido"
        except Exception:
            state = "error"
        states.append((svc, state))
    return states


def handle_status(raw_args: str = "", **_kw) -> str:
    lines = ["*Servicios (systemd --user)*"]
    for svc, state in _service_states():
        icon = "🟢" if state == "active" else "🔴" if state in ("failed", "error") else "⚪"
        lines.append(f"{icon} {svc}: {state}")
    lines.append("")
    lines.append(_fmt_model())
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# /modelo
# --------------------------------------------------------------------------- #
def _live_local_model() -> Optional[str]:
    """Devuelve el id del modelo vivo del router local (8004), o None."""
    try:
        req = urllib.request.Request(LOCAL_ROUTER_URL, method="GET")
        with urllib.request.urlopen(req, timeout=3) as resp:
            data = json.loads(resp.read().decode("utf-8", "replace"))
        items = data.get("data") or []
        if items:
            first = items[0]
            model_id = first.get("id", "?")
            status = (first.get("status") or {}).get("value", "?")
            return f"{model_id} ({status})"
    except Exception:
        return None
    return None


def handle_modelo(raw_args: str = "", **_kw) -> str:
    lines = [_fmt_model()]
    live = _live_local_model()
    lines.append("")
    if live:
        lines.append(f"Router local (:8004) vivo: {live}")
    else:
        lines.append("Router local (:8004): no responde.")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# /telefono
# --------------------------------------------------------------------------- #
def _adb_bin() -> Optional[str]:
    for cand in ADB_CANDIDATES:
        if cand == "adb" or Path(cand).exists():
            return cand
    return None


def handle_telefono(raw_args: str = "", **_kw) -> str:
    adb = _adb_bin()
    if not adb:
        return "ADB no esta instalado (no se encontro `adb` en PATH ni en ~/.local/bin)."
    try:
        res = subprocess.run(
            [adb, "devices"], capture_output=True, text=True, timeout=8,
        )
    except Exception as exc:  # noqa: BLE001
        return f"ADB fallo al ejecutarse: {exc}"

    out = (res.stdout or "").strip()
    # Parsea las lineas tras "List of devices attached".
    devices: list[tuple[str, str]] = []
    for line in out.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices"):
            continue
        parts = line.split()
        if len(parts) >= 2:
            devices.append((parts[0], parts[1]))

    if not devices:
        return "📵 Telefono: ningun dispositivo ADB conectado."
    lines = ["📱 Telefono (ADB):"]
    for serial, state in devices:
        icon = "🟢" if state == "device" else "🟡" if state in ("unauthorized", "offline") else "⚪"
        lines.append(f"{icon} {serial}: {state}")
    return "\n".join(lines)


# --------------------------------------------------------------------------- #
# Registro
# --------------------------------------------------------------------------- #
def register(ctx) -> None:
    ctx.register_command(
        name="status",
        handler=handle_status,
        description="Servicios systemd del usuario y modelo configurado.",
        args_hint="",
    )
    ctx.register_command(
        name="modelo",
        handler=handle_modelo,
        description="Modelo activo (config) y modelo vivo del router local.",
        args_hint="",
    )
    ctx.register_command(
        name="telefono",
        handler=handle_telefono,
        description="Estado de ADB: dispositivos conectados.",
        args_hint="",
    )
    print("[telegram-commands] registrados: /status /modelo /telefono", flush=True)