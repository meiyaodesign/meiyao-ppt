# @local/dsh-plugin-meiyao-ppt

把 `meiyao-ppt` 演示文稿 skill 做成一个 DSH 插件：侧栏多一个「没药 PPT」入口，点进去就是出稿流程的第一步——先选制作模式（稳定生产 / 创意设计），再选模板或自由设计，36 套内置模板以封面网格摆出来；选定后把请求交给一个新会话，由技能按它的流程继续做可编辑 PPTX。自由设计默认自动检索内置参考库；已有 PPT 美化会增加现状页型盘点、原图目标尺寸与版面质量检测。

## 它做了什么

| 半边 | 文件 | 作用 |
| --- | --- | --- |
| Host | `index.js` | 把 skill 注册进 `ctx.skills`；在受认证的 `/api` 通道上开两条只读路由 |
| Client | `client.js` | 侧栏面板图标 + 「第一步：选择制作模式与视觉入口」整页 |

**Host 注册的 skill**

| 字段 | 来源 |
| --- | --- |
| `name`、`description` | `skill/SKILL.md` 的 YAML frontmatter |
| `content` | `SKILL.md` 去掉 frontmatter 后的正文，`skill` 工具按需加载 |
| `resourceBase` | 包内 `skill/` 目录，正文里的 `references/`、`scripts/`、`assets/` 相对路径据此解析 |
| `source` | `custom`，与内置 skill、`~/.dsh/skills/` 用户 skill 区分开 |

**Host 路由**

| 路由 | 内容 |
| --- | --- |
| `GET /api/meiyao-ppt/catalog` | `skill/assets/templates/catalog.json` 里面板要用的字段：分类顺序、每套模板的封面、逐页预览、页数、比例、标签 |
| `GET /api/meiyao-ppt/asset?path=` | 流式返回一张封面或预览页；只允许 `skill/assets/templates/` 内的图片，越界一律 404 |
| `GET /api/meiyao-ppt/workspace` | 返回最近活跃的工作区（`id`/`title`/`path`），面板据此决定新对话开在哪个工作区 |

**Client 面板**

- 侧栏 `sidebar.panellist` 一个图标，`main` 槽里一个页面，key/id 都是 `meiyao-ppt`。
- 打开即第一步：顶部「制作模式」两张卡片——**稳定生产**（推荐，默认，走 lite 路线）与**创意设计**（走 full 路线），生成的新对话指令会带上对应路线要求。
- 模式下方是「自由设计」入口与模板库：分类标签（全部 + catalog 的 6 个分类）、响应式封面网格、右上角总数与关闭按钮。
- 封面卡片：悬停显示页数，点开是整套预览——大图 + 左右翻页 + 底部缩略条（支持方向键），右侧是模板说明、标签、页数/比例、制作模式切换、可折叠高级选项，以及「使用此模板」。
- 确认后的流程是**直接开一个新对话并在里面把请求发出去**，不是只留一段草稿：
  1. 取 Host 给的最近活跃工作区 id；
  2. `uiWorkspace.connectWorkspace(workspaceId)` 拿到该工作区新对话的会话 id（没有可复用空白会话时新建）；
  3. `uiWorkspace.openSession(id)` + `layout.selectPanel('conversation')` 切到那个对话；
  4. `sessions.retain(id, { source: 'controllerOperation' })` → `reference.ready` → `binding.session.prompt([{ type: 'text', text }], 'queue')` 真正提交，技能随即按流程开始问内容。

  任何一步失败都**在页面顶部**显示一张可复制卡片，写明失败在哪个步骤（`workspace` / `connect` / `open` / `prompt`）和原始错误信息，并自动切回面板；不会再出现「点了没反应」。

  兜底有两层：会话服务缺失时走 `startSession` 草稿路径（请求进新对话的输入框，提示按发送）；上一步失败但工作区还能用时同样回退到草稿路径。

面板只负责「记录用户选了什么并开一个会话」，不跑流水线：出稿仍由会话里的 shell、文件、图片与提问工具驱动，和 skill 自己的平台说明一致。

## 包内结构

