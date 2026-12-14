"""Lookup queries for the staff screen: search, filters, product detail, display text.

Rules enforced here (not in the templates):
- hidden products never appear
- only photos that may be sent to customers are returned (photo.shareable, else the collection default)
- prices shown are internal: the formula-based flower reference price (never in captions or the API)
"""
import difflib
import json
import re
from collections import defaultdict

from app import db, layout, pricing, settings
from app.db import fold

PAGE_SIZE = 48
SHAREABLE ="COALESCE(ph.shareable, c.default_shareable) = 1"


def flower_token(code, spikes):
    return code + ("-2v" if spikes == 2 else "")


def _extras_by_product(conn, ids):
    """{product_id: [(code, name, price per spike, style-price multiplier)]} of the ticked price adjustments."""
    out = defaultdict(list)
    if ids:
        for r in conn.execute(
                "SELECT pe.product_id, c.code, c.name, c.price, c.factor FROM product_extra pe JOIN category c ON c.kind = 'extra' AND c.code = pe.code"
                f" WHERE pe.product_id IN ({','.join('?' * len(ids))}) ORDER BY c.sort_order", list(ids)):
            out[r[0]].append((r[1], r[2], r[3], r[4]))
    return out


def display_name(style_name, flowers, extras=()):
    """'Lan leo lũa – V3 ×3'. flowers = [(code, spikes, plants), ...]."""
    parts = [f"Lan {style_name.lower()}" if style_name else "Lan",
             ", ".join(f"{flower_token(c, s)} ×{p}" for c, s, p in flowers)
             + (" (" + ", ".join(x[1].lower() for x in extras) + ")" if extras else "")]
    return " – ".join(x for x in parts if x)


def _like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _compact(text):
    """'V3-TC 45' -> 'v3tc45': how codes are compared (no dashes, spaces or case)."""
    return re.sub(r"[^0-9a-z]", "", fold(text))


def _code(expr):
    """SQL for _compact() of a code column (codes hold letters, digits, '-' and '+')."""
    return f"replace(replace(replace(fold({expr}), '-', ''), ' ', ''), '+', '')"


_MONEY = {"k": 1000, "nghin": 1000, "ngan": 1000, "tr": 1_000_000, "trieu": 1_000_000, "cu": 1_000_000}
_AMT = r"(\d+(?:[.,]\d+)?)\s*(k|nghin|ngan|trieu|tr|cu)\b"


def _vnd(n, unit):
    return round(float(n.replace(",", ".")) * _MONEY[unit])


def parse_query(q):
    """What the search box means: {words, plants, spikes, ref_min, ref_max}. Words are folded (no accents).
    Understood: '10 bầu' (plants = bầu, each with 1 or 2 spikes), '6 cây' / '6c' / '6 vòi' (total spikes = cây/vòi), 'dưới 500k', 'trên 1tr', 'từ 1tr', '300-500k',
    '1tr' alone (±10%) on the reference price. Everything else is a word that must match (see _filtered)."""
    out = {"plants_min": None, "plants_max": None, "spikes_min": None, "spikes_max": None, "ref_min": None, "ref_max": None}
    s = fold(q or "")

    def count(key):                                          # '5-10 bầu' or '10 bầu' -> plants_min / plants_max
        def f(m):
            out[key + "_min"], out[key + "_max"] = int(m[1]), int(m[2] or m[1])
            return " "
        return f

    def take(key, value):
        def f(m):
            out[key] = value(m)
            return " "
        return f

    def rng(m):
        hi = _vnd(m[3], m[4])
        out["ref_min"], out["ref_max"] = _vnd(m[1], m[2] or m[4]), hi
        return " "

    def about(m):
        v = _vnd(m[1], m[2])
        out["ref_min"], out["ref_max"] = round(v * 0.9), round(v * 1.1)
        return " "

    s = re.sub(r"\b(\d+)(?:\s*-\s*(\d+))?\s*bau\b", count("plants"), s)
    s = re.sub(r"\b(\d+)(?:\s*-\s*(\d+))?\s*(?:canh|cay|c|voi)\b", count("spikes"), s)    # not 'v': '2v' is part of a code
    s = re.sub(rf"\b(\d+(?:[.,]\d+)?)\s*(k|nghin|ngan|trieu|tr|cu)?\s*-\s*{_AMT}", rng, s)
    s = re.sub(rf"\b(?:duoi|<)\s*{_AMT}", take("ref_max", lambda m: _vnd(m[1], m[2])), s)
    s = re.sub(rf"\b(?:tren|tu|>)\s*{_AMT}", take("ref_min", lambda m: _vnd(m[1], m[2])), s)
    s = re.sub(rf"\b{_AMT}", about, s)
    out["words"] = s.split()
    return out


