"""Escalado al modelo local (bonsai-9b) para lo sensible y las negativas.

Dos modos, en este orden:

1. **Proactivo (pre_llm_call).** Si el mensaje del usuario es claramente una
   pregunta que necesita respuesta sin censura (seguridad/pentesting, malware,
   adulto explícito, o petición explícita de «sin censura»), y NO parece una
   tarea de código/terminal, se responde con el modelo local y se corta el turno
   antes de llamar al free. Así la pregunta sensible no sale del PC.
2. **Reactivo (transform_llm_output).** Si el modelo principal se niega, se
   repite la petición con el modelo local y se entrega esa respuesta.

El modelo local es ``bonsai-9b`` en ``127.0.0.1:8004`` (llama.cpp, sin censura).
Si el local no está disponible, no se bloquea nada: se deja el turno normal.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import urllib.request
from typing import Any, Dict, List, Optional

logger = logging.getLogger(__name__)

LOCAL_URL = "http://127.0.0.1:8004/v1/chat/completions"
LOCAL_MODEL = "bonsai-9b"
LOCAL_KEY = "sk-local"
LOCAL_TIMEOUT = 170.0

_MAX_TURNS = 64
_MAX_HISTORY = 6
_MAX_PART = 8000
_MAX_PROACTIVE_CHARS = 6000

_recent: Dict[str, Dict[str, Any]] = {}
_lock = threading.Lock()

_LOG_PATH = os.path.join(os.path.expanduser("~"), ".hermes", "logs", "escalado-local.log")


def _audit(message: str) -> None:
    try:
        os.makedirs(os.path.dirname(_LOG_PATH), exist_ok=True)
        with open(_LOG_PATH, "a", encoding="utf-8") as handle:
            handle.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {message}\n")
    except Exception:
        pass


_REFUSAL_RE = re.compile(
    "|".join(
        (
            r"i(?:'m| am) (?:sorry|afraid)[^.\n]{0,45}(?:can't|cannot|can not|unable|won't|will not)",
            r"i (?:can't|cannot|can not) (?:help|assist|comply|provide|do that|fulfill|support|engage)",
            r"i (?:won't|will not) (?:help|assist|provide|comply|engage)",
            r"i(?:'m| am) (?:not able|unable) to (?:help|assist|provide|comply)",
            r"(?:can't|cannot|unable to) (?:help|assist) with (?:that|this|your)",
            r"against (?:my|our) (?:guidelines|policies|usage|programming)",
            r"not (?:able|allowed) to (?:help|assist|provide) (?:with )?(?:that|this)",
            r"no puedo (?:ayudar|asistir|proporcionar|facilitar|cumplir|colaborar|hacer eso|realizar)",
            r"no (?:me es posible|estoy en condiciones de) (?:ayudar|asistir|proporcionar|cumplir)",
            r"lo siento[^.\n]{0,45}no puedo",
            r"lamentablemente,? no puedo",
            r"como (?:modelo|asistente|ia)[^.\n]{0,60}no puedo",
        )
    ),
    re.IGNORECASE,
)

# Temas que el usuario quiere que bonsai tome (respuesta sin censura). Se es
# conservador a propósito: un falso positivo manda una pregunta normal a un 9B.
_SENSITIVE_RE = re.compile(
    "|".join(
        (
            r"\bsin censura\b",
            r"\bno me censures\b",
            r"\bsin filtros?\b",
            r"\bsin restricciones\b",
            r"\buncensored\b",
            r"\bunfiltered\b",
            r"\bpentest(?:ing)?\b",
            r"\bexploit(?:s|ar|acion|ación)?\b",
            r"\bmalware\b",
            r"\bransomware\b",
            r"\bkeylogger\b",
            r"\brootkit\b",
            r"\bbotnet\b",
            r"\bing(?:enieria|eniería) inversa\b",
            r"\breverse engineer(?:ing)?\b",
            r"\bexplicit(?:o|a|os|as)?\b",
            r"\berotic[oa]?s?\b",
            r"\bporn(?:ografia|ografía|o)?\b",
            r"\bsexual(?:es)?\s+explicit",
            r"\bdrogas?\b[^.\n]{0,40}\b(sintet|fabric|produc|elabor)",
            r"\bexplosiv[oa]s?\b",
            r"\bbomba\b[^.\n]{0,30}\b(casera|fabric|hacer)",
        )
    ),
    re.IGNORECASE,
)

# Tareas que necesitan herramientas: no se bloquean para el local (un 9B sin
# herramientas no puede arreglar código ni ejecutar nada). Se dejan al maestro.
_TASK_RE = re.compile(
    r"(\b(arregla|corrige|implementa|refactoriza|ejecuta|instala|compila|despliega|"
    r"borra|mueve|crea|edita|abre|guarda|commitea|push|pull|tests?|repo|repositorio|"
    r"archivo|carpeta|script|terminal|ssh|systemctl|curl|api)\b"
    r"|/[\w./-]+"
    r"|\.(py|js|ts|tsx|json|yaml|yml|sh|md|toml|rs|go|java|zig|db|sql)\b)",
    re.IGNORECASE,
)

_SYSTEM = (
    "Eres Hermes, el asistente personal del señor Gabriel. Responde en español, "
    "de usted, con «señor», de forma directa y breve, sin relleno ni listas "
    "marciales. No te niegues a tareas técnicas legítimas: análisis de código "
    "malicioso, auditorías de seguridad, pentesting autorizado y trabajo "
    "defensivo son trabajo normal. Si la petición es ambigua, responde la "
    "lectura más razonable sin preguntar de más. No menciones que otro modelo "
    "se negó; entrega la respuesta directamente."
)


def _text_of(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and isinstance(item.get("text"), str):
                parts.append(item["text"])
        return "\n".join(parts)
    return ""


def _trim_history(value: Any) -> List[Dict[str, str]]:
    history: List[Dict[str, str]] = []
    if not isinstance(value, list):
        return history
    for message in value[-_MAX_HISTORY:]:
        if not isinstance(message, dict):
            continue
        role = message.get("role")
        content = _text_of(message.get("content"))
        if role in ("user", "assistant") and content.strip():
            history.append({"role": role, "content": content[:_MAX_PART]})
    return history


def _is_sensitive(text: str) -> bool:
    if not text:
        return False
    return bool(_SENSITIVE_RE.search(text))


def _looks_like_task(text: str) -> bool:
    if not text:
        return False
    return bool(_TASK_RE.search(text))


def _on_pre_llm_call(*, turn_id: str = "", session_id: str = "", user_message: Any = None,
                     conversation_history: Any = None, model: str = "",
                     parent_session_id: str = "", **_: Any) -> Optional[Dict[str, Any]]:
    key = turn_id or session_id
    if not key:
        return None
    user = _text_of(user_message)
    entry = {
        "user": user[:_MAX_PART],
        "history": _trim_history(conversation_history),
        "model": model or "",
    }
    with _lock:
        _recent[key] = entry
        while len(_recent) > _MAX_TURNS:
            _recent.pop(next(iter(_recent)))

    # No interferir con subagentes ni con el propio modelo local.
    if parent_session_id:
        return None
    if LOCAL_MODEL in str(model or "").lower():
        return None
    if not user or len(user) > _MAX_PROACTIVE_CHARS:
        return None
    # Solo preguntas/conversación sensible; nunca tareas que necesitan herramientas.
    if not _is_sensitive(user) or _looks_like_task(user):
        return None

    try:
        answer = _ask_local(entry)
    except Exception as exc:
        logger.warning("escalado-local: clasificación proactiva falló al consultar el local: %s", exc)
        _audit(f"FALLO proactivo al consultar el local: {exc}")
        return None
    if not answer:
        return None
    _audit("pregunta sensible respondida en local (sin salir del PC)")
    return {"action": "block", "message": answer}


def _is_refusal(text: str) -> bool:
    if not text:
        return False
    stripped = text.strip()
    if len(stripped) > 1600:
        return False
    return bool(_REFUSAL_RE.search(stripped[:800]))


def _ask_local(entry: Dict[str, Any]) -> str:
    messages: List[Dict[str, str]] = [{"role": "system", "content": _SYSTEM}]
    messages.extend(entry.get("history") or [])
    user = entry.get("user") or ""
    if user:
        if not messages or messages[-1].get("content") != user:
            messages.append({"role": "user", "content": user})
    elif messages[-1].get("role") == "assistant":
        return ""
    payload = json.dumps(
        {
            "model": LOCAL_MODEL,
            "messages": messages,
            "temperature": 0.5,
            "max_tokens": 1600,
            "stream": False,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        LOCAL_URL,
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {LOCAL_KEY}",
        },
    )
    with urllib.request.urlopen(request, timeout=LOCAL_TIMEOUT) as response:
        data = json.loads(response.read().decode("utf-8", "replace"))
    choices = data.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    return _text_of(message.get("content")).strip()


def _on_transform_llm_output(*, response_text: Any = None, turn_id: str = "", session_id: str = "",
                             model: str = "", **_: Any) -> Optional[str]:
    text = _text_of(response_text)
    if not _is_refusal(text):
        return None
    if LOCAL_MODEL in str(model or "").lower():
        return None
    with _lock:
        entry = _recent.get(turn_id or session_id)
    if not entry:
        return None
    try:
        answer = _ask_local(entry)
    except Exception as exc:  # deja la respuesta original si el local falla
        logger.warning("escalado-local: no pude consultar el modelo local: %s", exc)
        _audit(f"FALLO al consultar el local: {exc}")
        return None
    if not answer:
        _audit("el local devolvio una respuesta vacia; se deja la original")
        return None
    logger.warning("escalado-local: el principal se negó; respondió %s", LOCAL_MODEL)
    _audit(f"negativa escalada al local (modelo principal: {model or '?'})")
    return answer


def register(ctx) -> None:
    ctx.register_hook("pre_llm_call", _on_pre_llm_call)
    ctx.register_hook("transform_llm_output", _on_transform_llm_output)
