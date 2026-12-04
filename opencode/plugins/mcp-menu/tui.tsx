import { createSignal } from "solid-js"
import { Plugin } from "@opencode/plugin/tui"

// Menú MCP en la barra lateral, en dos niveles.
//
//   Clic en "MCP"      -> despliega / pliega las categorías
//   Clic en categoría  -> despliega sus servidores
//   Clic en servidor   -> pide la petición y la envía restringida a ese backend
//   /mcp               -> el mismo recorrido como diálogos
//
// No registra los 17 backends: el router es un solo servidor MCP para OpenCode.
// Solo agrupa los prefijos de tools ({servidor}_1mcp_{tool}).

type Server = { name: string; label: string; count: number }
type Section = { name: string; label: string; count: number; servers: Server[] }

const SECTIONS: Section[] = [
  {
    name: "google",
    label: "Google",
    count: 164,
    servers: [
      { name: "gmail", label: "Gmail", count: 24 },
      { name: "gdrive", label: "Drive", count: 15 },
      { name: "gdocs", label: "Docs", count: 27 },
      { name: "gsheets", label: "Sheets", count: 26 },
      { name: "gforms", label: "Forms", count: 19 },
      { name: "gslides", label: "Slides", count: 38 },
      { name: "googleextra", label: "Extra", count: 15 },
    ],
  },
  {
    name: "meta",
    label: "Meta",
    count: 179,
    servers: [
      { name: "metaofficial", label: "Ads oficial", count: 118 },
      { name: "metaads", label: "Ads wrapper", count: 54 },
      { name: "facebook", label: "Facebook", count: 7 },
    ],
  },
  {
    name: "estudio",
    label: "Estudio",
    count: 86,
    servers: [
      { name: "studyplatform", label: "Plataforma NOVA", count: 53 },
      { name: "mikareno", label: "Mikareno", count: 33 },
    ],
  },
  {
    name: "oficina",
    label: "Oficina",
    count: 30,
    servers: [{ name: "genoffice", label: "GenOffice", count: 30 }],
  },
  {
    name: "3d",
    label: "3D / CAD",
    count: 26,
    servers: [
      { name: "freecad", label: "FreeCAD", count: 17 },
      { name: "blender", label: "Blender", count: 9 },
    ],
  },
  {
    name: "tienda",
    label: "Tienda",
    count: 14,
    servers: [{ name: "shopify", label: "Shopify", count: 14 }],
  },
  {
    name: "rea",
    label: "REA",
    count: 229,
    servers: [{ name: "rea", label: "Ingeniería inversa", count: 229 }],
  },
]

const PLACEHOLDERS: Record<string, string> = {
  gmail: "buscar, leer o enviar correo",
  gdrive: "buscar o mover archivos",
  gdocs: "leer o editar un documento",
  gsheets: "leer o escribir en una hoja",
  gforms: "crear o revisar un formulario",
  gslides: "crear o editar una presentación",
  googleextra: "otra herramienta de Google",
  metaofficial: "cuentas, campañas o anuncios",
  metaads: "campañas o anuncios",
  facebook: "páginas o publicaciones",
  studyplatform: "notas, horario o tareas",
  mikareno: "horario, calificaciones o tareas",
  genoffice: "crear o editar docx, xlsx, pptx o pdf",
  freecad: "pieza o modelo CAD",
  blender: "escena, objeto o render",
  shopify: "productos, pedidos o inventario",
  rea: "binario, página o artefacto a analizar",
}

