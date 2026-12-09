# 当前流程入口

当前规则以 `SKILL.md` 为准；决策、修订与测试见 `references/workflow-operations.md`，构建见 `references/pipeline-operations.md`，宿主工具见 `references/platform-adapters.md`。下列历史示例仅供查参数，旧平台名、模板限制和确认顺序不覆盖上述规则。

# meiyao-ppt 使用说明

版本：2026-11-24  
适用：Qoder Desktop / Claude Code / Codex / Cursor（macOS / Windows / Linux）  
Windows：见 [INSTALL-WINDOWS.md](INSTALL-WINDOWS.md)

这是一个「内容先行 + 默认原生可编辑」的 PPT skill：先读素材，摄取后确认重点/受众/用途/深度，再划分表达单元、初步分页、判断容量；逐页大纲确认是否插图。模板浏览是可选设计入口，选定后锁一版；图片先出样张，代表页实际导出 PPTX 验证原生能力与图表数据可编辑，确认后才批量生图和全量生产。文字、形状、表格、图表默认原生可编辑，照片与截图作为独立图片，经用户授权的栅格化例外逐项记录；底图只承载页面背景层。

## 1. 包内容

```
meiyao-ppt/
  SKILL.md                     skill 主流程与命令
  USAGE.md                     本文件（中文使用说明）
  README.md                    简短入口
  requirements.txt             Python 依赖
  scripts/                     摄取、分页、渲染、构建、校验脚本
  assets/
    starters/                  light / dark 起始页
    styles/                    10 套 preset：L1-L6 / D1-D4
    layouts/                   时间线、矩阵、路线图、漏斗等版式
    icons/                     线性图标
    reference-patterns.json    63 个页型图案
    reference-library/         按用户整理的页型分类存放参考图
    templates/                 36 套 PPTX、真实封面与离线模板选择器
  references/                  流程与版式规则文档
  tests/                       回归测试与 fixture
```

分享包**不包含** `decks/` 里的任何客户项目、成品或素材。字体随包附带在 `assets/fonts/`，仅限 skill 自用，不要再单独分发。

Windows 用户另见 [INSTALL-WINDOWS.md](INSTALL-WINDOWS.md)（PowerShell 安装、字体、PDF、排错）。

## 2. 安装

### 2.1 放到 agent 的 skills 目录

Qoder Desktop：

```bash
mkdir -p ~/.qoder-cn/skills
cp -R meiyao-ppt ~/.qoder-cn/skills/
```

Claude Code：

```bash
mkdir -p ~/.claude/skills
cp -R meiyao-ppt ~/.claude/skills/
```

其他 agent：放进它读取 `SKILL.md` 的 skills 目录即可。**脚本不依赖 Qoder 专有工具**，任何能执行 shell、读写文件、看图的 agent 都能用。

确认目录结构：

```bash
ls ~/.gemini/config/plugins/meiyao-ppt/skills/meiyao-ppt/SKILL.md
```

重启 agent，或输入 `/meiyao-ppt` 看是否出现。

> 下文命令里的 `$SKILL` 指 skill 根目录。PowerShell 用 `$env:SKILL`，或直接把 `$SKILL` 换成实际路径。

### 2.2 安装 Python 依赖

```bash
cd ~/.gemini/config/plugins/meiyao-ppt/skills/meiyao-ppt
python3 -m pip install -r requirements.txt
```

核心依赖：`python-pptx`、`Pillow`、`lxml`、`fontTools`。  
PDF 摄取：`pypdfium2`（推荐，跨平台）、`pymupdf`（可选，更快）或 `pdfplumber`。  
可选：`openpyxl`（Excel 摄取）、`pdfplumber`（PDF 表格结构）。

Windows PowerShell：

```powershell
cd $env:USERPROFILE\.qoder-cn\skills\meiyao-ppt
python -m pip install -r requirements.txt
```

### 2.3 字体

这个 skill 默认使用：

- 阿里巴巴普惠体 3.0（Black / Heavy / Bold / Regular）
- D-DIN-PRO（Heavy / Medium / Regular）
- Montserrat（Black / Regular）

**分享包已自带** starter 需要的 7 个字体文件，放在 `assets/fonts/`；脚本优先使用它们，
所以 Windows 不装字体也能直接跑。

字体目录按平台自动探测：

