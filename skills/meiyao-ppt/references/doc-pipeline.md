# Word → 演示初稿：摄取层与分页层

> 本文描述旧规则分页器与默认映射的技术行为，不是推荐的设计决策流程。当前项目按入口 SKILL.md 先绑定表达单元再分页；保留原文任务不能直接采用筛句、截标题或正文移备注的输出。风格、构图和确认套数依实际风险而定。

```
report.docx
   │  doc_ingest.py        ← 解析 OOXML，不改原文
   ▼
content.json / content.md   （结构化内容模型 + 人读摘要）
   │  原生问答：重点 / 受众 / 用途 / 深度 → intake-choices.json
   ▼
plan/expression-units.md   （结论 + 证据 + 图表/界面 + 解释 + 来源）
   │  按表达单元初步分页 → plan.json / plan.md
   ▼
capacity-check.json        （容量冲突判断；最难页试排；必要时用户取舍）
   │  展示逐页大纲 → 用户确认 + 是否插图/页码 → outline-approval.json
   ▼
可选模板入口：Canvas / 外部模板 / 自定义 → 模板一版到底；自定义选三版/一版
   │  图片策略 → 先出代表页样张 → image-samples.json
   ▼
代表页 HTML → 实际 PPTX → validate_representative.py
   │  用户同时确认代表页、可编辑性与图片样张 → representative-approval.json
   ▼
批量生成图片（仅样张确认后）→ 锁设计规范 → 全量渲染与构建
   ▼
三项验收 + 丢字校验 + 图表数据可编辑检查 → 交付
```

三层职责不要混：摄取层只负责「读准」，分页层只负责「分对」，配色和视觉仍由
`style-system.md` 与 starters 决定。分页层不调用任何模型，结果可复现。

**顺序不能颠倒**：`render_plan.py` 的全量渲染只在风格锁定、代表页 Demo 选中之后跑。
在方向门/风格锁定之前，只用 `--only` 渲染代表页。

## 1. 摄取层 `scripts/doc_ingest.py`

```bash
python3 $SKILL/scripts/doc_ingest.py report.docx --out decks/report/ingest
```

输出：`content.json`（机器读）、`content.md`（人读摘要）、`media/`（内嵌图）。
零第三方依赖：直接读 docx 这个 zip 里的 XML（python-docx 也不暴露编号/脚注/批注）。

### 块类型

| type | 含义 | 关键字段 |
| --- | --- | --- |
| `title` / `subtitle` | 文名 / 副标题 | `text` |
| `heading` | 标题 | `level` `num` `salvaged?` `confidence` |
| `list` | 列表项 | `ordered` `marker` `level` |
| `para` | 正文段落 | `text` `footnotes?` `comments?` |
| `table` | 表格 | `rows` `header` `ncols` `caption?` |
| `image` | 内嵌图 | `path` `sha1` `size` `alt` `caption?` |
| `chart` | Word 图表数据 | `chart.categories` `chart.series`（转表格后升级原生图表） |
| `quote` | 引用样式段落 | `text` |

每个块都有 `id`（`b001`…）、`chars`、`style_name`。`caption_used` 表示题注已被前/后
的图表吸收，分页时忽略。

### 标题判定（优先级从高到低）

1. 段落大纲级别 `w:outlineLvl`
2. 样式名（含 `basedOn` 继承）：`heading 1..9` / `标题 1..9` / `Title`
3. 中文编号兜底：`第X章` → `一、` → `（一）` → `1.` → `1.1` → `（1）` → `①`
4. 全段加粗的短句（至少两处才成立）

规则细节：

- 编号拆到 `num`，`text` 只留标题正文；Word 自动编号用 `numbering.xml` 的
  `lvlText` 计数还原（`第%1章`、`%1.%2`）
- 文档里出现哪些编号种类，就压缩成几级（有 `第X章` 时 `一、` 就是二级）
- `Title` 样式被反复使用：第一处算文名，之后短标题按**一级**处理；长文本或
  「xx：」结尾的是模板误用，降回正文。这条很关键——给成二级会让分页层把整篇
  文档翻转成「每行一节」
