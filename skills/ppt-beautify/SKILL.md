---
name: ppt-beautify
description: 美化已有 PPT、PPTX、幻灯片或演示文稿，保留原文、数字、页序、备注和图片像素，只重排版式并缩放原图。用户说“美化这份 PPT”“优化现有幻灯片”“排版太乱”时使用；执行时委托 meiyao-ppt 核心并以 task_type=beautify 运行。
argument-hint: "<PPTX 路径或附件> [美化方向]"
---
# PPT 美化

调用 `meiyao-ppt` 技能作为唯一执行核心，并明确设置 `task_type=beautify`。不要另起一套排版、渲染或验收流程。

- 输入必须是已有 PPT/PPTX；先确认文件路径或附件，再读取对象清单与页面截图。
- 保留文字、数字、表格单元格、图片像素、页序和备注；位置、尺寸、容器、裁切、对齐和阅读层级属于可调整版面。
- 每张原图都要记录角色、目标矩形和调整原因；不得因为“保留内容”而锁死原图大小。
- 用户选定模板时，先运行 `template_selector.py choose <模板ID> --deck decks/<slug> --task-type beautify`；高保真复刻优先使用 `template_clone_fill.py inspect/build --deck decks/<slug>`（OOXML 无损深拷贝原页并原地回填文字/原图），仅在模板缺少对应页型时再走 `pptx_template.py` + `check_template.py`；不得把模板降级成风格参考。
- 沿用核心的视觉入口、代表页、真实 PPTX 验证和质量门禁；模板模式不默认运行 `reference_map.py`，只有缺页型或用户明确要求时才补充参考。
- 现状盘点后必须询问是否需要新增生成图片，并给出封面、目录、章节页、结束页等范围建议；用 `project_decisions.py image-policy` 记录。新增图片只用于用户授权页面，不替换或修改原图像素。
- 若 `meiyao-ppt` 核心不可用，停止并说明需要先安装或启用该技能。
