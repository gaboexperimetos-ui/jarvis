# Ecosistema de agentes autónomos tipo OpenClaw / Hermes

Investigación verificada el 2026-12-07 con fuentes públicas (openclaw.ai, docs.openclaw.ai, GitHub, comparativas Atomic Agent/AskGPU/Bitdoze, Home Assistant, OpenVoiceOS, Leon).
Cifras de estrellas = orden de magnitud a esa fecha; cambian a diario.

---

## PARTE 1 — Los 15 proyectos

### 1. OpenClaw
- Repo: `openclaw/openclaw` · MIT · TypeScript/Swift · ~396k★
- Qué es: gateway local que conecta 25+ apps de chat (WhatsApp, Telegram, Discord, Slack, Teams, Signal, iMessage, Matrix, Google Chat, Zalo…) con agentes de IA. Apps nativas macOS/iOS/Android/Windows/Linux. Fundación OpenClaw (501c3), sin versión de pago.
- Qué copiar: arquitectura *gateway confiable + ejecución no confiable*, canales como plugins, `SOUL.md`, pairing de desconocidos, apps compañeras, skills/plugins intercambiables.

### 2. Hermes Agent (Nous Research)
- Repo: `NousResearch/hermes-agent` · MIT · Python · ~269k★
- Qué es: el competidor más cercano; escribe y refina sus propias skills, memoria persistente, busca sesiones pasadas, importa configuraciones de OpenClaw (`hermes claw migrate`), exige 64K de contexto mínimo, sin telemetría.
- Qué copiar: auto-creación de skills, memoria + FTS5, aprobación de comandos peligrosos con modelo juez, importador de migración.

### 3. NanoClaw
- Repo: `nanocoai/nanoclaw` · MIT · TypeScript · ~31k★
- Qué es: reescritura ligera sobre Claude Agent SDK; cada grupo de agentes corre en su propio contenedor Docker, con gateway de credenciales fuera del contenedor.
- Qué copiar: aislamiento por contenedor, credenciales que nunca entran al sandbox, ~29k líneas legibles.

### 4. ZeroClaw
- Repo: comunidad · MIT/Apache-2.0 · Rust · ~34k★
- Qué es: runtime de un solo binario, 30+ canales, sandbox del SO, secretos cifrados, presets de autonomía (supervisado por defecto).
- Qué copiar: binario único, presets de riesgo, migración de memoria desde OpenClaw.

### 5. IronClaw (NEAR AI)
- Repo: NEAR AI · Apache-2.0/MIT · Rust · ~13k★
- Qué es: «Agent OS» con sandbox WASM por herramienta, bóveda de credenciales cifrada, Telegram y Slack.
- Qué copiar: sandbox WASM por herramienta, entorno saneado para el shell, bóveda de secretos.

### 6. nanobot (HKUDS)
- Repo: `HKUDS/nanobot` · MIT · Python · ~49k★
- Qué es: framework de agente personal ultraligero; Telegram, Discord, Slack, WeChat, Feishu, Teams, email, Linear; modelos locales vía Ollama/vLLM.
- Qué copiar: mínimo código, canales chinos (WeChat/Feishu), proveedores locales.

### 7. PicoClaw (Sipeed)
- Repo: Sipeed · MIT · Go · ~30k★
- Qué es: agente en Go, <10 MB de RAM en hardware de 10 USD, inspirado en nanobot.
- Qué copiar: eficiencia extrema, despliegue en Raspberry/ESP, migración desde OpenClaw.

### 8. Moltis
- Repo: `moltis-org` · MIT · ~3k★
- Qué es: contenedores por defecto, 9+ canales, importa claves/skills/memoria/sesiones/MCP de OpenClaw.
- Qué copiar: contenedores por defecto, importador completo, MCP nativo.

### 9. NullClaw
- Repo: comunidad · MIT · Zig · ~8k★
- Qué es: sandbox multicapa (Landlock, Firejail, Bubblewrap, Docker), 19 canales, secretos cifrados.
- Qué copiar: defensa en profundidad, binario Zig sin dependencias, canales raros (Nostr, Mattermost).

### 10. OpenFang
- Repo: comunidad · MIT · Rust · ~18k★
- Qué es: 40 adaptadores, 7 «Hands» autónomas, 30 plantillas, auditoría Merkle, taint tracking, firmas Ed25519.
- Qué copiar: auditoría criptográfica, taint tracking, plantillas de agentes, «Hands» especializadas.

