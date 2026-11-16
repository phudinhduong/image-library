"""Lookup queries for the staff screen: search, filters, product detail, display text.

Rules enforced here (not in the templates):
- hidden products never appear
- only photos that may be sent to customers are returned (photo.shareable, else the collection default)
- wholesale price only when the collection says price_visibility = 'all'
"""
from collections import defaultdict

from app import db, layout, settings
from app.db import fold

PAGE_SIZE = 48
SORTS = {"": "p.id DESC",
         "gia-tang": "p.retail_price IS NULL, p.retail_price ASC, p.id DESC",      # no price: last
         "gia-giam": "p.retail_price IS NULL, p.retail_price DESC, p.id DESC"}
SHAREABLE ="COALESCE(ph.shareable, c.default_shareable) = 1"


def vnd(n):
    return "Liên hệ" if n is None else f"{n:,}".replace(",", ".") + "đ"


def flower_token(code, spikes):
    return code + ("-2v" if spikes == 2 else "")


def display_name(style_name, flowers, pot_name):
    """'Lan leo lũa – V3 ×3 – chậu Gốm sứ khác'. flowers = [(code, spikes, plants), ...]."""
    parts = [f"Lan {style_name.lower()}" if style_name else "Lan",
             ", ".join(f"{flower_token(c, s)} ×{p}" for c, s, p in flowers)]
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


def search(conn, *, q="", style="", flower="", pot_type="", price_min=None, price_max=None,
           page=1, collection="lan", show_hidden=False, sort="", tag="", plants=None, spikes=None):
    """Returns (items, total). Each item: id, code, name, price, photo (main photo_code or None), hidden.
    Hidden products are listed only with show_hidden (they never show a photo)."""
    where, args = ["c.code = ?"], [collection]
    if not show_hidden:
        where.append("p.hidden = 0")
    if q:
        where.append("(fold(p.code) LIKE ? ESCAPE '\\' OR fold(s.name) LIKE ? ESCAPE '\\' OR EXISTS ("
                     "SELECT 1 FROM product_flower f WHERE f.product_id = p.id AND fold(f.flower_code) LIKE ? ESCAPE '\\')"
                     " OR fold(pt.name) LIKE ? ESCAPE '\\' OR fold(p.note) LIKE ? ESCAPE '\\')")   # also pot type and note
        args += [_like(fold(q.strip()))] * 5                 # "leo lua" finds "Leo lũa"
    if style:
        where.append("p.style = ?"); args.append(style)
    if pot_type:
        where.append("p.pot_type = ?"); args.append(pot_type)
    if flower:
        where.append("EXISTS (SELECT 1 FROM product_flower f WHERE f.product_id = p.id AND f.flower_code = ?)")
        args.append(flower.upper())
    if tag:
        where.append("EXISTS (SELECT 1 FROM product_tag pg JOIN tag t ON t.id = pg.tag_id WHERE pg.product_id = p.id AND t.code = ?)")
        args.append(tag)
    for col, n in (("plants", plants), ("spikes", spikes)):
        if n is not None:
            where.append(f"EXISTS (SELECT 1 FROM product_totals t WHERE t.product_id = p.id AND t.{col} = ?)")
            args.append(n)
    if price_min is not None:
        where.append("p.retail_price >= ?"); args.append(price_min)
    if price_max is not None:
        where.append("p.retail_price <= ?"); args.append(price_max)
    frm = ("FROM product p JOIN collection c ON c.id = p.collection_id"
           " LEFT JOIN category s  ON s.kind = 'style'    AND s.code  = p.style"
           " LEFT JOIN category pt ON pt.kind = 'pot_type' AND pt.code = p.pot_type"
           " WHERE " + " AND ".join(where))
    total = conn.execute("SELECT COUNT(*) " + frm, args).fetchone()[0]
    rows = conn.execute(
        "SELECT p.id, p.code, p.retail_price, p.hidden, s.name AS style_name, pt.name AS pot_name,"
        f" (SELECT ph.photo_code FROM photo ph WHERE ph.product_id = p.id AND {SHAREABLE}"
        "  ORDER BY ph.photo_no LIMIT 1) AS photo " + frm +
        f" ORDER BY {SORTS.get(sort, SORTS[''])} LIMIT ? OFFSET ?", args + [PAGE_SIZE, (max(page, 1) - 1) * PAGE_SIZE]).fetchall()
    flowers = _flowers_by_product(conn, [r["id"] for r in rows])
    items = [{"id": r["id"], "code": r["code"], "photo": None if r["hidden"] else r["photo"],
              "hidden": bool(r["hidden"]), "price": vnd(r["retail_price"]),
              "name": display_name(r["style_name"], flowers[r["id"]], r["pot_name"])} for r in rows]
    return items, total


