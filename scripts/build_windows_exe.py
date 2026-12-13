#!/usr/bin/env python3
"""Build standalone Windows single-file executables (`full` & `lite`) via PyInstaller.

Usage:
    python -B scripts/build_windows_exe.py                  # builds full edition (SteamShowcaseStudio-win64.exe)
    python -B scripts/build_windows_exe.py --variant lite   # builds no-AI slim edition (SteamShowcaseStudio-win64-lite.exe)
    python -B scripts/build_windows_exe.py --variant both   # builds both + combined SHA256SUMS.txt
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import List, Optional

from PIL import Image, ImageDraw

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = REPO_ROOT / "build"
DIST_DIR = REPO_ROOT / "dist"
EXE_NAME = "SteamShowcaseStudio-win64"
LITE_EXE_NAME = "SteamShowcaseStudio-win64-lite"


def generate_app_icon(ico_path: Path) -> Path:
    """Render our minimalist 3-color icon into a crisp multi-size Windows .ico."""
    ico_path.parent.mkdir(parents=True, exist_ok=True)
    base = Image.new("RGBA", (256, 256), (0, 0, 0, 0))
    draw = ImageDraw.Draw(base)

    # Light rounded square base
    draw.rounded_rectangle([8, 8, 248, 248], radius=54, fill=(246, 247, 250, 255), outline=(216, 220, 226, 255), width=4)
    # Dark obsidian body
    draw.rounded_rectangle([54, 52, 202, 200], radius=38, fill=(28, 30, 34, 255))
    # Coral accent core (#E84C4F)
    draw.rounded_rectangle([88, 86, 168, 166], radius=22, fill=(232, 76, 79, 255))
    # Minimalist white 2-piece showcase glyph (main + side bar)
    draw.rounded_rectangle([104, 104, 134, 148], radius=6, fill=(255, 255, 255, 255))
    draw.rounded_rectangle([142, 104, 152, 148], radius=4, fill=(255, 255, 255, 230))

    base.save(ico_path, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return ico_path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


EXCLUDED_MODULES = [
    "tkinter",
    "_tkinter",
    "tcl",
    "tk",
    "unittest",
    "pydoc",
    "doctest",
    "test",
    "lib2to3",
    "distutils",
    "idlelib",
    "turtle",
    "turtledemo",
    "matplotlib",
    "scipy",
    "pandas",
    "IPython",
    "jupyter",
    "pytest",
    "setuptools",
    "pkg_resources",
    "wheel",
    "pip",
    "xmlrpc",
    "ftplib",
    "imaplib",
    "poplib",
    "smtplib",
    "telnetlib",
    "curses",
    "sqlite3.test",
    "email.test",
    "PIL.ImageTk",
    "playwright.async_api",
]

FULL_EXTRA_EXCLUDES = [
    "onnxruntime.tools",
    "onnxruntime.transformers",
    "onnxruntime.quantization",
    "onnxruntime.training",
]

LITE_EXTRA_EXCLUDES = [
    "onnxruntime",
    "onnxruntime.capi",
    "onnxruntime.tools",
    "onnxruntime.transformers",
    "onnxruntime.quantization",
    "onnxruntime.training",
]


def build_pyinstaller_cmd(variant: str, ico_path: Path) -> tuple[List[str], str]:
    """Assemble PyInstaller command line for `full` (with ONNX AI runtime) or `lite` (no AI runtime)."""
    if variant not in ("full", "lite"):
        raise ValueError(f"Unsupported variant: {variant}")

    exe_name = EXE_NAME if variant == "full" else LITE_EXE_NAME
    ui_data_arg = f"{REPO_ROOT / 'scripts' / 'studio_ui.html'};scripts"
    excludes = list(EXCLUDED_MODULES) + (FULL_EXTRA_EXCLUDES if variant == "full" else LITE_EXTRA_EXCLUDES)

    exclude_args: List[str] = []
    for mod in excludes:
        exclude_args += ["--exclude-module", mod]

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--console",
        "--name",
        exe_name,
        "--icon",
        str(ico_path),
        "--paths",
        str(REPO_ROOT / "scripts"),
        "--add-data",
        ui_data_arg,
        "--add-data",
        f"{REPO_ROOT / 'scripts' / 'studio_tools.js'};scripts",
        "--collect-all",
        "imageio_ffmpeg",
        "--collect-all",
        "playwright",
    ]
    if variant == "full":
        cmd += ["--collect-all", "onnxruntime"]

    cmd += [
        "--hidden-import",
        "steam_showcase",
        "--hidden-import",
        "studio",
        "--hidden-import",
        "core",
        "--hidden-import",
        "core.ai_cutout",
        "--hidden-import",
        "core.batch",
        "--hidden-import",
        "core.compositor",
        "--hidden-import",
        "core.effects",
        "--hidden-import",
        "core.gif_encoder",
        "--hidden-import",
        "core.media",
        "--hidden-import",
        "core.points_shop",
        "--hidden-import",
        "core.preview",
        "--hidden-import",
        "core.specs",
        "--hidden-import",
        "core.steam_bg_resolver",
        "--hidden-import",
        "core.steam_qr_auth",
        "--hidden-import",
        "core.update_check",
        "--hidden-import",
        "core.uploader",
        "--hidden-import",
        "core.upscaler",
        "--hidden-import",
        "core.vinyl",
        *exclude_args,
        str(REPO_ROOT / "scripts" / "launcher.py"),
    ]
    return cmd, exe_name


def _build_one(variant: str, ico_path: Path) -> tuple[Path, str]:
    cmd, exe_name = build_pyinstaller_cmd(variant, ico_path)
    label = "Full (with ONNX AI runtime)" if variant == "full" else "Lite (no-AI slim edition)"
    print(f">>> Building Windows single-file executable [{label}] -> {exe_name}.exe...", flush=True)
    subprocess.run(cmd, cwd=str(REPO_ROOT), check=True)

    exe_path = DIST_DIR / f"{exe_name}.exe"
    if not exe_path.exists():
        raise FileNotFoundError(f"Expected output missing: {exe_path}")

    # Smoke-test the bundled CLI JSON mode (verifies FFmpeg, imports, and expected edition inside single-file exe)
    print(f">>> Smoke-testing {exe_path.name} ({exe_path.stat().st_size / 1048576:.1f} MB)...", flush=True)
    info_proc = subprocess.run(
        [str(exe_path), "--internal-cli", "info", "--json"],
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    info_payload = json.loads(info_proc.stdout)
    actual_ed = (info_payload.get("data") or {}).get("edition")
    if actual_ed != variant:
        raise RuntimeError(f"Edition mismatch for {exe_path.name}: expected={variant}, got={actual_ed}")
    subprocess.run([str(exe_path), "--internal-cli", "list-effects", "--json"], check=True)

    digest = sha256_file(exe_path)
    print(f">>> Build succeeded: {exe_path} ({exe_path.stat().st_size / 1048576:.2f} MB) | SHA256={digest}", flush=True)

    spec_file = REPO_ROOT / f"{exe_name}.spec"
    spec_file.unlink(missing_ok=True)
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR, ignore_errors=True)
    return exe_path, digest


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Build Windows single-file executables for Steam Showcase Studio")
    parser.add_argument(
        "--variant",
        choices=["full", "lite", "both"],
        default="full",
        help="full(含 AI 推理引擎完整版) / lite(无 AI 模型轻量版) / both(同时构建两版)",
    )
    args = parser.parse_args([] if argv is None else argv)
    variants = ["full", "lite"] if args.variant == "both" else [args.variant]

    ico_path = generate_app_icon(BUILD_DIR / "app.ico")
    checksum_lines: List[str] = []
    for var in variants:
        if not ico_path.exists():
            ico_path = generate_app_icon(BUILD_DIR / "app.ico")
        exe_path, digest = _build_one(var, ico_path)
        checksum_lines.append(f"{digest}  {exe_path.name}")

    sums_path = DIST_DIR / "SHA256SUMS.txt"
    sums_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    print(f">>> Wrote checksums to {sums_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
