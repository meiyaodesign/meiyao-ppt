# 结构化轻量路线（lite lane）

> **稳定生产优先级**：追求高稳定、统一画册水准（程序构建约 1 分钟，整体耗时视两轮确认节奏）时，**首选「智能匹配/自选内置 36 套商用模板 + `recolor_template.py` 一键换色 + `template_clone_fill.py` 原页克隆」**。本文件所述 `ds_run.py` 轻量程序路线适用于用户明确要求“不套模板、纯程序快速出稿”的场景；选型时请配合 [layout-recipes.md](layout-recipes.md)（短文案 ≤20 字不塞大白卡、双板块不拆四格、避免连续 3 页重复卡片矩阵）。

与 `full` 路线共享同一套设计标准、原生可编辑引擎、图标库、模板库与 **2 次用户确认**（第 1 次打包确认大纲+生图策略，第 2 次确认代表页实机图），**不按模型名称硬分流，也不与 `quick / standard / deep` 制作深度绑定**。模型只需专注业务理解与结构决策，把排版计算、8 类内部记账、渲染、质检和实机验证交给程序一次执行。

> **免跑参考审阅（防空转提速）**：`lite` 路线（稳定生产）直接复用已验收 `gb-*` 黄金组件与 `taste.json`，**无需也禁止执行 `full` 路线的 `reference_map.py` / `reference-review.json` / 逐页打开参考原图凑 30% 配额**；记录 `design-entry` 时直接传 `--reference-policy none`。

## 一、三步极简执行（统一入口 `ds_run.py`）

1. **写一份分节大纲 `outline.md`（或浅层 `outline.json`）**，放在项目根目录：
   ```markdown
   skin: l2
   tone: light
   brand: 能源数智平台
   meta: 2026 年度汇报

   ## 1. 封面标题
   relation: cover
   mode: hero
   lead: 副标题说明

   ## 2. 目录总览
   relation: agenda
   - 01 战略背景与趋势
   - 02 平台核心架构
   - 03 落地成效与规划

   ## 3. 核心能力矩阵
   relation: parallel
   variant: 2x2
   icons: smart_grid, wind_turbine, energy_storage, solar_panel
   - 智能感知：全网实时遥测与边缘告警
   - 风电预测：分钟级功率预测与调度协同
   - 储能优化：峰谷套利与毫秒级一次调频
   - 光伏并网：逆变器群控与消纳率提升

   ## 4. 平台实景界面
   relation: showcase
   variant: img-right
   image: ingest/media/dashboard.png
   - 全景态势：一屏掌控省地县三级运行状态
   - 智能预警：异常事件自动派单与闭环追踪
   ```
   > 禁止使用单行 Markdown 表格（容易因正文逗号/竖线/换行出错）；用 `## N. 标题` 分节，或直接写浅层 `outline.json`（`{"skin":"l2","pages":[...]}`）。

2. **阶段一：派生计划 + 校验**（自动生成 `plan/plan.json`、`capacity-check.json`、`design-spec.md`、`style.md`、`tone.txt`、`asset-map.md`，绝不伪造用户审批）：
   ```bash
   python3 "$SKILL/scripts/ds_run.py" --deck decks/<slug> --stage init
   ```
   向用户展示大纲并确认图片策略后，用 `project_decisions.py` 记录真实授权。

3. **阶段二：代表页实机渲染并停下等确认**：
   ```bash
   python3 "$SKILL/scripts/ds_run.py" --deck decks/<slug> --stage rep --rep-pages 1,3,4
   ```
   返回码 `2` 表示代表页已实机渲染完成，展示 `build/rep-real/pages/` 中的实机截图并停下等用户确认；确认后再记录 `representative-approval.json`。

4. **阶段三：全套出稿 + 实机九宫格 + 门禁校验**：
   ```bash
   python3 "$SKILL/scripts/ds_run.py" --deck decks/<slug> --stage full
   ```
   产出 `<slug>.pptx` 与 `build/sheets/` 3×3 拼图墙。返回码约定：`0` 通过、`1` 硬错（缺字/溢出/畸变/门禁失败）、`2` 等待用户审批、`3` 缺少输入文件。

## 二、10 个黄金结构族与自动升级规则（优先推荐集合，非封闭白名单）

`plan_lite.py` 根据 `relation` 自动映射至以下 10 类高频结构族，并**默认将架构、能力/场景矩阵、产品实景页自动升级至已验收企业级 `gb-*` 黄金组件**（同时自动把 `outline.md` 的 `- 标题：说明` 适配为组件结构，自动配语义图标、高对比度色阶与 4+3 / 3+2 均衡网格；若需强制退回基础版式，显式写 `layout: cards` / `hierarchy` / `feature-split` 即可）：