def _span(lo, hi, unit):
    if lo is None and hi is None:
        return []
    if lo == hi:
        return [f"{lo} {unit}"]
    return [f"{lo}–{hi} {unit}" if lo is not None and hi is not None else f"từ {lo} {unit}" if lo is not None else f"đến {hi} {unit}"]


def understood(pq):
    """The parts of the query read as filters, for the line under the search box: ['10 cây/vòi', 'giá dưới 500.000 đ']."""
    return (_span(pq["plants_min"], pq["plants_max"], "bầu") + _span(pq["spikes_min"], pq["spikes_max"], "cành/cây/vòi")
            + price_text(pq["ref_min"], pq["ref_max"]))


def price_text(lo, hi):
    if lo is not None and hi is not None:
        return [f"giá {pricing.money(lo)} – {pricing.money(hi)}"]
    if hi is not None:
        return [f"giá dưới {pricing.money(hi)}"]
    return [f"giá từ {pricing.money(lo)}"] if lo is not None else []


def _word_match(w):
    """(SQL, args): this one folded word appears in the code (dashes ignored), an old code, the style, note, maker,
    a flower code or colour, or a tag name."""
    like, cw = _like(w), _compact(w) or None                 # None: LIKE NULL never matches ('%' must not find everything)
    code_like = None if cw is None else "%" + cw + "%"
    return ("(fold(p.code) LIKE ? ESCAPE '\\' OR " + _code("p.code") + " LIKE ?"
            " OR p.id IN (SELECT product_id FROM product_alias WHERE fold(old_code) LIKE ? ESCAPE '\\' OR " + _code("old_code") + " LIKE ?)"
            " OR fold(s.name) LIKE ? ESCAPE '\\' OR fold(p.note) LIKE ? ESCAPE '\\'"
            " OR fold(mk.name) LIKE ? ESCAPE '\\' OR fold(mk.code) LIKE ? ESCAPE '\\'"
            " OR EXISTS (SELECT 1 FROM product_flower f LEFT JOIN category fc ON fc.kind = 'flower' AND fc.code = f.flower_code"
            "  WHERE f.product_id = p.id AND (fold(f.flower_code) LIKE ? ESCAPE '\\' OR fold(fc.name) LIKE ? ESCAPE '\\'))"
            " OR EXISTS (SELECT 1 FROM product_tag pg JOIN tag t ON t.id = pg.tag_id WHERE pg.product_id = p.id AND fold(t.name) LIKE ? ESCAPE '\\')"
            " OR EXISTS (SELECT 1 FROM product_extra pe JOIN category xc ON xc.kind = 'extra' AND xc.code = pe.code"
            "  WHERE pe.product_id = p.id AND fold(xc.name) LIKE ? ESCAPE '\\'))",
            [like, code_like, like, code_like] + [like] * 8)


def _rank(words):
    """(SQL, args) ranking a keyword match, lower first: 0 the exact code (old codes too), 1 a code starting with
    the query or (one number typed) the quantity in the code, 2 a word naming a flower code, colour or the style, 3 the rest."""
    if not words:
        return "", []
    cq, parts, args = _compact(" ".join(words)), [], []
    if cq:
        parts.append(f"WHEN {_code('p.code')} = ? OR p.id IN (SELECT product_id FROM product_alias WHERE {_code('old_code')} = ?) THEN 0")
        parts.append(f"WHEN {_code('p.code')} LIKE ? THEN 1")
        args += [cq, cq, cq + "%"]
    if len(words) == 1 and words[0].isdigit():
        parts.append("WHEN tot.spikes * c.qty_multiplier = ? THEN 1"); args.append(int(words[0]))
    ph = ",".join("?" * len(words))
    parts.append("WHEN EXISTS (SELECT 1 FROM product_flower f LEFT JOIN category fc ON fc.kind = 'flower' AND fc.code = f.flower_code"
                 f" WHERE f.product_id = p.id AND (fold(f.flower_code) IN ({ph}) OR fold(fc.name) IN ({ph})))"
                 f" OR fold(s.code) IN ({ph}) OR fold(s.name) = ? THEN 2")
    args += words * 3 + [" ".join(words)]
    return "CASE " + " ".join(parts) + " ELSE 3 END, ", args


