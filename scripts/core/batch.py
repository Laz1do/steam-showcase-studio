"""Batch folder / batch.json Steam showcase processing + unified overview HTML generator."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path
from typing import Any, Callable, Dict, List

from .media import GIF_EXTS, IMAGE_EXTS, VIDEO_EXTS

MEDIA_EXTS = VIDEO_EXTS | IMAGE_EXTS | GIF_EXTS


def _load_batch_specs(source: Path, defaults: Dict[str, Any]) -> List[Dict[str, Any]]:
    source = source.resolve()
    if not source.exists():
        raise FileNotFoundError(f"找不到批量输入目录或配置文件: {source}")

    if source.is_dir():
        files = sorted(
            [
                p
                for p in source.iterdir()
                if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in MEDIA_EXTS
            ],
            key=lambda p: p.name.lower(),
        )
        if not files:
            raise FileNotFoundError(f"目录中没有找到受支持的视频/GIF/图片素材: {source}")
        return [{"input": str(p), **defaults} for p in files]

    if source.suffix.lower() == ".json":
        raw = json.loads(source.read_text(encoding="utf-8"))
        entries = raw.get("items", raw) if isinstance(raw, dict) else raw
        if not isinstance(entries, list) or not entries:
            raise ValueError(f"批量配置文件 {source} 必须包含非空任务数组")
        specs: List[Dict[str, Any]] = []
        base_dir = source.parent
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            merged = dict(defaults)
            merged.update(entry)
            for key in ("input", "bg", "fg"):
                val = merged.get(key)
                if val and isinstance(val, str) and not val.startswith(("http://", "https://", "auto")):
                    p = Path(val)
                    if not p.is_absolute():
                        merged[key] = str((base_dir / p).resolve())
            specs.append(merged)
        if not specs:
            raise ValueError(f"批量配置文件 {source} 中无有效任务")
        return specs

    raise ValueError(f"批量模式仅支持文件夹或 .json 配置文件: {source}")


def _build_item_argv(spec: Dict[str, Any], out_dir: Path) -> List[str]:
    mode = str(spec.get("mode") or "artwork")
    argv = ["build", "-m", mode, "-o", str(out_dir)]

    if spec.get("bg"):
        argv += ["--bg", str(spec["bg"])]
    if spec.get("fg"):
        argv += ["--fg", str(spec["fg"])]
    elif spec.get("input"):
        argv += ["-i", str(spec["input"])]

    if spec.get("static"):
        argv.append("--static")
    if spec.get("blend"):
        argv += ["--blend", str(spec["blend"])]
    if spec.get("start") not in (None, ""):
        argv += ["--start", str(spec["start"])]
    if spec.get("duration") not in (None, ""):
        argv += ["--duration", str(spec["duration"])]
    if spec.get("loop_mode") and spec["loop_mode"] != "normal":
        argv += ["--loop-mode", str(spec["loop_mode"])]
    if spec.get("auto_loop"):
        argv.append("--auto-loop")
    if spec.get("fps") not in (None, ""):
        argv += ["--fps", str(spec["fps"])]
    if spec.get("height") not in (None, ""):
        argv += ["--height", str(spec["height"])]
    if spec.get("focus_x") not in (None, ""):
        argv += ["--focus-x", str(spec["focus_x"])]
    if spec.get("focus_y") not in (None, ""):
        argv += ["--focus-y", str(spec["focus_y"])]
    if spec.get("effect"):
        eff = spec["effect"]
        argv += ["--effect", ",".join(eff) if isinstance(eff, list) else str(eff)]
    if spec.get("custom_effect"):
        ce = spec["custom_effect"]
        for c in (ce if isinstance(ce, list) else [ce]):
            argv += ["--custom-effect", str(c)]
    if spec.get("motion_adaptive"):
        argv.append("--motion-adaptive")
    if spec.get("light_wrap") not in (None, ""):
        argv += ["--light-wrap", str(spec["light_wrap"])]
    if spec.get("color_harmonize") not in (None, ""):
        argv += ["--color-harmonize", str(spec["color_harmonize"])]
    if spec.get("no_light_wrap"):
        argv.append("--no-light-wrap")
    if spec.get("cutout_clean") not in (None, ""):
        argv += ["--cutout-clean", str(spec["cutout_clean"])]
    if spec.get("cutout_choke") not in (None, ""):
        argv += ["--cutout-choke", str(spec["cutout_choke"])]
    if spec.get("no_trim_fg"):
        argv.append("--no-trim-fg")
    if spec.get("no_temporal_smooth"):
        argv.append("--no-temporal-smooth")
    if spec.get("parallax_3d") and float(spec["parallax_3d"]) > 0:
        argv += ["--parallax-3d", str(spec["parallax_3d"])]
    if spec.get("stabilize") and float(spec["stabilize"]) > 0:
        argv += ["--stabilize", str(spec["stabilize"])]
    if spec.get("title"):
        argv += ["--title", str(spec["title"])]
    if spec.get("subtitle"):
        argv += ["--subtitle", str(spec["subtitle"])]
    if spec.get("watermark"):
        argv += ["--watermark", str(spec["watermark"])]
    if spec.get("target_mb") not in (None, ""):
        argv += ["--target-mb", str(spec["target_mb"])]
    return argv


def _write_overview_html(out_root: Path, summary: Dict[str, Any]) -> Path:
    cards: List[str] = []
    for item in summary["items"]:
        status_ok = item["ok"]
        badge_cls = "ok" if status_ok else "err"
        badge_txt = "PASS ≤5MB" if status_ok else "FAILED"
        rel_dir = item["subdir"]
        thumbs = ""
        meta_parts = []
        if status_ok and item.get("manifest"):
            for f in item["manifest"].get("files", []):
                rel_img = f"{rel_dir}/{f['name']}"
                thumbs += f'<img src="{html.escape(rel_img)}" alt="{html.escape(f["name"])}">'
                meta_parts.append(f"{f['name']} · {f['width']}×{f['height']} · {f['size_mb']} MB")
        else:
            meta_parts.append(item.get("error") or "处理失败")

        preview_link = (
            f'<a class="btn" href="{html.escape(rel_dir)}/preview.html" target="_blank">打开预览页</a>'
            if status_ok
            else ""
        )
        cards.append(
            f"""
            <article class="card">
              <div class="head">
                <div>
                  <h3>{html.escape(item["label"])}</h3>
                  <div class="meta">{html.escape(item["mode"])} · {html.escape(" / ".join(meta_parts))}</div>
                </div>
                <div class="actions">
                  <span class="badge {badge_cls}">{badge_txt}</span>
                  {preview_link}
                </div>
              </div>
              <div class="gallery">{thumbs or '<div class="empty">无预览切片</div>'}</div>
            </article>
            """
        )

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Steam Showcase Studio · 批量生成总览</title>
<style>
  :root {{ --canvas:#F5F6F8; --surface:#FFFFFF; --panel:#ECEEF2; --text:#18191C; --text2:#636770; --accent:#E84C4F; --ok:#2F7D57; }}
  * {{ box-sizing:border-box; }}
  body {{ margin:0; padding:32px 24px 64px; background:var(--canvas); color:var(--text);
          font-family:Inter,"Segoe UI","Microsoft YaHei UI",system-ui,sans-serif; font-size:14px; }}
  .wrap {{ max-width:920px; margin:0 auto; display:flex; flex-direction:column; gap:20px; }}
  header {{ display:flex; justify-content:space-between; align-items:baseline; flex-wrap:wrap; gap:12px; }}
  h1 {{ margin:0; font-size:22px; font-weight:600; }}
  .stats {{ color:var(--text2); font-variant-numeric:tabular-nums; }}
  .card {{ background:var(--surface); border-radius:18px; padding:18px 20px; border:1px solid rgba(24,25,28,.075);
           box-shadow:0 10px 26px -16px rgba(15,23,42,.16); display:flex; flex-direction:column; gap:14px; }}
  .head {{ display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; }}
  .head h3 {{ margin:0; font-size:15px; font-weight:600; }}
  .meta {{ font-size:12.5px; color:var(--text2); margin-top:3px; font-variant-numeric:tabular-nums; }}
  .actions {{ display:flex; align-items:center; gap:8px; }}
  .badge {{ padding:4px 10px; border-radius:999px; font-size:12px; font-weight:600; }}
  .badge.ok {{ background:rgba(47,125,87,.10); color:var(--ok); }}
  .badge.err {{ background:rgba(232,76,79,.12); color:var(--accent); }}
  .btn {{ display:inline-flex; align-items:center; height:32px; padding:0 12px; border-radius:9px;
          background:var(--accent); color:#fff; text-decoration:none; font-size:12.5px; font-weight:500; }}
  .gallery {{ display:flex; gap:8px; justify-content:center; padding:14px; border-radius:12px; background:var(--panel); overflow-x:auto; }}
  .gallery img {{ max-height:220px; width:auto; border-radius:6px; display:block; }}
  .empty {{ color:var(--text2); font-size:13px; padding:16px; }}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <h1>Steam 展柜批量生成总览</h1>
    <div class="stats">总计 {summary["total"]} 项 · 成功 {summary["succeeded"]} · 失败 {summary["failed"]}</div>
  </header>
  {"".join(cards)}
</div>
</body>
</html>
"""
    overview = out_root / "batch_overview.html"
    overview.write_text(doc, encoding="utf-8")
    return overview


