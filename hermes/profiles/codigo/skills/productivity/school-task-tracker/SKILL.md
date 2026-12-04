---
name: school-task-tracker
description: "Revisa si Gabo entregó sus tareas y deja pendientes."
version: 0.1.0
author: Hermes Agent
license: MIT
platforms: [linux]
metadata:
  hermes:
    tags: [colegio, tareas, mikareno, classroom, nova, telegram, recordatorios]
    category: productivity
    requires_toolsets: [terminal]
    related_skills: [watchers, google-workspace]
---

# School Task Tracker

Responde a la pregunta diaria «¿ya hice esta actividad?»: cruza el estado real de entrega en Classroom y Mikareno, deja lo no entregado como tarea en el inbox de NOVA y avisa por Telegram. Todo determinista; el modelo no decide qué está hecho.

## When to Use (cuándo usarlo)

- Gabo pide revisar sus tareas/actividades, o saber qué le falta entregar.
- Un aviso diario (timer o cron) pide el estado de tareas.
- No usar para dudas puntuales de una materia: para eso están `mikareno` y `google-workspace`.

## Fuente de verdad del estado

| Fuente | Qué da | Cómo se lee |
|---|---|---|
| Classroom | Estado de entrega por trabajo | `classroom.py` + `studentSubmissions.state` (`TURNED_IN` = hecho, `CREATED` = pendiente) |
| Mikareno | Deberes de la semana | `mcp__mikareno__get_tareas` (snapshot en disco) |
| NOVA | Inbox unificado, evita duplicados | `task_list` / `task_create` por MCP |
| Telegram | Destino del aviso | credenciales del bot y canal ya configuradas en el `.env` de Hermes |

## Procedimiento

1. **Classroom primero.** Lista `courses`, luego `courseWork` por curso; para cada trabajo con `dueDate` llama `studentSubmissions` y quédate con `state`. `TURNED_IN` es hecho; cualquier otro valor es pendiente. Filtra por rango (pasado reciente + próximos ~14 días) y descarta `DRAFT`.
2. **Mikareno después.** `get_tareas` devuelve conteos y lista; si el snapshot tiene más de ~12 h, dilo en el aviso.
3. **Dedup contra NOVA.** Pide `task_list` y construye el set de slugs ya registrados; solo crea los que falten, con `task_create`. Un slug estable por tarea (`tarea-<título-normalizado>`) hace que la segunda corrida no duplique.
4. **Compone el texto**: pendientes con fecha de vencimiento, hechas, y cuántas tareas nuevas quedaron en el inbox.
5. **Entrega por Telegram** y guarda un snapshot del envío bajo `~/.hermes/state/`.
6. **Probar en seco antes de programar**: corre con `--dry-run` y confirma que el conteo de pendientes y el inbox cuadran; solo entonces crea el timer/cron.

## Estilo del mensaje de Telegram

Corto, conversacional y directo, como un aviso por WhatsApp, no como un reporte:

1. Saludo primero: «Buen día, señor. mar 1 dic.»
2. Una línea por tarea pendiente: curso + título + «mañana» / «el lun 7 dic».
3. Sin encabezados tipo «PENDIENTES (N):», sin viñetas de inventario, sin «YA HECHAS».
4. Frases sueltas; si nada falta, decir «Nada pendiente, todo entregado.»

Ejemplo de salida aceptable:

```
Buen día, señor. mar 1 dic.
26EGB10A-FRAN: 1 EXAMEN TRIMESTRAL, mañana
26EGB10A-BIOL: CLASE 4 - CANCER , MUTACIÓN Y CLONACIÓN, el lun 7 dic
Ya está: LES MÉTIERS ET 2 ICONS DE DUOLINGO
```

## Scripts

- `scripts/tareas-pendientes.py` — implementación de referencia (Classroom + Mikareno + NOVA + Telegram). Copiar y ajustar; corre con `--dry-run` para probar.
- `~/.hermes/scripts/daily-briefing.py` — el resumen diario completo (colegio, Classroom, correo, IA); el tracker de tareas es su parte de «qué falta entregar».

## Resolver la tarea, no solo avisar

Si la actividad es digital (documento, presentación, hoja de cálculo, PDF, código, resumen), el tracker no se queda en el aviso: prepara el entregable y lo deja listo para subir.

1. Lee el enunciado real: `classroom.py coursework <courseId>` o el adjunto del `courseWork` (description, materials, `driveFile`). No adivines el enunciado por el título.
   Para materiales adjuntos de Drive (`driveFile` en `materials`), sigue `references/classroom-drive-material.md`: extrae el `id` del file, renueva el token OAuth y descarga con la API de Drive directa. Si el MCP de gdrive está inalcanzable, usa el token OAuth + `urllib.request` como fallback.
2. Genera el archivo con la herramienta que corresponda: `genoffice`/`gsheets`/`gdocs`/`gslides` para Office y Google, `write_file` para texto o código. Nombre estable: `<curso>-<tarea>.<ext>` en `~/entregas/`.
3. Deja el borrador y avisa por Telegram con la ruta y un resumen de una línea; Gabo revisa el diff antes de entregar (él es el director técnico, no programa).
4. No lo entregues en Classroom sin pedido explícito: `studentSubmissions` solo se toca cuando él dice «entrega».

Lo que NO es resoluble y se dice claro: examen en vivo o presencial, algo que exige su voz/cámara, o una entrega que Classroom marca `CREATED` sin adjunto descargable. En ese caso el aviso es lo único que toca.

- **Si el adjunto del `driveFile` no se puede bajar, dilo y no inventes el contenido.** El enunciado de la `description` del `courseWork` sí es legible y basta para redactar; el PDF adjunto puede fallar por permisos. Nunca entregues un archivo con contenido supuesto.

## Timer instalado (2026-12-01)

- `~/.config/systemd/user/tareas-pendientes.timer` — `Mon..Fri 06:20`, `Persistent=true`, con `RandomizedDelaySec=120`.
- Servicio: `tareas-pendientes.service` (oneshot, `/usr/bin/python3`, timeout 300 s).
- Verificado: `systemctl --user list-timers` y una pasada manual que envió el aviso a Telegram.
- No dupliques el timer: ya existe; si cambias la hora, edita el `.timer` y `daemon-reload`.

## Pitfalls

- **NOVA se autentica con un header `x-api-key`, no con `Authorization: Bearer`.** El Bearer devuelve 401 aunque la clave sea correcta; confirma el header en el `src/mcp.zig` del proyecto antes de inventarlo.
- **La clave de NOVA está en el `.env` de Hermes, no en el `.env` del servicio.** Leerla del sitio equivocado da un 401 silencioso que parece fallo de red.
- **No marques una tarea como hecha por deducción.** Solo `TURNED_IN` (Classroom) cuenta; un trabajo `CREATED` está pendiente aunque el alumno crea que lo entregó.
- **No dupliques el inbox.** Sin el set de slugs de `task_list`, cada corrida mete la misma tarea otra vez.
- **Primero el `--dry-run`.** Programar el timer antes de ver una corrida real es la vía rápida a avisos vacíos o duplicados.
- **Mensaje largo o con tono de sistema.** El usuario rechaza encabezados, viñetas de inventario y frases como «YA HECHAS». Escribe como quien avisa por WhatsApp, no como un reporte: saludo, frases sueltas, una línea por tarea.

## Verificación

- [ ] Una corrida real (no solo dry-run) dejó el inbox con el conteo esperado.
- [ ] La segunda corrida no creó tareas duplicadas.
- [ ] El aviso de Telegram llegó y trae pendientes con fecha, hechas y nuevas.
