# 视觉元素库：图标、3D、图示、装饰

版式参考解决“页面怎么排”，视觉元素库解决“页面里放什么”。两者和颜色分离：颜色只是 skin，元素要有自己的语义、风格和可编辑性。

## 四层结构

| 层 | 回答 | 产物 |
| --- | --- | --- |
| 内容关系 | 这页讲什么关系 | `relation` / `evidence` / `content_shape` |
| 版式骨架 | 怎么组织信息 | `assets/layouts/registry.json` + `compose.py` |
| 视觉元素 | 用什么图标、3D、图示、装饰 | `assets/elements/` + `visual_kit.py` |
| 风格 skin | 什么颜色、字体、材质 | `assets/styles/*.css` |

## 元素分类

| kind | family 示例 | 用途 | 可编辑性 |
| --- | --- | --- | --- |
| `icon` | line / solid / duotone / 3d | 功能、能力、场景标签 | 优先 SVG / 原生形状，颜色可改 |
| `illustration-3d` | isometric-platform / network-sphere / ai-orb / device / cube-stack | 平台、AI、设备、数据主视觉 | 栅格图，透明背景；按材质成套 |
| `diagram` | layered-platform / hub-spoke / network / quadrant / pyramid / timeline / swimlane | 架构、流程、层级、时间 | 优先原生形状 + 连接线 |
| `decoration` | grid / glow / particle / frame / ribbon / number | 节奏、层次、品牌感 | 页面背景饰可进 data-bg 底图；模块级装饰用原生形状 |
| `data-viz` | kpi-ring / bar / line / gauge / funnel | 指标、趋势、转化 | 原生图表优先；复杂样式用图 |
| `image-treatment` | device-frame / annotation-pin / spotlight / before-after | 截图、照片、对比 | 图片 + 标注形状 |

## Sidecar 格式

每张元素图旁边放同名 `.md`：

```markdown
element: diagram-layered-platform
kind: diagram
family: layered-platform
semantics: platform, architecture, data
style: flat-tech
palette: green-white
background: light
usage: 平台/技术架构页；借分层、左右侧栏、依赖箭头
avoid: 模块超过 12 个；连线交叉；每层都放解释
isolated: false
status: pilot
source: 逻辑图示/<原图文件名>.jpg
crop: 0.02,0.04,0.98,0.96
notes: 先作为参考板，后续可拆成 3 层原生形状
```

## 可编辑性规则

1. 图标优先用 SVG / 原生形状，保证换色不糊；不要把整套图标烧成一张 PNG。
2. 图示节点、箭头、泳道优先原生形状和连接线；只有页面背景装饰可进底图，模块级复杂装饰需原生或转独立 PNG（先询问）。
3. 3D 插图是栅格资产，按材质/光照成套使用；不要给 chrome 物件硬调成 matte。
4. 真实截图保留原图，加标注针/聚光圈/设备框；不要重绘 UI。
5. 装饰有预算：低密度页最多 1 种，高密度页可以没有。

## 一致性规则

- 一套 deck 只用一个图标家族（线宽、圆角、透视一致）。
- 一套 deck 只用一个 3D 材质/光照（matte / chrome / glass / neon 不混）。
- 图示节点半径、连接线粗细、箭头样式固定。
- 一页最多一个 3D 主视觉；不要每页都放。
- 颜色变化只通过 skin / 元素色板，不改变元素结构。

## 元素选择（visual_kit）

`visual_kit.py` 在版式选定后决定元素，并把 `hero_element` 写进 `plan.kitted.json`：

```bash
python3 scripts/compose.py plan/plan.json --out composition --skin l4
python3 scripts/visual_kit.py composition/plan.composed.json --out composition --kit tech-clean
python3 scripts/render_plan.py composition/plan.kitted.json --out slides --style l4
```

- 一套 deck 只选一个 kit：`tech-clean` / `editorial` / `data-dense` / `dark-cinema`（见 `assets/elements/kits.json`）。
- 平台/架构 → layered-platform / hub-spoke / isometric-platform；
- AI/算法 → network-sphere / ai-orb / neural nodes；
- 数据 → kpi-ring / bar / funnel；
- 流程 → line icons + arrows / swimlane；
- 安全/可信 → shield / glass / lock；
- 证据 → screenshot + annotation pins / spotlight；
- 观点 → 大数字、引号、留白，不放 3D。

选择时看：语义匹配、风格匹配、内容密度、页面角色、历史成功率、多样性；颜色不参与。

## 内置语义图标

`assets/elements/icon-library.json` 提供 12 个统一线框图标，覆盖目标、数据、安全、流程、团队、文档、云、AI、检查、警告、设置与搜索。美化与生成在合理空白处优先使用这些图标；`quality_loop.py icon-plan` 会根据页面语义和 Visual QA 的空白指标给出放置建议。

图标只补充语义与节奏，不替代证据；一套 deck 只用一个家族。外部 SVG 由构建管线转成独立 PNG，文字、卡片、表格和图表仍保持原生可编辑。

## 抽取流程

```bash
# 1. 在 manifest 里写源图、裁切框、元素元数据
python3 scripts/extract_elements.py \
  decks/<slug>/element-manifest.json \
  --ref-root assets/reference-library --out decks/<slug>/candidate-elements

# 2. 看 contact.png / contact-<kind>.png，人工确认
# 3. 确认后的元素移到 elements/<kind>/，把 status 从 pilot 改成 approved
# 4. 需要透明背景的 3D 元素，在 manifest 里加 "cutout": true
```

## 状态

- `pilot`：自动/半自动抽取，待人工确认；
- `approved`：已确认可复用；
- `rejected`：裁切错、太糊、风格不搭；
- `deprecated`：被新元素替代。

## 边界

- 元素库不是“自动抠图神器”：复杂 3D 场景、文字密集截图仍需要人工框选。
- 参考图里的品牌 logo、水印、二维码不进元素库。
- 颜色/材质是元素属性，不是目录；同一元素可以有多套 skin。
- 先保证元素能被复用，再谈自动生成；不要先写生成器再补素材。
