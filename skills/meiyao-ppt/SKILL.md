---
name: meiyao-ppt
description: "用文档、素材、主题或既有 PPT 制作和修改可编辑中文/英文演示文稿。适用于保留原文、模板继承、产品宣传、汇报、方案、Word/PDF 转 PPT、已有 PPT 优化及成品评审。先选视觉入口，再读取内容组织大纲，验证代表页后完成全套；用户指定的图片工具优先。"
---

# meiyao-ppt

目标是内容准确、表达清楚、画面有秩序、符合用途。技术检查不能证明设计合格；用户否定的页面不作为正例。

## 执行顺序

- `plan/plan.json` 使用 `pages`，确认大纲后逐页分配 `page_id`，参考审阅与图片策略都绑定该 ID。仅克隆回填的 `fill-spec.json` 用 `slides`。
- 先选视觉入口 → 读完材料 → 展示大纲并停下确认 → 按需审阅参考 → 验证真实代表页与已授权样张 → 获批后才批量制作。
- 工作台只传递视觉选择。尚无材料或主题时，简短确认入口并请用户上传资料或说明需求，不先问新建还是美化、受众、页数或生图。此时只保留对话中的选择，不调用 `choose`、`quick_init` 或 `design-entry` 写死任务。
- 新建和美化都在大纲阶段确认图片策略，已有截图不代表“不生图”。无明确答复时必须停下给出 A. 封面、章节/概念页和结束页（推荐，真实界面保留原图）；B. 仅封面和结束页；C. 全程不生图。记录 `visuals_evidence` 和 `image-policy`，不得推测。

## 任务边界与确认

