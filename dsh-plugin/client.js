/**
 * Client half of the meiyao-ppt bundle: clean workbench UI aligned with the
 * Antigravity Meiyao PPT Studio — Free Design start bar (with collapsible
 * Advanced Options), searchable Template Library, and Template Detail preview.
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

    const en = {
      'panel': 'Meiyao PPT Studio',
      'brand': 'Meiyao PPT Studio',
      'freeDesign': 'Free Design',
      'freeDesignTitle': 'Start free design in a new chat',
      'copyFree': 'Copy free design prompt',
      'laneLabel': 'Production mode',
      'laneStable': 'Stable production',
      'laneCreative': 'Creative design',
      'laneRecommended': 'Recommended',
      'laneStableDesc': 'Verified components and programmatic layout for fast, predictable delivery (hero pages supported).',
      'laneCreativeDesc': 'Model-authored composition and free-form HTML for high visual freedom.',
      'laneStableTitle': 'Prefer high-fidelity cloning/fill and verified components for fast delivery',
      'laneCreativeTitle': 'Keep the template visual language while allowing model-authored composition and free-form HTML beyond fixed slots',
      'optEditorial': '+ Claude editorial',
      'optVideoBg': '+ Video cover',
      'optModel3d': '+ 3D model',
      'optJump': '+ Interactive agenda',
      'optMorph': '+ Morph transition',
      'advanced': 'Advanced',
      'noteLabel': 'Design requirements (optional)',
      'notePlaceholder': 'e.g. Follow my uploaded brand deck, blue & white palette',
      'library': 'Templates',
      'searchPlaceholder': 'Search name, ID or style',
      'all': 'All',
      'close': 'Back to chat',
      'loading': 'Loading the template library…',
      'loadFailed': 'The template library could not be loaded.',
      'retry': 'Retry',
      'sets': 'sets',
      'slides': 'slides',
      'use': 'Use this template',
      'copyPrompt': 'Copy prompt',
      'back': 'All templates',
      'previous': 'Previous page',
      'next': 'Next page',
      'preview': 'Page preview',
      'starting': 'Opening the chat…',
      'noWorkspace': 'The request could not be sent. Copy it below and send it in a chat.',
      'draftNote': 'The request was placed in a new chat as a draft. Read it there and press send to start.',
      'failNoWorkspace': 'No Workspace is available to open a conversation in.',
      'failNoServices': 'This build does not expose the session services the panel needs to open a conversation.',
      'failRejected': 'The conversation refused the request',
      'failStep': 'The step failed at',
      'copy': 'Copy',
      'copied': 'Copied.',
      'dismiss': 'Dismiss',
      'promptLabel': 'Request to send',
      'emptySearch': 'No matching templates',
      'clearFilter': 'Clear filters',
      'cover': 'Template cover',
      'of': '/',
    }

    const zh = {
      'panel': '没药PPT制作',
      'brand': '没药 PPT 工作台',
      'freeDesign': '自由设计',
      'freeDesignTitle': '在新对话中自由设计',
      'copyFree': '复制自由设计指令',
      'laneLabel': '制作模式',
      'laneStable': '稳定生产',
      'laneCreative': '创意设计',
      'laneRecommended': '推荐',
      'laneStableDesc': '已验证组件 + 程序排版，快稳可控（关键页支持 hero）',
      'laneCreativeDesc': '模型自主构图 + 自由 HTML，高自由度视觉创作',
      'laneStableTitle': '优先高保真克隆/回填与已验证组件，稳快交付',
      'laneCreativeTitle': '保留模板视觉语言，允许突破固定槽位进行模型自主构图与自由 HTML 创作',
      'optEditorial': '+ Claude 编辑风',
      'optVideoBg': '+ 视频封面',
      'optModel3d': '+ 3D 模型',
      'optJump': '+ 交互目录',
      'optMorph': '+ 平滑切换 Morph',
      'advanced': '高级选项',
      'noteLabel': '设计要求（选填）',
      'notePlaceholder': '例如：参考我上传的品牌画册，用蓝白配色',
      'library': '模板库',
      'searchPlaceholder': '搜索名称、编号或风格',
      'all': '全部',
      'close': '回到对话',
      'loading': '正在读取模板库…',
      'loadFailed': '模板库读取失败。',
      'retry': '重试',
      'sets': '套',
      'slides': '页',
      'use': '使用此模板',
      'copyPrompt': '复制指令',
      'back': '全部模板',
      'previous': '上一页',
      'next': '下一页',
      'preview': '页面预览',
      'starting': '正在打开对话…',
      'noWorkspace': '请求没有发出去。复制下面的文字，在对话里发一次。',
      'draftNote': '请求已经放进新对话的草稿框，到对话里确认后按发送即可开始。',
      'failNoWorkspace': '没有可用的工作区，无法打开新对话。',
      'failNoServices': '当前这个版本没有暴露面板所需的会话服务，无法打开新对话。',
      'failRejected': '对话拒绝了这次请求',
      'failStep': '失败在步骤',
      'copy': '复制',
      'copied': '指令已复制。',
      'dismiss': '知道了',
      'promptLabel': '已生成的指令',
      'emptySearch': '没有匹配的模板',
      'clearFilter': '清除筛选',
      'cover': '模板封面',
      'of': '/',
    }

    const ENHANCE_OPTS = [
      { id: 'editorial', labelKey: 'optEditorial', text: '整体采用 Claude 编辑风（meiyao-theme.css 浅色暖纸或深色暖炭，无框细线排布 + 单点强调色）。' },
      { id: 'video_bg', labelKey: 'optVideoBg', text: '封面/主视觉页嵌入循环无声 MP4 视频背景（kind:"video_bg"），上层文字保持 100% 原生可编辑；请先向我确认本地视频路径或按 references/interactive-media.md 选配免费视频素材。' },
      { id: 'model_3d', labelKey: 'optModel3d', text: '关键展示页嵌入原生 .glb 3D 模型（kind:"model_3d"）并配静态 poster 降级图；请先向我确认本地 .glb 文件路径或按 references/interactive-media.md 推荐 CC0 开源模型。' },
      { id: 'jump', labelKey: 'optJump', text: '为目录页章节与关键返回按钮添加原生幻灯片内跳转（data-jump），支持放映时一键点击直达对应章节或返回目录。' },
      { id: 'morph', labelKey: 'optMorph', text: '整套转场采用 PowerPoint 原生平滑切换（--animate morph），相邻页面核心元素平滑过渡。' },
    ]

    const CSS = `
.mp-page { position:relative; display:flex; flex-direction:column; width:100%; height:100%;
  min-width:0; min-height:0; overflow:hidden; color:var(--dsw-alias-label-primary);
  background:var(--dsw-alias-bg-base); font-size:14px; line-height:1.5; -webkit-font-smoothing:antialiased; }
.mp-scroll { flex:1; min-height:0; overflow:auto; scrollbar-gutter:stable; }
.mp-content { max-width:1180px; margin:0 auto; padding:26px clamp(20px,3.2vw,36px) 56px; }

.mp-topRow { display:flex; align-items:center; justify-content:space-between; gap:12px; margin-bottom:18px; }
.mp-brand { display:flex; align-items:center; gap:8px; font-size:17px; font-weight:700; letter-spacing:-.01em; }
.mp-brand svg { color:var(--dsw-alias-brand-primary); flex:none; }

.mp-iconBtn { display:flex; flex:none; align-items:center; justify-content:center; width:30px; height:30px;
  margin:0; padding:0; border:1px solid transparent; border-radius:8px; background:transparent;
  color:var(--dsw-alias-label-secondary); cursor:pointer; transition:background .12s ease, color .12s ease; }
.mp-iconBtn:hover { background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-primary); }
.mp-iconBtn:focus-visible { outline:none; border-color:var(--dsw-alias-brand-primary); }

/* Free design start bar */
.mp-startBlock { margin-bottom:24px; }
.mp-start { display:flex; align-items:center; gap:6px; background:var(--dsw-alias-bg-layer-1);
  border:1px solid var(--dsw-alias-border-l1); border-radius:9px; padding:5px 10px 5px 4px; }
