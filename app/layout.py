"""Brand layout: where the logo and the product code sit on the sendable picture and how they look.

One layout for the whole shop, stored as JSON in the `setting` table (key `layout`) and edited by dragging on
/cau-hinh-anh. Positions are the *centre* of a block as a fraction of the picture (x across, y down), so the same
layout fits portrait, square and landscape photos. Sizes are relative too: logo width in % of the picture width,
code text height in % of the picture width.

A photo may override three things (see images.restyle): the logo mode (none / color / white), the logo slot (one of
six places) and the code corner (one of four). Anything else follows this layout.
"""
import json
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from app import settings

CODE_STYLES = ("text", "pill", "tag")
LOGO_DRAW_MODES = ("color", "white")
SCALE = 3                                                  # the code block is drawn 3x bigger, then shrunk: smooth edges
FONT_DIRS = [Path(__file__).parent.parent / "assets" / "fonts", Path("C:/Windows/Fonts"),
             Path("/usr/share/fonts/truetype/dejavu"), Path("/Library/Fonts"), Path("/System/Library/Fonts/Supplemental")]
FONT_FILES = ["cambriab.ttf", "georgiab.ttf", "timesbd.ttf", "BeVietnamPro-Bold.ttf", "DejaVuSerif-Bold.ttf",
              "DejaVuSans-Bold.ttf", "arialbd.ttf", "Arial Bold.ttf"]

# "Kiểu 5": logo bottom right, a gold rule, the code under it. Colours come from the Lan Hà Thành logo (moss green, gold).
DEFAULT = {
    "logo": {"on": True, "mode": "white", "x": 0.815, "y": 0.865, "w": 30, "opacity": 100},
    "code": {"on": True, "style": "text", "x": 0.815, "y": 0.945, "size": 5.0,
             "color": "#ffffff", "fill": "#264c3c", "accent": "#ceb070", "rule": True},
}
LIMITS = {"w": (5, 60), "opacity": (10, 100), "size": (2, 12)}
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def _num(value, lo, hi, label, errors):
    try:
        v = float(value)
    except (TypeError, ValueError):
        errors.append(f"{label} phải là số")
        return lo
    if not lo <= v <= hi:
        errors.append(f"{label} từ {lo} đến {hi}")
    return min(hi, max(lo, v))


def clean(raw):
    """Check a layout dict (from the editor). Returns (layout, errors); with errors the layout must not be stored.
    Missing keys fall back to the default, so an older or partial layout still works."""
    raw = raw if isinstance(raw, dict) else {}
    errors = []
    out = {}
    for block in ("logo", "code"):
        src = raw.get(block) if isinstance(raw.get(block), dict) else {}
        d = {**DEFAULT[block], **{k: v for k, v in src.items() if k in DEFAULT[block]}}
        d["on"] = bool(d["on"])
        label = "logo" if block == "logo" else "mã"
        d["x"] = round(_num(d["x"], 0, 1, f"Vị trí ngang của {label}", errors), 4)
        d["y"] = round(_num(d["y"], 0, 1, f"Vị trí dọc của {label}", errors), 4)
        out[block] = d
    lg, cd = out["logo"], out["code"]
    if lg["mode"] not in LOGO_DRAW_MODES:
        errors.append("Kiểu logo phải là màu gốc hoặc trắng")
    lg["w"] = round(_num(lg["w"], *LIMITS["w"], "Cỡ logo", errors), 1)
    lg["opacity"] = int(_num(lg["opacity"], *LIMITS["opacity"], "Độ đậm logo", errors))
    if cd["style"] not in CODE_STYLES:
        errors.append("Kiểu mã không hợp lệ")
    cd["size"] = round(_num(cd["size"], *LIMITS["size"], "Cỡ chữ mã", errors), 2)
    cd["rule"] = bool(cd["rule"])
    for k, label in (("color", "Màu chữ"), ("fill", "Màu nền"), ("accent", "Màu viền")):
        if not isinstance(cd[k], str) or not _HEX.match(cd[k]):
            errors.append(f"{label} phải dạng #rrggbb")
    return out, errors


def load(conn):
    """The stored layout; the default when nothing is stored or the stored text is damaged."""
    try:
        stored = json.loads(settings.get(conn, "layout") or "null")
    except ValueError:
        stored = None
    layout, errors = clean(stored)
    return layout if stored is not None and not errors else clean(None)[0]


def save(conn, raw):
    """Validate and store. Returns the error list (empty = saved)."""
    layout, errors = clean(raw)
    if not errors:
        settings.put(conn, "layout", json.dumps(layout, separators=(",", ":")))
    return errors


