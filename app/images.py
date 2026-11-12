"""Photo pipeline: normalize, stamp the product code, thumbnail, fingerprint, store.

Rules (size, stamp position, quality ...) come from the product's `collection` row,
so another photo set with other rules needs no code change.
"""
import hashlib
import io
import shutil
import sqlite3
from pathlib import Path, PurePosixPath

from PIL import Image, ImageCms, ImageDraw, ImageFont, ImageOps

from app.db import transaction

try:                                    # HEIC/HEIF (iPhone). Optional: without it .heic files fail to open.
    import pillow_heif
    pillow_heif.register_heif_opener()
except ImportError:                     # pragma: no cover
    pass

THUMB_PX = 400
FONT_DIRS = [Path(__file__).parent.parent / "assets" / "fonts", Path("C:/Windows/Fonts"),
             Path("/usr/share/fonts/truetype/dejavu"), Path("/Library/Fonts"), Path("/System/Library/Fonts/Supplemental")]
FONT_FILES = ["BeVietnamPro-Bold.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf", "segoeuib.ttf", "Arial Bold.ttf"]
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


# --- stamp -------------------------------------------------------------------

def _font(size):
    for d in FONT_DIRS:
        for name in FONT_FILES:
            if (d / name).exists():
                return ImageFont.truetype(str(d / name), size)
    return ImageFont.load_default(size)             # Pillow >= 10.1: scalable fallback


def stamp(img, text, *, position="bottom_right", font_pct=4.5, margin_pct=3.5):
    """White bold text with a dark outline. Text height ~ font_pct % of image height,
    margin = margin_pct % of the short side. Returns a new image.

    ponytail: places by rule only; it cannot see the logo. If a photo has the logo at the
    stamp corner, mark it manual_stamp and place the code by hand (or use another corner).
    """
    img = img.copy()
    draw = ImageDraw.Draw(img)
    size = max(12, round(img.height * font_pct / 100))
    margin = round(min(img.size) * margin_pct / 100)
    while True:
        font = _font(size)
        stroke = max(1, size // 12)
        l, t, r, b = draw.textbbox((0, 0), text, font=font, stroke_width=stroke)
        if r - l <= img.width - 2 * margin or size <= 12:
            break
        size = int(size * 0.9)                      # very long code on a narrow photo
    v, h = position.split("_")
    x = img.width - margin - r if h == "right" else margin - l
    y = img.height - margin - b if v == "bottom" else margin - t
    draw.text((x, y), text, font=font, fill="white", stroke_width=stroke, stroke_fill=(0, 0, 0))
    return img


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


def process_photo(src, code, photo_no, rules, root, position=None):
    """Copy the original, write the stamped version and a thumbnail under `root`.

    rules: any mapping with the collection columns (sqlite3.Row works).
    position: where to stamp this photo; None = rules["stamp_position"].
    Layout (flat): goc/<code>_<n>.<ext>, co_ma/<code>_<n>.jpg, thumb/<code>_<n>.jpg
    Returns the values for the `photo` table (paths are relative to root, posix style).
    """
    src, root = Path(src), Path(root)
    name = f"{code}_{photo_no}"
    paths = {"original_path": f"goc/{name}{src.suffix.lower()}",
             "stamped_path": f"co_ma/{name}.jpg", "thumb_path": f"thumb/{name}.jpg"}
    for rel in paths.values():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)

    shutil.copyfile(src, root / paths["original_path"])         # original is never modified
    sha = sha256_file(src)
    with Image.open(src) as im:
        im.load()
        img = resize_long_edge(normalize(im), rules["long_edge_px"])
    phash = dhash(img)
    width, height = img.size

    out = stamp(img, code, position=position or rules["stamp_position"], font_pct=rules["stamp_font_pct"],
                margin_pct=rules["stamp_margin_pct"]) if rules["stamp_enabled"] else img
    # no exif= argument and sRGB pixels: the saved JPEG carries no EXIF/GPS and no profile
    out.save(root / paths["stamped_path"], "JPEG", quality=rules["jpeg_quality"], optimize=True)
    thumb = img.copy()
    thumb.thumbnail((THUMB_PX, THUMB_PX), Image.LANCZOS)
    thumb.save(root / paths["thumb_path"], "JPEG", quality=80, optimize=True)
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
    for col in PHOTO_FILES:
        rel = row[col]
        if rel and (root / rel).exists():
            dest = root / "_trash" / row["photo_code"] / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(root / rel), str(dest))
    conn.execute("DELETE FROM photo WHERE id = ?", (photo_id,))