.mp-freeBtn { flex:1; min-width:0; display:flex; align-items:center; gap:9px; text-align:left;
  background:transparent; border:none; border-radius:6px; padding:10px 12px;
  color:var(--dsw-alias-label-primary); font:inherit; font-size:15px; font-weight:650; cursor:pointer;
  transition:background .12s ease, color .12s ease; }
.mp-freeBtn:hover { background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-brand-primary); }
.mp-freeBtn:disabled { opacity:.55; cursor:wait; }
.mp-freeBtn .mp-freeLead { color:var(--dsw-alias-brand-primary); flex:none; }
.mp-freeBtn .mp-freeArrow { color:var(--dsw-alias-label-secondary); flex:none; }

/* Production mode */
.mp-laneBar { display:grid; grid-template-columns:1fr 1fr; gap:10px; margin-bottom:12px; }
.mp-laneCard { display:flex; align-items:flex-start; gap:10px; text-align:left; padding:11px 14px;
  border-radius:9px; background:var(--dsw-alias-bg-layer-1); border:1.5px solid var(--dsw-alias-border-l1);
  color:var(--dsw-alias-label-primary); font:inherit; cursor:pointer;
  transition:border-color .15s ease, background .15s ease; }
.mp-laneCard:hover { border-color:var(--dsw-alias-brand-primary); }
.mp-laneCard.isActive { border-color:var(--dsw-alias-brand-primary);
  background:color-mix(in srgb, var(--dsw-alias-brand-primary) 9%, var(--dsw-alias-bg-base)); }
.mp-laneCard:disabled { opacity:.55; cursor:wait; }
.mp-laneIcon { display:flex; flex:none; align-items:center; justify-content:center; width:30px; height:30px;
  border-radius:7px; background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-secondary); }
