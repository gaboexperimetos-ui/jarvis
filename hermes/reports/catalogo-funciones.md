# Catálogo de funciones de Hermes / JARVIS

Estado real verificado el 2026-12-07. `[x]` existe, `[ ]` pendiente.

## Voz
- [x] TTS local (`jarvis-tts.py`, Piper es_MX)
- [x] Puente voz (`jarvis-bridge.py`, `jarvis-voice.py`)
- [ ] Wake word en el celular (Dicio instalado, faltan modelos)
- [ ] Conversación continua / barge-in
- [ ] App PTT (PWA creada en `~/.hermes/jarvis-app/`, falta instalar en el teléfono)

## Manos / celular
- [x] CLI `phone` (ADB: estado, apps, archivos)
- [x] `phone-info.py` (batería, almacenamiento, pantalla, notificaciones)
- [ ] Control de texto/teclas (bloqueado por HyperOS; requiere ajuste de seguridad)
- [ ] Llamadas y SMS
- [ ] Cámara / captura remota
- [ ] Apagar/pantalla sin que el teléfono se duerma solo

## Google
- [x] `google.py` (Gmail, Calendar, Tasks, Drive, Docs, Sheets)
- [x] `classroom-report.py` (cursos, tareas, anuncios)
- [x] `yt-search.py` (YouTube)
- [ ] Contacts (People API)
- [ ] Slides / Forms (crear y editar)
- [ ] Enviar correo con adjuntos

## WhatsApp
- [x] Bridge vivo (puerto 3000)
- [x] `wa-recent.py` (lectura)
- [x] `wa-autoanswer.py` (solo `!Hermes`, dedupe)
- [x] `wa-10mo-hourly.py` (resumen del grupo 10mo)
- [x] `wa-watchdog.sh` (vigilante, sin activar)
- [ ] Respuestas a grupos con perfil `colegio`

## Memoria / información
- [x] Vault lectura directa (`~/SegundoCerebro`)
- [x] `vault-search.py` (BM25 con citas)
- [x] `vault-autolink.py` (enlaces automáticos)
- [x] `vault-memory.py`, `vault-rag.py`
- [x] `daily-briefing.py` (mikareno + Classroom + Gmail + IA)
- [x] `tareas-pendientes.py` (dedupe, vencidas/próximas)
- [ ] Captura rápida de notas al vault
- [ ] Resumen semanal del vault

## Sistema / PC / homelab
- [x] `free-health.py` (proveedores free)
- [x] `llm-watch.py` (nuevos LLM en Hugging Face)
- [x] `sys-snapshot.py` (CPU, RAM, disco, temperatura, servicios)
- [x] `weather.py` (clima de Ibarra, sin clave)
- [x] `rss-news.py` (titulares RSS, sin dependencias)
- [ ] Inventario de red / homelab (faltan datos)
- [ ] Backups automáticos
- [ ] Monitor de GPU (bloqueado hasta reiniciar: driver desalineado)

## Automatizaciones
- [x] `horario-nova.py` (timer cada hora)
- [x] `jarvis-sync` (timer cada 5 min)
- [ ] Recordatorios locales
- [ ] Informe de estado periódico
- [ ] Activación de `wa-watchdog.timer`
- [ ] Activación del plugin `telegram-commands` (`/status`, `/modelo`, `/telefono`)
