"""Lookup queries for the staff screen: search, filters, product detail, display text.

Rules enforced here (not in the templates):
- hidden products never appear
- only photos that may be sent to customers are returned (photo.shareable, else the collection default)
- prices shown are internal: the pot price and the formula-based reference price (never in captions or the API)
"""
import re
from collections import defaultdict

from app import db, layout, pricing, settings
from app.db import fold

PAGE_SIZE = 48
SORTS = {"": "p.id DESC",
         "gia-tang": "p.pot_price IS NULL, p.pot_price ASC, p.id DESC",      # no pot price: last
         "gia-giam": "p.pot_price IS NULL, p.pot_price DESC, p.id DESC"}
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


def display_name(style_name, flowers, pot_name, extras=()):
    """'Lan leo lũa – V3 ×3 – chậu Gốm sứ khác'. flowers = [(code, spikes, plants), ...]."""
    parts = [f"Lan {style_name.lower()}" if style_name else "Lan",
             ", ".join(f"{flower_token(c, s)} ×{p}" for c, s, p in flowers)
             + (" (" + ", ".join(x[1].lower() for x in extras) + ")" if extras else "")]
    if pot_name:
        parts.append(f"chậu {pot_name}")
    return " – ".join(x for x in parts if x)


def _like(q):
    return "%" + q.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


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
              " LEFT JOIN category pt ON pt.kind = 'pot_type' AND pt.code = p.pot_type"
              " LEFT JOIN category mk ON mk.kind = 'maker'   AND mk.code = p.maker"
              " LEFT JOIN product_totals tot ON tot.product_id = p.id")


def _filtered(*, q="", style="", flower="", pot_type="", price_min=None, price_max=None, collection="lan",
              status="", tag="", plants=None, spikes=None, maker="", color="", created_from="", created_to="", photo=""):
    """(FROM ... WHERE ..., args). status: '' = on sale only, 'hidden' = hidden only, 'all' = both.
    photo: 'yes' / 'no' = has / has no photo at all."""
    where, args = ["c.code = ?"], [collection]
    if status != "all":
        where.append("p.hidden = ?"); args.append(1 if status == "hidden" else 0)
    if q:
        where.append("(fold(p.code) LIKE ? ESCAPE '\\' OR p.id IN (SELECT product_id FROM product_alias WHERE fold(old_code) LIKE ? ESCAPE '\\') OR fold(s.name) LIKE ? ESCAPE '\\' OR EXISTS ("
                     "SELECT 1 FROM product_flower f WHERE f.product_id = p.id AND fold(f.flower_code) LIKE ? ESCAPE '\\')"
                     " OR fold(pt.name) LIKE ? ESCAPE '\\' OR fold(p.note) LIKE ? ESCAPE '\\'"        # also pot type and note
                     " OR fold(mk.name) LIKE ? ESCAPE '\\' OR fold(mk.code) LIKE ? ESCAPE '\\' OR EXISTS ("
                     "SELECT 1 FROM product_flower f JOIN category fc ON fc.kind = 'flower' AND fc.code = f.flower_code"
                     " WHERE f.product_id = p.id AND fold(fc.name) LIKE ? ESCAPE '\\'))")                # maker and flower colour
        args += [_like(fold(q.strip()))] * 9                 # "leo lua" finds "Leo lũa"
    if style:
        where.append("p.style = ?"); args.append(style)
    if pot_type:
        where.append("p.pot_type = ?"); args.append(pot_type)
    if maker:
        where.append("p.maker = ?"); args.append(maker)
    if flower:
        where.append("EXISTS (SELECT 1 FROM product_flower f WHERE f.product_id = p.id AND f.flower_code = ?)")
        args.append(flower.upper())
    if color:
        where.append("EXISTS (SELECT 1 FROM product_flower f JOIN category fc ON fc.kind = 'flower' AND fc.code = f.flower_code"
                     " WHERE f.product_id = p.id AND fold(fc.name) = ?)")
        args.append(fold(color.strip()))
    if tag:
        where.append("EXISTS (SELECT 1 FROM product_tag pg JOIN tag t ON t.id = pg.tag_id WHERE pg.product_id = p.id AND t.code = ?)")
        args.append(tag)
    for col, n in (("plants", plants), ("spikes", spikes)):
        if n is not None:
            where.append(f"tot.{col} = ?"); args.append(n)
    if price_min is not None:
        where.append("p.pot_price >= ?"); args.append(price_min)
    if price_max is not None:
        where.append("p.pot_price <= ?"); args.append(price_max)
    for op, d in (">=", created_from), ("<=", created_to):         # dates are YYYY-MM-DD in local time (the DB stores UTC)
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", d or ""):
            where.append(f"date(p.created_at, 'localtime') {op} ?"); args.append(d)
    if photo in ("yes", "no"):
        where.append(("" if photo == "yes" else "NOT ") + "EXISTS (SELECT 1 FROM photo ph WHERE ph.product_id = p.id)")
    return FROM_JOINS + " WHERE " + " AND ".join(where), args