```
dsh-plugin-meiyao-ppt/
  package.json          dsh.bundle.patch + dsh.client（platform web, immediately）
  cordis.patch.yml      insert 一行 id: meiyao-ppt
  index.js              Host 半边：注册 skill + 模板目录/图片路由
  client.js             Client 半边：侧栏图标 + 第一步页面
  locale/{zh,en}.json   插件管理页的标题「没药PPT制作」与说明
  icon.svg              图标
  skill/                skill 本体（SKILL.md、references/、scripts/、assets/、tests/）
```

`skill/` 不含 `decks/`（客户项目与素材）和 `.DS_Store`。字体只随包自用，不要单独分发。

## 用法

装好后侧栏多一个「没药PPT制作」图标（首次安装或改过 `client.js` 后刷新一次页面）。点开即第一步：先选制作模式（默认稳定生产），再选一套模板 → 「使用此模板」，或点「自由设计」，就会开一个新会话并带上对应的请求。

也可以不用面板，在新会话里直接说需求，例如「用这份 Word 做一套 12 页的汇报 PPT」：模型会命中技能描述、加载 `SKILL.md`，然后按它的流程先确认视觉入口与大纲。

手动加载：调用 `skill` 工具，参数 `name` 为 `meiyao-ppt`。

`$SKILL` 指插件包内的 `skill/` 目录。各脚本的参数以 skill 自己的文档为准（摄取、分页、构建、校验的完整命令见 `skill/references/pipeline-operations.md`），这里只给一条可直接验证的预检：

```bash
python3 "$SKILL/scripts/doctor.py" --deck decks/<slug> --probe --strict
```

## 依赖

- **Python**：本机 `python3` 已带齐 python-pptx、Pillow、lxml、openpyxl、fonttools、pypdfium2、pdfplumber、pymupdf，无需再装。换机器时缺哪个就补：

  ```bash
  python3 -m pip install -r skill/requirements.txt
  ```

- **真实渲染**：本机已具备 LibreOffice（`~/Applications/LibreOffice.app`，26.8.2），`real_render.py` 走 LibreOffice → PDF → 逐页图，满足 skill「验收看真实 PPTX」的硬约束；`doctor.py` 也认到 WPS。PowerPoint / Keynote 未安装，只影响它们各自的手工确认路径。换机器时三者至少要有一个。

- **图片**：需要生图/改图时由本 profile 的 image2 插件提供 `image2_generate`、`image2_edit`；没有该工具时 skill 会说明缺项，不擅自换模型。

## 路径与可移植性

`skill/` 里的绝对路径（starter/layout 的 `@font-face` 字体 URL、素材索引里的 `path`）已用 `scripts/portable_setup.py` 重定到本包位置。把包搬到别的目录后重跑一次：

```bash
python3 skill/scripts/portable_setup.py
```

## 为 DSH 做的两处适配

skill 本体是 `~/.codex/skills/meiyao-ppt` 的副本，除 `decks/` 外内容一致，只改了两处：

1. **`scripts/portable_setup.py` 的 `file://` 正则**：原实现会把 `file:///…/skills/meiyao-ppt` 改写成 `fil/<root>`（吃掉 `e://`），现在保留 `file://` 前缀。`tests/test_portable_setup.py` 通过。
2. **`bin/chrome-headless` + `platform_compat.find_chrome()`**：宿主沙箱里 Chrome 自带沙箱无法嵌套、默认 profile 又在可写目录外，裸跑 `--headless=new --screenshot` 会直接失败（`Failed to create a unique user data directory`）。包内 shim 用临时 profile 加 `--no-sandbox` 转发全部参数，`find_chrome()` 在 `MEIYAO_CHROME`/`CHROME_PATH` 未设置时自动选中它。这一处让 `build_deck.py`、`render_pages.py`、`preview_deck.py`、`visual_qa.py`、`lint_pages.py`、`verify_text.py` 的截图链路在 DSH 里真正可用。

宿主差异的说明写在 `skill/references/platform-adapters.md` 的 `## DeepSeekRuntime（DSH）` 一节——skill 自己的维护规则要求平台差异集中在该文件，共享流程不各改一份。

## 更新 skill 内容

