"""Steam profile showcase geometry & upload specifications (verified Oct 2026)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple


# Strict Steam community artwork / workshop file size limit is 5 MB (5 * 1024 * 1024 bytes).
# Default target leaves a small safety margin for multipart overhead.
STEAM_HARD_LIMIT_BYTES = 5 * 1024 * 1024
DEFAULT_TARGET_MB = 4.90

STEAM_UPLOAD_URL = "https://steamcommunity.com/sharedfiles/edititem/767/3/"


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
    bg_offset_y: int              # Top y offset from top of profile background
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
        bg_offset_y=256,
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
        bg_offset_y=256,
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
        bg_offset_y=256,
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
            "同样从艺术作品上传页进入，但控制台代码会通过 file_type=5 将其伪装为截图。",
            "主图和侧边图都需执行代码上传，之后在“屏幕截图展柜”中依次装备。",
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
        bg_offset_x_from_center=-465,
        bg_offset_y=256,
        workshop_height_pad=100,
        console_js="$J('[name=consumer_app_id]').val(480);$J('[name=file_type]').val(0);$J('[name=visibility]').val(0);",
        console_js_alt="$J('#ConsumerAppID').val(480),$J('[name=file_type]').val(0),$J('[name=visibility]').val(0);",
        upload_notes_zh=(
            "按顺序依次上传 workshop_1.gif 至 workshop_5.gif，每上传一张前都必须在 F12 控制台运行创意工坊代码。",
            "代码将 consumer_app_id 设为 480（Spacewar）、file_type=0、visibility=0，使图片上传为创意工坊物品。",
            "5 张全部上传后，在“编辑个人资料 → 展柜”中选择“我的创意工坊展柜”，按 1→5 顺序装备。",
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
        bg_offset_y=256,
        workshop_height_pad=100,
        console_js="$J('[name=consumer_app_id]').val(767);$J('[name=file_type]').val(9);$J('[name=visibility]').val(0);",
        console_js_alt="$J('#ConsumerAppID').val(767),$J('[name=file_type]').val(9),$J('[name=visibility]').val(0);",
        upload_notes_zh=(
            "按顺序依次上传 guide_1.gif 至 guide_4.gif，每上传一张前都必须在 F12 控制台运行指南展柜代码。",
            "代码将 consumer_app_id 设为 767、file_type=9、visibility=0，使图片以 Steam 指南封面形式提交。",
            "4 张全部上传后，在“编辑个人资料 → 展柜”中选择“我的指南展柜”，按 1→4 顺序装备。",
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
                workshop_height_pad=pad,
                console_js=base.console_js,
                console_js_alt=base.console_js_alt,
                upload_notes_zh=base.upload_notes_zh,
            )

    return base


def compute_bg_showcase_box(bg_w: int, bg_h: int, spec: ShowcaseSpec, bg_x: int | None = None, bg_y: int | None = None) -> Tuple[int, int, int, int]:
    """Compute (x, y, w, h) region on a Steam profile background corresponding to the showcase.

    For Workshop showcase (766px upload canvas scaled down to ~626px on profile), the
    background crop spans the 630px showcase width on the profile, then scales to 766px.
    """
    half_w = bg_w // 2
    x = (half_w + spec.bg_offset_x_from_center) if bg_x is None else bg_x
    y = spec.bg_offset_y if bg_y is None else bg_y
    display_w = 630 if spec.key == "workshop" else spec.canvas_width
    x = max(0, min(x, max(0, bg_w - display_w)))
    y = max(0, min(y, max(0, bg_h - 1)))
    avail_h = max(1, bg_h - y)
    return x, y, min(display_w, bg_w - x), avail_h