| 黄金结构族 | 触发 `relation` | 默认落位组件 / 版式 | 典型场景 |
| :--- | :--- | :--- | :--- |
| `cover` | `cover` | `cover`（可配 `mode: hero`） | 封面主视觉 |
| `agenda` | `agenda` | `agenda` | 目录导航 |
| `section` | `section` | `section` | 章节过渡 |
| `cards` | `parallel` / `grid` / `capabilities` | **自动升级 `gb-capability-matrix`**（1–8 卡） | 并列要点/应用场景矩阵，自动 4+3 / 3+2 均衡网格 + 语义图标 |
| `feature-split` | `showcase` / `evidence` | **自动升级 `gb-product-showcase`**（1–2 图） | **必选**：产品界面/架构大截图 + 解读栏 |
| `steps` | `sequence` / `process` | `steps` | 3–6 步横向流程/演进路线，配语义图标 |
| `compare` | `contrast` / `compare` | `compare` | 左右双栏对比 / 改造前后对照 |
| `hierarchy` | `hierarchy` / `layers` / `architecture` | **自动升级 `gb-system-architecture`**（2–5 层） | 分层技术/业务架构栈，自动拆分子模块色带 |
| `table` / `chart` | `table` / `data` / `trend` | `table` / `chart`（`column`/`combo`/`line`/`pie`） | 原生可编辑表格或原生 PPTX 图表 |
| `statement` / `closing` | `statement` / `insight` / `closing` | `statement` / `closing` | 核心数字洞察页 / 简洁收尾页 |

## 三、Hero 自由构图区边界与个人审美（`taste.json`）

- **Hero 自由区严格边界**：`mode: hero` **仅用于封面（P01）或确实没有对应组件的特殊概念页**；**禁止**对分层架构、能力/场景卡片矩阵、产品实景展示页标记 `mode: hero` 手写 HTML（不仅耗时数倍，还容易产出低对比度暗盒线框稿）。确需自由构图时将手写 HTML 放入 `decks/<slug>/hero/<nn>.html`，`ds_run.py` 会直接保留并通过 `lint_pages`、`visual_qa` 与原生可编辑构建。
- **最小可执行审美**：读取优先级为 `项目 taste.json` → `~/.meiyao-ppt-assets/taste/default.json` → 内置默认皮肤。支持锁定默认 `skin`（`l1–l6` / `d1–d4`）、`theme`（`energy-blue` / `gov-red` / `eco-green` / `tech-slate`）、`stage`（`dark` / `light`）、边框圆角与阴影（`border`）、禁用词/视觉禁令（`forbid`）。
- **硬软检查分离**：`visual_qa.py --fail-on hard` 仅对客观硬错（空白页、文字溢出 `text-overflow`、低对比度、证据图过小、图片拉伸畸变 `image-distorted`）返回失败；主观风格提醒仅记入警告，不阻塞出稿。

## 四、已通过视觉准入的企业级组件（`verified`，`gb_components.py`）

经真实 PPTX / LibreOffice 实机渲染与用户视觉验收通过的首批 3 类 GB001 反向提取组件已正式入库，可直接通过 `outline.json` / `plan.json` 的 `layout`（或 `component`）调用，并支持 4 套行业主题色（`energy-blue` / `gov-red` / `eco-green` / `tech-slate`）× 2 套明暗舞台（`dark` / `light`），**与现有模板克隆、24 种常规版式、`mode: hero` 自由设计并行共存（非封闭白名单）**：

| 已准入组件（`verified`） | 适用场景 | 自适应与容错机制 |
| :--- | :--- | :--- |
| `gb-system-architecture` | 分层技术/业务架构图（2–5 层） | 支持双图 / 单图 / 无图用户自供保障柱 / 无图全宽色带变体；绝不擅自补充未输入的合规/保障项 |
| `gb-capability-matrix` | 核心能力矩阵（1–8 卡） | 自动网格（1–3 / 2×2 / 3+2 / 2×3 / 4+3 / 2×4），宽卡与窄卡均支持 `metric` 业务指标展示；可选闭环流程条 |
| `gb-product-showcase` | 产品实景界面展示（1–2 张截图） | `object-fit: contain` 适配任意截图比例（21:9 / 3:4 / 16:9），右侧扁平无阴影价值卡片 + 可选底部 KPI 指标条 |

> **零静默截断铁律**：所有 `gb-*` 组件在 `plan_lite.py` 与渲染期均执行 `validate_spec()` 容量校验。若卡片/层数/窄卡指标长度超出安全容量，直接返回 `status='unfit'` 并给出拆页或切换版式建议，严禁静默丢弃业务内容；`plan_lite.py --verify-pptx` 同时执行 `原始输入 → HTML → 最终 PPTX` 逐字段内容核对。