- 全文标题很少（平均 > 1200 字才有一个）时，用短行补结构：3–16 字、不以标点
  收尾、不含冒号、不是规格行/项目符号，最多 40 个，全部带 `salvaged: true`
- 脚注/尾注/批注挂到所在段落；`content.md` 用 `> 脚注：` / `> 批注：` 标出

### 表格与图片

- 表头：`trPr/tblHeader`，或首行整行加粗
- 题注：前/后一段以 `图/表/Figure/Table + 编号` 开头
- 图片从 `drawing/a:blip` 与旧版 `v:imagedata` 取，按 sha1 去重导出，
  尺寸按 96dpi 折算成 px，`alt` 取 `docPr/@descr`
- 图表数据从 `word/charts/chart*.xml` 解析成表格块；SmartArt 文本从 `word/diagrams/data*.xml` 解析成要点。
- 不解析：文本框、公式、修订痕迹；页眉页脚只进 `source.headers`

## 2. 分页层 `scripts/plan_deck.py`

```bash
python3 $SKILL/scripts/plan_deck.py ingest/content.json --out decks/report/plan --pages 24
```

### 结构

- chapter = 一级标题；page = 二级标题（全文少于 2 个二级标题时退回一级）
- 三级标题在节内当小标题：遇到它就换页，并用它做新页标题
- 没有标题的稿子先按 240 字切块，标题取首句（不新造内容）

### 密度预算

| 项 | 上限 |
| --- | --- |
| 每页文字 | 240 字宽（汉字 1 / 西文 0.55 / 数字 0.5） |
| 每页要点 | 5 条 |
| 每页表格 | 1 张（7 行 / 5 列） |
| 每页图片 | 2 张 |
| 每节页数 | 3 页（超出时提示压成表格） |
| 标题 | 30 字宽 |

### 取舍规则（P0 的核心）

- 有序列表条目原样上屏，顺序不变
- 段落切成句子；每节最多 `5 × 建议页数` 条上屏，其余进备注，**不删原文**
- 选句打分：含数字 +2、12–46 字宽 +2、段首句 +2，再按原文顺序回排
- 首段首句做导语（不重复出现在要点里）
- 超过 60 字宽（中文）/90（西文）的句子在标点处断开，不改一个字
- 长段落（≥40 字宽）全篇只保留第一次，其余块记入 `skipped_sections`；
  短规格行重复出现是正常的，**不去重**
- 中英对照稿：整句判语言，混排节只留主语言（主语言看标题判断），
  另一种语言进备注；整节只有另一种语言时保留并提示补译
- 小节分量 < 40（文字 + 图 80 + 表 40+2×行）时并入下一节，标题记入 `merged`

### 版式映射

`cover` 封面 · `agenda` 目录 · `section` 章节页 · `bullets` 要点页 ·
`cards` 卡片页（≤18 字宽的 3–6 条）· `steps` 步骤页（有序 3–5 条）·
`compare` 对比页（两列表）· `table` 表格页 · `image-text` 图文页 ·
`image-full` 满图页 · `images` 双图页 · `quote` 引用页 · `closing` 收尾页

- 首尾页：封面标题依次取 核心属性 → 首个标题前的 Title 段 → 开篇一级标题 →
  文件名（会告警）。目录 ≥3 章且 ≥8 页；章节页 ≥3 章且 ≥12 页，可用
  `--agenda/--no-agenda`、`--dividers/--no-dividers` 强制开关
- 数值型小表会打 `chart_candidate: true`，但 P0 仍按表格排（出图属于下一阶段）

### 告警与覆盖

- 页数目标偏差、单节 > 4 页、补出的标题、原文重复的节标题、自然页数 > 40
- `summary.untraced` 应为空：每个内容块要么上屏，要么在备注里，要么被明确合并
- `summary.slide_ratio` = 上屏字数 / 全文正文字数，分子分母口径一致，永远 ≤ 1

