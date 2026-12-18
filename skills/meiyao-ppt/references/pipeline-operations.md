# 已选设计的实现、构建与检查

本文件只提供工具操作；设计、用户确认与代表页数量由入口 `SKILL.md` 决定。使用实际项目绝对路径替换示例。更多对象细节见 `editable-pipeline.md`，图表选型见 `chart-rules.md`。

## HTML 与编辑能力

每页一个可排序HTML文件，单个 `.stage`，默认1600×900。真实字体在浏览器中加载；图片可用项目相对路径。备注写入 `<meta name="notes" content="...">`，正文不要写到不可见元素里。

`build_deck.py` 默认走严格可编辑模式：页面背景层（`[data-bg]` / `grid / glow / bg / noise / texture`）截成底图或原生渐变，内容模块的卡片/色块/线条自动转原生形状，图片逐张插入，文字写为原生文本框。内容模块的底不得留在底图里，否则无法移动改色。旧整页底板只能用 `--legacy-plate` 排错，不得交付。

构建时 `--editable-report build/editable.md` 输出每页对象数量与降级项。生成任务默认移除模板嵌入字体以减小体积，需要随文件分发时加 `--embed-fonts`，需要跨机兼容微软雅黑时加 `--safe-font`；加 `--animate executive|storytelling|minimal` 可按 HTML `data-anim="auto|1|2|3"` 注入原生 OOXML 页面切换与语义进场动画；细线元素加 `data-arrow="end|start|both"` 可生成原生带箭头连接线；原生图表支持 `bar / column / line / stacked / pie / doughnut` 与 `point_colors` 单点高亮；`deliver_bundle.py` 可一键导出高颜动画版 PPTX、微软雅黑外发版 PPTX、高清 PDF 与演讲逐字稿。`--compress-media` 可按 2 倍版位优化生成任务照片，美化任务会自动忽略以保护原图像素。遇到无法原生还原的元素，构建默认退出码 2 并生成 `*.fallback.md/json`：先问用户选 `raster`（该元素单独转透明 PNG）还是 `degrade`（保持可编辑、丢效果），再用 `--fallback-policy` 重跑；不许默认静默降级。原生表格/图表使用 `__native` 契约，并将浏览器对应预览整块标 `data-native`，否则出现底图文字与原生对象叠字。新对象/探针改动要跑已有管线测试。无必要不要修改探针以迎合某张样例。

## 代表页渲染与实际 PPTX 验证

```bash
python3 $SKILL/scripts/render_pages.py 'decks/<slug>/representative/*.html' \
  --out decks/<slug>/build/shots --deck decks/<slug> --incremental
python3 $SKILL/scripts/lint_pages.py 'decks/<slug>/representative/*.html' \
  --out decks/<slug>/build/lint --shot
python3 $SKILL/scripts/visual_qa.py 'decks/<slug>/representative/*.html' \
  --out decks/<slug>/build/visual --json decks/<slug>/build/visual/report.json \
  --deck decks/<slug> --incremental --fail-on error
```

先看截图，再处理报告。文字盖住细节、误导连线、看不清的关键区域都可能不被lint捕捉。误报结合画面解释，不修改脚本屏蔽真实问题。代表页必须覆盖典型内容页和高风险页（复杂图表、关系图、特殊效果、图片裁切等）。

构图契约与机器评分见 [质量闭环](quality-loop.md)：

```bash
python3 $SKILL/scripts/quality_loop.py init-contract --deck decks/<slug>
# 补齐 plan/quality-contracts.json 后
python3 $SKILL/scripts/quality_loop.py score --deck decks/<slug> \
  --pages 'decks/<slug>/representative/*.html' \
  --visual-report decks/<slug>/build/visual/report.json
```

自动registry路线只渲需要验证的页：

```bash
python3 $SKILL/scripts/compose.py decks/<slug>/plan/plan.json \
  --out decks/<slug>/composition --require-reasoning
python3 $SKILL/scripts/render_plan.py decks/<slug>/composition/plan.composed.json \
  --out decks/<slug>/representative --only <页号> --style <preset>
```

