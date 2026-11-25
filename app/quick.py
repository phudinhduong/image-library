"""Quick entry: read one line like `242 - 4 bầu - tc - anh khanh` into the values of the add form.

Used by the "Điền nhanh" box on /them and by POST /api/v1/nhap-nhanh, so both read a line the same way.
parse() only reads (nothing is saved, no code is reserved). Messages are shown to staff, so they are in Vietnamese.
A price adjustment (Uốn cành, Nhuộm...) is a part of its own or a word after the flower code (`v3 nhuộm`).
Parts are separated by ' - ' (a dash with a space beside it, so V3-2v stays whole), ',' (not inside 1,5tr), ';', '+' or a new line.
"""
import re

from app import db, entry
from app.db import fold

SPLIT = re.compile(r"\s+-\s*|\s*-\s+|\s*[;\n+]\s*|\s*(?:(?<!\d),|,(?!\d))\s*")
HONORIFIC = re.compile(r"(?:anh|chi|em|a|c)\s+(\S.*)")
INTERNAL = {"noi bo", "thiep", "co thiep", "anh noi bo", "anh thiep"}
UNIT = r"(?:bau|cay|c|x)"
COUNT = re.compile(rf"(?:x\s*(\d+)|(\d+)\s*{UNIT})")                             # 'x4', '4 bầu', '4c' (a bare '4' is handled apart)
SPIKES = r"(?:[12]\s*v|[12]\s*voi|mini)"                                         # '2v', '2 vòi', 'mini' (mini is always 2 spikes)
FLOWER = re.compile(rf"(?:(mini)\s+)?([a-z0-9]+?)(?:[\s-]*({SPIKES}))?(?:\s*x\s*(\d+)|\s+(\d+)\s*{UNIT}?|)")
MONEY = re.compile(r"(?:(si)\s*)?(?:(\d+)tr(\d+)?|(\d+(?:[.,]\d+)?)\s*(k|tr|trieu)|(\d{1,3}(?:[.,]\d{3})+)\s*(?:d|vnd)?|(\d+)\s*(?:d|vnd|dong))")


def _money(f):
    """Folded text -> (is_wholesale, amount) or None."""
    m = MONEY.fullmatch(f)
    if not m:
        return None
    si, tr, tail, dec, unit, dots, plain = m.groups()
    if tr:
        n = int(tr) * 1_000_000 + (int(tail) * 10 ** (6 - len(tail)) if tail else 0)
    elif dec:
        n = round(float(dec.replace(",", ".")) * (1000 if unit == "k" else 1_000_000))
    elif dots:
        n = int(re.sub(r"[.,]", "", dots))
    else:
        n = int(plain)
    return bool(si), n


def _lookup(conn, kind):
    """{folded code or name: code} of the active values of a category list."""
    out = {}
    for code, name in conn.execute("SELECT code, name FROM category WHERE kind = ? AND active = 1", (kind,)):
        out[fold(code)] = code
        out[fold(name)] = code
    return out


def _flower_part(f):
    """Folded text of one '+' piece -> (CODE, spikes, count or None), or None when it is not a flower."""
    f = re.sub(r"^(?!mini\b)([a-z]*\d[a-z0-9]*)\s+([abd-wyz])(?=\s|$)", r"\1\2", f.strip())   # 'S22 M' -> 'S22M' (c and x are units)
    m = FLOWER.fullmatch(f)
    if not m or m.group(2) == "mini" or m.group(2).isalpha() and not (m.group(4) or m.group(5)):
        return None                                          # a plain word is a note, not a flower code
    pre, code, sp, a, b = m.groups()
    return code.upper(), _spikes(pre or sp), int(a or b) if (a or b) else None


def _spikes(s):
    """'mini', '2v', '2 voi' -> 2; '1v', nothing -> 1."""
    return 2 if s and (s == "mini" or s.startswith("2")) else 1