上游基线是 Antigravity 已安装插件里的 `~/.gemini/config/plugins/meiyao-ppt/skills/meiyao-ppt`（见技能 `platform-adapters.md` 的「版本维护」）。同步时只合并共享流程改动、重跑 `portable_setup.py`，并保留 DSH 独立适配（`bin/chrome-headless`、`platform_compat._host_launcher`、`platform-adapters.md` 的 DSH 一节，以及已有的插图证据、内容黑名单和模板几何门禁）。工作台的两张制作模式卡片与模板详情里的模式切换镜像上游 `mcp-app/app.html` 的 lane 选择。模板增删后重跑 `build_template_previews.py` 与 `build_template_selector.py --check`，面板会自动读到新的 `catalog.json`。

## 安装与验证记录

包以 `link:` 本地依赖装进 `desktop` profile（插件目录留在工作区，未复制 1.1G）。

**本次改动实际跑过的检查**

| 检查 | 结果 |
| --- | --- |
| 语法 | `node --check index.js`、`node --check client.js` 均通过 |
| 清单 | `package.json`、`locale/*.json` 可解析；`dsh.client.platform=web`、`immediately: true` |
| 技能注册 | 用桩 context 调 `apply()`：注册 `meiyao-ppt`，正文 6524 字节，`resourceBase` 指向包内 `skill/` |
| 路由注册 | 同一桩 context 下注册 `/api/meiyao-ppt/catalog`、`/api/meiyao-ppt/asset`、`/api/meiyao-ppt/workspace` 三条 GET |
| 工作区选择 | 三个工作区乱序时返回 `updatedAt` 最新的那个；空注册表返回 `null` |
| 模板目录 | catalog 返回 36 套、6 个分类；首条 `t01` 名称/封面/21 页预览齐全 |
| 模板图片 | 封面与页面预览返回 `200 image/webp` |
| 越界防护 | `../SKILL.md`、`../../../../etc/passwd`、`covers/../../../../etc/hosts`、非图片 `catalog.json` 全部 404 |

**未验证（需在浏览器里确认）**

- 侧栏图标与面板的实际渲染仍需在浏览器里确认。本轮用 live Slots 查询确认 `main` 槽位里 `meiyao-ppt` 占用者处于 active；client 改动通过了 `node --check`、两语 locale 键对齐和静态 review，但本次没有浏览器控制权，未做视觉/DOM 验证。
- 新增的 `dsh.client` 声明与新 `client.js` 需要**刷新一次页面**才会进入页面的启动清单；如果面板提示「模板库读取失败」，说明 Host 半边尚未重载（HMR 未触发时），在插件页把该插件关掉再打开，或重启应用即可。
- 「选完模板 → 开新对话 → 自动发出请求」这条链依赖 `uiWorkspace.connectWorkspace` 与 `sessions.retain(...).ready`，本地只做了接口对照与桩测，没有在真实页面里点通过。第一次点「使用此模板」若仍未跳转，页面顶部会给出失败步骤与错误原文——把那一行发回来即可定位。

### 已知问题修复记录

**1. 面板显示「模板库读取失败 / HTTP 404」**

`apply()` 里用一次性 `ctx.get('connection')` 取 Web 通道：插件只 `inject: ['skills']`，激活时机可能早于 `connection` 挂载，取到 `undefined` 就提前 `return`，三条路由一条都没注册，而且不会重试。面板本身（Client 半边）能正常加载，所以看到的是「侧栏有图标、打开 404」。

现在改用 `ctx.inject(['connection'], ...)` 作用域注册（`connection` 出现时注册、消失时自动注销），并保留 `ctx.inject` 不存在时的直接注册分支。四种激活形态（有无 `inject`、有无 `connection`）都已用桩 context 验过：技能始终注册，路由在 `connection` 可达时全部注册。

**2. 点「使用此模板」没有任何反应**

失败提示只画在网格视图里，而点击发生在详情视图，`send()` 失败后界面停在原处；且第一版服务查找在 `try` 外，抛出即静默。现在失败提示提升到页面级（两个视图都可见），写明失败步骤与错误原文，整段 `send()` 都在 `try` 内；详情页保持打开，不丢翻页位置。

### 本轮已修的清单

