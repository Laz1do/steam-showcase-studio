# Changelog

All notable changes to **Steam Showcase Studio** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.0.18] - 2026-12-23

### Added

- **软件内 & CLI 一键管理/删除已上传 Steam 指南（优化 Issue #1）**：新增 `list_steam_guides` / `delete_steam_guide`（直连网页版 Steam 官方接口先取消收藏再删除并二次校验，规避 Steam 客户端偶发删不掉指南的问题），新增工作台四语「管理已传指南」弹窗（支持拉取账号全部 Steam 指南、网页打开与一键彻底删除）、`GET /api/steam/guides` / `POST /api/steam/guides/delete`（CSRF 保护）以及 CLI `list-guides` / `delete-guide` 子命令。

### Fixed

- **黑胶展柜 1:1 真实 Steam 预览与文案优化（优化 Issue #2）**：歌名与歌手自动组合为 Steam 指南大标题，不再重复写入正文描述；播放控制栏改用全平台单色符号（`◄◄⠀❚❚⠀►►⠀⠀⠀00:00 / 03:30⠀⠀♪`）与不折叠 `U+2800` 盲文空白，消除 Windows Steam 蓝色 Emoji 方块与空格折叠；工作台实时预览与 `preview.html` 1:1 还原 Steam「收藏的指南」布局与 `white-space: normal` 真实折行效果。

## [1.0.17] - 2026-12-21

### Fixed

- **修复 Windows SSL 证书校验失败 (`CERTIFICATE_VERIFY_FAILED: unable to get local issuer certificate`)**：启动时自动将 Windows 系统受信任根证书（`ROOT` / `CA`，兼容 Watt Toolkit / Steam++ / 加速器 / 本地代理与杀软证书）与 `certifi` 合并供全局 Steam 与 GitHub 请求使用；遇 `SSLError` 自动热刷新证书并重试，同时为 `shared.st.dl.eccdnx.com` 等 Steam CDN 背景下载与缩略图代理增加 `shared.fastly.steamstatic.com` / `shared.akamai.steamstatic.com` / `shared.steamstatic.com` 多节点自动回退与原子写入缓存。

## [1.0.16] - 2026-12-17

### Fixed

- 修正工作台把排队进度 0% 显示成 10% 的问题。预览和正式制作均显示前方任务数及其中的预览数，运行时显示处理阶段和进度。
- 同一页面连续调整预览参数时，只保留最新的待处理请求，避免旧预览堆积。新增「取消预览」，仅针对本页预览。
- 队列跳过已清理的取消记录，避免后台线程退出后，后续任务一直等待。无需迁移设置。

## [1.0.15] - 2026-12-14

### Fixed
- **Windows In-App Self-Update Hang / Deadlock**: Fixed four root causes that caused clicking "Restart & Apply" inside the frozen PyInstaller `--onefile` `.exe` to hang:
  1. **PyInstaller Environment Leak**: Scrubbed `_PYI_*`, `_MEIPASS*`, `PYTHONHOME`, and `_MEI*` `PATH` entries before launching PowerShell and inside the `.ps1` script so the newly relaunched `.exe` unpacks fresh instead of trying to attach to the deleted old `_MEI` directory.
  2. **Two-Process Bootloader Wait + Staged Atomic Rename**: Updated the updater script to wait for BOTH the child Python PID and parent PyInstaller bootloader PID to exit, pre-stage the new `.exe` in the target folder, and perform a 2 ms same-volume atomic rename (40 retries with `.old.bak` rollback + diagnostic logging to `~/.steam-showcase/updates/last_update.log`), launched via `CREATE_NO_WINDOW` + `DEVNULL` stdio instead of `DETACHED_PROCESS`.
  3. **Deterministic Port 18765 Reclaim (`--wait-port`)**: Added immediate listening socket close before exit plus `--wait-port` retry loop on relaunch so the new `.exe` reliably reclaims `http://127.0.0.1:18765/` instead of drifting to a random port.
  4. **Resilient Browser Restart Poller (`boot_id`)**: Exposed a unique `boot_id` on `/api/init` so the browser waits for the actual new process to come up, displays a live restart elapsed timer, and shows a clear fallback recovery option if restart ever times out.

## [1.0.14] - 2026-12-14