def nearest_slot(x, y):
    """The 6-slot name (top_left ... bottom_right) closest to a block centre."""
    col = "left" if x < 1 / 3 else "center" if x < 2 / 3 else "right"
    return f"{'top' if y < 0.5 else 'bottom'}_{col}"


def nearest_corner(x, y):
    return f"{'top' if y < 0.5 else 'bottom'}_{'left' if x < 0.5 else 'right'}"


def defaults(conn):
    """What a photo follows when it has no choice of its own: logo mode, logo slot, code corner."""
    lay = load(conn)
    lg, cd = lay["logo"], lay["code"]
    return {"mode": lg["mode"] if lg["on"] else "none", "position": nearest_slot(lg["x"], lg["y"]),
            "corner": nearest_corner(cd["x"], cd["y"])}


# --- drawing -----------------------------------------------------------------

def _font(size):
    for d in FONT_DIRS:
        for name in FONT_FILES:
            if (d / name).exists():
                return ImageFont.truetype(str(d / name), size)
    return ImageFont.load_default(size)             # Pillow >= 10.1: scalable fallback


def _rgb(hex_color):
    return tuple(int(hex_color[i:i + 2], 16) for i in (1, 3, 5))


def _place(cx, cy, w, h, W, H):
    """Top-left of a w x h block centred at fractions (cx, cy), kept inside the picture."""
    return (max(0, min(W - w, round(cx * W - w / 2))), max(0, min(H - h, round(cy * H - h / 2))))


def _slot_xy(slot, w, h, W, H, margin):
    v, hh = slot.split("_")
    x = margin if hh == "left" else W - w - margin if hh == "right" else (W - w) // 2
    return x, (margin if v == "top" else H - h - margin)


