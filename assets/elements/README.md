# 视觉元素库

这里放**可复用的视觉元素**：图标、3D 插图、图示节点、装饰、数据可视化、图片处理。

- 分类、sidecar 格式、可编辑性规则：`references/visual-elements-taxonomy.md`
- 抽取脚本：`scripts/extract_elements.py`

## 状态

- `pilot`：自动/半自动抽取，待确认；
- `approved`：确认可复用，移到 `<kind>/`；
- `rejected`：裁切错、太糊、风格不搭；
- `deprecated`：被新元素替代。

## 原则

- 颜色不是分类维度；`palette/tone` 只是 metadata。
- 图标/图示优先原生/SVG，3D 插图按材质成套使用。
- 一套 deck 只用一个图标家族、一个 3D 材质、一套图示风格。
