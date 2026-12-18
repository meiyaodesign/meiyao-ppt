---
name: ppt-generate
description: 从 Word、PDF、Markdown、主题或素材生成可编辑 PPTX，包含大纲、版式、配图与原生图表。用户说“做一份 PPT”“把资料生成演示文稿”“生成汇报”时使用；执行时委托 meiyao-ppt 核心并以 task_type=generate 运行。
argument-hint: "<资料路径或主题> [受众与用途]"
---
# PPT 生成

调用 `meiyao-ppt` 技能作为唯一执行核心，并明确设置 `task_type=generate`。不要另起一套内容摄取、设计或构建流程。

- 严格遵循核心红线 1（先选入口、无料不设问）：未收到资料或主题前不提前追问受众、页数或生图；拿到材料后在大纲草案中给出合理的默认设定（受众/深度/页数/改写权限）与图片策略 A/B/C，打包完成第 1 次确认。
- 稳定生产默认优先从内置 36 套商用模板中按行业/色系智能匹配或沿用用户所选模板，运行 `template_selector.py choose <模板ID> --deck decks/<slug> --task-type generate`，并优先使用 `recolor_template.py`（按需一键换色）+ `template_clone_fill.py` 原页克隆；仅用户明确不套模板时走 `ds_run.py`（`lite` 路线）或单张选型墙风格锚点 + `layout-recipes.md`（`full` 创意路线）。
- 沿用核心的 2 次用户确认（大纲+生图策略 → 代表页实机图）与质量门禁；模板模式与 `lite` 路线不跑 `reference_map.py`。
- 大纲确认后必须询问是否生图及页面范围，用 `project_decisions.py image-policy` 记录；代表页与图片样张确认前不批量出稿。
- 交付原生可编辑 PPTX；文字、卡片、表格、图表和页面底色保持可编辑。
- 若 `meiyao-ppt` 核心不可用，停止并说明需要先安装或启用该技能。
