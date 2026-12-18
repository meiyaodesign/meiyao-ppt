const $ = selector => document.querySelector(selector)
const $$ = selector => [...document.querySelectorAll(selector)]
const statusNode = $('#status')
const copyButton = $('#copy-request')
const startButton = $('[data-start]')
const pending = new Map()
const files = []
const catalog = window.MEIYAO_TEMPLATES ?? { categories: [], templates: [] }
let sequence = 0
let ready = false
let closed = false
let busy = false
let capabilities = {}
let context = {}
let task = 'generate'
let lane = 'stable'
let visualSource = 'auto'
let selectedTemplate = null
let templateCategory = ''
let previewTemplate = null
let previewIndex = 0
let templateDraft = ''
let templateDraftSignature = ''
const previewUrls = new Map()
let lastRequest = ''

const send = message => window.parent.postMessage({ jsonrpc: '2.0', ...message }, '*')

function report(text, error = false, success = false) {
  statusNode.textContent = text
  statusNode.dataset.error = String(error)
  statusNode.dataset.success = String(success)
}

function request(method, params) {
  if (closed || pending.size >= 8) return Promise.reject(new Error('应用连接已不可用，请重新打开。'))
  const id = `meiyao-${++sequence}`
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => {
      pending.delete(id)
      reject(new Error('操作结果未确认，请检查 Qoder 状态后再继续。'))
    }, 20000)
    pending.set(id, { resolve, reject, timer })
    try { send({ id, method, params }) }
    catch {
      clearTimeout(timer)
      pending.delete(id)
      reject(new Error('无法连接 Qoder，请重新打开应用。'))
    }
  })
}

function noteFor(source) {
  return $(`[data-note="${source}"]`)?.value.trim() ?? ''
}

function currentTemplateSignature() {
  return JSON.stringify({ task, lane, paths: files.map(file => file.path), note: noteFor('template') })
}

function setLane(next) {
  if (lane !== next) {
    templateDraft = ''
    templateDraftSignature = ''
  }
  lane = next
  $$('[data-lane]').forEach(card => {
    const selected = card.dataset.lane === lane
    card.classList.toggle('is-active', selected)
    card.setAttribute('aria-pressed', String(selected))
  })
  renderSummary()
}

function renderSummary() {
  const taskLabel = task === 'beautify' ? '美化已有 PPT' : '制作新 PPT'
  const laneLabel = lane === 'creative' ? '创意设计' : '稳定生产'
  const visualLabel = visualSource === 'auto'
    ? 'AI 自行参考'
    : visualSource === 'template'
      ? `指定模板${selectedTemplate ? ` · ${selectedTemplate.name}` : ''}`
      : '借鉴 / 自定义方向'
  $('#summary-text').textContent = `${taskLabel} · ${laneLabel} · ${visualLabel}`
  startButton.textContent = busy ? '正在发送…' : task === 'beautify' ? '开始美化' : '开始制作'
}

function controls() {
  const hasFile = task === 'generate' || files.length > 0
  const hasTemplate = visualSource !== 'template' || selectedTemplate !== null
  const hasDirection = visualSource !== 'custom' || noteFor('custom') !== ''
  startButton.disabled = !ready || busy || !hasFile || !hasTemplate || !hasDirection
  renderSummary()
}

function setTask(next) {
  if (task !== next) {
    templateDraft = ''
    templateDraftSignature = ''
  }
  task = next
  $$('[data-task]').forEach(card => {
    const selected = card.dataset.task === task
    card.classList.toggle('is-active', selected)
    card.setAttribute('aria-pressed', String(selected))
  })
  $('#beautify-input').hidden = task !== 'beautify'
  $('#generate-input').hidden = task !== 'generate'
  $('#input-step-help').textContent = task === 'beautify'
    ? '选择要美化的 PPTX；模板或参考只改变视觉，不替换内容。'
    : '制作新 PPT 不需要先填内容，AI 会在新对话里与你确认。'
  if (task === 'beautify') void subscribeDrop()
  controls()
}

