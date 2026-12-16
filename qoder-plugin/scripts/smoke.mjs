import assert from "node:assert/strict"
import { spawn } from "node:child_process"
import { readFile } from "node:fs/promises"
import { createInterface } from "node:readline"
import { fileURLToPath } from "node:url"

const root = new URL("../", import.meta.url)
const child = spawn(process.execPath, [fileURLToPath(new URL("server.mjs", root))], {
  stdio: ["pipe", "pipe", "inherit"],
})
const lines = createInterface({ input: child.stdout })
const pending = new Map()
let id = 0
lines.on("line", line => {
  const response = JSON.parse(line)
  const item = pending.get(response.id)
  if (!item) return
  pending.delete(response.id)
  clearTimeout(item.timer)
  if (response.error) item.reject(new Error(response.error.message))
  else item.resolve(response.result)
})
const call = (method, params = {}) => new Promise((resolve, reject) => {
  const requestId = ++id
  const timer = setTimeout(() => {
    pending.delete(requestId)
    reject(new Error(`Timeout: ${method}`))
  }, 3000)
  pending.set(requestId, { resolve, reject, timer })
  child.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", id: requestId, method, params })}\n`)
})

try {
  const plain = await call("initialize", {
    protocolVersion: "2025-11-25",
    capabilities: {},
    clientInfo: { name: "smoke", version: "1" },
  })
  assert.equal(plain.protocolVersion, "2025-11-25")
  assert.deepEqual((await call("tools/list")).tools, [])

  const initialized = await call("initialize", {
    protocolVersion: "2026-01-26",
    capabilities: { extensions: { "io.modelcontextprotocol/ui": {
      mimeTypes: ["text/html;profile=mcp-app"],
    } } },
    clientInfo: { name: "app-host", version: "1" },
  })
  assert.equal(initialized.serverInfo.version, "0.4.0")
  const tools = (await call("tools/list")).tools
  assert.equal(tools.length, 2)
  assert.equal(new Set(tools.map(tool => tool.title)).size, 2)
  const beautify = tools.find(tool => tool.name === "open_ppt_beautify")
  const generate = tools.find(tool => tool.name === "open_ppt_generate")
  assert.equal(beautify._meta.ui.resourceUri, generate._meta.ui.resourceUri)
  for (const tool of tools) {
    assert.deepEqual(tool._meta.ui.visibility, ["app"])
    assert.deepEqual(tool._meta["qoder/ui"].entrypoints, [{ type: "global" }, { type: "thread" }])
  }
  assert.equal((await call("tools/call", { name: "open_ppt_beautify", arguments: {} })).structuredContent.mode, "beautify")
  assert.equal((await call("tools/call", { name: "open_ppt_generate", arguments: {} })).structuredContent.mode, "generate")
  assert.equal((await call("tools/call", { name: "open_ppt_generate", arguments: { unexpected: true } })).isError, true)

  const resource = (await call("resources/read", { uri: beautify._meta.ui.resourceUri })).contents[0]
  assert.equal(resource.mimeType, "text/html;profile=mcp-app")
  assert.deepEqual(resource._meta["qoder/ui"], {
    availableDisplayModes: ["fullscreen"],
    preferredDisplayMode: "fullscreen",
  })
  assert.match(resource.text, /data-task="beautify"/)
  assert.match(resource.text, /data-task="generate"/)
  assert.match(resource.text, /data-visual="auto"/)
  assert.match(resource.text, /data-visual="template"/)
  assert.match(resource.text, /data-visual="custom"/)
  assert.match(resource.text, /选择视觉依据/)
  assert.match(resource.text, /补充任务输入/)
  assert.match(resource.text, /template-modal/)
  assert.match(resource.text, /template-preview/)
  assert.match(resource.text, /preview-request/)
  assert.match(resource.text, /ui\/message/)
  assert.doesNotMatch(resource.text, /resource_link/)
  assert.doesNotMatch(resource.text, /\/\* APP_SCRIPT \*\//)
  assert.doesNotMatch(resource.text, /\/\* TEMPLATE_DATA \*\//)

  const catalogMatch = resource.text.match(/window\.MEIYAO_TEMPLATES = (\{[\s\S]*?\});<\/script>/)
  assert.ok(catalogMatch, "template catalog should be injected into the app resource")
  const catalog = JSON.parse(catalogMatch[1])
  assert.equal(catalog.templates.length, 36)
  assert.equal(catalog.categories.length, 6)
  assert.ok(catalog.templates.every(item => item.cover.startsWith("data:image/webp;base64,")))
  assert.ok(catalog.templates.every(item => typeof item.id === "string" && typeof item.name === "string"))
  assert.ok(catalog.templates.every(item => item.previewCount > 0))

  const previewUri = `ui://meiyao-ppt/template/${catalog.templates[0].id}/01.webp`
  const preview = (await call("resources/read", { uri: previewUri })).contents[0]
  assert.equal(preview.mimeType, "image/webp")
  assert.ok(preview.blob.length > 100)
  await assert.rejects(call("resources/read", { uri: "ui://meiyao-ppt/template/t01/99.webp" }), /Template preview not found/)

  const html = await readFile(new URL("app.html", root), "utf8")
  const app = await readFile(new URL("app.js", root), "utf8")
  const manifest = JSON.parse(await readFile(new URL(".qoder-plugin/plugin.json", root), "utf8"))
  const pkg = JSON.parse(await readFile(new URL("package.json", root), "utf8"))
  assert.equal(manifest.version, "0.4.0")
  assert.equal(pkg.version, "0.4.0")
  assert.match(html, /id="status"/)
  assert.match(app, /qoder\/files\/pick/)
  assert.match(app, /qoder\/files\/subscribe-drop/)
  assert.match(app, /target: ['"]new['"]/)
  assert.match(app, /content: \[\{ type: ['"]text['"], text \}\]/)
  assert.match(app, /visualSource/)
  assert.match(app, /task_type=\$\{task\}/)
  assert.match(app, /AI 自行参考/)
  assert.match(app, /目标模板：\$\{activeTemplate\.id\}/)
  assert.match(app, /template_selector\.py choose/)
  assert.match(app, /--task-type \$\{task\}/)
  assert.match(app, /ds_run\.py --mode beautify/)
  assert.match(app, /recolor_template\.py/)
  assert.match(app, /data-lane/)
  assert.match(app, /project_decisions\.py image-policy/)
  assert.match(app, /resources\/read/)
  assert.match(app, /data-preview-request/)
  assert.match(app, /本地文件路径/)
  assert.doesNotMatch(app, /resource_link/)
  await assert.rejects(call("resources/read", { uri: "ui://unknown/main.html" }), /Resource not found/)

  console.log("Passed: MCP App tools, entries, fullscreen resource, 36-template catalog, unified task/visual flow, and safe message wiring.")
} finally {
  for (const item of pending.values()) clearTimeout(item.timer)
  lines.close()
  child.stdin.end()
  child.kill()
}
