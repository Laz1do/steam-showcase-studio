#!/usr/bin/env python3
"""Clean 5-step terminal wizard for Steam Showcase Skill (fallback when GUI/browser isn't used)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True

for _stream in (sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

SCRIPT_DIR = Path(__file__).resolve().parent
CLI_PATH = SCRIPT_DIR / "steam_showcase.py"
MEDIA_EXTS = {".mp4", ".webm", ".mov", ".mkv", ".avi", ".gif", ".png", ".apng", ".jpg", ".jpeg", ".webp"}
STATIC_EXTS = {".png", ".jpg", ".jpeg", ".webp"}


def find_latest_download() -> Path | None:
    dl = Path.home() / "Downloads"
    if not dl.exists():
        return None
    cands = [p for p in dl.iterdir() if p.is_file() and p.suffix.lower() in MEDIA_EXTS]
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return cands[0]


def main() -> int:
    print("==================================================")
    print("        Steam 展柜定制 · 5 步清晰终端向导")
    print("==================================================\n")

    # 0. 导入素材
    if len(sys.argv) > 1 and Path(sys.argv[1].strip("\"'")).exists():
        src = Path(sys.argv[1].strip("\"'")).resolve()
        print(f"[已导入素材] {src.name}")
    else:
        latest = find_latest_download()
        if latest:
            print(f"[自动发现 Downloads 最新素材] {latest.name}")
            custom = input("直接回车使用该文件，或拖入其他文件后回车: ").strip().strip("\"'")
            src = Path(custom).resolve() if custom else latest
        else:
            custom = input("请拖入视频 / GIF / 图片后回车: ").strip().strip("\"'")
            src = Path(custom).resolve()

    if not src.exists():
        print(f"错误：找不到文件 {src}")
        return 1

    is_still_input = src.suffix.lower() in STATIC_EXTS

    # 1. 展柜类型
    print("\n--- ① 选择展柜类型 ---")
    print("  [1] 艺术作品展柜（左 506 + 9px缝 + 右 100 双联）")
    print("  [2] 精选艺术展柜（单张 630px 完整大图）")
    print("  [3] 创意工坊展柜（766px 均分 5 格拼接）")
    print("  [4] 屏幕截图展柜（双联 506 + 9 + 100）")
    print("  [5] 指南展柜（612px 均分 4 格拼接）")
    mode = {"1": "artwork", "2": "featured", "3": "workshop", "4": "screenshot", "5": "guide"}.get(
        input("请选择 [1-5，默认 1]: ").strip() or "1", "artwork"
    )

    # 2. 是否动态
    print("\n--- ② 是否动态 ---")
    print("  [1] 动态展柜（视频保原动态 / 静图加动效）")
    print("  [2] 静态展柜（单帧高清，艺术/精选导出无损 24-bit PNG）")
    is_static = (input("请选择 [1-2，默认 1]: ").strip() or "1") == "2"

    extra_args: list[str] = []
    if is_static:
        extra_args.append("--static")
    elif is_still_input:
        print("  -> 静态图转动态预设（逗号可多选内置特效，回车默认 1）:")
        print("     [1] 呼吸 + 微光 + 星尘粒子")
        print("     [2] 呼吸 + 樱花飘落")
        print("     [3] 赛博故障 + 流光边框")
        print("     [0] 仅随背景动态（做隐形背景融合时选这个）")
        fx = input("     请选择 [1/2/3/0，默认 1]: ").strip() or "1"
        if fx == "1":
            extra_args += ["--duration", "4.0", "--fps", "16", "--effect", "breathe,glow,particles"]
        elif fx == "2":
            extra_args += ["--duration", "4.0", "--fps", "16", "--effect", "breathe,particles", "--effect-opt", "particles_style=sakura"]
        elif fx == "3":
            extra_args += ["--duration", "3.5", "--fps", "16", "--effect", "glitch,frame"]

    # 3. 是否抠图 & 背景融合
    print("\n--- ③ 是否抠图 & 融合 Steam 背景 ---")
    print("  [1] 不抠图（保留原画面）")
    print("  [2] AI 动漫抠图 (isnet-anime) + 自动融合我当前 Steam 主页背景")
    print("  [3] 暗底去黑 + 自动融合我当前 Steam 主页背景")
    cut = input("请选择 [1-3，默认 1]: ").strip() or "1"
    if cut in ("2", "3"):
        blend = "ai" if cut == "2" else "auto-dark"
        bg_in = input("背景来源（直接回车=自动同步你当前 Steam 主页，或贴入路径/直链）: ").strip().strip("\"'") or "auto"
        input_args = ["--bg", bg_in, "--fg", str(src), "--blend", blend]
    else:
        input_args = ["-i", str(src)]

    # 4. 可选文字水印
    print("\n--- ④ 可选构图与文字（直接回车跳过） ---")
    height_in = input("指定展柜高度像素（留空按原比例）: ").strip()
    if height_in.isdigit():
        extra_args += ["--height", height_in]
    title_in = input("画面标题文字（留空不加）: ").strip()
    if title_in:
        extra_args += ["--title", title_in]

    # 5. 上传与自动装柜
    print("\n--- ⑤ 输出与 Steam 自动化 ---")
    print("  [1] 一键生成 + 自动上传 + 自动装进 Steam 展柜（0 点击）")
    print("  [2] 一键生成 + 自动上传（手动去展柜挑）")
    print("  [3] 仅生成本地文件与离线预览页")
    dep = input("请选择 [1-3，默认 1]: ").strip() or "1"
    if dep == "1":
        extra_args += ["--upload", "--auto-equip"]
    elif dep == "2":
        extra_args += ["--upload"]

    tag = "static" if is_static else "anim"
    out_dir = src.parent / f"steam_{mode}_{tag}_{src.stem[:20]}"
    cmd = [sys.executable, "-B", str(CLI_PATH), "build", "-m", mode, "-o", str(out_dir)] + input_args + extra_args
    print(f"\n开始执行，输出目录: {out_dir}\n")
    ret = subprocess.call(cmd)
    if ret == 0:
        preview = out_dir / "preview.html"
        print("\n================================================")
        print(f"  成品目录: {out_dir}")
        if preview.exists():
            print("  请复制下方本地预览页地址到浏览器打开:")
            print(f"  {preview.as_uri()}")
        print("================================================")
    return ret


if __name__ == "__main__":
    code = main()
    input("\n按回车键退出...")
    raise SystemExit(code)
