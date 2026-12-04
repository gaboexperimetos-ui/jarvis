import { createSignal } from "solid-js"
import { Plugin } from "@opencode/plugin/tui"

// Menú MCP en la barra lateral.
//
//   Clic en "MCP"  -> despliega / pliega las secciones
//   Clic en sección -> pide la petición y la envía con el prefijo restringido
//   /mcp            -> abre el mismo menú como diálogo de selección
//
// No registra los 17 backends: el router es un solo servidor MCP para OpenCode.
// Las secciones solo agrupan prefijos de tools ({servidor}_1mcp_{tool}).

type Section = {
  name: string
  label: string
  prefixes: string[]
  count: number
  placeholder: string
}

const SECTIONS: Section[] = [
  {
    name: "google",
    label: "Google",
    prefixes: ["gmail", "gdrive", "gdocs", "gsheets", "gforms", "gslides", "googleextra"],
    count: 164,
    placeholder: "correo, archivos, documentos, hojas, formularios o presentaciones",
  },
  {
    name: "meta",
    label: "Meta",
    prefixes: ["metaofficial", "metaads", "facebook"],
    count: 179,
    placeholder: "cuentas, campañas, anuncios o Facebook",
  },
  {
    name: "estudio",
    label: "Estudio",
    prefixes: ["studyplatform", "mikareno"],
    count: 86,
    placeholder: "notas, horario o tareas de la plataforma",
  },
  {
    name: "oficina",
    label: "Oficina",
    prefixes: ["genoffice"],
    count: 30,
    placeholder: "crear o editar docx, xlsx, pptx o pdf",
  },
  {
    name: "3d",
    label: "3D / CAD",
    prefixes: ["blender", "freecad"],
    count: 26,
    placeholder: "escena, objeto, render o pieza CAD",
  },
  {
    name: "tienda",
    label: "Tienda",
    prefixes: ["shopify"],
    count: 14,
    placeholder: "productos, pedidos, inventario o descuentos",
  },
  {
    name: "rea",
    label: "REA",
    prefixes: ["rea"],
    count: 229,
    placeholder: "binario, página o artefacto que quieras analizar",
  },
]

function promptFor(section: Section): string {
  const prefixes = section.prefixes.map((p) => `\`${p}_1mcp_\``).join(", ")
  return (
    `Usa el router MCP (http://127.0.0.1:3050/mcp). Para esta petición usa solo ` +
    `las tools cuyo nombre empieza por ${prefixes}.`
  )
}

export default Plugin.define({
  id: "mcp-menu",
  setup(context) {
    const theme = context.theme as any
    const accent = () => theme?.text?.accent ?? theme?.text?.base
    const muted = () => theme?.text?.muted
    const okColor = () => theme?.text?.success?.base ?? theme?.text?.base

    const [open, setOpen] = createSignal(false)
    const [health, setHealth] = createSignal("…")

    let stopped = false
    async function refreshHealth() {
      try {
        const response = await fetch("http://127.0.0.1:3050/health")
        const data: any = await response.json()
        const servers = data?.servers
        if (!stopped && servers) setHealth(`${servers.healthy}/${servers.total}`)
      } catch {
        if (!stopped) setHealth("off")
      }
    }
    void refreshHealth()
    const timer = setInterval(() => void refreshHealth(), 15_000)

    function routeSession(): string | undefined {
      const current: any = context.route.current
      return current?.name === "session" ? current.params?.sessionID : undefined
    }

    function toast(message: string, variant: "info" | "warning" | "error" = "info") {
      context.ui.toast({ variant, message, duration: 4000 })
    }

    async function send(section: Section, sessionID: string | undefined, request: string) {
      const target = sessionID ?? routeSession()
      if (!target) {
        toast("Abre una sesión primero", "warning")
        return
      }
      const text = request.trim()
        ? `${promptFor(section)}\n\nPetición: ${request.trim()}`
        : `${promptFor(section)}\n\nElige la tool adecuada y pregúntame qué necesito antes de actuar.`
      try {
        await context.client.session.prompt({ sessionID: target, text })
      } catch (error: any) {
        toast(`No se pudo enviar: ${error?.message ?? error}`, "error")
      }
    }

    function ask(section: Section, sessionID?: string) {
      const DialogPrompt = context.ui.DialogPrompt
      context.ui.dialog.replace(
        () => (
          <DialogPrompt
            title={`MCP · ${section.label} (${section.count} tools)`}
            placeholder={section.placeholder}
            onConfirm={(value: string) => {
              context.ui.dialog.clear()
              void send(section, sessionID, value)
            }}
            onCancel={() => context.ui.dialog.clear()}
          />
        ),
        () => context.ui.dialog.clear(),
      )
    }

    function choose() {
      const DialogSelect = context.ui.DialogSelect
      context.ui.dialog.replace(
        () => (
          <DialogSelect
            title="MCP · secciones"
            placeholder="Filtra una sección"
            options={SECTIONS.map((section) => ({
              title: `${section.label} · ${section.count} tools`,
              value: section.name,
              description: section.placeholder,
              onSelect: () => {
                context.ui.dialog.clear()
                ask(section)
              },
            }))}
            onSelect={(option: any) => {
              const section = SECTIONS.find((s) => s.name === option?.value)
              if (!section) return
              context.ui.dialog.clear()
              ask(section)
            }}
          />
        ),
        () => context.ui.dialog.clear(),
      )
    }

    const unregisterSidebar = context.ui.slot({
      prepend: "sidebar.content",
      render: (props: any) => {
        const sessionID = props?.session_id
        return (
          <box flexDirection="column" flexShrink={0}>
            <box onMouseDown={() => setOpen((value) => !value)}>
              <text fg={accent()}>
                {open() ? "▾" : "▸"} MCP {health()}
              </text>
            </box>
            {open() ? (
              <box flexDirection="column" flexShrink={0}>
                {SECTIONS.map((section) => (
                  <box onMouseDown={() => ask(section, sessionID)}>
                    <text fg={muted()}>
                      {"  "}
                      {section.label} · {section.count}
                    </text>
                  </box>
                ))}
                <box onMouseDown={choose}>
                  <text fg={okColor()}>{"  "}⌘ menú completo</text>
                </box>
              </box>
            ) : null}
          </box>
        )
      },
    })

    const unregisterApp = context.ui.slot({
      append: "app",
      render: () => {
        context.keymap.layer(() => ({
          mode: "global",
          priority: 10,
          commands: [
            {
              id: "mcp-menu.open",
              title: "Abrir menú MCP",
              description: "Selecciona una sección del router MCP y pide tu tarea",
              group: "MCP",
              palette: true,
              slash: { name: "mcp", aliases: ["mcps-menu", "mcp-menu"] },
              run: () => choose(),
            },
          ],
        }))
        return null
      },
    })

    return () => {
      stopped = true
      clearInterval(timer)
      unregisterSidebar()
      unregisterApp()
    }
  },
})
