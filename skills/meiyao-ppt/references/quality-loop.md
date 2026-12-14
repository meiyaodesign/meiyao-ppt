# 构图契约、视觉评分与正例闭环

技术检查只能证明“没有越界、没有丢字、对象可编辑”，不能证明“构图成立”。每个项目先写逐页构图契约，再用机器评分发现问题，最后由用户真实画面批准。

## 逐页构图契约

```bash
python3 "$SKILL/scripts/quality_loop.py" init-contract --deck decks/<slug>
# 代理补齐 plan/quality-contracts.json
python3 "$SKILL/scripts/quality_loop.py" check-contract --deck decks/<slug>
```

每页至少记录：

- `takeaway`：观众必须记住的一句话。
- `primary_evidence`：承载结论的最强证据。
- `reading_order`：第一眼、第二眼、最后落点。
- `focal_ratio`：主角占内容区的大致比例。
- `density_budget`：low / medium / high。
- `whitespace_role`：留白用于分隔、聚合、呼吸还是证据聚焦。
- `icon_plan`：语义图标及放置区域；不需要时可为空，但必须在 `whitespace_role` 说明。
- `positive_examples`：参考的用户认可正例 ID；没有则空。
- `acceptance`：本页通过人工验收的具体条件。

模板页以所选模板为主参考；正例只用于结构方法，不跨项目照搬整页成品。

## 机器视觉评分

```bash
python3 "$SKILL/scripts/visual_qa.py" 'decks/<slug>/representative/*.html' \
  --out decks/<slug>/build/visual --json decks/<slug>/build/visual/report.json \
  --deck decks/<slug> --incremental --fail-on none

python3 "$SKILL/scripts/quality_loop.py" score --deck decks/<slug> \
  --pages 'decks/<slug>/representative/*.html' \
  --visual-report decks/<slug>/build/visual/report.json
```

评分由技术问题、契约完整度、版面指标和正例一致性组成，阈值随 profile 变化。`ready-for-review` 只表示可以提交用户评审；`needs-revision` 必须按具体页面问题修订。任何机器评分都不能替代用户批准。

## 用户正例库

只有用户明确说“这页可以用 / 就按这个方向”时，才把真实页面加入正例库：

```bash
python3 "$SKILL/scripts/quality_loop.py" positive-add \
  --path /absolute/approved-page.png --page "项目名/第05页" \
  --reason "结论、证据与留白关系成立" --tags "数据,证据,红白" \
  --evidence "用户明确认可这一页" --user-approved

python3 "$SKILL/scripts/quality_loop.py" positive-list
```

正例文件复制到 `assets/quality/examples/`， registry 只存相对路径与哈希，不依赖机器绝对路径。用户未认可、只通过技术检查或代理自评的页面不得进入。

## 整套金标案例

`GB001` 是获用户整套认可的 24 页林业防灭火企业方案。登记在 `assets/quality/positive-examples.json` 的 `benchmarks` 分区，整套原件、24 张实渲图、章节节奏和逐页设计笔记在 `assets/quality/benchmarks/GB001/`。这是本机私有设计参考，不外传、不在新稿中复用项目事实、品牌、图片或客户信息。案例原话仅指整套；`GB001-Pxx` 是分析索引，不是逐页单独批准，也不给新项目自动加分或免审。

```bash
python3 "$SKILL/scripts/quality_loop.py" positive-list
python3 "$SKILL/scripts/quality_loop.py" benchmark --case GB001 --verify
python3 "$SKILL/scripts/quality_loop.py" benchmark --query '平台架构'
python3 "$SKILL/scripts/quality_loop.py" benchmark --query GB001-P23
```

`reference_map.py` 对已记录 `auto` 的 custom/reference 项目，按标题、引导语和页型关键词最多推荐一条金标，保留其他普通参考名额；`--no-benchmarks` 可单独关闭。模板、明确不查库、独立映射、指定外部索引或指定研究库时不注入。若内容关系不同，弃用候选。命中时先看 `source_path` 原图，读 `structure / borrow / avoid`；决定采用后将页 ID 写入构图契约 `positive_examples`，参考审阅仍须按实际情况填写 `source / opened / borrow / adapt / implementation`。不得把命中当成已观察或已批准。

可按问题配对看：P05 / P23 问题与回答，P08 / P10 架构与界面，P09 / P11 总览与证据，P15 / P18 多指标与单指标，P16 / P19 对比图与效益，P01 / P24 首尾呼应。四条审美观察是可修订的分析，不是跨项目强制规则。

## 空白与 icon 建议

按[图标与留白](visual-design.md#图标与留白)判断，`icon-plan` 只提供候选，不能替代视觉检查。默认读取 `design-entry.json`，也可用 `--style standard|editorial|template` 指定。编辑风或模板模式不自动追加图标。外部 SVG 由构建管线转为独立 PNG，文字和数据对象保持原生可编辑。

```bash
python3 "$SKILL/scripts/quality_loop.py" icon-plan --deck decks/<slug> \
  --page decks/<slug>/representative/05.html \
  --visual-report decks/<slug>/build/visual/report.json \
  --out decks/<slug>/build/icon-plan.json
```

只采纳能改善阅读的建议；修改 HTML 后重新渲染、QA 和评分；只有实际画面成立才算完成。
