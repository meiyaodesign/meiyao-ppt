/**
 * Client half of the meiyao-ppt bundle: the skill's first step — choose the
 * visual entry — as a panel beside the chat.
 *
 * The panel opens from the Sidebar's panel list and lands directly on step 1 of
 * the `meiyao-ppt` workflow: a category tab row and the bundled template grid
 * (covers from `skill/assets/templates`), with the other two entries the skill
 * accepts — borrow a reference, or take a custom direction — beside the grid.
 * A cover opens the template's full page preview; the confirm action hands the
 * choice to a new conversation as a draft prompt, so the agent starts from the
 * same decision the skill expects instead of re-asking it.
 *
 * Nothing here writes files or runs the deck pipeline: the Host half serves the
 * catalog and the cover/page images, and the agent drives the skill itself.
 */

window.__ModuleLoader__.load({
  id: '@local/dsh-plugin-meiyao-ppt',
  factory(require) {
    const React = require('react')
    const { useCallback, useEffect, useMemo, useState } = React
    const h = React.createElement

    const NS = 'meiyao-ppt'
    const PANEL_ID = 'meiyao-ppt'
    const CATALOG_PATH = '/api/meiyao-ppt/catalog'
    const ASSET_PATH = '/api/meiyao-ppt/asset'
    const WORKSPACE_PATH = '/api/meiyao-ppt/workspace'

    /** The `t` the skill accepts besides "use a bundled template". */
    const MODE_REFERENCE = 'reference'
    const MODE_CUSTOM = 'custom'

    const en = {
      'panel': 'Meiyao deck studio',
      'step': 'Step 1',
      'title': 'Choose the visual entry',
      'subtitle': 'Use a bundled template, borrow a reference, or take a custom direction. The deck is built from the choice you make here.',
      'all': 'All',
      'close': 'Back to chat',
      'loading': 'Loading the template library…',
      'loadFailed': 'The template library could not be loaded.',
      'retry': 'Retry',
      'templates': 'templates',
      'slides': 'slides',
      'editable': 'Editable',
      'ratio': 'Shape',
      'category': 'Category',
      'requestLabel': 'Request to send (editable)',
      'use': 'Use this template',
      'back': 'All templates',
      'previous': 'Previous page',
      'next': 'Next page',
      'preview': 'Page preview',
      'referenceTitle': 'Borrow a reference',
      'referenceNote': 'Name a style, brand, or reference image. Its modules and colors are borrowed without fixed slots; the bundled reference library is also searched automatically.',
      'referencePlaceholder': 'For example: Apple keynote restraint — large type, black-and-white photography, one accent color.',
      'customTitle': 'Custom direction',
      'customNote': 'Describe the direction in your own words. No template or named reference is required; the bundled reference library is searched automatically before one or three directions are proposed.',
      'customPlaceholder': 'For example: warm editorial report for a design studio, Chinese serif titles, paper texture.',
      'start': 'Start in a new chat',
      'starting': 'Opening the chat…',
      'noWorkspace': 'The request could not be sent. Copy it below and send it in a chat.',
      'draftNote': 'The request was placed in a new chat as a draft. Read it there and press send to start.',
      'failNoWorkspace': 'No Workspace is available to open a conversation in.',
      'failNoServices': 'This build does not expose the session services the panel needs to open a conversation.',
      'failRejected': 'The conversation refused the request',
      'failStep': 'The step failed at',
      'copy': 'Copy',
      'copied': 'Copied',
      'dismiss': 'Dismiss',
      'promptLabel': 'Request sent to the chat',
      'emptyCategory': 'No template in this category yet.',
      'cover': 'Template cover',
      'of': 'of',
    }

    const zh = {
      'panel': '没药PPT制作',
      'step': '第一步',
      'title': '选择视觉入口',
      'subtitle': '套用内置模板、借鉴参考风格，或给出自定义方向。后面整套稿子都从这个选择出发。',
      'all': '全部',
      'close': '回到对话',
      'loading': '正在读取模板库…',
      'loadFailed': '模板库读取失败。',
      'retry': '重试',
      'templates': '套模板',
      'slides': '页',
      'editable': '可编辑',
      'ratio': '比例',
      'category': '分类',
      'requestLabel': '将发出的请求（可编辑）',
      'use': '使用此模板',
      'back': '全部模板',
      'previous': '上一页',
      'next': '下一页',
      'preview': '页面预览',
      'referenceTitle': '借鉴参考',
      'referenceNote': '说出想借鉴的风格、品牌或参考图。只借模块造型与配色，不套固定槽位；同时默认自动检索内置参考库。',
      'referencePlaceholder': '例如：苹果发布会的克制感——大字、黑白摄影、一个强调色。',
      'customTitle': '自定义方向',
      'customNote': '用你自己的话描述方向。不套模板、不指定参考也可以；先自动检索内置参考库并完成逐页审阅，再出一版或三版。',
      'customPlaceholder': '例如：设计工作室的暖调编辑风汇报，中文宋体标题，纸感底色。',
      'start': '在新对话中开始',
      'starting': '正在打开对话…',
      'noWorkspace': '请求没有发出去。复制下面的文字，在对话里发一次。',
      'draftNote': '请求已经放进新对话的草稿框，到对话里确认后按发送即可开始。',
      'failNoWorkspace': '没有可用的工作区，无法打开新对话。',
      'failNoServices': '当前这个版本没有暴露面板所需的会话服务，无法打开新对话。',
      'failRejected': '对话拒绝了这次请求',
      'failStep': '失败在步骤',
      'copy': '复制',
      'copied': '已复制',
      'dismiss': '知道了',
      'promptLabel': '已发到对话的请求',
      'emptyCategory': '这个分类下暂时没有模板。',
      'cover': '模板封面',
      'of': '/',
    }

    const CSS = `
.mp-page { position:relative; display:flex; flex-direction:column; width:100%; height:100%;
  min-width:0; min-height:0; overflow:hidden; color:var(--dsw-alias-label-primary);
  background:var(--dsw-alias-bg-base); font-size:14px; line-height:1.6; -webkit-font-smoothing:antialiased; }
.mp-scroll { flex:1; min-height:0; overflow:auto; scrollbar-gutter:stable; }
.mp-content { max-width:1180px; margin:0 auto; padding:26px clamp(20px,3.4vw,44px) 56px; }

.mp-head { display:flex; align-items:flex-start; gap:16px; margin-bottom:20px; }
.mp-headText { flex:1; min-width:0; }
.mp-step { display:inline-flex; align-items:center; height:20px; padding:0 8px; border-radius:6px;
  font-size:11px; line-height:20px; font-weight:500; letter-spacing:.02em;
  background:color-mix(in srgb, var(--dsw-alias-brand-primary) 14%, transparent);
  color:var(--dsw-alias-brand-primary); }
.mp-title { margin:10px 0 6px; font-size:20px; line-height:28px; font-weight:600; letter-spacing:-.01em; }
.mp-subtitle { margin:0; max-width:64ch; font-size:13px; line-height:20px;
  color:var(--dsw-alias-label-secondary); }

.mp-iconBtn { display:flex; flex:none; align-items:center; justify-content:center; width:30px; height:30px;
  margin:0; padding:0; border:1px solid transparent; border-radius:8px; background:transparent;
  color:var(--dsw-alias-label-secondary); cursor:pointer; transition:background .12s ease, color .12s ease; }
.mp-iconBtn:hover { background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-primary); }
.mp-iconBtn:focus-visible { outline:none; border-color:var(--dsw-alias-brand-primary); }

.mp-tabs { display:flex; flex-wrap:wrap; align-items:center; gap:6px; margin:0 0 18px; }
.mp-tab { height:34px; margin:0; padding:0 15px; border:1px solid transparent; border-radius:9px;
  background:transparent; color:var(--dsw-alias-label-secondary); font:inherit; font-size:13px;
  line-height:32px; cursor:pointer; transition:background .12s ease, color .12s ease; }
.mp-tab:hover { background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-primary); }
.mp-tab:focus-visible { outline:none; border-color:var(--dsw-alias-brand-primary); }
.mp-tab.isActive { background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-primary); font-weight:600; }
.mp-count { margin-left:auto; font-size:12px; color:var(--dsw-alias-label-secondary);
  font-variant-numeric:tabular-nums; }

.mp-entries { display:grid; grid-template-columns:repeat(2, minmax(0,1fr)); gap:12px; margin-bottom:20px; }
@media (max-width:720px) { .mp-entries { grid-template-columns:minmax(0,1fr); } }
.mp-entry { display:flex; align-items:flex-start; gap:12px; min-width:0; padding:14px 16px;
  border:1px dashed var(--dsw-alias-border-l2); border-radius:12px; background:transparent;
  color:inherit; font:inherit; text-align:left; cursor:pointer;
  transition:border-color .12s ease, background .12s ease; }
.mp-entry:hover { border-color:var(--dsw-alias-brand-primary);
  background:color-mix(in srgb, var(--dsw-alias-brand-primary) 6%, transparent); }
.mp-entry:focus-visible { outline:none; border-color:var(--dsw-alias-brand-primary);
  box-shadow:0 0 0 3px color-mix(in srgb, var(--dsw-alias-brand-primary) 18%, transparent); }
.mp-entry.isActive { border-style:solid; border-color:var(--dsw-alias-brand-primary);
  background:color-mix(in srgb, var(--dsw-alias-brand-primary) 8%, transparent); }
.mp-entryIcon { display:flex; flex:none; align-items:center; justify-content:center; width:30px; height:30px;
  border-radius:8px; background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-primary); }
.mp-entryBody { min-width:0; }
.mp-entryTitle { display:block; font-size:13px; line-height:20px; font-weight:600; }
.mp-entryNote { display:block; margin-top:2px; font-size:12px; line-height:18px;
  color:var(--dsw-alias-label-secondary); }

.mp-form { display:flex; flex-direction:column; gap:8px; margin:0 0 20px; padding:16px;
  border:1px solid var(--dsw-alias-border-l1); border-radius:12px; background:var(--dsw-alias-bg-layer-1); }
.mp-formNote { margin:0; font-size:12px; line-height:18px; color:var(--dsw-alias-label-secondary); }
.mp-textarea { box-sizing:border-box; width:100%; min-height:76px; padding:10px 12px;
  border:1px solid var(--dsw-alias-border-l1); border-radius:10px; background:var(--dsw-alias-bg-base);
  color:inherit; font:inherit; font-size:13px; line-height:21px; resize:vertical; }
.mp-textarea::placeholder { color:var(--dsw-alias-label-secondary); opacity:.72; }
.mp-textarea:focus-visible { outline:none; border-color:var(--dsw-alias-brand-primary);
  box-shadow:0 0 0 3px color-mix(in srgb, var(--dsw-alias-brand-primary) 18%, transparent); }
.mp-optBlock { display:flex; flex-direction:column; gap:6px; margin-top:4px; }
.mp-optRow { display:flex; flex-wrap:wrap; gap:6px; }
.mp-optChip { padding:4px 10px; border-radius:99px; font:inherit; font-size:12px; cursor:pointer;
  background:var(--dsw-alias-bg-base); color:var(--dsw-alias-label-secondary);
  border:1px solid var(--dsw-alias-border-l1); transition:all .14s ease; }
.mp-optChip:hover { border-color:var(--dsw-alias-brand-primary); color:var(--dsw-alias-label-primary); }
.mp-optChip.isActive { color:var(--dsw-alias-brand-primary); border-color:var(--dsw-alias-brand-primary);
  background:color-mix(in srgb, var(--dsw-alias-brand-primary) 12%, var(--dsw-alias-bg-base)); font-weight:600; }
.mp-formRow { display:flex; align-items:center; gap:10px; }
.mp-primary { height:34px; margin:0; padding:0 16px; border:1px solid transparent; border-radius:9px;
  background:var(--dsw-alias-label-primary); color:var(--dsw-alias-bg-base); font:inherit; font-size:13px;
  font-weight:500; cursor:pointer; transition:opacity .12s ease; }
.mp-primary:hover { opacity:.88; }
.mp-primary:focus-visible { outline:none;
  box-shadow:0 0 0 3px color-mix(in srgb, var(--dsw-alias-brand-primary) 30%, transparent); }
.mp-primary[disabled] { opacity:.4; cursor:default; }
.mp-ghost { height:34px; margin:0; padding:0 14px; border:1px solid var(--dsw-alias-border-l1);
  border-radius:9px; background:transparent; color:inherit; font:inherit; font-size:13px; cursor:pointer; }
.mp-ghost:hover { background:var(--dsw-alias-bg-layer-2); }
.mp-ghost:focus-visible { outline:none; border-color:var(--dsw-alias-brand-primary); }
.mp-hint { font-size:12px; line-height:18px; color:var(--dsw-alias-label-secondary); }
.mp-error { font-size:12px; line-height:18px; color:var(--dsw-alias-state-error-primary); }

.mp-grid { display:grid; grid-template-columns:repeat(4, minmax(0,1fr)); gap:16px; }
@media (max-width:1080px) { .mp-grid { grid-template-columns:repeat(3, minmax(0,1fr)); } }
@media (max-width:820px) { .mp-grid { grid-template-columns:repeat(2, minmax(0,1fr)); } }
@media (max-width:540px) { .mp-grid { grid-template-columns:minmax(0,1fr); } }

.mp-card { position:relative; display:block; width:100%; margin:0; padding:0; overflow:hidden;
  aspect-ratio:16/9; border:1px solid var(--dsw-alias-border-l1); border-radius:12px;
  background:var(--dsw-alias-bg-layer-2); cursor:pointer;
  transition:border-color .14s ease, box-shadow .14s ease, transform .14s ease; }
.mp-card:hover { border-color:var(--dsw-alias-border-l2); transform:translateY(-1px);
  box-shadow:0 6px 20px rgba(0,0,0,.14); }
.mp-card:focus-visible { outline:none; border-color:var(--dsw-alias-brand-primary);
  box-shadow:0 0 0 3px color-mix(in srgb, var(--dsw-alias-brand-primary) 22%, transparent); }
.mp-card img { display:block; width:100%; height:100%; object-fit:cover; }
.mp-cardFallback { display:flex; align-items:center; justify-content:center; width:100%; height:100%;
  padding:12px; font-size:12px; color:var(--dsw-alias-label-secondary); text-align:center;
  background:linear-gradient(140deg, var(--dsw-alias-bg-layer-2), var(--dsw-alias-bg-layer-1)); }
.mp-cardShade { position:absolute; right:0; bottom:0; left:0; height:52%;
  background:linear-gradient(to top, rgba(0,0,0,.62) 0%, rgba(0,0,0,.28) 46%, rgba(0,0,0,0) 100%);
  pointer-events:none; }
.mp-cardName { position:absolute; bottom:10px; left:13px; right:13px; display:block;
  overflow:hidden; text-overflow:ellipsis; white-space:nowrap; font-size:13px; line-height:20px;
  font-weight:600; color:#fff; text-shadow:0 1px 6px rgba(0,0,0,.45); }
.mp-cardBadge { position:absolute; top:9px; right:9px; display:inline-flex; align-items:center;
  height:20px; padding:0 7px; border-radius:6px; font-size:11px; line-height:20px;
  font-variant-numeric:tabular-nums; color:#fff; background:rgba(0,0,0,.42);
  backdrop-filter:blur(6px); opacity:0; transition:opacity .14s ease; }
.mp-card:hover .mp-cardBadge, .mp-card:focus-visible .mp-cardBadge { opacity:1; }

.mp-draft { min-height:96px; font-size:12px; line-height:19px; }
.mp-noticeCard { margin:0 0 20px; border-color:var(--dsw-alias-state-error-primary); }
.mp-empty { padding:40px 0; text-align:center; font-size:13px; color:var(--dsw-alias-label-secondary); }

.mp-detail { display:grid; grid-template-columns:minmax(0,1fr) minmax(0,320px); gap:24px;
  align-items:start; }
@media (max-width:1000px) { .mp-detail { grid-template-columns:minmax(0,1fr); } }
.mp-stageWrap { min-width:0; }
.mp-stage { position:relative; overflow:hidden; aspect-ratio:16/9; border-radius:12px;
  border:1px solid var(--dsw-alias-border-l1); background:var(--dsw-alias-bg-layer-2); }
.mp-stage img { display:block; width:100%; height:100%; object-fit:contain; }
.mp-stageBar { display:flex; align-items:center; gap:8px; margin-top:10px; }
.mp-stageCount { margin:0 auto 0 0; font-size:12px; color:var(--dsw-alias-label-secondary);
  font-variant-numeric:tabular-nums; }
.mp-strip { display:flex; gap:8px; margin-top:14px; overflow-x:auto; padding-bottom:6px; }
.mp-stripItem { position:relative; flex:none; width:104px; aspect-ratio:16/9; overflow:hidden;
  padding:0; border:1px solid var(--dsw-alias-border-l1); border-radius:7px;
  background:var(--dsw-alias-bg-layer-2); cursor:pointer; }
.mp-stripItem img { display:block; width:100%; height:100%; object-fit:cover; }
.mp-stripItem.isActive { border-color:var(--dsw-alias-brand-primary);
  box-shadow:0 0 0 2px color-mix(in srgb, var(--dsw-alias-brand-primary) 26%, transparent); }
.mp-stripItem:focus-visible { outline:none; border-color:var(--dsw-alias-brand-primary); }

.mp-side { display:flex; flex-direction:column; gap:14px; min-width:0; }
.mp-sideTitle { margin:0; font-size:16px; line-height:24px; font-weight:600; }
.mp-sideDesc { margin:0; font-size:13px; line-height:21px; color:var(--dsw-alias-label-secondary); }
.mp-tags { display:flex; flex-wrap:wrap; gap:6px; }
.mp-tag { display:inline-flex; align-items:center; height:22px; padding:0 8px; border-radius:6px;
  font-size:11px; line-height:22px; background:var(--dsw-alias-bg-layer-2);
  color:var(--dsw-alias-label-secondary); }
.mp-meta { display:grid; grid-template-columns:auto minmax(0,1fr); gap:6px 14px; margin:0;
  font-size:12px; line-height:20px; }
.mp-meta dt { color:var(--dsw-alias-label-secondary); }
.mp-meta dd { margin:0; min-width:0; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
.mp-back { align-self:flex-start; display:inline-flex; align-items:center; gap:6px; height:30px;
  margin:0 0 14px; padding:0 11px 0 9px; border:1px solid var(--dsw-alias-border-l1);
  border-radius:8px; background:transparent; color:var(--dsw-alias-label-secondary); font:inherit;
  font-size:12px; cursor:pointer; }
.mp-back:hover { color:var(--dsw-alias-label-primary); background:var(--dsw-alias-bg-layer-2); }
.mp-back:focus-visible { outline:none; border-color:var(--dsw-alias-brand-primary); }

.mp-prompt { margin:0; padding:10px 12px; border:1px solid var(--dsw-alias-border-l1);
  border-radius:9px; background:var(--dsw-alias-bg-layer-2); font-size:12px; line-height:19px;
  white-space:pre-wrap; word-break:break-word; color:var(--dsw-alias-label-primary); }

.mp-center { display:flex; flex-direction:column; align-items:center; justify-content:center;
  gap:12px; min-height:320px; text-align:center; }
.mp-spinner { width:22px; height:22px; border-radius:50%;
  border:2px solid var(--dsw-alias-border-l2); border-top-color:var(--dsw-alias-brand-primary);
  animation:mp-spin .9s linear infinite; }
@keyframes mp-spin { to { transform:rotate(360deg); } }
@media (prefers-reduced-motion: reduce) { .mp-spinner { animation:none; } }
`

    /* ------------------------------------------------------------- host calls */

    /**
     * One JSON round trip against the Host routes.
     * @param path - absolute route path.
     * @returns the envelope's `value`.
     * @throws {Error} when the route answered a failure envelope.
     */
    async function request(path) {
      const response = await fetch(path, { method: 'GET' })
      const text = await response.text()
      let payload
      try {
        payload = JSON.parse(text)
      } catch {
        // A missing route answers the shell's HTML, not our envelope; keep the
        // status so a stale Host half reads as a plain 404 rather than a parse error.
        throw new Error(`${path} → HTTP ${response.status}`)
      }
      if (payload.ok !== true) throw new Error(payload.error ?? `${path} → HTTP ${response.status}`)
      return payload.value
    }

    /**
     * The URL one cover or page preview streams from.
     * @param path - a catalog-relative path such as `covers/t01.webp`.
     * @returns the same-origin asset path.
     */
    function assetUrl(path) {
      return `${ASSET_PATH}?path=${encodeURIComponent(path)}`
    }

    /**
     * Borrow one Client service from the plugin context.
     *
     * `ctx.get(name)` is the documented optional access, but a build that exposes
     * the service only as a context property would answer `undefined` there and
     * make every later step look like a silent no-op, so both spellings are tried.
     *
     * @param ctx - the plugin context.
     * @param name - the service key, such as `uiWorkspace`.
     * @returns the service, or undefined when this build does not mount it.
     */
    function borrowService(ctx, name) {
      if (ctx === undefined || ctx === null) return undefined
      try {
        if (typeof ctx.get === 'function') {
          const viaGet = ctx.get(name)
          if (viaGet !== undefined && viaGet !== null) return viaGet
        }
      } catch {
        // Fall through to the property spelling.
      }
      const direct = ctx[name]
      return direct === undefined ? undefined : direct
    }

    /**
     * Reject when a promise has not settled in time, so one stalled step cannot
     * leave the panel's action spinning forever.
     * @param promise - the work to bound.
     * @param ms - the budget in milliseconds.
     * @returns the promise's value, or a rejection when the budget expires.
     */
    function withTimeout(promise, ms) {
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => { reject(new Error('timeout')) }, ms)
        promise.then(
          value => { clearTimeout(timer); resolve(value) },
          error => { clearTimeout(timer); reject(error) },
        )
      })
    }

    /**
     * Build the draft prompt one choice sends, in the wording the skill expects.
     * @param choice - the entry the user confirmed.
     * @param note - the reference or direction text, when the entry needs one.
     * @param t - translator for user-facing fragments.
     * @returns the prompt text.
     */
    const ENHANCE_OPTS = [
      { id: 'editorial', label: '+ Claude 编辑风', text: '整体采用 Claude 编辑风（meiyao-theme.css 浅色暖纸或深色暖炭，无框细线排布 + 单点强调色）。' },
      { id: 'video_bg', label: '+ 视频封面', text: '封面/主视觉页嵌入循环无声 MP4 视频背景（kind:"video_bg"），上层文字保持 100% 原生可编辑；请先向我确认本地视频路径或按 references/interactive-media.md 选配免费视频素材。' },
      { id: 'model_3d', label: '+ 3D 模型', text: '关键展示页嵌入原生 .glb 3D 模型（kind:"model_3d"）并配静态 poster 降级图；请先向我确认本地 .glb 文件路径或按 references/interactive-media.md 推荐 CC0 开源模型。' },
      { id: 'jump', label: '+ 交互目录', text: '为目录页章节与关键返回按钮添加原生幻灯片内跳转（data-jump），支持放映时一键点击直达对应章节或返回目录。' },
      { id: 'morph', label: '+ 平滑切换 Morph', text: '整套转场采用 PowerPoint 原生平滑切换（--animate morph），相邻页面核心元素平滑过渡。' },
    ]

    function optBlockOf(opts) {
      if (!Array.isArray(opts) || opts.length === 0) return ''
      const set = new Set(opts)
      const lines = ENHANCE_OPTS.filter(o => set.has(o.id)).map(o => `- ${o.text}`)
      return lines.length ? `\n\n附加增强要求（按 references/interactive-media.md 执行）：\n${lines.join('\n')}` : ''
    }

    function EnhanceBar({ selected, onToggle }) {
      return h('div', { className: 'mp-optBlock' },
        h('span', { className: 'mp-label' }, '可选增强（默认不选，按需点亮）'),
        h('div', { className: 'mp-optRow' },
          ENHANCE_OPTS.map(o => h('button', {
            key: o.id,
            type: 'button',
            className: selected.includes(o.id) ? 'mp-optChip isActive' : 'mp-optChip',
            onClick: () => { onToggle(o.id) },
          }, o.label))))
    }

    function buildPrompt(choice) {
      if (typeof choice.prompt === 'string' && choice.prompt.trim() !== '') return choice.prompt
      const layoutRule = '美化已有 PPT 时，文字、数字、表格单元格和图片像素保持不变；原图的位置、尺寸、裁切和容器可以主动调整，不要因为“保留内容”而锁死原图大小。'
      const extra = optBlockOf(choice.opts)
      if (choice.kind === 'template') {
        return `用 meiyao-ppt 技能做一套演示文稿，使用内置模板 ${choice.id}《${choice.name}》——这是我在「没药PPT制作」面板里选定的模板。\n\n`
          + `请先按技能流程记录这次模板选择（template_selector.py choose ${choice.id}，authority=user-choice，`
          + '用户原话：在面板中选定该模板）。**我现在还没有上传资料或说明主题，请先简短确认模板并等我上传文件（Word/PDF/PPTX）或告知主题；不要在拿到并读完我的内容之前提前抛出一堆选择题。**'
          + '等你读完我的资料分析清楚后，再结合内容出大纲并向我确认重点、页数与生图策略；大纲和代表页确认前不要批量出稿。' + layoutRule + extra
      }
      if (choice.kind === MODE_REFERENCE) {
        return `用 meiyao-ppt 技能做一套演示文稿，视觉上借鉴下面的参考（我在「没药PPT制作」面板里写下）：\n\n`
          + `${choice.note.trim()}\n\n`
          + '只借风格、模块造型与配色，不套固定槽位；按技能流程记录为 reference 入口与 reference_policy=auto。'
          + '**请先简短确认并等我上传资料或说明主题，读完内容后再结合实际材料向我确认重点、页数与生图策略。**' + layoutRule + extra
      }
      return `用 meiyao-ppt 技能做一套演示文稿，方向如下（我在「没药PPT制作」面板里写下）：\n\n`
        + `${choice.note.trim()}\n\n`
        + '按技能流程记录为自定义方向与 reference_policy=auto。'
        + '**请先简短确认并等我上传资料或说明主题，读完内容后再结合实际材料向我确认一版/三版、大纲与生图策略。**' + layoutRule + extra
    }

    /* ------------------------------------------------------------------ glyphs */

    function glyph(size, ...children) {
      return h('svg', {
        viewBox: '0 0 24 24',
        width: size,
        height: size,
        fill: 'none',
        stroke: 'currentColor',
        strokeWidth: 1.7,
        strokeLinecap: 'round',
        strokeLinejoin: 'round',
        'aria-hidden': 'true',
        style: { display: 'block' },
      }, ...children)
    }

    function IconClose({ size = 16 }) {
      return glyph(size, h('path', { d: 'm6.4 6.4 11.2 11.2' }), h('path', { d: 'm17.6 6.4-11.2 11.2' }))
    }

    function IconBack({ size = 14 }) {
      return glyph(size, h('path', { d: 'm14.5 6-6 6 6 6' }))
    }

    function IconPrev({ size = 14 }) {
      return glyph(size, h('path', { d: 'm14.5 6-6 6 6 6' }))
    }

    function IconNext({ size = 14 }) {
      return glyph(size, h('path', { d: 'm9.5 6 6 6-6 6' }))
    }

    function IconLayers({ size = 16 }) {
      return glyph(size,
        h('path', { d: 'M12 3.5 3.8 7.8 12 12.1l8.2-4.3z' }),
        h('path', { d: 'm3.8 12.4 8.2 4.3 8.2-4.3' }),
        h('path', { d: 'm3.8 16.7 8.2 4.3 8.2-4.3' }))
    }

    function IconCompass({ size = 16 }) {
      return glyph(size,
        h('circle', { cx: 12, cy: 12, r: 8.4 }),
        h('path', { d: 'm15.2 8.8-1.8 4.6-4.6 1.8 1.8-4.6z' }))
    }

    /**
     * Sidebar glyph: a slide with a title bar, drawn in `currentColor` so the
     * Sidebar's own selected and unselected colors both apply.
     * @param props.size - rendered box in pixels.
     * @returns the svg glyph.
     */
    function PanelIcon({ size = 16 }) {
      return h('svg', {
        viewBox: '0 0 24 24',
        width: size,
        height: size,
        fill: 'none',
        stroke: 'currentColor',
        strokeWidth: 1.6,
        strokeLinecap: 'round',
        strokeLinejoin: 'round',
        'aria-hidden': 'true',
        style: { display: 'block' },
      },
      h('rect', { x: 2.8, y: 4.6, width: 18.4, height: 13.2, rx: 2.4 }),
      h('path', { d: 'M6.6 9h6.2' }),
      h('path', { d: 'M6.6 12.2h4.2' }),
      h('path', { d: 'M6.6 15.2h7.6' }),
      h('path', { d: 'M10 21h4' }))
    }

    /* --------------------------------------------------------------- components */

    /**
     * One cover tile: the template's cover, its name on the scrim, and the slide
     * count on hover. A cover that fails to load keeps the tile's shape and shows
     * the template name, so the grid never collapses.
     * @param props.item - the template.
     * @param props.t - translator.
     * @param props.onOpen - opens the detail view.
     * @returns the tile.
     */
    function TemplateCard({ item, t, onOpen }) {
      const [failed, setFailed] = useState(false)
      /** The grid draws this at ~250px, so the thumbnail tier is the right source. */
      const cover = item.coverThumb || item.cover
      return h('button', {
        type: 'button',
        className: 'mp-card',
        title: item.name,
        onClick: () => { onOpen(item) },
      },
      failed || cover === ''
        ? h('div', { className: 'mp-cardFallback' }, item.name)
        : h('img', {
          src: assetUrl(cover),
          alt: `${item.name} — ${t('cover')}`,
          loading: 'lazy',
          draggable: false,
          onError: () => { setFailed(true) },
        }),
      h('div', { className: 'mp-cardShade' }),
      h('span', { className: 'mp-cardName' }, item.name),
      h('span', { className: 'mp-cardBadge' }, `${item.slideCount} ${t('slides')}`))
    }

    /**
     * The template detail: page preview with page stepping, the template's own
     * description and metadata, and the confirm action.
     * @param props.item - the template.
     * @param props.t - translator.
     * @param props.onBack - returns to the grid.
     * @param props.onUse - confirms the choice.
     * @param props.busy - whether the request is already being sent.
     * @param props.draft - the request text that will be sent.
     * @param props.onDraftChange - edits the request text.
     * @returns the detail view.
     */
    function TemplateDetail({ item, t, onBack, onUse, busy, draft, onDraftChange }) {
      const pages = item.pages
      const [index, setIndex] = useState(0)
      const [opts, setOpts] = useState([])
      const page = pages.length === 0 ? undefined : pages[Math.min(index, pages.length - 1)]

      useEffect(() => {
        setIndex(0)
        setOpts([])
      }, [item.id])

      const toggleOpt = id => {
        const next = opts.includes(id) ? opts.filter(x => x !== id) : [...opts, id]
        setOpts(next)
        onDraftChange(buildPrompt({ kind: 'template', id: item.id, name: item.name, opts: next }))
      }

      useEffect(() => {
        if (pages.length === 0) return undefined
        function onKey(event) {
          if (event.key === 'ArrowLeft') setIndex(current => Math.max(0, current - 1))
          if (event.key === 'ArrowRight') setIndex(current => Math.min(pages.length - 1, current + 1))
        }
        window.addEventListener('keydown', onKey)
        return () => { window.removeEventListener('keydown', onKey) }
      }, [pages.length])

      return h('div', { className: 'mp-detail' },
        h('div', { className: 'mp-stageWrap' },
          h('button', { type: 'button', className: 'mp-back', onClick: onBack },
            h(IconBack, { size: 14 }), t('back')),
          h('div', { className: 'mp-stage' },
            page === undefined
              ? h('div', { className: 'mp-cardFallback' }, item.name)
              : h('img', {
                src: assetUrl(page.src),
                alt: `${item.name} — ${t('preview')} ${page.no}`,
                draggable: false,
              })),
          h('div', { className: 'mp-stageBar' },
            h('button', {
              type: 'button',
              className: 'mp-ghost',
              title: t('previous'),
              'aria-label': t('previous'),
              disabled: index <= 0,
              onClick: () => { setIndex(current => Math.max(0, current - 1)) },
            }, h(IconPrev, { size: 14 })),
            h('button', {
              type: 'button',
              className: 'mp-ghost',
              title: t('next'),
              'aria-label': t('next'),
              disabled: index >= pages.length - 1,
              onClick: () => { setIndex(current => Math.min(pages.length - 1, current + 1)) },
            }, h(IconNext, { size: 14 })),
            h('span', { className: 'mp-stageCount' },
              pages.length === 0 ? '' : `${index + 1} ${t('of')} ${pages.length}`)),
          pages.length === 0
            ? null
            : h('div', { className: 'mp-strip' }, pages.map((entry, at) =>
              h('button', {
                key: entry.src,
                type: 'button',
                className: at === index ? 'mp-stripItem isActive' : 'mp-stripItem',
                title: `${t('preview')} ${entry.no}`,
                'aria-label': `${t('preview')} ${entry.no}`,
                onClick: () => { setIndex(at) },
              },
              h('img', {
                src: assetUrl(entry.thumb || entry.src),
                alt: '',
                loading: 'lazy',
                draggable: false,
              }))))),
        h('aside', { className: 'mp-side' },
          h('h2', { className: 'mp-sideTitle' }, item.name),
          item.description === '' ? null : h('p', { className: 'mp-sideDesc' }, item.description),
          h('div', { className: 'mp-tags' },
            h('span', { className: 'mp-tag' }, item.category),
            ...item.tags.map(tag => h('span', { key: tag, className: 'mp-tag' }, tag))),
          h('dl', { className: 'mp-meta' },
            h('dt', null, t('slides')), h('dd', null, String(item.slideCount)),
            h('dt', null, t('ratio')), h('dd', null, item.aspectRatio),
            h('dt', null, t('category')), h('dd', null, item.category),
            item.editable ? h('dt', null, t('editable')) : null,
            item.editable ? h('dd', null, '✓') : null),
          h(EnhanceBar, { selected: opts, onToggle: toggleOpt }),
          h('label', { className: 'mp-field' },
            h('span', { className: 'mp-label' }, t('requestLabel')),
            h('textarea', {
              className: 'mp-textarea mp-draft',
              value: draft,
              spellCheck: false,
              onChange: event => { onDraftChange(event.target.value) },
            })),
          h('button', {
            type: 'button',
            className: 'mp-primary',
            disabled: busy,
            onClick: onUse,
          }, busy ? t('starting') : t('use'))))
    }

    /**
     * The reference / custom composer: one textarea and the action that sends it.
     * @param props.kind - `reference` or `custom`.
     * @param props.t - translator.
     * @param props.onCancel - collapses the form.
     * @param props.onStart - sends the composed note.
     * @param props.busy - whether a send is in flight.
     * @returns the form.
     */
    function DirectionForm({ kind, t, onCancel, onStart, busy }) {
      const [note, setNote] = useState('')
      const [opts, setOpts] = useState([])
      const isReference = kind === MODE_REFERENCE
      useEffect(() => { setOpts([]) }, [kind])
      const toggleOpt = id => {
        setOpts(curr => (curr.includes(id) ? curr.filter(x => x !== id) : [...curr, id]))
      }
      return h('div', { className: 'mp-form' },
        h('p', { className: 'mp-formNote' }, t(isReference ? 'referenceNote' : 'customNote')),
        h('textarea', {
          className: 'mp-textarea',
          value: note,
          autoFocus: true,
          placeholder: t(isReference ? 'referencePlaceholder' : 'customPlaceholder'),
          onChange: event => { setNote(event.target.value) },
          onKeyDown: event => {
            if (event.key === 'Enter' && (event.metaKey || event.ctrlKey) && note.trim() !== '') {
              onStart(note, opts)
            }
          },
        }),
        h(EnhanceBar, { selected: opts, onToggle: toggleOpt }),
        h('div', { className: 'mp-formRow' },
          h('button', {
            type: 'button',
            className: 'mp-primary',
            disabled: busy || note.trim() === '',
            onClick: () => { onStart(note, opts) },
          }, busy ? t('starting') : t('start')),
          h('button', { type: 'button', className: 'mp-ghost', onClick: onCancel }, t('close'))))
    }

    /**
     * Step 1 of the skill: pick the visual entry.
     *
     * The panel keeps one piece of navigation state — the open template detail and
     * the active reference/custom form — and one durable value, the catalog, which
     * it loads once per mount.
     *
     * @param props.t - translator bound to this plugin's namespace.
     * @param props.pluginCtx - the plugin context, for `layout` and `uiWorkspace`.
     * @returns the panel.
     */
    function StudioPage({ t, pluginCtx }) {
      const [catalog, setCatalog] = useState(null)
      const [error, setError] = useState(null)
      const [category, setCategory] = useState('')
      const [open, setOpen] = useState(null)
      const [mode, setMode] = useState(null)
      const [busy, setBusy] = useState(false)
      const [unsent, setUnsent] = useState(null)
      const [copied, setCopied] = useState(false)
      /** 详情页里可编辑的请求文本；发送的就是它。 */
      const [draft, setDraft] = useState('')

      const load = useCallback(() => {
        setError(null)
        setCatalog(null)
        request(CATALOG_PATH).then(setCatalog).catch(failure => {
          setError(failure instanceof Error ? failure.message : String(failure))
        })
      }, [])

      useEffect(() => { load() }, [load])

      /** The tabs: `全部` first, then the catalog's own category order. */
      const tabs = useMemo(() => {
        const list = catalog === null ? [] : catalog.categories
        return [{ id: '', label: t('all') }, ...list.map(name => ({ id: name, label: name }))]
      }, [catalog, t])

      const visible = useMemo(() => {
        if (catalog === null) return []
        if (category === '') return catalog.templates
        return catalog.templates.filter(item => item.category === category)
      }, [catalog, category])

      /**
       * Open a new conversation and make the request in it.
       *
       * The panel cannot read the Client's current Workspace, so the Host names the
       * most recently active one; `connectWorkspace` then answers with the Session a
       * new conversation in that Workspace resolves to, and the prompt is submitted
       * there so the template is actually invoked rather than merely staged.
       *
       * Every failure is visible: the panel returns to the grid, states the failing
       * step, and keeps the request copyable. When the session services are absent
       * it still attempts the documented draft path, so the request reaches a chat
       * even if this build will not submit it.
       *
       * @param choice - the confirmed entry, plus its note for the text entries.
       */
      const send = useCallback(async choice => {
        setBusy(true)
        setUnsent(null)
        let prompt = ''
        let reference
        let step = 'start'
        let uiWorkspace
        let layout

        /** Show the request with the reason it did not leave the panel. */
        const fail = (reason, draft) => {
          // 停在原处：提示卡片是页面级的，弹回网格只会丢掉当前翻到的位置。
          setUnsent({ prompt, reason, draft: draft === true, choice })
        }

        try {
          step = 'prompt'
          prompt = buildPrompt(choice)
          uiWorkspace = borrowService(pluginCtx, 'uiWorkspace')
          const sessions = borrowService(pluginCtx, 'sessions')
          layout = borrowService(pluginCtx, 'layout')

          step = 'workspace'
          const workspace = await request(WORKSPACE_PATH)
          if (workspace === null || typeof workspace?.id !== 'string') {
            fail(t('failNoWorkspace'))
            return
          }

          if (uiWorkspace === undefined || sessions === undefined) {
            // No session services reachable here: the documented New Session draft
            // path is the only way to carry the request, so use it and say so.
            if (uiWorkspace === undefined) {
              fail(t('failNoServices'))
              return
            }
            step = 'draft'
            uiWorkspace.startSession(undefined, { prompt, whenDraftExists: 'replace' })
            layout?.selectPanel?.('conversation')
            setOpen(null)
            return
          }

          step = 'connect'
          const sessionId = await uiWorkspace.connectWorkspace(workspace.id)

          step = 'open'
          reference = sessions.retain(sessionId, { source: 'controllerOperation' })
          const binding = await withTimeout(reference.ready, 20000)

          step = 'prompt'
          const result = await binding.session.prompt([{ type: 'text', text: prompt }], 'queue')
          if (result?.ok === false) {
            fail(`${t('failRejected')} (${result.error?.message ?? result.error?.code ?? 'prompt'})`)
            return
          }

          // Only after the request is accepted: show that conversation, so a failed
          // send never strands the user in an empty chat.
          uiWorkspace.openSession(sessionId)
          layout?.selectPanel?.('conversation')
          setOpen(null)
          setMode(null)
        } catch (error) {
          const detail = error instanceof Error ? error.message : String(error)
          // Last resort: New Session resolves the current Workspace itself, so a
          // Workspace id this panel could not use still ends in a usable draft.
          if (uiWorkspace !== undefined) {
            try {
              uiWorkspace.startSession(undefined, { prompt, whenDraftExists: 'replace' })
              layout?.selectPanel?.('conversation')
              setOpen(null)
              setUnsent({ prompt, reason: `${t('failStep')} ${step}: ${detail}`, draft: true })
              return
            } catch {
              // Fall through to the copyable card.
            }
          }
          fail(`${t('failStep')} ${step}: ${detail}`)
        } finally {
          reference?.release?.()
          setBusy(false)
        }
      }, [pluginCtx, t])

      useEffect(() => { setCopied(false) }, [unsent])

      /** 打开模板时把要发出去的请求预填进可编辑框。 */
      useEffect(() => {
        if (open === null) return
        setDraft(buildPrompt({ kind: 'template', id: open.id, name: open.name }))
      }, [open])

      if (error !== null && catalog === null) {
        return h('div', { className: 'mp-page' },
          h('style', null, CSS),
          h('div', { className: 'mp-center' },
            h('p', { className: 'mp-error' }, t('loadFailed')),
            h('p', { className: 'mp-hint' }, error),
            h('button', { type: 'button', className: 'mp-ghost', onClick: load }, t('retry'))))
      }

      if (catalog === null) {
        return h('div', { className: 'mp-page' },
          h('style', null, CSS),
          h('div', { className: 'mp-center' },
            h('div', { className: 'mp-spinner', 'aria-hidden': true }),
            h('p', { className: 'mp-hint' }, t('loading'))))
      }

      const head = h('div', { className: 'mp-head' },
        h('div', { className: 'mp-headText' },
          h('span', { className: 'mp-step' }, t('step')),
          h('h1', { className: 'mp-title' }, t('title')),
          h('p', { className: 'mp-subtitle' }, t('subtitle'))),
        h('button', {
          type: 'button',
          className: 'mp-iconBtn',
          title: t('close'),
          'aria-label': t('close'),
          onClick: () => { borrowService(pluginCtx, 'layout')?.selectPanel?.('conversation') },
        }, h(IconClose, { size: 16 })))

      const notice = unsent === null ? null : h('div', { className: 'mp-form mp-noticeCard' },
        h('p', { className: 'mp-formNote' }, unsent.draft ? t('draftNote') : t('noWorkspace')),
        h('p', { className: 'mp-error' }, unsent.reason),
        h('p', { className: 'mp-hint' }, t('promptLabel')),
        h('pre', { className: 'mp-prompt' }, unsent.prompt),
        h('div', { className: 'mp-formRow' },
          h('button', {
            type: 'button',
            className: 'mp-ghost',
            onClick: () => {
              navigator.clipboard?.writeText(unsent.prompt)
                .then(() => { setCopied(true) })
                .catch(() => {})
            },
          }, copied ? t('copied') : t('copy')),
          h('button', {
            type: 'button',
            className: 'mp-ghost',
            onClick: () => { setUnsent(null) },
          }, t('dismiss')),
          unsent.choice === undefined ? null : h('button', {
            type: 'button',
            className: 'mp-primary',
            disabled: busy,
            onClick: () => { send(unsent.choice) },
          }, busy ? t('starting') : t('retry'))))

      const body = open !== null
        ? h(TemplateDetail, {
          item: open,
          t,
          onBack: () => { setOpen(null) },
          onUse: () => { send({ kind: 'template', id: open.id, name: open.name, prompt: draft }) },
          busy,
          draft,
          onDraftChange: setDraft,
        })
        : h(React.Fragment, null,
          h('div', { className: 'mp-entries' },
            h('button', {
              type: 'button',
              className: mode === MODE_REFERENCE ? 'mp-entry isActive' : 'mp-entry',
              onClick: () => { setMode(mode === MODE_REFERENCE ? null : MODE_REFERENCE) },
            },
            h('span', { className: 'mp-entryIcon' }, h(IconLayers, { size: 16 })),
            h('span', { className: 'mp-entryBody' },
              h('span', { className: 'mp-entryTitle' }, t('referenceTitle')),
              h('span', { className: 'mp-entryNote' }, t('referenceNote')))),
            h('button', {
              type: 'button',
              className: mode === MODE_CUSTOM ? 'mp-entry isActive' : 'mp-entry',
              onClick: () => { setMode(mode === MODE_CUSTOM ? null : MODE_CUSTOM) },
            },
            h('span', { className: 'mp-entryIcon' }, h(IconCompass, { size: 16 })),
            h('span', { className: 'mp-entryBody' },
              h('span', { className: 'mp-entryTitle' }, t('customTitle')),
              h('span', { className: 'mp-entryNote' }, t('customNote'))))),
          mode === null ? null : h(DirectionForm, {
            kind: mode,
            t,
            busy,
            onCancel: () => { setMode(null) },
            onStart: (note, opts) => { send({ kind: mode, note, opts }) },
          }),
          h('div', { className: 'mp-tabs' },
            tabs.map(tab => h('button', {
              key: tab.id === '' ? '__all' : tab.id,
              type: 'button',
              className: category === tab.id ? 'mp-tab isActive' : 'mp-tab',
              'aria-pressed': category === tab.id,
              onClick: () => { setCategory(tab.id) },
            }, tab.label)),
            h('span', { className: 'mp-count' },
              `${catalog.templates.length} ${t('templates')}`)),
          visible.length === 0
            ? h('p', { className: 'mp-empty' }, t('emptyCategory'))
            : h('div', { className: 'mp-grid' }, visible.map(item =>
              h(TemplateCard, { key: item.id, item, t, onOpen: setOpen }))))

      return h('div', { className: 'mp-page' },
        h('style', null, CSS),
        h('div', { className: 'mp-scroll' },
          h('div', { className: 'mp-content' }, head, notice, body)))
    }

    return {
      inject: ['slots', 'locale'],
      apply(ctx) {
        ctx.effect(() => ctx.locale.register(NS, { en, zh }), 'meiyao-ppt: dictionaries')
        const t = ctx.locale.bind(NS)

        /**
         * The slot renders a component with no arguments of ours, so the plugin
         * context — the handle to `layout` and `uiWorkspace` — is handed down as a
         * prop through this one closure.
         * @returns the panel.
         */
        function Page() {
          return h(StudioPage, { t, pluginCtx: ctx })
        }

        ctx.slots.inject('main', () => ctx.slots.register({
          name: 'main',
          key: PANEL_ID,
          locale: NS,
        }, Page))

        ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({
          name: 'sidebar.panellist',
          id: PANEL_ID,
          order: 21,
          locale: NS,
          label: () => t('panel'),
        }, PanelIcon))
      },
    }
  },
})