def search(conn, *, page=1, show_hidden=False, sort="", **filters):
    """Returns (items, total). Each item: id, code, name, price (reference price text), photo (main photo_code or None), hidden.
    Hidden products are listed only with show_hidden (they never show a photo). Filters: see _filtered."""
    frm, args = _filtered(status="all" if show_hidden else "", **filters)
    total = conn.execute("SELECT COUNT(*) " + frm, args).fetchone()[0]
    rows = conn.execute(
        "SELECT p.id, p.code, p.pot_price, s.price AS style_price, p.hidden, s.name AS style_name, pt.name AS pot_name,"
        f" (SELECT ph.photo_code FROM photo ph WHERE ph.product_id = p.id AND {SHAREABLE}"
        "  ORDER BY ph.photo_no LIMIT 1) AS photo " + frm +
        f" ORDER BY {SORTS.get(sort, SORTS[''])} LIMIT ? OFFSET ?", args + [PAGE_SIZE, (max(page, 1) - 1) * PAGE_SIZE]).fetchall()
    flowers = _flowers_by_product(conn, [r["id"] for r in rows])
    formula = pricing.formula(conn)
    extras = _extras_by_product(conn, [r["id"] for r in rows])
    items = [{"id": r["id"], "code": r["code"], "photo": None if r["hidden"] else r["photo"],
              "hidden": bool(r["hidden"]),
              "price": pricing.money(pricing.compute(formula, pot_price=r["pot_price"], style_price=r["style_price"],
                                                     flowers=flowers[r["id"]], extras=extras[r["id"]])),
              "name": display_name(r["style_name"], flowers[r["id"]], r["pot_name"], extras[r["id"]])} for r in rows]
    return items, total


# Sort keys of the internal table: key -> SQL (never built from request text). A leading '-' reverses the order.
TABLE_SORTS = {
    "code": "p.code", "flower": "(SELECT f.flower_code FROM product_flower f WHERE f.product_id = p.id ORDER BY f.position LIMIT 1)",
    "color": "(SELECT fc.name FROM product_flower f JOIN category fc ON fc.kind = 'flower' AND fc.code = f.flower_code"
             " WHERE f.product_id = p.id ORDER BY f.position LIMIT 1)",
    "plants": "tot.plants", "spikes": "tot.spikes", "style": "s.name", "pot": "pt.name", "maker": "mk.name",
    "pot_price": "p.pot_price",
    "photos": "(SELECT COUNT(*) FROM photo ph WHERE ph.product_id = p.id)",
    "created": "p.created_at", "updated": "COALESCE(p.updated_at, p.created_at)", "hidden": "p.hidden",
}
TABLE_PAGE = 200


def table(conn, *, sort="-created", page=1, page_size=TABLE_PAGE, **filters):
    """Rows for the internal table /bang: (rows, total products, total plants). page_size=None = every row (CSV).
    Each row: id, code, flowers [(token, plants, colour)], plants, spikes, style, pot, maker, ref (flower reference price), ref_total (pot + flowers), pot_price,
    photos, tags, note, created, updated (UTC text), hidden."""
    frm, args = _filtered(**filters)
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
                     "style": r["style_name"] or "", "pot": r["pot_name"] or "", "maker": r["maker_name"] or "",
                     "photo": next((p["code"] for p in x["photos"] if not p["internal"]), None),
                     "ref": x["flower_price"], "ref_total": x["ref_price"], "pot_price": r["pot_price"], "photos": len(x["photos"]),
                     "tags": tags[i], "note": r["note"] or "", "created": r["created_at"],
                     "updated": r["updated_at"] or r["created_at"], "hidden": bool(r["hidden"])})
    return rows, total, plants


