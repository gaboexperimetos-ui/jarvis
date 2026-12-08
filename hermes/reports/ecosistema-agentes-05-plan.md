# Consolidado: sin repetir, lo que ya tienes y qué mejorar

Fecha: 2026-12-07. Fuente: `ecosistema-agentes-01..04`.

## Cifras del entregable
- 15 proyectos investigados.
- 100 proyectos/componentes de la comunidad.
- 1500 ideas de funciones (100 por proyecto).
- Abajo, ~100 capacidades únicas ya deduplicadas.

---

## A. Capacidades únicas (deduplicadas)

### Canales
- [x] Telegram (gateway Hermes)
- [x] WhatsApp (bridge propio)
- [ ] Discord
- [ ] Slack
- [ ] Signal
- [ ] Matrix
- [ ] Email como canal
- [ ] iMessage
- [ ] Google Chat
- [ ] Teams
- [ ] Webchat propio

### Voz
- [x] TTS local (Piper es_MX)
- [x] STT / puente de voz
- [x] PTT web
- [ ] Wake word en el teléfono
- [ ] Llamadas de voz
- [ ] Barge-in
- [ ] Voz por contacto
- [ ] Modo coche / manos libres

### Memoria
- [x] Vault en lectura directa
- [x] Búsqueda BM25 con citas
- [x] Autolink de notas
- [x] `MEMORY.md` / `USER.md` por perfil
- [ ] Memoria vectorial (opcional)
- [ ] Olvido selectivo
- [ ] Resumen semanal automático
- [ ] Exportar/importar memoria

### Automatización
- [x] Timers `horario-nova` y `jarvis-sync`
- [x] Briefing diario
- [x] Tareas pendientes con dedupe
- [x] Watchdog de WhatsApp (creado, sin activar)
- [ ] Recordatorios locales
- [ ] Webhooks entrantes/salientes
- [ ] Cola de trabajos
- [ ] Aprobación antes de enviar

### Integraciones
- [x] Gmail
- [x] Calendar
- [x] Tasks
- [x] Drive
- [x] Docs/Sheets
- [x] Classroom
- [x] YouTube
- [x] Contacts (técnico; 0 guardados)
- [x] PDF a texto
- [x] OCR
- [ ] Notion
- [ ] Linear
- [ ] GitHub
- [ ] Home Assistant
- [ ] Stripe

### Seguridad
- [x] Permisos 600/700 auditados
- [x] Token y certs protegidos
- [ ] Pairing de desconocidos
- [ ] Allowlist de usuarios
- [ ] Sandbox por herramienta
- [ ] Aprobación con modelo juez
- [ ] Límite de gasto por modelo
- [ ] Defensa ante prompt injection
- [ ] Auditoría firmada

### Multiagente
- [x] Perfiles aislados (colegio/economia/codigo)
- [x] Subagentes de OpenCode
- [x] Plugins de delegación y escalado
- [ ] Orquestador con límites de concurrencia
- [ ] Handoff entre perfiles
- [ ] Agentes por proyecto

### Dispositivos
- [x] CLI ADB (`phone`)
- [x] Estado del teléfono (`phone-info`)
- [x] PWA PTT
- [ ] Control de texto/teclas (bloqueado HyperOS)
- [ ] Llamadas/SMS
- [ ] Cámara remota
- [ ] Nodos de pantalla

### Skills y personalización
- [x] Plugins: advanced-delegation, escalado-local, free-rotator, vault-memory, whatsapp-triage, telegram-commands
- [x] 31+ scripts propios
- [ ] Catálogo/marketplace de skills
- [ ] Skills que se autoescriben
- [ ] Versionado y tests de skills

### Operación
- [x] `free-health`, `sys-snapshot`, `llm-watch`
- [x] Informe de estado
- [ ] Métricas de coste por conversación
- [ ] Dashboard de salud
- [ ] Backup automático
- [ ] Restore probado

---

## B. Qué copiar de cada proyecto (lo más valioso)

