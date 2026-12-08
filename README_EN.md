# Steam Showcase Studio

<p align="center">
  <a href="./README.md">简体中文</a> · <strong>English</strong><br>
  <code>v1.0.0</code> · <a href="./LICENSE">MIT License</a> · Windows / macOS / Linux · <a href="https://github.com/Laz1do/steam-showcase-studio/releases">Releases</a>
</p>

> All-in-one **Steam Profile Showcase Builder, MCP Server & Cross-Platform AI Agent Skill** — featuring a 4-language local web workbench (`ZH / EN / JA / RU`), slim single-file Windows `.exe` releases, `pipx` / PyPI packaging, and drop-in integration for Antigravity, WorkBuddy (DeepSeek), Claude Code, and Cursor.

Turn any local video, GIF, or static artwork into pixel-accurate Steam profile showcases: interactive slice guide overlay & drag-to-frame preview, motion-aware variable frame delay (`≤ 5 MB` with smoother motion), `0x3B → 0x21` hex patching, anime AI cutout with ambient edge light wrap, folder batch processing, and zero-F12 browser auto-upload & auto-equip.

---

## Visual Preview

<p align="center">
  <img src="./docs/assets/demo-workflow.webp" alt="10-second interactive workflow demo">
</p>

| Local Web Workbench (Live Slice Guide & 4-Language UI) | Seamless Steam Profile Background + 2-Piece Showcase |
| :---: | :---: |
| ![Local Web Workbench](./docs/assets/workbench-preview.webp) | ![Steam Showcase Preview](./docs/assets/showcase-preview.webp) |

---

## Key Features

### 1. Exact Pixel Specs for All 5 Steam Showcases & Vertical Waterfalls
| Showcase Type | CLI Mode | Dimensions | Steam-Specific Handling |
| :--- | :---: | :--- | :--- |
| **Artwork Showcase** | `artwork` | `506 px` + `9 px` gap + `100 px` | Bresenham centisecond loop sync; clears extra right slots on auto-equip |
| **Featured Artwork** | `featured` | Single `630 px` wide panel | Seamless full-width display |
| **Workshop Showcase** | `workshop` | `766 px` split into 5 × `150 px` | `100 px` bottom transparent pad + GIF header height restore + `0x21` patch |
| **Guide Showcase** | `guide` | `612 px` split into 4 × `150 px` | Injects `file_type=9` + `100 px` bottom anti-crop pad + height restore |
| **Screenshot Showcase** | `screenshot` | `506 px` + `9 px` gap + `100 px` | Automatically injects `file_type=5` for screenshot showcase uploads |

- **Multi-Showcase Vertical Waterfall (`--waterfall-rows N`)**: Splits tall vertical art/video across `N` stacked Steam showcases while subtracting the exact Steam header/margin gap (`--waterfall-gap 66`).
- **WYSIWYG Slice Guide + Real Steam Background Backdrop**: Drag crop focal point in normal mode, or load your live Steam profile background + frosted glass right behind the draggable cutout subject in cutout mode.
- **4-Language `i18n` UI & Showcase Slot Picker**: Built-in **Chinese, English, Japanese, and Russian** plus live Steam showcase slot listing & selection.

### 2. Robust Media Decoding, Parallel Encoding & Seamless Loops
- **Vertical Video, 4K, HDR & WebP/APNG Ready**: Fixes rotated phone video metadata (`90° / 270°`), downscales 4K video directly in FFmpeg, applies automatic HDR 10-bit BT.2020 -> sRGB tone mapping, and decodes animated `.webp` and `.apng`.
- **Seamless Loops & Golden Segment Finder**: Built-in `--loop-mode crossfade|pingpong` and `--auto-loop` (low-res full-clip scan to pick the cleanest start/end loop boundary).
- **Parallel Multi-Slice Encoding + Cross-Slice FPS Lock**: Encodes the widest panel first to lock winning FPS, then encodes remaining slices concurrently via `ThreadPoolExecutor` (3–4× faster with zero seam desync), alongside `--motion-adaptive` VFR and `0x3B → 0x21` patching.
- **11 Built-in Effects + Hot-Loaded Plugins**: Drop custom `.py` effects into `~/.steam-showcase/effects/` for automatic AST-safe discovery in the workbench.