def _flowers_by_product(conn, ids):
    out = defaultdict(list)
    if ids:
        rows = conn.execute(
            f"SELECT product_id, flower_code, spikes, plants FROM product_flower"
            f" WHERE product_id IN ({','.join('?' * len(ids))}) ORDER BY product_id, position", ids)
        for r in rows:
            out[r["product_id"]].append((r["flower_code"], r["spikes"], r["plants"]))
    return out


FROM_JOINS = (" FROM product p JOIN collection c ON c.id = p.collection_id"
              " LEFT JOIN category s  ON s.kind = 'style'    AND s.code  = p.style"
              " LEFT JOIN category mk ON mk.kind = 'maker'   AND mk.code = p.maker"
              " LEFT JOIN product_totals tot ON tot.product_id = p.id")


def _vals(x, upper=False):
    """A filter value as a list: None, '' -> []; 'V3,A33' or ['V3', 'A33'] -> ['V3', 'A33'] (API sends commas, the form repeats)."""
    items = [x] if isinstance(x, str) else list(x or [])
    out = [v.strip() for s in items for v in str(s).split(",") if v.strip()]
    return [v.upper() for v in out] if upper else out


def _in(n):
    return "(" + ",".join("?" * n) + ")"


def _filtered(*, q="", style="", flower="", collection="lan",
              status="", tag="", plants=None, spikes=None, maker="", color="", created_from="", created_to="", photo="",
              extra="", plants_min=None, plants_max=None, spikes_min=None, spikes_max=None):
    """(FROM ... WHERE ..., args). status: '' = on sale only, 'hidden' = hidden only, 'all' = both.
    style, flower, maker, color, tag, extra: one value, a list or 'a,b': any of them matches (several boxes: all must).
    plants / spikes: exactly; plants_min..spikes_max: a range.
    photo: 'yes' / 'no' = has / has no photo at all."""
    where, args = ["c.code = ?"], [collection]
    if status != "all":
        where.append("p.hidden = ?"); args.append(1 if status == "hidden" else 0)
    pq = parse_query(q)                                      # the price part is applied by search(): it is computed, not stored
    for w in pq["words"]:                                    # every word must match ("V3 leo lua" = V3 AND Leo lũa)
        sql, a = _word_match(w)
        where.append(sql); args += a
    for key, exact, lo, hi in (("plants", plants, plants_min, plants_max), ("spikes", spikes, spikes_min, spikes_max)):
        if exact is not None:
            lo = hi = exact
        if lo is None and hi is None:                        # a range set in the form wins over '10 bầu' typed
            lo, hi = pq[key + "_min"], pq[key + "_max"]
        if lo is not None:
            where.append(f"tot.{key} >= ?"); args.append(lo)
        if hi is not None:
            where.append(f"tot.{key} <= ?"); args.append(hi)
    for col, vals in (("p.style", _vals(style)), ("p.maker", _vals(maker))):
        if vals:
            where.append(f"{col} IN {_in(len(vals))}"); args += vals
    if v := _vals(flower, upper=True):
        where.append(f"EXISTS (SELECT 1 FROM product_flower f WHERE f.product_id = p.id AND f.flower_code IN {_in(len(v))})"); args += v
    if v := [_like(fold(x)) for x in _vals(color)]:         # 'do' finds 'Đỏ' and 'Đỏ cam'
        where.append("EXISTS (SELECT 1 FROM product_flower f JOIN category fc ON fc.kind = 'flower' AND fc.code = f.flower_code"
                     " WHERE f.product_id = p.id AND (" + " OR ".join(["fold(fc.name) LIKE ? ESCAPE '\\'"] * len(v)) + "))"); args += v
    if v := _vals(tag):
        where.append("EXISTS (SELECT 1 FROM product_tag pg JOIN tag t ON t.id = pg.tag_id"
                     f" WHERE pg.product_id = p.id AND t.code IN {_in(len(v))})"); args += v
    if v := _vals(extra):
        where.append(f"EXISTS (SELECT 1 FROM product_extra pe WHERE pe.product_id = p.id AND pe.code IN {_in(len(v))})"); args += v
    for op, d in (">=", created_from), ("<=", created_to):         # dates are YYYY-MM-DD in local time (the DB stores UTC)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or ""):
            where.append(f"date(p.created_at, 'localtime') {op} ?"); args.append(d)
    if photo in ("yes", "no"):
        where.append(("" if photo == "yes" else "NOT ") + "EXISTS (SELECT 1 FROM photo ph WHERE ph.product_id = p.id)")
    return FROM_JOINS + " WHERE " + " AND ".join(where), args


