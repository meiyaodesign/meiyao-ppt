# 字体目录（随 skill 分发）

这里放了 starter 实际用到的 7 个字体文件，Windows 用户开箱即用，不依赖系统是否装过：

| 文件 | 用途 | 授权 |
| --- | --- | --- |
| `AlibabaPuHuiTi-3-55-Regular.otf` | 中文正文 | 阿里巴巴普惠体，免费商用 |
| `AlibabaPuHuiTi-3-105-Heavy.otf` | 中文标题 | 同上 |
| `AlibabaPuHuiTi-3-115-Black.otf` | 封面大标题 | 同上 |
| `D-DIN-PRO-500-Medium.otf` | 西文数字/标签 | OFL（见字体内嵌 license） |
| `D-DIN-PRO-900-Heavy.otf` | 西文大数字 | OFL |
| `Montserrat-Black.otf` | 英文水印/标题 | OFL |
| `BebasNeue-Regular.ttf` | 英文窄体标题 | OFL |

`font_paths.py` 会自动优先从这里找字体，无需安装到系统目录。

## 注意

- 这些字体 `fsType=4`（仅预览/打印嵌入），**不能合法嵌入可编辑 PPTX**。交付时用 `font_pack.py` 打字体包，或 `font_fallback.py` 生成系统字体版本。
- 如果只分享 skill 给朋友自用，字体随包保留即可；不要把字体单独再分发。
- 想减小包体，可以删除本目录，改让朋友自己安装字体或跑 `font_fallback.py`。
