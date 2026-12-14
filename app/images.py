"""Photo pipeline: normalize, stamp the product code, thumbnail, fingerprint, store.

Rules (size, quality, code on/off ...) come from the product's `collection` row, where the logo and code go from app/layout.py,
so another photo set with other rules needs no code change.
"""
from datetime import datetime
import hashlib
import json
import io
import shutil
import sqlite3
from pathlib import Path, PurePosixPath

from PIL import Image, ImageChops, ImageCms, ImageOps, ImageStat

from app import layout, settings
from app.db import transaction

try:                                    # HEIC/HEIF (iPhone). Optional: without it .heic files fail to open.
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:                     # pragma: no cover
    pass

THUMB_PX = 400
_SRGB = ImageCms.createProfile("sRGB")


# --- normalize ---------------------------------------------------------------

def normalize(img):
    """Apply EXIF rotation, convert to sRGB, flatten transparency. Returns a new RGB image."""
    img = ImageOps.exif_transpose(img)
    icc = img.info.get("icc_profile")
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        flat = Image.new("RGB", img.size, "white")
        flat.paste(img, mask=img.getchannel("A"))
        return flat
    if icc:
        try:
            src = ImageCms.ImageCmsProfile(io.BytesIO(icc))
            return ImageCms.profileToProfile(img, src, _SRGB, outputMode="RGB")
        except (ImageCms.PyCMSError, OSError):
            pass                                    # broken profile: fall through to a plain convert
    return img.convert("RGB")


def resize_long_edge(img, long_edge):
    """Downscale so the longer side is `long_edge`; never upscale."""
    scale = long_edge / max(img.size)
    if scale >= 1:
        return img
    return img.resize((round(img.width * scale), round(img.height * scale)), Image.LANCZOS)


# --- logo --------------------------------------------------------------------

LOGO_REL = "_assets/logo.png"                      # under the photos folder, so Drive backs it up with the photos
LOGO_MODES, LOGO_POSITIONS = settings.LOGO_MODES, settings.LOGO_POSITIONS
_logo_cache = {}


def prepare_logo(im):
    """Any logo picture -> RGBA, trimmed to its drawing, at most 1200 px wide.
    A picture without transparency is assumed to have a white background, which becomes transparent."""
    im = ImageOps.exif_transpose(im).convert("RGBA")
    alpha = im.getchannel("A")
    if alpha.getextrema()[0] >= 250:               # no real transparency
        r, g, b = im.convert("RGB").split()
        ink = ImageChops.invert(ImageChops.darker(ImageChops.darker(r, g), b))      # 0 on white, high on ink
        alpha = ink.point(lambda v: 0 if v < 12 else min(255, int((v - 12) * 255 / 200)))
        im.putalpha(alpha)
    solid = alpha.point(lambda v: 255 if v > 200 else 0)
    if solid.getbbox() is None:
        raise ValueError("Ảnh logo trống hoặc toàn màu nền")
    stat = ImageStat.Stat(im.convert("RGB"), mask=solid)
    if max(stat.stddev) < 22:                       # a one-colour logo: use that colour everywhere (no light edge halo)
        im.paste(tuple(round(m) for m in stat.mean), (0, 0, im.width, im.height))
        im.putalpha(alpha)
    box = alpha.point(lambda v: 255 if v > 8 else 0).getbbox()
    im = im.crop(box)
    if min(im.size) < 20:
        raise ValueError("Logo quá nhỏ (cần ít nhất 20 điểm ảnh mỗi chiều)")
    if im.width > 1200:
        im = im.resize((1200, round(im.height * 1200 / im.width)), Image.LANCZOS)
    return im


def logo_file(root):
    return Path(root) / LOGO_REL


def _trash_logo(root):
    f = logo_file(root)
    if f.exists():
        dest = Path(root) / "_trash" / "_assets" / f"logo-{datetime.now():%Y%m%d-%H%M%S}.png"
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(f), str(dest))
        _logo_cache.clear()