def ref_prices(conn, ids):
    """{id: flower reference price or None} - computed by the formula, never stored."""
    if not ids:
        return {}
    flowers, extras, formula = _flowers_by_product(conn, ids), _extras_by_product(conn, ids), pricing.formula(conn)
    out = {}
    for k in range(0, len(ids), 500):                        # stay below SQLite's variable limit
        chunk = ids[k:k + 500]
        for r in conn.execute("SELECT p.id, s.price FROM product p LEFT JOIN category s ON s.kind = 'style' AND s.code = p.style"
                              f" WHERE p.id IN {_in(len(chunk))}", chunk):
            out[r[0]] = pricing.compute(formula, style_price=r[1], flowers=flowers[r[0]], extras=extras[r[0]])
    return out


SORTS = {"": "p.id DESC", "moi": "p.id DESC",
         "cay-tang": "tot.plants IS NULL, tot.plants ASC, p.id DESC", "cay-giam": "tot.plants IS NULL, tot.plants DESC, p.id DESC",
         "voi-tang": "tot.spikes IS NULL, tot.spikes ASC, p.id DESC", "voi-giam": "tot.spikes IS NULL, tot.spikes DESC, p.id DESC",
         "gia-tang": "p.id DESC", "gia-giam": "p.id DESC"}   # by reference price: sorted in Python after this order
SORT_NAMES = {"": "Phù hợp nhất", "moi": "Mới nhất", "gia-tang": "Giá tăng dần", "gia-giam": "Giá giảm dần",
              "voi-tang": "Ít cành/cây/vòi trước", "voi-giam": "Nhiều cành/cây/vòi trước"}


def _ids(conn, *, sort="", ref_min=None, ref_max=None, no_price=False, show_hidden=False, page=None, **filters):
    """(ids of this page in order, total, prices or None). page=None: every match."""
    pq = parse_query(filters.get("q", ""))
    lo = ref_min if ref_min is not None else pq["ref_min"]   # the form wins over 'dưới 500k' typed
    hi = ref_max if ref_max is not None else pq["ref_max"]
    frm, args = _filtered(status="all" if show_hidden else "", **filters)
    order, oargs = SORTS.get(sort, SORTS[""]), []
    if not sort:                                             # with a keyword: best match, then has a photo, then newest
        rank, oargs = _rank(pq["words"])
        if rank:
            order = rank + f"EXISTS (SELECT 1 FROM photo ph WHERE ph.product_id = p.id AND {SHAREABLE}) DESC, p.id DESC"
    sql = "SELECT p.id " + frm + f" ORDER BY {order}"
    by_price = sort in ("gia-tang", "gia-giam")
    if lo is None and hi is None and not no_price and not by_price:
        total = conn.execute("SELECT COUNT(*) " + frm, args).fetchone()[0]
        if page is not None:
            sql, oargs = sql + " LIMIT ? OFFSET ?", oargs + [PAGE_SIZE, (max(page, 1) - 1) * PAGE_SIZE]
        return [r[0] for r in conn.execute(sql, args + oargs)], total, None
    # ponytail: the reference price is computed in Python, so every match is priced before paging; store it if this gets slow
    ids = [r[0] for r in conn.execute(sql, args + oargs)]
    refs = ref_prices(conn, ids)
    if no_price:
        ids = [i for i in ids if refs[i] is None]
    if lo is not None or hi is not None:
        ids = [i for i in ids if refs[i] is not None and (lo is None or refs[i] >= lo) and (hi is None or refs[i] <= hi)]
    if by_price:                                             # stable: newest first among equal prices; no price last
        ids.sort(key=lambda i: (refs[i] is None, (refs[i] or 0) * (1 if sort == "gia-tang" else -1)))
    if page is not None:
        start = (max(page, 1) - 1) * PAGE_SIZE
        return ids[start:start + PAGE_SIZE], len(ids), refs
    return ids, len(ids), refs


