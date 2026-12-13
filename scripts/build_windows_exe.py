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
import os
import shutil
import subprocess
import sys
import tempfile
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
    "playwright",
    "playwright.sync_api",
    "playwright.async_api",
    "playwright._impl",
    "greenlet",
    "pyee",
    "imageio_ffmpeg",
    "imageio_ffmpeg.binaries",
]

# Stdlib modules kept in the ultra-slim Lite exe so runtime-downloaded wheels
# (`playwright` + `onnxruntime`) import cleanly inside the frozen PyInstaller binary.
LITE_STDLIB_HIDDEN_IMPORTS = [
    "ast",
    "asyncio",
    "concurrent.futures",
    "ctypes",
    "ctypes.util",
    "dataclasses",
    "dis",
    "enum",
    "fnmatch",
    "glob",
    "hmac",
    "html.parser",
    "inspect",
    "ipaddress",
    "logging",
    "msvcrt",
    "pickle",
    "platform",
    "secrets",
    "select",
    "selectors",
    "signal",
    "socket",
    "ssl",
    "struct",
    "subprocess",
    "sysconfig",
    "textwrap",
    "tokenize",
    "uuid",
    "xml.etree.ElementTree",
    "zipfile",
]

LITE_MAX_SIZE_MB = 100.0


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
    ]
    if variant == "full":
        cmd += [
            "--collect-all",
            "imageio_ffmpeg",
            "--collect-all",
            "playwright",
            "--collect-all",
            "onnxruntime",
        ]
    else:
        for mod in LITE_STDLIB_HIDDEN_IMPORTS:
            cmd += ["--hidden-import", mod]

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
        "core.runtime_manager",
        "--hidden-import",
        "core.specs",
        "--hidden-import",
        "core.steam_bg_resolver",
        "--hidden-import",
        "core.steam_qr_auth",
        "--hidden-import",
        "core.steam_screenshots",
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


def _build_one(variant: str, ico_path: Path, test_dynamic_install: bool = False) -> tuple[Path, str]:
    cmd, exe_name = build_pyinstaller_cmd(variant, ico_path)
    label = "Full (offline all-in-one)" if variant == "full" else "Lite (<100MB on-demand components)"
    print(f">>> Building Windows single-file executable [{label}] -> {exe_name}.exe...", flush=True)
    subprocess.run(cmd, cwd=str(REPO_ROOT), check=True)

    exe_path = DIST_DIR / f"{exe_name}.exe"
    if not exe_path.exists():
        raise FileNotFoundError(f"Expected output missing: {exe_path}")

    size_mb = exe_path.stat().st_size / 1048576
    print(f">>> Smoke-testing {exe_path.name} ({size_mb:.1f} MB)...", flush=True)
    if variant == "lite" and size_mb >= LITE_MAX_SIZE_MB:
        raise RuntimeError(
            f"Lite executable exceeded {LITE_MAX_SIZE_MB:.0f} MB cap: {size_mb:.2f} MB"
        )

    # Run smoke tests with an isolated USERPROFILE so local user cache cannot mask edition behavior
    with tempfile.TemporaryDirectory(prefix="sss_smoke_home_") as tmp_home:
        smoke_env = os.environ.copy()
        smoke_env["USERPROFILE"] = tmp_home
        smoke_env["HOME"] = tmp_home

        info_proc = subprocess.run(
            [str(exe_path), "--internal-cli", "info", "--json"],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=smoke_env,
        )
        info_payload = json.loads(info_proc.stdout)
        info_data = info_payload.get("data") or {}
        actual_ed = info_data.get("edition")
        if actual_ed != variant:
            raise RuntimeError(f"Edition mismatch for {exe_path.name}: expected={variant}, got={actual_ed}")
        if variant == "lite":
            if info_data.get("ai_runtime") is not False or info_data.get("playwright") is not False:
                raise RuntimeError(f"Lite build unexpectedly bundled heavy runtimes: {info_data}")
        subprocess.run([str(exe_path), "--internal-cli", "list-effects", "--json"], check=True, env=smoke_env)
        subprocess.run([str(exe_path), "--internal-cli", "components", "--json"], check=True, env=smoke_env)

        if variant == "lite" and test_dynamic_install:
            for comp_id in ("ffmpeg", "onnxruntime", "playwright"):
                print(f">>> Testing in-app dynamic download inside frozen Lite exe: {comp_id}...", flush=True)
                dl_proc = subprocess.run(
                    [str(exe_path), "--internal-cli", "install-component", comp_id, "--mirror", "pypi", "--json"],
                    check=True,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    env=smoke_env,
                )
                dl_payload = json.loads(dl_proc.stdout)
                if not dl_payload.get("ok") or not (dl_payload.get("data") or {}).get("installed"):
                    raise RuntimeError(f"Dynamic install failed for {comp_id}: {dl_proc.stdout}")
            verify_proc = subprocess.run(
                [str(exe_path), "--internal-cli", "info", "--json"],
                check=True,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env=smoke_env,
            )
            verify_data = (json.loads(verify_proc.stdout).get("data") or {})
            if not (verify_data.get("ffmpeg") and verify_data.get("ai_runtime") and verify_data.get("playwright")):
                raise RuntimeError(f"Post-install dynamic runtime check failed: {verify_data}")
            print(">>> Frozen Lite dynamic component verification PASSED (ffmpeg + onnxruntime + playwright)!", flush=True)

    digest = sha256_file(exe_path)
    print(f">>> Build succeeded: {exe_path} ({size_mb:.2f} MB) | SHA256={digest}", flush=True)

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
        help="full(离线全内置完整版) / lite(<100MB 软件内按需下载轻量版) / both(同时构建两版)",
    )
    parser.add_argument(
        "--test-dynamic-install",
        action="store_true",
        help="在构建完 Lite 单文件 .exe 后，实测在冻结二进制内按需下载并加载 ffmpeg/onnxruntime/playwright",
    )
    args = parser.parse_args([] if argv is None else argv)
    variants = ["full", "lite"] if args.variant == "both" else [args.variant]

    ico_path = generate_app_icon(BUILD_DIR / "app.ico")
    checksum_lines: List[str] = []
    for var in variants:
        if not ico_path.exists():
            ico_path = generate_app_icon(BUILD_DIR / "app.ico")
        exe_path, digest = _build_one(var, ico_path, test_dynamic_install=args.test_dynamic_install)
        checksum_lines.append(f"{digest}  {exe_path.name}")

    sums_path = DIST_DIR / "SHA256SUMS.txt"
    sums_path.write_text("\n".join(checksum_lines) + "\n", encoding="utf-8")
    print(f">>> Wrote checksums to {sums_path}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