function promptFor(server: Server): string {
  return (
    `Usa el router MCP (http://127.0.0.1:3050/). Para esta petición usa solo ` +
    `las tools cuyo nombre empieza por \`${server.name}_1mcp_\`.`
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
    const [expanded, setExpanded] = createSignal<Record<string, boolean>>(
      Object.fromEntries(SECTIONS.map((section) => [section.name, true])),
    )
    const [health, setHealth] = createSignal("…")

    let stopped = false
    async function refreshHealth() {
      try {
        const response = await fetch("http://127.0.0.1:3050/admin/backends")
        const data: any = await response.json()
        const backends = Array.isArray(data?.backends)
          ? data.backends.filter((b: any) => b?.namespace !== "proxy")
          : []
        if (!stopped && backends.length) {
          const healthy = backends.filter((b: any) => b?.healthy).length
          setHealth(`${healthy}/${backends.length}`)
        }
      } catch {
        if (!stopped) setHealth("off")
      }
    }
    void refreshHealth()
    const timer = setInterval(() => void refreshHealth(), 15_000)

    function toggleSection(name: string) {
      setExpanded((current) => ({ ...current, [name]: !current[name] }))
    }

    function routeSession(): string | undefined {
      const current: any = context.route.current
      return current?.name === "session" ? current.params?.sessionID : undefined
    }

    function toast(message: string, variant: "info" | "warning" | "error" = "info") {
      context.ui.toast({ variant, message, duration: 4000 })
    }

    async function send(server: Server, sessionID: string | undefined, request: string) {
      const target = sessionID ?? routeSession()
      if (!target) {
        toast("Abre una sesión primero", "warning")
        return
      }
      const text = request.trim()
        ? `${promptFor(server)}\n\nPetición: ${request.trim()}`
        : `${promptFor(server)}\n\nElige la tool adecuada y pregúntame qué necesito antes de actuar.`
      try {
        await context.client.session.prompt({ sessionID: target, text })
      } catch (error: any) {
        toast(`No se pudo enviar: ${error?.message ?? error}`, "error")
      }
    }

    function ask(server: Server, sessionID?: string) {
      const DialogPrompt = context.ui.DialogPrompt
      context.ui.dialog.replace(
        () => (
          <DialogPrompt
            title={`MCP · ${server.label} (${server.count} tools)`}
            placeholder={PLACEHOLDERS[server.name] ?? "qué necesitas"}
            onConfirm={(value: string) => {
              context.ui.dialog.clear()
              void send(server, sessionID, value)
            }}
            onCancel={() => context.ui.dialog.clear()}
          />
        ),
        () => context.ui.dialog.clear(),
      )
    }

    function askSection(section: Section, sessionID?: string) {
      const DialogSelect = context.ui.DialogSelect
      context.ui.dialog.replace(
        () => (
          <DialogSelect
            title={`MCP · ${section.label} (${section.count} tools)`}
            placeholder="Filtra un servidor"
            options={section.servers.map((server) => ({
              title: `${server.label} · ${server.count} tools`,
              value: server.name,
              description: PLACEHOLDERS[server.name],
              onSelect: () => {
                context.ui.dialog.clear()
                ask(server, sessionID)
              },
            }))}
            onSelect={(option: any) => {
              const server = section.servers.find((s) => s.name === option?.value)
              if (!server) return
              context.ui.dialog.clear()
              ask(server, sessionID)
            }}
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
            title="MCP · categorías"
            placeholder="Filtra una categoría"
            options={SECTIONS.map((section) => ({
              title: `${section.label} · ${section.count} tools`,
              value: section.name,
              description: `${section.servers.length} ${section.servers.length === 1 ? "servidor" : "servidores"}`,
              onSelect: () => {
                context.ui.dialog.clear()
                askSection(section)
              },
            }))}
            onSelect={(option: any) => {
              const section = SECTIONS.find((s) => s.name === option?.value)
              if (!section) return
              context.ui.dialog.clear()
              askSection(section)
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
                {open() ? "▾" : "▸"} MCP {health()} · 734
              </text>
            </box>
            {open() ? (
              <box flexDirection="column" flexShrink={0}>
                {SECTIONS.map((section) => (
                  <box flexDirection="column" flexShrink={0}>
                    <box onMouseDown={() => toggleSection(section.name)}>
                      <text fg={accent()}>
                        {"  "}
                        {expanded()[section.name] ? "▾" : "▸"} {section.label} · {section.count}
                      </text>
                    </box>
                    {expanded()[section.name]
                      ? section.servers.map((server) => (
                          <box onMouseDown={() => ask(server, sessionID)}>
                            <text fg={muted()}>
                              {"      "}
                              {server.label} · {server.count}
                            </text>
                          </box>
                        ))
                      : null}
                  </box>
                ))}
                <box onMouseDown={choose}>
                  <text fg={okColor()}>{"  "}⌘ buscador</text>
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
              description: "Elige categoría, servidor y pide tu tarea",
              group: "MCP",
              palette: true,
              slash: { name: "mcp", aliases: ["mcp-menu"] },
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