### 11. Atomic Agent
- Repo: atomicagent.io · MIT · ~3.6k★
- Qué es: agente de escritorio (Mac/Win/Linux) + terminal; modelo local en el primer arranque; Telegram/Discord; cada acción sensible pide aprobación.
- Qué copiar: aprobación por defecto, modelo local sin clave, app de escritorio.

### 12. NVIDIA NemoClaw
- Repo: NVIDIA · Apache-2.0 · TypeScript · ~23k★
- Qué es: corre OpenClaw o Hermes dentro de sandboxes NVIDIA OpenShell, con privacy router y modelos Nemotron locales.
- Qué copiar: sandbox de grado industrial, router de privacidad, modelos locales.

### 13. OpenHands (antes OpenDevin)
- Repo: `All-Hands-AI/OpenHands` · MIT · Python · ~94k★
- Qué es: plataforma de agentes de software que programan, ejecutan comandos y navegan; CLI y web; runtime aislado.
- Qué copiar: runtime aislado, bucle de codificación, evaluación tipo SWE-bench.

### 14. Goose (Block)
- Repo: `block/goose` · Apache-2.0 · Rust · ~57k★
- Qué es: agente «on-machine» que automatiza tareas de desarrollo con soporte MCP y extensiones.
- Qué copiar: extensiones MCP, agente local de escritorio, recetas reutilizables.

### 15. Letta (antes MemGPT)
- Repo: `letta-ai/letta` · Apache-2.0 · Python · ~20k★
- Qué es: plataforma de agentes con estado y memoria de largo plazo; bloques de memoria editables por el agente.
- Qué copiar: memoria jerárquica (core/recall/archival), autoedición de memoria, agentes stateful.

---

## PARTE 2 — 100 proyectos/componentes de la comunidad

### Agentes y runtimes (1-30)
1. OpenClaw
2. Hermes Agent
3. NanoClaw
4. ZeroClaw
5. IronClaw
6. nanobot
7. PicoClaw
8. Moltis
9. NullClaw
10. OpenFang
11. Atomic Agent
12. NemoClaw
13. memU
14. Casama
15. OpenHands
16. Goose
17. Letta (MemGPT)
18. CrewAI
19. AutoGen
20. LangGraph
21. AutoGPT
22. AgentGPT
23. BabyAGI
24. SuperAGI
25. MetaGPT
26. ChatDev
27. SWE-agent
28. Open Interpreter
29. Devika
30. Suna

### Editores y CLIs de código (31-45)
31. Aider
32. Cline
33. Roo Code
34. Kilo Code
35. Continue
36. Plandex
37. OpenCode
38. Claude Code
39. Codex CLI
40. Gemini CLI
41. Cursor
42. Windsurf
43. Void
44. Jan
45. Open WebUI

### Memoria, conocimiento y RAG (46-55)
46. Khoj
47. AnythingLLM
48. LibreChat
49. Dify
50. Flowise
51. Paperless-ngx
52. Obsidian
53. Logseq
54. Mem0
55. Chroma

### Voz y asistentes de casa (56-70)
56. Home Assistant Assist
57. OpenVoiceOS
58. Rhasspy
59. Leon
60. Mycroft
61. Wyoming
62. Piper
63. Whisper
64. Speech-to-Phrase
65. ESPHome
66. Home Assistant Voice PE
67. Porcupine
68. openWakeWord
69. Coqui TTS
70. Kokoro TTS

### Modelos y servidores locales (71-80)
71. Ollama
72. LM Studio
73. vLLM
74. llama.cpp
75. text-generation-webui
76. LocalAI
77. Jan Server
78. Tabby
79. SGLang
80. ExLlamaV2

### Protocolos y conectores MCP (81-95)
81. Model Context Protocol (MCP)
82. FastMCP
83. mcp-proxy
84. Playwright MCP
85. Puppeteer MCP
86. Filesystem MCP
87. GitHub MCP
88. Google Workspace MCP
89. Slack MCP
90. Notion MCP
91. Obsidian MCP
92. Memory MCP
93. Sequential Thinking MCP
94. Brave Search MCP
95. Fetch MCP

### Automatización, canales e infra (96-100)
96. n8n
97. Activepieces
98. Apprise
99. ntfy
100. Tailscale

> Nota: la lista mezcla agentes (lo que pediste), componentes que la comunidad usa para montarlos y servicios que los conectan. Todos son de código abierto o estándares abiertos.
