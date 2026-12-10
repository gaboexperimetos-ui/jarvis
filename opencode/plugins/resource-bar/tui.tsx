import { createSignal } from "solid-js"
import { Plugin } from "@opencode/plugin/tui"
import { execFile } from "node:child_process"
import { readFileSync } from "node:fs"

// Monitor de recursos en la barra lateral.
//
//   GPU   VRAM usada / total, uso del core y temperatura (nvidia-smi)
//   RAM   usada / total (MemTotal - MemAvailable de /proc/meminfo)
//   Modelo  el que el router tiene cargado (status "up"), si no el seleccionado
//
// El reloj repinta cada segundo; nvidia-smi y el router van aparte para que
// ninguna consulta lenta congele la barra. Nada de esto bloquea el event loop:
// nvidia-smi se lanza con execFile asincrono.

const TICK_MS = 1_000
const SAMPLE_EVERY_MS = 2_000
const MODEL_EVERY_MS = 5_000
const MODEL_URLS = [
  "http://127.0.0.1:8098/v1/models",
  "http://127.0.0.1:8004/v1/models",
]

type Stats = {
  at: number
  gpuUsed?: number
  gpuTotal?: number
  gpuUtil?: number
  gpuTemp?: number
  gpuError?: string
  ramUsed?: number
  ramTotal?: number
  model?: string
  modelStatus?: string
}

function run(command: string, args: string[]): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(
      command,
      args,
      { timeout: 3_000, maxBuffer: 1 << 20 },
      (error, stdout) => {
        if (error) reject(error)
        else resolve(stdout)
      },
    )
  })
}

async function readGpu(): Promise<Partial<Stats>> {
  try {
    const out = await run("nvidia-smi", [
      "--query-gpu=memory.used,memory.total,utilization.gpu,temperature.gpu",
      "--format=csv,noheader,nounits",
    ])
    const line = out.trim().split("\n")[0] ?? ""
    const [used, total, util, temp] = line.split(",").map((part) => Number(part.trim()))
    if (!Number.isFinite(used) || !Number.isFinite(total)) throw new Error("sin datos")
    return { gpuUsed: used, gpuTotal: total, gpuUtil: util, gpuTemp: temp }
  } catch (error) {
    return { gpuError: String((error as Error)?.message ?? error).split("\n")[0] }
  }
}

function readRam(): Partial<Stats> {
  try {
    const text = readFileSync("/proc/meminfo", "utf8")
    const value = (key: string) => {
      const found = text.match(new RegExp(`^${key}:\\s+(\\d+)`, "m"))
      return found ? Number(found[1]) : 0
    }
    const total = value("MemTotal")
    const available = value("MemAvailable")
    return { ramTotal: total, ramUsed: total > available ? total - available : 0 }
  } catch {
    return {}
  }
}

async function readModel(): Promise<Partial<Stats>> {
  for (const url of MODEL_URLS) {
    try {
      const res = await fetch(url, { signal: AbortSignal.timeout(2_000) })
      if (!res.ok) continue
      const body: any = await res.json()
      const models: any[] = Array.isArray(body?.data) ? body.data : []
      const up = models.find((model) => model?.status === "up")
      const active = up ?? models[0]
      if (active?.id) {
        return {
          model: String(active.id),
          modelStatus: up ? "up" : String(active.status ?? ""),
        }
      }
    } catch {
      // probar el siguiente endpoint
    }
  }
  return {}
}

function gbFromKib(kib: number): string {
  return (kib / 1024 / 1024).toFixed(1)
}

