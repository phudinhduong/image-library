"""Loose photos (/anh-roi): pictures that belong to no product, e.g. for ads and posts. They get the shop logo and an
optional free text (drawn like the product code), and are kept under <photos>/_roi/ so Drive backs them up.

All loose photos follow one common look (setting loose_layout, default the shop layout, and loose_text); a photo may
have its own layout and text instead (columns layout/text, layout NULL = follow the common look).
"""
import io
import json
import shutil
import unicodedata
import zipfile
from datetime import datetime
from pathlib import Path

from PIL import Image

from app import images, layout, settings
from app.db import transaction

DIR = "_roi"
TEXT_MAX = 60


def clean_text(text):
    """Free text from the form -> (text, errors). Vietnamese typed on a phone may come decomposed: NFC joins the marks."""
    text = " ".join(unicodedata.normalize("NFC", text or "").split())
    return text, ([f"Chữ trên ảnh tối đa {TEXT_MAX} ký tự"] if len(text) > TEXT_MAX else [])


def common(conn):
    """(layout, text) every loose photo without its own look follows."""
    try:
        raw = json.loads(settings.get(conn, "loose_layout") or "null")
    except ValueError:
        raw = None
    lay, errors = layout.clean(raw)
    return (layout.load(conn) if raw is None or errors else lay), settings.get(conn, "loose_text")


def look(conn, row):
    """(layout, text) a photo is drawn with; row None = the common look."""
    if row is not None and row["layout"]:
        return layout.clean(json.loads(row["layout"]))[0], row["text"] or ""
    return common(conn)


def _check(raw_layout, text):
    lay, errors = layout.clean(raw_layout)
    text, terr = clean_text(text)
    return lay, text, errors + terr


def draw(conn, root, base, lay, text):
    """The picture with the logo and the text (no text = logo only)."""
    return images._compose(base, text, {"stamp_enabled": bool(text)},
                           {"layout": lay, "logo": images._load_logo(root), "mode": None, "slot": None, "corner": None})


def _rules(conn):
    return conn.execute("SELECT long_edge_px, jpeg_quality FROM collection WHERE code = 'lan'").fetchone()


def _open_base(path, long_edge):
    with Image.open(path) as im:
        im.load()
        return images.resize_long_edge(images.normalize(im), long_edge)


def get(conn, photo_id):
    return conn.execute("SELECT * FROM loose_photo WHERE id = ?", (photo_id,)).fetchone()


def all_photos(conn):
    return conn.execute("SELECT * FROM loose_photo ORDER BY id DESC").fetchall()     # ponytail: no paging, add when hundreds pile up


def base(conn, root, photo_id, long_edge=900):
    """The photo without logo and text, for the editor. photo_id 0 (the common look): the newest loose photo, or None."""
    row = get(conn, photo_id) if photo_id else conn.execute("SELECT * FROM loose_photo ORDER BY id DESC LIMIT 1").fetchone()
    return _open_base(Path(root) / row["original_path"], long_edge) if row else None


def redraw(conn, root, photo_id):
    """Write the picture and its thumbnail again from the untouched original."""
    row, root = get(conn, photo_id), Path(root)
    rules = _rules(conn)
    out = draw(conn, root, _open_base(root / row["original_path"], rules["long_edge_px"]), *look(conn, row))
    out.save(root / row["stamped_path"], "JPEG", quality=rules["jpeg_quality"], optimize=True)
    out.thumbnail((images.THUMB_PX, images.THUMB_PX), Image.LANCZOS)            # the list shows the finished picture
    out.save(root / row["thumb_path"], "JPEG", quality=80, optimize=True)