def run_batch(
    source: Path,
    out_root: Path,
    defaults: Dict[str, Any],
    run_single_build: Callable[[List[str]], int],
) -> Dict[str, Any]:
    """Process all items in a folder or batch.json and write `batch_overview.html` + `batch_summary.json`."""
    out_root = out_root.resolve()
    out_root.mkdir(parents=True, exist_ok=True)
    specs = _load_batch_specs(source, defaults)

    results: List[Dict[str, Any]] = []
    succeeded = 0
    failed = 0

    for idx, spec in enumerate(specs, 1):
        src_ref = str(spec.get("fg") or spec.get("input") or spec.get("bg") or f"item_{idx}")
        label = str(spec.get("name") or Path(src_ref).name)
        safe_stem = re.sub(r"[^0-9A-Za-z_\u4e00-\u9fff-]+", "_", Path(label).stem)[:24] or f"item_{idx}"
        subdir = f"{idx:02d}_{safe_stem}"
        item_out = out_root / subdir
        argv = _build_item_argv(spec, item_out)

        print(f"\n=== [批量 {idx}/{len(specs)}] {label} -> {subdir} ===", flush=True)
        entry: Dict[str, Any] = {
            "index": idx,
            "label": label,
            "mode": str(spec.get("mode") or "artwork"),
            "subdir": subdir,
            "out_dir": str(item_out),
            "ok": False,
            "manifest": None,
            "error": None,
        }
        try:
            rc = int(run_single_build(argv))
            mf = item_out / "manifest.json"
            if rc == 0 and mf.exists():
                entry["ok"] = True
                entry["manifest"] = json.loads(mf.read_text(encoding="utf-8"))
                succeeded += 1
            else:
                entry["error"] = f"退出码 {rc}"
                failed += 1
        except Exception as exc:
            entry["error"] = str(exc)
            failed += 1
        results.append(entry)

    summary: Dict[str, Any] = {
        "source": str(source.resolve()),
        "out_root": str(out_root),
        "total": len(specs),
        "succeeded": succeeded,
        "failed": failed,
        "items": results,
    }
    overview_path = _write_overview_html(out_root, summary)
    summary["overview_html"] = str(overview_path)
    (out_root / "batch_summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"\n[批量完成] 成功 {succeeded}/{len(specs)}，总览页: {overview_path}", flush=True)
    return summary
