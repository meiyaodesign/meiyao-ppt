import { readFile } from "node:fs/promises"

const resourceUri = "ui://meiyao-ppt/studio.html"
const pageScript = (await readFile(new URL("./app.js", import.meta.url), "utf8"))
  .replaceAll("</script", "<\\/script")
const rawCatalog = JSON.parse(await readFile(new URL("./templates/catalog.json", import.meta.url), "utf8"))
const templates = await Promise.all(rawCatalog.templates.map(async item => {
  const cover = await readFile(new URL(`./templates/covers/thumb/${item.id}.webp`, import.meta.url))
  return {
    id: item.id,
    name: item.name,
    category: item.category,
    tags: item.tags,
    description: item.description,
    slideCount: item.slide_count,
    previewCount: Array.isArray(item.preview?.pages) ? item.preview.pages.length : 0,
    aspectRatio: item.aspect_ratio,
    editable: item.editable,
    cover: `data:image/webp;base64,${cover.toString("base64")}`,
  }
}))
const templateData = JSON.stringify({ categories: rawCatalog.categories, templates })
  .replaceAll("</script", "<\\/script")
const html = (await readFile(new URL("./app.html", import.meta.url), "utf8"))
  .replace("/* APP_SCRIPT */", () => pageScript)
  .replace("/* TEMPLATE_DATA */", () => templateData)
const emptySchema = { type: "object", properties: {}, additionalProperties: false }
const entryMeta = type => ({
  ui: { resourceUri, visibility: ["app"] },
  "qoder/ui": { entrypoints: [{ type: "global" }, { type: "thread" }] },
})
const tools = [
  {
    name: "open_ppt_beautify",
    title: "PPT 美化",
    description: "打开没药 PPT 工作台并定位到美化任务，选择 PPTX 与视觉依据。",
    inputSchema: emptySchema,
    annotations: { readOnlyHint: true },
    _meta: entryMeta(),
  },
  {
    name: "open_ppt_generate",
    title: "PPT 制作",
    description: "打开没药 PPT 工作台并定位到制作任务，先选择视觉依据再开始。",
    inputSchema: emptySchema,
    annotations: { readOnlyHint: true },
    _meta: entryMeta(),
  },
]

let offersApps = false
const reply = message => process.stdout.write(`${JSON.stringify({ jsonrpc: "2.0", ...message })}\n`)
const snapshot = mode => ({
  content: [{ type: "text", text: mode === "beautify" ? "已打开 PPT 美化任务。" : "已打开 PPT 制作任务。" }],
  structuredContent: { mode },
})

async function handle(request) {
  if (!request || request.jsonrpc !== "2.0" || typeof request.method !== "string") {
    reply({ id: null, error: { code: -32600, message: "Invalid request" } })
    return
  }
  if (request.id === undefined) return
  if (typeof request.id !== "string" && typeof request.id !== "number") {
    reply({ id: null, error: { code: -32600, message: "Invalid request identifier" } })
    return
  }
  const { id, method, params = {} } = request
  const fail = (code, message) => reply({ id, error: { code, message } })
  if (!params || typeof params !== "object" || Array.isArray(params)) {
    return fail(-32602, "Parameters must be an object")
  }
  switch (method) {
    case "initialize": {
      const mimeTypes = params.capabilities?.extensions?.["io.modelcontextprotocol/ui"]?.mimeTypes
      offersApps = Array.isArray(mimeTypes) && mimeTypes.includes("text/html;profile=mcp-app")
      const protocolVersion = ["2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25", "2026-01-26"]
        .includes(params.protocolVersion) ? params.protocolVersion : "2026-01-26"
      return reply({ id, result: {
        protocolVersion,
        capabilities: { tools: {}, resources: {} },
        serverInfo: { name: "meiyao-ppt-studio", version: "0.4.0" },
      } })
    }
    case "ping":
      return reply({ id, result: {} })
    case "tools/list":
      return reply({ id, result: { tools: offersApps ? tools : [] } })
    case "resources/list":
      return reply({ id, result: { resources: [{
        uri: resourceUri,
        name: "没药 PPT 工作台",
        mimeType: "text/html;profile=mcp-app",
      }] } })
    case "resources/read": {
      if (params.uri === resourceUri) {
        return reply({ id, result: { contents: [{
          uri: resourceUri,
          mimeType: "text/html;profile=mcp-app",
          text: html,
          _meta: { "qoder/ui": {
            availableDisplayModes: ["fullscreen"],
            preferredDisplayMode: "fullscreen",
          } },
        }] } })
      }
      const preview = params.uri.match(/^ui:\/\/meiyao-ppt\/template\/(t\d{2})\/(\d{2})\.webp$/)
      if (preview) {
        const [, templateId, page] = preview
        const item = rawCatalog.templates.find(template => template.id === templateId)
        const pageCount = Array.isArray(item?.preview?.pages) ? item.preview.pages.length : 0
        if (!item || Number(page) < 1 || Number(page) > pageCount) return fail(-32602, "Template preview not found")
        try {
          const blob = await readFile(new URL(`./templates/previews-thumb/${templateId}/${page}.webp`, import.meta.url))
          return reply({ id, result: { contents: [{
            uri: params.uri,
            mimeType: "image/webp",
            blob: blob.toString("base64"),
          }] } })
        } catch {
          return fail(-32602, "Template preview not found")
        }
      }
      return fail(-32602, "Resource not found")
    }
    case "tools/call": {
      const args = params.arguments ?? {}
      if (!args || typeof args !== "object" || Array.isArray(args)) {
        return fail(-32602, "Tool arguments must be an object")
      }
      if (!offersApps) return reply({ id, result: {
        isError: true,
        content: [{ type: "text", text: "当前宿主不支持 MCP App。" }],
      } })
      if (params.name === "open_ppt_beautify" && Object.keys(args).length === 0) {
        return reply({ id, result: snapshot("beautify") })
      }
      if (params.name === "open_ppt_generate" && Object.keys(args).length === 0) {
        return reply({ id, result: snapshot("generate") })
      }
      return reply({ id, result: {
        isError: true,
        content: [{ type: "text", text: "无效的工具名称或参数。" }],
      } })
    }
    default:
      return fail(-32601, "Method not supported")
  }
}

const maxLineBytes = 64 * 1024
let buffer = Buffer.alloc(0)
process.stdin.on("data", chunk => {
  buffer = Buffer.concat([buffer, chunk])
  let end
  while ((end = buffer.indexOf(10)) !== -1) {
    const line = buffer.subarray(0, end)
    buffer = buffer.subarray(end + 1)
    if (line.length > maxLineBytes) {
      process.stderr.write("Request exceeds the app budget\n")
      process.exit(1)
    }
    if (!line.toString("utf8").trim()) continue
    try {
      const request = JSON.parse(line.toString("utf8"))
      handle(request).catch(() => reply({ id: null, error: { code: -32700, message: "Invalid JSON" } }))
    } catch { reply({ id: null, error: { code: -32700, message: "Invalid JSON" } }) }
  }
  if (buffer.length > maxLineBytes) {
    process.stderr.write("Request exceeds the app budget\n")
    process.exit(1)
  }
})