def save_logo(root, src):
    """Store the logo from an uploaded file (the previous one is kept in _trash). Returns its size."""
    with Image.open(src) as im:
        im.load()
        logo = prepare_logo(im)
    _trash_logo(root)
    f = logo_file(root)
    f.parent.mkdir(parents=True, exist_ok=True)
    logo.save(f, "PNG", optimize=True)
    return logo.size


def remove_logo(root):
    _trash_logo(root)


def _load_logo(root):
    f = logo_file(root)
    try:
        key = (str(f), f.stat().st_mtime_ns)
    except OSError:
        return None
    if key not in _logo_cache:
        _logo_cache.clear()
        with Image.open(f) as im:
            im.load()
            _logo_cache[key] = im.convert("RGBA")
    return _logo_cache[key]


def look(conn, root, mode=None, slot=None, corner=None):
    """Everything needed to draw one photo: the shop layout, the logo image (None = no file) and the photo's own
    choices. None for a choice means follow the layout; a missing logo file never breaks storing a photo."""
    return {"layout": layout.load(conn), "logo": _load_logo(root), "mode": mode, "slot": slot, "corner": corner}


def _choice_look(conn, root, cfg, corner, mode, slot):
    """look() for a photo's resolved choices: a choice equal to the default means "follow the layout exactly"
    (the layout position may lie between two slots; only an explicit other slot or corner overrides it)."""
    return look(conn, root, mode=mode, slot=None if slot == cfg["position"] else slot,
                corner=None if corner == cfg["corner"] else corner)


def _compose(img, code, rules, look):
    """Base picture -> the sendable picture (logo, then the code)."""
    return layout.render(img, code, look["layout"], look["logo"], enabled=bool(rules["stamp_enabled"]),
                         mode=look["mode"], slot=look["slot"], corner=look["corner"])


# --- fingerprints ------------------------------------------------------------

def dhash(img, size=8):
    """64-bit difference hash as 16 hex chars. Near-duplicates differ in few bits (see hamming)."""
    g = ImageOps.exif_transpose(img).convert("L").resize((size + 1, size), Image.LANCZOS)
    px = g.tobytes()                                # mode L: one byte per pixel
    bits = 0
    for row in range(size):
        for col in range(size):
            bits = (bits << 1) | (px[row * (size + 1) + col] > px[row * (size + 1) + col + 1])
    return f"{bits:0{size * size // 4}x}"


def hamming(a, b):
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# --- one photo end to end ----------------------------------------------------

POSITIONS = ("bottom_right", "bottom_left", "top_right", "top_left")


def process_photo(src, code, photo_no, rules, root, look=None):
    """Copy the original, write the stamped version and a thumbnail under `root`.

    rules: any mapping with the collection columns (sqlite3.Row works).
    look: from look() (layout, logo image, this photo's own choices); None = default layout without a logo.
    Layout (flat): goc/<code>_<n>.<ext>, co_ma/<code>_<n>.jpg, thumb/<code>_<n>.jpg
    Returns the values for the `photo` table (paths are relative to root, posix style).
    If anything fails the files written so far are removed.
    """
    src, root = Path(src), Path(root)
    name = f"{code}_{photo_no}"
    paths = {"original_path": f"goc/{name}{src.suffix.lower()}",
             "stamped_path": f"co_ma/{name}.jpg", "thumb_path": f"thumb/{name}.jpg"}
    for rel in paths.values():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copyfile(src, root / paths["original_path"])         # original is never modified
        sha = sha256_file(src)
        with Image.open(src) as im:
            im.load()
            img = resize_long_edge(normalize(im), rules["long_edge_px"])
        phash = dhash(img)
        width, height = img.size
        out = _compose(img, code, rules, look or {"layout": layout.clean(None)[0], "logo": None, "mode": None, "slot": None, "corner": None})
        # no exif= argument and sRGB pixels: the saved JPEG carries no EXIF/GPS and no profile
        out.save(root / paths["stamped_path"], "JPEG", quality=rules["jpeg_quality"], optimize=True)
        thumb = img.copy()
        thumb.thumbnail((THUMB_PX, THUMB_PX), Image.LANCZOS)
        thumb.save(root / paths["thumb_path"], "JPEG", quality=80, optimize=True)
    except BaseException:
        for rel in paths.values():
            (root / rel).unlink(missing_ok=True)
        raise
    return {**paths, "sha256": sha, "phash": phash, "width_px": width, "height_px": height}