export default Plugin.define({
  id: "resource-bar",
  setup(context) {
    const theme = context.theme as any
    const okColor = () => theme?.hue?.interactive?.[200] ?? theme?.text?.base
    const muted = () => theme?.text?.muted
    const warn = () => theme?.text?.feedback?.warning?.base
    const bad = () => theme?.text?.feedback?.error?.base

    const [stats, setStats] = createSignal<Stats>({ at: 0 })
    const [pulse, setPulse] = createSignal(0)

    let stopped = false
    let timer: any
    let sampling = false
    let readingModel = false
    let lastSample = 0
    let lastModel = 0

    async function sample() {
      if (stopped || sampling) return
      sampling = true
      try {
        const [gpu, ram] = await Promise.all([readGpu(), Promise.resolve(readRam())])
        if (!stopped) setStats((current) => ({ ...current, ...gpu, ...ram, at: Date.now() }))
      } finally {
        sampling = false
      }
    }

    async function refreshModel() {
      if (stopped || readingModel) return
      readingModel = true
      try {
        const model = await readModel()
        if (!stopped) setStats((current) => ({ ...current, ...model }))
      } finally {
        readingModel = false
      }
    }

    function tick() {
      if (stopped) return
      const now = Date.now()
      setPulse(now)
      if (now - lastSample >= SAMPLE_EVERY_MS) {
        lastSample = now
        void sample()
      }
      if (now - lastModel >= MODEL_EVERY_MS) {
        lastModel = now
        void refreshModel()
      }
      timer = setTimeout(tick, TICK_MS)
    }

    tick()

    function gpuText() {
      const value = stats()
      if (value.gpuError) return `GPU ? (${value.gpuError})`
      if (value.gpuUsed === undefined || !value.gpuTotal) return "GPU …"
      const used = (value.gpuUsed / 1024).toFixed(1)
      const total = (value.gpuTotal / 1024).toFixed(0)
      const temp = value.gpuTemp !== undefined ? ` · ${Math.round(value.gpuTemp)}°` : ""
      return `GPU ${used}/${total}G · ${value.gpuUtil ?? 0}%${temp}`
    }

    function gpuColor() {
      const value = stats()
      if (value.gpuError || value.gpuUsed === undefined || !value.gpuTotal) return muted()
      const ratio = value.gpuUsed / value.gpuTotal
      if (ratio >= 0.95) return bad()
      if (ratio >= 0.85) return warn()
      return okColor()
    }

    function ramText() {
      const value = stats()
      if (!value.ramTotal || value.ramUsed === undefined) return "RAM …"
      return `RAM ${gbFromKib(value.ramUsed)}/${gbFromKib(value.ramTotal)}G`
    }

    function ramColor() {
      const value = stats()
      if (!value.ramTotal || value.ramUsed === undefined) return muted()
      const ratio = value.ramUsed / value.ramTotal
      if (ratio >= 0.93) return bad()
      if (ratio >= 0.85) return warn()
      return okColor()
    }

    function modelText() {
      const selected = context.ui.model.current()
      const value = stats()
      const name = value.model ?? selected?.id ?? "—"
      const status = value.modelStatus ? ` · ${value.modelStatus}` : ""
      return `Modelo ${name}${status}`
    }

    const unregisterSidebar = context.ui.slot({
      append: "sidebar.content",
      render: () => {
        pulse() // dependencia: sin esto el valor no se repinta
        return (
          <box flexDirection="column" flexShrink={0}>
            <text fg={gpuColor()}>{gpuText()}</text>
            <text fg={ramColor()}>{ramText()}</text>
            <text fg={muted()}>{modelText()}</text>
          </box>
        )
      },
    })

    async function showDetail() {
      await Promise.all([sample(), refreshModel()])
      const value = stats()
      const selected = context.ui.model.current()
      const lines = [
        value.gpuError
          ? `GPU: ${value.gpuError}`
          : `GPU VRAM: ${((value.gpuUsed ?? 0) / 1024).toFixed(2)} / ${((value.gpuTotal ?? 0) / 1024).toFixed(0)} GB`,
        value.gpuUsed !== undefined
          ? `GPU uso: ${value.gpuUtil ?? 0}% · ${Math.round(value.gpuTemp ?? 0)} °C`
          : "",
        `RAM: ${gbFromKib(value.ramUsed ?? 0)} / ${gbFromKib(value.ramTotal ?? 0)} GB`,
        `Modelo cargado: ${value.model ?? "—"}${value.modelStatus ? ` (${value.modelStatus})` : ""}`,
        `Modelo seleccionado: ${selected?.providerID ? `${selected.providerID}/` : ""}${selected?.id ?? "—"}`,
        `Actualizado: ${value.at ? new Date(value.at).toLocaleTimeString() : "—"}`,
      ].filter(Boolean)
      await context.ui.dialog.alert({ title: "Recursos", message: lines.join("\n") })
    }

    // El keymap necesita un owner reactivo: se registra desde un slot montado.
    const unregisterApp = context.ui.slot({
      append: "app",
      render: () => {
        context.keymap.layer(() => ({
          mode: "global",
          priority: 10,
          commands: [
            {
              id: "resource-bar.show",
              title: "Ver recursos (GPU, RAM, modelo)",
              description: "VRAM, uso de GPU, RAM y modelo activo del router",
              group: "Recursos",
              palette: true,
              slash: { name: "recursos", aliases: ["gpu"] },
              run: () => showDetail(),
            },
          ],
        }))
        return null
      },
    })

    return () => {
      stopped = true
      if (timer) clearTimeout(timer)
      unregisterSidebar()
      unregisterApp()
    }
  },
})
