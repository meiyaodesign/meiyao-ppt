# Windows 安装与使用

目标：在 Windows 10/11 上跑通 meiyao-ppt 的完整链路（摄取 → 方向 → 渲染 → 可编辑 PPTX → 验收）。

## 1. 前置

- Python 3.10+（安装时勾选 **Add python.exe to PATH**）
- Google Chrome 或 Microsoft Edge（任一即可）
- Git 可选；没有就用解压后的文件夹

## 1.5 验证自带字体

```powershell
Get-ChildItem "$env:USERPROFILE\.qoder-cn\skills\meiyao-ppt\assets\fonts"
```

应看到 7 个 `.otf/.ttf`。脚本优先读这里，Windows 不装字体也能直接生成。

## 2. 放到 agent 的 skills 目录

Qoder Desktop：

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.qoder-cn\skills" | Out-Null
Copy-Item -Recurse meiyao-ppt "$env:USERPROFILE\.qoder-cn\skills\"
```

Claude Code：

```powershell
New-Item -ItemType Directory -Force "$env:USERPROFILE\.claude\skills" | Out-Null
Copy-Item -Recurse meiyao-ppt "$env:USERPROFILE\.claude\skills\"
```

确认：

```powershell
Test-Path "$env:USERPROFILE\.qoder-cn\skills\meiyao-ppt\SKILL.md"
```

## 3. 安装依赖

```powershell
cd "$env:USERPROFILE\.qoder-cn\skills\meiyao-ppt"
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`requirements.txt` 已包含 PDF 用的 `pypdfium2`。想更快可加 `pymupdf`。

## 4. 字体

**默认已随包带字体**：`assets/fonts/` 里有 7 个 starter 需要的字体，脚本会优先使用，
Windows 上不需要额外安装就能渲染和生成。

三种情况：

1. **直接用自带字体**（推荐）：什么都不用做，`font_paths.py` 会优先读
   `meiyao-ppt\assets\fonts\`。
2. **想装进系统**：双击 `assets\fonts\*.otf/.ttf` → 安装，或用
   `python scripts\font_pack.py` 生成字体包后运行 `install-fonts.bat`。
3. **不想用这些字体**：用系统字体替代：
   ```powershell
   python scripts\font_fallback.py decks\demo\slides --out decks\demo\slides-fallback
   ```
   中文映射到 Microsoft YaHei，西文映射到 Arial。

跑一次路径修复（把 starter 里的 @font-face 指到实际字体）：

```powershell
python scripts\fix_font_paths.py
```

## 5. 环境自检

```powershell
python scripts\doctor.py --strict
```

必须全 OK 的项：

- `python`、`pptx`、`PIL`、`lxml`
- `chrome`（Chrome 或 Edge）
- 字体
- 磁盘 ≥ 2GB

可选但建议：

- `libreoffice`：真实渲染回归
- `pypdfium2`：PDF 摄取
- `pymupdf`：更快的 PDF 摄取

## 5.5 可选模板浏览

模板浏览不是所有任务必经步骤；单页内页优先按比较、流程、数据等页型找参考。需要选模板时，Qoder Desktop 优先在会话内选择，不弹网页。代理取得 Canvas 的 `artifactDirectory` 后运行：

```powershell
python scripts\template_selector.py canvas --out "<artifactDirectory>" --deck decks\demo
```

Canvas 内嵌配置数量的真实封面，选择会回填聊天，再记录：

```powershell
python scripts\template_selector.py choose t10 --deck decks\demo
```

Canvas 不可用时才使用网页回退：

```powershell
python scripts\template_selector.py open
python scripts\template_selector.py record "$env:USERPROFILE\Downloads\template-selection.json" --deck decks\demo
```

模板封面已随包提供，Windows 不需要 Quick Look 或前端服务。模板模式自动锁定一版到底；图片生成先出代表页样张，确认后才批量。代表页用 `validate_representative.py` 验证原生对象、图表数据与真实渲染；不生成图片时用 `template_assets.py` 沿用模板图并写版权与替换提醒。只有重新生成封面或做真实 PPTX 渲染时才需要 LibreOffice。

## 6. 跑一个最小例子

```powershell
$env:SKILL = (Get-Location).Path

python scripts\doc_ingest.py "$env:USERPROFILE\Desktop\汇报.docx" --out decks\demo\ingest
python scripts\plan_deck.py decks\demo\ingest\content.json --out decks\demo\plan
python scripts\render_plan.py decks\demo\plan\plan.json --out decks\demo\slides --tone light
python scripts\build_deck.py --src decks\demo\slides --out decks\demo\demo.pptx --title "汇报" --editable-report decks\demo\build\editable.md --jobs 3
python scripts\preview_deck.py decks\demo\demo.pptx --out decks\demo\preview --contact
```

如果只做快速验证，quick 模式只跳过三套方向代表页，不跳过自动参考审阅；正式交付先在页面设计入口选择内置模板或自定义方向，模板自动执行一版到底，自定义默认先检索内置参考库并完成逐页审阅，再选三版 / 一版，并统一确认是否为封面、过渡页等生成图片。构建遇到无法原生还原的元素会退出码 2，按提示写 `fallback-policy.json`（`raster` 转独立 PNG / `degrade` 降级）后用 `--fallback-policy` 重跑。

## 7. Windows 上与 macOS 的差异

| 能力 | Windows | 说明 |
| --- | --- | --- |
| HTML→PNG 渲染 | Chrome / Edge | 自动探测，可用 `MEIYAO_CHROME` 指定 |
| PDF 摄取 | PyMuPDF / pypdfium2 / pdfplumber | 不需要 macOS PDFKit |
| 字体目录 | `%LOCALAPPDATA%\Microsoft\Windows\Fonts` | 也支持 `assets\fonts\` |
| 真实渲染 | LibreOffice | 没有时只跳过真实渲染回归 |
| WPS 兼容性 | `wpscli` 在 PATH 时可用 | 不是必需 |
| 图片 OCR/标签 | 跳过 | Vision 仅 macOS；主流程不依赖 |
| PowerPoint 原生导出 | 可选（pywin32） | 建议直接用 LibreOffice |

## 8. 常见问题

**`python` 不是内部或外部命令**  
重装 Python 勾选 Add to PATH，或用 `py -3` 代替 `python`。

**找不到 Chrome**  
装 Chrome 或 Edge；或设置：
```powershell
$env:MEIYAO_CHROME = "C:\Program Files\Google\Chrome\Application\chrome.exe"
```

**PDF 读取失败**  
```powershell
python -m pip install pypdfium2
```
仍失败就把 PDF 在 Word/WPS 里另存为 `.docx`，或导出页面图。

**字体仍不对**  
```powershell
python scripts\check_fonts.py decks\demo\slides --out build\fonts --strict
python scripts\fix_font_paths.py
```
或用 `font_fallback.py` 生成替代字体版本。

**路径里有空格/中文**  
所有脚本已用 `pathlib` 和 URL 编码处理；如果自定义命令，记得给路径加引号。

**PowerShell 里 `$SKILL` 为空**  
PowerShell 用 `$env:SKILL`，或直接写绝对路径：
```powershell
python "$env:USERPROFILE\.qoder-cn\skills\meiyao-ppt\scripts\doctor.py" --strict
```