PHOTO_FILES = ("original_path", "stamped_path", "thumb_path")


def set_internal(conn, photo_id, internal):
    """Internal-only photo = not sendable and not postable. Unticked = back to the collection default.
    Does nothing when the state already matches, so unrelated flag values are never clobbered."""
    row = conn.execute("SELECT COALESCE(ph.shareable, c.default_shareable) AS s FROM photo ph"
                       " JOIN product p ON p.id = ph.product_id JOIN collection c ON c.id = p.collection_id"
                       " WHERE ph.id = ?", (photo_id,)).fetchone()
    if row is None or (row["s"] == 0) == bool(internal):
        return
    v = 0 if internal else None
    conn.execute("UPDATE photo SET shareable = ?, postable = ? WHERE id = ?", (v, v, photo_id))


def _renumber(conn, root, code, moves):
    """moves = {photo_id: new photo_no}. Renames the files and rewrites photo_no, photo_code and paths.
    Two phases (files out of the way, DB, files into place) so that swapping two numbers cannot collide."""
    root = Path(root)
    rows = {r["id"]: r for r in conn.execute(
        f"SELECT * FROM photo WHERE id IN ({','.join('?' * len(moves))})", list(moves))}
    plan = []
    for pid, no in moves.items():
        files = {}
        for col in PHOTO_FILES:
            old = rows[pid][col]
            if old:
                p = PurePosixPath(old)
                files[col] = (old, str(p.with_name(f"{code}_{no}{p.suffix}")))
        plan.append((pid, no, files))
    parked = []
    try:
        for _, _, files in plan:
            for old, _ in files.values():
                if (root / old).exists():
                    (root / old).rename(root / (old + ".moving"))
                    parked.append(old)
        with transaction(conn):
            for pid, _, _ in plan:                                      # free the unique numbers and codes first
                conn.execute("UPDATE photo SET photo_no = -id, photo_code = 'moving-' || id WHERE id = ?", (pid,))
            for pid, no, files in plan:
                conn.execute(
                    "UPDATE photo SET photo_no = ?, photo_code = ?, original_path = ?, stamped_path = ?, thumb_path = ?"
                    " WHERE id = ?", (no, f"{code}_{no}", *[files.get(c, (None, None))[1] for c in PHOTO_FILES], pid))
    except BaseException:
        for old in parked:
            (root / (old + ".moving")).rename(root / old)               # put everything back
        raise
    for _, _, files in plan:
        for old, new in files.values():
            if old in parked:
                (root / (old + ".moving")).replace(root / new)


def make_main(conn, root, photo_id):
    """Make this photo number 1 (the main photo). The photo that was number 1 takes its old number."""
    row = conn.execute("SELECT ph.product_id, ph.photo_no, p.code FROM photo ph JOIN product p ON p.id = ph.product_id"
                       " WHERE ph.id = ?", (photo_id,)).fetchone()
    if row is None:
        raise ValueError(f"unknown photo {photo_id}")
    if row["photo_no"] == 1:
        return
    moves = {photo_id: 1}
    first = conn.execute("SELECT id FROM photo WHERE product_id = ? AND photo_no = 1", (row["product_id"],)).fetchone()
    if first:
        moves[first["id"]] = row["photo_no"]
    _renumber(conn, root, row["code"], moves)


def delete_photo(conn, root, photo_id):
    """Remove a photo from the product. Files are moved to <root>/_trash/<photo_code>/, not erased."""
    row = conn.execute("SELECT * FROM photo WHERE id = ?", (photo_id,)).fetchone()
    if row is None:
        raise ValueError(f"unknown photo {photo_id}")
    root = Path(root)
    folder = root / "_trash" / row["photo_code"]
    if folder.exists():                                          # same code deleted before (numbers get reshuffled): keep both
        folder = root / "_trash" / f"{row['photo_code']}~{datetime.now():%Y%m%d-%H%M%S%f}"
    for col in PHOTO_FILES:
        rel = row[col]
        if rel and (root / rel).exists():
            dest = folder / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(root / rel), str(dest))
    conn.execute("DELETE FROM photo WHERE id = ?", (photo_id,))