- macOS：`~/Library/Fonts`
- Windows：`%LOCALAPPDATA%\Microsoft\Windows\Fonts`（安装字体时自动放这里）
- Linux：`~/.local/share/fonts`
- `assets/fonts/`（随包自带，优先级最高）

Windows 安装字体：双击 `.ttf/.otf` →「安装」，或右键 →「为所有用户安装」。

如果字体已安装但页面仍掉字体，运行一次：

```bash
python3 scripts/fix_font_paths.py
```

它会把 starter/layout 里的 `@font-face` 路径改成当前机器实际找到的字体路径；找不到的字体会列出来并给出安装提示。正常生成时 `apply_style.py` / `render_plan.py` 也会自动改写。

Windows 没有这几套商业字体时，用跨平台替代：

```bash
python3 scripts/font_fallback.py decks/demo/slides --out decks/demo/slides-fallback
# 中文 -> Microsoft YaHei，西文 -> Arial（macOS 会自动选 PingFang SC）
```

**字体不会随 PPTX 走**：这几套字体授权为 `fsType=4`，不能合法嵌入可编辑 PPTX。交付时用 `font_pack.py` 打字体包，或让对方用 `font_fallback.py` 生成替代字体版本。

### 2.4 环境自检

```bash
cd ~/.gemini/config/plugins/meiyao-ppt/skills/meiyao-ppt
python3 scripts/doctor.py --strict
```

必须通过：

- Python + `python-pptx` + `Pillow` + `lxml`
- Chrome / Chromium / Edge（Windows 自动找 Chrome 或 Edge；也可设 `MEIYAO_CHROME`）
- 字体文件
- 随包分类参考库 `assets/reference-library/`

建议安装：

- LibreOffice：真实渲染回归（`real_render.py`），Windows 默认装到 `C:\Program Files\LibreOffice`
- PDF 后端：`pypdfium2` 或 `pymupdf`
- macOS 可选 Swift：Vision 本地图片索引（Windows 跳过，不影响主流程）
- PowerPoint / WPS：最终兼容性确认

## 3. 在 Qoder 里怎么用

### 3.1 需要选模板时，在 Qoder 会话内浏览

模板浏览是可选入口；单页内页优先按比较、流程、数据等页型找参考。需要浏览时，Qoder Desktop 优先走 Canvas，不弹网页。代理先调用 `get_canvas_directories`，再生成 Canvas：

```bash
python3 "$SKILL/scripts/template_selector.py" canvas \
  --out "<artifactDirectory>" --deck decks/demo
```

Canvas 内嵌配置数量的真实封面，支持分类、搜索、选中和“自定义方向”。平台名、套数与路径集中在 `assets/templates/config.json`。用户点击“使用此模板”后，选择会回填聊天；代理用以下命令写入项目：

```bash
python3 "$SKILL/scripts/template_selector.py" choose t10 --deck decks/demo
# 自定义方向用 custom；大纲后先自动检索内置参考库并完成审阅
```

模板模式会记录 `workflow=one-version` 和 `skip_direction_comparison=true`，后续不再比较三套方向。Canvas 不可用时，先用原生问答按分类给候选；用户明确要求看真实封面时，才使用浏览器回退：

```bash
python3 "$SKILL/scripts/template_selector.py" open
python3 "$SKILL/scripts/template_selector.py" record ~/Downloads/template-selection.json \
  --deck decks/demo
```

模板只固定视觉语言与母版，不免除图片策略与样张确认，也不免除默认原生可编辑和授权栅格化例外记录。构建时使用：

```bash
python3 "$SKILL/scripts/build_deck.py" \
  --template "$SKILL/assets/templates/decks/<选中的模板.pptx>" \
  --layout "<选择结果中的推荐版式>" \
  --src decks/demo/slides --out decks/demo/demo.pptx \
  --editable-report decks/demo/build/editable.md \
  --editable-json decks/demo/build/editable.json --verify-text
```

模板原有示例页会被删除，母版、主题、logo 和页脚保留；内容模块仍按严格模式转成原生可编辑对象。

