"""Settings the owner edits in the app (API page, logo page), so behaviour changes without touching code.

caption_template: the text that goes with photos (detail page "Chép mô tả", the batch page, the API).
layout: where the logo and the code sit on the sendable picture (JSON, see app/layout.py).
"""
import string

LOGO_MODES = ("none", "color", "white")
LOGO_POSITIONS = ("top_left", "top_center", "top_right", "bottom_left", "bottom_center", "bottom_right")
DEFAULTS = {"caption_template": "{name}\nMã: {code}", "layout": "", "layout_applied": "",
            "session_secret": "", "price_formula": "gia_chau + gia_kieu * so_canh",
            "loose_layout": "", "loose_text": ""}

# placeholder -> what it is (listed on the settings page)
FIELDS = {
    "code": "Mã sản phẩm, ví dụ V3-LL-9001",
    "name": "Tên hiển thị, ví dụ Lan leo lũa – V3 ×3 – chậu Gốm sứ khác",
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
    template = "\n".join(l for l in template.split("\n") if "{price}" not in l and "{wholesale}" not in l)   # prices are internal only
    try:
        return template.format_map({k: values.get(k, "") for k in FIELDS}).strip()
    except (KeyError, ValueError, IndexError):
        return DEFAULTS["caption_template"].format_map({k: values.get(k, "") for k in FIELDS}).strip()