def search(conn, *, page=1, show_hidden=False, sort="", **filters):
    """Returns (items, total). Each item: id, code, name, style, spikes (total), price (reference price text), photo (main photo_code or None), hidden.
    Hidden products are listed only with show_hidden (they never show a photo).
    Filters: see _filtered, plus ref_min / ref_max (reference price) and no_price (cannot be priced yet).
    sort: see SORTS ('' = best match with a keyword, else newest)."""
    ids, total, refs = _ids(conn, page=page, show_hidden=show_hidden, sort=sort, **filters)
    refs = refs if refs is not None else ref_prices(conn, ids)
    rows = {r["id"]: r for r in conn.execute(
        "SELECT p.id, p.code, p.hidden, s.name AS style_name,"
        f" (SELECT ph.photo_code FROM photo ph WHERE ph.product_id = p.id AND {SHAREABLE}"
        f"  ORDER BY ph.photo_no LIMIT 1) AS photo " + FROM_JOINS + f" WHERE p.id IN {_in(len(ids))}", ids)} if ids else {}
    flowers, extras = _flowers_by_product(conn, ids), _extras_by_product(conn, ids)
    items = [{"id": i, "code": r["code"], "photo": None if r["hidden"] else r["photo"], "hidden": bool(r["hidden"]),
              "price": pricing.money(refs.get(i)), "style": r["style_name"] or "", "spikes": sum(s * p for _, s, p in flowers[i]),
              "name": display_name(r["style_name"], flowers[i], extras[i])} for i in ids for r in [rows[i]]]
    return items, total


# Facets: filter key -> (SQL of (product id, value) pairs, SQL of (value, label) in display order).
FACETS = {
    "style": ("SELECT id, style FROM product", "SELECT code, name FROM category WHERE kind = 'style' AND active = 1 ORDER BY sort_order"),
    "color": ("SELECT DISTINCT f.product_id, fc.name FROM product_flower f JOIN category fc ON fc.kind = 'flower' AND fc.code = f.flower_code WHERE fc.name <> ''",
              "SELECT DISTINCT name, name FROM category WHERE kind = 'flower' AND name <> '' ORDER BY 1"),
    "maker": ("SELECT id, maker FROM product", "SELECT code, name FROM category WHERE kind = 'maker' AND active = 1 ORDER BY sort_order"),
    "tag": ("SELECT pg.product_id, t.code FROM product_tag pg JOIN tag t ON t.id = pg.tag_id", "SELECT code, name FROM tag ORDER BY name"),
    "extra": ("SELECT product_id, code FROM product_extra", "SELECT code, name FROM category WHERE kind = 'extra' AND active = 1 ORDER BY sort_order"),
}


def facets(conn, **filters):
    """{key: [(value, label, count, selected)]} for the filter buttons: how many products each choice would give with
    every other filter (and the keyword) kept. Choices giving 0 are left out unless selected."""
    out = {}
    for key, (pairs_sql, labels_sql) in FACETS.items():
        chosen = _vals(filters.get(key), upper=key == "flower")
        ids = set(_ids(conn, **{**filters, key: None, "sort": "moi"})[0])
        n = defaultdict(int)
        for pid, v in conn.execute(pairs_sql):
            if pid in ids and v:
                n[v] += 1
        out[key] = [(v, label, n[v], v in chosen) for v, label in conn.execute(labels_sql) if n[v] or v in chosen]
    return out


def suggest(conn, q, collection="lan"):
    """'Có phải bạn muốn tìm ...?' for a query with no result: each word that finds nothing on its own is swapped
    for the closest flower code, colour, style, maker, tag or product code. None when there is nothing to offer."""
    pq = parse_query(q)
    def finds(w):
        frm, args = _filtered(q=w, collection=collection)
        return conn.execute("SELECT 1 " + frm + " LIMIT 1", args).fetchone() is not None
    bad = [w for w in pq["words"] if not finds(w)]
    if not bad:
        return None
    names = [r[0] for r in conn.execute(
        "SELECT code FROM category WHERE kind = 'flower' UNION SELECT name FROM category WHERE kind IN ('flower', 'style', 'maker')"
        " UNION SELECT code FROM category WHERE kind = 'style' UNION SELECT name FROM tag"
        " UNION SELECT p.code FROM product p JOIN collection c ON c.id = p.collection_id WHERE c.code = ? AND p.hidden = 0", (collection,)) if r[0]]
    vocab = {}
    for n in names:                                          # whole names and their single words: 'leo lau' -> 'leo', 'lũa'
        for part in [n, *n.split()]:
            vocab.setdefault(fold(part), part)
    tokens, changed = fold(q).split(), False
    for i, t in enumerate(tokens):
        if t in bad:
            m = difflib.get_close_matches(t, [v for v in vocab if v != t], 1, 0.6)    # 'Tết' is no news for 'tet'
            if m:
                tokens[i], changed = vocab[m[0]], True
    return " ".join(tokens) if changed else None