## 3. 版式映射 `scripts/render_plan.py`

```bash
python3 $SKILL/scripts/render_plan.py decks/report/plan/plan.json \
        --out decks/report/slides --tone light \
        --brand "品牌名" --brand-sub "部门 / 业务线" --meta "TOPIC / 2026" \
        [--charts auto|off] [--chart-type auto|bar|line|stacked] [--media ingest/media] \
        [--only 1,5,12 --renumber]
```

输出：`slides/01.html…`、`style.css`（从对应色调 starter 复制）、`media/`（按 plan
引用复制原图）、`render_report.md`。生成的页直接进 `lint_pages.py` / `build_deck.py`。

**代表页**：风格锁定后，先用 `--only <封面号>,<内容页号>,<复杂页号> --renumber`
只渲这 3 页，复制成 `samples/a|b|c` 做构图 Demo；用户选中、`design-spec.md` 锁定后，
再去掉 `--only` 全量渲染。不要在方向门/风格锁定前跑全量。

### 版式几何

所有页共用 1600×900、左右 96px、内容区 160–800、页脚 850。标题自动在 64→42px
之间选字号，最多两行；正文按最长一条在 24→18px 之间选。

| 版式 | 结构 |
| --- | --- |
| `cover` | 大标题 + 短线 + 副标题 + 3 个统计胶囊；右侧无图时放「文档信息」栏（来源/作者/日期/页数） |
| `agenda` | 编号目录，≤4 条单列，5–8 条双列，超过 8 条告警 |
| `section` | 章节页：右侧 300px 大数字（低透明度）+ 章节标题 + 短线 |
| `bullets` | 编号 + 横线分隔的要点行；1–2 条时行高与字号自动放大 |
| `cards` | 3 条一行 / 4 条 2×2 / 5–6 条 3×2；条目在首个逗号处拆成「短标题 + 说明」 |
| `steps` | 横向轨道 + 大编号 + 等高卡片，卡高按最长文字自适应 |
| `compare` | A/B 双栏 + VS 圆；优先用两列表，没有表就把要点对半分 |
| `table` | 蓝色表头带 + 斑马行 + 题注，最多 5 列；PPT 里是**原生表格** |
| `table-2up` | 两段窄表并排 + 共用题注；`--compact` 下同一张长表拆出的 2 段会并到这一页 |
| `image-text` | 左文右图（564×400），要点 ≤4 |
| `feature` | 左标题 + 右图 + 4 条编号要点 + 底部 chips（`--compact` 下的图文页） |
| `image-full` | 右侧满幅图（980×836），左侧标题 + ≤3 条要点 |
| `images` | 双图并排（660×380）+ 题注 |
| `quote` | 大字引用 + 引号装饰 |
| `chart` | 条形 / 折线 / 堆叠（横向）+ 图例 + 数值标签；PPT 里是**原生图表**（`--charts auto` 时由数值表升级） |
| `closing` | 大标题 + 编号要点 + THANKS 水印 |

### 降级链

版式装不下时按固定路径退，不硬塞：

```
image-text / image-full / images  ──无图──▶ bullets
table                              ──无表──▶ bullets
chart  ──无表 / 含非数字──▶ table ──无表──▶ bullets
steps  ──条数不在 3–5──▶ cards ──条数不在 3–6 或单条 >30 字宽──▶ bullets
compare ──既无两列表、要点又 <4──▶ bullets
closing ──要点 <3──▶ bullets
```

每次降级都写进 `render_report.md`，并在报告里列出需要回 `plan.json` 修的问题
（标题过长、导语超过两行、图片缺失、同页重复条目等）。

### 原生表格与图表

`table` / `chart` 两页在 HTML 里照常排版（预览、lint 都能看），同时把结构写进
`<script type="application/json" id="__native">`；`build_deck.py` 读到后：

