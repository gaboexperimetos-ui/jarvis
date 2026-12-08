# 100 funciones por proyecto — bloque A (proyectos 1-5)

Formato: 10 categorías × 10 ideas = 100 por proyecto. Muchas se repiten entre proyectos; el consolidado sin repetir está en `ecosistema-agentes-05-plan.md`.

---

## 1. OpenClaw — 100 funciones

### Canales (1-10)
1. WhatsApp multi-dispositivo con reconexión.
2. Telegram con topics y grupos.
3. Discord con hilos y roles.
4. Slack por workspace.
5. Microsoft Teams.
6. Signal.
7. iMessage vía Mac.
8. Matrix.
9. Google Chat.
10. Correo como canal de entrada y salida.

### Voz (11-20)
11. Wake word local por nodo.
12. STT local con Whisper.
13. TTS local con Piper.
14. Llamadas de voz entrantes.
15. Notas de voz transcritas.
16. Respuestas en audio.
17. Interrupción (barge-in).
18. Detección automática de idioma.
19. Voz distinta por contacto.
20. Modo manos libres en coche.

### Memoria (21-30)
21. `SOUL.md` editable.
22. `MEMORY.md` por agente.
23. Memoria por canal.
24. Memoria por grupo o equipo.
25. Búsqueda FTS5 de sesiones.
26. Resumen diario automático.
27. Olvido selectivo por etiqueta.
28. Importación desde otros agentes.
29. Memoria compartida entre dispositivos.
30. Colecciones y etiquetas.

### Automatización (31-40)
31. Cron jobs por agente.
32. Heartbeat programado.
33. Recordatorios con hora.
34. Tareas en segundo plano.
35. Reintentos con backoff.
36. Webhooks entrantes.
37. Webhooks salientes.
38. Cola de trabajos.
39. Plantillas de tareas.
40. Aprobación antes de enviar.

### Integraciones (41-50)
41. Gmail.
42. Google Calendar.
43. Google Drive.
44. Docs y Sheets.
45. GitHub.
46. Notion.
47. Linear.
48. Home Assistant.
49. Stripe.
50. Navegador con Playwright.

### Seguridad (51-60)
51. Pairing de desconocidos.
52. Allowlist de usuarios.
53. Sandbox opcional.
54. Aprobación de comandos.
55. Redacción de secretos.
56. Scopes por canal.
57. Auditoría de acciones.
58. Límite de gasto por modelo.
59. Defensa ante prompt injection.
60. Cifrado en reposo.

### Multiagente (61-70)
61. Routing por canal a agente.
62. Subagentes en background.
63. Un agente por proyecto.
64. Handoff entre agentes.
65. Skills compartidas.
66. Límite de concurrencia.
67. Roles especializados.
68. Colaboración en grupo.
69. Memoria aislada por agente.
70. Orquestador central.

### Dispositivos (71-80)
71. Nodos de voz.
72. Nodos de cámara.
73. Nodos de pantalla.
74. Control de apps del teléfono.
75. Envío de archivos.
76. Captura de pantalla.
77. Notificaciones push.
78. Localización.
79. Batería y estado.
80. Emparejamiento de dispositivos.

### Skills (81-90)
81. Skills declarativas.
82. Skills en código.
83. Instalación desde repo.
84. Versionado de skills.
85. Skills por agente.
86. Skills con permisos.
87. Catálogo/marketplace.
88. Skills que se autoescriben.
89. Tests de skills.
90. Documentación autogenerada.

### Operación (91-100)
91. Control UI web.
92. CLI.
93. TUI.
94. Logs estructurados.
95. Métricas de uso.
96. Coste por conversación.
97. Health checks.
98. Actualizaciones firmadas.
99. Backup y restore.
100. Modo multi-claw compartido.

---

## 2. Hermes Agent — 100 funciones

### Canales (1-10)
1. Telegram.
2. Discord.
3. Slack.
4. WhatsApp.
5. Signal.
6. Email.
7. Matrix.
8. Teams.
9. iMessage vía Photon.
10. Webchat propio.

### Voz (11-20)
11. STT con Whisper.
12. TTS con Piper.
13. Voz por perfil.
14. Notas de voz.
15. Resumen hablado.
16. Wake word local.
17. Llamadas de voz.
18. Cambio de idioma por mensaje.
19. Audio en Telegram.
20. Modo conversación continua.

### Memoria (21-30)
21. `MEMORY.md` persistente.
22. `USER.md` de preferencias.
23. FTS5 sobre sesiones.
24. Resumen de sesión.
25. Memoria por perfil.
26. Memoria de largo plazo.
27. Importar memoria de OpenClaw.
28. Búsqueda semántica opcional.
29. Olvido por comando.
30. Exportar memoria.

### Automatización (31-40)
31. Cron por perfil.
32. Tareas programadas.
33. Recordatorios.
34. Background sessions.
35. Delegación a subagentes.
36. Reintentos.
37. Webhooks.
38. Cola de trabajos.
39. Plantillas.
40. Aprobación con modelo juez.

