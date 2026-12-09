#!/usr/bin/env python3
"""Fast partial-slide hotfix loop: lint edited pages -> cached rebuild -> partial real-render.

Saves 80%+ time and tokens when revising 1-3 slides in a large deck (e.g. 20-36 slides)
after review feedback, without re-rendering or re-auditing untouched pages.

Usage:
    python3 scripts/hotfix_slide.py --src slides/ --out deck.pptx --pages 7,14 \\
        [--animate executive] [--safe-font] [--real-out real/]
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


def parse_pages(raw: str, total: int) -> list[int]:
    out: list[int] = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            lo, hi = int(a), int(b)
            out.extend(range(lo, hi + 1))
        else:
            out.append(int(part))
    valid = sorted({p for p in out if 1 <= p <= total})
    if not valid:
        raise SystemExit(f"有效页码为空（输入: {raw!r}，总页数: {total}）")
    return valid


def run_step(cmd: list[str], label: str) -> None:
    print(f"[hotfix] {label}: {' '.join(cmd)}")
    r = subprocess.run(cmd)
    if r.returncode != 0:
        raise SystemExit(f"[hotfix] 失败（{label}，退出码 {r.returncode}）")


def main() -> None:
    ap = argparse.ArgumentParser(description="局部页极速热修：仅质检+局部渲染改动页，复用未改页缓存")
    ap.add_argument("--src", required=True, help="HTML slides 目录")
    ap.add_argument("--out", required=True, help="输出 PPTX 路径")
    ap.add_argument("--pages", required=True, help="改动的 1-based 页码，如 7 或 4,7,12-13")
    ap.add_argument("--real-out", default="", help="局部真实渲染输出目录（默认与 out 同级 real/）")
    ap.add_argument("--animate", default="", help="可选：executive / storytelling / minimal")
    ap.add_argument("--safe-font", action="store_true", help="将字体映射为微软雅黑（Windows 兼容）")
    ap.add_argument("--jobs", type=int, default=4, help="并行构建数（默认 4）")
    ap.add_argument("--skip-lint", action="store_true", help="跳过单页静态 lint")
    args = ap.parse_args()

    src = Path(args.src).resolve()
    out = Path(args.out).resolve()
    if not src.is_dir():
        raise SystemExit(f"slides 目录不存在: {src}")
    htmls = sorted(p for p in src.iterdir() if p.suffix.lower() == ".html" and not p.name.startswith("_"))
    if not htmls:
        raise SystemExit(f"slides 目录中未找到 HTML 文件: {src}")

    pages = parse_pages(args.pages, len(htmls))
    pages_csv = ",".join(str(p) for p in pages)
    target_htmls = [str(htmls[p - 1]) for p in pages]
    real_out = Path(args.real_out).resolve() if args.real_out else (out.parent / "real")

    # 1. Partial lint only on edited HTML files
    if not args.skip_lint:
        lint_script = HERE / "lint_pages.py"
        if lint_script.exists():
            run_step([sys.executable, str(lint_script), *target_htmls], f"lint {len(target_htmls)} edited page(s)")

    # 2. Cached full deck rebuild (untouched slides hit plate cache in milliseconds)
    build_cmd = [
        sys.executable, str(HERE / "build_deck.py"),
        "--src", str(src),
        "--out", str(out),
        "--verify-text",
        "--jobs", str(max(1, args.jobs)),
    ]
    if args.animate:
        build_cmd += ["--animate", args.animate]
    if args.safe_font:
        build_cmd.append("--safe-font")
    run_step(build_cmd, "cached build_deck")

    # 3. Partial real render ONLY for modified pages
    run_step(
        [sys.executable, str(HERE / "real_render.py"), str(out), "--out", str(real_out), "--pages", pages_csv],
        f"partial real_render ({pages_csv})",
    )

    print("\n[hotfix] 完成！请用 read_file 抽检以下局部渲染图：")
    for p in pages:
        png = real_out / "pages" / f"p{p}.png"
        print(f"  - 第 {p} 页: {png} ({'存在' if png.exists() else '未找到'})")


if __name__ == "__main__":
    main()