自定义HTML不必经过registry。`render_plan.py` 只实现代码里存在的版式，不能替代理由中的所有设计动作。`full` 路线受管项目在自定义/参考借鉴模式下必须先通过 `reference-review.json` 门禁（`lite` 稳定生产路线直接复用已验证组件，默认豁免）；明确原创跳过也要来自用户授权。

## 代表页可编辑PPTX与丢字校验

```bash
python3 $SKILL/scripts/build_deck.py --src decks/<slug>/representative \
  --out decks/<slug>/build/representative.pptx \
  --editable-report decks/<slug>/build/representative-editable.md \
  --editable-json decks/<slug>/build/representative-editable.json \
  --verify-text --text-source decks/<slug>/build/representative-text.json

python3 $SKILL/scripts/validate_representative.py \
  decks/<slug>/build/representative.pptx \
  --src decks/<slug>/representative \
  --editable-report decks/<slug>/build/representative-editable.md \
  --editable-json decks/<slug>/build/representative-editable.json \
  --out-json decks/<slug>/build/representative-validation.json \
  --out-md decks/<slug>/build/representative-validation.md
```

`validate_representative.py` 检查真实PPTX页数、越界、原生表格/图表、图表嵌入数据工作簿、文字/形状/表格/图表编辑回写，以及LibreOffice真实渲染。没有LibreOffice时，用PowerPoint/Keynote实际打开并写入 `--manual-render-note`；浏览器代理预览不算真实渲染。`--verify-text` 只比较浏览器显示文字与PPTX文字，不证明内容等于用户原文，仍需核对block覆盖、表格与图片。

无法原生还原的元素要在代表页阶段确定 `raster` 或 `degrade`，写入 `fallback-policy.json` 后重建。用户确认代表页画面、图片样张和可编辑性后，运行 `project_decisions.py representative`；样张未批准时 `batch_generation_allowed=false`，不得批量生图。

标题换行、字间距和单行框余量可能在PPT中变化。不要用隐藏文本骗校验；修源HTML后重建。

## 全套与实际PPTX回归

只有方向与代表页已解决，才完成全套。重复执行构建和检查，传入完整 `slides/`：

```bash
python3 $SKILL/scripts/render_pages.py 'decks/<slug>/slides/*.html' \
  --out decks/<slug>/build/shots --deck decks/<slug> --incremental
python3 $SKILL/scripts/visual_qa.py 'decks/<slug>/slides/*.html' \
  --out decks/<slug>/build/visual --json decks/<slug>/build/visual/report.json \
  --deck decks/<slug> --incremental --fail-on error
python3 $SKILL/scripts/build_deck.py --src decks/<slug>/slides \
  --out decks/<slug>/全套_原生可编辑.pptx --verify-text \
  --editable-report decks/<slug>/build/editable.md \
  --editable-json decks/<slug>/build/editable.json \
  --text-source decks/<slug>/build/full-text.json
python3 $SKILL/scripts/inspect_deck.py decks/<slug>/全套_原生可编辑.pptx \
  --json decks/<slug>/build/inspect.json --strict
python3 $SKILL/scripts/check_fonts.py decks/<slug>/全套_可编辑.pptx \
  --out decks/<slug>/build/fonts
python3 $SKILL/scripts/real_render.py decks/<slug>/全套_可编辑.pptx \
  --out decks/<slug>/build/real
```

套用 PPTX 模板时，还必须对最终 `slides/` 与交付 PPTX 再运行一次全套遵循度检查；报告绑定源文件与 PPTX 哈希，任一变化都会使 `9-accept` / `10-deliver` 门禁失败：