### Integraciones (41-50)
41. Gmail.
42. Calendar.
43. Drive.
44. Docs/Sheets.
45. GitHub.
46. Notion.
47. Linear.
48. Home Assistant.
49. MCP genérico.
50. Navegador.

### Seguridad (51-60)
51. Denegar todo hasta allowlist.
52. Aprobación de patrones peligrosos.
53. Modelo juez de riesgo.
54. Sandbox Docker/SSH/cloud.
55. Redacción de secretos.
56. Sin telemetría.
57. Auditoría de comandos.
58. Límite de contexto (64K).
59. Scopes por canal.
60. Cifrado de credenciales.

### Multiagente (61-70)
61. Subagentes.
62. Sesiones en background.
63. Perfiles aislados.
64. Delegación jerárquica.
65. Agentes por tarea.
66. Handoff.
67. Skills por perfil.
68. Memoria por perfil.
69. Orquestador.
70. Concurrencia limitada.

### Dispositivos (71-80)
71. Nodos de voz.
72. Cámara.
73. Pantalla.
74. Archivos.
75. Notificaciones.
76. Localización.
77. Batería.
78. Apps del teléfono.
79. Emparejamiento.
80. Multi-dispositivo.

### Skills (81-90)
81. Auto-creación de skills.
82. Refinamiento de skills.
83. Skills en Python.
84. Instalación desde repo.
85. Versionado.
86. Skills por perfil.
87. Permisos por skill.
88. Tests.
89. Catálogo.
90. Documentación.

### Operación (91-100)
91. CLI.
92. TUI.
93. Web UI.
94. Logs.
95. Métricas.
96. Coste.
97. Health checks.
98. Actualizaciones.
99. Backup.
100. Migración desde OpenClaw.

---

## 3. NanoClaw — 100 funciones

### Canales (1-10)
1. WhatsApp.
2. Telegram.
3. Slack.
4. Discord.
5. Gmail.
6. iMessage.
7. CLI.
8. Webhooks.
9. Email.
10. Canales como skills.

### Voz (11-20)
11. Notas de voz.
12. STT.
13. TTS.
14. Resumen hablado.
15. Wake word (vía skill).
16. Llamadas.
17. Audio en chat.
18. Idioma por grupo.
19. Modo manos libres.
20. Voz por agente.

### Memoria (21-30)
21. `CLAUDE.md` por grupo.
22. Memoria por contenedor.
23. Aislamiento por grupo.
24. Búsqueda de sesiones.
25. Resumen diario.
26. Compartir memoria dentro del grupo.
27. Olvido.
28. Exportar.
29. Importar desde OpenClaw.
30. Etiquetas.

### Automatización (31-40)
31. Cron.
32. Tareas programadas.
33. Recordatorios.
34. Background jobs.
35. Reintentos.
36. Webhooks.
37. Cola.
38. Plantillas.
39. Aprobación de credenciales.
40. Migración guiada.

### Integraciones (41-50)
41. Gmail.
42. Calendar.
43. Drive.
44. GitHub.
45. Notion.
46. Linear.
47. Home Assistant.
48. MCP.
49. Navegador.
50. APIs externas con gateway de credenciales.

### Seguridad (51-60)
51. Contenedor por sesión.
52. Usuario no root.
53. Solo carpetas montadas.
54. Gateway de credenciales.
55. Secretos fuera del contenedor.
56. Aprobadores autorizados.
57. Denegar por error.
58. Red de salida bloqueable.
59. Auditoría.
60. Advisories y parches.

### Multiagente (61-70)
61. Agent Swarms.
62. Compañeros de Slack.
63. Grupos de agentes.
64. Aislamiento por grupo.
65. Handoff.
66. Skills compartidas.
67. Roles.
68. Concurrencia.
69. Memoria por grupo.
70. Orquestación.

### Dispositivos (71-80)
71. Nodos de voz.
72. Cámara.
73. Pantalla.
74. Archivos.
75. Notificaciones.
76. Localización.
77. Batería.
78. Apps.
79. Emparejamiento.
80. Multi-dispositivo.

### Skills (81-90)
81. Skills como canales.
82. Skills en TypeScript.
83. Instalación.
84. Versionado.
85. Por grupo.
86. Permisos.
87. Catálogo.
88. Auto-creación.
89. Tests.
90. Documentación.

### Operación (91-100)
91. CLI.
92. Web UI.
93. Logs.
94. Métricas.
95. Coste.
96. Health checks.
97. Actualizaciones.
98. Backup.
99. Restore.
100. Migración desde OpenClaw.

---

## 4. ZeroClaw — 100 funciones

### Canales (1-10)
1. Discord.
2. Telegram.
3. Matrix.
4. Email.
5. Voz.
6. Webhooks.
7. CLI.
8. Signal.
9. Slack.
10. 30+ adaptadores.