def restamp(conn, root, photo_id, position):
    """Write the stamped picture again with the code in another corner, from the untouched original."""
    if position not in POSITIONS:
        raise ValueError(f"bad stamp position {position!r}")
    row = conn.execute("SELECT ph.original_path, ph.stamped_path, ph.stamp_position AS photo_position, p.code, c.*"
                       " FROM photo ph"
                       " JOIN product p ON p.id = ph.product_id JOIN collection c ON c.id = p.collection_id"
                       " WHERE ph.id = ?", (photo_id,)).fetchone()
    if row is None:
        raise ValueError(f"unknown photo {photo_id}")
    if position == (row["photo_position"] or row["stamp_position"]):
        return False                                            # already there: leave the file alone
    root = Path(root)
    with Image.open(root / row["original_path"]) as im:
        im.load()
        img = resize_long_edge(normalize(im), row["long_edge_px"])
    out = stamp(img, row["code"], position=position, font_pct=row["stamp_font_pct"],
                margin_pct=row["stamp_margin_pct"]) if row["stamp_enabled"] else img
    out.save(root / row["stamped_path"], "JPEG", quality=row["jpeg_quality"], optimize=True)
    conn.execute("UPDATE photo SET stamp_position = ? WHERE id = ?",
                 (None if position == row["stamp_position"] else position, photo_id))
    return True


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
              old_filename=None, note=None, stamp_position=None):
    """Store a photo for a product and insert its `photo` row. Returns photo_code.
    stamp_position: one of POSITIONS, or None for the collection default."""
    row = conn.execute("SELECT p.code, c.* FROM product p JOIN collection c ON c.id = p.collection_id"
                       " WHERE p.id = ?", (product_id,)).fetchone()
    if row is None:
        raise ValueError(f"unknown product {product_id}")
    if photo_no is None:
        photo_no = conn.execute("SELECT COALESCE(MAX(photo_no), 0) + 1 FROM photo WHERE product_id = ?",
                                (product_id,)).fetchone()[0]
    elif conn.execute("SELECT 1 FROM photo WHERE product_id = ? AND photo_no = ?",
                      (product_id, photo_no)).fetchone():
        raise ValueError(f"photo {photo_no} already exists for this product")   # do not overwrite files
    if stamp_position == row["stamp_position"]:
        stamp_position = None                                   # same as the default: follow the default
    elif stamp_position is not None and stamp_position not in POSITIONS:
        raise ValueError(f"bad stamp position {stamp_position!r}")
    info = process_photo(src, row["code"], photo_no, row, root, position=stamp_position)
    photo_code = f"{row['code']}_{photo_no}"
    try:
        conn.execute(
            "INSERT INTO photo (photo_code, product_id, photo_no, original_path, stamped_path, thumb_path,"
            " old_filename, phash, sha256, width_px, height_px, shareable, postable, note, stamp_position)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (photo_code, product_id, photo_no, info["original_path"], info["stamped_path"], info["thumb_path"],
             old_filename or Path(src).name, info["phash"], info["sha256"], info["width_px"], info["height_px"],
             shareable, postable, note, stamp_position))
    except sqlite3.Error:
        for rel in (info["original_path"], info["stamped_path"], info["thumb_path"]):
            (Path(root) / rel).unlink(missing_ok=True)
        raise
    return photo_code