def detail(conn, product_id):
    """One product for the detail page, or None if unknown or hidden."""
    r = conn.execute(
        "SELECT p.id, p.code, p.retail_price, p.wholesale_price, p.note, c.price_visibility,"
        " s.name AS style_name, pt.name AS pot_name"
        " FROM product p JOIN collection c ON c.id = p.collection_id"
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
    name = display_name(r["style_name"], flowers, r["pot_name"])
    price = vnd(r["retail_price"])
    f = facts(conn, [product_id])[product_id]
    text = settings.caption(settings.get(conn, "caption_template"),
                            caption_values(f, show_wholesale=r["price_visibility"] == "all"))
    return {"id": r["id"], "code": r["code"], "name": name, "price": price, "note": r["note"],
            "wholesale": vnd(r["wholesale_price"]) if r["price_visibility"] == "all" else None,
            "flowers": [{"token": flower_token(c, s), "spikes": s, "plants": p} for c, s, p in flowers],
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
    return {"styles": cat("style"), "pot_types": cat("pot_type"), "flowers": flowers, "tags": tags}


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
        "SELECT p.id, p.code, p.style, p.pot_type, p.retail_price, p.wholesale_price, p.note, p.hidden, p.updated_at,"
        " s.name AS style_name, pt.name AS pot_name"
        " FROM product p LEFT JOIN category s  ON s.kind = 'style'    AND s.code  = p.style"
        " LEFT JOIN category pt ON pt.kind = 'pot_type' AND pt.code = p.pot_type WHERE p.id = ?",
        (product_id,)).fetchone()
    if r is None:
        return None
    flowers = _flowers_by_product(conn, [product_id])[product_id]
    cfg = layout.defaults(conn)
    photos = [{"id": x["id"], "code": x["photo_code"], "no": x["photo_no"], "internal": x["internal"] == 1,
               "old_filename": x["old_filename"], "position": x["pos"] or cfg["corner"], "logo": x["own_logo"] or cfg["mode"],
               "logo_pos": x["own_lpos"] or cfg["position"]} for x in conn.execute(
        "SELECT ph.id, ph.photo_code, ph.photo_no, ph.old_filename, ph.stamp_position AS pos,"
        " ph.logo AS own_logo, ph.logo_position AS own_lpos,"
        " (COALESCE(ph.shareable, c.default_shareable) = 0) AS internal FROM photo ph"
        " JOIN product p ON p.id = ph.product_id JOIN collection c ON c.id = p.collection_id"
        " WHERE ph.product_id = ? ORDER BY ph.photo_no", (product_id,))]
    return {"id": r["id"], "code": r["code"], "style": r["style"], "style_name": r["style_name"],
            "pot_type": r["pot_type"] or "", "pot_name": r["pot_name"], "retail": r["retail_price"], "wholesale": r["wholesale_price"],
            "note": r["note"] or "", "hidden": bool(r["hidden"]), "version": r["updated_at"] or "", "tags": [c for c, _ in db.product_tags(conn, product_id)],
            "name": display_name(r["style_name"], flowers, r["pot_name"]),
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
        "SELECT p.*, s.name AS style_name, pt.name AS pot_name, c.price_visibility"
        " FROM product p JOIN collection c ON c.id = p.collection_id"
        " LEFT JOIN category s  ON s.kind = 'style'    AND s.code  = p.style"
        " LEFT JOIN category pt ON pt.kind = 'pot_type' AND pt.code = p.pot_type"
        f" WHERE p.id IN ({q})", ids)}
    flowers = _flowers_by_product(conn, ids)
    photos = defaultdict(list)
    for ph in conn.execute(
            "SELECT ph.*, (COALESCE(ph.shareable, c.default_shareable) = 0) AS internal FROM photo ph"
            " JOIN product p ON p.id = ph.product_id JOIN collection c ON c.id = p.collection_id"
            f" WHERE ph.product_id IN ({q}) ORDER BY ph.photo_no", ids):
        photos[ph["product_id"]].append({"code": ph["photo_code"], "no": ph["photo_no"], "internal": bool(ph["internal"]),
                                         "stamped_path": ph["stamped_path"], "thumb_path": ph["thumb_path"],
                                         "width": ph["width_px"], "height": ph["height_px"]})
    out = {}
    for i in ids:
        r = rows.get(i)
        if r is None:
            continue
        fl = flowers[i]
        out[i] = {"row": r, "flowers": fl, "photos": photos[i],
                  "name": display_name(r["style_name"], fl, r["pot_name"]),
                  "plants": sum(p for _, _, p in fl), "spikes": sum(s * p for _, s, p in fl)}
    return out


def caption_values(f, *, show_price=True, show_wholesale=False):
    """Values for settings.caption() from one facts() entry."""
    r = f["row"]
    return {"code": r["code"], "name": f["name"],
            "price": vnd(r["retail_price"]) if show_price else "Liên hệ",
            "wholesale": vnd(r["wholesale_price"]) if show_wholesale and r["wholesale_price"] is not None else "",
            "flowers": ", ".join(f"{flower_token(c, s)} ×{p}" for c, s, p in f["flowers"]),
            "plants": f["plants"], "spikes": f["spikes"], "style": r["style_name"] or "",
            "pot": r["pot_name"] or "", "note": r["note"] or ""}
