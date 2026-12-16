# 没药 PPT 制作 — 插件流程图与优化清单

本文只描述**当前代码实际行为**，不描述期望行为。优化项单列在后半部分。

- Host 半边：`index.js`（342 行）
- Client 半边：`client.js`（1052 行，含 CSS）
- 技能本体：`skill/`（`SKILL.md` + `references/` + `scripts/` + `assets/templates/`）

---

## 一、总览：四层

```
┌──────────────────────────────────────────────────────────────┐
│ 1. 安装层  profile/package.json + cordis.patch.yml            │
│    insert 一行 id: meiyao-ppt                                 │
│    dsh.bundle.patch → cordis.patch.yml                        │
│    dsh.client      → platform web, immediately                │
├──────────────────────────────────────────────────────────────┤
│ 2. Host 半边  index.js                                        │
│    a. 注册技能到 ctx.skills                                    │
│    b. 在认证 /api 通道上开 3 条只读路由                         │
├──────────────────────────────────────────────────────────────┤
│ 3. Client 半边  client.js                                     │
│    侧栏图标 + 面板页面（选择制作模式与视觉入口）                   │
├──────────────────────────────────────────────────────────────┤
│ 4. 技能执行  会话里的 agent 用 shell/file/image/提问工具跑流程    │
│    design-entry → intake → 大纲 → 代表页 → 全套 → 门禁          │
└──────────────────────────────────────────────────────────────┘
```

插件只负责 **1–3 层**；第 4 层由会话里的 agent 驱动，插件不介入。

---

## 二、标准流程图（从上到下）

```mermaid
flowchart TD
    A["profile 加载 bundle 行<br/>id: meiyao-ppt"] --> B["Host apply ctx"]

    B --> B1["读 skill/SKILL.md<br/>切 YAML frontmatter"]
    B1 --> B2["ctx.skills.register<br/>name / description / whenToUse / content / resourceBase"]

    B2 --> C{"ctx.inject 存在?"}
    C -->|是| D["ctx.inject ['connection']<br/>等 Web 通道挂载后注册路由"]
    C -->|否| E{"ctx.get connection 已就绪?"}
    E -->|是| D
    E -->|否| F["只发布技能，不注册路由"]

    D --> G["GET /api/meiyao-ppt/catalog<br/>投影 catalog.json"]
    D --> H["GET /api/meiyao-ppt/asset?path=<br/>只读 assets/templates 内的图片"]
    D --> I["GET /api/meiyao-ppt/workspace<br/>按 updatedAt 取最近工作区"]

    G --> J["Client 模块加载<br/>window.__ModuleLoader__.load"]
    H --> J
    I --> J

    J --> K["locale.register en/zh<br/>bind 命名空间 meiyao-ppt"]
    K --> L["slots.register sidebar.panellist<br/>id meiyao-ppt, order 21"]
    K --> M["slots.register main<br/>key meiyao-ppt"]

    L --> N["用户点侧栏「没药PPT制作」"]
    M --> N

    N --> O["StudioPage 挂载<br/>request catalog"]
    O --> P{"catalog 成功?"}
    P -->|否| P1["错误态：读取失败 + 重试"]
    P -->|是| Q["渲染：制作模式（稳定生产/创意设计）+ 自由设计<br/>分类标签 + 网格 36 套封面"]

    Q --> R{"用户动作"}
    R -->|切制作模式| Q
    R -->|切分类| Q
    R -->|点封面| S["TemplateDetail<br/>大图 + 翻页 + 缩略条 + 说明 + 制作模式"]
    R -->|自由设计| U["send 选择 kind=free + lane"]

    S -->|使用此模板| V["send 选择 kind=template + lane"]

    V --> Y["buildPrompt 拼结构化请求"]
    U --> Y

    Y --> Z["step=workspace<br/>request /api/meiyao-ppt/workspace"]
    Z --> Z1{"有工作区?"}
    Z1 -->|否| FAIL1["fail failNoWorkspace<br/>显示可复制卡片"]
    Z1 -->|是| Z2{"uiWorkspace 与 sessions 可达?"}

    Z2 -->|都不可达| FAIL2["fail failNoServices"]
    Z2 -->|uiWorkspace 可达<br/>sessions 缺失| DRAFT1["startSession 草稿路径<br/>切到对话"]
    Z2 -->|都可达| Z3["step=connect<br/>connectWorkspace 取 sessionId"]

    Z3 --> Z4["step=open<br/>sessions.retain source=controllerOperation<br/>await withTimeout ready 20s"]
    Z4 --> Z5["step=prompt<br/>binding.session.prompt text queue"]

    Z5 --> Z6{"ok?"}
    Z6 -->|false| FAIL3["fail failRejected"]
    Z6 -->|true| OK["openSession + selectPanel conversation<br/>清空 open / mode"]

    Z3 -->|抛错| CATCH["catch：尝试 startSession 草稿兜底"]
    Z4 -->|抛错或超时| CATCH
    Z5 -->|抛错| CATCH
    CATCH -->|兜底成功| DRAFT2["请求进新对话草稿框<br/>提示按发送"]
    CATCH -->|兜底失败| FAIL4["fail failStep + 步骤 + 原文"]

    OK --> SK["技能接管：agent 读 prompt"]
    DRAFT1 --> SK
    DRAFT2 --> SK

    SK --> S1["加载 meiyao-ppt 技能，按制作模式走 lite / full"]
    S1 --> S2["读料；记录 design-entry"]
    S2 --> S3["读料后一次确认：大纲草案 + 默认设定 + 图片策略"]
    S3 --> S4["代表页实机渲染 + 生图样张 → 确认"]
    S4 --> S5["全套生产"]
    S5 --> S6["真实 PPTX 渲染验收"]
    S6 --> S7["交付可编辑 PPTX + 预览"]
```

