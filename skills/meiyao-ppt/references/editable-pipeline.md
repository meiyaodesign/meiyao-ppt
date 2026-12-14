# 全可编辑交付管线

硬规定（不可协商）：**默认原生可编辑，授权栅格化例外逐项记录**。文字、卡片/面板/色块、线条、边框、页面底色、表格、图表默认在 PowerPoint 中直接选中、移动、改色、改字；照片、产品图、3D 渲染、logo、截图证据作为独立图片。只有用户明确授权的 `raster` 内容块可以转成 PNG，并在 `editable.md/json` 与交付说明中逐项列出。图表还必须能在 PowerPoint 中编辑数据，不能只由形状拼成。

底图的唯一合法用途是**页面背景层**：渐变底、网格、光效、纹理、满版照片。**内容模块的底**（卡片、面板、胶囊、色块、分割线、边框、图标框、表格底）一律不得与背景烧在一起——这类元素被烧进底图后无法移动和改色，等于交付不合格。

`build_deck.py` 默认按本管线构建；`--legacy-plate` 的旧底板模式只用于排错，不得作为交付物。

## 一页由哪些对象组成

| 层 | 来源 | PPT 里的对象 |
| --- | --- | --- |
| 背景层 | 页面底色、`[data-bg]`、`.grid/.glow/.bg/.noise/.texture` | 原生纯色/渐变填充；或一张只含背景的底图，走 slide background |
| 内容色块 | 卡片、面板、胶囊、分隔线、边框等 | 自动转原生形状（矩形/圆角/椭圆/直线） |
| 图片素材 | `<img>` | 每张独立 picture，可替换、可裁剪 |
| 表格/图表 | `[data-native]` + `__native` JSON | 原生 table / chart |
| 文字 | 叶子文字块 | 原生文本框 |
| 装饰性文字 | 水印、竖排字 | 文本框；纯装饰可加 `data-no-text` 跳过 |

层序按 DOM 顺序；文字始终在最上。

## HTML 约定

- 背景装饰层加 `data-bg`，或使用 `grid / glow / bg / noise / texture` 类名。**内容模块不要加 `data-bg`**，否则会被当成背景烧进底图。
- 内容模块照常写 CSS：`background`、`border`、`border-radius`、`linear-gradient`、`radial-gradient` 都会转成原生形状，不需要再写 `data-native-shape`。
- 内容图片用 `<img src="...">`。不要用 CSS `background-image` 承载内容图；内联 `<svg>` 不支持，改用 `<img src="*.svg">`（构建时自动转 PNG）。
- 页面背景层（`.stage` / `[data-bg]`）可以用任意 CSS（多层渐变、网格、光效都行），它整层进底图；内容模块的形状只支持纯色、单层线性、单层放射渐变，其他渐变会被询问转 PNG 或降级。
- 遮罩 `mask-image`、`clip-path`、`filter`、`backdrop-filter`、`mix-blend-mode`、阴影不转原生；承载内容或文字时会被降级，背景装饰层会直接忽略。需要效果就用描边、分区、独立形状替代。
- 渐变文字（`background-clip:text`）会输出为纯色强调色。
- 表格预览整块标 `data-native="table"`，图表标 `data-native="chart"`；否则会和原生对象叠字。
- 纯装饰文字（竖排水印等）可标 `data-no-text`，不进文本框。

## 构建

```bash
python3 build_deck.py --src slides --out deck.pptx \
  --editable-report build/editable.md \
  --editable-json build/editable.json \
  --text-source build/text-source.json --verify-text
```

- 图片路径失效会直接报错；内容模块使用 `background-image`、内联 `<svg>`、无法解析的多层/锥形渐变、遮罩/滤镜等，会触发“PNG 还是降级”的选择（见下一节）。
- `--legacy-plate` 生成旧的整页底板，只用于对比排错；交付前必须用默认严格模式重建。
- **代表页阶段就要导出真实 PPTX 并运行 `validate_representative.py`**，检查原生形状、表格、图表数据工作簿与编辑回写；无法原生还原的元素在这里确定 PNG 或降级。全量阶段只处理新出现的例外。

## 不能原生还原时：先问，再选 PNG 或降级

构建（默认 `--on-unsupported ask`）遇到无法 1:1 转原生的元素会停下来，退出码 2，并写出：

- `deck.fallback.md`：逐项清单（页、rid、类型、选择器、内容）；
- `deck.fallback.json`：待填策略模板。

不要自行决定。用提问工具把清单给用户，逐项选：

| 选择 | 结果 | 代价 |
| --- | --- | --- |
| `raster` | 该元素单独导出为透明 PNG，叠在原位置 | 外观保留；这一块不能再改字/改色 |
| `degrade` | 保持原生可编辑，丢掉效果 | 纯色、直角、去图标、去遮罩等 |

用户选后写入策略并重跑：

```bash
cat > build/fallback-policy.json <<'JSON'
{
  "12": "raster",
  "inline-svg": "degrade",
  "*": "degrade"
}
JSON
python3 build_deck.py --src slides --out deck.pptx \
  --fallback-policy build/fallback-policy.json \
  --editable-report build/editable.md --verify-text
```

