---
name: meiyao-ppt
description: "用文档、素材、主题或既有 PPT 制作和修改可编辑中文/英文演示文稿。适用于保留原文、模板继承、产品宣传、汇报、方案、Word/PDF 转 PPT、已有 PPT 优化及成品评审。先选视觉入口，再读取内容组织大纲，验证代表页后完成全套；用户指定的图片工具优先。"
---

# meiyao-ppt

目标是内容准确、表达清楚、画面有秩序、符合用途。**技术检查不能证明设计合格；用户否定的页面不作为正例。**

## 制作模式与路线分流

执行路线（`稳定生产 lite` / `创意设计 full`）与制作深度（`quick / standard / deep`）独立，不按模型名称硬分流：

- **稳定生产（默认推荐）**：适用于常规汇报、产品介绍与方案，追求高稳定、统一画册水准（程序构建约 1 分钟，整体耗时视两轮确认节奏）。**默认优先走商用母版路线**（用户自选或按行业/色系从内置 36 套商用模板中智能匹配 1 套 → `recolor_template.py` 一键换色 → `template_clone_fill.py` 原页克隆，全套风格/封面/目录/对比/封底天生统一）；仅当用户明确要求“不套任何模板、纯程序速出”时，才走 `ds_run.py`（见 [lite-lane.md](references/lite-lane.md)，自动命中已验证 `gb-*` 黄金组件并按 [layout-recipes.md](references/layout-recipes.md) 防空壳/防撞脸）。用户只需 **2 次确认**（大纲+图片策略 → 代表页实机图）。
- **创意设计（走 `full` 路线）**：适用于不套固定模板、定制原创、复杂概念/视觉表达或已有 PPT 保真美化。采用 **「1 张选型墙大图定全局风格锚点 + [layout-recipes.md](references/layout-recipes.md) 文字布局配方控单页结构」**——用 `reference_sheets.py search` 只看 1 张 Top-12 选型墙锁死全套 Design Tokens，不再逐页翻散图库凑 30% 配额，细则见 [full-lane-details.md](references/full-lane-details.md)。
- **制作深度**：按 [workflow-profiles.md](references/workflow-profiles.md) 自动匹配 `quick / standard / deep`（默认 `standard`），只调整方向数与参考复用，不跳过确认与验证；方向比较按未解决的问题决定（一版或三版，不机械做三版）。

## 不可违背的 5 条红线

1. **先选入口、无料不设问**：工作台只传递视觉选择与制作模式（`稳定生产` / `创意设计`）。尚无材料或主题时，简短确认入口与模式并请用户上传资料或说明需求，不先问新建还是美化、受众、页数或生图，不提前写死任务。
2. **大纲与图片授权绑定 `page_id`**：确认大纲后逐页分配稳定 `page_id`，大纲审批、参考审阅与图片范围全部绑定该 ID；增删页或改页序须重新确认并重算映射。确认大纲本身不授权生图——新建与美化均须在大纲阶段明确图片策略（无答复时提供 A. 封面/章节/结束页生图（推荐，真实界面保留原图）；B. 仅封面和结束页；C. 全程不生图），记录 `visuals_evidence` 与 `image-policy`，不得推测。
3. **单张样张先行、获批后并发**：**图片样张和代表页均获确认后才能批量生图。** 首批只生成 **1 张最高风险页面**的样张（严禁提前生成未进代表页的章节/封底图）；获批后其余独立生图**必须在同一轮并发调用**，禁止串行等待。
4. **默认原生可编辑、验收看真实 PPTX**：文字、卡片、线条、表格、原生数据图表、页面底色均为原生对象；仅页面背景层允许底图，模块底板/胶囊/分割线不得烧入背景（内容模块不可标 `data-bg`）。无法原生还原时须在代表页阶段列清元素，按授权选 `raster` 或 `degrade`，严禁静默降级。浏览器截图不代替真实 PPTX 渲染。
5. **诚实汇报与尝试上限**：真实界面、地图、案例证据不得用生图冒充；同一问题同路径连续 2 轮无改善须换策略，自动修复最多 3 轮，仍阻塞则保留成果交用户取舍。用户取消或转做 skill 优化时立即停稿。

## 六步主干流程

