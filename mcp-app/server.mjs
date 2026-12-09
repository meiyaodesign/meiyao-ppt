import { spawnSync } from 'node:child_process';
import { existsSync, readFileSync, statSync } from 'node:fs';
import { homedir } from 'node:os';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = dirname(fileURLToPath(import.meta.url));
const ASSETS_DIR = process.env.MEIYAO_PPT_ASSETS_DIR || join(homedir(), '.meiyao-ppt-assets');
const TEMPLATES_DIR = join(ASSETS_DIR, 'templates');
const CATALOG_PATH = join(TEMPLATES_DIR, 'catalog.json');
const RESOURCE_URI = 'ui://meiyao-ppt/studio.html';

function readDataUri(relPath) {
  const rel = String(relPath || '').replace(/^\/+/, '');
  if (!rel || rel.includes('..')) return '';
  const full = resolve(TEMPLATES_DIR, rel);
  if (!full.startsWith(resolve(TEMPLATES_DIR)) || !existsSync(full)) return '';
  const ext = (full.match(/\.[a-z]+$/i)?.[0] || '').toLowerCase();
  const mime = ext === '.png' ? 'image/png' : ext === '.jpg' || ext === '.jpeg' ? 'image/jpeg' : 'image/webp';
  return `data:${mime};base64,${readFileSync(full).toString('base64')}`;
}

function pageSrcOf(p) {
  if (!p) return '';
  if (typeof p === 'string') return p;
  return p.src || p.image || p.path || p.file || '';
}

function loadRawCatalog() {
  if (!existsSync(CATALOG_PATH)) return { title: '没药 PPT 模板库', categories: [], templates: [] };
  return JSON.parse(readFileSync(CATALOG_PATH, 'utf8'));
}

let _cachedHtml = '';
let _cachedKey = '';

function buildEmbeddedHtml() {
  const appPath = join(__dirname, 'app.html');
  const key = [
    existsSync(appPath) ? statSync(appPath).mtimeMs : 0,
    existsSync(CATALOG_PATH) ? statSync(CATALOG_PATH).mtimeMs : 0,
  ].join('|');
  if (_cachedHtml && _cachedKey === key) return _cachedHtml;

  const raw = loadRawCatalog();
  const templates = (raw.templates || []).map((t) => {
    const coverPath = t.cover || `covers/${t.id}.webp`;
    const thumbPath = `covers/thumb/${t.id}.webp`;
    const cover = existsSync(join(TEMPLATES_DIR, thumbPath))
      ? readDataUri(thumbPath)
      : readDataUri(coverPath);
    const pages = Array.isArray(t.preview?.pages)
      ? t.preview.pages.map(pageSrcOf).filter(Boolean)
      : [];
    return {
      id: t.id,
      name: t.name,
      category: t.category,
      tags: t.tags || [],
      description: t.description || '',
      slideCount: t.slide_count || pages.length || 0,
      previewCount: pages.length,
      aspectRatio: t.aspect_ratio || '16:9',
      cover,
    };
  });
  const payload = JSON.stringify({
    title: raw.title || '没药 PPT 模板库',
    categories: raw.categories || [],
    templates,
  }).replaceAll('</script', '<\\/script');

  const tpl = readFileSync(appPath, 'utf8');
  _cachedHtml = tpl.replace('/* TEMPLATE_DATA */', () => payload);
  _cachedKey = key;
  return _cachedHtml;
}