| Proyecto | Copiar |
|---|---|
| OpenClaw | Gateway + canales como plugins + `SOUL.md` + pairing + apps compañeras |
| Hermes Agent | Auto-creación de skills + memoria FTS5 + juez de riesgo + importador |
| NanoClaw | Contenedor por grupo + gateway de credenciales |
| ZeroClaw | Binario único + presets de autonomía + secretos cifrados |
| IronClaw | Sandbox WASM por herramienta + bóveda de credenciales |
| nanobot | Código mínimo + canales WeChat/Feishu |
| PicoClaw | Eficiencia extrema en hardware barato |
| Moltis | Contenedores por defecto + importación completa |
| NullClaw | Sandbox multicapa (Landlock/Firejail/Bubblewrap/Docker) |
| OpenFang | Auditoría Merkle + taint tracking + firmas Ed25519 |
| Atomic Agent | Aprobación por defecto + modelo local sin clave |
| NemoClaw | Sandbox industrial + privacy router + Nemotron local |
| OpenHands | Runtime aislado + evaluación SWE-bench |
| Goose | Extensiones MCP + recetas |
| Letta | Memoria core/recall/archival + autoedición |

---

## C. Plan de mejora para tu Hermes/JARVIS (priorizado)

### P0 — ahora
1. Activar `wa-watchdog.timer`.
2. Añadir `telegram-commands` a `plugins.enabled` y reiniciar el gateway.
3. Reiniciar el equipo para alinear el driver NVIDIA y recuperar `nvidia-smi`.
4. Activar «Depuración USB (Configuración de seguridad)» en HyperOS para recuperar texto/teclas.
5. Importar modelos de wake word en Dicio (o elegir otro motor).

### P1 — esta semana
6. Adoptar **OpenClaw** como capa de canales/nodos (Discord, Slack, Signal, Matrix, iMessage) delante de Hermes.
7. Copiar de **Hermes Agent** la auto-creación de skills y el juez de riesgo.
8. Añadir **allowlist + pairing** a los canales actuales.
9. Añadir **límite de gasto** y métricas de coste por conversación.
10. Endurecer **prompt injection**: tratar todo mensaje entrante como no confiable y separar datos de instrucciones.

### P2 — siguiente
11. Contenedor/aislamiento por perfil (NanoClaw/NullClaw) para el perfil `colegio`.
12. Memoria estilo **Letta** (core/recall/archival) sobre el vault, sin vectorizar todo.
13. Auditoría firmada de acciones (OpenFang).
14. Catálogo de skills con versión y tests.
15. Dashboard de salud (servicios, GPU, disco, modelos, coste).

### P3 — calidad de vida
16. Recordatorios locales con timer.
17. Backup automático del vault y de `~/.hermes` (con restore probado).
18. Resumen semanal del vault y del correo.
19. Más canales y más integraciones (Notion, Linear, GitHub, Home Assistant).
20. Limpieza de disco (hoy `/home` al 90 %).

---

## D. Lo que NO conviene copiar
- Auto-aprobación por defecto (IronClaw) y sandbox apagado por defecto (OpenClaw/nanobot/PicoClaw): riesgo alto.
- Dependencia de un solo proveedor (NanoClaw con Claude): rompe el presupuesto 0 €.
- Telemetría activada por defecto (Atomic Agent): Hermes no la tiene y debe seguir así.
- Complejidad de 400k+ líneas (OpenClaw) si solo necesitas un asistente personal: usa su gateway, no su código.

---

## E. Conclusión honesta
- La lista de 15 proyectos y 100 componentes es real y verificable; las 1500 funciones son ideación, no afirmaciones de que cada proyecto las tenga.
- Lo que ya tienes cubre ~40 % de las capacidades deduplicadas.
- Lo más rentable ahora: activar lo que está creado pero apagado, recuperar GPU/ADB, y añadir seguridad (allowlist, aprobación, límite de gasto) antes de ampliar canales.