function setVisualSource(next) {
  visualSource = next
  $$('[data-visual]').forEach(card => {
    const selected = card.dataset.visual === visualSource
    card.classList.toggle('is-active', selected)
    card.setAttribute('aria-pressed', String(selected))
  })
  $('#auto-panel').hidden = visualSource !== 'auto'
  $('#template-panel').hidden = visualSource !== 'template'
  $('#custom-panel').hidden = visualSource !== 'custom'
  controls()
}

function addFiles(incoming) {
  for (const item of incoming) {
    const path = typeof item === 'string' ? item.trim() : item?.path
    if (!path) continue
    if (!path.toLowerCase().endsWith('.pptx')) {
      report('美化入口只接受 PPTX 文件。', true)
      continue
    }
    if (!files.some(entry => entry.path === path)) {
      files.push({ path, name: item?.name || path.split('/').pop() || path })
    }
  }
  templateDraft = ''
  templateDraftSignature = ''
  renderFiles()
  report(files.length ? `已选择 ${files.length} 个文件。` : '尚未选择文件。')
}

function renderFiles() {
  const container = $('[data-files-beautify]')
  container.replaceChildren()
  for (const [index, file] of files.entries()) {
    const chip = document.createElement('span')
    chip.className = 'file-chip'
    const name = document.createElement('span')
    name.textContent = file.name
    name.title = file.path
    const remove = document.createElement('button')
    remove.type = 'button'
    remove.textContent = '×'
    remove.setAttribute('aria-label', `移除 ${file.name}`)
    remove.addEventListener('click', () => {
      files.splice(index, 1)
      templateDraft = ''
      templateDraftSignature = ''
      renderFiles()
    })
    chip.append(name, remove)
    container.append(chip)
  }
  controls()
}

function buildRequest(templateOverride = null, ignoreDraft = false) {
  if (!ignoreDraft && visualSource === 'template' && selectedTemplate && templateDraft.trim()
      && templateDraftSignature === currentTemplateSignature()) {
    return templateDraft
  }
  const activeTemplate = templateOverride || selectedTemplate
  const beautify = task === 'beautify'
  const creative = lane === 'creative'
  let text = beautify
    ? '请使用 meiyao-ppt（qoder-meiyao-ppt:ppt-beautify）技能美化这份 PPT。\n'
    : '请使用 meiyao-ppt（qoder-meiyao-ppt:ppt-generate）技能制作一份可编辑 PPTX。\n'
  text += `任务类型：task_type=${task}。\n`
  text += visualSource === 'template'
    ? (creative
      ? '制作模式：创意设计（保留模板视觉语言与阴影层级，允许按需突破固定槽位进行模型自主构图与自由 HTML 创作；如需换色直接用 recolor_template.py 一键完成）。\n'
      : '制作模式：稳定生产（已有 PPT 美化统一走 ds_run.py --mode beautify，优先原生 OOXML 真克隆保留模板阴影与版式；如需换色直接用 recolor_template.py 一键完成，稳快交付）。\n')
    : (creative
      ? '制作模式：创意设计（走 full 路线，用 reference_sheets.py search 只看 1 张 Top-12 选型墙锁定全局风格锚点与 Design Tokens，以 mode: style-anchor 记录审阅，单页结构严格按 layout-recipes.md 文字配方自主构图，不再逐页翻散图库凑 30% 配额）。\n'
      : '制作模式：稳定生产（默认优先从内置 36 套商用模板中按行业/色系智能匹配 1 套 + recolor_template.py 一键换色 + template_clone_fill.py 原页克隆；仅用户明确不套模板时走 ds_run.py 与已验证 gb-* 组件，严禁对架构/卡片页手写 mode: hero）。\n')

  if (visualSource === 'auto') {
    const note = noteFor('auto')
    text += '视觉依据：AI 自行决策。\n'
    if (note) text += `补充方向：${note}\n`
    text += creative
      ? '创意设计下请用 reference_sheets.py search 只看 1 张 Top-12 选型墙锁定全局风格锚点（mode: style-anchor），单页结构按 layout-recipes.md 配方自主构图，不再逐页开散图凑 30% 配额。\n'
      : '稳定生产下优先按行业与色系从内置 36 套商用模板中智能匹配 1 套 + recolor_template.py 一键换色 + template_clone_fill.py 原页克隆；仅用户明确不套模板时走 ds_run.py 黄金组件。\n'
  } else if (visualSource === 'template') {
    const note = noteFor('template')
    text += '视觉依据：严格套用指定模板（不是借鉴风格）。\n'
    text += `目标模板：${activeTemplate.id}《${activeTemplate.name}》。\n`
    text += beautify
      ? `请统一通过主入口 ds_run.py --mode beautify --deck decks/<slug> --stage intake|prep|compose|build|rep|check|deliver 执行（先跑 --stage intake 自动产出原稿拼图与模板 Top-2 推荐页拼图，无需全量渲染模板）；优先使用 template_clone_fill.py 原生 OOXML 克隆保留模板阴影与版式，如需换色直接调用 recolor_template.py 一键完成（禁止自建 bg-tests/ 或 test-*.pptx 试错），交付前必须完成 --stage rep 实机渲染核验。\n`
      : `请先用 template_selector.py choose ${activeTemplate.id} --deck decks/<slug> --task-type ${task} 锁定该模板，优先走原生克隆与已验证组件；如需换色直接用 recolor_template.py 一键完成。\n`
    if (note) text += `补充要求：${note}\n`
    text += beautify
      ? '请以该模板的页面骨架和视觉语言作为美化目标，但保留原 PPT 的文字、数字、表格单元格、页序、备注和图片像素。\n'
      : '请使用该模板作为制作底稿，锁定一版视觉，再进入内容大纲。\n'
  } else {
    text += '视觉依据：借鉴 / 自定义方向。\n'
    text += `方向描述：${noteFor('custom')}\n`
    text += '只借风格、模块造型与配色，不套固定槽位；同时自动检索当前工作区参考图与内置参考库辅助审阅。\n'
  }

  if (beautify) {
    text += `本地文件路径：\n${files.map(file => file.path).join('\n')}\n`
    text += '请直接读取以上绝对路径，不要依赖附件。保留文字、数字、表格单元格、图片像素、页序和备注；原图可移动、缩放与合理裁切。'
    text += visualSource === 'template'
      ? '模板模式不要默认运行 reference_map.py；只有缺页型或用户明确要求时才补充参考。'
      : '按核心流程完成现状盘点、自动参考、代表页确认和真实 PPTX 验证。'
    text += '完成现状盘点后必须询问是否需要新增生成图片，并给出封面、目录、章节页、结束页等范围建议；用 project_decisions.py image-policy 记录。美化时新增图片只用于用户授权页面，不替换或修改原图像素。'
  } else {
    text += '请按核心流程读取资料并起草逐页大纲（附默认受众/页数设定与图片策略 A/B/C），打包完成第 1 次确认；大纲与代表页实机图确认前不要批量出稿。'
  }
  return text
}