def add(conn, root, src, name):
    """Store one uploaded picture and draw it with the common look. Returns its id."""
    src, root = Path(src), Path(root)
    with transaction(conn):
        pid = conn.execute("INSERT INTO loose_photo (name) VALUES (?)", (name,)).lastrowid
        paths = {"original_path": f"{DIR}/goc/{pid}{src.suffix.lower()}", "stamped_path": f"{DIR}/co_ma/{pid}.jpg",
                 "thumb_path": f"{DIR}/thumb/{pid}.jpg"}
        try:
            for rel in paths.values():
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, root / paths["original_path"])            # the original is never modified
            with Image.open(src) as im:
                size = images.normalize(im).size
            conn.execute("UPDATE loose_photo SET original_path = ?, stamped_path = ?, thumb_path = ?, width_px = ?, height_px = ?"
                         " WHERE id = ?", (*paths.values(), *size, pid))
            redraw(conn, root, pid)
        except BaseException:
            for rel in paths.values():
                (root / rel).unlink(missing_ok=True)
            raise
    return pid


def save_common(conn, root, raw_layout, text):
    """Store the common look and redraw every photo that follows it. Returns the error list (empty = saved)."""
    lay, text, errors = _check(raw_layout, text)
    if errors:
        return errors
    settings.put(conn, "loose_layout", json.dumps(lay, separators=(",", ":")))
    settings.put(conn, "loose_text", text)
    redraw_following(conn, root)
    return []


def reset_common(conn, root):
    """The common look follows the shop layout again, with no text."""
    conn.execute("DELETE FROM setting WHERE key IN ('loose_layout', 'loose_text')")
    redraw_following(conn, root)


def redraw_following(conn, root):
    # ponytail: drawn inside the request (~0.5 s a photo); move to the rerender job if the list gets long
    for (pid,) in conn.execute("SELECT id FROM loose_photo WHERE layout IS NULL").fetchall():
        redraw(conn, root, pid)


def set_own(conn, root, photo_id, raw_layout, text):
    """Give one photo its own layout and text (raw_layout None = follow the common look again). Returns errors."""
    if raw_layout is None:
        conn.execute("UPDATE loose_photo SET layout = NULL, text = NULL WHERE id = ?", (photo_id,))
    else:
        lay, text, errors = _check(raw_layout, text)
        if errors:
            return errors
        conn.execute("UPDATE loose_photo SET layout = ?, text = ? WHERE id = ?", (json.dumps(lay), text, photo_id))
    redraw(conn, root, photo_id)
    return []


def delete(conn, root, photo_id):
    """Move the files to <root>/_trash/roi-<id>/ (the trash page lists and restores them) and drop the row."""
    row, root = get(conn, photo_id), Path(root)
    if row is None:
        return
    for col in images.PHOTO_FILES:
        rel = row[col]
        if rel and (root / rel).exists():
            dest = root / "_trash" / f"roi-{photo_id}" / Path(rel).relative_to(DIR)
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(root / rel), str(dest))
    conn.execute("DELETE FROM loose_photo WHERE id = ?", (photo_id,))


def is_trash_name(name):
    return name.split("~")[0].startswith("roi-")


def restore(conn, root, name):
    """Bring a trashed loose photo back (a new id, drawn with the common look). Returns the new id."""
    d = images._trash_folder(root, name)
    orig = next(d.glob("goc/*"), None) if d else None
    if orig is None:
        raise ValueError("Không tìm thấy file gốc của ảnh này")
    pid = add(conn, root, orig, orig.name)
    shutil.rmtree(d)
    return pid


def zip_bytes(conn, root, ids=None):
    """The finished pictures (all, or the chosen ids) in one zip."""
    rows = [r for r in all_photos(conn) if not ids or r["id"] in ids]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for r in rows:
            path = Path(root) / r["stamped_path"]
            if path.is_file():
                z.write(path, f"{r['id']}-{Path(r['name']).stem}.jpg", compress_type=zipfile.ZIP_STORED)
    return buf.getvalue(), len(rows)


def zip_name():
    return f"anh-roi-{datetime.now():%Y%m%d-%H%M}.zip"
