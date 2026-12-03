from __future__ import annotations

import io
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from weather_wardrobe.models import DayWeatherSummary, OutfitAdvice, SlotSummary

CARD_WIDTH = 960
PADDING = 52
CONTENT_WIDTH = CARD_WIDTH - PADDING * 2

WEEKDAY_SHORT_UPPER = ["ПН", "ВТ", "СР", "ЧТ", "ПТ", "СБ", "ВС"]
MONTHS_RU = [
    "",
    "ЯНВ",
    "ФЕВ",
    "МАР",
    "АПР",
    "МАЯ",
    "ИЮН",
    "ИЮЛ",
    "АВГ",
    "СЕН",
    "ОКТ",
    "НОЯ",
    "ДЕК",
]

# Keep Cyrillic, Latin, digits, spaces, and standard punctuation; strip emoji glyphs.
_ALLOWED_TEXT_RE = re.compile(
    r"[^0-9A-Za-zА-Яа-яЁёІіЇїЄєҐґ\s.,:;!?+\-–—°/%()«»\"'·…]"
)
_MULTI_SPACE_RE = re.compile(r"\s+")

_BOLD_FONT_PATHS = (
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)
_REGULAR_FONT_PATHS = (
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)


@dataclass(frozen=True)
class _WeatherTheme:
    top_rgb: tuple[int, int, int]
    bottom_rgb: tuple[int, int, int]
    glow_rgb: tuple[int, int, int]
    icon_kind: str


@lru_cache(maxsize=32)
def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = _BOLD_FONT_PATHS if bold else _REGULAR_FONT_PATHS
    for raw_path in candidates:
        if Path(raw_path).is_file():
            try:
                return ImageFont.truetype(raw_path, size=size)
            except OSError:
                continue
    return ImageFont.load_default(size=size)


def _clean_text(text: str) -> str:
    stripped = _ALLOWED_TEXT_RE.sub(" ", text)
    return _MULTI_SPACE_RE.sub(" ", stripped).strip()


def _fmt_temp(value: float) -> str:
    rounded = int(round(value))
    if rounded > 0:
        return f"+{rounded}°"
    return f"{rounded}°"


def _short_place(name: str) -> str:
    first = name.split(",")[0].strip()
    return first or name


def _pick_theme(summary: DayWeatherSummary) -> _WeatherTheme:
    code = summary.day.weather_code
    alerts = summary.alerts
    if code in (95, 96, 99):
        return _WeatherTheme(
            top_rgb=(25, 27, 51),
            bottom_rgb=(47, 43, 79),
            glow_rgb=(139, 92, 246),
            icon_kind="thunder",
        )
    if code in (71, 73, 75, 77, 85, 86) or alerts.snow_or_ice_risk:
        return _WeatherTheme(
            top_rgb=(23, 42, 69),
            bottom_rgb=(43, 76, 111),
            glow_rgb=(125, 211, 252),
            icon_kind="snow",
        )
    if code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82) or alerts.umbrella_required:
        return _WeatherTheme(
            top_rgb=(20, 37, 56),
            bottom_rgb=(36, 65, 94),
            glow_rgb=(56, 189, 248),
            icon_kind="rain",
        )
    if code in (45, 48):
        return _WeatherTheme(
            top_rgb=(37, 49, 59),
            bottom_rgb=(62, 78, 91),
            glow_rgb=(148, 163, 184),
            icon_kind="fog",
        )
    if code == 0:
        return _WeatherTheme(
            top_rgb=(27, 54, 93),
            bottom_rgb=(45, 84, 126),
            glow_rgb=(251, 191, 36),
            icon_kind="sun",
        )
    if code in (1, 2):
        return _WeatherTheme(
            top_rgb=(28, 52, 84),
            bottom_rgb=(48, 80, 116),
            glow_rgb=(251, 191, 36),
            icon_kind="partly_cloudy",
        )
    return _WeatherTheme(
        top_rgb=(32, 44, 57),
        bottom_rgb=(54, 71, 88),
        glow_rgb=(148, 163, 184),
        icon_kind="cloudy",
    )


