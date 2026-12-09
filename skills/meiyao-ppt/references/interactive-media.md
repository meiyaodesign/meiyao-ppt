# 进阶互动与富媒体能力（按需加载）

本文件仅在用户**提供了 `.mp4` / `.glb` 素材**，或**明确点名需要视频背景、3D 模型、交互点击跳转、Morph 平滑切换**时读取；常规静态汇报无需加载，不增加平时上下文开销。

---

## 1. 原生全屏视频背景（`video_bg`）

在 `<script id="__native" type="application/json">` 中声明 `kind: "video_bg"`，由 `build_deck.py` 嵌入本地 MP4，自动置底（位于所有原生文字/卡片下方）并写入 OOXML **自动播放 + 无限循环 + 静音**：

```json
{
  "objects": [
    {
      "kind": "video_bg",
      "src": "assets/cover-bg.mp4",
      "poster": "assets/cover-poster.jpg",
      "rect": [0, 0, 1600, 900],
      "autoplay": true,
      "loop": true,
      "mute": true
    }
  ]
}
```

- `poster` 可省略：若省略，构建时优先用 `ffmpeg` 抽取第 1 帧作为封面帧，避免在未放映或 PDF 导出时出现黑框。
- 建议视频时长 5–12 秒、720p/1080p H.264 编码、体积 ≤ 15 MB，避免 PPTX 过大卡顿。
- 若使用 AI 生成产品广告背景视频，建议**先生成产品三视图（正面/侧面/背面）**作为唯一外观参考，再写分段运镜提示词（如 `00:00-00:03.50 特写上移 → 00:03.50-00:06.30 后拉全景`）以保证外观一致性。

---

## 2. 原生 3D 模型嵌入（`model_3d`，支持 `.glb`）

在 `__native` 中声明 `kind: "model_3d"`，写入官方 OOXML `mc:AlternateContent`：
- **PowerPoint 2019+/365 与新版 WPS**：直接渲染可 360° 旋转、缩放的交互式 `.glb` 3D 模型；
- **LibreOffice 预览 / 旧版 Office**：自动回退显示 `poster` 静态高清图，绝不报错或空白。

```json
{
  "objects": [
    {
      "kind": "model_3d",
      "src": "assets/substation.glb",
      "poster": "assets/substation-preview.png",
      "rect": [72, 168, 680, 580],
      "alt": "变电站 3D 结构模型"
    }
  ]
}
```

- 交付说明中必须提示用户：3D 实时旋转需在 PowerPoint 2019+/365 或新版 WPS 中打开体验；PDF / LibreOffice 预览显示的是静态降级图。

---

## 3. 原生幻灯片内交互跳转（`data-jump`）

给任意 HTML 卡片、按钮或热点元素加上 `data-jump` 属性，`build_deck.py` 会自动挂接 PowerPoint 原生 `ppaction://hlinksldjump` 内部跳转（**100% 兼容全部版本 PowerPoint / WPS / Keynote**）：

- `data-jump="5"`：点击跳转到第 5 页（1-based）；
- `data-jump="1"` / `data-jump="first"`：返回首页/总览页；
- `data-jump="next"` / `data-jump="prev"` / `data-jump="last"`：前后/末页跳转。

**典型场景**：
1. **15 页以上大稿目录页**：给每个章节卡片加 `data-jump="<章节起始页>"`，并在章节页右上角放一个轻量「返回目录」胶囊（`data-jump="2"`）。
2. **设备/结构互动拆解页**：总览图上放多个编号热点按钮（`data-jump="4"`、`data-jump="5"`），每个详情页右上角放「返回总览」（`data-jump="3"`）。

---

## 4. 平滑切换动画（`--animate morph`）

在 `build_deck.py --animate morph` 或 `add_animations.py deck.pptx --preset morph` 中启用：
- 写入 `<mc:AlternateContent>` 封装的 `<p159:morph option="byObject"/>`，老版软件自动平滑降级为 `fade`。
- 适合**路线推进、架构图局部放大、3D 模型多角度旋转、数据对比变形**；常规汇报仍默认使用 `executive`。

---

## 5. 开源免版权素材站速查

### 免费开源 3D 模型（`.glb` / `.gltf`）
| 平台 | 适用内容 | 授权说明 |
| --- | --- | --- |
| **Poly Haven** | 写实场景与道具 | 全站 CC0（可商用免署名） |
| **ambientCG** | 扫描模型与 PBR 材质 | 全站 CC0 |
| **Kenney** | 低模工业/建筑/游戏素材 | 素材页 CC0 |
| **Smithsonian 3D** | 科普/航天/文物模型 | 筛选 CC0 |
| **Sketchfab** | 综合 3D 模型（含电力设备/机械） | 需逐个确认 CC0 / CC BY 授权 |

### 免费商用背景视频（`.mp4`）
| 平台 | 适用内容 | 授权说明 |
| --- | --- | --- |
| **Pexels Videos** | 办公/科技/城市/自然空镜 | 免费商用 |
| **Pixabay Videos** | 科技光效/自然/动画循环 | 免费商用 |
| **Mixkit** | 广告空镜/极简背景 | 按页确认免费商用授权 |
| **Dareful / NASA Media** | 4K 航拍 / 太空与地球 | CC BY 4.0 / 遵守 NASA 规范 |
