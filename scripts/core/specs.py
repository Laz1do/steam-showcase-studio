"""Steam profile showcase geometry & upload specifications (verified against live Steam profilev2.css)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple


# Strict Steam community artwork / workshop file size limit is 5 MB (5 * 1024 * 1024 bytes).
# Default target leaves a small safety margin for multipart overhead.
STEAM_HARD_LIMIT_BYTES = 5 * 1024 * 1024
DEFAULT_TARGET_MB = 4.90
STEAM_GUIDE_HARD_LIMIT_BYTES = 2 * 1024 * 1024
GUIDE_TARGET_MB = 1.95

STEAM_UPLOAD_URL = "https://steamcommunity.com/sharedfiles/edititem/767/3/"
STEAM_GUIDE_UPLOAD_URL = "https://steamcommunity.com/sharedfiles/editguide/?appid=753"

# Live Valve profilev2.css layout constants (100% zoom, standard desktop layout):
# - .profile_animated_background > video { width: 1920px; left: 50%; transform: translateX(-50%); }
# - .profile_header_bg { min-height: 224px; }  (grows taller with multi-line bio / custom header!)
# - .profile_content.has_profile_background { padding-top: 16px; }
# - First showcase box starts at y = header_height + 16 = 240px on a standard 224px header.
STEAM_STANDARD_BG_WIDTH = 1920
STEAM_DEFAULT_HEADER_HEIGHT = 224
STEAM_CONTENT_TOP_PADDING = 16
STEAM_SLOT1_CONTAINER_TOP = STEAM_DEFAULT_HEADER_HEIGHT + STEAM_CONTENT_TOP_PADDING  # 240


@dataclass(frozen=True)
class SliceSpec:
    name: str          # Output stem (e.g., "artwork_main")
    x: int             # Left x offset inside the showcase canvas
    width: int         # Slice width in pixels
    display_width: int # Rendered width on Steam profile


@dataclass(frozen=True)
class ShowcaseSpec:
    key: str
    title_zh: str
    title_en: str
    canvas_width: int
    gap: int
    slices: Tuple[SliceSpec, ...]
    bg_offset_x_from_center: int  # Offset from floor(bg_width / 2), e.g., -465 => x=495 on 1920px bg
    bg_offset_y: int              # Default top y offset from top of profile background (Slot #1, 224px header)
    inner_offset_y: int           # Vertical offset from `.profile_customization` box top to showcase image top
    workshop_height_pad: int      # Extra transparent bottom padding for Workshop GIFs (0 for non-workshop)
    console_js: str
    console_js_alt: str
    upload_notes_zh: Tuple[str, ...]


# Standard Showcase Specifications
SHOWCASE_SPECS: Dict[str, ShowcaseSpec] = {
    "featured": ShowcaseSpec(
        key="featured",
        title_zh="精选艺术作品展柜",
        title_en="Featured Artwork Showcase",
        canvas_width=630,
        gap=0,
        slices=(
            SliceSpec("featured_artwork", 0, 630, 630),
        ),
        bg_offset_x_from_center=-465,  # 1920/2 - 465 = 495
        bg_offset_y=256,               # 240 (Slot #1 top) + 15 (.myart pad-top) + 1 (border)
        inner_offset_y=16,
        workshop_height_pad=0,
        console_js="$J('#image_width').val(1000).attr('id',''),$J('#image_height').val(1).attr('id','');",
        console_js_alt=(
            'document.getElementsByName("image_width")[0].value=1000;'
            'document.getElementsByName("image_height")[0].value=1;'
        ),
        upload_notes_zh=(
            "打开 Steam 网页版上传页（非游戏特定艺术作品），选择文件并填写标题（或空白字符）。",
            "按 F12 打开控制台（Console），若提示粘贴保护先输入 allow pasting 回车。",
            "粘贴并回车运行控制台代码，勾选原创声明，点击“保存并继续”。",
            "在“编辑个人资料 → 展柜”中选择“精选艺术作品展柜”并装备该作品。",
        ),
    ),
    "artwork": ShowcaseSpec(
        key="artwork",
        title_zh="艺术作品展柜（双联）",
        title_en="Artwork Showcase (2-Piece)",
        canvas_width=615,  # 506 + 9 + 100 (verified Oct 2026 on steamcommunity.com)
        gap=9,
        slices=(
            SliceSpec("artwork_main", 0, 506, 506),
            SliceSpec("artwork_side", 515, 100, 100),
        ),
        bg_offset_x_from_center=-465,  # Main starts at 495; side starts at 495+515 = 1010 (960+50)
        bg_offset_y=256,               # 240 (Slot #1 top) + 15 (.myart pad-top) + 1 (border)
        inner_offset_y=16,
        workshop_height_pad=0,
        console_js="$J('#image_width').val(1000).attr('id',''),$J('#image_height').val(1).attr('id','');",
        console_js_alt=(
            'document.getElementsByName("image_width")[0].value=1000;'
            'document.getElementsByName("image_height")[0].value=1;'
        ),
        upload_notes_zh=(
            "主图（artwork_main.gif）和右侧图（artwork_side.gif）都需要分别执行控制台代码后上传。",
            "上传前按 F12 打开 Console，粘贴并回车运行长图突破代码，再点“保存并继续”。",
            "【避坑】首次配置双联长图展柜时，右侧默认显示 3 个小格：将右侧 3 个小格全部选为同一张 artwork_side.gif 并保存，多余的 2 个格子会自动消失。",
        ),
    ),
    "screenshot": ShowcaseSpec(
        key="screenshot",
        title_zh="屏幕截图展柜（双联）",
        title_en="Screenshot Showcase (2-Piece)",
        canvas_width=615,
        gap=9,
        slices=(
            SliceSpec("screenshot_main", 0, 506, 506),
            SliceSpec("screenshot_side", 515, 100, 100),
        ),
        bg_offset_x_from_center=-465,
        bg_offset_y=301,               # 240 + 40 (.profile_customization_header) + 20 (pad-top) + 1 (border)
        inner_offset_y=61,
        workshop_height_pad=0,
        console_js=(
            "$J('#image_width').val(1000).attr('id',''),"
            "$J('#image_height').val(1).attr('id',''),"
            "$J('[name=file_type]').val(5);"
        ),
        console_js_alt=(
            'document.getElementsByName("image_width")[0].value=1000;'
            'document.getElementsByName("image_height")[0].value=1;'
            'document.getElementsByName("file_type")[0].value=5;'
        ),
        upload_notes_zh=(
            "【重要】Valve 已在 edititem/767/3/ 启用 wg_hmac 服务端签名锁死 file_type=3，网页端无法再通过 F12 把动图伪装成截图（强传只会落入艺术作品）。",
            "静态图（PNG/JPG）支持通过本工具自动导入本机 Steam 客户端截图库（userdata/<账号>/760/remote/<AppID>/screenshots/），在 Steam「查看 → 截图」点击上传即可 100% 装入截图展柜。",
            "如需 506+100 双联动态 GIF 展柜，请直接选用尺寸完全一致的「艺术作品展柜」一键上传并自动装柜。",
        ),
    ),
    "workshop": ShowcaseSpec(
        key="workshop",
        title_zh="创意工坊展柜（5 格拼接）",
        title_en="Workshop Showcase (5-Piece)",
        canvas_width=766,  # 5 * 150 + 4 * 4 = 766 (Steam displays each at ~122px)
        gap=4,
        slices=(
            SliceSpec("workshop_1", 0, 150, 122),
            SliceSpec("workshop_2", 154, 150, 122),
            SliceSpec("workshop_3", 308, 150, 122),
            SliceSpec("workshop_4", 462, 150, 122),
            SliceSpec("workshop_5", 616, 150, 122),
        ),
        bg_offset_x_from_center=-464,  # 1920/2 - 464 = 496 (5*122 + 4*4 = 626px rendered width)
        bg_offset_y=380,               # 240 + 40 (header) + 78 (.myworkshop_showcase_header) + 20 (pad) + 2
        inner_offset_y=140,
        workshop_height_pad=100,
        console_js="$J('[name=consumer_app_id]').val(480);$J('[name=file_type]').val(0);$J('[name=visibility]').val(0);",
        console_js_alt="$J('#ConsumerAppID').val(480),$J('[name=file_type]').val(0),$J('[name=visibility]').val(0);",
        upload_notes_zh=(
            "【重要】Valve 已在 edititem/767/3/ 启用 wg_hmac 服务端签名，旧 F12 代码（consumer_app_id=480, file_type=0）已被服务端忽略，强传会误存为艺术作品。",
            "本模式已完整生成 5 张带防裁切补边的切片（workshop_1..5），当前仅建议本地导出；如需一键上传并自动装柜，请使用「艺术作品展柜 / 精选艺术展柜 / 指南展柜 4 格 / 黑胶唱片」。",
        ),
    ),
    "guide": ShowcaseSpec(
        key="guide",
        title_zh="指南展柜（4 格拼接）",
        title_en="My Guide Showcase (4-Piece)",
        canvas_width=612,  # 4 * 150 + 3 * 4 = 612
        gap=4,
        slices=(
            SliceSpec("guide_1", 0, 150, 150),
            SliceSpec("guide_2", 154, 150, 150),
            SliceSpec("guide_3", 308, 150, 150),
            SliceSpec("guide_4", 462, 150, 150),
        ),
        bg_offset_x_from_center=-465,
        bg_offset_y=376,               # 240 + 40 (header) + 74 (.myworkshop_showcase_header.guides) + 20 (pad) + 2
        inner_offset_y=136,
        workshop_height_pad=100,
        console_js="# 无需 F12：本工具通过官方指南页 https://steamcommunity.com/sharedfiles/editguide/?appid=753 自动创建真实 Steam 指南（file_type=9, ≤2MB）",
        console_js_alt="# 官方指南创建页: https://steamcommunity.com/sharedfiles/editguide/?appid=753",
        upload_notes_zh=(
            "已升级为 Steam 官方指南创建页（editguide/?appid=753，file_type=9，单张封面硬上限 ≤ 2 MB），彻底避免旧 F12 误传成艺术作品。",
            "工具会自动依次创建 4 篇指南（guide_1..4）、补充章节并公开发布，随后自动装配到个人主页「我的指南」展柜（type=16）。",
        ),
    ),
}


AVATAR_OFFSET_X_FROM_CENTER = -462  # 1920/2 - 462 = 498
AVATAR_OFFSET_Y = 36
AVATAR_SIZE = 164

BLANK_TITLE_CHAR = "\U000E0021"
BLANK_TITLE_JS = "v_trim=_=>{return _},$J('#title').val(' \\n'+Array.from(Array(126),_=>'\\t').join(''));"


def get_spec(
    mode: str,
    artwork_gap: int | None = None,
    workshop_width: int = 766,
    workshop_pad: int | None = None,
) -> ShowcaseSpec:
    """Return a ShowcaseSpec, optionally customized for gap or workshop width (766 or 774)."""
    mode = mode.lower().strip()
    if mode not in SHOWCASE_SPECS:
        raise ValueError(f"Unsupported showcase mode '{mode}'. Choose from: {', '.join(SHOWCASE_SPECS)}")

    base = SHOWCASE_SPECS[mode]

    if mode in ("artwork", "screenshot") and artwork_gap is not None and artwork_gap != base.gap:
        gap = max(0, int(artwork_gap))
        prefix = "artwork" if mode == "artwork" else "screenshot"
        return ShowcaseSpec(
            key=base.key,
            title_zh=base.title_zh,
            title_en=base.title_en,
            canvas_width=506 + gap + 100,
            gap=gap,
            slices=(
                SliceSpec(f"{prefix}_main", 0, 506, 506),
                SliceSpec(f"{prefix}_side", 506 + gap, 100, 100),
            ),
            bg_offset_x_from_center=base.bg_offset_x_from_center,
            bg_offset_y=base.bg_offset_y,
            inner_offset_y=base.inner_offset_y,
            workshop_height_pad=0,
            console_js=base.console_js,
            console_js_alt=base.console_js_alt,
            upload_notes_zh=base.upload_notes_zh,
        )

    if mode == "workshop":
        pad = base.workshop_height_pad if workshop_pad is None else max(0, int(workshop_pad))
        if workshop_width == 774:
            # 774px variant from SteamGifCropper: (0,149),(155,305),(311,461),(467,617),(623,773)
            slices = (
                SliceSpec("workshop_1", 0, 150, 122),
                SliceSpec("workshop_2", 155, 151, 122),
                SliceSpec("workshop_3", 311, 151, 122),
                SliceSpec("workshop_4", 467, 151, 122),
                SliceSpec("workshop_5", 623, 151, 122),
            )
            return ShowcaseSpec(
                key=base.key,
                title_zh=base.title_zh,
                title_en=base.title_en,
                canvas_width=774,
                gap=6,
                slices=slices,
                bg_offset_x_from_center=base.bg_offset_x_from_center,
                bg_offset_y=base.bg_offset_y,
                inner_offset_y=base.inner_offset_y,
                workshop_height_pad=pad,
                console_js=base.console_js,
                console_js_alt=base.console_js_alt,
                upload_notes_zh=base.upload_notes_zh,
            )
        if pad != base.workshop_height_pad:
            return ShowcaseSpec(
                key=base.key,
                title_zh=base.title_zh,
                title_en=base.title_en,
                canvas_width=base.canvas_width,
                gap=base.gap,
                slices=base.slices,
                bg_offset_x_from_center=base.bg_offset_x_from_center,
                bg_offset_y=base.bg_offset_y,
                inner_offset_y=base.inner_offset_y,
                workshop_height_pad=pad,
                console_js=base.console_js,
                console_js_alt=base.console_js_alt,
                upload_notes_zh=base.upload_notes_zh,
            )

    if mode == "guide" and workshop_pad is not None:
        pad = max(0, int(workshop_pad))
        if pad != base.workshop_height_pad:
            return ShowcaseSpec(
                key=base.key,
                title_zh=base.title_zh,
                title_en=base.title_en,
                canvas_width=base.canvas_width,
                gap=base.gap,
                slices=base.slices,
                bg_offset_x_from_center=base.bg_offset_x_from_center,
                bg_offset_y=base.bg_offset_y,
                inner_offset_y=base.inner_offset_y,
                workshop_height_pad=pad,
                console_js=base.console_js,
                console_js_alt=base.console_js_alt,
                upload_notes_zh=base.upload_notes_zh,
            )

    return base


def compute_bg_showcase_box(
    bg_w: int,
    bg_h: int,
    spec: ShowcaseSpec,
    bg_x: int | None = None,
    bg_y: int | None = None,
    bg_dx: int = 0,
    bg_dy: int = 0,
) -> Tuple[int, int, int, int]:
    """Compute (x, y, w, h) region on a Steam profile background corresponding to the showcase.

    For Workshop showcase (766px upload canvas scaled down to 626px on profile: 5*122 + 4*4),
    the background crop spans the exact 626px rendered width on the profile, then scales uniformly.
    """
    half_w = bg_w // 2
    x = ((half_w + spec.bg_offset_x_from_center) if bg_x is None else int(bg_x)) + int(bg_dx)
    y = (spec.bg_offset_y if bg_y is None else int(bg_y)) + int(bg_dy)
    display_w = 626 if spec.key == "workshop" else spec.canvas_width
    x = max(0, min(x, max(0, bg_w - display_w)))
    y = max(0, min(y, max(0, bg_h - 1)))
    avail_h = max(1, bg_h - y)
    return x, y, min(display_w, bg_w - x), avail_h


def resolve_calibrated_bg_coords(
    spec: ShowcaseSpec,
    profile_meta: Optional[Dict[str, Any]],
    equip_slot: Optional[int] = None,
    bg_x: Optional[int] = None,
    bg_y: Optional[int] = None,
    bg_dx: int = 0,
    bg_dy: int = 0,
    bg_height_px: Optional[int] = None,
) -> Dict[str, Any]:
    """Resolve live-calibrated `(bg_x, bg_y)` and alignment diagnostics from Steam profile telemetry.

    Automatically compensates for:
      - Taller `.profile_header_bg` (`> 224px` caused by multi-line bio / real name / custom profile header)
      - Non-`.myart` showcase headers (`screenshot` +45px, `workshop` +124px, `guide` +120px)
      - Specific target showcase slot (`equip_slot >= 1` or auto-reused same-type slot)
      - Valve's `.full_width_background` ("全屏") CSS scaling trap on laptops / 2K / 4K screens
    """
    meta = profile_meta or {}
    warnings: List[str] = []
    source = "default_spec"

    is_full_width = bool(meta.get("is_full_width_bg"))
    bg_kind = str(meta.get("bg_kind") or "")
    header_height = meta.get("header_height")
    header_h = (
        int(round(float(header_height)))
        if isinstance(header_height, (int, float)) and header_height > 0
        else STEAM_DEFAULT_HEADER_HEIGHT
    )
    header_delta = max(0, header_h - STEAM_DEFAULT_HEADER_HEIGHT)

    content_top_raw = meta.get("content_top_rel")
    content_top_rel = (
        int(round(float(content_top_raw)))
        if isinstance(content_top_raw, (int, float)) and content_top_raw >= 180
        else (STEAM_SLOT1_CONTAINER_TOP + header_delta)
    )

    slots = meta.get("slots") if isinstance(meta.get("slots"), list) else []
    target_slot_idx: Optional[int] = None
    eff_x: Optional[int] = bg_x
    eff_y: Optional[int] = bg_y

    if eff_y is None and meta:
        chosen_slot: Optional[Dict[str, Any]] = None
        if equip_slot is not None and equip_slot >= 1 and equip_slot <= len(slots):
            chosen_slot = slots[equip_slot - 1]
            target_slot_idx = int(equip_slot)
        elif equip_slot is None and slots:
            # Reuse an existing same-type showcase slot when it still sits inside the background area
            for idx, sl in enumerate(slots, 1):
                if isinstance(sl, dict) and sl.get("mode_guess") == spec.key:
                    sl_top = sl.get("top_rel_y")
                    if isinstance(sl_top, (int, float)) and (sl_top + spec.inner_offset_y) < (bg_height_px or 1080) - 120:
                        chosen_slot = sl
                        target_slot_idx = idx
                        break

        if isinstance(chosen_slot, dict):
            # If the existing slot is already the same showcase type and has a measured image top, use it directly
            img_y = chosen_slot.get("first_img_rel_y")
            img_x = chosen_slot.get("first_img_rel_x")
            slot_top = chosen_slot.get("top_rel_y")
            if chosen_slot.get("mode_guess") == spec.key and isinstance(img_y, (int, float)) and img_y >= 180:
                eff_y = int(round(float(img_y)))
                source = f"live_slot_{target_slot_idx}_img"
                if eff_x is None and isinstance(img_x, (int, float)) and img_x >= 0:
                    eff_x = int(round(float(img_x)))
            elif isinstance(slot_top, (int, float)) and slot_top >= 180:
                eff_y = int(round(float(slot_top))) + spec.inner_offset_y
                source = f"live_slot_{target_slot_idx}_box"
        else:
            # Slot #1 calibration using live measured content_top_rel (captures tall bio / Special Profile headers!)
            eff_y = content_top_rel + spec.inner_offset_y
            target_slot_idx = 1
            source = "live_header_calibrated" if (eff_y != spec.bg_offset_y) else "live_verified_default"

    final_y = (spec.bg_offset_y if eff_y is None else eff_y) + int(bg_dy)

    if is_full_width:
        if bg_kind == "static_image":
            warnings.append(
                "检测到 Steam 静态背景当前为「全屏(Full Screen)」模式：受 Steam 网页 CSS 影响，"
                "在 125%/150% 缩放笔记本或 2K/4K 屏下静态背景会被拉伸/缩小，导致展柜边框无法与背景对齐。"
                "请前往 Steam「编辑个人资料 → 个人资料背景」切换为「原始尺寸(Original Size)」即可全分辨率像素级对齐！"
            )
        else:
            warnings.append(
                "检测到 Steam 动态背景当前为「全屏(Full Screen)」模式：在 1080p 及以下屏幕可正常对齐，"
                "但在 2K/4K (宽 > 1920px) 显示器下背景视频会被拉伸导致错位；"
                "建议在 Steam「编辑个人资料 → 个人资料背景」切换为「原始尺寸(Original Size)」以兼容所有显示器。"
            )

    if bg_height_px and final_y >= bg_height_px - 120:
        warnings.append(
            f"目标槽位垂直起点 Y={final_y}px 已接近或超出背景高度({bg_height_px}px)，"
            "背景底部像素不足以覆盖完整展柜，建议将展柜放在第 1 槽位以获得完整无缝衔接。"
        )

    return {
        "bg_x": eff_x,
        "bg_y": eff_y,
        "bg_dx": int(bg_dx),
        "bg_dy": int(bg_dy),
        "effective_y": final_y,
        "header_height": header_h,
        "header_delta": header_delta,
        "content_top_rel": content_top_rel,
        "target_slot": target_slot_idx,
        "is_full_width_bg": is_full_width,
        "calibration_source": source,
        "warnings": warnings,
    }
