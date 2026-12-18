# 完整路线与高保真执行细则（full lane）

本文件承接从 `SKILL.md` 下沉的操作细则。走「创意设计（`full`）」「严格模板克隆」「已有 PPT 保真美化」或处理复杂边界时按需查阅；常规「稳定生产（`lite`）」路线优先看 [lite-lane.md](lite-lane.md)。

## 0. 已有 PPT 套模板锁原文美化：统一主入口与 HTML 骨架契约（优先走此入口）

- **统一入口**：直接调用 `ds_run.py --mode beautify --deck <dir> --stage intake|prep|compose|build|rep|check|deliver`（不要自行拼接底层摄取/审计/校验命令）：
  1. `--stage intake --source <原稿.pptx> --template <模板.pptx>`：一次完成原稿摄取、现状盘点草稿、模板能力索引匹配（为每页原稿自动推荐 Top-2 模板页）、原稿拼图（`build/source-sheets/sheet_01.png`）与仅含推荐模板页的精选拼图（`build/template-sheets/sheet_01.png`），直接输出第 1 次确认摘要——无需手动全量渲染模板的 18+ 页。
  1.5 （可选换色）用户要求更换模板主色时，在确认后直接执行 `recolor_template.py <模板.pptx> --target-color "#XXXXXX" --out build/recolored-template.pptx`，1~2 秒同步完成矢量主题色替换与弥散光晕底图色相无损迁移，严禁自建 `assets/bg-tests/` 或 `build/test-*.pptx` 反复试色。
  2. `--stage prep [--lane lite|full]`：一次汇总全部独立缺项（页数、稳定 `page_id`、现状盘点及哈希绑定、图片策略 `image_page_ids` 与路径、定制页理由、字体预检），通过后自动生成合法 HTML 外壳（`build/shells/<page_id>.shell.html`）与可编辑内容片段（`content/<page_id>.fragment.html`）。
  3. `--stage compose`：合成最终 `slides/<nn>.html`（或 `custom_html/<nn>.html`）与 `style.css`。**所有权红线**：模型只编辑 `content/<page_id>.fragment.html`，严禁直接手改合成后的 HTML，也不得在片段中私自写入模板元数据；重跑 `prep` 绝不覆盖已有片段，直接改合成文件会触发差异拦截并停止。
  4. `--stage build [--lane lite|full] [--template <模板.pptx>] [--out <输出.pptx>]`：自动先合成当前片段，再按路线构建真实 PPTX（`lite` 混编自动先从当前定制片段重建外部 PPTX 再合并克隆页；`full` 走严格 `build_deck.py --template`）。
  5. `--stage rep --rep-pages 1,3,4`：仅隔离选中代表页构建（任一片段或页集变更自动重建），渲染至共享目录 `build/rep-real`，自动生成带真实页码外置标号的代表页拼图（`build/rep-sheets/`）并记录 `rep_ready` 里程碑。
  6. `--stage check --pptx <终稿.pptx> [--template-check --src slides --visual-note "..."]`：统一执行正文主体-数值绑定、新增数值拦截、表尾渲染可见性、智能表格坐标、按审计区分的证据原图哈希、外壳与片段新鲜度、数字一致性与字体终检。
  7. `--stage deliver --pptx <终稿.pptx> [--mark-delivered]`：强校验已完成 `--stage rep`（存在 `rep_ready` 里程碑，防止跳过代表页视觉验收）以及终检报告哈希与检查范围（终稿变更或检查范围不足自动重检），复用 `build/real` 共享缓存打包交付。交付状态严格拆分为 `WAIT_MANUAL_VERIFY`（无渲染器，退出码 2，不记首交付）、`PACKAGED`（已打包待人工交付）与 `DELIVERED`（仅显式 `--mark-delivered` 后记录 `first_delivered`）。
