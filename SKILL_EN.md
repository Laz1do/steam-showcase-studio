---
name: steam-showcase-studio
description: "Build, optimize, preview, and zero-F12 upload/equip Steam animated profile showcases (Artwork 506+9+100, Featured 630, Workshop 5-panel 766, Guide 4-panel 612, Screenshot, and multi-showcase vertical waterfalls) with AI anime cutout, ambient light wrap, Steam background sync, Points Shop/Market URL resolution, seamless looping, motion-adaptive <=5MB GIF encoding, and 0x3B->0x21 hex patching."
---

# Steam Showcase Studio — Agent Skill

This skill works across **Antigravity, Claude Code, Codex, Cursor, OpenClaw, WorkBuddy**, and any MCP-compatible AI client.

All commands support `--json` for strict machine-readable JSON output on `stdout` (progress logs routed to `stderr`), plus structured error codes (`NEED_USER_CONFIRM`, `MODEL_NOT_DOWNLOADED`, `LOGIN_REQUIRED`, `OVER_5MB`, `FILE_NOT_FOUND`).

---

## Core Workflows

### 1. Visual Local Workbench (Best for Interactive Framing)
```bash
python -B scripts/studio.py "<optional_media_path>"
```
- Binds strictly to `http://127.0.0.1:18765/` without auto-opening a browser unless `--open` is passed.
- Supports 4 languages (`zh` / `en` / `ja` / `ru`), slice-guide framing, real Steam background live preview, and Steam showcase slot picker.

### 2. Build a Showcase via CLI (`--json` recommended for agents)
```bash
# Dual-panel Artwork Showcase (506 + 9 + 100 = 615px), auto golden loop + crossfade + motion-adaptive <=5MB
python -B scripts/steam_showcase.py build -m artwork -i "<video_or_image>" -o "<out_dir>" \
  --auto-loop --loop-mode crossfade --motion-adaptive --json

# Featured Artwork (630px) synced to active Steam profile background + AI anime cutout + edge light wrap
python -B scripts/steam_showcase.py build -m featured --bg auto --fg "<character_img>" \
  --blend ai --with-avatar -o "<out_dir>" --json

# Use a Steam Points Shop or Community Market background page URL directly
python -B scripts/steam_showcase.py build -m artwork \
  --bg "https://store.steampowered.com/points/shop/c/backgrounds/reward/123456" \
  --fg "<character_img>" --blend ai -o "<out_dir>" --json

# Workshop 5-panel (766px) or Guide 4-panel (612px) with automatic 100px anti-crop pad + height restore
python -B scripts/steam_showcase.py build -m workshop -i "<media>" -o "<out_dir>" --json
python -B scripts/steam_showcase.py build -m guide -i "<media>" -o "<out_dir>" --json

# Multi-showcase vertical waterfall (2 stacked showcases, skipping 66px Steam header/gap)
python -B scripts/steam_showcase.py build -m artwork -i "<tall_vertical_art>" \
  --waterfall-rows 2 --waterfall-gap 66 -o "<out_dir>" --json
```

### 3. Batch Process Folder or `batch.json`
```bash
python -B scripts/steam_showcase.py batch "<folder_or_batch.json>" -o "<out_root>" -m artwork --json
```

### 4. Pre-flight Check, Slots & Zero-F12 Auto-Upload / Auto-Equip
```bash
# Check proxy, Steam connectivity, login state, showcase slots, and <=5MB file compliance
python -B scripts/steam_showcase.py preflight "<out_dir>" --json

# List existing Steam showcase slots (1-based)
python -B scripts/steam_showcase.py slots --json

# Upload and auto-equip (reuses matching showcase slot or first empty slot unless --equip-slot N is given)
python -B scripts/steam_showcase.py upload "<out_dir>" --auto-equip --json
```

### 5. MCP Server Mode (Claude Desktop / Cursor / Cherry Studio)
```bash
python -B scripts/mcp_server.py
```
Exposes `get_environment_info`, `list_effects`, `build_showcase`, `batch_build_showcases`, `fetch_steam_bg`, `cutout_anime`, and `upload_showcase` over zero-dependency JSON-RPC 2.0 stdio.

---

## Mandatory Guardrails for AI Agents

1. **Never download `isnet-anime.onnx` (~176 MB) silently**: If `--blend ai` returns `error_code: "NEED_USER_CONFIRM"`, ask the user for consent first; only pass `--download-ai-model` after explicit confirmation (or fall back to `--blend auto-dark` / `--blend alpha`).
2. **Never overwrite unrelated Steam showcases**: Leave `--equip-slot` omitted so the uploader reuses an existing matching showcase or claims an empty slot, unless the user specifies a slot number.
3. **Always run with `-B`**: Prevents `__pycache__` clutter inside workspace directories.
4. **Proxy forwarding**: System/env proxies are inherited automatically; pass `--proxy http://127.0.0.1:7890` (or `--proxy none`) if the user specifies a proxy override.