def parse(conn, text, *, allow_price=False):
    """Returns {flowers [[code, spikes, plants]], colors {code: colour}, style, maker, pot_type, pot_price,
    internal, note, code (preview, not reserved), warnings, errors, style_name, maker_name, pot_name}."""
    lists = {k: _lookup(conn, k) for k in ("style", "maker", "pot_type", "extra")}
    names = {k: dict(conn.execute("SELECT code, name FROM category WHERE kind = ?", (k,))) for k in lists}
    got = {"style": None, "maker": None, "pot_type": None}
    flowers, notes, errors, warnings = [], [], [], []        # flowers: [code, spikes, count|None]
    pot_price = None
    internal = False
    extras = []

    def put(kind, code, label):
        if got[kind] not in (None, code):
            errors.append(f"Có hai {label} khác nhau: {names[kind][got[kind]]} và {names[kind][code]}")
        got[kind] = code

    for part in (p.strip() for p in SPLIT.split(text or "")):
        if not part:
            continue
        f = fold(part)
        for name in sorted(lists["extra"], key=len, reverse=True):                  # 'uốn cành' alone, or after the flower: 'v3 nhuộm'
            g = re.sub(rf"(?:^|\s){re.escape(name)}(?=\s|$)", "", f).strip()
            if g != f:
                extras.append(lists["extra"][name])
                f = part = g
        if not f:
            continue
        if (m := _money(f)):
            if allow_price:                                  # a price typed in the line is the pot price (admin only)
                pot_price = m[1]
            else:
                warnings.append(f"Bỏ qua giá «{part}»: chỉ admin nhập giá chậu")
        elif f in INTERNAL:
            internal = True
        elif f in lists["style"]:
            put("style", lists["style"][f], "kiểu trồng")
        elif f in lists["pot_type"]:
            put("pot_type", lists["pot_type"][f], "loại chậu")
        elif f in lists["maker"]:
            put("maker", lists["maker"][f], "thợ")
        elif (h := HONORIFIC.fullmatch(f)) and h.group(1) in lists["maker"]:
            put("maker", lists["maker"][h.group(1)], "thợ")
        elif re.fullmatch(SPIKES, f) and flowers:                                   # '242 - mini - 4 bầu'
            flowers[-1][1] = _spikes(f)
        elif (m := COUNT.fullmatch(f)) or (f.isdigit() and flowers and flowers[-1][2] is None):   # a count, or a bare number right after a flower with no count yet
            n = int(m.group(1) or m.group(2)) if m else int(f)
            if flowers and flowers[-1][2] is None:
                flowers[-1][2] = n
            elif m:
                errors.append(f"«{part}»: chưa biết số cây này của mã hoa nào (viết mã hoa trước, ví dụ 242 x4)")
            else:
                errors.append(f"Không hiểu «{part}»: số này là số cây, giá hay gì? Viết rõ, ví dụ 4 bầu hoặc 500k")
        elif (pieces := [_flower_part(x) for x in f.split("+")]) and all(pieces):
            flowers += [list(x) for x in pieces]
        elif (h := HONORIFIC.fullmatch(f)) and not any(c.isdigit() for c in f):
            errors.append(f"Không có thợ tên {h.group(1)}. Thêm ở /danh-muc")
        else:
            notes.append(part)
            if "thiep" in f.split() or "noi bo" in f:
                internal = True                              # 'thiệp sinh nhật': kept as a note, and the photos are internal
            else:
                warnings.append(f"Không hiểu «{part}», đã đưa vào ghi chú")

    for fl in flowers:                                       # a code with no count at the end
        if fl[2] is None:
            errors.append(f"Mã hoa {fl[0]} chưa có số cây (ví dụ {fl[0]} x4)")
    flowers = [fl for fl in flowers if fl[2] is not None]
    merged, ferrors = entry.parse_flowers([c for c, _, _ in flowers], [str(s) for _, s, _ in flowers], [str(n) for _, _, n in flowers])
    errors += [e for e in ferrors if not (errors and not flowers)]      # no flowers at all is already explained above
    if got["style"] is None:
        styles = "/".join(c for c, in conn.execute("SELECT code FROM category WHERE kind = 'style' AND active = 1 ORDER BY sort_order"))
        errors.append(f"Thiếu kiểu trồng ({styles})")
    if got["maker"] is None:
        warnings.append("Chưa có thợ làm")
    if pot_price is not None and pot_price > entry.MAX_MONEY:
        errors.append("Giá chậu quá lớn")
    colors = {r[0]: r[1] for r in conn.execute("SELECT code, name FROM category WHERE kind = 'flower'")}
    for c, _, _ in merged:
        if c not in colors:
            warnings.append(f"Mã hoa mới: {c} (chưa có màu)")
    code = None
    if merged and got["style"] and not errors:
        try:
            code = db.preview_arrangement_code(conn, merged, got["style"])
        except ValueError as e:
            errors.append(str(e))
    return {"flowers": [list(x) for x in merged], "colors": {c: colors.get(c, "") for c, _, _ in merged},
            "style": got["style"], "maker": got["maker"], "pot_type": got["pot_type"], "pot_price": pot_price,
            "internal": internal, "extras": list(dict.fromkeys(extras)), "extra_names": [names["extra"][c] for c in dict.fromkeys(extras)], "note": ", ".join(notes), "code": code,
            "style_name": names["style"].get(got["style"]), "maker_name": names["maker"].get(got["maker"]),
            "pot_name": names["pot_type"].get(got["pot_type"]), "warnings": warnings, "errors": errors}