const TOOLS = [
  {
    name: 'open_meiyao_ppt_studio',
    title: '没药 PPT 制作',
    description: '打开没药 PPT 视觉入口工作台（36 套内置模板浏览、逐页预览、借鉴参考与自定义方向）。',
    inputSchema: { type: 'object', properties: {}, additionalProperties: false },
    annotations: { readOnlyHint: true },
    _meta: {
      ui: { resourceUri: RESOURCE_URI },
      'com.google.antigravity/ui': {
        entrypoints: [
          { type: 'global', title: '没药 PPT 制作' },
          { type: 'aux_pane', title: '没药 PPT 制作' },
        ],
      },
    },
  },
  {
    name: 'get_template_previews',
    title: '读取模板逐页预览',
    description: '仅供工作台前端调用，按模板 ID 分批返回逐页预览图。',
    inputSchema: {
      type: 'object',
      properties: {
        id: { type: 'string' },
        offset: { type: 'number' },
        limit: { type: 'number' },
      },
      required: ['id'],
      additionalProperties: false,
    },
    annotations: { readOnlyHint: true },
    _meta: {
      ui: { visibility: ['app'] },
    },
  },
  {
    name: 'start_ppt_conversation',
    title: '创建新 PPT 制作对话',
    description: '仅供工作台前端调用，通过 Antigravity ConversationService 创建新对话并发送初始提示词。',
    inputSchema: {
      type: 'object',
      properties: {
        title: { type: 'string' },
        prompt: { type: 'string' },
      },
      required: ['prompt'],
      additionalProperties: false,
    },
    _meta: {
      ui: { visibility: ['app'] },
    },
  },
  {
    name: 'copy_to_clipboard',
    title: '复制文本到系统剪贴板',
    description: '仅供工作台前端调用，在沙盒 iframe 禁止剪贴板 API 时通过本机 pbcopy 复制。',
    inputSchema: {
      type: 'object',
      properties: {
        text: { type: 'string' },
      },
      required: ['text'],
      additionalProperties: false,
    },
    _meta: {
      ui: { visibility: ['app'] },
    },
  },
];

function writeSystemClipboard(text) {
  const s = String(text || '');
  if (process.platform === 'darwin') {
    const r = spawnSync('pbcopy', [], { input: s, encoding: 'utf8' });
    return r.status === 0;
  }
  if (process.platform === 'win32') {
    const r = spawnSync('clip', [], { input: s, encoding: 'utf8' });
    return r.status === 0;
  }
  for (const [cmd, args] of [['wl-copy', []], ['xclip', ['-selection', 'clipboard']], ['xsel', ['--clipboard', '--input']]]) {
    const r = spawnSync(cmd, args, { input: s, encoding: 'utf8' });
    if (r.status === 0) return true;
  }
  return false;
}

function reply(msg) {
  process.stdout.write(`${JSON.stringify({ jsonrpc: '2.0', ...msg })}\n`);
}

async function createConversation(title, promptText) {
  const addr = process.env.ANTIGRAVITY_LS_ADDRESS;
  const token = process.env.ANTIGRAVITY_CSRF_TOKEN;
  if (!addr || !token) {
    return { ok: false, error: '当前 MCP 环境未注入 ANTIGRAVITY_LS_ADDRESS / CSRF token' };
  }
  const res = await fetch(`http://${addr}/product.v1.ConversationService/CreateConversation`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
      'Connect-Protocol-Version': '1',
      'x-antigravity-csrf-token': token,
    },
    body: JSON.stringify({
      title: title || '没药 PPT 制作',
      tags: ['meiyao-ppt'],
      prompt: [{ text: promptText }],
    }),
  });
  const text = await res.text();
  if (!res.ok) return { ok: false, error: `HTTP ${res.status}: ${text.slice(0, 200)}` };
  let data = {};
  try { data = JSON.parse(text); } catch {}
  const conversationId = data.conversationId || data.id || data.conversation?.id || '';
  return { ok: true, conversationId, raw: data };
}

