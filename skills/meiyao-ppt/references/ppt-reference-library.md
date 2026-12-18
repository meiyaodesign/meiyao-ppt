# PPT 参考素材

随包参考图保存在 `assets/reference-library/`。目录沿用用户分类，索引使用分类和图像尺寸供检索。选择参考时，先按当前页面的类型和内容数量筛选，再打开原图确认结构和阅读顺序。

| 分类 | 图片数 |
| --- | ---: |
| 三段内容 | 41 |
| 二段内容 | 47 |
| 五段内容 | 32 |
| 人物介绍 | 6 |
| 六段内容 | 26 |
| 全套ppt | 15 |
| 内容简介 | 45 |
| 四段内容 | 56 |
| 图片排版 | 10 |
| 多段内容 | 34 |
| 封面 | 31 |
| 数据图表 | 13 |
| 时间流程 | 16 |
| 目录页 | 37 |
| 荣誉展示 | 6 |
| 表格排版 | 12 |
| 过渡页 | 51 |
| 逻辑图示 | 46 |

## 全套模板长图

`assets/reference-library/全套ppt/` 保留整张长图。做整套 PPT 时，可按同一模板观察封面、目录、过渡和正文之间的配色、字号层级与节奏。要借用某一页时，先放大查看对应区域，再结合单页分类找参考。

```bash
python3 "$SKILL/scripts/reference_index.py" \
  "$SKILL/assets/reference-library/_refs/references.json" --layout deck
```

## 检索方式

```bash
python3 "$SKILL/scripts/reference_index.py" \
  "$SKILL/assets/reference-library/_refs/references.json" --keyword 逻辑图示
python3 "$SKILL/scripts/reference_map.py" plan.json --out reference-map.md
# 需要完整逐页表时
python3 "$SKILL/scripts/reference_map.py" plan.json --out reference-map.md --full
```

默认只输出页数、候选覆盖和保存路径，减少大 deck 的上下文占用。

逐页映射默认使用这份索引，整套长图通过 `--layout deck` 单独查询。需要匹配特定段数时用目录名查询。任务另有参考目录时，可以对该目录运行 `reference_index.py`，把产出的索引传给 `reference_map.py --index`；额外索引与随包库合并，不替换默认库。`--no-builtin` 仅用于底层调试，受管任务不能借此跳过自动参考辅助。

默认优先用 `reference_sheets.py search --tone <dark|light> --color <主色> --out decks/<slug>/build/style-wall.jpg` 查看 **1 张** Top-12 选型墙大图，选定 1–2 个风格锚点并通过 `project_decisions.py reference-review` 以 `mode: "style-anchor"` 落盘（单页结构按 `layout-recipes.md` 决策，不再逐页开散图凑 30% 配额）；仅用户明确完全原创时用 `reference_policy: none` 跳过。
