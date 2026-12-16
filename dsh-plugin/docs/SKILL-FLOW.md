# meiyao-ppt 技能全流程与问题清单

本文只描述**当前代码与文档的实际行为**（`SKILL.md` 111 行、`references/` 19 篇 136KB、`scripts/` 80 个脚本）。插件那一侧（侧栏面板、`/api/meiyao-ppt/*` 路由）见 `FLOW.md`；本文从「agent 拿到请求之后」开始。

---

## 一、三层边界

```
用户 ──► 面板选择视觉入口 ──► 新对话（请求已发出）
                                    │
                                    ▼
                          ┌─────────────────────┐
                          │ 技能：13 个阶段门禁   │  ← 本文范围
                          │ SKILL.md + scripts   │
                          └─────────────────────┘
                                    │
                                    ▼
                          可编辑 PPTX + 预览 + 报告
```

技能本身**不跑流水线**：它规定阶段、产物、批准与失效规则，实际动作由 agent 调 80 个脚本里的若干个完成。

---

## 二、13 个阶段与门禁产物

`gate.py` 的 `STAGES` 是唯一真源；`gate.py <deck> --stage <名>` 会**从头检查到该阶段**，任一产物缺失即拒绝继续。

| # | stage | 必须存在的产物 | 由谁写 |
| --- | --- | --- | --- |
| 1 | `0-visual` | `design-entry.json` | `project_decisions.py design-entry` / `template_selector.py choose` |
| 2 | `0-ingest` | `ingest/content.md\|content.json\|pptx/content.md` | `doc_ingest.py` / `pdf_ingest.py` / `pptx_ingest.py` |
| 3 | `1-brief` | `brief.md`、`intake-choices.json` | agent + `project_decisions.py intake` |
| 4 | `2-ledger` | `content-ledger.md`、`plan/script.md\|plan.md`、`plan/expression-units.md` | agent 手写 |
| 5 | `3-plan` | `plan/plan.json`、`capacity-check.json`、`outline-approval.json` | `plan_deck.py` + `project_decisions.py capacity/outline` |
| 6 | `4-direction` | `directions/{a,b,c}`、`direction-approved.md`、`image-policy.json` | `design_directions.py` + `project_decisions.py image-policy`；**模板模式跳过** |
| 7 | `4-style` | `style.md`、`tone.txt` | agent 手写 |
| 8 | `5-assets` | `asset-map.md`、`reference-map.md` | agent + `index_assets.py` |
| 9 | `6-demos` | `samples/{a,b,c}` | agent；**一版 / 模板模式跳过** |
| 10 | `7-spec` | `design-spec.md`、`build/representative.pptx`、`build/representative-validation.json`、`representative-approval.json` | `render_plan.py` + `build_deck.py` + `validate_representative.py` + `project_decisions.py representative` |
| 11 | `8-build` | `slides/*.html` | agent / `render_plan.py` |
| 12 | `9-accept` | `build/inspect.json`、`build/fonts/font-report.md`、`build/a11y/a11y.md`、`build/preview/contact.png` | `inspect_deck.py`、`check_fonts.py`、`a11y_deck.py`、`preview_deck.py --contact` |
| 13 | `10-deliver` | 根目录 `*.pptx`、`change-notes.md`、`deck-report.md` | agent |

`--mode quick` 会跳过 `5-assets`、`6-demos`；`--variants 1` 或模板模式跳 `6-demos`。

---

## 三、从上到下流程图

