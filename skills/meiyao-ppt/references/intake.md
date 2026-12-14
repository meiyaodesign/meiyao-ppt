# 输入、边界、台账与逐页脚本

这份文档管“内容层”：怎么把 Word / PDF / 已有 PPT / Excel / 主题素材读准，怎么定任务边界，怎么建内容台账，怎么决定是否重组，最后怎么落成逐页脚本和页数。视觉层在 `style-system.md`，分页映射在 `doc-pipeline.md`。

## 1. 五类输入

### 1.1 `.docx`

```bash
python3 $SKILL/scripts/doc_ingest.py report.docx --out decks/<slug>/ingest
```

输出 `content.json`（机器读）、`content.md`（人读摘要）、`media/`（内嵌图）。
读 `content.md` 时重点看：标题层级、编号、表格、图、脚注、批注；Word 图表会解析成表格数据，
SmartArt 文本会解析成要点；有 `salvaged: true` 的标题是补出来的，要在确认稿里重点看。

### 1.2 `.pdf`

```bash
python3 $SKILL/scripts/pdf_ingest.py report.pdf --out decks/<slug>/ingest/pdf
```

输出 `content.md`（逐页文字）、`inventory.json`、`pages/pNN.png`（逐页图）。

- 有文字层：直接读 `content.md`，图表页再看 `pages/` 核对。
- PDF 文字与页面图：`pdf_ingest.py` 优先 PyMuPDF / pypdfium2，其次 pdfplumber，macOS 最后回退 PDFKit。
- 表格结构用 `pip install pdfplumber` 后跑 `scripts/pdf_tables.py report.pdf --out decks/<slug>/ingest/pdf-tables`；没有依赖就请用户给原始表格，不要凭文字猜行列。
- 扫描版：脚本会报告“无文字层”，**不默认 OCR**；要求用户提供 docx、原始表格或清晰页面截图。
- 页码、图表编号、来源要保留；PDF 里的图不能直接当可编辑对象。

### 1.3 已有 `.pptx`

```bash
python3 $SKILL/scripts/pptx_ingest.py old-deck.pptx --out decks/<slug>/ingest/pptx
python3 $SKILL/scripts/pptx_template.py old-deck.pptx --out decks/<slug>/template
```

`pptx_ingest.py` 输出逐页文字、形状、表格、图表、备注、图片（`inventory.md` / `inventory.json` / `media/`）。
`pptx_template.py` 提取主题色、页面直接配色、字体优先级、版式名、每个版式的占位符/自带形状/全屏遮挡、母版形状和推荐版式，输出 `template/template.json`、`template/template.css`、`template/template-lock.json` 与 `template/style.md`。严格模板模式下，HTML 渲染必须加载 `template.css`，构建必须用 `build_deck.py --template` + `--template-lock`，并运行 `check_template.py` 验证遵循度。

- 页面截图仍从 PowerPoint/Keynote 导出；脚本只读可编辑对象，不渲染页面。
- 标记：可复用文字、可复用视觉、必须重做、可编辑对象（文本框/原生表格/原生图表）。
- 这是 **token 继承**，不是母版继承：品牌色、字体、栅格可以沿用，页面仍由 HTML 管线重建。

### 1.4 主题 / 提纲 / 零散素材

- 把现有信息整理成 `ingest/content.md`：已知事实、数据、来源、必须项。
- 同时列“必要缺项”：缺受众、缺数据、缺口径、缺案例、缺图。
- 缺项不影响先写逐页脚本，但要在 `content-ledger.md` 的“待补”里留住，不能假装没有。

### 1.5 `.xlsx` / `.csv`

```bash
python3 $SKILL/scripts/xlsx_ingest.py data.xlsx --out decks/<slug>/ingest/xlsx
```

输出 `tables.md` / `tables.json`，并给每个表打 `chart_candidate`（时间类目→line，其余→bar）。
它不替你决定放哪页；把表按“结论”拆进逐页脚本，不要把整张宽表塞进一页。

## 2. 任务边界（`brief.md`）

用户已经说清的项不追问。文档 / PDF / PPT 摄取完成后，用 Qoder 原生提问工具一次问清缺失项，最多四个选择题：

1. **重点内容**（可多选）：度量规范框架 / 工作量测算方法 / 应用流程与案例 / 实施要点与建议；按实际文档可替换为更贴切的选项。
2. **主要受众**：项目管理人员 / 技术实施团队 / 公司管理层 / 业务部门人员。
3. **主要用途**：规范宣贯培训 / 项目启动沟通 / 方案评审交流 / 工作汇报总结。
4. **讲解深度**：概览易懂 / 标准说明 / 细化到测算规则 / 深度解读全流程。

先记录选择，再围绕选择组织内容：

```bash
python3 $SKILL/scripts/project_decisions.py intake --deck decks/<slug> \
  --focus "重点内容" --audience "主要受众" --purpose "主要用途" \
  --depth "讲解深度" --notes "用户补充要求"
```