| 类别 | 项 | 落在哪 |
| --- | --- | --- |
| 模板保真 | 手写 HTML 必须 `--hand-authored-reason` 声明 | `check_template.py` |
| 模板保真 | 逐槽 rect 容差（默认 16px） | `check_template.py --geometry-tolerance` |
| 模板保真 | 模板渲染 = 唯一合法起点，代表页给用户看前先过门禁 | `SKILL.md`、`checklist.md` |
| 模板保真 | `template.json` 补 `design_space`（1600×900 与 px_per_pt） | `pptx_template.py` |
| 映射质量 | 弱匹配页诊断（无结构证据/槽位不精确） | `map_template_pages.py` |
| 插图决策 | 必问清单加「是否插图及范围」+ 反推禁令 | `SKILL.md` |
| 插图决策 | `--visuals-evidence` 必填（选 no 也要） | `project_decisions.py`、`workflow_state.py` |
| 插图决策 | 生图策略与大纲插图范围冲突即拒绝 | `project_decisions.py` |
| 内容指纹 | 白名单改黑名单（未登记的正文键也算内容） | `workflow_state.py` |
| 预算 | 超时记 `timeout`，不烧「同策略无改善」 | `workflow_control.py` |
| 交付 | `gate.py --deliverable` 可指定确切交付物 | `gate.py` |
| 文档 | 全套文件名统一、补 a11y/contact 命令、13 阶段速查 | `pipeline-operations.md`、`checklist.md`、`workflow-operations.md` |
| 性能 | 600px 封面 + 200px 预览缩略，网格 2.5MB→514KB、单套缩略条 25MB→53KB | `build_thumbnails.py` + `index.js` + `client.js` |
| 交互 | 失败不丢翻页位置、卡片可重试、模式与高级选项可调 | `client.js` |

### 第三轮：效率与保真（实测数据）

| 项 | 改前 | 改后 |
| --- | --- | --- |
| 预检缓存命中 | 15.0 s（且被字体目录 mtime 误判失效） | **3.2 s**，只认实际字体文件 |
| `representative.pptx`（5 页） | 17.1 MB | **0.84 MB** |
| 其中嵌入字体 | 14.0 MB | 默认剥离（`--embed-fonts` 保留） |
| 其中图片 | 3.2 MB（1254² PNG） | 0.2 MB（2× 版位 JPEG） |
| 封面标题落位 | 塞进装饰巨字位（t7 SIMPLE） | 落在真标题位（t1） |

三处根因：

1. `require_preflight` 比较字体**目录** mtime，macOS/WPS 天天改这些目录 → 缓存恒失效。改为比较实际字体**文件**，并升级 preflight 版本号（旧记录会要求重跑一次）。
2. `build_deck` 原样嵌入模板自带字体与原始尺寸 PNG。现在按 2 倍版位重编码照片为 JPEG（透明图仍 PNG），并默认剥离 `ppt/fonts/*`（`--embed-fonts` 可保留）。
3. `pptx_template.iter_shapes` 对组合内子形状**重复累加**组合偏移，装饰形状被推到画布外（1600 宽空间里出现 x=2956），模板波浪与色带因此消失；同时新增 `semantic` 语义（title / kicker / lead / body / decorative / logo / footer），`render_plan` 按语义填充——装饰巨字与 logo 行保留原文，正文不再占用装饰位。

### 第四轮：模板装饰（背景 / 渐变 / 图片填充）

| 提取项 | 之前 | 现在 |
| --- | --- | --- |
| 页面背景 | 完全不取（模板背景在**母版**里） | 沿 slide → layout → master 取到背景图，落 `assets/media/bg-*.png`，渲染为 `data-bg` 背景层 |
| 渐变填充 | 只认纯色 → 渲染成透明 | `a:gradFill` 解析为 CSS `linear-gradient`/`radial-gradient` |
| 图片填充 | 不认 | `a:blipFill` → 资源清单路径 → `background:url(...)` |
| 主题色纯色 | `python-pptx` 读不到 → 透明 | 回落到 XML 的 `a:solidFill` + 主题色表 |
| 主题样式填充 | 不认 | `p:style/a:fillRef` 查 `fmtScheme/fillStyleLst` |
| 组合形状坐标 | **重复累加**组合偏移，装饰被推到画布外 | 子形状本就是绝对坐标，不再累加 |
| 装饰资源路径 | `relpath` 混用 `/tmp` 与 `/private/tmp` → 裂图 | 两边 `realpath` 后计算 |

