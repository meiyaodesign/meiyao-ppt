/**
 * Host half of the meiyao-ppt bundle.
 *
 * The bundle carries one deck skill — the content-first, natively editable PPTX
 * workflow — under `skill/`, and this module does two things with it:
 *
 * 1. Publishes the skill to the Harness skill registry. `ctx.skills.register`
 *    files the skill into the calling context's layer; a bundle row mounted by
 *    the profile is unscoped, so the entry lands in the global layer and every
 *    session of this profile sees it. The registered `content` is the body of
 *    `skill/SKILL.md` with its YAML frontmatter removed, and `resourceBase`
 *    points at `skill/` so every relative reference in that body
 *    (`references/*.md`, `scripts/*.py`, `assets/`) resolves.
 *
 * 2. Serves the bundled template library to the Web half, which renders the
 *    skill's own first step — choose a template, borrow a reference, or take a
 *    custom direction — as a panel beside the chat:
 *
 *    - `GET /api/meiyao-ppt/catalog` answers the template catalog
 *      (`skill/assets/templates/catalog.json`) with the cover and per-page
 *      preview paths each template already declares.
 *    - `GET /api/meiyao-ppt/asset?path=` streams one cover or page preview.
 *      Only files inside `skill/assets/templates/` are reachable, so the route
 *      cannot be turned into a reader for the rest of the disk.
 *    - `GET /api/meiyao-ppt/workspace` names the Workspace a chosen template
 *      should open its new conversation in: the most recently active one. The
 *      panel needs that id because the Client can only open a Workspace's
 *      Session when it knows which Workspace that is.
 *
 * Nothing here runs the deck pipeline. The agent drives the skill with the
 * ordinary shell, file, image and question tools of its session, exactly as the
 * skill's own platform notes expect; the panel only records which visual entry
 * the user picked and hands the request to a new conversation.
 */

