# Changelog

All notable changes to **Steam Showcase Studio** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-07

### Added
- **5 Steam Showcase Modes**: Featured Artwork (`630px`), Artwork (`506+9+100px`), Screenshot (`506+9+100px`), Workshop 5-Panel (`766px` / `774px` + 100px bottom anti-crop pad + Logical Screen Height restore), and **Guide 4-Panel** (`612px`, `file_type=9`).
- **Multi-Showcase Vertical Waterfall Slicing**: `--waterfall-rows N` and `--waterfall-gap 66` to slice tall vertical artwork/videos seamlessly across stacked Steam profile showcases.
- **Professional Media Decode & Looping Engine**:
  - Automatic vertical phone video rotation metadata handling (`displaymatrix` / `rotate: 90/270`).
  - 4K video FFmpeg decode downscaling and animated `.webp` / `.apng` multi-frame decoding.
  - Automatic HDR / 10-bit BT.2020 to sRGB tone mapping (with safe fallback chains).
  - Seamless loop modes (`--loop-mode normal|crossfade|pingpong`) and automatic golden loop segment detection (`--auto-loop`).
- **High-Speed Synchronized GIF Engine**:
  - Multi-slice parallel encoding via `ThreadPoolExecutor` + cross-slice unified FPS locking (`--lock-fps` default ON).
  - Motion-Adaptive Variable Frame Delay (`--motion-adaptive`), zero-ghost median shimmer stabilization, streaming FFmpeg 2-pass `palettegen+paletteuse`, Bresenham centisecond loop alignment, and `0x3B -> 0x21` Steam hex patching.
- **AI Anime Cutout & Steam Background Sync**:
  - Local `isnet-anime.onnx` segmentation with 3-mirror fallback + MD5 check + mandatory user consent.
  - Edge ambient **Light Wrap & Color Harmonization** (`--light-wrap` / `--color-harmonize`).
  - Automatic Steam Points Shop & Community Market background URL resolution (`--bg <url>`).
- **Local Visual Workbench (`studio.py`)**:
  - Clean light/dark minimalist UI with 4 languages (`zh` / `en` / `ja` / `ru`), interactive slice-guide preview with focal & foreground dragging, live real Steam profile background backdrop preview, and Steam showcase slot selector.
  - Hardened localhost security (`Host`/`Origin` validation, per-session `X-Studio-Token`, strict media path allowlist).
- **Zero-F12 Steam Uploader, Proxy & Pre-flight Diagnostics**:
  - Playwright + Microsoft Edge persistent login, automatic proxy detection (`--proxy` / env / OS proxy), `preflight` environment & <=5MB validator, `slots` inspector, and automatic diagnostic error screenshots.
- **AI Agent & Developer Ecosystem**:
  - Global `--json` output across all CLI subcommands, zero-dependency stdio MCP server (`mcp_server.py`), custom effect hot-loading (`~/.steam-showcase/effects/`), batch folder / `batch.json` mode, PyPI wheel packaging, Scoop manifest, Windows single-file `.exe` CI, and full `pytest` + Playwright E2E + `ruff` CI.