### Fixed
- **QR Code Login Dropping Back to Logged Out**: Fixed two compounding bugs in mobile QR sign-in:
  1. `finalize_qr_tokens_to_cookies()` and `inject_steam_cookies_into_profile()` injected `steamLoginSecure` without a persistent `expires` timestamp, causing Chromium to treat it as a session cookie and discard it from disk as soon as headless Edge closed. All auth cookies now carry persistent future expiry timestamps, and `login.steampowered.com` (`steamRefresh_steam`) is also captured and persisted for long-lived auto-refresh.
  2. `inject_steam_cookies_into_profile()` wrote `"persona_name"` instead of `"account_name"` and checked a non-existent `live.get("logged_in")` key, leaving `account_name: null` in `_steam_showcase_meta.json` and triggering an immediate re-verify loop on page load. Both `account_name` and `persona_name` (plus live avatar/profile URL) are now populated and verified before saving.

## [1.0.13] - 2026-12-14

### Fixed
- **4-Panel Guide Showcase Official Upload & Equip (`editguide/?appid=753`)**: Fixed `guide` mode still calling legacy `edititem/767/3/` with `file_type=9` (which Valve's `wg_hmac` ignored, coercing all 4 panels into Artwork). `guide` now creates 4 real Steam Guides via official `editguide/?appid=753` (`file_type=9`, auto-section + public publish), tightens encoding & preflight cap to Steam Guide's real **2 MB** limit, and writes both `[publishedfileid]` and `[appid]="753"` when equipping **My Guides Showcase (`type=16`)**.
- **Screenshot Showcase Anti-Misupload Guard & Local Steam Screenshot Library Importer (`core/steam_screenshots.py`)**: Stopped `screenshot` mode from calling legacy `edititem/767/3/` with `file_type=5` (which Valve's `wg_hmac` ignored, mis-filing screenshots into Artwork/Featured Artwork). Static PNG/JPG screenshots now import directly into the local Steam Desktop Client Screenshot Library (`userdata/<AccountID>/760/remote/<AppID>/screenshots/` + `thumbnails/` + `screenshots.vdf` with `.bak` backup) for genuine `file_type=5` upload via Steam Client; animated GIF screenshots are blocked before upload with one-click shortcuts to switch to **Artwork Showcase** (same 506+100 layout) or **Static Mode**.
- **Workshop Showcase Anti-Misupload Guard**: Stopped `workshop` mode from running legacy `480/0` injection on `edititem/767/3/` (which Valve's `wg_hmac` ignored, polluting Artwork with 5 un-equippable pieces); preserves full local 5-panel anti-crop export with clear 4-language workbench UI guidance.

## [1.0.12] - 2026-12-14

### Added
- **In-App Selective Version Updater (Lite & Full)**: Added a 4-language **Software Update Center** (`#update-scrim`) accessible from both the sidebar version button (`#btn-check-update`) and the new-version pill (`#update-pill`). Users can freely choose whether to update, ignore a specific version, pick **Lite (~27 MB)** or **Full (~122 MB)** (including switching between Lite and Full!), choose download mirrors (`gh-proxy` → `ghfast` → GitHub direct), verify **SHA256** against official `SHA256SUMS.txt` + PE header, and click **Restart & Apply** to atomically replace and relaunch the `.exe` via a UTF-8-BOM PowerShell helper with `.old.bak` rollback protection.

## [1.0.11] - 2026-12-13

### Added
- **Ultra-Slim Windows Lite Build (< 40 MB) & In-App Component Manager**: Stripped heavy bundled binaries (`imageio-ffmpeg` ~100 MB, `playwright/node.exe` ~95 MB, `onnxruntime` ~52 MB) out of `SteamShowcaseStudio-win64-lite.exe` so the single-file executable is well under 100 MB.
- **In-App On-Demand Downloads & Hot-Loading (`scripts/core/runtime_manager.py`, `/api/components*`, CLI `components` / `install-component`)**: Added a 4-language **Component Manager** modal in the workbench topbar (plus automatic prompts when a feature requires an uninstalled runtime). Users can download **FFmpeg**, **Playwright**, **ONNX Runtime**, and both AI models directly inside the software with automatic Chinese mirror fallback (`Aliyun` → `Tsinghua` → `Official PyPI`), SHA256 verification, Zip-Slip protection, and instant hot-loading with zero restart.
- **CI End-to-End Frozen Dynamic-Install Verification**: `scripts/build_windows_exe.py --test-dynamic-install` enforces a `< 100 MB` size cap on Lite and verifies downloading + loading `ffmpeg`, `onnxruntime`, and `playwright` inside the actual frozen `SteamShowcaseStudio-win64-lite.exe` before publishing each Release.

## [1.0.10] - 2026-12-13

### Fixed
- **Official Steam Guide Subsection Endpoint (`setguidesubsection`)**: Replaced guessed `savesubsection` call with Steam's verified `POST https://steamcommunity.com/sharedfiles/setguidesubsection` (`sessionid`, `id`, `title`, `description`) so newly created vinyl Steam Guides reliably get a content section before public publishing.
- **2 MB Vinyl Validation Across Preflight & Workbench**: Updated `preflight_steam_upload()` and workbench over-limit messages (`studio.py` + 4-language `studio_tools.js`) to enforce & report Steam Guide's exact 2 MB limit for vinyl jobs instead of 5 MB, and tuned default vinyl size presets to `150 / 240 / 300 px` for reliable fast <=2 MB encoding.
- **Points Shop Try-On Concurrency & Lite Mode Guards**: Replaced early-return lock in `loadSteamBgBackdrop()` with a monotonic request sequence so rapid Try-On switches always apply the latest background; added Lite (`ai_runtime=false`) guards to `preview()` and `batchLocal()` and preserved Lite UI badges across language switches (`applyLanguage()`).

## [1.0.9] - 2026-12-13

### Fixed
- **Vinyl Record Real Steam Guide Upload & Favorite Guide Equip (`editguide/?appid=753`)**: Fixed an issue where uploading `record.gif` through `edititem/767/3/` was coerced into Artwork (`appid=767`) by Steam's signed `wg_hmac` form token. Vinyl upload now submits directly to Steam's official Guide creation endpoint (`steamcommunity.com/sharedfiles/editguide/?appid=753`, `appid=766`, `consumer_app_id=753`, `file_type=9`), automatically creates a minimal guide section, publishes the guide publicly, favorites it, and writes **both** `rgShowcaseConfig[15_<pid>][0][publishedfileid]` and `rgShowcaseConfig[15_<pid>][0][appid] = "753"` when equipping into **Favorite Guide Showcase (`15`)**.
- **Steam Guide 2 MB Branding Image Cap**: Tightened vinyl GIF target encoding to `1.95 MB` (`<= 2,097,152 bytes`) with pre-upload 2 MB validation to match Valve's hard Guide branding image limit.

## [1.0.8] - 2026-12-13

### Added
- **Windows Lite Standalone Build (`SteamShowcaseStudio-win64-lite.exe`)**: Added `--variant full|lite|both` to `scripts/build_windows_exe.py` and updated GitHub Releases to publish both the Full edition (`SteamShowcaseStudio-win64.exe`, with ONNX Runtime for AI Cutout & 2× AI Super-Res) and the smaller, faster-launching **Lite edition** (`SteamShowcaseStudio-win64-lite.exe`, excludes `onnxruntime` while keeping all 5 showcases, Vinyl 4 finishes + auto-equip, QR login, auto-upload/equip, Points Shop Fitting Room, Auto-Dark cutout, offline 2× fast sharpen, interpolation, color grading, and GIF dither).
- **Graceful Lite Runtime Detection**: Added `is_onnxruntime_available()` check before any model download (`[AI_RUNTIME_UNAVAILABLE]`), exposed `"edition": "full"|"lite"` & `"ai_runtime"` in `info --json` and `/api/init`, and added 4-language workbench UI guards when running the Lite edition.

## [1.0.7] - 2026-12-13

### Added
- **Vinyl Turntable Finishes & One-Click Favorite Guide Upload/Equip**: Added 4 vinyl disc finishes (`--vinyl-style clean|grooves|tonearm|pulse`, including pressed LP grooves, stationary brushed-metal tonearm, and cover-accent neon audio-wave halo) with live workbench turntable preview. Enabled zero-F12 automated Steam Guide upload (`file_type=9` with song title + `player.txt` description), automatic Steam Favorite click, and one-click auto-equip onto **Favorite Guide Showcase** (`type=15`), plus CLI `--upload` / `--auto-equip` and checkpoint recovery.
- **2× Anime Super-Resolution (`--upscale fast|ai`)**: Added zero-download offline edge-guided 2× line-art sharpening (`fast`) plus optional **2.38 MB `RealESR-AnimeVideo-v3_x4.onnx`** tiled neural super-resolution (`ai`) with `hf-mirror` → `HuggingFace` fallback, MD5/SHA256 verification, and explicit user download consent.
- **Lightweight Frame Interpolation, Color Grading & GIF Dither Control**:
  - `--smooth-interp`: Motion-compensated bidirectional frame interpolation smoothly lifting low-FPS GIFs/WebPs/videos up to `≤24 FPS` while preserving exact loop duration.
  - `--brightness` / `--contrast` / `--saturation` / `--temperature` (`-50..+50`): Alpha-preserving color grading with live workbench sliders & reset (applies to foreground only in background fusion mode so Steam profile backgrounds remain 1:1 color-matched).
  - `--dither auto|none|bayer|sierra|floyd`: Selectable GIF dithering strategy (`none` eliminates speckle noise on flat anime cel shading and reduces file size).
- **Steam Points Shop Background Fitting Room (`points-shop`)**: Built-in zero-login Steam Points Shop background browser & search by game name or keyword (with `All / Animated / Static` filter and SSRF-hardened Steam CDN thumbnail proxy `/api/steam/points-shop/thumb`), allowing one-click live **Try On** directly inside the workbench slice-guide & Profile View preview before buying on Steam.

## [1.0.6] - 2026-12-13

### Added
- **Trim & Side-by-Side Local Preview (`--draft`)**: Trim in/out points directly in the workbench, compare original vs. composite side by side (up to 3s, 6 FPS, 18 frames, local-only), toggle auto-update, or switch to simulated Steam Profile View to inspect background & panel gaps.
- **Full-Face Animated Vinyl Record Mode (`vinyl`)**: Supports static images, GIFs, and videos; center-crops to a solid-center full-face spinning vinyl disc with transparent corners and groove sheen, exporting `record.gif`, `player.txt`, and `preview.html` locally for Steam Collected Guide cards.
- **Local Batch Queue & Persistent Task History**: Queue multiple local files sequentially with isolated output directories, live cancel/retry, and automatic restoration of up to 30 completed/recoverable entries across restarts.
- **Upload Checkpoint Resume & Equip-Only Retry (`--resume`)**: Saves per-slice progress to `upload_pending.json` (promoted atomically to `uploaded_items.json` on completion), verifies Steam account & file SHA256 signature on resume, and lets failed equips retry without re-uploading slices.

### Fixed
- **Shared Multi-Slice & Waterfall Timeline Sync**: All panels across 2-piece, multi-panel, and waterfall GIFs share one unified clock (including `--motion-adaptive`), verified per-frame after export. Uses `gifsicle --optimize=1` with GCE frame-count verification when exact timeline sync is active so lossy rescue never collapses frames and desynchronizes panels.
- **Upload Safety & Packaging**: Blocks uploading draft/vinyl artifacts as multi-panel showcases while preserving waterfall subdirectory upload support (`row_N/`), cleans up draft/vinyl `_cache` folders automatically, scales `--draft` frame/watermark overlays proportionally, and bundles `studio_tools.js` + `core.vinyl` into both wheel and Windows `.exe` builds.

## [1.0.5] - 2026-12-11

### Fixed
- **Live Steam Profile Background Auto-Calibration**: Upgraded `fetch_current_profile_background()` to measure the user's real Steam profile DOM at `1920×1080` (`header_height`, `content_top_rel`, per-slot showcase coordinates, and `full_width_background` status). `--bg auto` now automatically compensates for taller headers (multi-line bio / custom themes) and target slot positions, eliminating vertical showcase border misalignment.
- **Exact Vertical Offsets for All 5 Showcase Modes**: Corrected `bg_offset_y` / `inner_offset_y` in `specs.py` against live Valve `profilev2.css`: `featured`/`artwork` (`256/16`), `screenshot` (`301/61`), `workshop` (`380/140`, `626px` display width), and `guide` (`376/136`).
- **Steam Animated Background CSS Width Normalization & Zero Vertical Stretch**: Normalized non-1920px animated `.webm`/`.mp4` backgrounds (e.g., `1280×720`, `2560×1440`) to Steam's forced `1920px` CSS video width before cropping, kept Original Size static backgrounds 1:1 native, and clamped output height when requested `--height` exceeds available background bottom height instead of vertically stretching.
- **Full-Screen (`full_width_background`) Alignment Warning & Fine-Tune Controls**: Added inline 4-language (`zh`/`en`/`ja`/`ru`) workbench warnings + direct link to Steam background settings when Steam's Full Screen background mode is detected (which breaks border alignment on 125%/150% DPI laptops and 2K/4K screens), 1:1 exact background crop preview in the workbench, `--bg-dx`/`--bg-dy`/`--bg-render-width` fine-tuning, and pixel-accurate `preview.html` layout simulation.

## [1.0.4] - 2026-12-10

### Added
- **In-Workbench Steam Mobile QR Sign-In (`http://127.0.0.1:18765/`)**: Sign in directly inside the local web workbench using Steam's official `IAuthenticationService` QR code flow with a zero-dependency ISO/IEC 18004 pure-Python SVG QR encoder and silent headless Edge cookie persistence — no separate Edge popup window required (retains a one-click Edge window fallback for password login).
- **Non-Intrusive Update Reminder (Console + Workbench)**: Asynchronous GitHub Releases version check (3.5s timeout, 30-minute cache, silent offline fallback, `--no-update-check` opt-out) printing a clean console update notice on startup and displaying a subtle sidebar update pill in all 4 languages (`zh`/`en`/`ja`/`ru`) only when a newer stable release is available.

## [1.0.3] - 2026-12-10

### Added
- **3D Depth Parallax Motion (`--parallax-3d`)**: Counter-moving sub-pixel floating foreground, edge-anchored interior Steam background drift + subtle DOF bokeh (keeping all 4 showcase borders pixel-locked to the outer Steam profile background), and dynamic floating drop shadow. Automatically synthesizes looping animation even from static image + static Steam background.
- **2D FFT Camera Stabilization (`--stabilize`)**: Zero-dependency phase-correlation stabilization that locks subtle camera shake / micro-drift with single-pass sub-pixel crop-in (zero black borders), reducing GIF inter-frame delta and shrinking file size by 30–50% on shaky clips.
- **AI Anime Cutout Quality Pipeline (`--cutout-clean` / `--cutout-choke` / `--no-trim-fg` / `--no-temporal-smooth`)**:
  - Aspect-ratio-preserving edge-replicate letterbox inference so wide horizontal or tall vertical GIFs are never squashed before `isnet-anime.onnx` segmentation.
  - Union alpha bounding-box auto-trim across all frames so wide GIF subjects fill the showcase cleanly without camera jitter.
  - Automatic 256-color GIF dither detection & edge-preserving mask-input denoise (keeping original RGB untouched).
  - Local background-similarity hair/arm gap cleanup, optional edge choke, and foreground color decontamination (eliminating bright fringes without altering opaque interiors).
  - Motion-adaptive 3-frame temporal alpha stabilization to eliminate 1-frame mask flicker on large-motion clips without ghosting fast limbs.
- **Workbench UI Controls**: Added 4-language (`zh`/`en`/`ja`/`ru`) controls for hair/edge cleanup presets, subject auto-trim, temporal anti-flicker, 3D depth parallax, and video stabilization.

### Removed
- Removed AI Agent / MCP integration (`SKILL.md`, `SKILL_EN.md`, `scripts/mcp_server.py`, and `steam-showcase-mcp` entrypoint) to keep the package focused on Steam players and local workbench/CLI workflows.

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
- **Batch, CLI & Distribution**:
  - Global `--json` output across all CLI subcommands, custom effect hot-loading (`~/.steam-showcase/effects/`), batch folder / `batch.json` mode, PyPI wheel packaging, Scoop manifest, Windows single-file `.exe` CI, and full `pytest` + Playwright E2E + `ruff` CI.
