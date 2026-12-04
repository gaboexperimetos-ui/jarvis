"""free-rotator: comando /free-status para ver qué API free está viva.

El failover real lo ejecuta Hermes con la cadena ``fallback_providers``
(OpenRouter -> FreeLLMAPI -> bonsai local). Este plugin solo expone un
diagnóstico bajo demanda, sin llamadas de fondo ni telemetría.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
SCRIPT = HERMES_HOME / "scripts" / "free-health.py"


def _python() -> str:
    for candidate in (sys.executable, "python3"):
        if candidate and (candidate == "python3" or Path(candidate).exists()):
            return candidate
    return "python3"


def handle_free_status(raw_args: str = "", **_kw) -> str:
    if not SCRIPT.is_file():
        return f"No existe el comprobador: {SCRIPT}"
    cmd = [_python(), str(SCRIPT)]
    if "--json" in (raw_args or ""):
        cmd.append("--json")
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=180,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"},
        )
    except subprocess.TimeoutExpired:
        return "El comprobador de proveedores agotó el tiempo (180 s)."
    except Exception as exc:  # noqa: BLE001
        return f"El comprobador falló: {exc}"
    out = (result.stdout or "").strip()
    err = (result.stderr or "").strip()
    if result.returncode != 0 and not out:
        return f"El comprobador falló ({result.returncode}): {err[-500:]}"
    return out or json.dumps({"results": []}, ensure_ascii=False)


def register(ctx) -> None:
    ctx.register_command(
        name="free-status",
        handler=handle_free_status,
        description="Muestra qué proveedores free responden ahora (OpenRouter, FreeLLMAPI, bonsai).",
        args_hint="[--json]",
    )
