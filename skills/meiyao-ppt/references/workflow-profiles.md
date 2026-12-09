# 分层流程与增量执行

目标是用真实复杂度决定工作量，而不是所有任务都跑同一套全量流程。分层只调整代表页数量、方向比较和参考复用粒度，不跳过大纲、参考门禁、真实 PPTX 验证或用户批准。

## 选择 profile

```bash
python3 "$SKILL/scripts/workflow_profiles.py" recommend --deck decks/<slug>
python3 "$SKILL/scripts/workflow_profiles.py" set --deck decks/<slug> \
  --profile standard --reason "常规汇报，保留代表页验证"
python3 "$SKILL/scripts/workflow_profiles.py" show --deck decks/<slug>
```

| Profile | 适用 | 方向 | 代表页 | 参考复用 |
| --- | --- | --- | --- | --- |
| `quick` | 短篇幅、无复杂表格/图表/多图 | 1 版 | 1 个最高风险页 | 同页型复用已看参考 |
| `standard` | 默认 | 按未解决问题决定，不机械三版 | 2–3 个 | 页型复用，复杂页单独看 |
| `deep` | 长篇幅、复杂证据、强品牌或用户要求 | 3 个结构不同方向 | 4–6 个 | 逐页审阅并记录迁移 |

`gate.py` 默认读取 `plan/workflow-profile.json`；没有记录时用 `standard`。`deep` 默认要求三版，其他默认一版；显式 `--variants` 可覆盖。

## 增量缓存

HTML 渲染和 Visual QA 支持按页缓存。缓存键包含 HTML、直接引用的 CSS/图片/脚本内容；任一变化只重跑受影响页面。

```bash
python3 "$SKILL/scripts/render_pages.py" 'decks/<slug>/slides/*.html' \
  --out decks/<slug>/build/shots --deck decks/<slug> --incremental

python3 "$SKILL/scripts/visual_qa.py" 'decks/<slug>/slides/*.html' \
  --out decks/<slug>/build/visual --json decks/<slug>/build/visual/report.json \
  --deck decks/<slug> --incremental --fail-on error

python3 "$SKILL/scripts/incremental_cache.py" dirty --deck decks/<slug> \
  --stage render-pages --out decks/<slug>/build/shots 'decks/<slug>/slides/*.html'
```

- 只改一页时，用 `render_plan.py --only` 或直接修改该页源文件，再增量渲染/QA。
- `build_deck.py` 已缓存底板与对象规格；最终 PPTX 仍需整体重建，但不再重复渲染所有未变页面。
- 字体、模板、渲染引擎、全局样式或素材变化时，删除对应 `build/cache/<stage>.json` 或强制全量重跑。
- 大纲内容、页序、模板或视觉方向变化时，先按原门禁使旧批准失效，不能只靠缓存跳过重新确认。

## 阶段耗时

`workflow_control.py run` 会把每轮持续时间写入 `build/workflow-timings.json`。

```bash
python3 "$SKILL/scripts/workflow_control.py" run --deck decks/<slug> \
  --stage validation --issue "代表页导出" --strategy "修正源文件" --timeout 120 \
  -- python3 "$SKILL/scripts/build_deck.py" --src decks/<slug>/representative \
     --out decks/<slug>/build/representative.pptx
```

连续查看耗时分布，先优化占比最高的阶段；没有实际耗时数据时不凭感觉重写流程。