**严格模式只用于这 36 套内置模板；外部模板与普通参考保持灵活借鉴。** `design_directions.py --template-selection` 会自动生成 `template/template.json`、`template/template.css`、`template/template-lock.json` 和 `template/assets/`，提取整套页面库的文字槽、图片、形状、表格/图表位置。`map_template_pages.py` 先按页型分桶，再逐页把 plan 映射到最合适的模板页；槽位不足会标记 `needs-custom`，禁止静默回退通用版式。`render_plan.py --template` 使用逐页骨架，代表页只验证转换质量；`build_deck.py --template-lock` 校验模板锁，`check_template.py` 检查 CSS、映射、版式、主题、母版与素材链路。

代表页和最终全套还要运行 `template_diff.py`，对结构边缘、明暗与墨水覆盖评分，并绑定模板、源页、截图与参考图哈希；任何输入变化都会让旧报告失效。继承装饰用 `decor_plate.py` 重建，透明度、自定义路径与 preset 调整来自 DrawingML；渐变或图片填充等不支持项会明确记录并失败，不能手写猜测底图。

### 3.2 从 Word / PDF / 已有 PPT 开始

先把素材放进素材库：

```bash
mkdir -p ~/Documents/PPT素材
# 把图片、logo、参考截图放进去
```

然后在 Qoder 里直接说：

> 用 meiyao-ppt 把 `~/Desktop/2026公司介绍.docx` 做成 18 页公司介绍，风格偏红白企业画册，输出可编辑 PPTX。素材在 `~/Documents/PPT素材`。

skill 会按顺序做：

1. 读文档，先摄取事实、表格、图片与缺口；
2. 用原生选择题确认重点内容、受众、用途与讲解深度，写入 `intake-choices.json`；
3. 划分表达单元，写 `plan/expression-units.md`，再按表达单元初步分页；
4. 判断容量冲突；有冲突时试排最难页，并由用户选择加页、附录、授权精简或重划单元，写入 `capacity-check.json`；
5. 展示逐页大纲，一次确认“继续 / 调整”和“插图 / 不插图”；插图时确认页码，写入 `outline-approval.json`；
6. **模板浏览是可选入口**：需要时在 Qoder Canvas 内看真实封面，或使用外部模板 / 自定义方向；模板模式自动锁定一版到底；“不套模板、不指定参考”仍默认检索内置参考库；
7. 自定义/参考借鉴模式自动生成逐页参考短名单，实际打开原图并记录结构迁移；已有 PPT 美化先完成逐页现状盘点，并为每张原图记录目标尺寸、位置、裁切与原因；“不改变内容”不禁止移动和缩放原图；
8. 确认图片策略；生成时先出 1–3 张代表页样张，验证裁切、主体位置与留白，不生成时提取并沿用模板图片；
9. 代表页实际导出 PPTX，验证原生对象、图表数据可编辑、编辑回写与真实渲染；无法原生还原的元素在这里确定 PNG 或降级；
10. 用户在一次评审中确认代表页、图片样张和可编辑性；确认后才批量生图、锁规范并全量生产；
11. 跑内容、视觉、丢字、字体、无障碍与最终可编辑验收，交付。

**确认点按会改变结果的决定组织**：已授权项直接继承，大纲与插图一次确认，代表页与图片样张可一次确认；内部文件由代理维护，不把每个文件都变成一次打断。

### 3.3 用甲方模板 / 品牌母版

> 用 meiyao-ppt，以 `~/Desktop/客户模板.pptx` 为母版，套「内页」版式，内容用 `~/Desktop/汇报.docx`，输出可编辑 PPTX。

模板路径会：

- 保留母版 / 版式 / 主题 / logo / 页脚；
- 删除模板自带示例页；
- 清空空占位符；
- 页面背景层走 slide background，不盖住版式元素；内容模块仍是原生对象。

模板不是 16:9 时，构建要传对应画布：

```bash
--size 1440x1080   # 4:3
```

### 3.4 只有主题 / 提纲

> 用 meiyao-ppt 做一份 12 页「县域低空经济」汇报，受众是政府评审，稳重、数据多，输出 PPTX。

没有文档时，skill 会先写 `plan/script.md` 再转 `plan.json`，先过摄取选择和逐页大纲确认，再进入设计入口的「Canvas 内置模板 / 自定义方向」选择；自定义时才问三版 / 一版，模板选定后再单独确认是否生成图片。

## 4. 常用命令

以下命令都在 skill 根目录执行：

```bash
cd ~/.gemini/config/plugins/meiyao-ppt/skills/meiyao-ppt
export SKILL="$PWD"
```

### 4.1 摄取选择、表达单元、容量、大纲与可选模板