### 3. AI Cutout, Points Shop / Market Resolver & Proxy / Pre-flight
- **`--bg auto` & Points Shop / Community Market URLs**: Sync your active Steam profile background + frosted glass, or paste any **Steam Points Shop** or **Community Market** background URL directly into `--bg` to extract the full-res 1920px image or `.webm`.
- **`--blend ai / ai-static` + Ambient Light Wrap**: Runs local `isnet-anime.onnx` (explicit user consent before download, 3-mirror fallback + MD5 check) with 2–4px background edge light wrap & color harmonization.
- **Automatic Proxy Forwarding & Upload Pre-flight (`preflight` / `slots`)**: Inherits OS/env proxy or `--proxy` into Playwright Edge and downloads; validates connectivity, login, showcase slots, and `≤ 5 MB` limits before batch upload.

### 4. Batch Mode, `--json` CLI, Stdlib MCP Server & Governance
- **Folder / `batch.json` Batch Processing** with unified `batch_overview.html`.
- **Global `--json` & Zero-Dependency MCP Server** (`scripts/mcp_server.py`) + English agent skill ([SKILL_EN.md](./SKILL_EN.md)).
- **Localhost Security & Community Docs**: Strictly `127.0.0.1`, `Host`/`Origin`, per-session `X-Studio-Token`, path allowlist, plus [CHANGELOG.md](./CHANGELOG.md), [CONTRIBUTING.md](./CONTRIBUTING.md), and [SECURITY.md](./SECURITY.md).

---

## Quick Start

### Option A: Windows Standalone Executable / Scoop (No Python Needed)
Download **`SteamShowcaseStudio-win64.exe`** from [**GitHub Releases**](https://github.com/Laz1do/steam-showcase-studio/releases) (bundles Python & FFmpeg, slimmed excludes, zero double-unpack on build), or install via Scoop using [packaging/scoop/steam-showcase-studio.json](./packaging/scoop/steam-showcase-studio.json). Double-click to launch and automatically open `http://127.0.0.1:18765/` in your browser.

### Option B: Run from Source or `pip` / `pipx` (Python 3.10+)
```bash
# Source
pip install -r requirements.txt
python -B scripts/studio.py       # Windows: double-click 一键制作.bat | macOS/Linux: ./start.sh

# Or install standard package entrypoints
pip install -e ".[all]"
steam-showcase-studio             # Local web workbench
steam-showcase --help             # CLI
steam-showcase-mcp                # MCP stdio server
```

### Option C: AI Agent Skill or MCP Server
- **AI Agent Skill**: Import this repository directory into Antigravity, WorkBuddy (DeepSeek), Claude Code, or Cursor (entry points: [SKILL_EN.md](./SKILL_EN.md) / [SKILL.md](./SKILL.md)).
- **MCP Server** (Claude Desktop / Cursor / Cherry Studio):
```json
{
  "mcpServers": {
    "steam-showcase-studio": {
      "command": "python",
      "args": ["-B", "/path/to/steam-showcase-studio/scripts/mcp_server.py"]
    }
  }
}
```

### Option D: CLI Examples
```bash
# Animated 2-piece Artwork Showcase with motion-adaptive delay + auto-upload & equip
python -B scripts/steam_showcase.py build -m artwork -i "clip.mp4" --motion-adaptive -o "out_artwork" --upload --auto-equip

# AI anime cutout fused onto live Steam profile background with ambient edge light wrap
python -B scripts/steam_showcase.py build -m artwork --bg auto --fg "char.png" --blend ai --light-wrap 0.35 --with-avatar -o "out_sync" --upload --auto-equip

# Batch process an entire folder + generate batch_overview.html
python -B scripts/steam_showcase.py batch "./my_clips" -m artwork --motion-adaptive -o "./batch_out"

# Structured JSON output for scripts & AI agents
python -B scripts/steam_showcase.py info --json
python -B scripts/steam_showcase.py list-effects --json
```

---

## Tests & Standalone Packaging

```bash
ruff check scripts tests
python -B -m pytest tests -v     # or python -B -m unittest discover -s tests -v
python -B scripts/build_windows_exe.py
```

---

## Credits & Disclaimer

All code is independently implemented; layout coordinates, loop sync, and GIF patching concepts were inspired by [sapic/sapic](https://github.com/sapic/sapic), [AstralunaProject/steam-artwork-sync](https://github.com/AstralunaProject/steam-artwork-sync), [bbfox0703/SteamGifCropper](https://github.com/bbfox0703/SteamGifCropper), [danielgatis/rembg](https://github.com/danielgatis/rembg), and [kohler/gifsicle](https://github.com/kohler/gifsicle) (optional external tool, not bundled).

- Unofficial open-source project, not affiliated with Valve Corporation or Steam. Please comply with the [Steam Subscriber Agreement](https://store.steampowered.com/subscriber_agreement/).
- Never share or commit your personal `~/.steam-showcase/edge_profile/` session folder.

**Author**: [Laz1do](https://github.com/Laz1do) · **License**: [MIT](./LICENSE)