```mermaid
flowchart TD
    A["收到请求<br/>（来自面板或聊天）"] --> B["0-visual<br/>确定视觉入口"]
    B --> B1{"入口类型"}
    B1 -->|模板| B2["template_selector.py choose<br/>写 template-selection.json + design-entry.json"]
    B1 -->|借鉴参考| B3["project_decisions.py design-entry<br/>mode=reference"]
    B1 -->|自定义| B4["project_decisions.py design-entry<br/>mode=custom"]
    B2 --> C["0-ingest<br/>摄取原文/图表/数字"]
    B3 --> C
    B4 --> C

    C --> D["1-brief<br/>brief.md + intake-choices.json"]
    D --> E["2-ledger<br/>expression-units.md + 初步分页"]
    E --> F["3-plan<br/>plan.json + capacity-check.json"]
    F --> G{"容量冲突?"}
    G -->|有| G1["试排最难页 → 用户取舍<br/>add-pages / appendix / trim"]
    G1 --> H
    G -->|无| H["outline-approval.json<br/>绑定 content_sha256"]

    H --> I{"模板模式?"}
    I -->|是| I1["跳过 4-direction 与 6-demos<br/>锁一版"]
    I -->|否| I2["4-direction<br/>directions/a,b,c + image-policy.json"]
    I2 --> I3["6-demos<br/>samples/a,b,c"]

    I1 --> J["4-style<br/>style.md + tone.txt"]
    I3 --> J
    J --> K["5-assets<br/>asset-map.md + reference-map.md"]

    K --> L["环境预检<br/>doctor.py --probe --strict<br/>build/preflight.json status=ready"]
    L --> M["7-spec 代表页<br/>render_plan → build_deck → validate_representative"]
    M --> N["check_template.py<br/>build/template-adherence.json"]
    N --> O{"用户确认代表页 + 样张?"}
    O -->|否| M
    O -->|是| P["representative-approval.json<br/>batch_generation_allowed=true"]

    P --> Q["8-build 全套<br/>slides/*.html"]
    Q --> R["9-accept<br/>inspect + fonts + a11y + contact"]
    R --> S["check_template.py --final<br/>build/final-template-adherence.json"]
    S --> T["gate.py --stage 10-deliver"]
    T --> U["交付：全屏 PPTX + 预览 + 说明"]

    U --> V{"后续反馈"}
    V -->|local| W["改源文件 → 重出受影响页"]
    V -->|outline| X["回 3-plan 重新确认<br/>下游全部 stale"]
    V -->|direction| Y["回 4-direction + 代表页评审<br/>内容大纲保留"]
    W --> U
    X --> H
    Y --> I2

    H -.->|内容变化| Z["invalidate_downstream<br/>capacity / image-policy / samples /<br/>representative-approval / template-adherence /<br/>page-map 全部 status=stale"]
```

### 纯文本版

```
[0-visual]      确定视觉入口 ──┬─ 模板   → template_selector.py choose
                              ├─ 借鉴   → design-entry mode=reference
                              └─ 自定义 → design-entry mode=custom
        │
        ▼
[0-ingest]      摄取：doc_ingest / pdf_ingest / pptx_ingest
        ▼
[1-brief]       brief.md + intake-choices.json
        ▼
[2-ledger]      expression-units.md + 初步分页
        ▼
[3-plan]        plan.json + capacity-check.json
        ├─ 容量冲突 → 试排最难页 → 用户取舍（加页/附录/精简）
        ▼
        outline-approval.json  ← 绑定 content_sha256
        │
        ├──── 内容再变 ──► invalidate_downstream（8 个下游文件置 stale）
        ▼
[4-direction]   directions/{a,b,c} + image-policy.json   （模板模式跳过）
        ▼
[4-style]       style.md + tone.txt
        ▼
[5-assets]      asset-map.md + reference-map.md
        ▼
[6-demos]       samples/{a,b,c}                        （一版/模板跳过）
        ▼
[预检]          doctor.py --probe --strict → preflight.json = ready
        ▼
[7-spec]        render_plan → build_deck → validate_representative
                → check_template → 用户确认 → representative-approval
        ▼
[8-build]       slides/*.html 全套
        ▼
[9-accept]      inspect_deck + check_fonts + a11y_deck + preview_deck --contact
        ▼
                check_template --final → final-template-adherence.json
        ▼
[10-deliver]    gate.py --stage 10-deliver → 交付
```

---

## 四、批准与失效的绑定关系

```
template-selection.json ──sha256──► design-entry.json
                                        │
plan/plan.json ──snapshot(CONTENT_KEYS)─┴─sha256──► outline-approval.json
                                                        │
                        ┌───────────────────────────────┤ outline_sha256
                        ▼                               ▼
              image-policy.json              representative-approval.json
              image-samples.json                        │ validation_sha1
                                                        ▼
                                    build/representative-validation.json
                                      ├─ pptx_sha256
                                      └─ source_sha256（representative/ 目录）
```

**失效规则**（`workflow_state.invalidate_downstream`）：大纲内容一变，8 个下游文件立刻 `status=stale`，并且 `batch_generation_allowed=false`、`sample_status=pending-reconfirmation` —— 即**批量生图被强制关闭**，必须重新确认。

**预检签名**（`require_preflight`）还额外绑定了字体集合、字体目录 mtime、`soffice` 可执行文件 mtime；任一变化即要求重跑预检。

**尝试预算**（`workflow-attempts.json`）：按 `(stage, issue)` 计数；连续两轮 `unchanged` 且策略相同 → 必须换策略；同一问题最多 3 轮；只有 `user-revision` 能开新周期。

---

## 五、发现的问题

### S1｜文档里的全套文件名自相矛盾（照抄必失败）

`references/pipeline-operations.md` 的「全套与实际PPTX回归」一节：