def _draw_background(width: int, height: int, theme: _WeatherTheme) -> Image.Image:
    strip = Image.new("RGBA", (1, height))
    px = strip.load()
    assert px is not None
    r1, g1, b1 = theme.top_rgb
    r2, g2, b2 = theme.bottom_rgb
    denom = max(1, height - 1)
    for y in range(height):
        t = y / denom
        px[0, y] = (
            int(r1 + (r2 - r1) * t),
            int(g1 + (g2 - g1) * t),
            int(b1 + (b2 - b1) * t),
            255,
        )
    bg = strip.resize((width, height), Image.Resampling.BILINEAR)

    # Subtle ambient radial glow in the upper right behind the weather icon.
    glow = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    cx, cy = width - 165, 190
    gr, gg, gb = theme.glow_rgb
    for radius, alpha in ((250, 14), (190, 20), (130, 26), (75, 32)):
        gdraw.ellipse(
            (cx - radius, cy - radius, cx + radius, cy + radius),
            fill=(gr, gg, gb, alpha),
        )
    return Image.alpha_composite(bg, glow)


def _draw_cloud(
    draw: ImageDraw.ImageDraw,
    ox: int,
    oy: int,
    scale: float,
    fill: tuple[int, int, int, int],
) -> None:
    def s(v: float) -> int:
        return int(round(v * scale))

    draw.ellipse((ox + s(18), oy + s(46), ox + s(96), oy + s(124)), fill=fill)
    draw.ellipse((ox + s(58), oy + s(16), ox + s(164), oy + s(122)), fill=fill)
    draw.ellipse((ox + s(130), oy + s(42), ox + s(212), oy + s(124)), fill=fill)
    draw.rounded_rectangle(
        (ox + s(42), oy + s(78), ox + s(186), oy + s(124)),
        radius=max(4, s(22)),
        fill=fill,
    )


def _draw_sun(draw: ImageDraw.ImageDraw, cx: int, cy: int, radius: int, ray_len: int) -> None:
    sun_color = (251, 191, 36, 255)
    glow_color = (251, 191, 36, 65)
    draw.ellipse(
        (cx - radius - 14, cy - radius - 14, cx + radius + 14, cy + radius + 14),
        fill=glow_color,
    )
    draw.ellipse((cx - radius, cy - radius, cx + radius, cy + radius), fill=sun_color)
    for deg in range(0, 360, 45):
        rad = math.radians(deg)
        x1 = cx + int(math.cos(rad) * (radius + 14))
        y1 = cy + int(math.sin(rad) * (radius + 14))
        x2 = cx + int(math.cos(rad) * (radius + 14 + ray_len))
        y2 = cy + int(math.sin(rad) * (radius + 14 + ray_len))
        draw.line((x1, y1, x2, y2), fill=sun_color, width=10)


def _render_weather_icon(kind: str, target_size: int = 156) -> Image.Image:
    ss = target_size * 2  # 2x supersampling for crisp edges
    canvas = Image.new("RGBA", (ss, ss), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)

    if kind == "sun":
        _draw_sun(draw, ss // 2, ss // 2, radius=68, ray_len=28)
    elif kind == "partly_cloudy":
        _draw_sun(draw, int(ss * 0.66), int(ss * 0.34), radius=46, ray_len=18)
        _draw_cloud(draw, int(ss * 0.08), int(ss * 0.30), scale=1.08, fill=(241, 245, 249, 250))
    elif kind == "cloudy":
        _draw_cloud(draw, int(ss * 0.22), int(ss * 0.16), scale=0.88, fill=(148, 163, 184, 190))
        _draw_cloud(draw, int(ss * 0.06), int(ss * 0.32), scale=1.12, fill=(226, 232, 240, 245))
    elif kind == "rain":
        _draw_cloud(draw, int(ss * 0.08), int(ss * 0.12), scale=1.10, fill=(226, 232, 240, 245))
        drop_color = (56, 189, 248, 255)
        for rx, ry in ((94, 190), (150, 196), (206, 190), (122, 240), (178, 240)):
            draw.line((rx, ry, rx - 14, ry + 34), fill=drop_color, width=12)
    elif kind == "snow":
        _draw_cloud(draw, int(ss * 0.08), int(ss * 0.12), scale=1.10, fill=(226, 232, 240, 245))
        flake_color = (224, 242, 254, 255)
        for fx, fy in ((92, 202), (152, 214), (210, 200), (120, 252), (184, 254)):
            draw.ellipse((fx - 10, fy - 10, fx + 10, fy + 10), fill=flake_color)
    elif kind == "thunder":
        _draw_cloud(draw, int(ss * 0.08), int(ss * 0.10), scale=1.10, fill=(203, 213, 225, 245))
        bolt = [(164, 166), (126, 224), (156, 224), (138, 282), (196, 208), (164, 208)]
        draw.polygon(bolt, fill=(250, 204, 21, 255))
    else:  # fog
        _draw_cloud(draw, int(ss * 0.10), int(ss * 0.10), scale=1.05, fill=(203, 213, 225, 225))
        for fy in (194, 226, 258):
            draw.rounded_rectangle(
                (56, fy, ss - 56, fy + 12),
                radius=6,
                fill=(203, 213, 225, 200),
            )

    return canvas.resize((target_size, target_size), Image.Resampling.LANCZOS)


def _wrap_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    max_width: int,
) -> list[str]:
    cleaned = _clean_text(text)
    if not cleaned:
        return []
    words = cleaned.split(" ")
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = word if not current else f"{current} {word}"
        bbox = draw.textbbox((0, 0), candidate, font=font)
        if bbox[2] - bbox[0] <= max_width:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines


def _build_alert_pills(
    summary: DayWeatherSummary,
) -> list[tuple[str, tuple[int, int, int], tuple[int, int, int]]]:
    """Return list of (label, bg_rgb, text_rgb) for active weather warnings."""
    alerts = summary.alerts
    pills: list[tuple[str, tuple[int, int, int], tuple[int, int, int]]] = []
    if alerts.umbrella_required:
        rain_info = f" · {_clean_text(alerts.rain_window)}" if alerts.rain_window else ""
        pills.append((f"ВОЗЬМИ ЗОНТ{rain_info}", (14, 165, 233), (255, 255, 255)))
    if alerts.snow_or_ice_risk:
        pills.append(("СНЕГ / ГОЛОЛЁД", (125, 211, 252), (15, 23, 42)))
    if alerts.big_temp_swing:
        pills.append(
            (f"ПЕРЕПАД {alerts.temp_swing_delta:g}° · СЛОЯМИ", (251, 146, 60), (15, 23, 42))
        )
    if alerts.strong_wind:
        pills.append((f"ВЕТЕР ДО {summary.max_wind_ms:.0f} м/с", (245, 158, 11), (15, 23, 42)))
    if alerts.high_uv:
        pills.append((f"ВЫСОКИЙ УФ ({summary.max_uv:.0f})", (234, 179, 8), (15, 23, 42)))
    return pills