def delete_product(conn, root, product_id):
    """Remove a HIDDEN product for good. Its photos go to _trash like any deleted photo; the code stays used up
    (group_counter is never lowered). Its change history goes with it."""
    row = conn.execute("SELECT hidden FROM product WHERE id = ?", (product_id,)).fetchone()
    if row is None:
        raise ValueError("Không tìm thấy mẫu")
    if not row["hidden"]:
        raise ValueError("Chỉ xóa được mẫu đã ẩn")
    with transaction(conn):
        for (pid,) in conn.execute("SELECT id FROM photo WHERE product_id = ?", (product_id,)).fetchall():
            delete_photo(conn, root, pid)
        conn.execute("UPDATE product SET pot_product_id = NULL WHERE pot_product_id = ?", (product_id,))
        for t in ("product_flower", "product_tag", "quick_entry", "product_alias", "product_extra", "change_log", "pot_item"):
            conn.execute(f"DELETE FROM {t} WHERE product_id = ?", (product_id,))
        conn.execute("DELETE FROM product WHERE id = ?", (product_id,))


TRASH_DAYS = 30


def _trash_folder(root, name):
    """The trash folder called `name`, or None (also for names trying to leave _trash)."""
    d = Path(root) / "_trash" / name
    ok = name and "/" not in name and "\\" not in name and not name.startswith("_") and d.is_dir()
    return d if ok else None


def trash_list(root):
    """Deleted photos, newest first: name (folder), photo_code, deleted (datetime), has_thumb."""
    t = Path(root) / "_trash"
    out = []
    for d in (t.iterdir() if t.is_dir() else []):
        if d.is_dir() and not d.name.startswith("_"):
            out.append({"name": d.name, "photo_code": d.name.split("~")[0],
                        "deleted": datetime.fromtimestamp(d.stat().st_mtime), "has_thumb": any(d.glob("thumb/*.jpg"))})
    return sorted(out, key=lambda x: x["deleted"], reverse=True)


def trash_thumb(root, name):
    d = _trash_folder(root, name)
    return next(d.glob("thumb/*.jpg"), None) if d else None


def trash_photo(root, name):
    """The full-size sendable picture of a trashed photo (for a closer look before restoring), or None."""
    d = _trash_folder(root, name)
    return (next(d.glob("co_ma/*.jpg"), None) or next(d.glob("thumb/*.jpg"), None)) if d else None


def restore_from_trash(conn, root, name):
    """Draw the deleted photo again from its original and attach it to its product with a new number. Returns the new photo code."""
    d = _trash_folder(root, name)
    orig = next(d.glob("goc/*"), None) if d else None
    if orig is None:
        raise ValueError("Không tìm thấy file gốc của ảnh này")
    old = name.split("~")[0].rsplit("_", 1)[0]
    product = conn.execute("SELECT id FROM product WHERE code = ? UNION SELECT product_id FROM product_alias WHERE old_code = ?",
                           (old, old)).fetchone()
    if product is None:
        raise ValueError("Mẫu của ảnh này không còn trong kho")
    code = add_photo(conn, product["id"], orig, root)
    shutil.rmtree(d)
    return code


def purge_trash(root, days=TRASH_DAYS):
    """Erase for good the trash folders last touched more than `days` days ago. Returns how many."""
    limit = datetime.now().timestamp() - days * 86400
    n = 0
    for it in trash_list(root):
        if it["deleted"].timestamp() < limit:
            shutil.rmtree(Path(root) / "_trash" / it["name"])
            n += 1
    return n


