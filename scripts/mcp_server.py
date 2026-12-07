#!/usr/bin/env python3
"""Zero-dependency Model Context Protocol (MCP) stdio server for Steam Showcase Studio.

Compatible with Claude Desktop, Cursor, Cherry Studio, Antigravity, WorkBuddy, and any MCP client.

Usage:
    python -B scripts/mcp_server.py
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

sys.dont_write_bytecode = True

for _stream in (sys.stdin, sys.stdout, sys.stderr):
    if _stream is not None and hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from core import __version__

SERVER_INFO = {
    "name": "steam-showcase-studio",
    "version": __version__,
}
PROTOCOL_VERSION = "2024-11-05"

TOOLS: List[Dict[str, Any]] = [
    {
        "name": "get_environment_info",
        "description": "Inspect local Python, FFmpeg, gifsicle, isnet-anime AI model availability, Steam login cache, and hot-loaded user effects.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file": {"type": "string", "description": "Optional media file path to probe dimensions/fps/GIF headers."},
            },
        },
    },
    {
        "name": "list_effects",
        "description": "List all built-in seamless procedural animation effects and hot-loaded user effects from ~/.steam-showcase/effects/.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "build_showcase",
        "description": (
            "Build a Steam profile showcase (artwork 506+9+100, featured 630, workshop 766 5-panel, screenshot) "
            "with optional motion-adaptive variable delay, AI anime cutout + ambient light wrap, effects, <=5MB GIF encoding, "
            "0x3B->0x21 hex patching, offline preview.html, and optional zero-F12 Steam upload & auto-equip."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "mode": {"type": "string", "enum": ["artwork", "featured", "workshop", "screenshot", "guide"], "default": "artwork"},
                "input_path": {"type": "string", "description": "Primary media file path or URL (video/GIF/WebP/APNG/image)."},
                "bg_source": {"type": "string", "description": "Steam background path, Points Shop / Market URL, CDN URL, or 'auto'."},
                "fg_path": {"type": "string", "description": "Foreground character/artwork path or URL when compositing over bg_source."},
                "output_dir": {"type": "string", "description": "Output directory path."},
                "static": {"type": "boolean", "default": False, "description": "Export lossless static showcase (24-bit PNG for non-workshop)."},
                "blend": {"type": "string", "enum": ["alpha", "lighten", "screen", "auto-dark", "ai", "ai-static"], "default": "alpha"},
                "effects": {"type": "array", "items": {"type": "string"}, "description": "Built-in effects list, e.g. ['breathe', 'glow', 'particles']."},
                "custom_effects": {"type": "array", "items": {"type": "string"}, "description": "Custom effect script paths or plugin IDs."},
                "start": {"type": "number", "description": "Start time in seconds."},
                "duration": {"type": "number", "description": "Clip/loop duration in seconds."},
                "loop_mode": {"type": "string", "enum": ["normal", "crossfade", "pingpong"], "default": "normal"},
                "auto_loop": {"type": "boolean", "default": False, "description": "Auto-detect cleanest seamless loop segment."},
                "fps": {"type": "number", "description": "Target FPS (<=30)."},
                "height": {"type": "integer", "description": "Optional showcase height in pixels."},
                "waterfall_rows": {"type": "integer", "default": 1, "description": "Vertical multi-showcase waterfall row count."},
                "focus_x": {"type": "number", "description": "Horizontal crop focus 0.0..1.0."},
                "focus_y": {"type": "number", "description": "Vertical crop focus 0.0..1.0."},
                "motion_adaptive": {"type": "boolean", "default": False, "description": "Enable motion-aware variable frame delay GIF optimization."},
                "light_wrap": {"type": "number", "description": "Cutout edge ambient light wrap strength 0.0..1.0."},
                "color_harmonize": {"type": "number", "description": "Cutout background color harmonization strength 0.0..0.6."},
                "no_light_wrap": {"type": "boolean", "default": False},
                "with_avatar": {"type": "boolean", "default": False},
                "upload": {"type": "boolean", "default": False},
                "auto_equip": {"type": "boolean", "default": False},
                "equip_slot": {"type": "integer", "description": "Optional 1-based showcase slot index."},
                "proxy": {"type": "string", "description": "Optional HTTP/SOCKS proxy URL."},
                "download_ai_model": {"type": "boolean", "default": False, "description": "Set true ONLY after explicit user consent to download isnet-anime.onnx."},
            },
            "required": ["output_dir"],
        },
    },
    {
        "name": "batch_build_showcases",
        "description": "Batch process an entire folder of media files or a batch.json specification into Steam showcases with a unified batch_overview.html.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source": {"type": "string", "description": "Folder path or batch.json file path."},
                "output_dir": {"type": "string", "description": "Root output directory."},
                "mode": {"type": "string", "enum": ["artwork", "featured", "workshop", "screenshot", "guide"], "default": "artwork"},
                "static": {"type": "boolean", "default": False},
                "effects": {"type": "array", "items": {"type": "string"}},
                "motion_adaptive": {"type": "boolean", "default": False},
            },
            "required": ["source", "output_dir"],
        },
    },
    {
        "name": "fetch_steam_bg",
        "description": "Fetch the active Steam profile background URL (animated .webm/.mp4 or static) and game-theme frosted glass blur/dark parameters.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "profile_url": {"type": "string", "description": "Optional public Steam profile URL (defaults to logged-in account)."},
                "out_dir": {"type": "string", "description": "Optional directory to download the background file into."},
            },
        },
    },
    {
        "name": "cutout_anime",
        "description": "Extract an anime character onto a transparent PNG using local isnet-anime.onnx (never downloads silently without download_ai_model=true).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "input_path": {"type": "string", "description": "Input image path."},
                "output_path": {"type": "string", "description": "Optional output transparent PNG path."},
                "download_ai_model": {"type": "boolean", "default": False},
            },
            "required": ["input_path"],
        },
    },
    {
        "name": "upload_showcase",
        "description": "Zero-F12 batch-upload a previously built showcase directory to Steam and optionally auto-equip it onto the user's Steam profile.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dir": {"type": "string", "description": "Showcase output directory containing manifest.json."},
                "mode": {"type": "string", "enum": ["artwork", "featured", "workshop", "screenshot", "guide"]},
                "auto_equip": {"type": "boolean", "default": False},
                "equip_slot": {"type": "integer", "description": "Optional 1-based showcase slot index."},
            },
            "required": ["dir"],
        },
    },
]


def _run_cli_json(argv: List[str]) -> Dict[str, Any]:
    import steam_showcase

    out_buf = io.StringIO()
    err_buf = io.StringIO()
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        try:
            rc = int(steam_showcase.main(argv + ["--json"]))
        except SystemExit as se:
            rc = int(se.code) if isinstance(se.code, int) else 1
        except Exception as exc:
            return {"ok": False, "error_code": "RUNTIME_ERROR", "error": str(exc), "stderr": err_buf.getvalue()}

    raw = out_buf.getvalue().strip()
    if raw:
        try:
            parsed = json.loads(raw)
            if err_buf.getvalue().strip():
                parsed["logs"] = err_buf.getvalue().strip()
            return parsed
        except Exception:
            pass
    return {
        "ok": rc == 0,
        "exit_code": rc,
        "stdout": raw,
        "stderr": err_buf.getvalue().strip(),
    }


def dispatch_tool(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
    args = args or {}
    if name == "get_environment_info":
        argv = ["info"]
        if args.get("file"):
            argv.append(str(args["file"]))
        return _run_cli_json(argv)

    if name == "list_effects":
        return _run_cli_json(["list-effects"])

    if name == "build_showcase":
        argv = ["build", "-m", str(args.get("mode") or "artwork"), "-o", str(args["output_dir"])]
        if args.get("bg_source"):
            argv += ["--bg", str(args["bg_source"])]
        if args.get("fg_path"):
            argv += ["--fg", str(args["fg_path"])]
        elif args.get("input_path"):
            argv += ["-i", str(args["input_path"])]
        if args.get("static"):
            argv.append("--static")
        if args.get("blend"):
            argv += ["--blend", str(args["blend"])]
        if args.get("effects"):
            argv += ["--effect", ",".join(str(x) for x in args["effects"])]
        for ce in args.get("custom_effects") or []:
            argv += ["--custom-effect", str(ce)]
        for k, flag in (
            ("start", "--start"),
            ("duration", "--duration"),
            ("loop_mode", "--loop-mode"),
            ("fps", "--fps"),
            ("height", "--height"),
            ("waterfall_rows", "--waterfall-rows"),
            ("focus_x", "--focus-x"),
            ("focus_y", "--focus-y"),
            ("light_wrap", "--light-wrap"),
            ("color_harmonize", "--color-harmonize"),
            ("equip_slot", "--equip-slot"),
            ("proxy", "--proxy"),
        ):
            if args.get(k) is not None:
                argv += [flag, str(args[k])]
        if args.get("auto_loop"):
            argv.append("--auto-loop")
        if args.get("motion_adaptive"):
            argv.append("--motion-adaptive")
        if args.get("no_light_wrap"):
            argv.append("--no-light-wrap")
        if args.get("with_avatar"):
            argv.append("--with-avatar")
        if args.get("upload"):
            argv.append("--upload")
        if args.get("auto_equip"):
            argv.append("--auto-equip")
        if args.get("download_ai_model"):
            argv.append("--download-ai-model")
        else:
            argv.append("--no-download-ai-model")
        return _run_cli_json(argv)

    if name == "batch_build_showcases":
        argv = ["batch", str(args["source"]), "-o", str(args["output_dir"]), "-m", str(args.get("mode") or "artwork")]
        if args.get("static"):
            argv.append("--static")
        if args.get("effects"):
            argv += ["--effect", ",".join(str(x) for x in args["effects"])]
        if args.get("motion_adaptive"):
            argv.append("--motion-adaptive")
        return _run_cli_json(argv)

    if name == "fetch_steam_bg":
        argv = ["fetch-bg"]
        if args.get("profile_url"):
            argv.append(str(args["profile_url"]))
        if args.get("out_dir"):
            argv += ["-o", str(args["out_dir"])]
        return _run_cli_json(argv)

    if name == "cutout_anime":
        argv = ["cutout", str(args["input_path"])]
        if args.get("output_path"):
            argv += ["-o", str(args["output_path"])]
        if args.get("download_ai_model"):
            argv.append("--download-ai-model")
        else:
            argv.append("--no-download-ai-model")
        return _run_cli_json(argv)

    if name == "upload_showcase":
        argv = ["upload", str(args["dir"])]
        if args.get("mode"):
            argv += ["-m", str(args["mode"])]
        if args.get("auto_equip"):
            argv.append("--auto-equip")
        if args.get("equip_slot") is not None:
            argv += ["--equip-slot", str(args["equip_slot"])]
        return _run_cli_json(argv)

    return {"ok": False, "error_code": "UNKNOWN_TOOL", "error": f"Unknown tool: {name}"}


def handle_jsonrpc_message(msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Handle one JSON-RPC 2.0 MCP request; returns None for notifications."""
    method = msg.get("method")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications have no id -> no response
    if req_id is None:
        return None

    if method == "initialize":
        client_ver = str(params.get("protocolVersion") or PROTOCOL_VERSION)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": client_ver,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "ping":
        return {"jsonrpc": "2.0", "id": req_id, "result": {}}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}

    if method == "tools/call":
        tool_name = str(params.get("name") or "")
        tool_args = params.get("arguments") or {}
        res = dispatch_tool(tool_name, tool_args)
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=2)}],
                "isError": not bool(res.get("ok")),
            },
        }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def main() -> int:
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception as exc:
            err = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(err, ensure_ascii=False) + "\n")
            sys.stdout.flush()
            continue

        resp = handle_jsonrpc_message(msg)
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