| 行 | 文件名 |
| --- | --- |
| 67（`build_deck.py --out`） | `decks/<slug>/全套_原生可编辑.pptx` |
| 71（`inspect_deck.py`） | `decks/<slug>/全套_原生可编辑.pptx` |
| 73（`check_fonts.py`） | `decks/<slug>/全套_可编辑.pptx` ← **少了「原生」** |
| 75（`real_render.py`） | `decks/<slug>/全套_可编辑.pptx` ← **少了「原生」** |
| 83（`check_template.py --pptx`） | `decks/<slug>/全套_原生可编辑.pptx` |

agent 照抄第 73/75 行会得到 `FileNotFoundError`，然后大概率以为是构建失败，重新跑一遍构建——白烧一轮尝试预算。

**修法**：统一成 `全套_原生可编辑.pptx`；或者干脆全部改成英文 `decks/<slug>/build/full.pptx`，避免中文文件名在 shell 引号、glob、Windows 路径上的坑。

### S2｜`9-accept` 门禁要求的两个产物没有对应命令

`gate.py` 的 `9-accept` 要求 `build/a11y/a11y.md` 和 `build/preview/contact.png`，但「全套与实际PPTX回归」一节只给了 `inspect_deck.py`、`check_fonts.py`、`real_render.py` 三条。这两条命令只在 `doc-pipeline.md` 里出现过一次（`a11y_deck.py`、`preview_deck.py --contact`）。

结果是：agent 严格按 `pipeline-operations.md` 走完全套回归，`gate.py --stage 9-accept` **必然报 MISSING**，然后只能反查 80 个脚本猜参数。

**修法**：把这节补成完整可跑的命令块：

```bash
python3 $SKILL/scripts/build_deck.py --src decks/<slug>/slides \
  --out decks/<slug>/全套_原生可编辑.pptx --verify-text \
  --editable-report decks/<slug>/build/editable.md \
  --editable-json decks/<slug>/build/editable.json \
  --text-source decks/<slug>/build/full-text.json
python3 $SKILL/scripts/inspect_deck.py decks/<slug>/全套_原生可编辑.pptx \
  --json decks/<slug>/build/inspect.json --strict
python3 $SKILL/scripts/check_fonts.py decks/<slug>/全套_原生可编辑.pptx \
  --out decks/<slug>/build/fonts --strict
python3 $SKILL/scripts/real_render.py decks/<slug>/全套_原生可编辑.pptx \
  --out decks/<slug>/build/real
# ↓ 9-accept 还缺这两条
python3 $SKILL/scripts/a11y_deck.py decks/<slug>/slides \
  --out decks/<slug>/build/a11y --strict
python3 $SKILL/scripts/preview_deck.py decks/<slug>/全套_原生可编辑.pptx \
  --out decks/<slug>/build/preview --contact
```

### S3｜内容指纹是白名单，改正文可能不触发重新确认

`workflow_state.snapshot()` 只取 `CONTENT_KEYS` 里列出的键：

```python
CONTENT_KEYS = ('title', 'kicker', 'lead', 'items', 'table', 'tables', 'stats',
                'quote', 'quote_by', 'relation', 'evidence', 'source_blocks', 'content')
```

`plan.json` 里任何**没有列进去**的键（`subtitle`、`bullets`、`footnote`、`caveat`……）都不进指纹。于是：

- agent 把一段正文从 `items` 挪到 `bullets`，内容没变但指纹变了 —— 误报失效（可接受）；
- 反过来，agent 新增一个 `footnote` 键写正文 —— **指纹不变，`outline-approval.json` 仍判定有效**，`image-policy`、`representative-approval` 也不会 stale。

文档的应对是一句「新增自定义内容字段时同时维护 `CONTENT_KEYS`」——**靠人记的安全约束**，而 `SKILL.md` 明确写了「不要把新正文藏在未核对字段中」，说明这个风险是已知的，只是没有机制兜底。

**修法**（二选一）：
1. 改成**黑名单**：指纹取 `plan` 的全部键，只排除排版类（`layout`、`slot`、`x`、`y`、`w`、`h`、`style`、`data-bg`…）。
2. 保留白名单，但 `snapshot()` 遇到**未知顶层键**直接抛错，要求显式登记（fail-closed 而不是 fail-open）。

### S4｜超时被记成 `unchanged`，会烧掉尝试预算

`workflow_control.py run` 的映射是「退出码 0 → `resolved`，否则 → `unchanged`」，而超时也是非 0。默认 `--timeout 120` 秒，但整套 20 页 PPTX 的 LibreOffice 渲染、批量截图很容易超过 120 秒。

后果：两次超时 + 同一策略 → 触发「连续两轮无改善，必须换策略」。**环境问题被误判成方案无效**，还会占掉 3 轮预算里的 2 轮。

