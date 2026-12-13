"""Offline Steam Profile HTML preview & upload cheatsheet generator."""

from __future__ import annotations

import html
import json
import sys
from pathlib import Path
from typing import List, Optional

from .gif_encoder import EncodeResult
from .specs import BLANK_TITLE_CHAR, BLANK_TITLE_JS, STEAM_UPLOAD_URL, ShowcaseSpec


def generate_preview_html(
    out_dir: Path,
    spec: ShowcaseSpec,
    results: List[EncodeResult],
    bg_rel_path: Optional[str] = None,
    bg_is_video: bool = False,
    avatar_rel_path: Optional[str] = None,
    profile_name: str = "Steam Player",
    extra_meta: Optional[dict] = None,
) -> Path:
    """Write a self-contained offline Steam-style `preview.html` and `upload_guide.txt`."""
    preview_path = out_dir / "preview.html"

    # Build showcase panel HTML
    if spec.key == "featured":
        r = results[0]
        showcase_html = (
            f'<div class="showcase-featured">'
            f'<img src="{html.escape(r.path.name)}" alt="Featured Artwork" style="width:630px;height:auto;">'
            f"</div>"
        )
    elif spec.key in ("artwork", "screenshot"):
        main_r, side_r = results[0], results[1]
        showcase_html = (
            f'<div class="showcase-artwork" style="gap:{spec.gap}px;">'
            f'<img class="art-main" src="{html.escape(main_r.path.name)}" alt="Main Artwork">'
            f'<img class="art-side" src="{html.escape(side_r.path.name)}" alt="Side Artwork">'
            f"</div>"
        )
    elif spec.key == "guide":  # guide 4-piece
        imgs = "".join(
            f'<img class="guide-tile" src="{html.escape(r.path.name)}" alt="Guide {idx + 1}">'
            for idx, r in enumerate(results)
        )
        showcase_html = f'<div class="showcase-guide">{imgs}</div>'
    else:  # workshop 5-piece
        imgs = "".join(
            f'<img class="ws-tile" src="{html.escape(r.path.name)}" alt="Workshop {idx + 1}">'
            for idx, r in enumerate(results)
        )
        showcase_html = f'<div class="showcase-workshop">{imgs}</div>'

    # Background element behind the 976px Steam profile container
    bg_layer_html = ""
    if bg_rel_path:
        esc_bg = html.escape(bg_rel_path)
        if bg_is_video:
            bg_layer_html = (
                f'<div class="bg-media">'
                f'<video src="{esc_bg}" autoplay loop muted playsinline></video>'
                f"</div>"
            )
        else:
            bg_layer_html = (
                f'<div class="bg-media">'
                f'<img src="{esc_bg}" alt="Profile Background">'
                f"</div>"
            )

    avatar_html = (
        f'<img src="{html.escape(avatar_rel_path)}" alt="Avatar">'
        if avatar_rel_path
        else (
            '<div class="avatar-placeholder" aria-label="Default Avatar">'
            '<svg width="78" height="78" viewBox="0 0 64 64" fill="none" xmlns="http://www.w3.org/2000/svg">'
            '<path d="M22.5 23.5C22.5 17.7 26.8 13.5 32.6 13.5C38.4 13.5 42.5 17.2 42.5 22.3C42.5 26.2 40.3 28.8 36.7 31.1C33.8 32.9 32.8 34.4 32.8 37.8V39.2H27.4V37.3C27.4 32.7 29.1 30.1 32.8 27.8C35.5 26.1 36.8 24.6 36.8 22.4C36.8 19.9 35.1 18.2 32.4 18.2C29.5 18.2 27.8 20.1 27.7 23.5H22.5ZM27.1 44.2H33.3V50.5H27.1V44.2Z" fill="#B8C7D4"/>'
            '</svg>'
            '</div>'
        )
    )

    limit_lbl = "2MB" if spec.key == "guide" else "5MB"
    rows_html = []
    for r in results:
        status_cls = "ok" if r.within_limit else "warn"
        status_txt = f"PASS ≤{limit_lbl}" if r.within_limit else f"OVER {limit_lbl}!"
        patch_txt = "0x21 已修补" if r.tail_patched else "0x3B 未修补"
        if r.workshop_height_patched:
            patch_txt += " + 高度回写"
        rows_html.append(
            f"<tr>"
            f"<td><code>{html.escape(r.path.name)}</code></td>"
            f"<td>{r.width} × {r.height}</td>"
            f"<td>{r.frame_count} 帧 / {r.fps} fps</td>"
            f"<td>{r.colors} 色 ({html.escape(r.dither)})</td>"
            f"<td><span class='badge {status_cls}'>{r.size_mb:.2f} MB · {status_txt}</span></td>"
            f"<td><span class='badge info'>{patch_txt}</span></td>"
            f"</tr>"
        )

    notes_li = "".join(f"<li>{html.escape(n)}</li>" for n in spec.upload_notes_zh)

    # Zero-F12 draggable bookmarklet tailored to this exact showcase type
    if spec.key == "workshop":
        bm_payload = (
            "javascript:(function(){var $J=window.$J||window.jQuery;"
            "window.v_trim=function(s){return s};"
            "var t=document.getElementById('title');if(t)t.value=' \\n'+Array(127).join('\\t');"
            "if($J){$J('[name=consumer_app_id]').val(480);$J('[name=file_type]').val(0);$J('[name=visibility]').val(0);}"
            "var a=document.getElementById('agree_terms');if(a)a.checked=true;"
            "if(typeof SubmitItem==='function')SubmitItem();"
            "else{var b=document.querySelector('#SubmitItemForm .btn_green_white_innerfade');if(b)b.click();}})();"
        )
        bm_label = "⚡ Steam工坊5格一键上传"
    elif spec.key == "guide":
        bm_payload = (
            "javascript:(function(){var $J=window.$J||window.jQuery;"
            "window.v_trim=function(s){return s};"
            "var t=document.getElementById('title');if(t)t.value=' \\n'+Array(127).join('\\t');"
            "if($J){$J('[name=consumer_app_id]').val(767);$J('[name=file_type]').val(9);$J('[name=visibility]').val(0);}"
            "var a=document.getElementById('agree_terms');if(a)a.checked=true;"
            "if(typeof SubmitItem==='function')SubmitItem();"
            "else{var b=document.querySelector('#SubmitItemForm .btn_green_white_innerfade');if(b)b.click();}})();"
        )
        bm_label = "⚡ Steam指南4格一键上传"
    elif spec.key == "screenshot":
        bm_payload = (
            "javascript:(function(){var $J=window.$J||window.jQuery;"
            "window.v_trim=function(s){return s};"
            "var t=document.getElementById('title');if(t)t.value=' \\n'+Array(127).join('\\t');"
            "if($J){$J('#image_width').val(1000).attr('id','');$J('#image_height').val(1).attr('id','');$J('[name=file_type]').val(5);}"
            "var a=document.getElementById('agree_terms');if(a)a.checked=true;"
            "if(typeof SubmitItem==='function')SubmitItem();"
            "else{var b=document.querySelector('#SubmitItemForm .btn_green_white_innerfade');if(b)b.click();}})();"
        )
        bm_label = "⚡ Steam截图长图一键上传"
    else:
        bm_payload = (
            "javascript:(function(){var $J=window.$J||window.jQuery;"
            "window.v_trim=function(s){return s};"
            "var t=document.getElementById('title');if(t)t.value=' \\n'+Array(127).join('\\t');"
            "if($J){$J('#image_width').val(1000).attr('id','');$J('#image_height').val(1).attr('id','');}"
            "else{document.getElementsByName('image_width')[0].value=1000;document.getElementsByName('image_height')[0].value=1;}"
            "var a=document.getElementById('agree_terms');if(a)a.checked=true;"
            "if(typeof SubmitItem==='function')SubmitItem();"
            "else{var b=document.querySelector('#SubmitItemForm .btn_green_white_innerfade');if(b)b.click();}})();"
        )
        bm_label = "⚡ Steam长图一键上传"

    bg_cal = (extra_meta or {}).get("bg_calibration") if isinstance(extra_meta, dict) else None
    header_h = 224
    if isinstance(bg_cal, dict) and isinstance(bg_cal.get("header_height"), (int, float)) and bg_cal["header_height"] >= 224:
        header_h = int(round(float(bg_cal["header_height"])))
    is_myart = spec.key in ("featured", "artwork")
    cal_warnings = (bg_cal.get("warnings") or []) if isinstance(bg_cal, dict) else []
    warn_banner_html = ""
    if cal_warnings:
        items_li = "".join(f"<li>{html.escape(str(w))}</li>" for w in cal_warnings)
        warn_banner_html = (
            '<div class="align-warn">'
            '<strong>⚠ Steam 背景对齐提醒</strong>'
            f'<ul>{items_li}</ul>'
            '</div>'
        )
    sub_header_html = ""
    if spec.key == "workshop":
        sub_header_html = '<div class="showcase-subheader workshop">我的创意工坊</div>'
    elif spec.key == "guide":
        sub_header_html = '<div class="showcase-subheader guides">我的指南</div>'
    showcase_box_cls = "showcase-box myart" if is_myart else "showcase-box"
    showcase_hdr_html = "" if is_myart else f'<div class="showcase-header">{html.escape(spec.title_zh)}</div>'

    page = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Steam 动态展柜预览 — {html.escape(spec.title_zh)}</title>