### 纯文本版（同一流程）

```
[profile]  bundle 行 id: meiyao-ppt
              │
              ▼
[Host]  apply(ctx)
              ├─► 读 SKILL.md → 切 frontmatter
              │        └─► ctx.skills.register(name, description, whenToUse, content, resourceBase)
              │
              └─► ctx.inject(['connection'])
                       ├─► GET /api/meiyao-ppt/catalog      catalog.json 投影
                       ├─► GET /api/meiyao-ppt/asset?path=  templates 内图片
                       └─► GET /api/meiyao-ppt/workspace    updatedAt 最近的工作区
              │
              ▼
[Client]  __ModuleLoader__.load → locale.register(en/zh) → bind
              ├─► sidebar.panellist  id=meiyao-ppt  order=21  （图标 + 标签）
              └─► main               key=meiyao-ppt          （整页）
              │
              ▼
[面板]  打开 → request catalog
              ├─ 失败 → 错误态 + 重试
              └─ 成功 → 制作模式 + 自由设计 + 6 个分类标签 + 36 套封面网格
              │
              ├─ 点封面 ──► TemplateDetail（大图 / 翻页 / 缩略条 / 说明 / 制作模式 / 使用此模板）
              └─ 自由设计 → send(kind=free + lane) ─┐
                                                   ▼
[交接]  send(choice) → buildPrompt 拼结构化请求（含制作模式）
              │
              ├─ step=workspace  GET /workspace ──► 无工作区 → fail(failNoWorkspace)
              │
              ├─ 服务不可达 ──► uiWorkspace 有 → startSession 草稿路径
              │                  两个都没有   → fail(failNoServices)
              │
              ├─ step=connect  connectWorkspace(workspaceId) → sessionId
              ├─ step=open     retain(sessionId, controllerOperation) → await ready (20s)
              ├─ step=prompt   binding.session.prompt([text], 'queue')
              │       ├─ ok=false → fail(failRejected)
              │       └─ ok=true  → openSession + selectPanel('conversation') + 清空选择
              │
              └─ 任一抛错/超时 ──► 先试 startSession 草稿兜底
                                     └─ 再失败 → fail(failStep + 步骤 + 原文)
              │
              ▼
[技能]  agent 收到 prompt
              ├─ 加载 meiyao-ppt，按制作模式走 lite / full
              ├─ 读料后一次确认：大纲草案 + 默认设定 + 图片策略
              ├─ 代表页实机渲染 + 生图样张 → 用户确认
              ├─ 全套生产
              ├─ 真实 PPTX 渲染验收
              └─ 交付可编辑 PPTX + 预览
```

---

## 三、失败点清单

| 标记 | 触发条件 | 当前表现 | 用户下一步 |
| --- | --- | --- | --- |
| `failNoWorkspace` | `/workspace` 返回 `null`（注册表为空） | 红框卡片 + 请求原文 | 手动复制到对话 |
| `failNoServices` | `uiWorkspace` 与 `sessions` 都取不到 | 红框卡片 + 请求原文 | 手动复制 |
| `failRejected` | `prompt()` 返回 `ok:false` | 红框卡片 + 错误码 | 手动复制 |
| `failStep` | 任一步抛错或 20s 超时 | 红框卡片 + `步骤: 原文` | 手动复制 |
| 草稿兜底 | 服务缺失 / 抛错但 `uiWorkspace` 可用 | 请求进新对话输入框 | 在对话里按发送 |
| 目录读取失败 | `/catalog` 非 200 或非 JSON | 居中错误态 + 重试 | 点重试 |

---

## 四、需要优化的地方

按「影响正确性 / 影响手感 / 影响维护」排序。每条给出**现状 → 问题 → 建议**。

### P0 — 会让用户困惑或丢状态

**1. 失败时把用户从详情页弹回网格**
`fail()` 里 `setOpen(null)`。卡片已经是页面级的（`head` 下面），弹回网格只会让用户丢失当前翻到第几页。
→ 保留 `open`，卡片就地显示，按钮改成「重试 / 换一个」。

**2. 失败卡片没有「重试」**
现在只有「复制」「知道了」。请求本来就有明确的重试语义。
→ 卡片加一个主按钮，直接重发同一个 `choice`；`busy` 期间禁用。

**3. 自动发送前看不到、也改不了请求文本**
`buildPrompt` 拼完立刻 `prompt()`，用户没有任何确认或改词的机会；措辞一变（比如想补充页数）只能发出去再补一句。
→ 详情页/输入区下方给一个**可编辑 textarea**，预填 `buildPrompt` 结果，主按钮发送编辑后的文本。这一步同时把「模板选择」变成可附加约束的入口。