### Voz (11-20)
11. STT local.
12. TTS local.
13. Wake word.
14. Notas de voz.
15. Llamadas.
16. Resumen hablado.
17. Idioma.
18. Voz por canal.
19. Manos libres.
20. Audio bidireccional.

### Memoria (21-30)
21. SQLite híbrido (FTS5 + vector).
22. Memoria por canal.
23. Resumen diario.
24. Olvido.
25. Exportar.
26. Importar desde OpenClaw.
27. Etiquetas.
28. Búsqueda semántica.
29. Búsqueda literal.
30. Memoria de largo plazo.

### Automatización (31-40)
31. Cron.
32. SOP engine.
33. Recordatorios.
34. Background jobs.
35. Reintentos.
36. Webhooks.
37. Cola.
38. Plantillas.
39. Presets de autonomía.
40. Aprobación.

### Integraciones (41-50)
41. Ollama.
42. OpenAI-compatible.
43. GitHub.
44. Home Assistant.
45. MCP.
46. Navegador.
47. Email.
48. Calendar.
49. Notion.
50. 20+ proveedores.

### Seguridad (51-60)
51. Gateway pairing.
52. Sandbox del SO.
53. Allowlists.
54. Secretos cifrados.
55. Preset supervisado.
56. Aprobación por riesgo.
57. Auditoría.
58. Red restringida.
59. Scopes.
60. Cifrado.

### Multiagente (61-70)
61. SOPs multi-paso.
62. Subagentes.
63. Roles.
64. Handoff.
65. Skills compartidas.
66. Concurrencia.
67. Memoria por agente.
68. Orquestación.
69. Background.
70. Límites.

### Dispositivos (71-80)
71. Binario único.
72. Hardware barato.
73. Nodos de voz.
74. Cámara.
75. Pantalla.
76. Archivos.
77. Notificaciones.
78. Localización.
79. Batería.
80. Multi-dispositivo.

### Skills (81-90)
81. Skills declarativas.
82. Skills en Rust.
83. Instalación.
84. Versionado.
85. Por agente.
86. Permisos.
87. Catálogo.
88. Auto-creación.
89. Tests.
90. Documentación.

### Operación (91-100)
91. CLI.
92. Web UI.
93. Logs.
94. Métricas.
95. Coste.
96. Health checks.
97. Actualizaciones.
98. Backup.
99. Restore.
100. Migración.

---

## 5. IronClaw — 100 funciones

### Canales (1-10)
1. Web UI.
2. REPL.
3. HTTP.
4. Telegram.
5. Slack.
6. Webhooks.
7. Email.
8. CLI.
9. MCP.
10. APIs.

### Voz (11-20)
11. Notas de voz.
12. STT.
13. TTS.
14. Resumen hablado.
15. Llamadas.
16. Wake word.
17. Idioma.
18. Audio en chat.
19. Manos libres.
20. Voz por agente.

### Memoria (21-30)
21. PostgreSQL + pgvector.
22. Memoria por agente.
23. Búsqueda vectorial.
24. Búsqueda literal.
25. Resumen diario.
26. Olvido.
27. Exportar.
28. Importar.
29. Etiquetas.
30. Largo plazo.

### Automatización (31-40)
31. Cron.
32. Background subagents.
33. Recordatorios.
34. Reintentos.
35. Webhooks.
36. Cola.
37. Plantillas.
38. Auto-aprobación configurable.
39. SOPs.
40. Programación.

### Integraciones (41-50)
41. NEAR AI.
42. Ollama.
43. OpenAI-compatible.
44. GitHub.
45. Home Assistant.
46. MCP.
47. Navegador.
48. Calendar.
49. Notion.
50. APIs externas.

### Seguridad (51-60)
51. Sandbox WASM por herramienta.
52. Bóveda de credenciales.
53. Shell con entorno saneado.
54. Aprobación.
55. Allowlists.
56. Auditoría.
57. Scopes.
58. Cifrado.
59. Defensa prompt injection.
60. Aislamiento.

### Multiagente (61-70)
61. Subagentes en background.
62. Roles.
63. Handoff.
64. Skills compartidas.
65. Concurrencia.
66. Memoria por agente.
67. Orquestación.
68. Límites.
69. Background.
70. Colaboración.

### Dispositivos (71-80)
71. Nodos de voz.
72. Cámara.
73. Pantalla.
74. Archivos.
75. Notificaciones.
76. Localización.
77. Batería.
78. Apps.
79. Emparejamiento.
80. Multi-dispositivo.

### Skills (81-90)
81. Herramientas WASM.
82. Skills en Rust.
83. Instalación.
84. Versionado.
85. Por agente.
86. Permisos.
87. Catálogo.
88. Auto-creación.
89. Tests.
90. Documentación.

### Operación (91-100)
91. CLI.
92. Web UI.
93. Logs.
94. Métricas.
95. Coste.
96. Health checks.
97. Actualizaciones.
98. Backup.
99. Restore.
100. Despliegue en NEAR AI Cloud.