- 从当前文件所在目录确定绝对路径 `SKILL`；项目放在当前工作区的 `decks/<slug>/`，交付路径服从宿主与用户要求。跨环境安装和展示方式按需读 [平台适配](references/platform-adapters.md)。
- 先看用户指令及文件用途，不凭后缀判断。保留原稿改排版、局部改稿用 `beautify`；从主题、文档或旧稿提炼重做用 `generate`。模板和参考材料不是待美化原稿。仅当用途不明且影响保真时追问一次。任务明确后再显式传入 `--task-type`，将入口、任务类型和选择依据写入 `design-entry.json`，见[决策操作](references/workflow-operations.md#设计入口选择)。
- 继承用户已确认的要求和授权。只用提问工具补会改变结果的缺项：重点内容、受众、用途、讲解深度、页数目标、改写权限。前三项的候选必须从当前需求或文档提取，不套用特定行业项目的默认选项。
- 深度保留四档：**概览易懂 / 标准说明 / 细化到测算规则 / 深度解读全流程**；按本次主题解释相应展开程度。页数明确为固定、范围或按内容安排；改写权限明确为保留原文、允许润色或允许精简重组，缺失时按保留原文处理。
- 维护 `brief.md` 和 `content-ledger.md`，内部 JSON、映射与报告由代理维护，不逐项要求用户审批。
- 用户取消、停止或转做 skill 优化时，保留成果并记录状态，停止出稿。

## 工作分层与增量

- **执行路线（`full / lite`）与制作深度（`quick / standard / deep`）独立，不按模型名称硬分流。** 复杂原创设计、深度定制排版或逐页精雕用 `full`（下文完整流程）；结构清晰的新建/常规汇报、或希望用极简分节大纲 + 一条命令完成渲染构建与质检时，可使用 `lite` 路线（见 [结构化轻量路线](references/lite-lane.md)，保留全部 24 种版式、`mode: hero` 自由区、个人审美 `taste.json` 与 3 个真实用户确认节点）。
- 依 [分层与增量](references/workflow-profiles.md) 选 `quick / standard / deep`。只调整方向数、代表页数和参考复用，不跳过确认与验证。轻量初始化看 [quick_init.py 用法](references/workflow-operations.md#轻量初始化)。
- `quick` 用于短篇幅简单主题；`standard` 为默认；`deep` 用于长篇幅、复杂证据、强品牌或用户明确要求。方向比较按未解决的问题决定，不机械做三版。
- HTML 渲染与 Visual QA 使用 `--deck ... --incremental`；只改受影响页面。字体、模板、全局样式、素材或大纲变化时按原门禁失效并重跑相关阶段。
- `workflow_control.py run` 记录 `build/workflow-timings.json`，按实际瓶颈优化。

## 1. 先选择视觉入口与方向

对外只有「自由设计」和「套用模板」。选择自由设计后，提供参考图或说“只借鉴 T11”就用 `reference`，否则用 `custom`；不再让用户区分二者。只有明确要求套用具体版式才用 `template`。用户可直接上传文件并说明需求，无须打开工作台；明确沿用原稿就按原稿约束处理。未给模板的普通直接请求按自由设计处理，不能虚构用户原话。仅在是否需要严格套版存在实质歧义时询问。
明确指定、继承或委托则不重复提问；“做得专业些”不算委托。按[决策操作](references/workflow-operations.md#设计入口选择)记录方向、对象、一版或三版及用户原话。入口不替代代表页批准，手写 HTML 和原生 PPTX 也适用。

**“不套模板、不指定参考”只表示不使用外部模板或用户指定图，不表示跳过内置参考库。** 新建和美化 PPT 在自定义/参考借鉴模式下默认执行自动参考辅助；只有用户明确说“完全原创、不查参考库”才记录 `reference_policy: none`。**选定模板后默认 `reference_policy: template`：所选模板就是第一参考，不自动运行 `reference_map.py` 或内置参考审阅。** 只有模板缺少所需页型、无法容纳当前内容，或用户明确要求补充参考时，才显式改为 `reference_policy: auto` 并检索其他参考。
需要浏览模板时按[平台适配](references/platform-adapters.md)展示。先确定方向，不凭空设计内容页，读完材料再落实页面匹配和容量。

- **按需进阶互动媒体（平时不加载、零额外开销）：** 仅当用户提供 `.mp4` / `.glb` 文件，或明确要求视频封面背景、3D 模型、点击交互跳转、Morph 平滑切换时，先阅读 [进阶互动与富媒体](references/interactive-media.md)。
- **内置或用户自带模板**：高保真克隆、换主色或换背景优先用 `template_clone_fill.py inspect/build`。通过 `theme_colors` / `color_map` 和 `background_image` / `replace_images_by_sha1` 原地换肤，不因换色换图放弃模板。仅缺页型或需大幅重构时采用混编或 `pptx_template.py` + HTML。详见[回填验收](references/pipeline-operations.md#模板回填验收)。
- **只借鉴风格或参考图：** 不要求套用固定槽位，检查表达、容量和视觉一致性；不冒充严格模板通过。
- **原样复刻：** 保持指定结构，设置 `template_exact: true`，不自动增减模块；放不下时报告冲突。
- **自定义方向：** 只在用户未明确时决定一版或三版。三版的区别来自视觉语言与组织方式，各案内容、数据与权限相同；一版到底或方向已选后不机械再做三案。
按页匹配模板，不硬塞槽位：
1. **强匹配页（通常 60%–80%）**：封面、目录、章节、匹配卡片、对比、封底等，直接走 `template_clone_fill.py` 原页克隆（可换肤换底图）或严格模板槽位；
2. **仅数量略差页**：同页四块内容变五块时，沿用源模块样式按 [模块适配](references/template-module-adaptation.md) 增减与重排；
3. **弱匹配或缺页型**：保留模板底图、页眉页脚、配色、字体与造型，内容区自由排版。克隆路线用 `external_slide` 混编；HTML 路线用 `template_custom: true`、`template_custom_reason`、`data-template-custom="true"`，保留 `template.css` 和母版。超过 40% 时提醒换模板或改为借鉴风格。

## 2. 读取内容、表达单元与大纲

先核对第一步已选视觉记录，再按 [输入摄取](references/intake.md) 读取文档、PDF 或已有 PPT，核对原文、图表、数字与来源。保留原文时不删字、不改义、不改变章节顺序，也不把正文悄悄放进备注；可以按语义分组、断行和拆页。

美化时先用 `pptx_ingest.py` 读取对象清单与截图，`redesign_audit.py init` 后逐页看图记录问题、保留项与调整方向。`check` 生成的 `plan/redesign-audit.json` 须绑定当前摄取清单，之后才能检索参考、正式重排。
美化保留文字、数字、全部表格单元格、原图像素与证据信息。可调整图片位置、尺寸、容器和层级；默认等比 `contain`，确认无信息丢失才可 `cover`。每张原图在 `image_actions` 记录角色、目标矩形与理由。授权新增图片必须独立放置，不修图、删图或替换原图。
先把结论、证据、必要解释及相关截图组成表达单元，写 `plan/expression-units.md`，结合已选模板的模块形式、字量和图文容量形成 `plan/plan.json` 初步分页，避免先锁大纲再硬套模板。段落和对应截图不因凑字数拆散；长表按比较对象与字段分组。自动分页器的字数、要点数、图数只是估算；`plan_deck.py` 会筛句、截标题或移入备注，保留原文时必须逐字核对或手工编制。
判断页数与可读性是否冲突。无冲突由代理记录；有冲突先试排最难页，只验证能否容纳。必须加页、移入附录、精简或改变表达单元时，再让用户取舍。执行下文的尝试上限。
展示页码、标题、核心内容、证据/素材及未上屏内容，同时确认重点、页数和插图范围。确认大纲本身不授权生图。
**大纲确认绑定稳定页面 ID、内容及页序。** 新页分配新 `page_id`；重排时保留 ID、重新连续编号。增删页、改页序或实质改变每页内容，必须展示差异并重新确认。图片范围按页面 ID 重新核对，映射和代表页验证重新计算；不能沿用旧页码记录。只改排版、颜色或同页模块数量不触发大纲重确认。不要用整个 plan 文件的哈希代替内容结构判断。
大纲确认后为每页建立 `quality-contracts.json`：一句话结论、最强证据、阅读顺序、主角比例、密度预算、留白作用、icon 计划、正例与验收条件。契约是设计前约束，不是事后补说明；操作见 [质量闭环](references/quality-loop.md)。

## 3. 环境预检与针对性参考

视觉方向选定后、正式制作前做基础环境预检；选定模板/字体后按实际任务运行 `doctor.py --deck ... --probe --strict`，代表页导出前确保就绪。它核对实际字体、浏览器及真实 PPTX 渲染样张；不能仅凭字体文件存在判定显示正确。无 LibreOffice 时可用 PowerPoint/Keynote 实际验证并记录，缺少可行路径或字体异常应在批量生产前解决。模板缺失字体按已确认策略统一替换：衬线体用思源宋体，非衬线体用 MiSans，保留可识别字重、斜体及原有字号；已有原字体继续保留。预检核对替换后的实际字体，缺字或意外替换不能作为合格预览。预检可缓存，字体或引擎变化时重查。命令见 [实现与检查](references/pipeline-operations.md)。

开始设计读[视觉设计](references/visual-design.md)与[内容构图](references/content-composition.md)。先定结论与证据，再选表达。图标按[风格优先级](references/visual-design.md#图标与留白)使用：严格模板遵循原样；Claude 编辑风和极简页以大数字、细线和留白为主，不强塞图标；常规汇报、架构与流程先检索语义图标。单一指标不强制画图，多项趋势与占比优先原生图表。
按 [素材分类与检索](references/ppt-reference-library.md) 找表达问题相近的具体参考页并打开原图。内页优先找对应页型；需要页序、章节衔接和节奏才看全套长图。索引、sidecar 和封面不能代替实际视觉观察。素材入库、高清替换与逐页分析读 [参考分析](references/reference-analysis.md)，方法迁移读 [设计方法](references/design-methods.md)。
企业方案在自定义/借鉴模式下优先检查[金标案例](references/quality-loop.md#整套金标案例)的对应页型。若短名单含 `GB001-Pxx`，打开真实页面后再决定是否借用；只迁移信息结构，不默认套用红橙配色、T11 模板或原项目素材。严格模板和明确不查库时跳过。

`reference_policy: auto` 须先跑 `reference_map.py`。用 `reference_sheets.py search --category <页型> --tone <深/浅> --color <主色> --query <关键词> --out <path.jpg>` 看双库 Top-12 选型墙，可 `--page 2`；用 `lookup "封面#07" "t01p04"` 打开原图，同类页可复用。逐页记录 `used`（来源、`zones` 区域比例、标志造型、主角层级、配色迁移和实现位置）或具体 `gap`，6 页以上须 ≥30% 使用。`project_decisions.py reference-review` 写入 `reference-review.json` 后再做方向、渲染和构建。HTML 用骨架规划网格，代表页用 `review_board.py` 并排检查。
默认借信息分组、版式骨架、主次比例、阅读顺序和图文关系，按实际字量调整。配色、字体、装饰和图片处理按项目统一；用户明确指定的视觉语言按指定范围继承。参考图片、插画、文案与标识只在获授权后直接使用。可以原创，但不虚构参考观察和方法卡。

## 4. 按已选视觉映射页面与确定图片策略

图片策略决定素材来源、生成范围、工具、模型与视觉方向，继承已有授权；遵循用户指定图片 skill。不生成时提取并查看模板或现有授权素材，没有合适图片可用原生图形。真实产品界面、地图边界、案例证据不得用生成场景冒充。
每张生成图先明确用途；可由真实截图、原生关系图或现有素材清楚表达时优先使用。**图片样张和代表页均获确认后才能批量生图。** 首批只生成 **1 张最高风险页面**的样张（哪怕用户已同意多页生图或更换整套底图，也严禁提前生成未进入代表页的章节/封底图），验证主体位置、裁切、留白、色调及其在实际版式中的作用；确认后其余已授权的独立页面**必须在同一轮并发发起多个生图工具调用（或并发子代理），禁止逐张串行等待**。范围、样张和批准绑定页面 ID；更改大纲后重新核对授权，禁止自动把旧页码套到新页面。

## 5. 代表页与实际验证

按风险选代表页，覆盖典型内容与不同高风险对象：表格、可编辑数据图表、多图、特殊效果、裁切等；不固定页数，也不用封面代替内页质量。
先渲染看画面，再实际导出代表页 PPTX，按下文交付硬约束处理例外。运行 `validate_representative.py` 验证内容、越界、原生对象、图表数据工作簿、编辑回写与真实渲染；套用 PPTX 模板时再运行 `check_template.py`。命令统一见 [实现与检查](references/pipeline-operations.md)。
代表页还必须运行 `quality_loop.py score`。机器评分只用于发现问题与排序，`ready-for-review` 不等于审美通过；仍须展示真实画面并取得用户批准。只有用户明确认可的页面才能用 `positive-add --user-approved` 进入正例库。
缩略图看主角与节奏，原尺寸看文字、证据、分组、留白、标注与阅读顺序。工具通过不能代替画面判断；技术报告也不能代替用户批准。给用户看代表页真实画面、图片样张和实际编辑能力，解释取舍后共同确认。自动参考辅助还要对照 `reference-review.json`：借用的区域划分、层级、图文关系和留白必须在代表页可见；没有实现就改页面或把该页改为有理由的 `gap`，不能用参考路径或分析字段冒充设计效果。

美化页必须同时通过 `visual_qa.py` 的证据面积/空白检测和 `lint_pages.py` 的宽表检测。图像证据不得缩成无法辨认的小截图；页面下半部不得因原图尺寸不敢调而大片空置。宽表先按语义拆列、拆页或改结构，保留全部单元格；需要改页数时回到大纲确认，不能靠缩小字号和列宽硬塞。
验证失败只改相应源文件、素材或例外策略，再导出受影响页面，不默认重走整套流程。修改代表页源文件、素材或 PPTX 后，旧验证和对应确认不得继续使用。
用户反馈按问题处理：寡淡先查主角与等权；混乱先查焦点竞争与重复；参考感不足区分构图与视觉语言。被否定页面先重建表达结构，不只改色、加粗或加放大框。记录用户原话与原因，只有明确认可才作为正例。

## 6. 全套生产、交付与反馈

获批后复用已验证策略，核查全文、数字、图表与来源，不能只比对 HTML 和 PPTX。严格模板的 HTML 路线运行 `check_template.py --final`；克隆路线带 `--deck` 回读并人工核对 `unmodified_text_slots`。输入或成品变化须重验，未通过不得交付。
交付可编辑 PPTX 和可查看预览，说明实际限制、获授权的例外。未获认可的视觉质量标为待评审。沿用模板图片时说明版权、品牌适配与替换事项；不要把所有内部报告堆给用户。
交付后收到修改意见，先记录反馈及受影响页面 ID：局部改字、换图或间距回到相应源文件，并优先使用 **`hotfix_slide.py --src slides/ --out deck.pptx --pages <改动页码>`** 仅对变动页执行静态 lint + 缓存复用重建 + 局部真实渲染（禁止对未改动的整套页面重复全量质检）；改内容/增删页/页序回到大纲确认；换整体视觉方向回到方向与代表页评审。未受影响的已通过结果继续复用，更新版本与预览，操作见 [决策与修订操作](references/workflow-operations.md)。

## 尝试上限与测试

容量试排、模板重映射、验证修复按“阶段 + 具体问题 + 策略”记录。相同问题同一路径连续两轮无改善，禁止重复，必须换策略；同一问题自动调整最多三轮，仍未解决则保留成果、说明阻塞和具体可选方案，等待用户取舍。新用户意见开启新的修订周期；代理不能为了清零计数虚构用户意见或换问题名称。
用 `workflow_control.py` 检查预算、记录结果或运行有超时的命令；实时展示阶段、当前步骤与耗时。重试前必须检查预算。上限针对同一问题的自动尝试，不限制项目总轮数。外部 API 重试与付费请求继续服从对应图片技能，不能由本工具绕过。
脚本改动先跑相关轻量测试，涉及导出再跑代表页，收尾做一次相关集成回归。没有新改动、失败或未解决问题时不重复跑整套；工具见 [决策与修订操作](references/workflow-operations.md)。

## 交付硬约束

1. 默认原生可编辑：文字、卡片/色块/面板、线条、边框、表格、图表、页面底色为原生对象；照片、产品图、3D 渲染、logo、截图证据为独立图片。原生图表必须能编辑数据，形状拼图不能代替。
2. 唯一允许的底图是页面背景层，可承载渐变、纹理、光效或满版照片。模块底板、胶囊、分割线、图标框、表格底不得烧入背景；内容模块不可标为 `data-bg`。
3. 构建默认严格可编辑。无法原生还原时在代表页阶段列出具体元素，按已有授权或用户实际选择使用 `raster`（独立转图）或 `degrade`（可编辑但简化效果）；未授权不得静默降级。逐项记录并在交付说明中披露。缺图路径属于硬错误，必须修源。
4. 默认 1600×900、16:9；模板按实际比例，现有自动几何路线不支持的比例需按实际尺寸设计，不冒充通过。序号列不超过表宽 6%；内容少时调布局，不靠拉大表格填满页面。
5. 验收看真实 PPTX：文字能改、卡片能移动改色、表格改单元格、图表改数据；检查字体、溢出和授权例外。浏览器截图与 `preview_deck.py` 不代替真实 PPTX 渲染。生成图不得承载应可编辑的标题、正文、数字或按钮。

## 按需工具

| 任务 | 入口 |
| --- | --- |
| 环境、模板、构建与验收 | [pipeline-operations.md](references/pipeline-operations.md) |
| 13 阶段速查与常见坑 | [checklist.md](references/checklist.md) |
| 决策、批准失效、重试、反馈、分层测试 | [workflow-operations.md](references/workflow-operations.md) |
| 快速/标准/深度、耗时与增量缓存 | [workflow-profiles.md](references/workflow-profiles.md)，`workflow_profiles.py` / `incremental_cache.py` |
| 构图契约、视觉评分、正例与 icon | [quality-loop.md](references/quality-loop.md)，`quality_loop.py` |
| 平台安装与模板展示 | [platform-adapters.md](references/platform-adapters.md) |
| 摄取 | [intake.md](references/intake.md)，`doc_ingest.py` / `pdf_ingest.py` / `pptx_ingest.py` |
| 内容核对 | `check_story.py`、`check_numbers.py`，并人工核对来源全文 |
| 视觉与构图 | [visual-design.md](references/visual-design.md)、[design-methods.md](references/design-methods.md)、`compose.py` |
| 元素与素材 | `assets/elements/index.json` 只用 approved、isolated、视觉验收 complete 项；247 个线性 SVG 图标在 `assets/icons/index.json`，用 `icon_helper.py search/color` 检索并按主题色着色（内联小图标标 `data-icon`）；[ppt-reference-library.md](references/ppt-reference-library.md) |
| 动画、箭头与兼容交付 | HTML 卡片标 `data-anim="auto\|1\|2\|3"`、细线标 `data-arrow="end\|start\|both"`；`build_deck.py --animate executive\|storytelling\|minimal` 注入原生 OOXML 动画；`--safe-font` 导出微软雅黑外发版；`deliver_bundle.py` 一键打交付包；`quick_init.py` 轻量初始化；`sync_hosts.py` 同步多宿主 |
| 已有 PPT 美化盘点 | `redesign_audit.py init/check`，绑定 `ingest/pptx/inventory.json` 与 `plan/redesign-audit.json` |

`gate.py` 不替代审美判断和用户同意。维护基线是反重力已安装插件，按[单向同步流程](references/platform-adapters.md#版本维护)发布。