1. **入口与边界**：从本文件目录确定 `SKILL`，项目放当前工作区 `decks/<slug>/`。按用户指令与文件用途判定 `generate` 或 `beautify`（不凭后缀），任务明确后写入 `design-entry.json`，维护 `brief.md` 与 `content-ledger.md`（内部 JSON 由代理维护，不逐项要用户审批）。对外入口仅「自由设计」和「套用模板」；未给模板的普通请求直接按自由设计起草，仅存实质歧义时追问。按需读 [platform-adapters.md](references/platform-adapters.md) 或 [interactive-media.md](references/interactive-media.md)（视频/3D/跳转/Morph）。
2. **读料、起草与第 1 次确认**：按 [intake.md](references/intake.md) 读完材料（美化直接跑 `ds_run.py --mode beautify --deck ... --stage intake`，一步产出原稿拼图、模板 Top-2 推荐页拼图与风险预判），先提炼表达单元再结合版式容量起草分页。保留原文时不删字、不改义、不把正文藏进备注。将**大纲草案 + 合理的默认设定（受众/深度/页数/改写权限）+ 图片策略 A/B/C** 打包呈现，一次性完成第 1 次用户确认。
3. **预检与针对性参考**：运行 `doctor.py --deck ... --probe --strict` 核对真实字体、浏览器与 PPTX 渲染路径。`稳定生产` 优先智能匹配/沿用商用模板（或纯程序 `lite` 路线直接复用 `gb-*` 组件，**不跑 `reference_map.py` / `reference-review.json`**）；`创意设计` 用 `reference_sheets.py search` **只看 1 张选型墙大图**锁死全局风格锚点与 Design Tokens，单页结构按 [layout-recipes.md](references/layout-recipes.md) 文字配方决策（细则见 [full-lane-details.md](references/full-lane-details.md)）。
4. **代表页实机渲染与第 2 次确认**：按风险选代表页（覆盖表格、原生图表、多图、卡片克隆等），通过 `--stage rep` 导出真实 PPTX 并生成外置真实页码拼图，**肉眼逐页核查真实渲染图**（必查 4 项：中文标题字重是否真正加粗无回退、卡片内部是否空洞 >35%、文字/表格是否溢出裁切、照片是否等比无压扁）。向用户展示真实渲染画面、1 张高风险生图样张与可编辑说明，完成第 2 次用户确认（未过 `--stage rep` 禁止交付）。
5. **批量生产与交付**：获批后并发完成剩余已授权生图，复用已验证策略生成全套 PPTX（默认 1600×900 / 16:9），终检全文、数字、图表数据工作簿与真实渲染。交付可编辑 PPTX 与可查看预览，诚实披露限制与例外，不把内部报告堆给用户。
6. **局部修订**：交付后收到反馈，局部改字/换图/调间距优先用 `hotfix_slide.py --src slides/ --out deck.pptx --pages <改动页码>` 增量热修；改结构/增删页回大纲确认；换整体视觉回代表页评审。

## 商用模板保真与提速铁律

- **原生真克隆第一**：套用内置或用户商用模板时，模板原生的悬浮阴影卡片、黑白对比块、数字水印、图标与弥散光晕底图是最高视觉权威——优先用 `template_clone_fill.py` 原页克隆（含卡片克隆扩展、中文重字重 `a:ea` 映射、照片 `cover` 裁剪）；严禁把模板卡片拆成裸文字，严禁给无描边阴影卡片强加 `1px` 灰边框。
- **确定性一键换色，禁止私建试错目录**：需要换模板主色/底图光晕色时，直接运行 `recolor_template.py <模板.pptx> --target-color "#XXXXXX" --out <换色模板.pptx>` 一次完成，严禁在项目内自建 `assets/bg-tests/` 或 `build/test-*.pptx` 反复试验。

## 公开主入口（常规任务只用以下 5 个入口，禁止自行拼装或 `--help` 探索底层脚本）

| 场景 | 公开主入口 | 详细文档 |
| --- | --- | --- |
| 稳定生产新建（默认） | `ds_run.py --deck ... --stage init\|rep\|full` | [lite-lane.md](references/lite-lane.md) |
| 已有 PPT 套模板锁原文美化 | `ds_run.py --mode beautify --deck ... --stage intake\|prep\|compose\|build\|rep\|check\|deliver` | [full-lane-details.md](references/full-lane-details.md) |
| 模板无损一键换色 | `recolor_template.py <tpl.pptx> --target-color "#HEX" --out <out.pptx>` | [full-lane-details.md](references/full-lane-details.md) |
| 交付后单页/局部热修 | `hotfix_slide.py --src ... --out ... --pages ...` | [workflow-operations.md](references/workflow-operations.md) |
| 打包交付 / 多宿主同步 | `deliver_bundle.py` / `sync_hosts.py` | [platform-adapters.md](references/platform-adapters.md) |

> 排查附录（仅在主入口报错指向具体底层模块时按需调用）：`template_clone_fill.py` · `redesign_audit.py` · `doctor.py` · `validate_representative.py` · `quality_loop.py` · `check_template.py` · `shell_compose.py` · `real_render.py` · `contact_sheet.py`（详见 [pipeline-operations.md](references/pipeline-operations.md)）。

按需参考：[layout-recipes.md](references/layout-recipes.md)（文字布局风格配方）· [checklist.md](references/checklist.md)（13 阶段速查）· [intake.md](references/intake.md)（文档/PDF/PPT 摄取）· [content-composition.md](references/content-composition.md)（内容推导构图）· [asset-taxonomy.md](references/asset-taxonomy.md) & [material-review.md](references/material-review.md)（素材编目与视觉复核）· [design-methods.md](references/design-methods.md)（设计方法迁移）· [template-module-adaptation.md](references/template-module-adaptation.md)（模块增减适配）· [full-lane-details.md](references/full-lane-details.md)（完整路线细则）。

`gate.py` 不替代审美判断和用户同意。唯一维护基线是反重力已安装插件，按 [platform-adapters.md](references/platform-adapters.md#版本维护) 单向同步。
