"""Staff-editable lookup lists (kiểu trồng, loại chậu): list with usage, add, rename, hide.

A code is part of product codes and file names, so it can never be changed or deleted once created;
a value that is no longer wanted is hidden (active = 0) and stays visible on products that already use it.
Messages are shown to staff, so they are in Vietnamese.
"""
import re

from app.db import transaction
from app.entry import parse_int

# kind -> (title, product column that uses it, hint)
KINDS = {
    "style": ("Kiểu trồng", "style", "Mã nằm trong mã sản phẩm (V3-LL-45001), 1 đến 4 chữ hoặc số."),
    "pot_type": ("Loại chậu", "pot_type", "Mã ngắn để nhận biết, 1 đến 4 chữ hoặc số."),
    "maker": ("Thợ làm", "maker", "Mã ngắn (ví dụ KH) và tên thợ. Dòng nhập nhanh nhận cả tên lẫn mã."),
    "extra": ("Điều chỉnh giá", None, "Tick được trên từng mẫu (ví dụ Uốn cành, Nhuộm). Giá là số tiền cộng thêm cho mỗi cành; để trống thì mẫu tick sẽ chưa có giá. Nhập nhanh nhận cả tên lẫn mã."),
    "flower": ("Mã hoa", None, "Mã hoa và màu của nó (ví dụ V3 = Trắng). Mã hoa mới tự vào đây khi có mẫu đầu tiên, màu để trống cho chủ điền."),
}
PRICED = ("style", "extra")                               # lists whose rows carry a price
CODE = re.compile(r"[A-Z0-9]{1,4}")
FLOWER_CODE = re.compile(r"[A-Z0-9]{1,12}")


def name_label(kind):
    return "Màu" if kind == "flower" else "Tên"


def max_code(kind):
    return 12 if kind == "flower" else 4


def listing(conn, kind):
    """Rows of one list: code, name, active, used (number of products that use it)."""
    col = KINDS[kind][1]                                    # whitelisted column name (None: flower codes live in product_flower)
    used = ("(SELECT COUNT(*) FROM product_extra e WHERE e.code = c.code)" if kind == "extra"
            else "(SELECT COUNT(DISTINCT f.product_id) FROM product_flower f WHERE f.flower_code = c.code)" if col is None
            else f"(SELECT COUNT(*) FROM product p WHERE p.{col} = c.code)")
    return [dict(r) for r in conn.execute(
        f"SELECT c.code, c.name, c.active, c.price, {used} AS used"
        " FROM category c WHERE c.kind = ? ORDER BY c.sort_order, c.code", (kind,))]


def save(conn, kind, rows, new_code="", new_name="", *, prices=None, new_price=""):
    """rows = [(code, name, active)] for existing values. Optionally adds one new value.
    prices = {code: text} (style only) sets the price of one unit of that planting style; '' clears it.
    Nothing is written when anything is wrong. Returns a list of error messages (empty = saved)."""
    title = KINDS[kind][0]
    known = {r["code"]: r for r in listing(conn, kind)}
    errors, updates = [], []
    for code, name, active in rows:
        if code not in known:
            continue
        name = name.strip()
        if not name and kind != "flower":                   # a flower may have no colour yet
            errors.append(f"{title} {code}: tên không được để trống")
        updates.append((code, name, bool(active) or kind == "flower"))
    new_code, new_name = new_code.strip().upper(), new_name.strip()
    adding = bool(new_code or new_name)
    if adding:
        if not (FLOWER_CODE if kind == "flower" else CODE).fullmatch(new_code):
            errors.append(f"Mã mới phải gồm 1 đến {max_code(kind)} chữ hoặc số, không dấu cách (ví dụ LL)")
        elif new_code in known:
            errors.append(f"Mã {new_code} đã có ({known[new_code]['name']})")
        if not new_name and kind != "flower":
            errors.append("Nhập tên cho giá trị mới")
    price_of, new_price_n = {}, None
    if kind in PRICED:
        for code, text in (prices or {}).items():
            n, e = parse_int(text, f"Giá kiểu {code}")
            price_of[code] = n
            if e:
                errors.append(e)
        new_price_n, e = parse_int(new_price, "Giá kiểu mới")
        if e:
            errors.append(e)
    if kind == "style":
        state = {code: bool(r["active"]) for code, r in known.items()}      # rows not submitted keep their state
        state.update({c: a for c, _, a in updates})
        if not any(state.values()) and not (adding and not errors):
            errors.append("Phải còn ít nhất một kiểu trồng đang dùng")
    if errors:
        return errors
    with transaction(conn):
        for i, (code, name, active) in enumerate(updates, 1):
            conn.execute("UPDATE category SET name = ?, active = ? WHERE kind = ? AND code = ?",
                         (name, int(active), kind, code))
            if kind != "flower":                            # the order of the rows on the page is the order of the choices
                conn.execute("UPDATE category SET sort_order = ? WHERE kind = ? AND code = ?", (i, kind, code))
            if code in price_of:
                conn.execute("UPDATE category SET price = ? WHERE kind = ? AND code = ?", (price_of[code], kind, code))
        if adding:
            nxt = conn.execute("SELECT COALESCE(MAX(sort_order), 0) + 1 FROM category WHERE kind = ?", (kind,)).fetchone()[0]
            conn.execute("INSERT INTO category (kind, code, name, sort_order, price) VALUES (?,?,?,?,?)",
                         (kind, new_code, new_name, nxt, new_price_n))
    return []
