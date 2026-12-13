#!/usr/bin/env python3
"""Build a standalone Windows single-file executable (`SteamShowcaseStudio-win64.exe`) via PyInstaller.

Usage:
    python -B scripts/build_windows_exe.py
"""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = REPO_ROOT / "build"
DIST_DIR = REPO_ROOT / "dist"
EXE_NAME = "SteamShowcaseStudio-win64"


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
]


def main() -> int:
    ico_path = generate_app_icon(BUILD_DIR / "app.ico")
    ui_data_arg = f"{REPO_ROOT / 'scripts' / 'studio_ui.html'};scripts"

    exclude_args: list[str] = []
    for mod in EXCLUDED_MODULES:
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
        EXE_NAME,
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
        "--collect-all",
        "onnxruntime",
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

    print(">>> Building slimmed Windows standalone single-file executable...", flush=True)
    subprocess.run(cmd, cwd=str(REPO_ROOT), check=True)

    exe_path = DIST_DIR / f"{EXE_NAME}.exe"
    if not exe_path.exists():
        raise FileNotFoundError(f"Expected output missing: {exe_path}")

    # Smoke-test the bundled CLI JSON mode (verifies FFmpeg + imports inside single-file exe)
    print(f">>> Smoke-testing {exe_path.name} ({exe_path.stat().st_size / 1048576:.1f} MB)...", flush=True)
    subprocess.run([str(exe_path), "--internal-cli", "info", "--json"], check=True)
    subprocess.run([str(exe_path), "--internal-cli", "list-effects", "--json"], check=True)

    digest = sha256_file(exe_path)
    sums_path = DIST_DIR / "SHA256SUMS.txt"
    sums_path.write_text(f"{digest}  {exe_path.name}\n", encoding="utf-8")
    print(f">>> Build succeeded: {exe_path} | SHA256={digest}", flush=True)

    spec_file = REPO_ROOT / f"{EXE_NAME}.spec"
    spec_file.unlink(missing_ok=True)
    if BUILD_DIR.exists():
        shutil.rmtree(BUILD_DIR, ignore_errors=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