- **原生克隆页保持原生（首选策略）**：所有可克隆或可弹性扩缩卡片的页面都优先走 `template_clone_fill.py` 的 `fill-spec.json`（支持 `clone_cards` 原生 OOXML 克隆卡片保留 `<a:outerShdw>` 阴影、中文标题自动映射模板 `MiSans Heavy` 等东亚粗体 `a:ea`、照片 `fit: "cover"` 等比裁剪与安全字号缩放），**不要轻易改写为 `custom_html`**；只有模板确实缺失该页型（如双宽表、特殊多图对照）时，才走外壳与片段合成（`build_deck.py` 现已原生支持 CSS `box-shadow` 转 `<a:outerShdw>` 阴影，禁止给无边框卡片乱加 `1px` 灰描边）。

## 1. 模板按页匹配与混编细则

- **内置或用户自带模板**：高保真克隆、换主色或换背景优先用 `template_clone_fill.py inspect/build`，通过 `theme_colors` / `color_map` 和 `background_image` / `replace_images_by_sha1` 原地换肤，不因换色换图放弃模板。仅缺页型或需大幅重构时采用混编或 `pptx_template.py` + HTML，详见 [pipeline-operations.md](pipeline-operations.md#模板回填验收)。
- **只借鉴风格或参考图**：不要求套用固定槽位，检查表达、容量和视觉一致性，不冒充严格模板通过。
- **原样复刻**：保持指定结构，设置 `template_exact: true`，不自动增减模块；放不下时报告冲突。
- **按页匹配三档策略**：
  1. **强匹配页（通常 60%–80%）**：封面、目录、章节、匹配卡片、对比、封底等，直接走 `template_clone_fill.py` 原页克隆或严格模板槽位。
  2. **仅数量略差页**：同页四块内容变五块时，沿用源模块样式按 [template-module-adaptation.md](template-module-adaptation.md) 增减与重排。
  3. **弱匹配或缺页型**：保留模板底图、页眉页脚、配色、字体与造型，内容区自由排版。克隆路线用 `external_slide` 混编；HTML 路线用 `template_custom: true`、`template_custom_reason`、`data-template-custom="true"`，保留 `template.css` 和母版。弱匹配超过 40% 时提醒换模板或改为借鉴风格。

## 2. 已有 PPT 美化保真与宽表细则

- 先用 `pptx_ingest.py` 读取对象清单与截图，`redesign_audit.py init` 后逐页看图记录问题、保留项与调整方向；`check` 生成的 `plan/redesign-audit.json` 须绑定当前摄取清单，之后才能检索参考与正式重排。
- 保留文字、数字、全部表格单元格、原图像素与证据信息。可调整图片位置、尺寸、容器和层级；默认等比 `contain`，确认无信息丢失才可 `cover`。每张原图在 `image_actions` 记录角色、目标矩形与理由。授权新增图片必须独立放置，不修图、删图或替换原图。
- 美化页必须同时通过 `visual_qa.py` 的证据面积/空白检测和 `lint_pages.py` 的宽表检测：图像证据不得缩成无法辨认的小截图；页面下半部不得因原图尺寸不敢调而大片空置。
- 宽表先按语义拆列、拆页或改结构，保留全部单元格；序号列不超过表宽 6%；内容少时调布局，不靠拉大表格填满页面。需要改页数时回到大纲确认，不能靠缩小字号和列宽硬塞。

## 3. 表达单元、大纲变更与构图契约

- 先把结论、证据、必要解释及相关截图组成表达单元写入 `plan/expression-units.md`，结合已选模板容量形成 `plan/plan.json` 初步分页。段落和对应截图不因凑字数拆散；长表按比较对象与字段分组。`plan_deck.py` 会筛句、截标题或移入备注，保留原文时必须逐字核对或手工编制。
- 深度四档：**概览易懂 / 标准说明 / 细化到测算规则 / 深度解读全流程**；改写权限明确为保留原文、允许润色或允许精简重组，缺失时按保留原文处理。
- **大纲变更与失效规则**：`plan/plan.json` 使用 `pages`（仅克隆回填的 `fill-spec.json` 用 `slides`）。新页分配新 `page_id`；重排时保留 ID、重新连续编号。增删页、改页序或实质改变每页内容，必须展示差异并重新确认，图片范围按 `page_id` 重新核对，映射和代表页验证重新计算；只改排版、颜色或同页模块数量不触发大纲重确认。不要用整个 plan 文件哈希代替内容结构判断。
- 大纲确认后按 [quality-loop.md](quality-loop.md) 为每页建立 `quality-contracts.json`（一句话结论、最强证据、阅读顺序、主角比例、密度预算、留白作用、icon 计划、正例与验收条件）。

## 4. 环境字体、参考审阅与代表页细则

- **字体替换策略**：模板缺失字体按已确认策略统一替换——衬线体用思源宋体，非衬线体用 MiSans，保留可识别字重、斜体及原有字号；已有原字体继续保留。`doctor.py --deck ... --probe --strict` 核对替换后的实际渲染字体，缺字或意外替换不能作为合格预览。无 LibreOffice 时可用 PowerPoint/Keynote 实际验证并记录。
- **参考审阅策略（1 锚点定风格 + 文字配方控布局）**：
  - 自定义/参考借鉴模式默认 `reference_policy: auto`：**优先使用「风格锚点模式」**——运行 `reference_sheets.py search --tone <dark|light> --color <主色> --query <行业关键词> --out decks/<slug>/build/style-wall.jpg` **只看 1 张 Top-12 选型墙大图**，从中选定 1–2 个风格锚点锁死全套 Design Tokens（背景、配色、圆角、字号、统一页眉页脚），写入 `reference-review.json`（含 `"mode": "style-anchor", "status": "reviewed", "sheet_reviewed": true, "anchors": [...], "design_tokens": {...}`）；**不再为凑 30% 配额逐页打开无关散图**。
  - 单页结构严格按 [layout-recipes.md](layout-recipes.md) 文字布局配方随业务与字数决策（短文案禁用大白卡、双板块禁用四格、不连续 3 页撞脸）。
  - 选定模板后默认 `reference_policy: template`，不自动检索内置参考库；只有模板缺少页型或用户要求补充时才显式改为 `auto`。
  - 企业方案可参考 [金标案例](quality-loop.md#整套金标案例) 对应页型（如 `GB001-Pxx`），只迁移信息结构，不默认套用红橙配色或原项目素材。
  - 仅用户明确“完全原创、不查参考库”时记录 `reference_policy: none`。
- **代表页验收与反馈**：
  - 运行 `validate_representative.py`、`quality_loop.py score`（套模板加跑 `check_template.py`）。机器评分仅用于排错排序，`ready-for-review` 不等于审美通过；只有用户明确认可的页面才用 `positive-add --user-approved` 入正例库。
  - 自动参考辅助须对照 `reference-review.json` 检查落地效果，未实现则修改页面或改为有理由的 `gap`。
  - 反馈修复：寡淡先查主角与等权，混乱先查焦点竞争与重复，参考感不足区分构图与视觉语言；被否定页面先重建表达结构，不只改色或加框。修改源文件/素材/PPTX 后，旧验证与旧确认失效。
  - 严格模板 HTML 路线终检跑 `check_template.py --final`；克隆路线带 `--deck` 回读并人工核对 `unmodified_text_slots`。

## 5. 尝试上限、增量修订与底层增强标记

- **尝试上限**：按“阶段 + 具体问题 + 策略”用 `workflow_control.py` 记录预算与耗时。相同问题同一路径连续两轮无改善禁止重复，必须换策略；同一问题自动调整最多 3 轮，仍未解决则保留成果、说明阻塞和可选方案等待用户取舍。新用户意见开启新周期，禁止虚构意见或改问题名清零计数。
- **增量缓存与热修**：HTML 渲染与 Visual QA 使用 `--deck ... --incremental`；交付后局部改字/换图/调间距优先用 `hotfix_slide.py --src slides/ --out deck.pptx --pages <改动页码>`，禁止对未改动页重复全量质检。
- **高级增强标记**：HTML 卡片标 `data-anim="auto|1|2|3"`，细线标 `data-arrow="end|start|both"`，内联小图标标 `data-icon`（247 个线性 SVG 图标在 `assets/icons/index.json`，用 `icon_helper.py search/color` 检索着色）；`build_deck.py --animate executive|storytelling|minimal` 注入原生 OOXML 动画；`--safe-font` 导出微软雅黑外发版。
- **分层测试**：脚本改动先跑轻量单元测试，涉及导出再跑代表页，收尾做一次集成回归，无新改动不重复跑全量。