def draw_logo(img, logo, cfg, mode, slot, margin, clear=None):
    """Paste the logo (RGBA image). Returns (new image, box). Never taller than 30% of the picture.
    clear: the box the code will take. If the logo would cover it, the logo moves away from it on the side it was
    asked to be (logo above the code stays above), so a flat photo never turns "logo over code" upside down."""
    W, H = img.size
    w = max(24, round(W * cfg["w"] / 100))
    h = round(logo.height * w / logo.width)
    if h > H * 0.3:
        w, h = round(w * H * 0.3 / h), round(H * 0.3)
    lg = logo.resize((max(w, 1), max(h, 1)), Image.LANCZOS)
    w, h = lg.size
    alpha = lg.getchannel("A").point(lambda v: v * cfg["opacity"] // 100)
    x, y = _slot_xy(slot, w, h, W, H, margin) if slot else _place(cfg["x"], cfg["y"], w, h, W, H)
    if clear:
        gap = round(min(W, H) * 0.015)
        ccy = (clear[1] + clear[3]) / 2
        if (x < clear[2] + gap and x + w > clear[0] - gap and y < clear[3] + gap and y + h > clear[1] - gap
                and abs(y + h / 2 - ccy) > H * 0.02):                      # (the same height: draw_code decides)
            y = clear[1] - gap - h if y + h / 2 < ccy else clear[3] + gap
            y = max(0, min(H - h, y))
    out = img.copy()
    if mode == "white":
        shadow = alpha.filter(ImageFilter.GaussianBlur(max(1, w // 90))).point(lambda a: a * 6 // 10)
        out.paste(Image.new("RGB", (w, h), (0, 0, 0)), (x, y), shadow)
        out.paste(Image.new("RGB", (w, h), (255, 255, 255)), (x, y), alpha)
    else:
        out.paste(lg.convert("RGB"), (x, y), alpha)
    return out, (x, y, x + w, y + h)


def _code_tile(code, cfg, size, max_w):
    """The code block as an RGBA tile (drawn at SCALE x, shrunk to size). Shrinks the text if it is wider than max_w."""
    while True:
        font = _font(size * SCALE)
        sp = round(size * 0.08 * SCALE)
        draw = ImageDraw.Draw(Image.new("L", (1, 1)))
        text_w = sum(draw.textlength(c, font=font) for c in code) + sp * (len(code) - 1)
        cap = -font.getbbox("H", anchor="ls")[1]
        style, s = cfg["style"], size * SCALE
        padx, pady = {"text": (0, 0), "pill": (s * 0.9, s * 0.45), "tag": (s * 0.8, s * 0.4)}[style]
        rule_h, gap = (max(2, round(s * 0.07)), round(s * 0.34)) if style == "text" and cfg["rule"] else (0, 0)
        w = round(text_w + 2 * padx)
        if w <= max_w * SCALE or size <= 10:
            break
        size = max(10, int(size * 0.92))
    h = round(cap + 2 * pady + (rule_h + gap if rule_h else 0))
    tile = Image.new("RGBA", (w + 2 * SCALE * 6, h + 2 * SCALE * 6), (0, 0, 0, 0))      # room for the shadow
    ox = oy = SCALE * 6
    d = ImageDraw.Draw(tile)
    accent, fill, color = _rgb(cfg["accent"]) + (255,), _rgb(cfg["fill"]) + (235,), _rgb(cfg["color"]) + (255,)
    if style == "pill":
        d.rounded_rectangle((ox, oy, ox + w - 1, oy + h - 1), h // 2, fill=fill, outline=accent, width=max(2, round(s * 0.07)))
    elif style == "tag":
        d.rounded_rectangle((ox, oy, ox + w - 1, oy + h - 1), round(s * 0.18), fill=fill)
        inset = round(s * 0.16)
        d.rounded_rectangle((ox + inset, oy + inset, ox + w - 1 - inset, oy + h - 1 - inset), round(s * 0.1), outline=accent,
                            width=max(2, round(s * 0.05)))
    elif rule_h:
        d.rectangle((ox, oy, ox + w - 1, oy + rule_h - 1), fill=accent)
    base_y = oy + h - pady                                                  # text baseline
    if style == "text":                                                      # soft shadow so it reads on any photo
        shadow = Image.new("L", tile.size, 0)
        x = ox + padx
        sd = ImageDraw.Draw(shadow)
        for c in code:
            sd.text((x, base_y + s * 0.05), c, font=font, fill=255, anchor="ls")
            x += draw.textlength(c, font=font) + sp
        shadow = shadow.filter(ImageFilter.GaussianBlur(s * 0.06)).point(lambda v: v * 7 // 10)
        tile.paste((0, 0, 0, 255), (0, 0), shadow)
        d = ImageDraw.Draw(tile)
    x = ox + padx
    for c in code:
        d.text((x, base_y), c, font=font, fill=color, anchor="ls")
        x += draw.textlength(c, font=font) + sp
    # returned with the offset and size of the block itself inside the tile (the rest is shadow room)
    small = tile.resize((max(1, round(tile.width / SCALE)), max(1, round(tile.height / SCALE))), Image.LANCZOS)
    return small, (ox // SCALE, oy // SCALE, round(w / SCALE), round(h / SCALE))


def _code_geometry(img, code, cfg, corner, margin):
    """The code tile and where its block goes: (tile, (ox, oy, w, h), x, y)."""
    W, H = img.size
    tile, (ox, oy, w, h) = _code_tile(code, cfg, max(10, round(W * cfg["size"] / 100)), W - 2 * margin)
    if corner:
        x, y = _slot_xy(corner, w, h, W, H, margin)
    else:
        x, y = _place(cfg["x"], cfg["y"], w, h, W, H)
    return tile, (ox, oy, w, h), x, y


def draw_code(img, code, cfg, corner, margin, avoid=None, geometry=None):
    """Draw the code block. corner overrides the layout position; `avoid` (a logo box) is never covered:
    the block moves just above it (lower half of the picture) or just below it (upper half)."""
    W, H = img.size
    tile, (ox, oy, w, h), x, y = geometry or _code_geometry(img, code, cfg, corner, margin)
    if avoid:
        gap = round(min(W, H) * 0.015)
        if x < avoid[2] + gap and x + w > avoid[0] - gap and y < avoid[3] + gap and y + h > avoid[1] - gap:
            y = avoid[1] - gap - h if y + h / 2 >= H / 2 else avoid[3] + gap
            y = max(0, min(H - h, y))
    out = img.convert("RGBA")
    out.alpha_composite(tile, (max(0, x - ox), max(0, y - oy)), (max(0, ox - x), max(0, oy - y)))   # the shadow room may cross the edge
    return out.convert("RGB")


def render(img, code, layout, logo=None, *, enabled=True, mode=None, slot=None, corner=None):
    """The sendable picture: logo first, then the code. mode/slot/corner are one photo's own choices (None = layout).
    logo is an RGBA image or None (no logo file: nothing is drawn, a missing file never breaks a photo)."""
    img = img.convert("RGB")
    margin = round(min(img.size) * 0.035)
    lg, cd = layout["logo"], layout["code"]
    box = None
    geo = _code_geometry(img, code, cd, corner, margin) if enabled and cd["on"] else None
    if logo is not None and (lg["on"] if mode is None else mode != "none"):
        clear = (geo[2], geo[3], geo[2] + geo[1][2], geo[3] + geo[1][3]) if geo else None
        img, box = draw_logo(img, logo, lg, mode or lg["mode"], slot, margin, clear)
    if geo:
        img = draw_code(img, code, cd, corner, margin, avoid=box, geometry=geo)
    return img