效果：封面从「标题+照片的空白页」变成「模板底纹 + 波浪 + SIMPLE 锁版 + 中文标题 + logo 行 + 照片」。

**蓝带已补上**：它是 270° 旋转的矩形，填充走 `fillRef → accent1 → phClr`。解析 `phClr`（占位色取引用处颜色）后色带与白字都正确了；顺带修了「主题色文字取不到 rgb 时误读轮廓色」——原先把 logo 行读成红色，现在读 run 自己的 `rPr`。

### 第六轮：结构相似度门禁（P2）

新增 `template_diff.py`：把输出页与**模板自身**的逐页渲染做结构比对，给出 0–1 分数、偏差热图与 JSON/MD 报告。分数由三项合成：

| 分量 | 权重 | 作用 |
| --- | --- | --- |
| 结构（梯度幅值相关） | 0.5 | 版式骨架是否一致 |
| 明暗（低分辨率差异） | 0.3 | 整体色调/密度 |
| 墨水覆盖 | 0.2 | 「该画的东西有没有画」——防整页空白拿高分 |

实测分离度（阈值默认 0.50）：

| 页面 | 分数 |
| --- | --- |
| 模板渲染的封面 | **0.612** |
| 手写重排的 5 页 | 0.121 / 0.192 / 0.199 / 0.323 / 0.426 |

`gate.py --stage 9-accept` 在模板模式下要求 `build/template-diff.json` 为 `passed` 或 `accepted`（后者需 `--accept-low "理由"`，会写进交付说明）。参考渲染只做一次：`real_render.py <模板.pptx> --out <deck>/template/render`。

踩过的两个坑记录在此，避免回退：PIL 的 `FIND_EDGES` 会把纯色图的**边框**放大成满屏边缘（空白页也能拿 0.78 结构分），改用 numpy 梯度；只比边缘不够，必须加墨水覆盖项。

### 第五轮：页型分桶与样张节奏（P1）

**页型分桶**：`pptx_template.py` 给每张模板页推断 `page_kind`（cover / section / table / chart / image / cards / bullets / closing），`map_template_pages.py` 先按「计划页型 → 可接受模板页型」分桶，再在桶内比容量，最后才比分数。手工指定 `template_slide` 的页不参与分桶，只记 `kind_match=false` 作为弱匹配提示。

实测（`midyear-plan-t03`，22 页）：

| | 改前 | 改后 |
| --- | --- | --- |
| 有结构性证据的映射 | 2 / 22 | **19 / 22** |
| 弱匹配 | 20 页 | 3 页（全部是计划里手工钉的模板页） |

**样张节奏**：单张生图 60–75 秒，6 页串行就是 7 分钟。现在 `image-samples` 第一批多于 1 页会提示「先只出最高风险的一页」，`SKILL.md` 与 `workflow-operations.md` 写明确认后再并发批量（同一轮多调用或 subagent）。

### 两轮修复记录

Host 插件的 `index.js` 不一定会被 HMR 重载（Client 产物会）。最稳的做法是在插件页把该插件关掉再打开——`plugin_manager` 的 `set_plugin`，`target` 用 entryId `include:meiyao-ppt`，先 `enabled: false` 再 `enabled: true`；两次都应返回 `application: applied`。改完 `client.js` 还要再刷新一次页面。
- 若面板样式在浅色/深色下需要微调，属视觉评审项，不影响功能。

技能本体（`skill/`）此前的验收仍然有效：`template_selector.py check` 36 套模板、`build_deck.py` fixture 2 页 41 个可编辑对象、`preview_deck.py` 出图、`real_render.py` 经 LibreOffice 出真实 PDF、`test_render_plan` 等回归通过。

## 卸载

`plugin_manager` 用 `remove_bundle`，目标 `@local/dsh-plugin-meiyao-ppt`。删除本目录前先卸载，因为 profile 里记录的是这个目录的本地依赖。
