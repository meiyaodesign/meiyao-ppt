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

## 空白与 icon 默认规则

美化与生成都默认执行以下顺序：

1. 先检查空白是否来自主次失衡、证据过小或垂直节奏断裂；能通过重排、缩放、分组解决时先改版面。
2. 仍有合理空白且空白能承担语义强调、导航或节奏作用时，优先添加与内容匹配的 icon。
3. 没有语义匹配时保留留白，不用无关图标、3D 或装饰硬填。

硬规则：

- 使用 `assets/elements/icon-library.json` 的同一线框家族；一套 deck 不混线宽、圆角或透视。
- 1600×900 画布常用 56–88px；一页通常 1–3 个，不给每个短句都配图标。
- icon 放在卡片标题前、流程节点、侧栏或底部证据带，替代无意义的装饰框。
- icon 不能虚构业务含义，不能替代真实截图、数据、表格或结论。
- 美化时 icon 是独立新增视觉，不修改原 PPT 图片像素，也不遮挡原文与证据。
- 外部 SVG 由构建管线转成独立 PNG；文字、卡片、表格和图表仍保持原生可编辑。

```bash
python3 "$SKILL/scripts/quality_loop.py" icon-plan --deck decks/<slug> \
  --page decks/<slug>/representative/05.html \
  --visual-report decks/<slug>/build/visual/report.json \
  --out decks/<slug>/build/icon-plan.json
```

把建议落实到真实 HTML 后重新渲染、QA 和评分；只有实际画面成立才算完成。
