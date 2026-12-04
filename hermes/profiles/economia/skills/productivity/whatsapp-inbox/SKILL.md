---
name: whatsapp-inbox
description: "Leer, clasificar y auto-responder WhatsApp de Gabo."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [whatsapp, inbox, autorespuesta, telegram, nova, baileys]
    category: productivity
    requires_toolsets: [terminal]
    related_skills: [school-task-tracker, watchers]
---

# WhatsApp de Gabo

Cómo leer su WhatsApp, clasificar lo importante y auto-responder sin meter la pata. Todo determinista: el modelo no decide qué es urgente ni escribe a terceros por criterio propio.

## When to Use (cuándo usarlo)

- Gabo pide leer/consultar sus mensajes de WhatsApp.
- Pide auto-respuesta, avisos de mensajes importantes, o un resumen de chats.
- Un timer pide revisar el inbox.

## Fuentes reales

| Cosa | Dónde |
|---|---|
| Mensajes admitidos (DMs y grupos) | `~/.hermes/logs/whatsapp-inbox.jsonl` (lo escribe el plugin `whatsapp-triage`) |
| Lista de chats vistos | `python3 ~/.hermes/scripts/wa-recent.py --chats` |
| Mensajes de un chat | `python3 ~/.hermes/scripts/wa-recent.py --chat <nombre> --since 24h --limit 50` |
| Enviar | `hermes send -t whatsapp:<chat_id> <texto>` |
| Log del puente | `~/.hermes/whatsapp/bridge.log` |

No hay lista de chats del teléfono ni historial anterior a la instalación del plugin: el puente Baileys no persiste historial. Si lo piden, dilo y ofrece el JSONL.

## Procedimiento

0. **Antes de decir que no tienes acceso, lee el JSONL.** El plugin `whatsapp-triage` sí guarda los mensajes admitidos: `python3 ~/.hermes/scripts/wa-recent.py --chats` y luego `--chat <nombre> --since 24h`. Decir "no puedo leer tu WhatsApp" sin haber corrido esto es el error que más molesta al usuario, porque sí hay registro local. Lo que no existe es la lista de chats del teléfono ni el historial anterior al plugin: eso se dice, pero solo después de mirar el archivo.
1. **Leer del JSONL**, no de la memoria: cada línea trae `ts`, `chat_id`, `chat_name`, `chat_type`, `user`, `message_id`, `trigger`, `text`.
2. **Último mensaje por chat**: agrupa por `chat_id` y quédate con el más reciente; es lo que hay que juzgar.
3. **Clasificar**: `trigger` = trae `!Hermes` (lo contesta el agente, no se toca); `chat_type == "group"` se ignora por defecto; texto vacío o solo sticker/imagen no se responde.
4. **Auto-respuesta**: `~/.hermes/scripts/wa-autoanswer.py` responde cuando el último mensaje del chat pasa de `WA_AUTO_HOURS` (1 h) y no pasa de `WA_AUTO_MAX_HOURS` (8 h, para no contestar chats de hace días). Guarda el `message_id` en `~/.hermes/state/wa-autoanswer.json` y así no repite.
5. **Timer**: `wa-autoanswer.timer` corre el script cada 15 min (`systemctl --user list-timers wa-autoanswer.timer`).
6. **Probar en seco** con `--dry-run` y mirar la lista de chats que respondería antes de dejarlo correr.

## Ajustes por entorno (`.env` de Hermes)

- `WA_AUTO_HOURS` — horas de espera antes de responder (1).
- `WA_AUTO_MAX_HOURS` — tope de antigüedad (8).
- `WA_AUTO_GROUPS` — `true` para incluir grupos (por defecto solo DMs).
- `WA_AUTO_REPLY_TEXT` — el texto que se manda.

## Pitfalls

- **`hermes send --list` muestra WhatsApp vacío aunque el envío funciona.** El directorio de canales no se llena con Baileys; manda directo con `whatsapp:<chat_id>` y comprueba el código de salida, no el listado.
- **Los `chat_id` son `@lid`, no números de teléfono.** Se usan tal cual vienen en el JSONL; no los conviertas.
- **No respondas a terceros sin pedido explícito.** La auto-respuesta es texto fijo y solo para DMs; cualquier mensaje personalizado a un tercero lo decide Gabo.
- **No repitas la misma negativa dos veces.** Si ya dijiste que no hay acceso a algo, no lo vuelvas a explicar con otras palabras en el turno siguiente: el usuario lo lee como que no le escuchas. Da el dato nuevo que tengas (qué sí hay en el JSONL) o calla y ejecuta.
- **Un `!Hermes` no se auto-responde ni se consume:** el plugin lo deja pasar al agente a propósito.
- **Sin tope de antigüedad, la primera corrida dispara respuestas a chats de hace semanas.** `WA_AUTO_MAX_HOURS` es lo que lo evita.
- **El puente se reconecta solo (408/500 en el log).** No es fallo del script; si el envío falla, reintenta en la siguiente pasada del timer.
- **Fallo seguro del plugin:** si algo se rompe, consume el mensaje para no responder por accidente.

## Verificación

- [ ] `--dry-run` lista los chats correctos y ninguno con `!Hermes`.
- [ ] Una corrida real deja `answered` con los `message_id` en el estado.
- [ ] La segunda corrida no vuelve a responder al mismo mensaje.
- [ ] `systemctl --user list-timers wa-autoanswer.timer` muestra la próxima pasada.
