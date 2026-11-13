"""Photo pipeline: normalize, stamp the product code, thumbnail, fingerprint, store.

Rules (size, stamp position, quality ...) come from the product's `collection` row,
so another photo set with other rules needs no code change.
"""
import hashlib
import io
import shutil
import sqlite3
from pathlib import Path, PurePosixPath

from PIL import Image, ImageChops, ImageCms, ImageDraw, ImageFilter, ImageFont, ImageOps, ImageStat

from app import settings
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


def stamp(img, text, *, position="bottom_right", font_pct=4.5, margin_pct=3.5, avoid=None):
    """White bold text with a dark outline. Text height ~ font_pct % of image height,
    margin = margin_pct % of the short side. Returns a new image.

    avoid: (left, top, right, bottom) box that must stay clear (the logo). If the text would touch it,
    the text moves just above it (bottom positions) or just below it (top positions).
    It cannot see a logo that is already part of the photo; for that choose another corner.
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
    if avoid:
        gap = round(min(img.size) * 0.015)
        if (x + l < avoid[2] + gap and x + r > avoid[0] - gap and y + t < avoid[3] + gap and y + b > avoid[1] - gap):
            y = y - ((y + b) - (avoid[1] - gap)) if v == "bottom" else y + ((avoid[3] + gap) - (y + t))
            y = max(-t, min(y, img.height - b))     # never off the picture
    draw.text((x, y), text, font=font, fill="white", stroke_width=stroke, stroke_fill=(0, 0, 0))
    return img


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
        from datetime import datetime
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


def logo_spec(conn, root, mode=None, position=None):
    """What to draw for a photo with these per-photo choices (None = follow the defaults), or None for no logo.
    No logo file, or mode 'none', means no logo: a missing file never breaks storing a photo."""
    cfg = settings.logo_config(conn)
    mode, position = mode or cfg["mode"], position or cfg["position"]
    if mode == "none":
        return None
    image = _load_logo(root)
    if image is None:
        return None
    return {"image": image, "mode": mode, "position": position, "width_pct": cfg["width_pct"], "opacity": cfg["opacity"]}


def apply_logo(img, logo, *, position, width_pct, opacity, margin_pct, mode="color"):
    """Paste the logo. width_pct of the picture width (but never taller than 30% of the height), opacity in percent.
    mode 'white' draws it white with a soft shadow so it reads on a busy photo. Returns (new image, box)."""
    w = max(24, round(img.width * width_pct / 100))
    h = round(logo.height * w / logo.width)
    if h > img.height * 0.3:
        w, h = round(w * img.height * 0.3 / h), round(img.height * 0.3)
    lg = logo.resize((max(w, 1), max(h, 1)), Image.LANCZOS)
    w, h = lg.size
    alpha = lg.getchannel("A").point(lambda v: v * opacity // 100)
    v, hh = position.split("_")
    margin = round(min(img.size) * margin_pct / 100)
    x = margin if hh == "left" else img.width - w - margin if hh == "right" else (img.width - w) // 2
    y = margin if v == "top" else img.height - h - margin
    out = img.copy()
    if mode == "white":
        shadow = alpha.filter(ImageFilter.GaussianBlur(max(1, w // 90))).point(lambda a: a * 6 // 10)
        out.paste(Image.new("RGB", (w, h), (0, 0, 0)), (x, y), shadow)
        out.paste(Image.new("RGB", (w, h), (255, 255, 255)), (x, y), alpha)
    else:
        out.paste(lg.convert("RGB"), (x, y), alpha)
    return out, (x, y, x + w, y + h)


def _compose(img, code, rules, position, logo):
    """Base picture -> the sendable picture: logo first, then the code (kept clear of the logo)."""
    box = None
    if logo:
        img, box = apply_logo(img, logo["image"], position=logo["position"], width_pct=logo["width_pct"],
                              opacity=logo["opacity"], margin_pct=rules["stamp_margin_pct"], mode=logo["mode"])
    if rules["stamp_enabled"]:
        img = stamp(img, code, position=position or rules["stamp_position"], font_pct=rules["stamp_font_pct"],
                    margin_pct=rules["stamp_margin_pct"], avoid=box)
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


def process_photo(src, code, photo_no, rules, root, position=None, logo=None):
    """Copy the original, write the stamped version and a thumbnail under `root`.

    rules: any mapping with the collection columns (sqlite3.Row works).
    position: where to stamp this photo; None = rules["stamp_position"].
    logo: spec from logo_spec() or None.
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
        out = _compose(img, code, rules, position, logo)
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
    for col in PHOTO_FILES:
        rel = row[col]
        if rel and (root / rel).exists():
            dest = root / "_trash" / row["photo_code"] / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(root / rel), str(dest))
    conn.execute("DELETE FROM photo WHERE id = ?", (photo_id,))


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
    row = conn.execute("SELECT ph.original_path, ph.stamped_path, ph.stamp_position AS own_stamp, ph.logo AS own_logo,"
                       " ph.logo_position AS own_lpos, p.code, c.* FROM photo ph"
                       " JOIN product p ON p.id = ph.product_id JOIN collection c ON c.id = p.collection_id"
                       " WHERE ph.id = ?", (photo_id,)).fetchone()
    if row is None:
        raise ValueError(f"unknown photo {photo_id}")
    cfg = settings.logo_config(conn)
    cur = (row["own_stamp"] or row["stamp_position"], row["own_logo"] or cfg["mode"], row["own_lpos"] or cfg["position"])
    new = (stamp_position or cur[0], logo or cur[1], logo_position or cur[2])
    if new == cur and not force:
        return False                                            # already like that: leave the file alone
    root = Path(root)
    with Image.open(root / row["original_path"]) as im:
        im.load()
        img = resize_long_edge(normalize(im), row["long_edge_px"])
    out = _compose(img, row["code"], row, new[0], logo_spec(conn, root, new[1], new[2]))
    out.save(root / row["stamped_path"], "JPEG", quality=row["jpeg_quality"], optimize=True)
    conn.execute("UPDATE photo SET stamp_position = ?, logo = ?, logo_position = ? WHERE id = ?",
                 (None if new[0] == row["stamp_position"] else new[0], None if new[1] == cfg["mode"] else new[1],
                  None if new[2] == cfg["position"] else new[2], photo_id))
    return True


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
        photo_no = conn.execute("SELECT COALESCE(MAX(photo_no), 0) + 1 FROM photo WHERE product_id = ?",
                                (product_id,)).fetchone()[0]
    elif conn.execute("SELECT 1 FROM photo WHERE product_id = ? AND photo_no = ?",
                      (product_id, photo_no)).fetchone():
        raise ValueError(f"photo {photo_no} already exists for this product")   # do not overwrite files
    if stamp_position == row["stamp_position"]:
        stamp_position = None                                   # same as the default: follow the default
    elif stamp_position is not None and stamp_position not in POSITIONS:
        raise ValueError(f"bad stamp position {stamp_position!r}")
    if logo is not None and logo not in LOGO_MODES:
        raise ValueError(f"bad logo mode {logo!r}")
    if logo_position is not None and logo_position not in LOGO_POSITIONS:
        raise ValueError(f"bad logo position {logo_position!r}")
    cfg = settings.logo_config(conn)
    spec = logo_spec(conn, root, logo, logo_position)
    logo = None if logo == cfg["mode"] else logo                 # same as the default: follow the default
    logo_position = None if logo_position == cfg["position"] else logo_position
    info = process_photo(src, row["code"], photo_no, row, root, position=stamp_position, logo=spec)
    photo_code = f"{row['code']}_{photo_no}"
    try:
        conn.execute(
            "INSERT INTO photo (photo_code, product_id, photo_no, original_path, stamped_path, thumb_path,"
            " old_filename, phash, sha256, width_px, height_px, shareable, postable, note, stamp_position,"
            " logo, logo_position) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (photo_code, product_id, photo_no, info["original_path"], info["stamped_path"], info["thumb_path"],
             old_filename or Path(src).name, info["phash"], info["sha256"], info["width_px"], info["height_px"],
             shareable, postable, note, stamp_position, logo, logo_position))
    except sqlite3.Error:
        for rel in (info["original_path"], info["stamped_path"], info["thumb_path"]):
            (Path(root) / rel).unlink(missing_ok=True)
        raise
    return photo_code
