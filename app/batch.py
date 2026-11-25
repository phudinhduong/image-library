"""Several products at once: photos + captions to send in one go (the "Gửi loạt" page and the API)."""
import io
import zipfile
from datetime import datetime
from pathlib import Path

from app import search, settings

MAX_ITEMS = 100


def parse_ids(text):
    """'3,1,3,x,2' -> [3, 1, 2]: integers, duplicates dropped, order kept, at most MAX_ITEMS."""
    out = []
    for part in str(text or "").replace(" ", ",").split(","):
        if part.strip().isdigit() and len(part.strip()) <= 9 and int(part) not in out:
            out.append(int(part))
    return out[:MAX_ITEMS]


def ids_for_codes(conn, codes):
    """Product codes (or numeric ids) -> ids, in the order given. Unknown ones are returned separately."""
    ids, unknown = [], []
    for ref in [c.strip() for c in str(codes or "").split(",") if c.strip()][:MAX_ITEMS]:
        row = conn.execute("SELECT id FROM product WHERE code = ? COLLATE NOCASE OR (? NOT GLOB '*[^0-9]*' AND id = ?)",
                           (ref, ref, ref)).fetchone()         # codes contain a lower-case "-2v", so match without case
        if row is None:                                        # an old-style code from before the renumbering
            row = conn.execute("SELECT product_id FROM product_alias WHERE old_code = ? COLLATE NOCASE", (ref,)).fetchone()
        if row and row[0] not in ids:
            ids.append(row[0])
        elif not row:
            unknown.append(ref)
    return ids, unknown


def collect(conn, ids, *, all_photos=False, include_internal=False, include_hidden=False):
    """Returns (items, skipped_ids). Each item: id, code, name, caption, photos (facts photo dicts).
    Without all_photos only the main (first sendable) photo of each product is taken."""
    template = settings.get(conn, "caption_template")
    facts = search.facts(conn, ids)
    items, skipped = [], []
    for i in ids:
        f = facts.get(i)
        if f is None or (f["row"]["hidden"] and not include_hidden):
            skipped.append(i)
            continue
        photos = [p for p in f["photos"] if include_internal or not p["internal"]]
        items.append({"id": i, "code": f["row"]["code"], "name": f["name"], "hidden": bool(f["row"]["hidden"]),
                      "caption": settings.caption(template, search.caption_values(f)),
                      "photos": photos if all_photos else photos[:1], "photo_count": len(photos)})
    return items, skipped


def combined_text(items):
    return "\n\n".join(it["caption"] for it in items)


def zip_bytes(items, photos_root):
    """A zip with every chosen photo (the stamped version) and mo-ta.txt with all captions."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for it in items:
            for p in it["photos"]:
                path = Path(photos_root) / p["stamped_path"]
                if path.is_file():
                    z.write(path, f"{p['code']}.jpg", compress_type=zipfile.ZIP_STORED)   # JPEG: already compressed
        z.writestr("mo-ta.txt", combined_text(items) + "\n", compress_type=zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def zip_name():
    return f"gui-loat-{datetime.now():%Y%m%d-%H%M}.zip"
