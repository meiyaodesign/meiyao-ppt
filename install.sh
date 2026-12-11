#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
PLUGIN_DST="${HOME}/.gemini/config/plugins/meiyao-ppt"
ASSETS_DST="${HOME}/.meiyao-ppt-assets"
RELEASE_URL="${MEIYAO_ASSETS_URL:-https://github.com/meiyaodesign/meiyao-ppt/releases/latest/download/meiyao-ppt-assets.tar.gz}"
LOCAL_PACK=""
SKIP_ASSETS=0
SKIP_PIP=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --assets-pack) LOCAL_PACK="$2"; shift 2 ;;
    --skip-assets) SKIP_ASSETS=1; shift ;;
    --skip-pip) SKIP_PIP=1; shift ;;
    *) echo "Unknown option: $1"; exit 1 ;;
  esac
done

echo "==> [1/5] 检查基础环境..."
NODE_BIN="$(command -v node || true)"
if [[ -z "$NODE_BIN" ]]; then
  for cand in /opt/homebrew/bin/node /usr/local/bin/node; do
    [[ -x "$cand" ]] && NODE_BIN="$cand" && break
  done
fi
if [[ -z "$NODE_BIN" ]]; then
  echo "  [警告] 未检测到 Node.js，MCP 视觉工作台需要 Node.js 18+（可先安装 Node 后重跑 install.sh）"
  NODE_BIN="node"
else
  echo "  Node.js: $NODE_BIN ($("$NODE_BIN" -v))"
fi

PYTHON_BIN="$(command -v python3 || true)"
if [[ -z "$PYTHON_BIN" ]]; then
  echo "  [错误] 未检测到 python3，请先安装 Python 3.9+"
  exit 1
fi
echo "  Python: $PYTHON_BIN ($("$PYTHON_BIN" --version))"

if command -v soffice >/dev/null 2>&1 || [[ -x "/Applications/LibreOffice.app/Contents/MacOS/soffice" ]]; then
  echo "  LibreOffice: 已安装"
else
  echo "  [提示] 未检测到 LibreOffice（用于真实渲染校验与 PDF 导出），macOS 可运行: brew install --cask libreoffice"
fi

if [[ "$SKIP_PIP" -eq 0 ]]; then
  echo "==> [2/5] 安装 Python 依赖 (python-pptx / Pillow / PyMuPDF / lxml)..."
  "$PYTHON_BIN" -m pip install -q --upgrade python-pptx Pillow PyMuPDF lxml || \
    echo "  [提示] pip 自动安装未完全成功，如缺少依赖请手动运行: pip3 install python-pptx Pillow PyMuPDF lxml"
fi

echo "==> [3/5] 初始化共享资产库: $ASSETS_DST"
mkdir -p "$ASSETS_DST"
rsync -a "$REPO_DIR/assets/" "$ASSETS_DST/"

if [[ "$SKIP_ASSETS" -eq 0 ]]; then
  if [[ -n "$LOCAL_PACK" && -f "$LOCAL_PACK" ]]; then
    echo "  正在解压本地完整模板素材包: $LOCAL_PACK"
    tar -xzf "$LOCAL_PACK" -C "$ASSETS_DST"
  elif [[ ! -d "$ASSETS_DST/templates/decks" ]]; then
    echo "  正在从 GitHub Release 下载完整模板与参考库素材包..."
    echo "  ($RELEASE_URL)"
    TMP_TAR="$(mktemp -t meiyao-assets.XXXXXX.tar.gz)"
    if curl -fL --progress-bar "$RELEASE_URL" -o "$TMP_TAR"; then
      echo "  下载完成，正在解压到 $ASSETS_DST ..."
      tar -xzf "$TMP_TAR" -C "$ASSETS_DST"
      rm -f "$TMP_TAR"
    else
      rm -f "$TMP_TAR"
      echo "  [提示] 自动下载 Release 素材包失败（可能网络受限或尚未上传 Release）。"
      echo "         插件核心、2310 图标与编辑风/架构图母版已就绪；你也可以手动下载 meiyao-ppt-assets.tar.gz 后运行:"
      echo "         bash install.sh --assets-pack ~/Downloads/meiyao-ppt-assets.tar.gz"
    fi
  else
    echo "  已检测到本地模板库，跳过重复下载。"
  fi
