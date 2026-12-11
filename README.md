# 没药 PPT（meiyao-ppt）

一套面向 **Antigravity / Codex / Claude Code / Qoder** 的 **100% 原生可编辑 PPTX 制作与美化插件（Skill + MCP 工作台）**。

> **核心特色**：不是把页面截成一张死图，而是导出 **文字、卡片、表格、Excel 图表、折线架构图、动画、演讲备注全原生可编辑** 的 `.pptx` 文件，支持 PowerPoint / WPS / Keynote 直接双击改字改数。

---

## 核心能力一览

1. **视觉入口工作台（MCP App）**
   - 内置 **36 套完整模板**（674 页高清逐页预览）、**借鉴参考**、**自定义方向** 三大入口，支持「制作新 PPT」与「美化已有 PPT」双模式切换。
   - 内置轻量可选增强胶囊：`+ Claude 编辑风`、`+ 视频封面`、`+ 3D 模型`、`+ 交互目录`、`+ 平滑切换 Morph`。
2. **双路线生产引擎**
   - **高保真模板克隆（`template_clone_fill.py`）**：OOXML 原页深拷贝 + 原地回填文字/图片，100% 保留原模板几何造型与阴影，自动清除占位符。
   - **HTML → 100% 原生可编辑构建（`build_deck.py`）**：4 核并行 + 缓存复用 + 丢字校验（`--verify-text`）+ Executive / Storytelling / Morph 动画预设 + `--safe-font`（Windows 微软雅黑防走样）。
3. **高管级原生图表与架构图双模式**
   - 原生 Excel 图表：竖柱、条形、折线、饼图、环形、**堆积柱状图**、**柱线组合双轴图**（支持单点高亮 `point_colors`）。
   - 架构图双模式：方案一（原生虚线安全域 + 原生正交折线连接器 + 协议胶囊标签）；方案二（高清 `<svg data-bg="diagram">` 贝塞尔飞轮骨架 + 100% 原生可改字叠加）。
   - 内置 **Claude 编辑风**（浅色暖纸 `#FAF7F2` / 深色暖炭 `#141413`）主题预设与现成样张底版。
4. **2,310 个共享 SVG 图标（含 2,063 个电力/能源专业图标）**
   - 通过 `icon_helper.py` 支持中英文关键词检索（如“变电站”“光伏”“储能”“双碳”）、12 大分类过滤、4 种线宽变体与一键主题换色。
5. **低 Token 质检 & 10 秒单页热修**
   - `contact_sheet.py`（3×3 缩略图墙低 Token 抽检）+ `hotfix_slide.py --pages 7,14`（改稿只重编/重渲变动页）。
6. **按需进阶互动媒体**
   - 支持原生循环静音 MP4 视频背景（`video_bg`）、`.glb` 3D 模型嵌入（带静态 poster 降级防黑屏）、幻灯片内点击跳转（`data-jump`）与 Morph 平滑切换。

---

## 一键安装（macOS / Linux）

### 环境要求
- **Python 3.9+**（自动安装 `python-pptx`、`Pillow`、`PyMuPDF`、`lxml`）
- **Node.js 18+**（运行「没药 PPT 制作」MCP 工作台）
- **Google Chrome**（用于 HTML 渲染与元素测量）
- **LibreOffice**（用于真实渲染校验与 PDF 导出；macOS 可用 `brew install --cask libreoffice` 安装）

### 安装命令

```bash
git clone https://github.com/meiyaodesign/meiyao-ppt.git
cd meiyao-ppt
bash install.sh
```

`install.sh` 会自动完成：
1. 自动探测本机 `node` 路径并写入 `mcp_config.json`；
2. 安装核心插件到 `~/.gemini/config/plugins/meiyao-ppt`（Antigravity 开箱即用）；
3. 初始化共享资产库 `~/.meiyao-ppt-assets`（含 2,310 图标、字体、编辑风与架构图母版）；
4. 自动从 GitHub Release 拉取并解压 **完整 36 套商用模板 + 524 张参考图素材包**（`meiyao-ppt-assets.tar.gz`）；若网络受限，也可手动下载 Release 附件后执行：
   ```bash
   bash install.sh --assets-pack ~/Downloads/meiyao-ppt-assets.tar.gz
   ```
5. 自动检测并同步到本机已安装的 **DeepSeek Harness (DSH) / Codex / Qoder / Claude** 技能与插件目录。

### DeepSeek Harness（DSH）用户开启左侧「没药 PPT 制作」模板工作台
`install.sh` 检测到 `~/.dsh` 后，会自动把 DSH 专属侧边栏插件部署到 `~/.dsh/plugins/dsh-plugin-meiyao-ppt`（含 36 套模板逐页预览、5 个可选增强胶囊与一键发起新对话）。首次启用时，只需在 DSH 对话框发送一句：
> `请用 plugin_manager 的 install_bundle 安装本地插件 ~/.dsh/plugins/dsh-plugin-meiyao-ppt`

挂载完成后按 `⌘R` 刷新 DSH，左侧栏即会出现「没药 PPT 制作」图标。

安装完成后，重启 Antigravity 即可在左侧 **Plugins → 没药 PPT 制作** 或对话右上角 **`+` 菜单** 打开工作台，或直接在对话里说：
- `用 meiyao-ppt 技能帮我做一份 PPT`
- `用 meiyao-ppt 美化这份 PPT`
- `用 Claude 编辑风做一份项目汇报 PPT`

---

## 目录结构

```text
meiyao-ppt/
├── plugin.json             # Antigravity 插件清单
├── mcp_config.json         # MCP 工作台服务配置（install.sh 自动适配 node 路径）
├── mcp-app/                # 「没药 PPT 制作」可视化工作台（server.mjs + app.html）
├── skills/
│   ├── meiyao-ppt/         # 核心技能（SKILL.md + 30 篇规范 + 97 个脚本 + 22 项自动化测试）
│   ├── ppt-generate/       # 快捷入口：从零制作 PPT
│   └── ppt-beautify/       # 快捷入口：保真美化已有 PPT
├── assets/                 # 轻量公共资产（2,310 SVG 图标、字体、编辑风与架构图母版）
└── install.sh              # 一键安装与自动同步脚本
```

## License

代码与开源图标部分采用 [MIT License](LICENSE)；内置 36 套模板包为作者已购商用授权分享，仅供团队与朋友演示制作使用，请勿将模板原文件二次打包售卖。