def render_forecast_card(
    summary: DayWeatherSummary,
    advice: OutfitAdvice,
    is_tomorrow: bool = False,
) -> bytes:
    """Render a crisp, high-contrast morning weather & outfit PNG card."""
    theme = _pick_theme(summary)

    font_header = _load_font(28, bold=True)
    font_hero_temp = _load_font(104, bold=True)
    font_hero_sub = _load_font(27, bold=False)
    font_slot_label = _load_font(21, bold=True)
    font_slot_temp = _load_font(40, bold=True)
    font_slot_prob = _load_font(21, bold=True)
    font_pill = _load_font(23, bold=True)
    font_section = _load_font(22, bold=True)
    font_headline = _load_font(23, bold=False)
    font_outfit_label = _load_font(24, bold=True)
    font_outfit_val = _load_font(31, bold=True)
    font_tip = _load_font(25, bold=False)

    # Scratch draw context for exact text measurements before allocating final canvas.
    measure_img = Image.new("RGBA", (CARD_WIDTH, 100))
    mdraw = ImageDraw.Draw(measure_img)

    short_city = _clean_text(_short_place(summary.city_name)).upper()
    weekday = WEEKDAY_SHORT_UPPER[summary.target_date.weekday()]
    month = MONTHS_RU[summary.target_date.month]
    date_part = f"{weekday}, {summary.target_date.day} {month}"
    prefix = "ЗАВТРА · " if is_tomorrow else ""
    header_text = f"{prefix}{short_city} · {date_part}"

    t_min_str = _fmt_temp(summary.temp_min)
    t_max_str = _fmt_temp(summary.temp_max)
    hero_temp_text = t_min_str if t_min_str == t_max_str else f"{t_min_str} / {t_max_str}"

    f_min_str = _fmt_temp(summary.feels_min)
    f_max_str = _fmt_temp(summary.feels_max)
    feels_part = f_min_str if f_min_str == f_max_str else f"{f_min_str} … {f_max_str}"
    cond_clean = _clean_text(summary.day.condition_text)
    hero_sub_text = f"Ощущается {feels_part} · {cond_clean}"
    hero_sub_lines = _wrap_text(mdraw, hero_sub_text, font_hero_sub, CONTENT_WIDTH - 180)

    # Alert pills layout calculation
    pills = _build_alert_pills(summary)
    pill_rows: list[list[tuple[str, tuple[int, int, int], tuple[int, int, int], int]]] = []
    if pills:
        cur_row: list[tuple[str, tuple[int, int, int], tuple[int, int, int], int]] = []
        cur_w = 0
        for label, bg_rgb, fg_rgb in pills:
            bbox = mdraw.textbbox((0, 0), label, font=font_pill)
            pw = (bbox[2] - bbox[0]) + 40
            if cur_row and cur_w + 14 + pw > CONTENT_WIDTH:
                pill_rows.append(cur_row)
                cur_row = [(label, bg_rgb, fg_rgb, pw)]
                cur_w = pw
            else:
                cur_row.append((label, bg_rgb, fg_rgb, pw))
                cur_w += (14 if cur_w else 0) + pw
        if cur_row:
            pill_rows.append(cur_row)

    # Outfit rows
    if advice.outerwear.lower().startswith(("не нуж", "днём не треб")):
        top_val = _clean_text(advice.top)
    else:
        top_val = f"{_clean_text(advice.outerwear)} + {_clean_text(advice.top)}"

    outfit_items: list[tuple[str, str, tuple[int, int, int]]] = [
        ("ВЕРХ", top_val or _clean_text(advice.top), (96, 165, 250)),
        ("НИЗ", _clean_text(advice.bottom), (129, 140, 248)),
        ("ОБУВЬ", _clean_text(advice.footwear), (52, 211, 153)),
    ]
    cleaned_acc = [_clean_text(item) for item in advice.accessories if _clean_text(item)]
    if cleaned_acc:
        outfit_items.append(("С СОБОЙ", ", ".join(cleaned_acc), (251, 191, 36)))

    label_col_w = 136
    outfit_val_max_w = CONTENT_WIDTH - 64 - label_col_w
    wrapped_outfit: list[tuple[str, list[str], tuple[int, int, int]]] = []
    outfit_rows_h = 0
    for lbl, val, dot_rgb in outfit_items:
        lines = _wrap_text(mdraw, val, font_outfit_val, outfit_val_max_w) or [val]
        wrapped_outfit.append((lbl, lines, dot_rgb))
        outfit_rows_h += len(lines) * 40 + 20

    tip_lines = _wrap_text(mdraw, advice.pro_tip, font_tip, CONTENT_WIDTH - 48)[:2]

    # Compute exact vertical coordinates
    y = PADDING
    header_y = y
    y += 48

    hero_y = y
    hero_block_h = max(164, 118 + len(hero_sub_lines) * 34)
    y += hero_block_h + 24

    slots_y = y
    slots_h = 132
    y += slots_h + 24

    pills_y = y
    if pill_rows:
        y += len(pill_rows) * 58 + 14

    outfit_y = y
    outfit_header_h = 62
    outfit_h = 30 + outfit_header_h + outfit_rows_h + 12
    y += outfit_h + 24

    tip_y = y
    tip_h = (len(tip_lines) * 34 + 28) if tip_lines else 0
    if tip_lines:
        y += tip_h + PADDING
    else:
        y += PADDING - 16

    card_height = y
    img = _draw_background(CARD_WIDTH, card_height, theme)

    # Composite translucent glass panels on a separate RGBA layer so alpha blends cleanly.
    glass = Image.new("RGBA", (CARD_WIDTH, card_height), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glass)

    # Morning / Day / Evening glass panel
    gdraw.rounded_rectangle(
        (PADDING, slots_y, CARD_WIDTH - PADDING, slots_y + slots_h),
        radius=24,
        fill=(15, 23, 42, 110),
        outline=(255, 255, 255, 38),
        width=1,
    )
    # Outfit glass panel
    gdraw.rounded_rectangle(
        (PADDING, outfit_y, CARD_WIDTH - PADDING, outfit_y + outfit_h),
        radius=28,
        fill=(255, 255, 255, 24),
        outline=(255, 255, 255, 52),
        width=1,
    )
    # Tip glass bar
    if tip_lines:
        gdraw.rounded_rectangle(
            (PADDING, tip_y, CARD_WIDTH - PADDING, tip_y + tip_h),
            radius=18,
            fill=(15, 23, 42, 95),
        )
    img = Image.alpha_composite(img, glass)
    draw = ImageDraw.Draw(img)

    # 1. Header
    draw.text((PADDING, header_y), header_text, font=font_header, fill=(226, 232, 240, 235))

    # 2. Hero temperature + icon
    draw.text((PADDING, hero_y), hero_temp_text, font=font_hero_temp, fill=(255, 255, 255, 255))
    sub_y = hero_y + 116
    for line in hero_sub_lines:
        draw.text((PADDING, sub_y), line, font=font_hero_sub, fill=(203, 213, 225, 240))
        sub_y += 34

    icon = _render_weather_icon(theme.icon_kind, target_size=156)
    img.alpha_composite(icon, (CARD_WIDTH - PADDING - 156, hero_y + 2))

    # 3. Morning / Day / Evening strip contents
    slots: tuple[SlotSummary, ...] = (summary.morning, summary.day, summary.evening)
    col_w = CONTENT_WIDTH // 3
    for idx, slot in enumerate(slots):
        cx = PADDING + col_w * idx + col_w // 2
        if idx > 0:
            div_x = PADDING + col_w * idx
            draw.line(
                (div_x, slots_y + 22, div_x, slots_y + slots_h - 22),
                fill=(255, 255, 255, 28),
                width=1,
            )

        lbl = _clean_text(slot.label).upper()
        lbl_box = draw.textbbox((0, 0), lbl, font=font_slot_label)
        draw.text(
            (cx - (lbl_box[2] - lbl_box[0]) // 2, slots_y + 18),
            lbl,
            font=font_slot_label,
            fill=(148, 163, 184, 245),
        )

        t_str = _fmt_temp(slot.temp)
        t_box = draw.textbbox((0, 0), t_str, font=font_slot_temp)
        temp_y = slots_y + (46 if slot.precip_prob >= 40 else 56)
        draw.text(
            (cx - (t_box[2] - t_box[0]) // 2, temp_y),
            t_str,
            font=font_slot_temp,
            fill=(255, 255, 255, 255),
        )

        if slot.precip_prob >= 40:
            prob_str = f"дождь {slot.precip_prob}%"
            p_box = draw.textbbox((0, 0), prob_str, font=font_slot_prob)
            draw.text(
                (cx - (p_box[2] - p_box[0]) // 2, slots_y + 94),
                prob_str,
                font=font_slot_prob,
                fill=(56, 189, 248, 255),
            )

    # 4. Alert pills
    cur_py = pills_y
    for row in pill_rows:
        cur_px = PADDING
        for label, bg_rgb, fg_rgb, pw in row:
            draw.rounded_rectangle(
                (cur_px, cur_py, cur_px + pw, cur_py + 46),
                radius=23,
                fill=(*bg_rgb, 245),
            )
            tbox = draw.textbbox((0, 0), label, font=font_pill)
            th = tbox[3] - tbox[1]
            draw.text(
                (cur_px + 20, cur_py + (46 - th) // 2 - tbox[1]),
                label,
                font=font_pill,
                fill=(*fg_rgb, 255),
            )
            cur_px += pw + 14
        cur_py += 58

    # 5. Outfit panel contents
    draw.text(
        (PADDING + 32, outfit_y + 26),
        "ЧТО НАДЕТЬ",
        font=font_section,
        fill=(147, 197, 253, 255),
    )
    headline_clean = _clean_text(advice.headline)
    if headline_clean:
        hbox = draw.textbbox((0, 0), headline_clean, font=font_headline)
        hw = hbox[2] - hbox[0]
        draw.text(
            (CARD_WIDTH - PADDING - 32 - hw, outfit_y + 25),
            headline_clean,
            font=font_headline,
            fill=(226, 232, 240, 220),
        )

    draw.line(
        (PADDING + 32, outfit_y + 66, CARD_WIDTH - PADDING - 32, outfit_y + 66),
        fill=(255, 255, 255, 30),
        width=1,
    )

    cur_oy = outfit_y + 88
    for lbl, lines, dot_rgb in wrapped_outfit:
        draw.ellipse(
            (PADDING + 32, cur_oy + 12, PADDING + 44, cur_oy + 24),
            fill=(*dot_rgb, 255),
        )
        draw.text(
            (PADDING + 58, cur_oy + 4),
            lbl,
            font=font_outfit_label,
            fill=(186, 200, 220, 235),
        )
        val_x = PADDING + 32 + label_col_w + 18
        for line in lines:
            draw.text(
                (val_x, cur_oy - 2),
                line,
                font=font_outfit_val,
                fill=(255, 255, 255, 255),
            )
            cur_oy += 40
        cur_oy += 20

    # 6. Bottom tip
    if tip_lines:
        draw.rounded_rectangle(
            (PADDING, tip_y + 10, PADDING + 6, tip_y + tip_h - 10),
            radius=3,
            fill=(251, 191, 36, 235),
        )
        cur_ty = tip_y + 13
        for line in tip_lines:
            draw.text(
                (PADDING + 26, cur_ty),
                line,
                font=font_tip,
                fill=(226, 232, 240, 245),
            )
            cur_ty += 34

    out = io.BytesIO()
    img.convert("RGB").save(out, format="PNG", optimize=True)
    return out.getvalue()