**修法**：run 包装把超时单独记成 `timeout`（不进 `unchanged` 计数），并在超时提示里建议提高 `--timeout` 或改用后台任务。预算判定只统计真正的 `unchanged`。

### S5｜stage 编号有重复

`gate.py` 的 `ORDER` 是：

```
0-visual, 0-ingest, 1-brief, 2-ledger, 3-plan,
4-direction, 4-style, 5-assets, 6-demos,
7-spec, 8-build, 9-accept, 10-deliver
```

两个 `0-`、两个 `4-`。`--stage 4-style` 语义上会**同时**要求 `4-direction` 的产物，读起来却像并列关系；按编号数页面数也会数错。

**修法**：`0a-visual / 0b-ingest`、`4a-direction / 4b-style`，或在文档里明确「编号相同表示同一阶段的两个并行产物，`4-style` 隐含 `4-direction`」。保留旧名做别名，避免破坏已有项目。

### S6｜「阶段」一词被两套概念共用

| 概念 | 取值 | 文件 |
| --- | --- | --- |
| 门禁阶段 | 13 个 stage（`0-visual`…`10-deliver`） | `gate.py` |
| 尝试预算维度 | 3 个（`capacity` / `mapping` / `validation`） | `workflow_control.py` |

`--stage mapping` 和 `--stage 3-plan` 是两个维度的东西，但参数名一样。agent 混用的代价是预算记到错误的桶里，或者查错了门禁。

**修法**：预算维度改名 `--phase`，或在 `workflow-operations.md` 里明确对照表。

### S7｜缺一份「最短可行路径」

`SKILL.md` 111 行 + `references/` 19 篇 136KB，且要求「按需读」。但实际执行时 gate 报错指向的是**产物名**，agent 得反查是哪份文档哪一节产生这个产物。19 篇里没有一份「13 个 stage 各自最小命令集」的速查表。

**修法**：加 `references/checklist.md`，一页 13 行，每行「stage → 命令 → 产物」，与 `gate.py` 的 `STAGES` 同源生成（甚至可以给 `gate.py` 加 `--print-commands` 直接输出）。

### S8｜`10-deliver` 用通配符，无法确认交付的是哪一版

`STAGES['10-deliver']` 的产物是根目录 `*.pptx`。只要根目录有**任意**一个 pptx 就算通过：代表页残留、旧版本、`副本.pptx` 都能满足门禁。

**修法**：要求显式文件名（或 `deck-report.md` 里记录 `deliverable_sha256`，门禁校验该哈希）。

### S9｜代表页批准与样张批准是同一个子命令

```bash
project_decisions.py representative --decision approve \
  --sample-decision approved --sample-pages 1 --sample-path ... --layout-checked
```

脚本内部已经做了耦合校验（`batch_generation_allowed` 需要两者同时 approved 且 validation 通过），这块**实现是对的**；只是命令长相容易让人以为只传 `--sample-decision` 就够了。建议文档里加一句「两个参数必须同时给，缺任何一个都会让 `batch_generation_allowed=false`」。

---

## 六、值得肯定的设计

这几处不是问题，但值得保留：

1. **单一真源的内容指纹**：`outline-approval.content_sha256` 一路向下绑 `image-policy` / `representative-approval`，改大纲就自动关掉批量生图，不靠 agent 记得。
2. **模板哈希绑定**：`check_template.py` 的报告绑源文件与 PPTX 哈希，任一变化就让 `9-accept` / `10-deliver` 失败——防止「报告是旧的，文件是新的」。
3. **预检签名含字体目录 mtime 与 soffice mtime**：换机器、换字体、升级 LibreOffice 都会让缓存失效，不会拿旧样张冒充。
4. **`gate.py` 只检查产物，不判断审美**：文档反复强调「技术报告不能代替用户批准」，这是对的分工。

---

## 七、建议的落地顺序

| 批次 | 内容 | 理由 |
| --- | --- | --- |
| 第一批 | S1、S2 | 纯文档错误，照抄就失败；改完立刻少两类无谓重跑 |
| 第二批 | S4、S7 | 都影响「跑一轮要多久」；S7 做完 S2 类问题也不容易再出现 |
| 第三批 | S3 | 安全漏洞，但改动面在 `workflow_state.py`，要配回归测试 |
| 第四批 | S5、S6、S8、S9 | 命名与门禁硬化，可以顺带做，不紧急 |

S1 / S2 / S5 / S6 / S9 都是**文档改动**，不动脚本，风险为零；S3 要改 `workflow_state.py` 并跑 `test_skill.py --level quick`；S4 要改 `workflow_control.py` 并配一个超时用例；S8 要动 `gate.py`。
