---
name: ppt-generate
description: 从 Word、PDF、Markdown、主题或素材生成可编辑 PPTX，包含大纲、版式、配图与原生图表。用户说“做一份 PPT”“把资料生成演示文稿”“生成汇报”时使用；执行时委托 meiyao-ppt 核心并以 task_type=generate 运行。
argument-hint: "<资料路径或主题> [受众与用途]"
---
# PPT 生成

调用 `meiyao-ppt` 技能作为唯一执行核心，并明确设置 `task_type=generate`。不要另起一套内容摄取、设计或构建流程。

- 先确认资料范围、重点、受众、用途、讲解深度、页数目标和改写权限。
- 用户选定模板时，先运行 `template_selector.py choose <模板ID> --deck decks/<slug> --task-type generate`；高保真复刻优先使用 `template_clone_fill.py inspect/build --deck decks/<slug>`（OOXML 无损深拷贝原页并原地回填文字/图片），仅在模板缺少对应页型时再走 `pptx_template.py` + `check_template.py`；不得把模板降级成风格参考。
- 沿用核心的视觉入口选择、逐页大纲、代表页确认和质量门禁；模板模式不默认运行 `reference_map.py`。
- 大纲确认后必须询问是否生图及页面范围，用 `project_decisions.py image-policy` 记录；代表页与图片样张确认前不批量出稿。
- 交付原生可编辑 PPTX；文字、卡片、表格、图表和页面底色保持可编辑。
- 若 `meiyao-ppt` 核心不可用，停止并说明需要先安装或启用该技能。