.mp-laneCard.isActive .mp-laneIcon { background:var(--dsw-alias-brand-primary); color:#fff; }
.mp-laneBody { display:flex; flex-direction:column; min-width:0; flex:1; }
.mp-laneHead { display:flex; align-items:center; gap:6px; font-size:14px; font-weight:700; line-height:1.3; }
.mp-laneBadge { padding:1px 6px; border-radius:99px; font-size:11px; font-weight:600;
  background:color-mix(in srgb, var(--dsw-alias-brand-primary) 16%, var(--dsw-alias-bg-base));
  color:var(--dsw-alias-brand-primary); }
.mp-laneDesc { margin-top:3px; font-size:12px; line-height:1.4; color:var(--dsw-alias-label-secondary); }

.mp-laneRow { display:flex; align-items:center; justify-content:space-between; gap:8px; flex-wrap:wrap;
  padding:8px 10px; border-radius:8px; background:var(--dsw-alias-bg-base);
  border:1px solid var(--dsw-alias-border-l1); }
.mp-laneRow .mp-fieldLabel { margin:0; }
.mp-laneSwitch { display:inline-flex; align-items:center; gap:3px; padding:3px; border-radius:8px;
  background:var(--dsw-alias-bg-layer-2); border:1px solid var(--dsw-alias-border-l1); }
.mp-laneBtn { padding:5px 12px; border:none; border-radius:6px; background:transparent;
  color:var(--dsw-alias-label-secondary); font:inherit; font-size:12px; font-weight:600;
  white-space:nowrap; cursor:pointer; transition:background .14s ease, color .14s ease; }
.mp-laneBtn:hover { color:var(--dsw-alias-label-primary); }
.mp-laneBtn.isActive { background:var(--dsw-alias-brand-primary); color:#fff; }
.mp-laneBtn:disabled { opacity:.55; cursor:wait; }
.mp-laneCard:focus-visible, .mp-laneBtn:focus-visible {
  outline:2px solid var(--dsw-alias-brand-primary); outline-offset:2px; }

.mp-startActions { display:flex; align-items:center; gap:6px; flex:none; }
.mp-toolBtn { display:inline-flex; align-items:center; gap:6px; background:transparent; border:none;
  border-radius:6px; padding:8px 9px; color:var(--dsw-alias-label-secondary); font:inherit;
  font-size:13px; font-weight:500; white-space:nowrap; cursor:pointer;
  transition:background .12s ease, color .12s ease; }
.mp-toolBtn:hover, .mp-toolBtn.isOpen { background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-brand-primary); }
.mp-toolBtn .mp-chev { transition:transform .16s ease; }
.mp-toolBtn.isOpen .mp-chev { transform:rotate(180deg); }

.mp-extras { padding:12px 2px 2px; display:flex; flex-direction:column; gap:10px; }
.mp-optRow { display:flex; flex-wrap:wrap; gap:6px; }
.mp-optChip { padding:4px 10px; border-radius:99px; font:inherit; font-size:12px; cursor:pointer;
  background:var(--dsw-alias-bg-base); color:var(--dsw-alias-label-secondary);
  border:1px solid var(--dsw-alias-border-l1); transition:all .14s ease; }
.mp-optChip:hover { border-color:var(--dsw-alias-brand-primary); color:var(--dsw-alias-label-primary); }
.mp-optChip.isActive { color:var(--dsw-alias-brand-primary); border-color:var(--dsw-alias-brand-primary);
  background:color-mix(in srgb, var(--dsw-alias-brand-primary) 13%, var(--dsw-alias-bg-base)); font-weight:600; }

.mp-fieldLabel { display:block; font-size:13px; font-weight:600; color:var(--dsw-alias-label-primary); margin-bottom:6px; }
.mp-textarea { box-sizing:border-box; width:100%; min-height:86px; padding:10px 12px;
  border:1px solid var(--dsw-alias-border-l1); border-radius:8px; background:var(--dsw-alias-bg-base);
  color:inherit; font:inherit; font-size:13px; line-height:1.55; resize:vertical; }
.mp-textarea::placeholder { color:var(--dsw-alias-label-secondary); opacity:.72; }
.mp-textarea:focus-visible { outline:none; border-color:var(--dsw-alias-brand-primary);
  box-shadow:0 0 0 3px color-mix(in srgb, var(--dsw-alias-brand-primary) 18%, transparent); }

.mp-status { margin-top:6px; font-size:12px; color:var(--dsw-alias-label-secondary); }

/* Library section header + search */
.mp-secHead { display:flex; align-items:center; gap:10px; margin-bottom:12px; flex-wrap:wrap; }
.mp-secTitle { font-size:18px; font-weight:700; margin:0; }
.mp-count { font-size:13px; color:var(--dsw-alias-label-secondary); font-variant-numeric:tabular-nums; }
.mp-search { margin-left:auto; display:flex; align-items:center; gap:7px;
  border:1px solid var(--dsw-alias-border-l1); background:var(--dsw-alias-bg-base);
  padding:6px 11px; border-radius:8px; color:var(--dsw-alias-label-secondary); }
.mp-search:focus-within { border-color:var(--dsw-alias-brand-primary); }
.mp-search input { background:transparent; border:none; outline:none; width:188px;
  font:inherit; font-size:13px; color:var(--dsw-alias-label-primary); }
.mp-search input::placeholder { color:var(--dsw-alias-label-secondary); opacity:.75; }

.mp-tabsBar { display:flex; align-items:center; flex-wrap:wrap; gap:6px;
  border-bottom:1px solid var(--dsw-alias-border-l1); padding-bottom:12px; margin-bottom:18px; }
.mp-tab { height:32px; margin:0; padding:0 12px; border:1px solid transparent; border-radius:6px;
  background:transparent; color:var(--dsw-alias-label-secondary); font:inherit; font-size:13px;
  font-weight:500; cursor:pointer; transition:background .12s ease, color .12s ease; }
.mp-tab:hover { background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-primary); }
.mp-tab.isActive { background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-primary); font-weight:700; }

/* Template grid */
.mp-grid { display:grid; grid-template-columns:repeat(auto-fill, minmax(220px, 1fr)); gap:14px; }
.mp-card { position:relative; display:block; width:100%; margin:0; padding:0; overflow:hidden;
  aspect-ratio:16/9; border:1px solid var(--dsw-alias-border-l1); border-radius:8px;
  background:var(--dsw-alias-bg-layer-1); cursor:pointer;
  transition:border-color .14s ease, transform .14s ease; }
.mp-card:hover { border-color:var(--dsw-alias-brand-primary); transform:translateY(-2px); }
.mp-card:focus-visible { outline:2px solid var(--dsw-alias-brand-primary); outline-offset:2px; }
.mp-card img { display:block; width:100%; height:100%; object-fit:cover; }
.mp-cardFallback { display:flex; align-items:center; justify-content:center; width:100%; height:100%;
  padding:12px; font-size:12px; color:var(--dsw-alias-label-secondary); text-align:center;
  background:var(--dsw-alias-bg-layer-2); }
.mp-cardLabel { position:absolute; left:0; right:0; bottom:0; padding:20px 10px 8px;
  background:linear-gradient(transparent, rgba(0,0,0,.78)); color:#fff; font-size:13px;
  font-weight:600; text-align:center; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }

.mp-empty { padding:44px 0; text-align:center; font-size:14px; color:var(--dsw-alias-label-secondary); }
.mp-emptyBtn { margin-left:12px; background:transparent; border:none; color:var(--dsw-alias-brand-primary);
  font:inherit; font-size:13px; font-weight:600; cursor:pointer; }
.mp-emptyBtn:hover { text-decoration:underline; }