async function sendRequest(text) {
  if (!ready || busy || closed) return
  busy = true
  controls()
  report('正在创建新会话…')
  lastRequest = text
  try {
    if (!capabilities.message) {
      copyButton.classList.remove('hidden')
      try {
        await navigator.clipboard.writeText(text)
        report('当前会话不支持直接发送，请求已复制；请粘贴到新对话。', false, true)
      } catch {
        report('当前会话不支持直接发送，请使用“复制当前请求”。', true)
      }
      return
    }
    const background = capabilities.experimental?.['qoder/message']?.background === true
    await request('ui/message', {
      role: 'user',
      content: [{ type: 'text', text }],
      _meta: { 'qoder/message': { target: 'new', send: true, background } },
    })
    report('请求已发送到新会话。若未自动跳转，请检查会话列表。', false, true)
  } catch (error) {
    copyButton.classList.remove('hidden')
    report(`${error.message} 不要自动重试；请先检查会话是否已创建。`, true)
  } finally {
    busy = false
    controls()
  }
}

async function start() {
  if (task === 'beautify' && files.length === 0) {
    report('请先选择或粘贴 PPTX 路径。', true)
    return
  }
  if (visualSource === 'template' && !selectedTemplate) {
    report('请先选择一套视觉模板。', true)
    return
  }
  if (visualSource === 'custom' && !noteFor('custom')) {
    report('请填写借鉴或方向描述。', true)
    return
  }
  await sendRequest(buildRequest())
}