| 字段 | 要确认什么 | 不确认的后果 |
| --- | --- | --- |
| 项目模式 | quick / standard / deep | 小项目过重，大项目缺闸门 |
| 受众 | 谁看、他们的决策点 | 主线抓错，页数分配失衡 |
| 用途 / 场合 | 汇报、投标、发布、路演、培训、打印 | 风格和密度选错 |
| 篇幅 | 目标页数或范围 | 内容装不下或注水 |
| 改动权限 | **保留原结构** / **允许策划重组** | 擅自改结构，返工 |
| 文案权限 | **只诊断** / **可改写** | 改了原话却没留痕 |
| 交付格式 | PPTX、PDF、预览、演讲备注 | 交付物缺项 |
| 已有资产 | 模板、品牌规范、参考稿、必用素材 | 风格重复造轮子或撞品牌 |

`brief.md` 建议写成简短表，记录改写权限与交付格式。详细摄取与大纲编排之前必须完成视觉入口选择，已指定模板或参考时直接继承。先按用户要求确定套用模板或自由设计，再按内容和所选视觉的容量分页；具体平台展示见 `platform-adapters.md`，记录见 `workflow-operations.md`。大纲阶段确认插图范围，并落实图片来源、工具和样张策略；不把视觉入口推迟到大纲之后，也不重复询问已明确授权。

## 3. 内容台账（`content-ledger.md`）

| 事实 / 数据 / 观点 | 来源 | 是否必须上屏 | 待补 / 风险 |
| --- | --- | --- | --- |

规则：

- 每个数字要有口径和来源；没有来源的进“待补”，不要用“大幅提升”“显著增长”糊过去。
- 必含项先标，后面分页和精简时不能丢。
- 同一事实在原文多处出现，只保留一条主记录，其他位置标引用。
- 图表要记：图表类型、横纵轴、单位、时间范围、数据是否完整。

## 4. 是否允许重组

### 4.1 保留原结构

- 不改章节顺序，不合并章节，不重写主线。
- 只做表达诊断：长句、重复、层级不清、一页塞太多、图表没有结论、标题和正文不对应。
- 可以按原标点拆段、断行、分层与拆页，但不能改变原文含义和顺序。原段落不必永远保持为一个大文本框；额外改写标题、摘要或将长表转图需符合用户文案权限。
- 在 `content-ledger.md` 里记“诊断出的问题 + 页码 + 建议”，让用户知道你不是在偷偷改内容。

### 4.2 允许策划重组

- 提炼主线：一句话说清这份 deck 要让对方做什么决定。
- 组织章节：按受众决策顺序排，不按原文目录照搬。
- 分配页面：每页一个结论，证据跟着结论走。
- 拆并内容：长页拆开，碎页合并；每次拆并记录来源 block id。
- 重组后先出 `plan.md`，用户确认后再进入视觉。

## 5. 逐页脚本

每页先写内容，不写版式。建议按 `references/templates/script.md` 写进 `plan/script.md`，再转成 `plan.json`：

```bash
python3 $SKILL/scripts/script_to_plan.py decks/<slug>/plan/script.md \
        --out decks/<slug>/plan
```

脚本格式：`## 01 cover` 开头，`title:` / `lead:` / `relation:` / `source:` / `evidence:` / `notes:` 是元数据，`-` 是要点，`|` 是表格，`image:` / `stat:` 是素材与指标。无标记的纯文本行会进备注，不会自动变要点。内容页没有 `source:` 会进 `warnings`，交付前要补。

```
页码 / 章节
核心结论（一句话，能被反驳）
证据（事实、数据、图表、引语）
来源（原文 id / 页 / 段）
演讲备注（口播补充，不重复上屏文字）
信息关系：比较 / 流程 / 层级 / 构成 / 支撑 / 时间
建议页型：封面 / 目录 / 章节 / 要点 / 卡片 / 步骤 / 对比 / 表格 / 图表 / 图文 / 满图 / 双图 / 引用 / 收尾
```

规则：

- 一页只留一个结论；两个结论就两页。
- 证据不够就并页、补数据或降级为“问题页”，不要硬撑。
- 来源必须能追到 block id 或页码；追不到的内容进备注，不上屏。
- 演讲备注写“为什么/怎么讲”，不要把上屏文字再抄一遍。

## 5.5 表达单元与容量检查

顺序固定为：摄取核对 → 划分表达单元 → 初步分页 → 判断容量冲突 → 最难页试排 → 必要时用户取舍。

- 先写 `plan/expression-units.md`，记录每个单元的结论、证据、相关图表/界面、解释与来源。
- 再形成 `plan/plan.json` 初步分页；不要先按目标字数猜页数。
- 容量无冲突记录 `clear`；有冲突先试排最难页，只验证能否放下，再记录 `add-pages` / `appendix` / `authorize-trim` / `revise-units`。

```bash
python3 $SKILL/scripts/project_decisions.py capacity --deck decks/<slug> \
  --status clear --note "按表达单元初步分页后可读"
```

冲突时使用 `--status conflict --decision <用户取舍>`。容量试排不决定表达方式和视觉风格，后者由代表页验证。

## 5.6 逐页大纲确认