```bash
python3 $SKILL/scripts/project_decisions.py intake --deck decks/demo \
  --focus "度量规范框架" --audience "项目管理人员" \
  --purpose "规范宣贯培训" --depth "标准说明"

# 先写 plan/expression-units.md 和初步 plan/plan.json，再记录容量
python3 $SKILL/scripts/project_decisions.py capacity --deck decks/demo \
  --status clear --note "按表达单元初步分页后可读"

python3 $SKILL/scripts/project_decisions.py outline --deck decks/demo \
  --visuals yes --pages all --visuals-evidence "用户确认大纲并选择插图" --note "用户确认大纲"

# 需要选模板时才执行
python3 $SKILL/scripts/template_selector.py check
python3 $SKILL/scripts/template_selector.py canvas \
  --out "<artifactDirectory>" --deck decks/demo
python3 $SKILL/scripts/template_selector.py choose t10 --deck decks/demo
```

`canvas` 生成会话内选择器，`choose` 校验模板 ID、路径、推荐版式和“一版到底”语义后写入项目。网页回退仍可用：

```bash
python3 $SKILL/scripts/template_selector.py open
python3 $SKILL/scripts/template_selector.py record template-selection.json --deck decks/demo
```

模板图片提取与图片策略：

```bash
python3 $SKILL/scripts/template_assets.py \
  "$SKILL/assets/templates/decks/<选中的模板.pptx>" \
  --out decks/demo/template-assets

python3 $SKILL/scripts/project_decisions.py image-policy --deck decks/demo \
  --generate yes --pages all --tool "用户指定图像工具" --note "先出样张"

# 样张生成后记录候选，确认裁切/主体位置/留白后才允许批量
python3 $SKILL/scripts/project_decisions.py image-samples --deck decks/demo \
  --status candidate --pages 1,5 --path decks/demo/image-samples/01.png
python3 $SKILL/scripts/project_decisions.py image-samples --deck decks/demo \
  --status approved --pages 1,5 --path decks/demo/image-samples/01.png --layout-checked
```

代表页实际 PPTX 验证：

```bash
python3 $SKILL/scripts/build_deck.py --src decks/demo/representative \
  --out decks/demo/build/representative.pptx \
  --editable-report decks/demo/build/representative-editable.md \
  --editable-json decks/demo/build/representative-editable.json \
  --verify-text
python3 $SKILL/scripts/validate_representative.py \
  decks/demo/build/representative.pptx --src decks/demo/representative \
  --editable-json decks/demo/build/representative-editable.json

# 内置模板项目：渲染与构建必须带模板锁，并检查遵循度
python3 $SKILL/scripts/map_template_pages.py decks/demo/plan/plan.json \
  --template decks/demo/template/template.json
python3 $SKILL/scripts/render_plan.py decks/demo/plan/plan.json \
  --out decks/demo/representative --template decks/demo/template/template.json
python3 $SKILL/scripts/build_deck.py --src decks/demo/representative \
  --out decks/demo/build/representative.pptx \
  --template "$SKILL/assets/templates/decks/<选中的模板.pptx>" \
  --template-lock decks/demo/template/template-lock.json \
  --editable-report decks/demo/build/representative-editable.md \
  --editable-json decks/demo/build/representative-editable.json --verify-text
python3 $SKILL/scripts/check_template.py --deck decks/demo \
  --src decks/demo/representative --pptx decks/demo/build/representative.pptx \
  --visual-note "模板参考页与代表页并排目检的实际结论"

python3 $SKILL/scripts/project_decisions.py representative --deck decks/demo \
  --decision approve --note "用户确认代表页与样张" \
  --sample-decision approved --sample-pages 1,5 \
  --sample-path decks/demo/image-samples/01.png --layout-checked
```

### 4.2 读取 Word

```bash
python3 $SKILL/scripts/doc_ingest.py report.docx --out decks/demo/ingest
python3 $SKILL/scripts/plan_deck.py decks/demo/ingest/content.json --out decks/demo/plan
```

### 4.3 3 个设计方向（仅当用户选了“出三版”）

```bash
python3 $SKILL/scripts/design_directions.py \
  --plan decks/demo/plan/plan.json \
  --out decks/demo/directions \
  --presets l4,l2,d4 \
  --concepts "红白画册,纸感编辑部,红黑商务"
```