function renderTemplateTabs() {
  const tabs = $('#template-tabs')
  tabs.replaceChildren()
  const all = document.createElement('button')
  all.type = 'button'
  all.className = 'template-tab' + (templateCategory === '' ? ' is-active' : '')
  all.textContent = '全部'
  all.setAttribute('aria-pressed', String(templateCategory === ''))
  all.addEventListener('click', () => { templateCategory = ''; renderTemplateTabs(); renderTemplateGrid() })
  tabs.append(all)
  for (const name of catalog.categories) {
    const tab = document.createElement('button')
    tab.type = 'button'
    tab.className = 'template-tab' + (templateCategory === name ? ' is-active' : '')
    tab.textContent = name
    tab.setAttribute('aria-pressed', String(templateCategory === name))
    tab.addEventListener('click', () => { templateCategory = name; renderTemplateTabs(); renderTemplateGrid() })
    tabs.append(tab)
  }
}

function renderTemplateGrid() {
  const grid = $('#template-grid')
  grid.replaceChildren()
  const visible = templateCategory === '' ? catalog.templates : catalog.templates.filter(item => item.category === templateCategory)
  for (const template of visible) {
    const card = document.createElement('button')
    card.type = 'button'
    card.className = 'template-card'
    card.title = template.name
    const image = document.createElement('img')
    image.src = template.cover
    image.alt = `${template.name}封面`
    image.loading = 'lazy'
    image.draggable = false
    const name = document.createElement('span')
    name.className = 'template-name'
    name.textContent = template.name
    const pages = document.createElement('span')
    pages.className = 'template-pages'
    pages.textContent = `${template.slideCount} 页`
    card.append(image, pages, name)
    card.addEventListener('click', () => { void openTemplatePreview(template) })
    grid.append(card)
  }
}

function showTemplateBrowser() {
  $('#template-browser').hidden = false
  $('#template-preview').hidden = true
  previewTemplate = null
}

function openTemplates() {
  showTemplateBrowser()
  $('#template-modal').hidden = false
  document.body.style.overflow = 'hidden'
  $('[data-close-templates]').focus()
}

function closeTemplates() {
  $('#template-modal').hidden = true
  document.body.style.overflow = ''
  const focusTarget = selectedTemplate ? $('[data-change-template]') : $('[data-open-templates]')
  focusTarget.focus()
}

function previewUri(template, index) {
  return `ui://meiyao-ppt/template/${template.id}/${String(index + 1).padStart(2, '0')}.webp`
}

async function loadPreviewUrl(template, index) {
  const key = `${template.id}:${index}`
  if (previewUrls.has(key)) return previewUrls.get(key)
  const result = await request('resources/read', { uri: previewUri(template, index) })
  const content = result?.contents?.[0]
  if (!content?.blob) throw new Error('模板预览读取失败')
  const binary = atob(content.blob)
  const bytes = Uint8Array.from(binary, char => char.charCodeAt(0))
  const url = URL.createObjectURL(new Blob([bytes], { type: content.mimeType || 'image/webp' }))
  previewUrls.set(key, url)
  return url
}

async function renderPreviewStrip() {
  const strip = $('#preview-strip')
  strip.replaceChildren()
  const buttons = []
  for (let index = 0; index < previewTemplate.previewCount; index++) {
    const button = document.createElement('button')
    button.type = 'button'
    button.className = 'preview-thumb' + (index === previewIndex ? ' is-active' : '')
    button.title = `第 ${index + 1} 页`
    button.setAttribute('aria-label', `预览第 ${index + 1} 页`)
    const image = document.createElement('img')
    image.alt = ''
    image.loading = 'lazy'
    button.append(image)
    button.addEventListener('click', () => showPreviewPage(index))
    strip.append(button)
    buttons.push({ button, image, index })
  }
  for (let start = 0; start < buttons.length; start += 4) {
    await Promise.all(buttons.slice(start, start + 4).map(async ({ button, image, index }) => {
      try {
        image.src = await loadPreviewUrl(previewTemplate, index)
      } catch {
        button.textContent = String(index + 1)
      }
    }))
  }
}