```bash
python3 $SKILL/scripts/check_template.py --deck decks/<slug> \
  --src decks/<slug>/slides --pptx decks/<slug>/全套_原生可编辑.pptx \
  --final --visual-note "模板参考页与最终全套并排目检的实际结论"
python3 $SKILL/scripts/template_diff.py --deck decks/<slug> \
  --src decks/<slug>/slides --reference decks/<slug>/template/render/pages \
  --shots decks/<slug>/build/shots
python3 $SKILL/scripts/gate.py decks/<slug> --stage 10-deliver
```

运行前用对应脚本 `--help` 核对当前版本参数。LibreOffice实际渲染与浏览器原图有换行/字体差异时修源并仅重测受影响页面。缺少实际渲染后端则如实说明，不声称已完成PowerPoint实机验证。

`preview_deck.py` 仅为布局代理。需要文字可选PDF时用 `render_pdf.py`，`render_pages.py --pdf` 是位图预览。

## 严格模板执行

套用内置或外部 PPTX 模板时，优先使用 **`template_clone_fill.py`** 在原模板 OOXML 上直接深拷贝与原地回填（含换主色调与换背景图“模板换肤”）：

```bash
# 1. 查看每页文本槽、图片/全屏背景槽与主题色/硬编码主色
python3 "$SKILL/scripts/template_clone_fill.py" inspect brand.pptx --out decks/<slug>/template/slots.json
# 2. 原地克隆回填并换肤（fill-spec.json 支持 theme_colors / color_map / background_image / replace_images_by_sha1）
python3 "$SKILL/scripts/template_clone_fill.py" build brand.pptx \
  --spec decks/<slug>/template/fill-spec.json \
  --out decks/<slug>/全套_原生可编辑.pptx --deck decks/<slug> --animate morph
```

- `fill-spec.json` 顶层支持：`"theme_colors": {"accent1": "#FF6A1A", "accent2": "#C8341C"}`（自动联动改写全部 `theme*.xml` 与匹配的硬编码 `srgbClr`）、`"color_map": {"#1ABE67": "#FF6A1A"}`（补充替换页面/图表内剩余硬编码主色）、`"background_image": "assets/bg-texture.jpg"`（全局替换所有全屏背景图并自动按居中裁切防拉伸，单页可在 `slides[]` 里用 `"background_image"` 覆盖）及 `"replace_images_by_sha1"`。
- **混编定制页（模板缺页型时严禁强行硬塞）**：若 20 页中有少数页（默认 ≤ 40%，如架构图、8 格能力矩阵、大驾驶舱截图、双轴图表）在原模板中找不到匹配页型，先用 HTML 沿用同一套模板的底图、页眉/页脚、主色调与字体精排并由 `build_deck.py` 导出成 `build/custom-pages.pptx`，再在 `fill-spec.json` 的 `slides[]` 对应位置写 `{"external_slide": {"pptx": "build/custom-pages.pptx", "slide": 1}, "reason": "模板缺架构图页型"}`，即可将该原生可编辑页（含原生图表与嵌入 Excel 工作簿）无缝并入克隆稿并统一施加 `--animate morph`。
- **HTML 模板路线单页保壳自绘（`template-custom`）**：走 `pptx_template.py` + HTML 重建路线时，遇到弱匹配或模板缺页型的少数页，切勿强塞错位槽位；在 `plan.json` 给该页写 `"template_custom": true`、`"template_custom_reason": "..."`（可选 `"template_shell_slide": N`），重跑 `map_template_pages.py`，并在对应 HTML 的 `.stage` 上加 `data-template-custom="true"`（保留 `<meta name="template-profile">` 与 `template.css`）。`build_deck.py`、`check_template.py` 与 `template_diff.py` 会自动放行旧槽位坐标与原页像素比对，但继续严检模板 CSS、主题色（支持 `--theme-override`）、字体、锁定母版与占比上限（≤ 40%）。

套用内置或外部 PPTX 模板（HTML 重建路线）都从代表页开始应用与检查。外部模板先记录：

```bash
python3 "$SKILL/scripts/template_selector.py" external /absolute/brand.pptx \
  --deck decks/<slug> --note "用户指定套用此模板"
```