1. 构建时隐藏 `[data-native]` 预览，避免预览色块/文字和原生对象叠在一起；
2. 在同一个 rect 上生成原生对象：`add_table`（表头填充、斑马行、四边细线、单元格
   字号/颜色/边距）或 `add_chart`（条形/折线/堆叠、图例、数值标签、坐标轴配色、
   类目顺序反转、显式坐标轴上界）；
3. 文本探针因元素已隐藏而拿不到单元格文字，不会重复生成文本框。

图表类型：

| 类型 | 何时用 | 原生类型 |
| --- | --- | --- |
| `bar`（默认） | 类目之间比大小，中文标签长 | `BAR_CLUSTERED` |
| `line` | 时间序列（年份/季度/月份），`auto` 会自动选中 | `LINE_MARKERS`，圆点 + 数据标签 |
| `stacked` | 多系列构成总量，只看合计与结构 | `BAR_STACKED`，段内标签、段末合计 |
| `pie` | 单系列构成、≤5 类；必须显式指定 | `PIE`，百分比标签 + 右侧图例 |

`--chart-type auto` 的判定：类目里 ≥60%（至少 3 个）匹配年份/季度/月份，走折线；否则条形。
堆叠改变数值含义（相加），因此不自动选，必须显式指定；饼图同理，且只允许单系列、≤5 类。
坐标轴上界统一取整
（1/1.5/2/2.5/3/4/5×10ⁿ），原生图表 `maximum_scale` 与预览用同一数值。

几条规定：

- 数值表升级为图表要同时满足：`chart_candidate`、3–8 行、2–3 列且每格都能解析出数字
- **被拆页的长表不升级**（含 `（续）` 或同题注表分多页时），否则同一张表一半图一半表
- `--compact` 下长表最多拆 2 段、总行数 ≤15 时并成一页双表（两张原生表并排），其余行进备注
- `--charts off` 全部按原生表格出，适合指标台账、责任分工这类「必须看数不看趋势」的表
- 图表只做条形 / 折线 / 堆叠三种，且都是单坐标轴；饼图、面积图、双轴、百分比堆叠未实现
- `preview_deck.py` 已补表格/图表代理渲染，否则 QA 会看不见这两类页

### 内容不变式

- 只做映射：所有文字来自 plan，不缩写、不改写；放不下就报出来，不静默截断
- 同页重复条目（含与导语重复）只留第一条，重复项写进备注
- 备注写 `<meta name="notes">`：导语 + 未上屏原文 + 原文块 id，build_deck 会带进 PPTX
- 改内容永远改 `plan.json` 后重渲染；手改生成的 HTML 会在下次渲染时被覆盖

### 已验证

- 7 页样本：`lint_pages.py` 0 error / 0 warn，`build_deck.py` 出 7 页，含原生条形图
  （3 类目 × 2 系列）与原生表格（4×3），单元格文字不再重复成文本框
- 17 页真实文档（中英对照）：0 error，2 条孤字 warn（长标题来自文件名回退，需人工改名）
- 图表三种类型：条形（3 类目×2 系列）、折线（4 年×2 系列，上界 300）、堆叠（3 类目×2 系列，
  合计 1326/914/451）均出原生图表；`lint` 0 error

## 3.5 非 Word 批量入口

Word 之外的路径（已有 PPT / 主题素材 / PDF）先按 `references/templates/script.md` 写
`plan/script.md`，再转成同一套 `plan.json`：

```bash
python3 $SKILL/scripts/script_to_plan.py decks/report/plan/script.md --out decks/report/plan
python3 $SKILL/scripts/render_plan.py decks/report/plan/plan.json --out decks/report/slides --tone light
```

这样非 Word 路径也能按页型批量出页，而不是逐页手写 HTML。脚本里的 `source:` 进备注
溯源，`relation:` 写进计划；无标记的纯文本行进备注，要点用 `-`。

## 4. 容量与大纲确认 → 可选设计入口 → 代表页验证