# Sort keys of the internal table: key -> SQL (never built from request text). A leading '-' reverses the order.
TABLE_SORTS = {
    "code": "p.code", "flower": "(SELECT f.flower_code FROM product_flower f WHERE f.product_id = p.id ORDER BY f.position LIMIT 1)",
    "color": "(SELECT fc.name FROM product_flower f JOIN category fc ON fc.kind = 'flower' AND fc.code = f.flower_code"
             " WHERE f.product_id = p.id ORDER BY f.position LIMIT 1)",
    "plants": "tot.plants", "spikes": "tot.spikes", "style": "s.name", "maker": "mk.name",
    "photos": "(SELECT COUNT(*) FROM photo ph WHERE ph.product_id = p.id)",
    "created": "p.created_at", "updated": "COALESCE(p.updated_at, p.created_at)", "hidden": "p.hidden",
}
TABLE_PAGE = 200


def table(conn, *, sort="-created", page=1, page_size=TABLE_PAGE, **filters):
    """Rows for the internal table /bang: (rows, total products, total plants). page_size=None = every row (CSV).
    Each row: id, code, flowers [(token, plants, colour)], plants, spikes, style, maker, ref (flower reference price),
    photos, tags, note, created, updated (UTC text), hidden."""
    frm, args = _filtered(**filters)
    pq = parse_query(filters.get("q", ""))
    lo, hi = pq["ref_min"], pq["ref_max"]
    if lo is not None or hi is not None:                      # 'dưới 500k': the price is computed, so filter the ids here
        refs = ref_prices(conn, [r[0] for r in conn.execute("SELECT p.id " + frm, args)])
        frm += " AND p.id IN (SELECT value FROM json_each(?))"
        args = args + [json.dumps([i for i, v in refs.items()
                                   if v is not None and (lo is None or v >= lo) and (hi is None or v <= hi)])]
    total, plants = conn.execute("SELECT COUNT(*), COALESCE(SUM(tot.plants), 0) " + frm, args).fetchone()
    desc = sort.startswith("-")
    expr = TABLE_SORTS.get(sort.lstrip("-"))
    order = f"{expr} IS NULL, {expr} {'DESC' if desc else 'ASC'}, p.id DESC" if expr else "p.id DESC"
    sql = "SELECT p.id " + frm + f" ORDER BY {order}"
    if page_size:
        sql += " LIMIT ? OFFSET ?"
        args = args + [page_size, (max(page, 1) - 1) * page_size]
    ids = [r[0] for r in conn.execute(sql, args)]
    f = facts(conn, ids)
    tags = defaultdict(list)
    for k in range(0, len(ids), 500):                        # stay below SQLite's variable limit
        chunk = ids[k:k + 500]
        for pid, name in conn.execute(
                "SELECT pt.product_id, t.name FROM product_tag pt JOIN tag t ON t.id = pt.tag_id"
                f" WHERE pt.product_id IN ({','.join('?' * len(chunk))}) ORDER BY t.name", chunk):
            tags[pid].append(name)
    rows = []
    for i in ids:                                            # in the order of the query
        x, r = f[i], f[i]["row"]
        rows.append({"id": i, "code": r["code"], "name": x["name"], "plants": x["plants"], "spikes": x["spikes"],
                     "flowers": [(flower_token(c, s), p, x["colors"].get(c, "")) for c, s, p in x["flowers"]],
                     "style": r["style_name"] or "", "maker": r["maker_name"] or "",
                     "photo": next((p["code"] for p in x["photos"] if not p["internal"]), None),
                     "ref": x["flower_price"], "photos": len(x["photos"]),
                     "tags": tags[i], "note": r["note"] or "", "created": r["created_at"],
                     "updated": r["updated_at"] or r["created_at"], "hidden": bool(r["hidden"])})
    return rows, total, plants