用户选“一版到底”时跳过本节，直接锁当前方向做全套。选定方向后，同时记录设计入口的图片生成选择：

```bash
python3 $SKILL/scripts/design_directions.py \
  --out decks/demo/directions --approve a --note "用户原话" \
  --image-choice generate --image-pages "all" \
  --image-note "深蓝科技；用户指定工具"
```

`--image-pages` 可写 `all` 或具体页码；选择生成后，先只生成代表页样张，确认 `image-samples.json` 后才批量生成。不生成图片时用 `--image-choice no-generate`，不需要 `--image-pages`；模板模式会记录“沿用模板图片”，并生成带版权与替换提醒的 `image-policy.md`。

选定内置模板后，不生成 A/B/C，直接记录模板与图片选择：

```bash
python3 $SKILL/scripts/design_directions.py \
  --template-selection decks/demo/template-selection.json \
  --note "用户选定克莱因蓝季度答卷" \
  --image-choice no-generate
```

### 4.4 逐页参考映射

```bash
python3 $SKILL/scripts/reference_index.py \
  "$SKILL/assets/reference-library" --out decks/demo/_refs

python3 $SKILL/scripts/reference_map.py \
  decks/demo/plan/plan.json \
  --index decks/demo/_refs/references.json \
  --tone light --out decks/demo/reference-map.md --strict

# 打开候选原图，逐页记录 used/gap 后写入审阅 JSON
python3 $SKILL/scripts/project_decisions.py reference-review \
  --deck decks/demo --review decks/demo/reference-review-input.json
```

`--index` 是额外索引，不替换随包分类库。短名单必须配合实际看图与迁移记录；渲染和构建会检查 `reference-map.json` 与 `reference-review.json`。

### 4.5 代表页 / 全量渲染

```bash
# 只渲代表页（方向锁定前）
python3 $SKILL/scripts/render_plan.py decks/demo/plan/plan.json \
  --out decks/demo/samples --style l4 --only 1,5,9

# 全量（方向和构图都锁定后）
python3 $SKILL/scripts/render_plan.py decks/demo/plan/plan.json \
  --out decks/demo/slides --style l4
```

### 4.6 生成 PPTX（默认原生可编辑）

```bash
python3 $SKILL/scripts/build_deck.py --src decks/demo/slides \
  --out decks/demo/公司介绍_原生可编辑.pptx \
  --title "公司介绍" \
  --editable-report decks/demo/build/editable.md \
  --editable-json decks/demo/build/editable.json --jobs 3 \
  --text-source decks/demo/build/text-source.json --verify-text
```

- 默认严格模式：页面背景层（渐变、网格、光效、纹理）可以进底图；文字、卡片、色块、线条、表格、图表默认原生，图表必须能编辑数据。
- 遇到无法原生还原的元素（遮罩、内联 SVG、复杂渐变、渐变文字、圆角图片、模块背景图），构建默认**停下来让你选**：该元素转独立 PNG，还是保持可编辑但降级。选择写入 `*.fallback.json`，用 `--fallback-policy` 重跑。
- 内容模块误标 `data-bg`、图片路径失效会直接拒绝；`--legacy-plate` 只用于排错，不能交付。
- `editable.md/json` 列出每页对象数量、授权转图块和降级项，交付说明要逐项写清栅格化例外。

带模板：

```bash
python3 $SKILL/scripts/build_deck.py --src decks/demo/slides \
  --out decks/demo/公司介绍_品牌母版.pptx \
  --template 客户模板.pptx --layout "内页" \
  --skip-class brand,logo \
  --editable-report decks/demo/build/editable.md \
  --editable-json decks/demo/build/editable.json \
  --text-source decks/demo/build/text-source.json --verify-text
```

### 4.7 验收

```bash
# 先看构建审计：内容色块有没有进底图、哪些块转成 PNG、哪些降级
cat decks/demo/build/editable.md

python3 $SKILL/scripts/inspect_deck.py decks/demo/公司介绍_可编辑.pptx \
  --json decks/demo/build/inspect.json --md decks/demo/build/inspect.md --strict

python3 $SKILL/scripts/verify_text.py decks/demo/公司介绍_可编辑.pptx \
  --source decks/demo/build/text-source.json --strict

python3 $SKILL/scripts/preview_deck.py decks/demo/公司介绍_可编辑.pptx \
  --out decks/demo/build/preview --contact
```