import { existsSync, readFileSync } from 'node:fs'
import { readFile, stat } from 'node:fs/promises'
import { dirname, join, normalize, resolve, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

/** Diagnostics label for this plugin. */
export const name = 'meiyao-ppt'

/** The skill registry is the core contract; `connection` only adds the panel routes. */
export const inject = ['skills']

/** This package's own directory, resolved from the installed module location. */
const PACKAGE_DIR = dirname(fileURLToPath(import.meta.url))

/** The bundled skill root; also the resource base handed to the model. */
const SKILL_DIR = join(PACKAGE_DIR, 'skill')

/** The skill body this plugin publishes. */
const SKILL_FILE = join(SKILL_DIR, 'SKILL.md')

/** The template library root: the only directory the asset route may read. */
const TEMPLATES_DIR = join(SKILL_DIR, 'assets', 'templates')

/** The catalog every template entry and category list comes from. */
const CATALOG_FILE = join(TEMPLATES_DIR, 'catalog.json')

/** Route that answers the template catalog. */
const CATALOG_ROUTE = '/api/meiyao-ppt/catalog'

/** Route that streams one cover or page preview. */
const ASSET_ROUTE = '/api/meiyao-ppt/asset'

/** Route that names the Workspace a new conversation should open in. */
const WORKSPACE_ROUTE = '/api/meiyao-ppt/workspace'

/** Fallbacks used only when the bundled file loses its frontmatter. */
const FALLBACK_NAME = 'meiyao-ppt'
const FALLBACK_DESCRIPTION =
  '用文档、素材、主题或既有 PPT 制作和修改可编辑演示文稿；先选视觉入口，再按内容组织大纲，验证代表页后完成全套。'

/** Shown beside the description so a model can tell when the skill applies. */
const WHEN_TO_USE =
  '需要新建、改写、美化或评审演示文稿（PPT/PPTX），或把 Word、PDF、Markdown、已有 PPT 转成演示文稿时使用；' +
  '也适用于模板继承、品牌风格套用、逐页大纲确认与可编辑性验收。'

/** Extension → media type, for the asset route's `content-type`. */
const MEDIA_TYPES = {
  '.webp': 'image/webp',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.gif': 'image/gif',
  '.svg': 'image/svg+xml',
}

/**
 * Split a skill file into its YAML frontmatter fields and its body.
 *
 * The skill format only needs flat `key: value` pairs, so this stays a small
 * reader rather than a YAML parser: unknown or nested lines are ignored, and a
 * file without frontmatter keeps its whole text as the body.
 *
 * @param source - the complete SKILL.md text.
 * @returns the flat frontmatter fields and the body after the closing fence.
 */
function splitFrontmatter(source) {
  const fenced = /^---\r?\n([\s\S]*?)\r?\n---[ \t]*\r?\n?/.exec(source)
  if (fenced === null) return { meta: {}, body: source }

  const meta = {}
  for (const line of fenced[1].split(/\r?\n/)) {
    const pair = /^([A-Za-z0-9_-]+)\s*:\s*(.*)$/.exec(line)
    if (pair === null) continue
    let value = pair[2].trim()
    const quoted = value.length > 1
      && ((value.startsWith('"') && value.endsWith('"')) || (value.startsWith("'") && value.endsWith("'")))
    if (quoted) value = value.slice(1, -1)
    meta[pair[1]] = value
  }
  return { meta, body: source.slice(fenced[0].length) }
}

/**
 * Name the small thumbnail that sits beside one full-size asset.
 *
 * `build_thumbnails.py` writes a second tier: `covers/t03.webp` gains
 * `covers/thumb/t03.webp`, and `previews/t03/01.webp` gains
 * `previews/t03/thumb-01.webp`. The panel's grid draws covers at ~250px and its
 * strip at ~104px, so the full-size files are only needed by the stage image.
 *
 * @param relative - the catalog-declared path, such as `covers/t03.webp`.
 * @param kind - `cover` for the grid, `page` for a preview page.
 * @returns the thumbnail path, or an empty string when this template has none.
 */
function thumbFor(relative, kind) {
  if (typeof relative !== 'string' || relative === '') return ''
  const candidate = kind === 'cover'
    ? relative.replace(/^covers\//, 'covers/thumb/')
    : relative.replace(/\/([^/]+)$/, '/thumb-$1')
  if (candidate === relative) return ''
  return existsSync(resolve(TEMPLATES_DIR, candidate)) ? candidate : ''
}

/**
 * Read the bundled catalog once and shape it for the panel.
 *
 * The catalog on disk carries fields the panel does not draw (byte sizes, source
 * hashes, the template's original filename), so the answer keeps the ones the
 * grid and the detail view use. A page's preview path is kept as declared; the
 * panel turns each into an `asset` request.
 *
 * @returns the catalog the panel renders, with the categories in catalog order.
 */
async function readCatalog() {
  const catalog = JSON.parse(await readFile(CATALOG_FILE, 'utf8'))
  const templates = Array.isArray(catalog.templates) ? catalog.templates : []
  return {
    title: typeof catalog.title === 'string' ? catalog.title : 'PPT 模板库',
    generatedAt: typeof catalog.generated_at === 'string' ? catalog.generated_at : '',
    categories: Array.isArray(catalog.categories) ? catalog.categories.filter(item => typeof item === 'string') : [],
    templates: templates
      .filter(item => item !== null && typeof item === 'object' && typeof item.id === 'string')
      .map(item => ({
        id: item.id,
        name: typeof item.name === 'string' ? item.name : item.id,
        category: typeof item.category === 'string' ? item.category : '',
        tags: Array.isArray(item.tags) ? item.tags.filter(tag => typeof tag === 'string') : [],
        description: typeof item.description === 'string' ? item.description : '',
        cover: typeof item.cover === 'string' ? item.cover : '',
        coverThumb: thumbFor(item.cover, 'cover'),
        slideCount: Number.isFinite(item.slide_count) ? item.slide_count : 0,
        aspectRatio: typeof item.aspect_ratio === 'string' ? item.aspect_ratio : '16:9',
        editable: item.editable === true,
        pages: Array.isArray(item.preview?.pages)
          ? item.preview.pages
            .filter(page => page !== null && typeof page === 'object' && typeof page.src === 'string')
            .map(page => ({
              no: page.no,
              src: page.src,
              thumb: thumbFor(page.src, 'page'),
              width: page.width,
              height: page.height,
            }))
          : [],
      })),
  }
}

/**
 * Resolve one requested asset to a file the route may read.
 *
 * The catalog stores repository-relative paths such as `covers/t01.webp`; the
 * decoded value is normalized an resolved against the template library, and a
 * result that escapes that directory is refused rather than served.
 *
 * @param requested - the `path` search parameter, still URL-encoded.
 * @returns the absolute file path, or undefined when it is not inside the library.
 */
function resolveAsset(requested) {
  if (typeof requested !== 'string' || requested === '') return undefined
  const candidate = resolve(TEMPLATES_DIR, normalize(requested))
  const root = resolve(TEMPLATES_DIR)
  if (candidate !== root && !candidate.startsWith(root + sep)) return undefined
  return candidate
}

/**
 * Answer one asset request with the file's bytes.
 * @param request - the incoming request; `path` names the asset.
 * @returns the image response, or a 404 when the path is not a servable image.
 */
async function handleAsset(request) {
  const url = new URL(request.url)
  const file = resolveAsset(url.searchParams.get('path') ?? '')
  if (file === undefined) return new Response('Not found', { status: 404 })

  const dot = file.lastIndexOf('.')
  const mediaType = dot === -1 ? '' : MEDIA_TYPES[file.slice(dot).toLowerCase()]
  if (mediaType === undefined) return new Response('Not found', { status: 404 })

  try {
    const [bytes, info] = await Promise.all([readFile(file), stat(file)])
    return new Response(bytes, {
      headers: {
        'content-type': mediaType,
        'content-length': String(info.size),
        // Covers and page previews belong to an installed package revision, so a
        // page refresh revalidates cheaply while scrolling through one session
        // never asks twice.
        'cache-control': 'private, max-age=3600',
      },
    })
  } catch {
    return new Response('Not found', { status: 404 })
  }
}

/**
 * Pick the Workspace a new conversation should open in.
 *
 * The panel has no way to read the Client's current Workspace, so the Host
 * answers with the one whose durable record changed most recently — the
 * Workspace the user was last working in — and falls back to registry order
 * when no timestamps are comparable.
 *
 * @param ctx - the plugin context, for the Workspace registry.
 * @returns the Workspace to open in, or null when this profile has none yet.
 */
function activeWorkspace(ctx) {
  const registry = ctx.get('workspaceRegistry')
  if (registry === undefined) return null
  let workspaces = []
  try {
    workspaces = registry.list()
  } catch {
    return null
  }
  if (!Array.isArray(workspaces) || workspaces.length === 0) return null

  const ranked = [...workspaces].sort((left, right) => {
    const leftAt = Date.parse(left?.updatedAt ?? '') || 0
    const rightAt = Date.parse(right?.updatedAt ?? '') || 0
    return rightAt - leftAt
  })
  const chosen = ranked[0]
  if (chosen === undefined || typeof chosen.id !== 'string') return null
  return {
    id: chosen.id,
    title: typeof chosen.title === 'string' ? chosen.title : '',
    path: typeof chosen.path === 'string' ? chosen.path : '',
  }
}

/**
 * Register the deck skill for this profile, and the panel routes when the Web
 * carrier is mounted.
 *
 * @param ctx - the plugin context; `ctx.skills` is present because of `inject`.
 */
export function apply(ctx) {
  const source = readFileSync(SKILL_FILE, 'utf8')
  const { meta, body } = splitFrontmatter(source)
  const skillName = meta.name || FALLBACK_NAME

  ctx.effect(() => ctx.skills.register({
    name: skillName,
    description: meta.description || FALLBACK_DESCRIPTION,
    whenToUse: WHEN_TO_USE,
    content: body.trimStart(),
    path: SKILL_FILE,
    source: 'custom',
    resourceBase: { kind: 'directory', path: SKILL_DIR },
    metadata: { package: PACKAGE_DIR, format: 'codex-skill' },
  }), `meiyao-ppt: register ${skillName} skill`)

  // The Web carrier is optional and may mount after this row, so the routes are
  // registered through a scoped dependency: `ctx.inject` runs the callback when
  // `connection` appears and disposes these routes if it ever goes away, where a
  // one-shot `ctx.get` registered nothing during boot. A Host context without
  // `inject` (or one that already has the carrier) takes the direct branch, and a
  // Host with no Web carrier at all still publishes the skill above.
  const registerRoutes = scoped => {
    const connection = scoped.connection

    scoped.effect(() => connection.fetch.register({
      path: CATALOG_ROUTE,
      methods: ['GET'],
      requestBody: 'buffered',
      fetch: async () => {
        try {
          return Response.json(
            { ok: true, value: await readCatalog() },
            { headers: { 'cache-control': 'no-store' } },
          )
        } catch (error) {
          return Response.json(
            { ok: false, code: 'catalog-error', error: error instanceof Error ? error.message : String(error) },
            { status: 500, headers: { 'cache-control': 'no-store' } },
          )
        }
      },
    }), 'meiyao-ppt: template catalog route')

    scoped.effect(() => connection.fetch.register({
      path: ASSET_ROUTE,
      methods: ['GET'],
      requestBody: 'buffered',
      fetch: request => handleAsset(request),
    }), 'meiyao-ppt: template asset route')

    scoped.effect(() => connection.fetch.register({
      path: WORKSPACE_ROUTE,
      methods: ['GET'],
      requestBody: 'buffered',
      fetch: async () => Response.json(
        { ok: true, value: activeWorkspace(scoped) },
        { headers: { 'cache-control': 'no-store' } },
      ),
    }), 'meiyao-ppt: workspace route')
  }

  if (typeof ctx.inject === 'function') {
    ctx.inject(['connection'], registerRoutes)
    return
  }
  if (ctx.get('connection') !== undefined) registerRoutes(ctx)
}