<style>
  :root {{
    --steam-bg: #1b2838;
    --panel-bg: rgba(18, 21, 26, 0.86);
    --card-bg: rgba(12, 16, 22, 0.78);
    --accent: #66c0f4;
    --text: #c7d5e0;
    --ok: #5ba32b;
    --warn: #d94126;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    font-family: "Microsoft YaHei", "Segoe UI", system-ui, sans-serif;
    background: #0e141b;
    color: var(--text);
    overflow-x: auto;
  }}
  .stage {{
    position: relative;
    min-height: 100vh;
    width: 100%;
    display: flex;
    flex-direction: column;
    align-items: center;
    padding-bottom: 60px;
  }}
  .bg-media {{
    position: absolute;
    top: 0;
    left: 50%;
    transform: translateX(-50%);
    pointer-events: none;
    z-index: 0;
    overflow: hidden;
  }}
  .bg-media video {{
    display: block;
    width: 1920px;
    height: auto;
    max-width: none;
  }}
  .bg-media img {{
    display: block;
    max-width: none;
  }}
  .profile-container {{
    position: relative;
    z-index: 1;
    width: 976px;
    background: var(--panel-bg);
    min-height: 820px;
    padding-bottom: 32px;
    box-shadow: 0 0 40px rgba(0, 0, 0, 0.65);
  }}
  .profile-header {{
    height: {header_h}px;
    padding: 36px 26px 0 26px;
    display: flex;
    align-items: flex-start;
    gap: 24px;
  }}
  .avatar-box {{
    width: 164px;
    height: 164px;
    border: 2px solid #57cbde;
    background: #141b24;
    flex-shrink: 0;
    overflow: hidden;
  }}
  .avatar-box img {{
    width: 164px;
    height: 164px;
    display: block;
    object-fit: cover;
  }}
  .avatar-placeholder {{
    width: 100%;
    height: 100%;
    display: grid;
    place-items: center;
    background: linear-gradient(180deg, #4b5968 0%, #2c3642 100%);
    box-shadow: inset 0 0 0 1px rgba(255, 255, 255, .12);
  }}
  .header-info {{
    padding-top: 8px;
    flex: 1;
  }}
  .header-name {{
    font-size: 24px;
    color: #fff;
    margin: 0 0 8px 0;
  }}
  .header-sub {{
    font-size: 13px;
    color: #8f98a0;
  }}
  .level-badge {{
    margin-top: 8px;
    display: inline-flex;
    align-items: center;
    gap: 10px;
    color: #fff;
    font-size: 15px;
  }}
  .level-circle {{
    width: 34px;
    height: 34px;
    border-radius: 50%;
    border: 2px solid #c02942;
    display: grid;
    place-items: center;
    font-weight: 700;
    font-size: 14px;
  }}
  .profile-body {{
    display: flex;
    padding: 16px 12px 0 12px;
    gap: 16px;
  }}
  .left-col {{
    width: 652px;
  }}
  .right-col {{
    width: 284px;
    background: var(--card-bg);
    border-radius: 4px;
    padding: 16px;
    height: fit-content;
    font-size: 13px;
    color: #8f98a0;
  }}
  .showcase-box {{
    background: rgba(0, 0, 0, 0.32);
    border-radius: 3px;
    padding: 0;
  }}
  .showcase-box.myart .showcase-body {{
    padding: 15px 10px 11px 10px;
  }}
  .showcase-box:not(.myart) .showcase-body {{
    padding: 20px 10px 11px 10px;
  }}
  .showcase-header {{
    height: 40px;
    line-height: 30px;
    font-size: 16px;
    color: #fff;
    padding: 5px 10px;
    background: rgba(0, 0, 0, 0.28);
  }}
  .showcase-subheader {{
    margin: 10px;
    padding: 10px;
    height: 58px;
    line-height: 38px;
    font-size: 18px;
    color: #fff;
    background: rgba(0, 0, 0, 0.22);
    border-radius: 4px;
  }}
  .showcase-subheader.guides {{
    padding: 8px;
    height: 54px;
  }}
  .align-warn {{
    margin: 0 0 16px 0;
    padding: 12px 14px;
    border-radius: 6px;
    background: rgba(217, 119, 6, 0.16);
    border: 1px solid rgba(245, 158, 11, 0.45);
    color: #fde68a;
    font-size: 13px;
    line-height: 1.6;
  }}
  .align-warn ul {{ margin: 6px 0 0 18px; padding: 0; }}
  .showcase-featured img {{
    display: block;
    border: 1px solid #000;
  }}
  .showcase-artwork {{
    display: flex;
    align-items: flex-start;
  }}
  .showcase-artwork .art-main {{
    width: 506px;
    height: auto;
    display: block;
    border: 1px solid #000;
  }}
  .showcase-artwork .art-side {{
    width: 100px;
    height: auto;
    display: block;
    border: 1px solid #000;
  }}
  .showcase-workshop {{
    display: flex;
    gap: 4px;
    align-items: flex-start;
  }}
  .showcase-workshop .ws-tile {{
    width: 122px;
    height: auto;
    display: block;
    border: 1px solid #000;
  }}
  .showcase-guide {{
    display: flex;
    gap: 4px;
    align-items: flex-start;
  }}
  .showcase-guide .guide-tile {{
    width: 150px;
    height: auto;
    display: block;
    border: 1px solid #000;
  }}
  .tools-panel {{
    position: relative;
    z-index: 2;
    width: 976px;
    margin-top: 24px;
    background: #16202d;
    border: 1px solid #2a475e;
    border-radius: 6px;
    padding: 20px 24px;
  }}
  .tools-panel h2 {{
    margin: 0 0 14px 0;
    font-size: 18px;
    color: #fff;
  }}
  .tools-panel h3 {{
    margin: 18px 0 8px 0;
    font-size: 14px;
    color: var(--accent);
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 13px;
  }}
  th, td {{
    text-align: left;
    padding: 8px 10px;
    border-bottom: 1px solid #24364a;
  }}
  th {{ color: #8f98a0; font-weight: 600; }}
  .badge {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 3px;
    font-size: 12px;
    font-weight: 600;
  }}
  .badge.ok {{ background: rgba(91, 163, 43, 0.22); color: #9be564; }}
  .badge.warn {{ background: rgba(217, 65, 38, 0.25); color: #ff8e7a; }}
  .badge.info {{ background: rgba(102, 192, 244, 0.16); color: #8fd4ff; }}
  .code-row {{
    display: flex;
    gap: 8px;
    align-items: stretch;
    margin-bottom: 10px;
  }}
  pre {{
    margin: 0;
    flex: 1;
    background: #0d131b;
    border: 1px solid #2a475e;
    border-radius: 4px;
    padding: 10px 12px;
    color: #d8e8f5;
    font-family: Consolas, "Cascadia Code", monospace;
    font-size: 12px;
    overflow-x: auto;
    white-space: pre-wrap;
    word-break: break-all;
  }}
  button.copy-btn {{
    background: #2a475e;
    color: #fff;
    border: none;
    border-radius: 4px;
    padding: 0 14px;
    cursor: pointer;
    font-size: 12px;
    font-weight: 600;
    min-width: 82px;
  }}
  button.copy-btn:hover {{ background: #3c6585; }}
  ol.notes {{
    margin: 8px 0 0 0;
    padding-left: 20px;
    line-height: 1.7;
    font-size: 13px;
  }}
  a.upload-link {{
    color: var(--accent);
    text-decoration: none;
    font-weight: 600;
  }}
  a.upload-link:hover {{ text-decoration: underline; }}
</style>
</head>
<body>
<div class="stage">
  {bg_layer_html}
  <div class="profile-container">
    <div class="profile-header">
      <div class="avatar-box">{avatar_html}</div>
      <div class="header-info">
        <div class="header-name">{html.escape(profile_name)}</div>
        <div class="header-sub">Steam 动态展柜本地预览 · {html.escape(spec.title_zh)} ({html.escape(spec.title_en)})</div>
        <div class="level-badge"><span>等级</span><span class="level-circle">50</span></div>
      </div>
    </div>
    <div class="profile-body">
      <div class="left-col">
        <div class="{showcase_box_cls}">
          {showcase_hdr_html}
          {sub_header_html}
          <div class="showcase-body">{showcase_html}</div>
        </div>
      </div>
      <div class="right-col">
        <div style="color:#57cbde;font-size:16px;margin-bottom:12px;">当前在线</div>
        <div>徽章 · 24</div>
        <div style="margin-top:8px;">游戏 · 128</div>
        <div style="margin-top:8px;">艺术作品 · {len(results)}</div>
        <div style="margin-top:16px;font-size:12px;color:#6f7b85;">
          说明：此区域用于模拟 Steam 个人资料页 976px 居中布局与展柜间隙效果。
        </div>
      </div>
    </div>
  </div>

  <div class="tools-panel">
    <h2>📦 导出文件检查与 Steam 上传助手</h2>
    {warn_banner_html}
    <table>
      <thead>
        <tr>
          <th>文件名</th>
          <th>尺寸 (px)</th>
          <th>帧数 / 帧率</th>
          <th>调色盘</th>
          <th>文件体积 (上限 5MB)</th>
          <th>Hex 状态</th>
        </tr>
      </thead>
      <tbody>
        {"".join(rows_html)}
      </tbody>
    </table>

    <h3>1. 免 F12 极简上传（最推荐：拖到浏览器书签栏点一下即提交）</h3>
    <div style="display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-bottom:12px;background:#0d131b;padding:12px 14px;border-radius:6px;border:1px solid #2a475e;">
      <a href="{html.escape(bm_payload)}" style="display:inline-block;background:#2b6cb0;color:#fff;padding:8px 14px;border-radius:5px;text-decoration:none;font-weight:700;font-size:13px;" title="按住拖到浏览器书签栏">{bm_label}</a>
      <span style="font-size:12px;color:#8f98a0;">
        ① 把左侧蓝色按钮<strong>按住拖到浏览器书签栏</strong> → ② 打开 <a class="upload-link" href="{STEAM_UPLOAD_URL}" target="_blank" rel="noreferrer">Steam 上传页</a> 选好 GIF → ③ 点一下书签栏里的按钮，自动填空白标题 + 勾选原创 + 注入参数 + 提交（无需 F12）！
      </span>
    </div>

    <h3>2. 手动 F12 控制台代码（备用）</h3>
    <div class="code-row">
      <pre id="url-code">{STEAM_UPLOAD_URL}</pre>
      <button class="copy-btn" onclick="copyText('url-code', this)">复制链接</button>
    </div>
    <div class="code-row">
      <pre id="js-main">{html.escape(spec.console_js)}</pre>
      <button class="copy-btn" onclick="copyText('js-main', this)">复制代码</button>
    </div>
    <div style="font-size:12px;color:#8f98a0;margin-bottom:6px;">备用写法（如主写法报错时使用）：</div>
    <div class="code-row">
      <pre id="js-alt">{html.escape(spec.console_js_alt)}</pre>
      <button class="copy-btn" onclick="copyText('js-alt', this)">复制备用</button>
    </div>

    <h3>3. 隐藏作品标题（可选：让展柜下方不显示名字）</h3>
    <div class="code-row">
      <pre id="js-blank">{html.escape(BLANK_TITLE_JS)}</pre>
      <button class="copy-btn" onclick="copyText('js-blank', this)">复制空白代码</button>
    </div>

    <h3>4. 上传步骤提醒</h3>
    <ol class="notes">{notes_li}</ol>
  </div>
</div>

<script>
function copyText(id, btn) {{
  const text = document.getElementById(id).textContent;
  navigator.clipboard.writeText(text).then(() => {{
    const old = btn.textContent;
    btn.textContent = '已复制 ✓';
    setTimeout(() => btn.textContent = old, 1400);
  }});
}}
</script>
</body>
</html>
"""
    preview_path.write_text(page, encoding="utf-8")

    # Also write a concise plain-text upload guide + JSON manifest for scripting/inspection
    guide_lines = [
        f"=== Steam 动态展柜上传指南 ({spec.title_zh}) ===",
        f"上传地址: {STEAM_UPLOAD_URL}",
        "",
        "[F12 控制台代码]",
        spec.console_js,
        "",
        "[备用控制台代码]",
        spec.console_js_alt,
        "",
        "[空白标题控制台代码（可选）]",
        BLANK_TITLE_JS,
        f"或直接粘贴隐形标题字符: [{BLANK_TITLE_CHAR}]",
        "",
        "[导出文件清单]",
    ]
    for r in results:
        guide_lines.append(
            f"- {r.path.name}: {r.width}x{r.height}, {r.frame_count}帧 @ {r.fps}fps, "
            f"{r.colors}色, {r.size_mb:.2f}MB ({'OK' if r.within_limit else f'EXCEEDS {limit_lbl}'}), "
            f"tail={'0x21' if r.tail_patched else '0x3B'}"
        )
    guide_lines += ["", "[操作步骤]"] + [f"{i + 1}. {n}" for i, n in enumerate(spec.upload_notes_zh)]
    (out_dir / "upload_guide.txt").write_text("\n".join(guide_lines) + "\n", encoding="utf-8")

    manifest = {
        "mode": spec.key,
        "title": spec.title_zh,
        "canvas_width": spec.canvas_width,
        "gap": spec.gap,
        "upload_url": STEAM_UPLOAD_URL,
        "console_js": spec.console_js,
        "files": [
            {
                "name": r.path.name,
                "width": r.width,
                "height": r.height,
                "frames": r.frame_count,
                "fps": r.fps,
                "colors": r.colors,
                "dither": r.dither,
                "size_bytes": r.size_bytes,
                "size_mb": round(r.size_mb, 3),
                "within_5mb": r.within_limit,
                "tail_patched": r.tail_patched,
                "workshop_height_patched": r.workshop_height_patched,
            }
            for r in results
        ],
        "extra": extra_meta or {},
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # Auto-generate a 1-click zero-F12 upload launcher right inside the output folder
    if getattr(sys, "frozen", False):
        upload_cmd = f'"{sys.executable}" --internal-cli upload "%~dp0." --auto-equip'
    else:
        cli_path = Path(__file__).resolve().parents[1] / "steam_showcase.py"
        upload_cmd = f'python -B "{cli_path}" upload "%~dp0." --auto-equip'
    bat_content = (
        "@echo off\r\n"
        "chcp 65001 >nul\r\n"
        f"{upload_cmd}\r\n"
        "pause\r\n"
    )
    (out_dir / "一键上传到Steam.bat").write_text(bat_content, encoding="utf-8")
    return preview_path


def generate_waterfall_overview_html(
    out_dir: Path,
    spec: ShowcaseSpec,
    rows: List[dict],
    gap_px: int = 66,
    profile_name: str = "Steam Player",
) -> Path:
    """Generate a vertical stacked Steam-profile preview for multi-showcase waterfall builds."""
    boxes = []
    for row in rows:
        idx = row["row_index"]
        subdir = row["subdir"]
        files = row["files"]
        if spec.key == "featured":
            inner = (
                f'<div class="showcase-featured">'
                f'<img src="{html.escape(subdir)}/{html.escape(files[0]["name"])}" style="width:630px;height:auto;">'
                f"</div>"
            )
        elif spec.key in ("artwork", "screenshot"):
            inner = (
                f'<div class="showcase-artwork" style="gap:{spec.gap}px;">'
                f'<img class="art-main" src="{html.escape(subdir)}/{html.escape(files[0]["name"])}">'
                f'<img class="art-side" src="{html.escape(subdir)}/{html.escape(files[1]["name"])}">'
                f"</div>"
            )
        elif spec.key == "guide":
            imgs = "".join(
                f'<img class="guide-tile" src="{html.escape(subdir)}/{html.escape(f["name"])}">'
                for f in files
            )
            inner = f'<div class="showcase-guide">{imgs}</div>'
        else:
            imgs = "".join(
                f'<img class="ws-tile" src="{html.escape(subdir)}/{html.escape(f["name"])}">'
                for f in files
            )
            inner = f'<div class="showcase-workshop">{imgs}</div>'
        boxes.append(
            f'<div class="showcase-box" style="margin-bottom:{max(12, gap_px - 36)}px;">'
            f'<div class="showcase-header">{html.escape(spec.title_zh)} · 第 {idx} 排 '
            f'<a href="{html.escape(subdir)}/preview.html" target="_blank" style="color:#66c0f4;font-size:12px;margin-left:8px;">单排详情</a></div>'
            f"{inner}"
            f"</div>"
        )

    doc = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<title>Steam 多展柜瀑布流预览 ({len(rows)} 排)</title>
<style>
  body {{ margin:0; background:#0e141b; color:#c7d5e0; font-family:"Microsoft YaHei","Segoe UI",sans-serif; padding:24px 0 60px; }}
  .profile {{ width:976px; margin:0 auto; background:rgba(18,21,26,.92); padding:24px 12px 36px; box-shadow:0 0 40px rgba(0,0,0,.6); }}
  .hdr {{ padding:0 12px 18px; display:flex; justify-content:space-between; align-items:baseline; }}
  .hdr h1 {{ margin:0; font-size:20px; color:#fff; }}
  .hdr span {{ font-size:13px; color:#8f98a0; }}
  .left-col {{ width:652px; }}
  .showcase-box {{ background:rgba(0,0,0,.32); border-radius:3px; padding:0 11px 11px; }}
  .showcase-header {{ height:30px; line-height:30px; font-size:14px; color:#fff; }}
  .showcase-featured img, .showcase-artwork img, .showcase-workshop img, .showcase-guide img {{ display:block; border:1px solid #000; height:auto; }}
  .showcase-artwork {{ display:flex; align-items:flex-start; }}
  .showcase-artwork .art-main {{ width:506px; }}
  .showcase-artwork .art-side {{ width:100px; }}
  .showcase-workshop {{ display:flex; gap:4px; }}
  .showcase-workshop .ws-tile {{ width:122px; }}
  .showcase-guide {{ display:flex; gap:4px; }}
  .showcase-guide .guide-tile {{ width:150px; }}
</style>
</head>
<body>
<div class="profile">
  <div class="hdr">
    <h1>{html.escape(profile_name)} · 多展柜垂直瀑布流（{len(rows)} 排）</h1>
    <span>{html.escape(spec.title_zh)} · 展柜垂直间距扣除 {gap_px}px</span>
  </div>
  <div class="left-col">
    {"".join(boxes)}
  </div>
</div>
</body>
</html>
"""
    preview_path = out_dir / "preview.html"
    preview_path.write_text(doc, encoding="utf-8")
    return preview_path