`verify_text` 报缺字时，回 HTML / `plan.json` 修源，不要补隐形文本框。`lint_pages.py` 会报序号列过宽、少量行的表格被拉得过高；按 `references/visual-design.md` 的表格规则改排版。最后在 PowerPoint 里实际点选卡片/色块确认能移动改色，选中文字确认能改字，表格能改单元格。

### 4.8 一键报告 / 门禁

```bash
python3 $SKILL/scripts/deck_report.py decks/demo
python3 $SKILL/scripts/gate.py decks/demo --all --mode standard
# 用户选了一版到底：
python3 $SKILL/scripts/gate.py decks/demo --all --mode standard --variants 1
# 有模板时自动识别 template-selection.json：
python3 $SKILL/scripts/gate.py decks/demo --all --mode standard --has-template
```

`gate.py` 会检查 `intake-choices.json`、`plan/expression-units.md`、`capacity-check.json`、`outline-approval.json`、`image-policy.json`；到 `7-spec` 还要求 `representative-validation.json` 状态为 `passed`、`representative-approval.json` 状态为 `approved`。模板项目自动识别 `template-selection.json`，跳过 A/B/C，但仍要求代表页验证与图片样张策略。quick 模式只跳过三套方向代表页，不跳过自动参考审阅、素材映射或其他质量门禁。

## 5. 风格与参考库

### 5.1 10 套 preset

| 代码 | 风格 | 适合 |
| --- | --- | --- |
| L1 | 亮蓝玻璃 | 汇报、投标、打印 |
| L2 | 纸感极简 | 品牌手册、文化类 |
| L3 | 浅灰数据 | 数据汇报、表格多 |
| L4 | 红白企业画册 | 公司介绍、集团汇报 |
| L5 | 绿能清新 | 新能源、ESG、智慧农业 |
| L6 | 深蓝科技 | AI、云计算、芯片 |
| D1 | 电影青蓝 | 发布会、大屏 |
| D2 | 石墨钢灰 | 工业、硬件 |
| D3 | 深空蓝 | 科技、数据 |
| D4 | 红黑商务 | 公司介绍、品牌手册 |

### 5.2 内置参考库

使用 [素材分类与检索](references/ppt-reference-library.md) 按页型查看参考图。逐页映射默认读取随包索引；自定义/参考借鉴模式必须完成自动短名单、实际看图和迁移记录，只有用户明确完全原创才可跳过。

### 5.3 视觉元素库

`assets/elements/index.json` 列出已验收的独立视觉元素。抽取新元素时按 `references/visual-elements-taxonomy.md` 创建素材清单。

## 6. 常见问题

**Chrome 找不到**  
确认 `/Applications/Google Chrome.app` 存在。装在别的路径时，改 `scripts/render_pages.py` 等脚本里的 `CHROME` 常量。

**字体不对 / 掉字体**  
先 `python3 scripts/fix_font_paths.py`，再确认字体在 `~/Library/Fonts`。交付时用 `font_pack.py` 或 `font_fallback.py`。

**LibreOffice 没装**  
`real_render.py` 会降级提示；`preview_deck.py` 仍可用，但它只是布局代理，不能替代 PowerPoint 原生打开。

**生成后文字被烧进图里**  
严格模式不会把文字放进底图；`verify_text.py` 会抓“看得见但没进 PPTX”的字。检查 HTML 是否被隐藏、文本节点是否在 `display:none` 容器里，或是否用了不支持的 CSS。

**卡片/色块在 PPT 里不能移动或改色**  
说明它进了底图。检查三处：是否用了 `--legacy-plate`（不能交付）；内容模块是否误标 `data-bg` 或 `grid/glow/bg` 类名；是否把模块做成了 `<img>` 或 CSS 背景图。改回普通元素 + 纯色/渐变填充，用默认严格模式重建。

**构建报 bg-image / inline-svg / gradient-unsupported 并退出码 2**  
这些元素无法 1:1 原生还原。构建会生成 `*.fallback.md` / `*.fallback.json`，逐项让你选：`raster`（单独转透明 PNG，外观保留但不可再改）或 `degrade`（保持可编辑，纯色/直角/去效果）。选择写入 JSON 后用 `--fallback-policy` 重跑。只有当用户说“全部转图/全部降级”时才用 `--on-unsupported raster|degrade`。