def restyle(conn, root, photo_id, *, stamp_position=None, logo=None, logo_position=None, force=False):
    """Write the sendable picture again from the untouched original with other choices.
    None keeps the photo's current choice. Returns False (and touches nothing) when nothing would change,
    unless force=True (used after the defaults changed). A choice equal to the default is stored as NULL."""
    if stamp_position not in (None, *POSITIONS):
        raise ValueError(f"bad stamp position {stamp_position!r}")
    if logo not in (None, *LOGO_MODES):
        raise ValueError(f"bad logo mode {logo!r}")
    if logo_position not in (None, *LOGO_POSITIONS):
        raise ValueError(f"bad logo position {logo_position!r}")
    row = conn.execute("SELECT ph.original_path, ph.stamped_path, ph.layout AS own_layout, ph.stamp_position AS own_stamp, ph.logo AS own_logo,"
                       " ph.logo_position AS own_lpos, p.code, c.* FROM photo ph"
                       " JOIN product p ON p.id = ph.product_id JOIN collection c ON c.id = p.collection_id"
                       " WHERE ph.id = ?", (photo_id,)).fetchone()
    if row is None:
        raise ValueError(f"unknown photo {photo_id}")
    cfg = layout.defaults(conn)
    cur = (row["own_stamp"] or cfg["corner"], row["own_logo"] or cfg["mode"], row["own_lpos"] or cfg["position"])
    new = (stamp_position or cur[0], logo or cur[1], logo_position or cur[2])
    if new == cur and not force:
        return False                                            # already like that: leave the file alone
    root = Path(root)
    with Image.open(root / row["original_path"]) as im:
        im.load()
        img = resize_long_edge(normalize(im), row["long_edge_px"])
    look_ = _choice_look(conn, root, cfg, *new)
    if row["own_layout"]:                                       # a layout made for this photo replaces the shop layout and the corner choices
        look_ = {**look_, "layout": layout.clean(json.loads(row["own_layout"]))[0], "mode": None, "slot": None, "corner": None}
    out = _compose(img, row["code"], row, look_)
    out.save(root / row["stamped_path"], "JPEG", quality=row["jpeg_quality"], optimize=True)
    conn.execute("UPDATE photo SET stamp_position = ?, logo = ?, logo_position = ?, width_px = ?, height_px = ? WHERE id = ?",
                 (None if new[0] == cfg["corner"] else new[0], None if new[1] == cfg["mode"] else new[1],
                  None if new[2] == cfg["position"] else new[2], *img.size, photo_id))
    return True


def set_layout(conn, root, photo_id, lay):
    """Give one photo its own logo and code layout (a dict from the editor), or None to follow the shop layout again.
    The picture is drawn again. A layout equal to the shop's is stored as "follow the shop"."""
    row = conn.execute("SELECT manual_stamp FROM photo WHERE id = ?", (photo_id,)).fetchone()
    if row is None:
        raise ValueError(f"unknown photo {photo_id}")
    if row["manual_stamp"]:
        raise ValueError("Ảnh này đã được ghi mã bằng tay nên không vẽ lại được")
    if lay is not None:
        lay, errors = layout.clean(lay)
        if errors:
            raise ValueError("; ".join(errors))
        if lay == layout.load(conn):
            lay = None
    conn.execute("UPDATE photo SET layout = ? WHERE id = ?", (json.dumps(lay) if lay else None, photo_id))
    restyle(conn, root, photo_id, force=True)


def photo_base(conn, root, photo_id, long_edge=900):
    """The photo without logo and code (from the untouched original), for the layout editor."""
    row = conn.execute("SELECT original_path FROM photo WHERE id = ?", (photo_id,)).fetchone()
    with Image.open(Path(root) / row["original_path"]) as im:
        im.load()
        return resize_long_edge(normalize(im), long_edge)


def restamp(conn, root, photo_id, position):
    """Move the code to another corner (see restyle)."""
    if position not in POSITIONS:
        raise ValueError(f"bad stamp position {position!r}")
    return restyle(conn, root, photo_id, stamp_position=position)


def fingerprint(path):
    """(sha256, dHash) of an image file, for duplicate checks before it is stored."""
    with Image.open(path) as im:
        im.load()
        return sha256_file(path), dhash(resize_long_edge(normalize(im), 1600))


