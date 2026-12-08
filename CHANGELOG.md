# Changelog

All notable changes to **Steam Showcase Studio** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [1.0.2] - 2026-12-08

### Fixed
- **FFmpeg 8+ Vertical Video Rotation**: Updated `parse_ffmpeg_probe_stderr()` regex to match both FFmpeg 4–7 (`displaymatrix:`) and FFmpeg 8+ (`Display Matrix:`) side data, verified against real rotated MP4 raw + scaled decoding.
- **Steam Guide Showcase Auto-Equip ID**: Verified live on `steamcommunity.com/my/edit/showcases` and corrected `SHOWCASE_TYPE_IDS["guide"]` from `"10"` (Review Showcase) to `"16"` (My Guide Showcase).
- **Edge Profile Concurrency & Logout Cleanup**: Serialized Steam-Edge build jobs against `STEAM_LOCK` to prevent `SingletonLock` collisions during background session/slot/BG checks, cleared cached BG previews & slot dropdowns on logout, and added clear guidance when a waterfall directory is passed to `upload --auto-equip`.
- **Workbench i18n & Terminal Wizard Parity**: Eliminated residual hardcoded Chinese labels when importing files or switching motion/static in EN/JA/RU modes, and updated `quick_run.py` with Guide mode, `.apng`, and UTF-8 Windows console handling.

## [1.0.1] - 2026-12-08

### Fixed
- **Instant Steam Login Detection**: Detect Steam sign-in directly via authoritative `steamLoginSecure` cookie + multi-tab DOM fallback (`window.g_steamID`) + `--disable-background-mode`, eliminating the bug where workbench stayed stuck in "waiting for Steam login" even after completing login.
- **Cancel Waiting Login**: Added `POST /api/steam/login/cancel` and a one-click "Cancel" button in the workbench Steam account popover/row so login waiting can never get stuck.
- **Auto-Open Workbench URL**: Restored automatic browser opening of `http://127.0.0.1:18765/` on `studio.py` / single-file `.exe` startup (`--no-browser` disables it for CI/headless use).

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