### P1 — 健壮性

**4. 空工作区是死路**
`workspaceRegistry.list()` 为空时只能复制。而 `uiWorkspace.pickDirectory()` + `workspaces.create({path})` 就能就地建一个。
→ 卡片上给「选择文件夹作为工作区」，建好自动重试。

**5. 工作区选取靠启发式**
Host 取 `updatedAt` 最大的那个，不是用户当前所在的工作区；多工作区用户可能落到错误目录，PPT 产物也就落在错地方。
→ `/workspace` 改成返回**列表 + 默认项**，面板给一个下拉（默认最近），记住上次选择（见 11）。

**6. 失败后留下孤儿空白会话**
`connectWorkspace` 已创建会话，之后 `prompt` 失败时只是弹回面板，空白会话留在列表里。
→ 统一到「失败即草稿」：把请求写进那个会话的草稿并切过去，用户按发送即可，不留空壳。（`ok:false` 分支目前没走草稿兜底。）

**7. 资产路由不解析符号链接**
`resolve` + `startsWith` 能挡 `../`，挡不住 `assets/templates/` 内指向外部的软链。
→ 加 `realpath` 校验，再比对前缀。

**8. 资产路由没有 ETag / 304**
预览条一次要 15–25 张图，来回切模板会全量重下（`cache-control` 只管 1 小时）。
→ 用 `mtime+size` 生成 `ETag`，命中 `if-none-match` 回 304。

### P2 — 体积与手感

**9. 网格与缩略条用的是原图**
封面 1200×675（约 70KB/张，36 张共 2.5MB），网格实际显示宽度只有约 250px；每套模板整页预览峰值约 25MB。
→ 构建期生成 `covers/thumb/*.webp`（600px）与 `previews/<id>/thumb-<n>.webp`（320px），网格和缩略条用缩略图，只有 stage 大图用原图。首屏可从 2.5MB 降到约 400KB，缩略条从 25MB 降到约 1MB。

**10. catalog payload 里有面板不用的字段**
`preview.pages` 带 `width`/`height`，面板只用 `no` 和 `src`；36 套 × 约 20 页。
→ Host 投影时裁掉，或改成 `[[no, src], …]`。

**11. 面板切走再回来，状态全丢**
`category` / `open` / `mode` 都是组件内 state，切到对话再回来就回到「全部 + 网格」。
→ 模块级 cache 记住最近一次分类与选择（image2 就是这么做的），回来时恢复，并在顶部显示「上次：t01 · 继续」。

### P3 — 维护性

**12. 请求措辞硬编码在 client.js**
`buildPrompt` 把「先 template_selector.py choose、再问受众页数、确认前不要批量出稿」写死在客户端，和 `SKILL.md` 的规则是两份。
→ 挪到 `skill/assets/prompts/{template,reference,custom}.md`，Host 路由下发，面板只做变量替换；改规则只改一处。

**13. 两条真源：面板点击 vs 技能记录**
面板发的是自然语言，agent 有可能漏掉 `template_selector.py choose`，那 `design-entry.json` 就没落盘。
→ 可选：Host 加 `POST /api/meiyao-ppt/selection` 落 `{templateId, mode, note, at}` 到 profile；`SKILL.md`/`platform-adapters.md` 规定「有 pending selection 时先按它记录再清空」。交接从散文变成有类型的契约。

**14. 客户端零自动化测试**
`buildPrompt`、`assetUrl`、`readCatalog` 投影、`resolveAsset` 都是纯函数，完全可以 node 跑。
→ 抽 `lib/prompt.mjs` / `lib/catalog.mjs`，加 `npm test`（Host 侧目前只有临时桩测，也应固化成脚本）。

**15. 无障碍细节**
详情视图缺 `Esc` 返回；缩略条缺 `aria-current`；分类标签与网格缺 `role="tab"/"tabpanel"` 关联。
→ 补齐，`Esc` 返回最值得先加。

**16. 单文件 894 行**
`client.js` 里组件、图标、CSS、Host 调用混在一起，改样式要在 800 行 CSS 里翻。
→ 至少把 CSS 拆成 `styles.css` 字符串常量模块，图标拆 `icons.js`；组件保持一个文件。

---

## 五、建议的落地顺序

| 批次 | 内容 | 理由 |
| --- | --- | --- |
| 第一批 | 1、2、3 | 都在同一个 `send()` / 详情页里改，一次性把「点下去会发生什么」做对 |
| 第二批 | 6、9、11 | 6 消掉孤儿会话；9 是体感最明显的一处；11 让面板像「记得住」的工具 |
| 第三批 | 4、5、7、8 | 工作区选择与资产路由硬化 |
| 第四批 | 12、13、14、15、16 | 维护性;12+13 一起做才能把交接做成契约 |

其中 **9（缩略图）** 需要跑构建脚本生成图片，**13（selection 契约）** 会动 `SKILL.md` 与 `platform-adapters.md`，这两项要单独开一轮。