def detail(conn, product_id):
    """One product for the detail page, or None if unknown or hidden."""
    r = conn.execute(
        "SELECT p.id, p.code, p.pot_price, p.note, s.price AS style_price,"
        " s.name AS style_name, pt.name AS pot_name, mk.name AS maker_name"
        " FROM product p JOIN collection c ON c.id = p.collection_id"
        " LEFT JOIN category mk ON mk.kind = 'maker' AND mk.code = p.maker"
        " LEFT JOIN category s  ON s.kind = 'style'    AND s.code  = p.style"
        " LEFT JOIN category pt ON pt.kind = 'pot_type' AND pt.code = p.pot_type"
        " WHERE p.id = ? AND p.hidden = 0", (product_id,)).fetchone()
    if r is None:
        return None
    flowers = _flowers_by_product(conn, [product_id])[product_id]
    rows = conn.execute(
        "SELECT ph.photo_code, ph.width_px, ph.height_px FROM photo ph JOIN product p ON p.id = ph.product_id"
        f" JOIN collection c ON c.id = p.collection_id WHERE ph.product_id = ? AND {SHAREABLE}"
        " ORDER BY ph.photo_no", (product_id,)).fetchall()
    photos = [x["photo_code"] for x in rows]
    name = display_name(r["style_name"], flowers, r["pot_name"], _extras_by_product(conn, [product_id])[product_id])
    f = facts(conn, [product_id])[product_id]
    text = settings.caption(settings.get(conn, "caption_template"), caption_values(f))
    return {"id": r["id"], "code": r["code"], "name": name, "note": r["note"],
            "ref_price": pricing.money(f["ref_price"]), "flower_price": pricing.money(f["flower_price"]), "pot_price": pricing.money(r["pot_price"]),
            "maker": r["maker_name"] or "",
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
    return {"styles": cat("style"), "pot_types": cat("pot_type"), "makers": cat("maker"), "extras": cat("extra"), "flowers": flowers, "tags": tags,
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
        "SELECT p.id, p.code, p.style, p.pot_type, p.maker, p.pot_price, p.note, p.hidden, p.updated_at,"
        " s.name AS style_name, pt.name AS pot_name, mk.name AS maker_name"
        " FROM product p LEFT JOIN category mk ON mk.kind = 'maker' AND mk.code = p.maker LEFT JOIN category s  ON s.kind = 'style'    AND s.code  = p.style"
        " LEFT JOIN category pt ON pt.kind = 'pot_type' AND pt.code = p.pot_type WHERE p.id = ?",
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
            "pot_type": r["pot_type"] or "", "pot_name": r["pot_name"], "maker": r["maker"] or "", "maker_name": r["maker_name"], "pot_price": r["pot_price"],
            "note": r["note"] or "", "hidden": bool(r["hidden"]), "version": r["updated_at"] or "", "tags": [c for c, _ in db.product_tags(conn, product_id)],
            "name": display_name(r["style_name"], flowers, r["pot_name"], extras), "extras": [x[0] for x in extras],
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
        "SELECT p.*, s.name AS style_name, pt.name AS pot_name, mk.name AS maker_name, s.price AS style_price"
        " FROM product p JOIN collection c ON c.id = p.collection_id"
        " LEFT JOIN category mk ON mk.kind = 'maker' AND mk.code = p.maker"
        " LEFT JOIN category s  ON s.kind = 'style'    AND s.code  = p.style"
        " LEFT JOIN category pt ON pt.kind = 'pot_type' AND pt.code = p.pot_type"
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
                  "name": display_name(r["style_name"], fl, r["pot_name"], extras[i]),
                  "ref_price": pricing.compute(formula, pot_price=r["pot_price"], style_price=r["style_price"], flowers=fl, extras=extras[i]),
                  "flower_price": pricing.compute(formula, pot_price=0, style_price=r["style_price"], flowers=fl, extras=extras[i]),   # the formula without the pot
                  "plants": sum(p for _, _, p in fl), "spikes": sum(s * p for _, s, p in fl)}
    return out


def caption_values(f):
    """Values for settings.caption() from one facts() entry. No prices: those stay inside the shop."""
    r = f["row"]
    return {"code": r["code"], "name": f["name"],
            "flowers": ", ".join(f"{flower_token(c, s)} ×{p}" for c, s, p in f["flowers"]),
            "plants": f["plants"], "spikes": f["spikes"], "style": r["style_name"] or "",
            "pot": r["pot_name"] or "", "note": r["note"] or ""}