生成 `plan.json` 后，先在聊天里展示逐页表：页码 / 页型 / 标题 / 核心要点 / 证据或素材 / 未上屏内容。然后用原生提问工具一次问清：

1. **确认继续 / 需要调整**。需要调整时按用户意见改 `plan.json`，重新展示；不要带着待确认项进入设计。
2. **插图 / 不插图**。选择插图时再确认整套或具体页码。这里只批准内容页图示范围，不授权生成图片。

记录命令：

```bash
python3 $SKILL/scripts/project_decisions.py outline --deck decks/<slug> \
  --visuals yes --pages all --visuals-evidence "用户确认大纲并选择插图" --note "用户确认大纲并选择插图"
```

不插图使用 `--visuals no --visuals-evidence "用户明确表示不插图"`。门禁会同时检查 `plan.json` 与 `outline-approval.json`；没有用户确认不得进入模板选择。

## 6. 信息关系 → 页型

先判断信息关系，再选页型；不要先选漂亮版式再往里塞内容。

| 信息关系 | 首选页型 | 备选 |
| --- | --- | --- |
| 比较 / 对照 | `compare`、`table` | 双栏要点 |
| 流程 / 步骤 | `steps` | 时间线（手工）、`cards` |
| 层级 / 分类 | `cards`、`section` | 中心辐射（手工） |
| 构成 / 占比 | `chart`（堆叠/条形）、`table` | 卡片 + 数字 |
| 支撑 / 论证 | `bullets`、`image-text` | `quote` |
| 时间 / 趋势 | `chart`（折线） | 双列时间线（手工） |
| 单点主张 | `quote`、`image-full` | 大标题 + 一句 |
| 多对象并列 | `cards`、`images` | `table` |
| 开篇 / 收束 | `cover`、`closing` | `section` |

`plan.json` 每页有 `relation` 字段，`plan.md` 会显示成“关系”列；如果自动判断不对，直接改
`plan.json` 的 `relation` 或 `layout`，不要回去改原文。页型定完，去看真实设计参考
（素材库版式、模板、截图），写进 `reference-map.md`。

时间线、中心辐射、2.5D 这类需要定制几何的页，先按 `bullets` / `cards` 出内容，再在
代表页或 slides 里单独替换；不要为了流程图硬塞进 16 种版式里。

## 7. 页数可行性

先按完整表达单元绑定正文与证据，再估计容量。不能因累计字数将段落和对应截图推向不同页；不得按平均行数拆出孤立总计页。下表是旧自动分页器的草稿估值，不是设计硬上限，也不证明装得下。保留原文任务需核对自动输出是否筛句、截题或将正文移入备注。


先判断“必须内容能不能合理容纳”，再确认页数。

密度上限：

| 项 | 上限 |
| --- | --- |
| 每页文字 | 240 字宽（汉字 1 / 西文 0.55 / 数字 0.5） |
| 每页要点 | 5 条 |
| 每页表格 | 1 张（7 行 / 5 列） |
| 每页图片 | 2 张 |
| 卡片 | 6 张 |
| 标题 | 30 字宽 |

装不下时只给两个选项：

1. 增加页数，或把长内容放附录；
2. 用户授权精简，并明确哪些进备注、哪些不上屏。

记录在 `brief.md` / `plan.md`，不要一边说“按 10 页”一边偷偷加页。

## 7.5 内容检查

```bash
python3 scripts/check_story.py plan/plan.json --ledger content-ledger.md --out build/story-report.md
python3 scripts/check_numbers.py plan/plan.json --out build/numbers.md
python3 scripts/copy_diff.py old/script.md new/script.md --out build/copy-diff.md
```

- `check_story`：一页一结论、关系有变化、结尾落到行动、必含项覆盖。
- `check_numbers`：同实体不同值、`1,240` / `1240`、百分比符号。
- `copy_diff`：允许改写时，逐页对照原文 / 改写 / 来源。

## 8. 内容层自检

- [ ] 五类输入都读全了；Excel/CSV 的表格与图表候选也看过；读不全的已经问过，没有猜数据
- [ ] 摄取后重点、受众、用途、深度已记录到 `intake-choices.json`；用户已明确的没有重复问
- [ ] `brief.md` 八项齐全（模式/受众/用途/篇幅/改动权限/文案权限/交付格式/已有资产）
- [ ] `content-ledger.md` 每条有来源或待补
- [ ] 改动权限明确；保留原结构时没有改章节顺序/合并章节
- [ ] 逐页脚本每页一个结论，来源可追；`plan.json` 每页有 `relation`
- [ ] `reference-map.md` 每页有页型/信息关系/参考
- [ ] 信息关系 → 页型有依据，不是先选版式
- [ ] 已先划分表达单元并初步分页，再完成容量检查；冲突已有用户取舍
- [ ] 页数可行性已过；精简/加页有用户确认
- [ ] 逐页大纲已展示并确认，`outline-approval.json` 已记录是否插图与页码
- [ ] `check_story.py` / `check_numbers.py` 的待确认项已处理
- [ ] 有改写时 `copy_diff.py` 已生成，逐页有原文 / 改写 / 来源
- [ ] `plan.md` 的待确认、未上屏逐条处理过
