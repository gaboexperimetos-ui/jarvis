# Índice — Ecosistema de agentes tipo OpenClaw/Hermes

Fecha: 2026-12-07. Investigación con fuentes públicas.

## Entregable
| Archivo | Contenido | Cantidad verificada |
|---|---|---|
| `ecosistema-agentes-01-proyectos.md` | 15 proyectos + 100 de la comunidad | 15 y 100 |
| `ecosistema-agentes-02-funciones-a.md` | Funciones de proyectos 1-5 | 500 (100 c/u) |
| `ecosistema-agentes-03-funciones-b.md` | Funciones de proyectos 6-10 | 500 (100 c/u) |
| `ecosistema-agentes-04-funciones-c.md` | Funciones de proyectos 11-15 | 500 (100 c/u) |
| `ecosistema-agentes-05-plan.md` | Deduplicado, lo que ya tienes y mejoras | 83 capacidades |

## Los 15 proyectos
OpenClaw, Hermes Agent, NanoClaw, ZeroClaw, IronClaw, nanobot, PicoClaw, Moltis, NullClaw, OpenFang, Atomic Agent, NemoClaw, OpenHands, Goose, Letta.

## Verificación
```bash
grep -cE '^### [0-9]+\. ' ecosistema-agentes-01-proyectos.md   # 15
sed -n '/## PARTE 2/,/^> Nota/p' ecosistema-agentes-01-proyectos.md | grep -cE '^[0-9]+\. '  # 100
cat ecosistema-agentes-0{2,3,4}-funciones-*.md | grep -cE '^[0-9]+\. '  # 1500
grep -cE '^- \[[ x]\]' ecosistema-agentes-05-plan.md  # 83
```

## Resumen
- 1500 ideas de funciones (100 por proyecto).
- 83 capacidades únicas tras deduplicar.
- 35 ya implementadas, 48 pendientes.
- Prioridad: activar lo apagado, recuperar GPU/ADB y añadir seguridad antes de más canales.