/* Detail view */
.mp-detail { display:grid; grid-template-columns:minmax(0,1.55fr) minmax(0,1fr); gap:22px; align-items:start; }
@media (max-width:860px) { .mp-detail { grid-template-columns:minmax(0,1fr); } }
.mp-stageWrap { min-width:0; }
.mp-back { display:inline-flex; align-items:center; gap:6px; height:30px; margin:0 0 12px;
  padding:0 11px 0 8px; border:1px solid var(--dsw-alias-border-l1); border-radius:7px;
  background:transparent; color:var(--dsw-alias-label-secondary); font:inherit; font-size:12px; cursor:pointer; }
.mp-back:hover { color:var(--dsw-alias-label-primary); background:var(--dsw-alias-bg-layer-2); }
.mp-stage { position:relative; overflow:hidden; aspect-ratio:16/9; border-radius:10px;
  border:1px solid var(--dsw-alias-border-l1); background:var(--dsw-alias-bg-layer-2); }
.mp-stage img { display:block; width:100%; height:100%; object-fit:contain; }
.mp-stageBar { display:flex; align-items:center; gap:8px; margin-top:10px; }
.mp-stageCount { margin:0 auto 0 0; font-size:12px; color:var(--dsw-alias-label-secondary); font-variant-numeric:tabular-nums; }
.mp-strip { display:flex; gap:8px; margin-top:12px; overflow-x:auto; padding-bottom:6px; }
.mp-stripItem { position:relative; flex:none; width:104px; aspect-ratio:16/9; overflow:hidden;
  padding:0; border:1px solid var(--dsw-alias-border-l1); border-radius:6px;
  background:var(--dsw-alias-bg-layer-2); cursor:pointer; }
.mp-stripItem img { display:block; width:100%; height:100%; object-fit:cover; }
.mp-stripItem.isActive { border-color:var(--dsw-alias-brand-primary);
  box-shadow:0 0 0 2px color-mix(in srgb, var(--dsw-alias-brand-primary) 26%, transparent); }

.mp-side { display:flex; flex-direction:column; gap:12px; min-width:0; padding:18px;
  border:1px solid var(--dsw-alias-border-l1); border-radius:10px; background:var(--dsw-alias-bg-layer-1); }
.mp-sideTitle { margin:0; font-size:16px; line-height:24px; font-weight:700; overflow-wrap:anywhere; }
.mp-sideDesc { margin:0; font-size:12px; line-height:1.55; color:var(--dsw-alias-label-secondary); }
.mp-tags { display:flex; flex-wrap:wrap; gap:6px; }
.mp-tag { display:inline-flex; align-items:center; padding:3px 9px; border-radius:99px;
  font-size:12px; background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-secondary);
  border:1px solid var(--dsw-alias-border-l1); }

.mp-details { border-top:1px solid var(--dsw-alias-border-l1); border-bottom:1px solid var(--dsw-alias-border-l1); padding:4px 0; }
.mp-summaryBtn { width:100%; display:flex; align-items:center; justify-content:space-between;
  background:transparent; border:none; padding:7px 2px; color:var(--dsw-alias-label-secondary);
  font:inherit; font-size:13px; font-weight:500; cursor:pointer; }
.mp-summaryBtn:hover { color:var(--dsw-alias-brand-primary); }
.mp-summaryBtn .mp-chev { transition:transform .16s ease; }
.mp-summaryBtn.isOpen .mp-chev { transform:rotate(180deg); }