先完成 `expression-units.md` 和初步 `plan.json`，再运行 `project_decisions.py capacity`。容量冲突时先试排最难页，只验证能否放下；必须加页、移附录、授权精简或重划表达单元时才让用户取舍。`plan.md` 随后作为逐页确认稿展示，并用原生提问工具一次确认“继续 / 调整”和“插图 / 不插图”，记录到 `outline-approval.json`；这一步不授权生成图片。

**模板浏览是可选入口。** 单页内页优先按比较、流程、数据等页型找参考；需要选模板时，Qoder Desktop 才调用 `get_canvas_directories`，用 `template_selector.py canvas` 生成会话内选择器，再用 `choose` 记录。平台名、数量与路径见 `assets/templates/config.json`；Canvas 不可用时才走原生问答或用户授权的网页回退。

- 内置模板模式：自动提取 `template.json/css/lock/assets` 和全部页面骨架，运行 `map_template_pages.py` 逐页映射；HTML 使用每页槽位、图片和装饰位置，构建校验源文件哈希、锁定版式、page-map 与母版；跳过 A/B/C，但仍做代表页转换验证和 `check_template.py` 遵循度检查。外部模板不启用严格模式。
- 自定义模式：记录 `mode=custom` 后才问「三版 / 一版」；三版必须有实质差异。
- 图片策略：生成时先出 1 张最高风险代表页样张，记录 `image-samples.json`；`batch_generation_allowed` 默认为 `false`。不生成时提取并沿用模板图片，写版权与替换提醒。

代表页必须实际导出 PPTX，运行 `validate_representative.py` 检查原生对象、图表数据工作簿、编辑回写与真实渲染；内置模板项目还必须运行 `check_template.py`，校验模板 CSS、主题、版式、母版、逐页映射与素材链路，并记录模板参考页和代表页的并排目检结论。代表页只验证转换质量，其他页仍按 `page-map.json` 使用各自模板骨架。无法原生还原的元素在代表页阶段就确定 PNG 或降级；用户在一次评审中同时确认代表页画面、图片样张和可编辑性，记录 `representative-approval.json`。只有样张批准后才批量生成图片，只有代表页批准后才全量渲染。全量阶段只处理新出现的例外。

全量出包后：`preview_deck.py --contact` 看全套缩略图，`inspect_deck.py --strict`
查真实 PPTX 的越界/原生对象/字体/备注；`verify_text.py --strict` 用浏览器 innerText
对照 PPTX 文本，抓丢字；`check_fonts.py` 查字体是否可交付；
`visual_qa.py` 查对比度/网格/边距；`a11y_deck.py` 查 alt/表头/小字；
`real_render.py` 有 LibreOffice 时做真实渲染，再用 `visual_regression.py` 对比代理预览。
代理预览不能替代真实 PowerPoint 打开确认。

PDF 用 `render_pdf.py` 生成文字可选、矢量文件；不要用 `render_pages.py --pdf` 的位图拼装。

## 5. 已知限制

- **不做文案改写**：上屏的句子都来自原文；提炼、压句仍要人或模型在确认稿上做
- **图表支持条形/折线/堆叠/饼图**：面积图、双轴未实现；类目超过 8 个、或表格被拆页时全部按表格出
- **原生对象不可再拆**：表格/图表是单个 shape，拆行拆列要在 PowerPoint 里做，不走 HTML
- **版式只有这 16 种**（含 `feature` / `table-2up`）：时间线、中心辐射、2.5D 这类需要定制几何的页，先按要点/表格出，
  再在 slides 里单独手工替换那几页
- **图片型宣传册会失控**：几十个产品、几百条规格会排成几十页，分页层会告警，
  此时应先限定范围（选 3–5 个产品线），而不是硬出稿
- **样式越乱越依赖兜底**：补出来的标题一律带 `salvaged`，确认稿里要重点看这几行
- 批注只读：不会把批注当正文，也不会自动接受修订
