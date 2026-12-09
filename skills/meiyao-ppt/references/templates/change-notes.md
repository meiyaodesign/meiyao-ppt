# 重要变更说明

- 交付文件：
- 页数：
- 设计方向：内置模板（`template-selection.json`，一版到底）/ 自定义 A / B / C / 一版（`direction-approved.md`）
- 大纲插图范围：`outline-approval.json`（页码 ___）
- 图片策略：按内容重做 / 沿用模板图片 / 现有授权素材（`image-policy.md`）
- 图片样张：`image-samples.json`（确认后才允许批量生成）
- 代表页验证：`build/representative-validation.json`（原生对象、图表数据、编辑回写、真实渲染）
- 模板遵循度：`build/template-adherence.json`（CSS、主题、版式、母版、逐页映射、素材与并排目检）
- 模板图片交付提醒：沿用模板图片时已提醒检查版权、品牌适配与替换
- 风格 / 色调：
- 模板继承：无 / `brand-template.pptx`（版式 ___；母版 logo/页脚保留；全屏遮挡已删 ___ 个）
- 日期：

## 内容变化

| 页码 | 变化 | 原因 | 来源 |
| --- | --- | --- | --- |
|  | 拆页 / 合并 / 未上屏 / 改写 |  |  |

## 版式降级

| 页码 | 计划版式 | 实际版式 | 原因 |
| --- | --- | --- | --- |
|  |  |  |  |

## 视觉调整

- 字体：
- 配色：
- 主视觉：
- 原生对象：

## 验收

- [ ] 内容保真：上屏内容可追到来源，未上屏在备注；`check_story` / `check_numbers` 已处理
- [ ] 视觉可读：lint + visual QA 零 error，layout consistency 无漂移，preview 无压字/溢出/越界
- [ ] 文件可用可编辑：文字原生文本框，表格/图表原生对象，备注齐全；`inspect --strict` 无越界
- [ ] 丢字校验：`verify_text --strict` 零缺失（含表格单元格 / 图表标签）
- [ ] 模板继承：母版/版式/主题/logo/页脚保留；空占位符已清；重复 logo 已用 `--skip-class` 跳过
- [ ] 字体：`check_fonts --strict` 通过，目标机器字体已确认；`font-pack.zip` 已附上
- [ ] 无障碍：`a11y_deck` 的 alt / 表头 / 语言 / 阅读顺序 / 小字已处理
- [ ] PDF：`render_pdf.py` 生成，文字可选
- [ ] 真实渲染确认（LibreOffice / PowerPoint / Keynote，代表页 + 最终稿）；有 PowerShell/Keynote 时也做了原生对比
- [ ] `gate.py --all` 通过；`sensitive.py` 无命中；`deck-report.md` 验收提示全部为 `[x]`