def detail(conn, product_id):
    """One product for the detail page, or None if unknown or hidden."""
    r = conn.execute(
        "SELECT p.id, p.code, p.note, s.price AS style_price,"
        " s.name AS style_name"
        " FROM product p JOIN collection c ON c.id = p.collection_id"
        " LEFT JOIN category s  ON s.kind = 'style'    AND s.code  = p.style"
        " WHERE p.id = ? AND p.hidden = 0", (product_id,)).fetchone()
    if r is None:
        return None
    flowers = _flowers_by_product(conn, [product_id])[product_id]
    rows = conn.execute(
        "SELECT ph.photo_code, ph.width_px, ph.height_px FROM photo ph JOIN product p ON p.id = ph.product_id"
        f" JOIN collection c ON c.id = p.collection_id WHERE ph.product_id = ? AND {SHAREABLE}"
        " ORDER BY ph.photo_no", (product_id,)).fetchall()
    photos = [x["photo_code"] for x in rows]
    name = display_name(r["style_name"], flowers, _extras_by_product(conn, [product_id])[product_id])
    f = facts(conn, [product_id])[product_id]
    text = settings.caption(settings.get(conn, "caption_template"), caption_values(f))
    return {"id": r["id"], "code": r["code"], "name": name, "note": r["note"],
            "flower_price": pricing.money(f["flower_price"]),
            "flowers": [{"token": flower_token(c, s), "spikes": s, "plants": p, "color": f["colors"].get(c, "")} for c, s, p in flowers],
            "plants": sum(p for _, _, p in flowers), "spikes": sum(s * p for _, s, p in flowers),
            "tags": [n for _, n in db.product_tags(conn, product_id)],
            "photos": photos, "dims": {x["photo_code"]: (x["width_px"], x["height_px"]) for x in rows},
            "text": text}                                  # what the "copy description" button copies


def filter_options(conn, collection="lan"):
    """Values for the filter dropdowns."""
    cat = lambda kind: [tuple(x) for x in conn.execute(
        "SELECT code, name FROM category WHERE kind = ? AND active = 1 ORDER BY sort_order", (kind,))]
    flowers = [x[0] for x in conn.execute(
        "SELECT DISTINCT f.flower_code FROM product_flower f JOIN product p ON p.id = f.product_id"
        " JOIN collection c ON c.id = p.collection_id WHERE c.code = ? AND p.hidden = 0 ORDER BY 1", (collection,))]
    tags = [tuple(x) for x in conn.execute("SELECT code, name FROM tag ORDER BY name")]
    colors = [x[0] for x in conn.execute(
        "SELECT DISTINCT fc.name FROM category fc JOIN product_flower f ON f.flower_code = fc.code"
        " WHERE fc.kind = 'flower' AND fc.name <> '' ORDER BY 1")]
    return {"styles": cat("style"), "makers": cat("maker"), "extras": cat("extra"), "flowers": flowers, "tags": tags,
            "colors": colors}


def photo_file(conn, photo_code, size, *, product_id=None):
    """Relative file path of a customer-sendable photo, else None. Never returns the original.
    With product_id (the edit page only) the sendable/hidden checks are skipped, so internal photos can be managed."""
    sql = ("SELECT ph.stamped_path, ph.thumb_path FROM photo ph JOIN product p ON p.id = ph.product_id"
           " JOIN collection c ON c.id = p.collection_id WHERE ph.photo_code = ? AND ")
    r = (conn.execute(sql + "p.id = ?", (photo_code, product_id)) if product_id is not None
         else conn.execute(sql + f"p.hidden = 0 AND {SHAREABLE}", (photo_code,))).fetchone()
    return None if r is None else (r["thumb_path"] if size == "thumb" else r["stamped_path"])


