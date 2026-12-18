# 13 个阶段速查

`gate.py` 的 `STAGES` 是唯一真源；本表与它同序。`gate.py <deck> --stage <名>` 会从头检查到该阶段，任一产物缺失即拒绝继续。

```bash
export SKILL=/path/to/meiyao-ppt
export D=decks/<slug>
```

| # | stage | 最小命令 | 产物 |
| --- | --- | --- | --- |
| 1 | `0-visual` | `project_decisions.py design-entry --deck $D --mode custom --target "方向" --workflow one-version --authority user-choice --evidence "原话"`<br>或 `template_selector.py choose t03 --deck $D --task-type generate` | `design-entry.json`；模板另有 `template-selection.json` |
| 2 | `0-ingest` | `doc_ingest.py <源文件> --out $D/ingest`（PDF/PPTX 同理） | `ingest/content.md` |
| 3 | `1-brief` | 手写 `brief.md` + `project_decisions.py intake --deck $D --focus … --audience … --purpose … --depth 标准说明 --page-target 12-16 --rewrite preserve` | `brief.md`、`intake-choices.json` |
| 4 | `2-ledger` | 手写 `plan/expression-units.md`、`content-ledger.md` | 表达单元 |
| 5 | `3-plan` | `plan_deck.py` → `project_decisions.py capacity --deck $D --status clear --note …` → `project_decisions.py outline --deck $D --visuals yes --pages all --visuals-evidence "用户原话"` | `plan/plan.json`、`capacity-check.json`、`outline-approval.json` |
| 6 | `4-direction` | `design_directions.py --deck $D` + `project_decisions.py image-policy --deck $D --generate yes --pages …`（模板模式跳过方向比较，但不跳过图片策略） | `directions/{a,b,c}`、`image-policy.json` |
| 7 | `4-style` | 手写 `style.md`、`tone.txt` | 风格与语气 |
| 8 | `5-assets` | `index_assets.py` + 手写 `asset-map.md`；`full` 路线自定义/参考模式另需 `reference-review.json`（优先 `style-anchor` 单张选型墙模式） | 素材映射；模板模式与 `lite` 稳定生产路线默认豁免自动参考 |
| 9 | `6-demos` | `render_plan.py --out $D/samples --only …`（一版/模板跳过） | `samples/{a,b,c}` |
| 10 | `7-spec` | `workflow_profiles.py set` → `quality_loop.py init-contract` → `doctor.py --deck $D --probe --strict` → 代表页渲染/构建/验证 → `check_template.py` → `template_diff.py`（代表页报告）→ `quality_loop.py score` → `project_decisions.py representative` | `representative.pptx`、验证、模板遵循、模板差异、质量评分、批准 |
| 11 | `8-build` | `build_deck.py --src $D/slides --out $D/全套_原生可编辑.pptx` | `slides/*.html` |
| 12 | `9-accept` | `inspect_deck.py`、`check_fonts.py`、`a11y_deck.py`、`preview_deck.py --contact`、`real_render.py`；模板项目再跑 `check_template.py --final` 与最终 `template_diff.py` | 检查报告 + 真实渲染 + 最终模板差异 |
| 13 | `10-deliver` | `gate.py $D --stage 10-deliver` | 交付 PPTX + `change-notes.md` + `deck-report.md` |

## 容易踩的点

1. **`--visuals-evidence` 必填**：选 `no` 也要写用户明确不插图的原话。
2. **模板选择不是风格参考**：先 `template_selector.py choose`，再提取、逐页映射、严格构建；未通过 `check_template.py` 与 `template_diff.py` 不得交付。
3. **模板差异报告绑定哈希**：代表页用 `build/template-diff-representative.json`，最终全套用 `build/template-diff.json`；源页、截图、模板或参考图变化即失效。
4. **装饰透明度不能压平**：继承装饰用 `decor_plate.py` 重建；渐变/图片填充等不支持项会明确失败，不能手写猜测底图。
5. **样张先出 1 张最高风险页**：用户确认后再并发批量生成其余已授权页面。
6. **`9-accept` 要四份基础报告**：`inspect.json`、`fonts/font-report.md`、`a11y/a11y.md`、`preview/contact.png`；模板项目另需最终模板遵循与差异报告。
7. **机器评分不等于审美批准**：`quality-score.json` 为 `ready-for-review` 后仍须用户确认真实画面。

## 两个 stage 参数

| 参数 | 工具 | 取值 |
| --- | --- | --- |
| `--stage` | `gate.py` | `0-visual` … `10-deliver` |
| `--stage` | `workflow_control.py` | `capacity` / `mapping` / `validation` |

同名但正交：前者查产物，后者记重试预算与耗时。