async function showPreviewPage(index) {
  if (!previewTemplate) return
  previewIndex = Math.max(0, Math.min(index, previewTemplate.previewCount - 1))
  $$('.preview-thumb').forEach((button, at) => button.classList.toggle('is-active', at === previewIndex))
  $('#preview-count').textContent = `${previewIndex + 1} / ${previewTemplate.previewCount}`
  try {
    $('#preview-image').src = await loadPreviewUrl(previewTemplate, previewIndex)
    $('#preview-image').alt = `${previewTemplate.name} · 第 ${previewIndex + 1} 页`
  } catch (error) {
    report(error.message, true)
  }
}

async function openTemplatePreview(template) {
  previewTemplate = template
  previewIndex = 0
  $('#template-browser').hidden = true
  $('#template-preview').hidden = false
  $('#preview-name').textContent = template.name
  $('#preview-description').textContent = template.description
  $('#preview-count').textContent = `1 / ${template.previewCount}`
  const tags = $('#preview-tags')
  tags.replaceChildren()
  for (const tag of [template.category, ...template.tags]) {
    const node = document.createElement('span')
    node.className = 'tag'
    node.textContent = tag
    tags.append(node)
  }
  $('[data-preview-request]').value = buildRequest(template, true)
  await renderPreviewStrip()
  await showPreviewPage(0)
  $('[data-back-template-grid]').focus()
}

function backToTemplateGrid() {
  showTemplateBrowser()
  $('[data-close-templates]').focus()
}

function usePreviewTemplate() {
  if (!previewTemplate) return
  selectedTemplate = previewTemplate
  templateDraft = $('[data-preview-request]').value.trim() || buildRequest(previewTemplate, true)
  templateDraftSignature = currentTemplateSignature()
  $('#selected-template-thumb').src = selectedTemplate.cover
  $('#selected-template-thumb').alt = `${selectedTemplate.name}封面`
  $('#selected-template-name').textContent = `${selectedTemplate.id}《${selectedTemplate.name}》`
  $('#selected-template').hidden = false
  $('[data-open-templates]').hidden = true
  closeTemplates()
  controls()
  report(`已选择严格模板：${selectedTemplate.name}`, false, true)
}

function clearTemplate() {
  selectedTemplate = null
  templateDraft = ''
  templateDraftSignature = ''
  $('#selected-template').hidden = true
  $('[data-open-templates]').hidden = false
  controls()
  $('[data-open-templates]').focus()
  report('已清除模板，请重新选择视觉依据或改用 AI 自行参考。')
}

async function pickBeautify() {
  if (!ready || busy) return
  const picker = capabilities.experimental?.['qoder/files']
  if (!picker?.pick) {
    $('[data-path-beautify]').focus()
    report('当前会话不支持文件选择器，请粘贴本地文件路径。')
    return
  }
  try {
    const result = await request('qoder/files/pick', { extensions: ['pptx'] })
    addFiles(result?.files ?? [])
  } catch (error) {
    report(error.message, true)
  }
}

async function subscribeDrop() {
  if (task !== 'beautify' || !capabilities.experimental?.['qoder/files']?.drop) return
  try {
    await request('qoder/files/subscribe-drop', { extensions: ['pptx'] })
  } catch {
    report('文件拖放不可用，仍可使用文件选择器或粘贴路径。')
  }
}

function applyContext(value) {
  context = { ...context, ...value }
  if (['light', 'dark'].includes(context.theme)) document.documentElement.dataset.theme = context.theme
}

function receive(event) {
  if (event.source !== window.parent || closed) return
  const message = event.data
  if (!message || message.jsonrpc !== '2.0' || typeof message !== 'object') return
  if (!message.method && pending.has(message.id)) {
    const pendingItem = pending.get(message.id)
    if (!('error' in message) && !('result' in message)) return
    pending.delete(message.id)
    clearTimeout(pendingItem.timer)
    if (message.error) pendingItem.reject(new Error(message.error?.message || 'Qoder 未完成操作。'))
    else pendingItem.resolve(message.result)
    return
  }
  if (message.method === 'ui/notifications/tool-result') {
    const mode = message.params?.structuredContent?.mode
    if (mode === 'beautify' || mode === 'generate') {
      setTask(mode)
      report(mode === 'beautify' ? '已定位到美化任务，请选择 PPTX 与视觉依据。' : '已定位到制作任务，请选择视觉依据。')
    }
  } else if (message.method === 'ui/notifications/host-context-changed') {
    applyContext(message.params ?? {})
  } else if (message.method === 'qoder/files/notifications/selected') {
    if (task === 'beautify') addFiles(message.params?.files ?? [])
  } else if (message.method === 'ui/notifications/tool-cancelled') {
    report('入口已取消，可以重新选择。')
  } else if (message.id !== undefined) {
    if (message.method === 'ping') send({ id: message.id, result: {} })
    else if (message.method === 'ui/resource-teardown') {
      send({ id: message.id, result: {} })
      dispose()
    } else send({ id: message.id, error: { code: -32601, message: 'Method not supported' } })
  }
}

