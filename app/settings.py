"""Settings the owner edits in the app (API page, logo page), so behaviour changes without touching code.

caption_template: the text that goes with photos (detail page "Chép mô tả", the batch page, the API).
logo_*: the brand logo put on the sendable picture (see app/images.py); photos can override mode and position.
"""
import string

LOGO_MODES = ("none", "color", "white")
LOGO_POSITIONS = ("top_left", "top_center", "top_right", "bottom_left", "bottom_center", "bottom_right")
DEFAULTS = {"caption_template": "{name}\nGiá: {price}\nMã: {code}",
            "logo_default": "none", "logo_position": "top_left", "logo_width_pct": "22", "logo_opacity": "90"}

# placeholder -> what it is (listed on the settings page)
FIELDS = {
    "code": "Mã sản phẩm, ví dụ V3-9-LL-01",
    "name": "Tên hiển thị, ví dụ Lan leo lũa – V3 ×3 – chậu Gốm sứ khác",
    "price": "Giá lẻ, ví dụ 1.500.000đ (chưa có giá thì là Liên hệ)",
    "wholesale": "Giá sỉ (để trống nếu người xem không được thấy giá sỉ)",
    "flowers": "Danh sách hoa, ví dụ V3 ×5, A33-2v ×4",
    "plants": "Tổng số cây",
    "spikes": "Tổng số vòi (cành)",
    "style": "Kiểu trồng, ví dụ Leo lũa",
    "pot": "Loại chậu",
    "note": "Ghi chú",
}


def get(conn, key):
    row = conn.execute("SELECT value FROM setting WHERE key = ?", (key,)).fetchone()
    return row[0] if row else DEFAULTS[key]


def put(conn, key, value):
    conn.execute("INSERT INTO setting (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                 (key, value))


def check_template(template):
    """Error message for a template staff typed, or None if it is usable."""
    if not template.strip():
        return "Mẫu mô tả không được để trống"
    try:
        names = [f for _, f, _, _ in string.Formatter().parse(template) if f is not None]
    except ValueError:
        return "Dấu ngoặc nhọn { } chưa đóng mở đúng"
    unknown = [n for n in names if n not in FIELDS]
    if unknown:
        return f"Không có trường {{{unknown[0]}}}. Các trường dùng được: " + ", ".join("{%s}" % f for f in FIELDS)
    return None


def caption(template, values):
    """Fill the template; a missing value becomes an empty string instead of an error."""
    try:
        return template.format_map({k: values.get(k, "") for k in FIELDS}).strip()
    except (KeyError, ValueError, IndexError):
        return DEFAULTS["caption_template"].format_map({k: values.get(k, "") for k in FIELDS}).strip()


def logo_config(conn):
    """Typed logo defaults: mode, position, width_pct (of the picture width), opacity (percent). Bad stored values fall back."""
    def num(key, lo, hi):
        try:
            return min(hi, max(lo, int(float(get(conn, key)))))
        except ValueError:
            return int(DEFAULTS[key])
    mode, pos = get(conn, "logo_default"), get(conn, "logo_position")
    return {"mode": mode if mode in LOGO_MODES else "none", "position": pos if pos in LOGO_POSITIONS else "top_left",
            "width_pct": num("logo_width_pct", 5, 60), "opacity": num("logo_opacity", 10, 100)}


def save_logo_config(conn, mode, position, width, opacity):
    """Validate and store the logo defaults. Returns a list of error messages (empty = saved)."""
    errors = []
    if mode not in LOGO_MODES:
        errors.append("Chọn kiểu logo mặc định")
    if position not in LOGO_POSITIONS:
        errors.append("Chọn vị trí logo")
    try:
        width, opacity = int(width), int(opacity)
    except (TypeError, ValueError):
        errors.append("Cỡ logo và độ đậm phải là số")
    else:
        if not 5 <= width <= 60:
            errors.append("Cỡ logo từ 5 đến 60 (% chiều rộng ảnh)")
        if not 10 <= opacity <= 100:
            errors.append("Độ đậm logo từ 10 đến 100")
    if errors:
        return errors
    for k, v in (("logo_default", mode), ("logo_position", position), ("logo_width_pct", width), ("logo_opacity", opacity)):
        put(conn, k, str(v))
    return []