fi

echo "==> [4/5] 安装 Antigravity 插件: $PLUGIN_DST"
mkdir -p "$PLUGIN_DST"
rsync -a --exclude='.git' --exclude='assets' --exclude='install.sh' "$REPO_DIR/" "$PLUGIN_DST/"

# Write machine-specific absolute node path into mcp_config.json
cat > "$PLUGIN_DST/mcp_config.json" <<JSON
{
  "mcpServers": {
    "meiyao-ppt-studio": {
      "command": "${NODE_BIN}",
      "args": ["\${PLUGIN_ROOT}/mcp-app/server.mjs"]
    }
  }
}
JSON

# Symlink shared assets into core skill
rm -rf "$PLUGIN_DST/skills/meiyao-ppt/assets"
ln -s "$ASSETS_DST" "$PLUGIN_DST/skills/meiyao-ppt/assets"

# Auto-build 18-category numbered visual selection sheets if reference-library is present
if [[ -d "$ASSETS_DST/reference-library/封面" && ! -f "$ASSETS_DST/reference-library/_sheets/manifest.json" ]]; then
  echo "  正在为参考图库生成 18 分类编号选型墙..."
  "$PYTHON_BIN" "$PLUGIN_DST/skills/meiyao-ppt/scripts/reference_sheets.py" build || true
fi

echo "==> [5/5] 自动同步到本机其他已安装 AI 宿主 (Codex / Qoder / Claude / .agents / DSH)..."
for host_dir in "$HOME/.codex/skills" "$HOME/.qoder-cn/skills" "$HOME/.qoder/skills" "$HOME/.claude/skills" "$HOME/.agents/skills"; do
  if [[ -d "$(dirname "$host_dir")" ]]; then
    mkdir -p "$host_dir/meiyao-ppt"
    rsync -a --exclude='assets' --exclude='__pycache__' "$PLUGIN_DST/skills/meiyao-ppt/" "$host_dir/meiyao-ppt/"
    rm -rf "$host_dir/meiyao-ppt/assets"
    ln -s "$ASSETS_DST" "$host_dir/meiyao-ppt/assets"
    echo "  [synced] $host_dir/meiyao-ppt"
  fi
done

DSH_MOUNTED=0
if [[ -d "$HOME/.dsh" && -d "$REPO_DIR/dsh-plugin" ]]; then
  DSH_PLUGIN_DST="$HOME/.dsh/plugins/dsh-plugin-meiyao-ppt"
  mkdir -p "$DSH_PLUGIN_DST"
  rsync -a --exclude='skill' "$REPO_DIR/dsh-plugin/" "$DSH_PLUGIN_DST/"
  rm -rf "$DSH_PLUGIN_DST/skill"
  ln -s "$PLUGIN_DST/skills/meiyao-ppt" "$DSH_PLUGIN_DST/skill"
  DSH_MOUNTED=1
  echo "  [synced] DeepSeek Harness 侧边栏插件 -> $DSH_PLUGIN_DST"
fi

echo ""
echo "✅ 安装完成！请重启 Antigravity，在左侧 Plugins →「没药 PPT 制作」或对话中直接使用。"
if [[ "$DSH_MOUNTED" -eq 1 ]]; then
  echo ""
  echo "🧩 检测到你已安装 DeepSeek Harness (DSH)！"
  echo "   若左侧栏尚未出现「没药 PPT 制作」模板选择页，请在 DSH 对话框发送以下一句话完成挂载（挂载后按 ⌘R 刷新）："
  echo "   👉 请用 plugin_manager 的 install_bundle 安装本地插件 ~/.dsh/plugins/dsh-plugin-meiyao-ppt"
fi