- 键的优先级：`rid` → 选择器 → 类型 → `*`。
- 用户明确说“这些全部转图/全部降级”时，才可以用 `--on-unsupported raster` 或 `--on-unsupported degrade` 一次处理，并在 `feedback.md` 记录原话。
- `raster` 只截该元素本身（透明底、不带页面背景、不带其他模块），不是把整页做成底板。
- 转图后该元素内的文字不再进入 `verify_text` 的源，避免误报丢字；交付说明要写清哪些块已转图。
- 每次 DOM 改动都可能改变 `rid`；重新构建后要复核策略是否仍指向正确元素。


## 坐标系

| 量 | 值 |
| --- | --- |
| 画布 | 1600×900 CSS px，渲染时 device-scale-factor=2 → 3200×1800 |
| 幻灯片 | 默认 13.333×7.5 in（16:9），即 **120 px/in**；模板继承时按模板实际宽度算 `px/in` |
| 字号 | `pt = px × 72/120 = px × 0.6` |
| 字距 | OOXML `spc` 单位 1/100 pt：`spc = px × 0.6 × 100 = px × 60` |
| 位置 | 1 px = 7620 EMU |

## 原生形状的转换边界

- 支持：纯色填充、线性渐变、放射渐变、四边框、圆角、椭圆、水平/垂直细线、透明度。
- 不转：虚线、双线、阴影、发光、模糊、图片填充、任意多边形、旋转（按未旋转的包围盒换算）。
- 一个元素有多个可见面（例如外框 + 内底）会生成多个形状，层序按 DOM；重叠顺序与浏览器可能不同，重要页面要渲染对照。
- 圆角图片按矩形输出；需要圆角就在 PowerPoint 里用图片填充形状，或交付说明写清。
- 阴影会被丢弃。需要层次时用描边、底色差、留白或分区，而不是依赖阴影。

## 文本框规则（踩过的坑）

- **单行不能换行**：DOM 量出来的宽度就是文字本身的宽度，PowerPoint 字体度量稍宽就会把最后一个字挤下去。`wrapped=false` 时关闭 `word_wrap` 并把框向右加 40px；右对齐向左加、居中两侧各加 20px。
- **行距用 exact**：`line_spacing = Pt(lh × 0.6)`，不要用倍数，否则多行卡片高度对不上。
- **锚点用 middle**：单行时与浏览器半行距基本等价；用 top 会多出 ascent 空隙。
- **颜色透明度**PowerPoint 用 `a:srgbClr` + `a:alpha`。
- **渐变文字**：一律给纯色强调色（默认 #1E62FF）。
- **超大浅色水印**（≥150px、alpha<0.12）：底层字重 900 → PPTX 700，alpha ×1.25 补回。
- **字体族名**：macOS 注册名是 `阿里巴巴普惠体 3.0`；写错会整份掉字体。`APHT Black/Heavy` 用 `bold=True` 会落到 85 Bold，不是 115 Black。
- **flex/grid 会拆框**：一个 chip 里两个 span 会被拆成两个文本框；要整句可编辑就改成单行文本 + `white-space:nowrap`。
- **flex 行里的裸文字**：探针会单独测量裸文本节点，回归用例在 `tests/fixtures/deck/01.html`。
- **CSS margin 不会进 PPT**：需要间距就写进文字（`&nbsp;`）或改成 flex + gap。

## 图片素材

- `<img>` 按 DOM 位置逐张插入，支持 `object-fit: fill / contain / cover`；`cover` 用裁剪实现。
- SVG 文件自动转 PNG（Chrome 渲染，缓存在 `_cache/`）。
- 白色背景产品图先用 `cutout.py` 洗背景再插入；不要靠底板遮罩。
- `mix-blend-mode` 不会进 PPT；需要混合就提前在图片里合成好。

## 模板 / 母版继承

`build_deck.py --template brand.pptx --layout "内页"`：

1. 打开客户模板，删除示例页；母版/版式/主题/媒体不动；
2. 选版，删除版式上铺满全屏的纯色遮挡矩形；
3. 每页 `add_slide(layout)`，清掉复制过来的空占位符；
4. 背景层底图放进 **slide background**（`p:bg`），不是整页图片——版式的 logo/页脚在底图之上；
5. 内容色块、图片、原生表格/图表、文本框照常叠在上面。

注意：

- 页面底色会覆盖模板自带背景；需要保留母版背景时，不要把 `.stage` 背景设成不透明，交给模板。
- 版式 logo 与 HTML logo 重复时，`--skip-class brand,logo` 跳过 HTML 里的。
- 画布比例必须和模板一致；`--size` 按模板设，否则整体拉伸。
- 模板可能不是 13.333in 宽；`px_per_in = 画布宽 / 模板宽(in)`。

### 严格模板模式（仅 36 套内置模板）