首先按平台适配文件选择内置或外部模板，再读内容编大纲；具体页面映射在大纲确认后执行。视觉选择时可用 `design_directions.py --template-selection ... --note ...` 记录入口；读完内容并确认大纲后再加 `--image-choice no-generate|generate` 落实图片策略，随后执行：

```bash
python3 $SKILL/scripts/pptx_template.py brand.pptx --out decks/<slug>/template
python3 $SKILL/scripts/map_template_pages.py decks/<slug>/plan/plan.json \
  --template decks/<slug>/template/template.json
python3 $SKILL/scripts/render_plan.py decks/<slug>/plan/plan.json \
  --out decks/<slug>/representative --template decks/<slug>/template/template.json
python3 $SKILL/scripts/build_deck.py --src decks/<slug>/representative \
  --out decks/<slug>/build/representative.pptx \
  --template brand.pptx --template-lock decks/<slug>/template/template-lock.json \
  --editable-report decks/<slug>/build/representative-editable.md \
  --editable-json decks/<slug>/build/representative-editable.json --verify-text
python3 $SKILL/scripts/check_template.py --deck decks/<slug> \
  --src decks/<slug>/representative --pptx decks/<slug>/build/representative.pptx \
  --visual-note "模板参考页与代表页并排目检的实际结论"
python3 $SKILL/scripts/template_diff.py --deck decks/<slug> \
  --src decks/<slug>/representative --reference decks/<slug>/template/render/pages \
  --shots decks/<slug>/build/shots --out-json decks/<slug>/build/template-diff-representative.json \
  --out-md decks/<slug>/build/template-diff-representative.md
```

`pptx_template.py` 提取主题色、页面直接配色、字体优先级、母版和**全部页面骨架**（文字槽、图片、形状、表格/图表位置），生成 `template.css`、`template-lock.json` 与 `template/assets/`。`map_template_pages.py` 逐页匹配 plan 与模板页；并列模块数量不同时，可按 [模块适配](template-module-adaptation.md) 保持源样式增减与重排。适配放不下或缺少原生对象位的 `needs-custom` 页仍须重新映射或手工设计。`render_plan.py` 在严格模板模式下使用逐页骨架并禁止通用 preset；`build_deck.py` 校验源文件哈希、锁定版式、page-map 和每页 profile/槽位标记，已选模板但漏传 `--template` 时直接拒绝构建；`check_template.py` 校验 CSS、主题、母版、页数、版式、逐页映射、模块适配记录与模板图片复用。`7-spec` 门禁要求代表页 `template-adherence.json` 为 `passed`，`9-accept` / `10-deliver` 还要求绑定最终源文件与交付 PPTX 哈希的 `final-template-adherence.json` 为 `passed`。套用外部 PPTX 时执行同样的槽位与模板链路检查；只借风格/参考图时走自由构图与容量检查，原样复刻额外锁定结构。

检查模板尺寸、主题、版式logo/页脚与占位符，避免页面再画一份相同logo。全屏母版遮罩与空占位符需要实际检查。4:3不能直接使用按1600×900写的几何；按模板尺寸重新设计并传 `--size`。

继承自母版/版式的装饰用 `decor_plate.py <模板.pptx> --slide N --out decks/<slug>/build/decor --png` 重建并核对 alpha、路径与自定义几何；脚本对渐变或图片填充等不支持项会明确记录并返回失败，不得手写猜测底图冒充模板装饰。

## 技术限制与故障

- 现有字体不一定可嵌入；接收端要有字体或使用验证后的替代字体，不承诺字体自动随文件走。
- 阴影、滤镜、遮罩、混合模式不会进 PPT；改用描边、分区、独立形状，或接受降级并写进交付说明。
- 页面背景可以用线性/放射渐变；多层渐变、锥形渐变会拒绝构建。内容模块不得使用背景图承载。
- 原文标点与自动编号需从摄取结果核对，不通过猜前缀重建文档顺序。
- 原图来源与局部裁切记录保留在项目中。底图只含页面背景层，不是素材的可编辑原文件。
- Chrome在沙箱中崩溃先诊断运行权限；网络生成图超时遵循对应图片skill，不自动重复付费请求。
- `gate.py` 核对标准目录产物、当前大纲绑定和批准状态；不决定审美或证明用户实际同意。

