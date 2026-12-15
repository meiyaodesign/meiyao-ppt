# 环境安装与模板展示

只读当前宿主对应部分；不把某个平台的工具名当成所有环境的前置条件。第一步先完成视觉入口与方向选择，再读文本梳理大纲；已有明确选择或授权直接继承。设计入口必须有实际选择或明确授权；下文“需要浏览时”仅表示可省略模板库展示，不表示能跳过入口选择。

## 通用安装

从当前 SKILL.md 所在目录确定绝对路径。移动到新机器后，按需运行 `scripts/portable_setup.py` 修正包内路径，安装 `requirements.txt`；搬迁前可用 `--dry-run` 预览命中文件，用 `--check` 验证是否仍有旧路径。HTML 路线需要 Chrome/Chromium/Edge，实际 PPTX 渲染用 LibreOffice、PowerPoint 或 Keynote 中可用且已验证的路径。字体从实际环境或 `assets/fonts/` 获取；文件存在不保证渲染引擎采用它。

`happycode-image-gen` / `happycode-image-edit` 是独立技能，不包含在本包，也不随包携带密钥。用户指定的工具缺失时说明缺项，不擅自换工具或模型。

## Codex

优先使用已打开的没药 PPT 工作台。选择自由设计或具体模板只确定视觉入口与制作模式（`稳定生产` / `创意设计`），收到材料和需求再记录任务。也可直接在聊天中提供资料。使用当前会话的提问工具、文件预览及可用展示工具。可按分类展示模板候选；用户需要交互浏览时，用宿主浏览器面板打开本地 `assets/templates/index.html`。点击封面或“预览整套”打开详情：左侧滚动全部页面及跳页，右侧模板说明、提示词和“使用此模板”。预览不等于选择，只有实际确认或明确原话才记录。模板入口配置在 `assets/templates/config.json`；使用 `template_selector.py choose` 记录选择。Codex 无 Qoder Canvas 时不调用其工具或生成假 Canvas 批准。宿主无法展示时才回退 `template_selector.py open`。

## Qoder Desktop

需要浏览内置模板时优先在会话 Canvas 中展示：

1. 调用 `get_canvas_directories` 取得 `artifactDirectory`。
2. `python3 "$SKILL/scripts/template_selector.py" canvas --out "<artifactDirectory>" --deck decks/<slug>`。
3. 展示生成的 `.canvas.tsx`；点击封面或“预览整套”查看全部页面详情，预览不改变选择。只有“使用此模板”按钮回填聊天，不直接批准项目。
4. `python3 "$SKILL/scripts/template_selector.py" choose t10 --deck decks/<slug> --task-type <generate或beautify>`；内置模板选择会同时写入 `template-selection.json` 与 `design-entry.json`。自由设计按参考对象使用 reference 或 custom；大纲后默认先完成内置参考库自动检索与审阅，再比较方向。

Canvas 不可用时用当前提问工具按分类给候选；用户接受浏览器回退时才调用 open。不能因 Canvas 展示成功自动记录用户已选。

## Antigravity

需要浏览内置 36 套模板或选择视觉入口时，优先引导用户点击 Antigravity 左侧边栏（或对话右侧 `+` 菜单）中的 **「没药 PPT 制作」** MCP App 工作台（提供稳定生产/创意设计模式切换、自由设计、36 套模板逐页预览及折叠的高级选项；收到需求再区分新建和美化）。生图阶段优先调用 `image-generator` 子代理；交付与代表页评审时可将真实渲染 PNG 复制到 artifact 目录并用 Carousel 轮播展示。

## DeepSeekRuntime（DSH）

- 模板入口由侧栏「没药PPT制作」面板启动，直接创建新会话并锁定所选模板；不要在拿到用户资料前提前抛选择题。
- **沙箱浏览器已内置隔离**：`platform_compat.find_chrome()` 会自动选用包内 `bin/chrome-headless`（每次调用分配独立临时 `--user-data-dir` 并关闭嵌套沙箱，退出自动清理），支持 `build_deck.py --jobs 4` 并发渲染；**禁止**手写共享固定 `--user-data-dir` 的 `chrome.sh` 包装脚本，也不要降级为 `--jobs 1` 串行。
- **生图工具与并发**：统一使用 `image2_generate` / `image2_edit`。代表页获批前只生 1 张最高风险样张；获批后多张无依赖图片必须在**同一轮回复中并发调用多个 `image2_generate`**（或并发 `subagent`），禁止逐张串行等待。

## Claude 或其他环境

使用当前可用的提问、文件和浏览器工具，不假设存在 Codex 或 Qoder 专用工具。无嵌入式选择器时展示实际封面或候选文件；记录用户实际选择后继续共享流程。可编辑性、真实渲染及图片工具授权规则与其他宿主相同。

## 版本维护

唯一维护基线是反重力**已安装插件** `~/.gemini/config/plugins/meiyao-ppt/skills/meiyao-ppt`，不是开发仓库。更新 `SKILL_VERSION` 后，在任一安装端运行 `python3 scripts/sync_hosts.py` 只预览；`--test` 对独立快照接入共享素材跑全量测试；`--apply` 通过相同测试后单向发布到 Codex、Qoder CN、Qoder、DeepSeek。基线不可用时停止，不能反向覆盖。

范围：`SKILL.md`、`SKILL_VERSION`、`scripts/`、`references/`、`tests/`、`bin/`。不分发缓存，不删除宿主独有文件，不动素材、项目或工作台。`.meiyao-sync.json` 保存上次 SHA-256 清单。存在独立修改时先审阅合并，再用 `--apply --approve-plan <预览摘要>` 确认指定冲突计划。每端覆盖前留存 `.meiyao-backups/<UTC时间>/`，`prior.json` 的空值代表此前没有该文件。恢复前核对后续编辑，不可盲目回滚。

## 完整模板预览维护

`catalog.json` 的 `preview` 记录每页图片、实际尺寸和模板源哈希。预览保持源比例、不裁切，包含完整有效页序；平台宣传、使用说明和店铺推广尾页已清理，正常结束页保留。更换模板文件后运行 `build_template_previews.py` 重新渲染、更新目录，再运行 `build_template_selector.py --check`。只更新目录或封面时，构建器保留哈希一致的完整预览。Canvas 内嵌压缩的整套预览以支持离线浏览；Qoder 源文件上限为 16 MiB，生成器按 UTF-8 字节限制在 14 MiB 预算内，超限时逐档调整预览分辨率和压缩，仍超限则拒绝写入，禁止输出打不开的文件。网页版本继续使用高清预览；生成文件无需代理通读，也不作为技能正文加载。