.mp-btnPrimary { display:flex; align-items:center; justify-content:center; gap:7px; width:100%;
  padding:10px 18px; border:none; border-radius:8px; background:var(--dsw-alias-brand-primary);
  color:#fff; font:inherit; font-size:14px; font-weight:600; cursor:pointer; transition:opacity .12s ease; }
.mp-btnPrimary:hover { opacity:.92; }
.mp-btnPrimary:disabled { opacity:.55; cursor:wait; }
.mp-btnSecondary { display:flex; align-items:center; justify-content:center; gap:7px; width:100%;
  padding:9px 16px; border:1px solid var(--dsw-alias-border-l1); border-radius:8px;
  background:var(--dsw-alias-bg-layer-2); color:var(--dsw-alias-label-primary); font:inherit;
  font-size:13px; font-weight:600; cursor:pointer; transition:border-color .12s ease; }
.mp-btnSecondary:hover { border-color:var(--dsw-alias-brand-primary); }

.mp-ghost { height:32px; margin:0; padding:0 12px; border:1px solid var(--dsw-alias-border-l1);
  border-radius:7px; background:transparent; color:inherit; font:inherit; font-size:13px; cursor:pointer; }
.mp-ghost:hover { background:var(--dsw-alias-bg-layer-2); }
.mp-ghost:disabled { opacity:.4; cursor:default; }

/* Notice / error card */
.mp-notice { display:flex; flex-direction:column; gap:8px; margin:0 0 18px; padding:14px 16px;
  border:1px solid var(--dsw-alias-state-error-primary); border-radius:10px; background:var(--dsw-alias-bg-layer-1); }
.mp-noticeRow { display:flex; align-items:center; gap:8px; flex-wrap:wrap; }
.mp-error { margin:0; font-size:12px; color:var(--dsw-alias-state-error-primary); }
.mp-hint { margin:0; font-size:12px; color:var(--dsw-alias-label-secondary); }
.mp-prompt { margin:0; padding:10px 12px; border:1px solid var(--dsw-alias-border-l1);
  border-radius:8px; background:var(--dsw-alias-bg-layer-2); font-size:12px; line-height:1.55;
  white-space:pre-wrap; word-break:break-word; }

.mp-center { display:flex; flex-direction:column; align-items:center; justify-content:center;
  gap:12px; min-height:320px; text-align:center; }
.mp-spinner { width:22px; height:22px; border-radius:50%;
  border:2px solid var(--dsw-alias-border-l2); border-top-color:var(--dsw-alias-brand-primary);
  animation:mp-spin .9s linear infinite; }
@keyframes mp-spin { to { transform:rotate(360deg); } }
@media (prefers-reduced-motion: reduce) {
  .mp-spinner { animation:none; }
  .mp-card, .mp-laneCard, .mp-laneBtn, .mp-toolBtn, .mp-freeBtn, .mp-tab,
  .mp-optChip, .mp-btnPrimary, .mp-btnSecondary, .mp-ghost { transition:none; }
  .mp-card:hover { transform:none; }
}
@media (max-width:540px) {
  .mp-laneBar { grid-template-columns:1fr; gap:8px; }
  .mp-laneSwitch { width:100%; }
  .mp-laneBtn { flex:1; text-align:center; }
  .mp-search { flex:1; min-width:120px; }
  .mp-search input { width:100%; min-width:0; }
  .mp-grid { grid-template-columns:1fr 1fr; gap:10px; }
}
`

    /* ------------------------------------------------------------- host calls */

    async function request(path) {
      const response = await fetch(path, { method: 'GET' })
      const text = await response.text()
      let payload
      try {
        payload = JSON.parse(text)
      } catch {
        throw new Error(`${path} → HTTP ${response.status}`)
      }
      if (payload.ok !== true) throw new Error(payload.error ?? `${path} → HTTP ${response.status}`)
      return payload.value
    }

    function assetUrl(path) {
      return `${ASSET_PATH}?path=${encodeURIComponent(path)}`
    }

    function borrowService(ctx, name) {
      if (ctx === undefined || ctx === null) return undefined
      try {
        if (typeof ctx.get === 'function') {
          const viaGet = ctx.get(name)
          if (viaGet !== undefined && viaGet !== null) return viaGet
        }
      } catch {
        // Fall through
      }
      const direct = ctx[name]
      return direct === undefined ? undefined : direct
    }

    function withTimeout(promise, ms) {
      return new Promise((resolve, reject) => {
        const timer = setTimeout(() => { reject(new Error('timeout')) }, ms)
        promise.then(
          value => { clearTimeout(timer); resolve(value) },
          error => { clearTimeout(timer); reject(error) },
        )
      })
    }

    async function copyToClipboard(text) {
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(text)
          return true
        }
      } catch {}
      try {
        const ta = document.createElement('textarea')
        ta.value = text
        ta.style.position = 'fixed'
        ta.style.opacity = '0'
        try {
          document.body.appendChild(ta)
          ta.select()
          return document.execCommand('copy')
        } finally {
          if (ta.parentNode !== null) ta.parentNode.removeChild(ta)
        }
      } catch {
        return false
      }
    }

    function buildPrompt(choice) {
      const lead = choice.kind === 'template'
        ? `我选定内置模板 ${choice.id}《${choice.name}》，请套用这套模板。`
        : '我选择自由设计，不套用固定模板。可按我提供的参考图或风格说明设计。'
      const creative = choice.lane === 'creative'
      const laneLine = choice.kind === 'template'
        ? (creative
          ? '制作模式：创意设计（保留模板视觉语言与阴影层级，允许按需突破固定槽位进行模型自主构图与自由 HTML 创作；如需换色直接用 recolor_template.py 一键完成）。'
          : '制作模式：稳定生产（已有 PPT 美化统一走 ds_run.py --mode beautify，优先原生 OOXML 真克隆保留模板阴影与版式；如需换色直接用 recolor_template.py 一键完成，稳快交付）。')
        : (creative
          ? '制作模式：创意设计（走 full 路线，用 reference_sheets.py search 只看 1 张 Top-12 选型墙锁定全局风格锚点与 Design Tokens，以 mode: style-anchor 记录审阅，单页结构严格按 layout-recipes.md 文字配方自主构图，不再逐页翻散图库凑 30% 配额）。'
          : '制作模式：稳定生产（默认优先从内置 36 套商用模板中按行业/色系智能匹配 1 套 + recolor_template.py 一键换色 + template_clone_fill.py 原页克隆；仅用户明确不套模板时走 ds_run.py 与已验证 gb-* 组件，严禁对架构/卡片页手写 mode: hero）。')
      const extra = (choice.note || '').trim()
      const optSet = new Set(choice.opts || [])
      const optTexts = ENHANCE_OPTS.filter(o => optSet.has(o.id)).map(o => o.text)
      return [
        `请使用 meiyao-ppt 技能。${lead}`,
        laneLine,
        extra ? `设计要求：${extra}` : '',
        ...optTexts,
        '请根据我提供的材料和说明判断任务。还没有主题或资料时，只需确认视觉选择与制作模式并等我提供，不要预设任务类型。读完内容后再确认大纲、页数和生图策略。',
      ].filter(Boolean).join('\n')
    }

    /* ------------------------------------------------------------------ icons */

    function glyph(size, className, ...children) {
      return h('svg', {
        viewBox: '0 0 24 24',
        width: size,
        height: size,
        className: className || undefined,
        fill: 'none',
        stroke: 'currentColor',
        strokeWidth: 1.8,
        strokeLinecap: 'round',
        strokeLinejoin: 'round',
        'aria-hidden': 'true',
      }, ...children)
    }

    function IconBrand() {
      return glyph(22, null,
        h('path', { d: 'M2 3h20' }),
        h('path', { d: 'M21 3v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V3' }),
        h('path', { d: 'm7 21 5-5 5 5' }))
    }

    function IconPen() {
      return glyph(19, 'mp-freeLead',
        h('path', { d: 'M15.707 21.293a1 1 0 0 1-1.414 0l-1.586-1.586a1 1 0 0 1 0-1.414l5.586-5.586a1 1 0 0 1 1.414 0l1.586 1.586a1 1 0 0 1 0 1.414z' }),
        h('path', { d: 'm18 13-1.375-6.874a1 1 0 0 0-.746-.776L3.235 2.028a1 1 0 0 0-1.207 1.207L5.35 15.879a1 1 0 0 0 .776.746L13 18' }),
        h('path', { d: 'm2.3 2.3 7.286 7.286' }),
        h('circle', { cx: 11, cy: 11, r: 2 }))
    }

    function IconStable() {
      return glyph(16, null, h('path', { d: 'M13 2 3 14h9l-1 8 10-12h-9l1-8z' }))
    }

    function IconCreative() {
      return glyph(16, null, h('path', { d: 'm12 3-1.912 5.813a2 2 0 0 1-1.275 1.275L3 12l5.813 1.912a2 2 0 0 1 1.275 1.275L12 21l1.912-5.813a2 2 0 0 1 1.275-1.275L21 12l-5.813-1.912a2 2 0 0 1-1.275-1.275L12 3Z' }))
    }

    function IconArrowUpRight({ className = '' } = {}) {
      return glyph(16, className, h('path', { d: 'M7 7h10v10' }), h('path', { d: 'M7 17 17 7' }))
    }

    function IconCopy() {
      return glyph(16, null,
        h('rect', { width: 14, height: 14, x: 8, y: 8, rx: 2, ry: 2 }),
        h('path', { d: 'M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2' }))
    }

    function IconChevron() {
      return glyph(16, 'mp-chev', h('path', { d: 'm6 9 6 6 6-6' }))
    }

    function IconSearch() {
      return glyph(16, null, h('path', { d: 'm21 21-4.34-4.34' }), h('circle', { cx: 11, cy: 11, r: 8 }))
    }

    function IconClose({ size = 16 } = {}) {
      return glyph(size, null, h('path', { d: 'M18 6 6 18' }), h('path', { d: 'm6 6 12 12' }))
    }

    function IconBack({ size = 14 } = {}) {
      return glyph(size, null, h('path', { d: 'm14.5 6-6 6 6 6' }))
    }

    function IconNext({ size = 14 } = {}) {
      return glyph(size, null, h('path', { d: 'm9.5 6 6 6-6 6' }))
    }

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

    function LaneBar({ lane, onChange, disabled, t }) {
      const cards = [
        { id: 'stable', label: t('laneStable'), desc: t('laneStableDesc'), Icon: IconStable, badge: t('laneRecommended') },
        { id: 'creative', label: t('laneCreative'), desc: t('laneCreativeDesc'), Icon: IconCreative, badge: '' },
      ]
      return h('div', { className: 'mp-laneBar', role: 'group', 'aria-label': t('laneLabel') },
        cards.map(card => h('button', {
          key: card.id,
          type: 'button',
          className: lane === card.id ? 'mp-laneCard isActive' : 'mp-laneCard',
          'aria-pressed': lane === card.id,
          disabled: disabled,
          onClick: () => { onChange(card.id) },
        },
        h('span', { className: 'mp-laneIcon' }, h(card.Icon)),
        h('span', { className: 'mp-laneBody' },
          h('span', { className: 'mp-laneHead' }, card.label,
            card.badge ? h('span', { className: 'mp-laneBadge' }, card.badge) : null),
          h('span', { className: 'mp-laneDesc' }, card.desc)))))
    }

    function LaneSwitch({ lane, onChange, disabled, t }) {
      return h('div', { className: 'mp-laneRow' },
        h('span', { className: 'mp-fieldLabel' }, t('laneLabel')),
        h('div', { className: 'mp-laneSwitch', role: 'group', 'aria-label': t('laneLabel') },
          h('button', {
            type: 'button',
            className: lane === 'stable' ? 'mp-laneBtn isActive' : 'mp-laneBtn',
            'aria-pressed': lane === 'stable',
            title: t('laneStableTitle'),
            disabled: disabled,
            onClick: () => { onChange('stable') },
          }, t('laneStable')),
          h('button', {
            type: 'button',
            className: lane === 'creative' ? 'mp-laneBtn isActive' : 'mp-laneBtn',
            'aria-pressed': lane === 'creative',
            title: t('laneCreativeTitle'),
            disabled: disabled,
            onClick: () => { onChange('creative') },
          }, t('laneCreative'))))
    }

    function AdvancedOptions({ opts, onToggle, note, onNoteChange, idPrefix, t }) {
      const noteId = `${idPrefix || 'mp'}-note`
      return h('div', { className: 'mp-extras' },
        h('div', { className: 'mp-optRow' },
          ENHANCE_OPTS.map(o => h('button', {
            key: o.id,
            type: 'button',
            className: opts.includes(o.id) ? 'mp-optChip isActive' : 'mp-optChip',
            'aria-pressed': opts.includes(o.id),
            onClick: () => { onToggle(o.id) },
          }, t(o.labelKey)))),
        h('div', null,
          h('label', { className: 'mp-fieldLabel', htmlFor: noteId }, t('noteLabel')),
          h('textarea', {
            id: noteId,
            className: 'mp-textarea',
            value: note,
            placeholder: t('notePlaceholder'),
            onChange: ev => { onNoteChange(ev.target.value) },
          })))
    }

    function TemplateCard({ item, t, onOpen }) {
      const [failed, setFailed] = useState(false)
      const cover = item.coverThumb || item.cover
      return h('button', {
        type: 'button',
        className: 'mp-card',
        title: `${item.id.toUpperCase()} · ${item.name} · ${item.slideCount} ${t('slides')}`,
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
      h('span', { className: 'mp-cardLabel' }, item.name))
    }

    function TemplateDetail({ item, lane, onLaneChange, t, onBack, onUse, busy }) {
      const pages = item.pages
      const [index, setIndex] = useState(0)
      const [moreOpen, setMoreOpen] = useState(false)
      const [opts, setOpts] = useState([])
      const [note, setNote] = useState('')
      const [statusMsg, setStatusMsg] = useState('')
      const page = pages.length === 0 ? undefined : pages[Math.min(index, pages.length - 1)]

      useEffect(() => {
        setIndex(0)
        setMoreOpen(false)
        setOpts([])
        setNote('')
        setStatusMsg('')
      }, [item.id])

      useEffect(() => {
        if (pages.length === 0) return undefined
        function onKey(event) {
          if (event.target && (event.target.tagName === 'TEXTAREA' || event.target.tagName === 'INPUT')) return
          if (event.key === 'ArrowLeft') setIndex(c => Math.max(0, c - 1))
          if (event.key === 'ArrowRight') setIndex(c => Math.min(pages.length - 1, c + 1))
        }
        window.addEventListener('keydown', onKey)
        return () => { window.removeEventListener('keydown', onKey) }
      }, [pages.length])

      const toggleOpt = id => {
        setOpts(curr => (curr.includes(id) ? curr.filter(x => x !== id) : [...curr, id]))
        setStatusMsg('')
      }
      const advCount = opts.length + (note.trim() ? 1 : 0)
      const choice = { kind: 'template', id: item.id, name: item.name, lane, opts, note }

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
              onClick: () => { setIndex(c => Math.max(0, c - 1)) },
            }, h(IconBack, { size: 14 })),
            h('button', {
              type: 'button',
              className: 'mp-ghost',
              title: t('next'),
              'aria-label': t('next'),
              disabled: index >= pages.length - 1,
              onClick: () => { setIndex(c => Math.min(pages.length - 1, c + 1)) },
            }, h(IconNext, { size: 14 })),
            h('span', { className: 'mp-stageCount' },
              pages.length === 0 ? '' : `${index + 1} ${t('of')} ${pages.length}`)),
          pages.length === 0 ? null : h('div', { className: 'mp-strip' }, pages.map((entry, at) =>
            h('button', {
              key: entry.src,
              type: 'button',
              className: at === index ? 'mp-stripItem isActive' : 'mp-stripItem',
              title: `${t('preview')} ${entry.no}`,
              onClick: () => { setIndex(at) },
            },
            h('img', {
              src: assetUrl(entry.thumb || entry.src),
              alt: '',
              loading: 'lazy',
              draggable: false,
            }))))),
        h('aside', { className: 'mp-side' },
          h('h2', { className: 'mp-sideTitle' }, `${item.id.toUpperCase()} · ${item.name}`),
          h('div', { className: 'mp-tags' },
            h('span', { className: 'mp-tag' }, item.category),
            h('span', { className: 'mp-tag' }, `${item.slideCount} ${t('slides')}`),
            h('span', { className: 'mp-tag' }, item.aspectRatio),
            ...item.tags.map(tag => h('span', { key: tag, className: 'mp-tag' }, tag))),
          item.description === '' ? null : h('p', { className: 'mp-sideDesc' }, item.description),
          h(LaneSwitch, {
            lane,
            onChange: id => { onLaneChange(id); setStatusMsg('') },
            disabled: busy,
            t,
          }),
          h('div', { className: 'mp-details' },
            h('button', {
              type: 'button',
              className: moreOpen ? 'mp-summaryBtn isOpen' : 'mp-summaryBtn',
              'aria-expanded': moreOpen,
              onClick: () => { setMoreOpen(v => !v) },
            },
            h('span', null, advCount ? `${t('advanced')} (${advCount})` : t('advanced')),
            h(IconChevron)),
            moreOpen ? h(AdvancedOptions, {
              opts,
              onToggle: toggleOpt,
              note,
              onNoteChange: v => { setNote(v); setStatusMsg('') },
              idPrefix: `template-${item.id}`,
              t,
            }) : null),
          h('button', {
            type: 'button',
            className: 'mp-btnPrimary',
            disabled: busy,
            onClick: () => { onUse(choice) },
          }, h(IconArrowUpRight), busy ? t('starting') : t('use')),
          h('button', {
            type: 'button',
            className: 'mp-btnSecondary',
            onClick: async () => {
              const ok = await copyToClipboard(buildPrompt(choice))
              setStatusMsg(ok ? t('copied') : '')
            },
          }, h(IconCopy), t('copyPrompt')),
          statusMsg ? h('div', { className: 'mp-status', role: 'status' }, statusMsg) : null))
    }

    function StudioPage({ t, pluginCtx }) {
      const [catalog, setCatalog] = useState(null)
      const [error, setError] = useState(null)
      const [category, setCategory] = useState('')
      const [query, setQuery] = useState('')
      const [open, setOpen] = useState(null)

      // Free design controls
      const [lane, setLane] = useState('stable')
      const [advOpen, setAdvOpen] = useState(false)
      const [freeOpts, setFreeOpts] = useState([])
      const [freeNote, setFreeNote] = useState('')
      const [freeStatus, setFreeStatus] = useState('')

      const [busy, setBusy] = useState(false)
      const [unsent, setUnsent] = useState(null)
      const [copied, setCopied] = useState(false)

      const changeLane = useCallback(next => {
        setLane(next)
        setFreeStatus('')
        setUnsent(null)
      }, [])

      const load = useCallback(() => {
        setError(null)
        setCatalog(null)
        request(CATALOG_PATH).then(setCatalog).catch(failure => {
          setError(failure instanceof Error ? failure.message : String(failure))
        })
      }, [])

      useEffect(() => { load() }, [load])

      const tabs = useMemo(() => {
        const list = catalog === null ? [] : catalog.categories
        return [{ id: '', label: t('all') }, ...list.map(name => ({ id: name, label: name }))]
      }, [catalog, t])

      const visible = useMemo(() => {
        if (catalog === null) return []
        const words = query.trim().toLowerCase().split(/\s+/).filter(Boolean)
        return catalog.templates.filter(item => {
          if (category !== '' && item.category !== category) return false
          if (words.length === 0) return true
          const hay = [item.name, item.id, item.description, item.category, ...item.tags].join(' ').toLowerCase()
          return words.every(w => hay.includes(w))
        })
      }, [catalog, category, query])

      const send = useCallback(async choice => {
        setBusy(true)
        setUnsent(null)
        let prompt = ''
        let reference
        let step = 'start'
        let uiWorkspace
        let layout

        const fail = (reason, draft) => {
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

          uiWorkspace.openSession(sessionId)
          layout?.selectPanel?.('conversation')
          setOpen(null)
        } catch (err) {
          const detail = err instanceof Error ? err.message : String(err)
          if (uiWorkspace !== undefined) {
            try {
              uiWorkspace.startSession(undefined, { prompt, whenDraftExists: 'replace' })
              layout?.selectPanel?.('conversation')
              setOpen(null)
              setUnsent({ prompt, reason: `${t('failStep')} ${step}: ${detail}`, draft: true })
              return
            } catch {
              // Fall through
            }
          }
          fail(`${t('failStep')} ${step}: ${detail}`)
        } finally {
          reference?.release?.()
          setBusy(false)
        }
      }, [pluginCtx, t])

      useEffect(() => { setCopied(false) }, [unsent])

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

      const freeAdvCount = freeOpts.length + (freeNote.trim() ? 1 : 0)
      const freeChoice = { kind: 'free', lane, opts: freeOpts, note: freeNote }

      const topBar = h('div', { className: 'mp-topRow' },
        h('div', { className: 'mp-brand' }, h(IconBrand), t('brand')),
        h('button', {
          type: 'button',
          className: 'mp-iconBtn',
          title: t('close'),
          'aria-label': t('close'),
          onClick: () => { borrowService(pluginCtx, 'layout')?.selectPanel?.('conversation') },
        }, h(IconClose, { size: 16 })))

      const notice = unsent === null ? null : h('div', { className: 'mp-notice' },
        h('p', { className: 'mp-hint' }, unsent.draft ? t('draftNote') : t('noWorkspace')),
        h('p', { className: 'mp-error' }, unsent.reason),
        h('p', { className: 'mp-hint' }, t('promptLabel')),
        h('pre', { className: 'mp-prompt' }, unsent.prompt),
        h('div', { className: 'mp-noticeRow' },
          h('button', {
            type: 'button',
            className: 'mp-ghost',
            onClick: async () => {
              if (await copyToClipboard(unsent.prompt)) setCopied(true)
            },
          }, copied ? t('copied') : t('copy')),
          h('button', {
            type: 'button',
            className: 'mp-ghost',
            onClick: () => { setUnsent(null) },
          }, t('dismiss')),
          unsent.choice === undefined ? null : h('button', {
            type: 'button',
            className: 'mp-ghost',
            disabled: busy,
            onClick: () => { send(unsent.choice) },
          }, busy ? t('starting') : t('retry'))))

      const body = open !== null
        ? h(TemplateDetail, {
          item: open,
          lane,
          onLaneChange: changeLane,
          t,
          onBack: () => { setOpen(null) },
          onUse: choice => { send(choice) },
          busy,
        })
        : h(React.Fragment, null,
          h('section', { className: 'mp-startBlock' },
            h(LaneBar, { lane, onChange: changeLane, disabled: busy, t }),
            h('div', { className: 'mp-start' },
              h('button', {
                type: 'button',
                className: 'mp-freeBtn',
                title: t('freeDesignTitle'),
                disabled: busy,
                onClick: () => { send(freeChoice) },
              }, h(IconPen), busy ? t('starting') : t('freeDesign'), h(IconArrowUpRight, { className: 'mp-freeArrow' })),
              h('div', { className: 'mp-startActions' },
                h('button', {
                  type: 'button',
                  className: 'mp-toolBtn',
                  title: t('copyFree'),
                  'aria-label': t('copyFree'),
                  onClick: async () => {
                    const ok = await copyToClipboard(buildPrompt(freeChoice))
                    setFreeStatus(ok ? t('copied') : '')
                  },
                }, h(IconCopy)),
                h('button', {
                  type: 'button',
                  className: advOpen ? 'mp-toolBtn isOpen' : 'mp-toolBtn',
                  'aria-expanded': advOpen,
                  onClick: () => { setAdvOpen(v => !v) },
                }, freeAdvCount ? `${t('advanced')} (${freeAdvCount})` : t('advanced'), h(IconChevron)))),
            advOpen ? h(AdvancedOptions, {
              opts: freeOpts,
              onToggle: id => {
                setFreeOpts(curr => (curr.includes(id) ? curr.filter(x => x !== id) : [...curr, id]))
                setFreeStatus('')
              },
              note: freeNote,
              onNoteChange: v => { setFreeNote(v); setFreeStatus('') },
              idPrefix: 'free',
              t,
            }) : null,
            freeStatus ? h('div', { className: 'mp-status', role: 'status' }, freeStatus) : null),
          h('div', { className: 'mp-secHead' },
            h('h1', { className: 'mp-secTitle' }, t('library')),
            h('span', { className: 'mp-count', 'aria-live': 'polite' }, `${visible.length} ${t('sets')}`),
            h('label', { className: 'mp-search' },
              h(IconSearch),
              h('input', {
                type: 'search',
                value: query,
                'aria-label': t('searchPlaceholder'),
                placeholder: t('searchPlaceholder'),
                onChange: ev => { setQuery(ev.target.value) },
              }))),
          h('div', { className: 'mp-tabsBar' },
            tabs.map(tab => h('button', {
              key: tab.id === '' ? '__all' : tab.id,
              type: 'button',
              className: category === tab.id ? 'mp-tab isActive' : 'mp-tab',
              'aria-pressed': category === tab.id,
              onClick: () => { setCategory(tab.id) },
            }, tab.label))),
          visible.length === 0
            ? h('div', { className: 'mp-empty' },
              t('emptySearch'),
              h('button', {
                type: 'button',
                className: 'mp-emptyBtn',
                onClick: () => { setCategory(''); setQuery('') },
              }, t('clearFilter')))
            : h('div', { className: 'mp-grid' }, visible.map(item =>
              h(TemplateCard, { key: item.id, item, t, onOpen: setOpen }))))

      return h('div', { className: 'mp-page' },
        h('style', null, CSS),
        h('div', { className: 'mp-scroll' },
          h('div', { className: 'mp-content' }, topBar, notice, body)))
    }

    return {
      inject: ['slots', 'locale'],
      apply(ctx) {
        ctx.effect(() => ctx.locale.register(NS, { en, zh }), 'meiyao-ppt: dictionaries')
        const t = ctx.locale.bind(NS)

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