## 任务环境预检

```bash
python3 "$SKILL/scripts/doctor.py" --strict
python3 "$SKILL/scripts/doctor.py" --deck decks/<slug> \
  --template decks/<slug>/template/template.json --probe --strict
# 自定义页面用实际 font-family，可重复 --font
python3 "$SKILL/scripts/doctor.py" --deck decks/<slug> \
  --font "实际字体名" --probe --strict
```

报告在 `build/preflight.json`，实际浏览器/PPTX 字体样张在 `build/preflight/`。使用模板中实际文字字体，解析系统及包内字体名称；新字体或渲染引擎变化后缓存失效。自动报告 ready 后仍查看样张的中文、缺字、换行，特别是 LibreOffice 字体替代。

若 LibreOffice 不可用或替代异常，可用 PowerPoint/Keynote 实际打开相同样张验证，确认后传 `--manual-render-note "实际应用、字体和观察结果"`；未经实际观察不得填。无法解决字体问题时向用户呈现具体替代字体或效果取舍，不静默替换。新格式已确认大纲的管理项目在构建前要求预检 ready；独立底层转换脚本不要求人为创建大纲。

## 素材提取与图片样张

```bash
python3 "$SKILL/scripts/template_assets.py" /absolute/selected-template.pptx \
  --out decks/<slug>/template-assets
```

查看 manifest，只使用可复用且已获授权的素材；用提取目录作为 render_plan 的 `--media` 输入。图片样张与代表页批准的记录命令集中在 [workflow-operations.md](workflow-operations.md)。

## LibreOffice 与模板字体

缺失衬线字体用思源宋体，非衬线字体用 MiSans；保留已有原字体和原文字属性。主题引用（如 `+mj-ea`）须按所属母版的主题解析，不作为可安装字体名。字体合集须逐字重读取，不能因一个本地化名称失败而漏掉其余字体。

内置模板已经按此策略规范化。外部模板需要替换时，使用 `normalize_template_fonts.py INPUT.pptx --out PROJECT/template-normalized.pptx` 生成副本，再选择和提取该副本；它只修改字体声明及对应嵌入字体引用，不重建页面对象。未覆盖的专用字体由代理判断衬线类别后传入 `--policy`，不把未知字体伪报为已安装。

LibreOffice 导出使用 `real_render.py`：独立进程配置、明确字体配置、包含隐藏页，核对本次输出文件和总页数；字体配置变化后旧渲染缓存失效。字体预检检查实际页面的文字字体，不能只看 PDF 共享资源池。模板文件变更后重新提取主题、映射和预览，不复用旧模板哈希或旧批准。


## 模板回填验收

先用 `template_clone_fill.py inspect` 获取槽位，再用 `build ... --spec fill-spec.json --out <项目内文件.pptx> --deck <项目>`。`fill-spec.json` 使用 `slides`，与大纲 `plan.json` 的 `pages` 区分。文字可用唯一子串或 0 起始编号；有重名时只用编号。未匹配、重复指定、越界、缺图、无效表格或已知占位假文会阻断导出。需要清空一个指定文字槽位时显式写 `""`。原模板无改动文字位置列入 `unmodified_text_slots`，逐项确认是否保留。引擎回读实际 PPTX 的指定文字、图片、表格单元格及备注；成功后才替换旧文件。失败时查看 `build/final-template-adherence.json` 的 `error`，旧成品不代表本轮通过。

报告绑定当前模板、清单与 PPTX，三者需保留供本地验收。内容回读不证明版式、语义或视觉正确；仍需核对原始材料并真实渲染。旧版未记录回读结果的克隆报告须重新构建。