async function handle(req) {
  if (!req || req.jsonrpc !== '2.0' || typeof req.method !== 'string') return;
  if (req.id === undefined) return;
  const { id, method, params = {} } = req;
  const fail = (code, message) => reply({ id, error: { code, message } });

  switch (method) {
    case 'initialize': {
      const pv = ['2024-11-05', '2025-03-26', '2025-06-18', '2025-11-25', '2026-01-26'].includes(params.protocolVersion)
        ? params.protocolVersion
        : '2025-06-18';
      return reply({
        id,
        result: {
          protocolVersion: pv,
          capabilities: { tools: {}, resources: {} },
          serverInfo: { name: 'meiyao-ppt-studio', version: '1.1.0' },
        },
      });
    }
    case 'ping':
      return reply({ id, result: {} });
    case 'tools/list':
      return reply({ id, result: { tools: TOOLS } });
    case 'resources/list':
      return reply({
        id,
        result: {
          resources: [
            {
              uri: RESOURCE_URI,
              name: '没药 PPT 制作',
              mimeType: 'text/html;profile=mcp-app',
            },
          ],
        },
      });
    case 'resources/read': {
      if (params.uri !== RESOURCE_URI) return fail(-32602, 'Resource not found');
      return reply({
        id,
        result: {
          contents: [
            {
              uri: RESOURCE_URI,
              mimeType: 'text/html;profile=mcp-app',
              text: buildEmbeddedHtml(),
              _meta: { ui: { prefersBorder: false } },
            },
          ],
        },
      });
    }
    case 'tools/call': {
      const name = params.name;
      const args = params.arguments || {};
      if (name === 'open_meiyao_ppt_studio') {
        return reply({
          id,
          result: {
            content: [{ type: 'text', text: '已打开没药 PPT 视觉入口工作台（含 36 套内置模板）。' }],
            structuredContent: { ready: true },
          },
        });
      }
      if (name === 'get_template_previews') {
        const raw = loadRawCatalog();
        const item = (raw.templates || []).find((t) => t.id === args.id);
        if (!item) {
          return reply({ id, result: { isError: true, content: [{ type: 'text', text: '未找到模板' }] } });
        }
        const allSrc = Array.isArray(item.preview?.pages)
          ? item.preview.pages.map(pageSrcOf).filter(Boolean)
          : [];
        const offset = Math.max(0, Number(args.offset || 0));
        const limit = Math.min(8, Math.max(1, Number(args.limit || 6)));
        const slice = allSrc.slice(offset, offset + limit);
        const pages = [];
        let bytes = 0;
        for (let i = 0; i < slice.length; i++) {
          const dataUri = readDataUri(slice[i]);
          if (!dataUri) continue;
          // Keep each tool result safely under 900 KB (host cap is 1 MiB)
          if (bytes + dataUri.length > 850_000 && pages.length > 0) break;
          bytes += dataUri.length;
          pages.push({ no: offset + i + 1, src: dataUri });
        }
        return reply({
          id,
          result: {
            content: [{ type: 'text', text: `已加载 ${pages.length}/${allSrc.length} 页` }],
            structuredContent: {
              id: item.id,
              total: allSrc.length,
              offset,
              nextOffset: offset + pages.length,
              hasMore: offset + pages.length < allSrc.length,
              pages,
            },
          },
        });
      }
      if (name === 'copy_to_clipboard') {
        const ok = writeSystemClipboard(args.text);
        return reply({
          id,
          result: {
            content: [{ type: 'text', text: ok ? '已复制到系统剪贴板' : '复制失败' }],
            structuredContent: { ok },
          },
        });
      }
      if (name === 'start_ppt_conversation') {
        try {
          const out = await createConversation(args.title, args.prompt);
          return reply({
            id,
            result: {
              content: [{ type: 'text', text: out.ok ? `已创建新对话 ${out.conversationId}` : out.error }],
              structuredContent: out,
            },
          });
        } catch (err) {
          return reply({
            id,
            result: {
              content: [{ type: 'text', text: String(err) }],
              structuredContent: { ok: false, error: String(err) },
            },
          });
        }
      }
      return reply({ id, result: { isError: true, content: [{ type: 'text', text: '未知工具' }] } });
    }
    default:
      return fail(-32601, 'Method not supported');
  }
}

let buf = Buffer.alloc(0);
process.stdin.on('data', (chunk) => {
  buf = Buffer.concat([buf, chunk]);
  let idx;
  while ((idx = buf.indexOf(10)) !== -1) {
    const line = buf.subarray(0, idx).toString('utf8').trim();
    buf = buf.subarray(idx + 1);
    if (!line) continue;
    try {
      handle(JSON.parse(line)).catch((e) =>
        reply({ id: null, error: { code: -32603, message: String(e) } })
      );
    } catch {
      reply({ id: null, error: { code: -32700, message: 'Parse error' } });
    }
  }
});