function dispose() {
  if (closed) return
  closed = true
  for (const pendingItem of pending.values()) {
    clearTimeout(pendingItem.timer)
    pendingItem.reject(new Error('应用已关闭。'))
  }
  pending.clear()
  window.removeEventListener('message', receive)
  window.removeEventListener('pagehide', dispose)
  for (const cleanup of cleanups) cleanup()
  cleanups.length = 0
  for (const url of previewUrls.values()) URL.revokeObjectURL(url)
  previewUrls.clear()
  report('应用已关闭')
}

const cleanups = []
const listen = (node, event, handler) => {
  node.addEventListener(event, handler)
  cleanups.push(() => node.removeEventListener(event, handler))
}

for (const card of $$('[data-task]')) listen(card, 'click', () => setTask(card.dataset.task))
for (const card of $$('[data-lane]')) listen(card, 'click', () => setLane(card.dataset.lane))
for (const card of $$('[data-visual]')) listen(card, 'click', () => setVisualSource(card.dataset.visual))
for (const note of $$('[data-note]')) listen(note, 'input', () => {
  if (note.dataset.note === 'template') {
    templateDraft = ''
    templateDraftSignature = ''
  }
  controls()
})
listen($('[data-open-templates]'), 'click', openTemplates)
listen($('[data-change-template]'), 'click', openTemplates)
listen($('[data-clear-template]'), 'click', clearTemplate)
listen($('[data-close-templates]'), 'click', closeTemplates)
listen($('[data-back-template-grid]'), 'click', backToTemplateGrid)
listen($('[data-use-preview-template]'), 'click', usePreviewTemplate)
listen($('#template-modal'), 'click', event => {
  if (event.target === $('#template-modal')) closeTemplates()
})
listen(document, 'keydown', event => {
  if (event.key === 'Escape' && !$('#template-modal').hidden) closeTemplates()
})
listen($('[data-pick-beautify]'), 'click', () => { void pickBeautify() })
listen(startButton, 'click', () => { void start() })
listen($('[data-path-beautify]'), 'change', event => addFiles(event.target.value.split(/\n+/).map(value => ({ path: value.trim() }))))
copyButton._copy = async () => {
  try {
    await navigator.clipboard.writeText(lastRequest)
    report('请求已复制。', false, true)
  } catch {
    report('复制失败，请手动选择文本。', true)
  }
}
listen(copyButton, 'click', copyButton._copy)
window.addEventListener('message', receive)
window.addEventListener('pagehide', dispose)

renderTemplateTabs()
renderTemplateGrid()
setTask(task)
setLane(lane)
setVisualSource(visualSource)
controls()

if (window.parent === window) {
  report('请在 Qoder 中打开这个插件；直接打开 HTML 不会连接宿主。', true)
} else {
  request('ui/initialize', {
    protocolVersion: '2026-01-26',
    appInfo: { name: 'meiyao-ppt-studio', version: '0.4.0' },
    appCapabilities: { availableDisplayModes: ['fullscreen'] },
  }).then(result => {
    if (closed) return
    if (result?.protocolVersion !== '2026-01-26') throw new Error('Qoder 协议版本不匹配，请更新客户端。')
    capabilities = result.hostCapabilities ?? {}
    applyContext(result.hostContext ?? {})
    ready = true
    controls()
    send({ method: 'ui/notifications/initialized', params: {} })
    report('已连接。按顺序选择任务、视觉依据和任务输入即可。', false, true)
    if (task === 'beautify') void subscribeDrop()
  }).catch(error => {
    if (!closed) report(error.message, true)
  })
}