- `pptx_template.py` 提取主题和页面直接视觉，并扫描**全部模板页**的文字槽、图片、形状、表格/图表位置，生成 `template.json`、`template.css`、`template-lock.json` 和 `template/assets/`。
- `map_template_pages.py` 逐页匹配 plan 与模板页；不是所有页套一个代表页。槽位不足标记 `needs-custom`，必须重新映射、改 plan 或手工设计。
- `render_plan.py --template` 使用逐页骨架，装饰形状转原生元素、图片独立引用、文字按槽位填入；模板模式不回退通用 preset。
- `build_deck.py --template-lock` 校验源文件 SHA256、锁定版式、page-map 和每页 profile/槽位标记；不一致直接拒绝。
- `check_template.py` 校验 CSS、主题、母版、版式、页数、逐页映射与素材复用；`7-spec` 要求代表页报告通过，`9-accept` / `10-deliver` 要求绑定最终 `slides/` 与交付 PPTX 哈希的 `--final` 报告通过。
- 代表页只验证典型页型和高风险转换，不决定其他页排版；最终仍需模板参考页与输出页并排目检。
- 外部模板与普通参考不启用严格模式，保持灵活借鉴。

### 模板图片重用 / 重做

- 模板选定后单独记录图片策略；大纲阶段的“是否插图”不等于生成授权。
- 生成图片时先出 1 张最高风险代表页样张，确认主体位置、裁切、留白、色调与版式关系后才批量生成；`image-policy.json` 的 `batch_generation_allowed` 控制批量门禁。
- 不生成新图片时，用 `template_assets.py` 提取模板图片，按 `manifest.json` 的 `reusable` 与 `role` 分配到已确认页码；只把 `reusable: true` 的图片作为内容素材。
- 生成新图片时，以确认内容和模板视觉为参考重新制作；原模板图不原样冒充本项目素材。
- 模板图片可以是独立 picture，但不得把标题、正文、数据、logo、按钮或内容模块底烧进图片；关键信息继续走原生对象。
- 沿用模板图片时，`image-policy.md` 必须带版权、品牌适配与替换提醒，并进入交付说明。

## 校验

0. **先 lint**：`python3 scripts/lint_pages.py "slides/*.html" --out build/lint --shot`
   查越界、文字相撞、文字压图、末行孤字。有 error 不要往下走。
0.5 **构建审计**：看 `build/editable.md`
   每页文本/原生形状/图片/表格数量；确认内容模块没有进底图；降级项是否可接受。
0.6 **结构检查**：`inspect_deck.py deck.pptx --strict --md build/inspect.md`
   检查越界框、文本框、原生表格/图表、字体、备注覆盖。
0.7 **丢字校验**：`verify_text.py deck.pptx --source build/text-source.json --strict`
   缺失必须回 HTML 修，不要补隐形文本框。
0.8 **真实渲染（可选）**：`real_render.py`（LibreOffice）、`wps_render.py`、`powerpoint_render.py`。
1. **人工可编辑验收**：在 PowerPoint 里选中卡片移动、改色；选中文本框改字；改表格单元格。确认页面背景图不含任何内容模块。
2. `preview_deck.py` 是浏览器代理，能抓错行/压字/越界，但不等于 PowerPoint。
3. PDF 只能当参考；`render_pdf.py` 才是可选文字 PDF。
4. 字体：`font_pack.py` 打包；不能装字体时 `font_fallback.py` 出替代版本。

## 常见故障

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 卡片在 PPT 里没有底色 | 元素被误标 `data-bg`，进了背景层 | 去掉 `data-bg`，重新构建 |
| 背景层出现卡片/色块 | 内容模块带了 `grid/glow/bg` 类名 | 改用背景专用类名或 `data-bg` 只给背景 |
| 图片缺一张 | 用了 CSS 背景图或内联 SVG | 改成独立 `<img>` |
| 渐变变成纯色 | 多层/锥形渐变被降级 | 改成单层线性/放射，或接受纯色 |
| 整页文字变小/变细 | 字体族名写错，整份 fallback | 改成 `阿里巴巴普惠体 3.0` |
| 某行末字掉行 | 单行框允许换行 | 已内置关闭 wrap + 40px padding |
| 标题和分割线距离变大 | PPTX 大字基线偏移 | 整体下移 8–12px 后重出 |
| pptx 打不开 | 某页资源缺失 | 检查图片路径、Chrome 路径与 `--allow-file-access-from-files` |

## 回归

```bash
python3 tests/test_pipeline.py
python3 tests/test_editable_mode.py
```

`test_pipeline.py` 覆盖页数、文本框、flex 标签、关键文案、备注、单行不换行、缓存命中、lint 放行干净页并抓住坏页。`test_editable_mode.py` 覆盖“先询问 → 选降级/转 PNG”的流程。改探针或形状转换后必须跑。

## 旧底板模式（仅排错）

`--legacy-plate` 仍可把整页（含卡片、色块）截成一张底板，用于和历史版本对照。它违反交付硬约束，不能交付。不要把它的产物混进正式文件。