**构建提示 effect-dropped / gradient-text / rounded-image**  
这些是降级项：遮罩、阴影、滤镜、渐变文字、圆角图片不会原生还原。看 `build/editable.md`，要么改成描边/分区/纯色字，要么在交付说明里写清。

**模板 logo 叠了两层**  
页面 HTML 里也有 logo 时，构建加 `--skip-class brand,logo`。

**模板是 4:3**  
`--size 1440x1080`；画布比例必须和模板一致。

**PPTX 在 WPS 里错位**  
先跑 `wps_render.py`；WPS 对原生图表/表格的渲染和 PowerPoint 有差异，复杂图表建议用 PowerPoint 做最终确认。

**内页还是蓝底，封面却是红白**  
全量渲染没有应用已选 preset。跑 `render_plan.py --style l4`（不传时会读 `direction-approved.md`）。不要只改 accent：`--bg0/--bg1/--bg2` 和 `--ink` 也要一起换，否则背景仍是蓝玻璃。后处理脚本只替换 `#1E62FF` 不够，`__native` 里的 `1E62FF` 也要换。

**表格/卡片文字叠了两层**  
`data-native` 里的文字被又抓成了文本框。表格预览整块标 `data-native="table"`，用当前 `build_deck.py` 重建；纯装饰的竖排字/水印标 `data-no-text`。原生表格只应出现一次。

**参考索引命中太多**  
`reference_index.py` 是按目录分类、文件名和补充说明检索的，不是视觉模型。先筛选分类，再打开原图；不要一次把整库塞进一页。

**Windows 能用吗**  
可以。Chrome/Edge、字体目录、PDF 摄取、LibreOffice 路径都已做跨平台探测。Windows 上建议：

1. 装 Chrome 或 Edge（脚本会自动找）；
2. `pip install -r requirements.txt`，再 `pip install pypdfium2`；
3. 把字体装进 Windows 字体目录，或跑 `font_fallback.py` 用微软雅黑/Arial；
4. 跑 `python scripts/doctor.py --strict` 看缺什么；
5. 真实渲染用 LibreOffice（可选），没有也能生成和预览。

**Windows 上 `$SKILL` 不生效**  
PowerShell 用 `$env:SKILL`，或直接把命令里的 `$SKILL` 换成 skill 根目录的绝对路径。

## 7. 自检分享包

```bash
cd ~/.gemini/config/plugins/meiyao-ppt/skills/meiyao-ppt
python3 scripts/doctor.py --strict
python3 scripts/test_skill.py --level quick
```

日常自检以 `test_skill.py --level quick` 为准，覆盖入口门禁、自动参考、美化审计、版面质量、批准失效和模板模块。需要完整回归时再运行 `--level template`、`--level export`，或单独运行 `tests/test_ops_tools.py`、`tests/test_quality_tools.py`、`tests/test_intake_tools.py`；这些测试需要 Chrome、字体和实际渲染环境。

## 8. 参考库版权

- `assets/reference-library/` 里的参考图来自公开模板/用户提供的截图，仅用于研究版式结构、层级和信息关系；版权归原作者/品牌所有。
- 成品里的图片、logo、证书请换成你自有或已授权的素材。
- 参考库的 sidecar、页型图案和页序说明是文字总结，可以随 skill 一起分享；参考图本身按你的授权范围使用。

## 9. 使用边界

- 文档内容不会被悄悄改写；上屏句子来自原文或确认稿。
- 交付 PPT 默认原生可编辑：文字、形状、表格、图表与页面底色可编辑，照片/截图为独立图片；经用户授权的栅格化例外逐项记录。底图只承载页面背景层，内容模块的底不得烧进底图。`--legacy-plate` 产物不能交付。
- 图表必须能在 PowerPoint 中编辑数据；仅由形状拼成或缺少嵌入数据工作簿的图不算通过。
- 图表只支持条形/折线/堆叠/饼图；面积图、双轴未实现。
- 原生表格/图表是单个 shape，拆行拆列要在 PowerPoint 里做。
- 阴影、遮罩、滤镜、渐变文字、圆角图片会降级；需要 1:1 还原时改用原生可表达的手法。
- 图片型宣传册（几十个产品）会失控，先限定 3–5 个产品线。
- 最终仍要在目标机器用 PowerPoint / Keynote / WPS 打开确认；脚本不能替代人工验收。