def find_duplicates(conn, sha256, phash, threshold=6, limit=3):
    """Stored photos that are the same file or look the same (dHash distance <= threshold),
    closest first: [{photo, product_id, product, hidden, exact, distance}]."""
    found = []
    for r in conn.execute("SELECT ph.photo_code, ph.product_id, ph.phash, ph.sha256, p.code, p.hidden"
                          " FROM photo ph JOIN product p ON p.id = ph.product_id WHERE ph.phash IS NOT NULL"):
        exact = r["sha256"] == sha256
        d = 0 if exact else hamming(phash, r["phash"])
        if exact or d <= threshold:
            found.append({"photo": r["photo_code"], "product_id": r["product_id"], "product": r["code"],
                          "hidden": bool(r["hidden"]), "exact": exact, "distance": d})
    return sorted(found, key=lambda m: (m["distance"], m["photo"]))[:limit]


def add_photo(conn, product_id, src, root, *, photo_no=None, shareable=None, postable=None,
              old_filename=None, note=None, stamp_position=None, logo=None, logo_position=None):
    """Store a photo for a product and insert its `photo` row. Returns photo_code.
    stamp_position: one of POSITIONS; logo: one of LOGO_MODES; logo_position: one of LOGO_POSITIONS.
    None for any of them means the default."""
    row = conn.execute("SELECT p.code, c.* FROM product p JOIN collection c ON c.id = p.collection_id"
                       " WHERE p.id = ?", (product_id,)).fetchone()
    if row is None:
        raise ValueError(f"unknown product {product_id}")
    if photo_no is None:
        # take the number in one statement before writing files: two saves at once must never share a number (and files)
        photo_no = conn.execute("UPDATE product SET photo_seq = MAX(photo_seq, COALESCE((SELECT MAX(photo_no) FROM photo"
                                " WHERE product_id = product.id), 0)) + 1 WHERE id = ? RETURNING photo_seq", (product_id,)).fetchone()[0]
    elif conn.execute("SELECT 1 FROM photo WHERE product_id = ? AND photo_no = ?",
                      (product_id, photo_no)).fetchone():
        raise ValueError(f"photo {photo_no} already exists for this product")   # do not overwrite files
    cfg = layout.defaults(conn)
    if stamp_position == cfg["corner"]:
        stamp_position = None                                   # same as the default: follow the default
    elif stamp_position is not None and stamp_position not in POSITIONS:
        raise ValueError(f"bad stamp position {stamp_position!r}")
    if logo is not None and logo not in LOGO_MODES:
        raise ValueError(f"bad logo mode {logo!r}")
    if logo_position is not None and logo_position not in LOGO_POSITIONS:
        raise ValueError(f"bad logo position {logo_position!r}")
    spec = _choice_look(conn, root, cfg, stamp_position or cfg["corner"], logo or cfg["mode"], logo_position or cfg["position"])
    logo = None if logo == cfg["mode"] else logo                 # same as the default: follow the default
    logo_position = None if logo_position == cfg["position"] else logo_position
    info = process_photo(src, row["code"], photo_no, row, root, look=spec)
    photo_code = f"{row['code']}_{photo_no}"
    try:
        conn.execute(
            "INSERT INTO photo (photo_code, product_id, photo_no, original_path, stamped_path, thumb_path,"
            " old_filename, phash, sha256, width_px, height_px, shareable, postable, note, stamp_position,"
            " logo, logo_position) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (photo_code, product_id, photo_no, info["original_path"], info["stamped_path"], info["thumb_path"],
             old_filename or Path(src).name, info["phash"], info["sha256"], info["width_px"], info["height_px"],
             shareable, postable, note, stamp_position, logo, logo_position))
        conn.execute("UPDATE product SET photo_seq = MAX(photo_seq, ?) WHERE id = ?", (photo_no, product_id))
    except sqlite3.Error:
        for rel in (info["original_path"], info["stamped_path"], info["thumb_path"]):
            (Path(root) / rel).unlink(missing_ok=True)
        raise
    return photo_code