def edit_view(conn, product_id):
    """Everything the edit page shows, hidden products and internal photos included. None if unknown."""
    r = conn.execute(
        "SELECT p.id, p.code, p.style, p.maker, p.note, p.hidden, p.updated_at,"
        " s.name AS style_name, mk.name AS maker_name"
        " FROM product p LEFT JOIN category mk ON mk.kind = 'maker' AND mk.code = p.maker LEFT JOIN category s  ON s.kind = 'style'    AND s.code  = p.style WHERE p.id = ?",
        (product_id,)).fetchone()
    if r is None:
        return None
    flowers = _flowers_by_product(conn, [product_id])[product_id]
    extras = _extras_by_product(conn, [product_id])[product_id]
    cfg = layout.defaults(conn)
    photos = [{"id": x["id"], "code": x["photo_code"], "no": x["photo_no"], "internal": x["internal"] == 1,
               "old_filename": x["old_filename"], "position": x["pos"] or cfg["corner"], "logo": x["own_logo"] or cfg["mode"],
               "logo_pos": x["own_lpos"] or cfg["position"], "own_layout": bool(x["own_layout"]), "manual_stamp": bool(x["manual_stamp"])} for x in conn.execute(
        "SELECT ph.id, ph.photo_code, ph.photo_no, ph.old_filename, ph.stamp_position AS pos,"
        " ph.logo AS own_logo, ph.logo_position AS own_lpos, ph.layout AS own_layout, ph.manual_stamp,"
        " (COALESCE(ph.shareable, c.default_shareable) = 0) AS internal FROM photo ph"
        " JOIN product p ON p.id = ph.product_id JOIN collection c ON c.id = p.collection_id"
        " WHERE ph.product_id = ? ORDER BY ph.photo_no", (product_id,))]
    return {"id": r["id"], "code": r["code"], "style": r["style"], "style_name": r["style_name"],
            "maker": r["maker"] or "", "maker_name": r["maker_name"],
            "note": r["note"] or "", "hidden": bool(r["hidden"]), "version": r["updated_at"] or "", "tags": [c for c, _ in db.product_tags(conn, product_id)],
            "name": display_name(r["style_name"], flowers, extras), "extras": [x[0] for x in extras],
            "flowers": [{"token": flower_token(c, sp), "code": c, "spikes": sp, "plants": p} for c, sp, p in flowers],
            "photos": photos}


def facts(conn, ids):
    """Everything about these products, any state (hidden too), keyed by id in the order given.
    Photos include internal-only ones, flagged with internal=True. Shared by the batch page and the API."""
    ids = [int(i) for i in ids]
    if not ids:
        return {}
    q = ",".join("?" * len(ids))
    rows = {r["id"]: r for r in conn.execute(
        "SELECT p.*, s.name AS style_name, mk.name AS maker_name, s.price AS style_price"
        " FROM product p JOIN collection c ON c.id = p.collection_id"
        " LEFT JOIN category mk ON mk.kind = 'maker' AND mk.code = p.maker"
        " LEFT JOIN category s  ON s.kind = 'style'    AND s.code  = p.style"
        f" WHERE p.id IN ({q})", ids)}
    flowers = _flowers_by_product(conn, ids)
    extras = _extras_by_product(conn, ids)
    colors = {r[0]: r[1] for r in conn.execute("SELECT code, name FROM category WHERE kind = 'flower' AND name <> ''")}
    photos = defaultdict(list)
    for ph in conn.execute(
            "SELECT ph.*, (COALESCE(ph.shareable, c.default_shareable) = 0) AS internal FROM photo ph"
            " JOIN product p ON p.id = ph.product_id JOIN collection c ON c.id = p.collection_id"
            f" WHERE ph.product_id IN ({q}) ORDER BY ph.photo_no", ids):
        photos[ph["product_id"]].append({"code": ph["photo_code"], "no": ph["photo_no"], "internal": bool(ph["internal"]),
                                         "stamped_path": ph["stamped_path"], "thumb_path": ph["thumb_path"],
                                         "width": ph["width_px"], "height": ph["height_px"]})
    formula = pricing.formula(conn)
    out = {}
    for i in ids:
        r = rows.get(i)
        if r is None:
            continue
        fl = flowers[i]
        out[i] = {"row": r, "flowers": fl, "photos": photos[i], "colors": colors,
                  "name": display_name(r["style_name"], fl, extras[i]),
                  "flower_price": pricing.compute(formula, style_price=r["style_price"], flowers=fl, extras=extras[i]),
                  "plants": sum(p for _, _, p in fl), "spikes": sum(s * p for _, s, p in fl)}
    return out


def caption_values(f):
    """Values for settings.caption() from one facts() entry. No prices: those stay inside the shop."""
    r = f["row"]
    return {"code": r["code"], "name": f["name"],
            "flowers": ", ".join(f"{flower_token(c, s)} ×{p}" for c, s, p in f["flowers"]),
            "plants": f["plants"], "spikes": f["spikes"], "style": r["style_name"] or "",
            "note": r["note"] or ""}
