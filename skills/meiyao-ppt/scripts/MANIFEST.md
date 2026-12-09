# meiyao-ppt 脚本分层清单（MANIFEST）

`scripts/` 目录下脚本按使用频率分为 **核心主链路（12 个）** 与 **维护/扩展工具**，制作 PPT 时优先调用核心主链路脚本即可。

## 一、核心主链路（每次制作/美化高频调用）

| 阶段 | 脚本 | 用途 |
| :--- | :--- | :--- |
| 0. 预检 | `doctor.py` | 检查 Python/Chrome/LibreOffice/字体与素材库就绪状态 |
| 1. 决策 | `project_decisions.py` | 记录 `design-entry / intake / capacity / outline / image-policy / image-samples / reference-review / representative` |
| 1. 轻量初始化 | `quick_init.py` | 轻量介绍型任务一键完成 `design-entry + intake + capacity + quick` |
| 2. 模板选择与高保真克隆 | `template_selector.py` / `template_clone_fill.py` | 选定内置 36 套或外部模板；用 `template_clone_fill.py inspect/build` 实现 OOXML 100% 原页深拷贝与原地回填 |
| 3. 参考检索 | `reference_map.py` | 自动按页型与关系检索内置参考库短名单 |
| 4. 图标辅助 | `icon_helper.py` | 中英文检索 247 个共享 SVG 图标并按主题色着色导出 |
| 5. 渲染与质检 | `render_pages.py` / `lint_pages.py` / `visual_qa.py` | 浏览器渲染、越界/碰撞 lint 与视觉 QA |
| 6. 构建与一键质检 | `build_deck.py` / `quick_build.py` | 严格原生可编辑构建（支持 `--animate`、`--safe-font`、`data-anim`、`data-arrow`、`__native` 图表/表格）；`quick_build.py` 并行跑完 lint+QA+构建+严格检查 |
| 7. 实机验证 | `validate_representative.py` / `inspect_deck.py` / `real_render.py` | 代表页全量校验、PPTX 结构严格检查与 LibreOffice 实机渲染（支持 `--pages 4,6` 局部快渲） |
| 8. 一键交付 | `deliver_bundle.py` | 一键打包高颜动画版 PPTX + 微软雅黑外发版 PPTX + 高清 PDF + Markdown 演讲逐字稿 |

## 二、动画、质量闭环与多宿主维护

| 脚本 | 用途 |
| :--- | :--- |
| `add_animations.py` | 原生 OOXML 页面切换与 `data-anim` 语义进场动画注入引擎 |
| `quality_loop.py` | 构图契约（`init-contract / check-contract`）与机器评分（`score`） |
| `workflow_profiles.py` / `workflow_control.py` | 分层配置（`quick / standard / deep`）、尝试上限与交付反馈 |
| `redesign_audit.py` / `pptx_ingest.py` / `contact_sheet.py` | 美化已有 PPT 时的对象清单摄取、3×3 九宫格低 Token 拼图盘点与逐页视觉审计 |
| `pptx_template.py` / `map_template_pages.py` / `check_template.py` | 严格模板提取、逐页映射与最终遵循度门禁 |
| `sync_hosts.py` | 单源同步 `SKILL.md / references / scripts` 到 Antigravity / Codex / Qoder / DeepSeek Harness 并跑回归测试 |
| `portable_setup.py` | 搬迁目录后修正包内绝对路径 |
