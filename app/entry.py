"""Add-product form: read and check what the browser sent, save uploaded photos to temp files.

All messages are shown to staff, so they are in Vietnamese.
"""
import re
import shutil
import time
import uuid
from pathlib import Path

from PIL import Image, UnidentifiedImageError

ALLOWED_EXT = {".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif"}
MAX_BYTES = 40 << 20           # one photo; phone photos are 2-10 MB
MAX_MONEY = 10 ** 12           # a price above 1,000 billion VND is a typing mistake (and would overflow SQLite later)
MAX_PLANTS = 100_000
MAX_CODE = 12                  # flower code length: the code becomes part of file names (Windows paths are limited)


def parse_int(s, label, *, minimum=0, maximum=MAX_MONEY):
    """Optional whole number; '1.500.000' and '1,500,000' are accepted. Returns (value|None, error|None)."""
    s = (s or "").strip().lower()
    for unit in ("vnđ", "vnd", "đ", "₫"):                      # a unit typed or pasted after the number is fine
        if s.endswith(unit):
            s = s[:-len(unit)]
            break
    s = s.replace(".", "").replace(",", "").replace(" ", "")
    if not s:
        return None, None
    if not s.isdigit() or int(s) < minimum:
        return None, f"{label} phải là số nguyên không âm"
    if int(s) > maximum:
        return None, f"{label} quá lớn"
    return int(s), None


def parse_flowers(codes, spikes, plants):
    """Rows from the form -> ([(CODE, spikes, plants)], [errors]). Blank rows are skipped,
    identical (code, spikes) rows are merged. The row order is the entry order (main flower first)."""
    merged, errors = {}, []
    for i, (code, sp, pl) in enumerate(zip(codes, spikes, plants), 1):
        code, sp, pl = code.strip().upper(), (sp or "1").strip(), pl.strip()
        if not code and not pl:
            continue
        if not re.fullmatch(rf"[A-Z0-9]{{1,{MAX_CODE}}}", code):
            errors.append(f"Hoa {i}: mã hoa chỉ gồm chữ và số, không có dấu cách hay dấu gạch, tối đa {MAX_CODE} ký tự")
            continue
        if sp not in ("1", "2"):
            errors.append(f"Hoa {i}: số vòi chỉ là 1 hoặc 2")
            continue
        if not pl.isdigit() or not 1 <= int(pl) <= MAX_PLANTS:
            errors.append(f"Hoa {i}: số cây phải là số từ 1 đến {MAX_PLANTS:,}".replace(",", "."))
            continue
        key = (code, int(sp))
        merged[key] = merged.get(key, 0) + int(pl)
    if not merged and not errors:
        errors.append("Nhập ít nhất một loại hoa")
    return [(c, s, p) for (c, s), p in merged.items()], errors


def save_uploads(files, tmp_dir):
    """Copy uploads to tmp_dir after checking type, size and that the picture decodes.
    Returns ([(path, original_name)], [errors]). Nothing is stored for good yet."""
    saved, errors = [], []
    for i, f in enumerate(files):
        name = Path(f.filename).name
        ext = Path(name).suffix.lower()
        if ext not in ALLOWED_EXT:
            errors.append(f"Ảnh «{name}»: chỉ nhận JPG, PNG, WEBP, HEIC")
            continue
        path = Path(tmp_dir) / f"{i}{ext}"
        size = 0
        with open(path, "wb") as out:
            while chunk := f.file.read(1 << 20):
                size += len(chunk)
                if size > MAX_BYTES:
                    break
                out.write(chunk)
        if size > MAX_BYTES:
            errors.append(f"Ảnh «{name}» quá lớn (tối đa {MAX_BYTES >> 20} MB)")
            continue
        try:
            with Image.open(path) as im:
                im.load()                           # catch truncated files now, not after the product exists
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
            errors.append(f"Ảnh «{name}» bị hỏng hoặc không đọc được")
            continue
        saved.append((path, name))
    return saved, errors


# --- photos uploaded as soon as they are chosen ("stash"): the form then sends only their tokens ---------------------
STASH_MAX_AGE = 24 * 3600
_TOKEN = re.compile(r"[0-9a-f]{32}")


def stash_sweep(stash_dir, now=None):
    """Delete stashed photos older than a day (chosen but never saved)."""
    stash_dir = Path(stash_dir)
    if not stash_dir.is_dir():
        return
    limit = (now or time.time()) - STASH_MAX_AGE
    for f in stash_dir.iterdir():
        try:
            if f.is_file() and f.stat().st_mtime < limit:
                f.unlink()
        except OSError:
            pass


def stash_put(upload, stash_dir, tmp_dir):
    """Check one uploaded photo (same rules as save_uploads) and keep it. Returns (token, path, None) or (None, None, error)."""
    saved, errors = save_uploads([upload], tmp_dir)
    if errors:
        return None, None, errors[0]
    stash_dir = Path(stash_dir)
    stash_dir.mkdir(parents=True, exist_ok=True)
    stash_sweep(stash_dir)
    token = uuid.uuid4().hex
    dest = stash_dir / f"{token}{saved[0][0].suffix.lower()}"
    shutil.copyfile(saved[0][0], dest)
    return token, dest, None


def stash_get(stash_dir, token):
    """Path of a stashed photo, or None (unknown, expired or a made-up token)."""
    if not _TOKEN.fullmatch(token or ""):
        return None
    return next(iter(Path(stash_dir).glob(token + ".*")), None)


def stash_drop(stash_dir, tokens):
    for t in tokens:
        p = stash_get(stash_dir, t)
        if p:
            p.unlink(missing_ok=True)


def collect_photos(files, tokens, names, tmp_dir, stash_dir):
    """The photos of one submit, in the order of the form: an item with a token comes from the stash, an item without one
    from the uploaded files (the browser falls back to that when the early upload did not work).
    Returns ([(path, name)], [errors])."""
    uploaded, errors = save_uploads([f for f in files if f.filename], tmp_dir)
    if not any(tokens):
        return uploaded, errors
    rest, saved = iter(uploaded), []
    for i, t in enumerate(tokens):
        if t:
            path, name = stash_get(stash_dir, t), Path(names[i] if i < len(names) else "").name[:200]
            if path is None:
                errors.append(f"Ảnh «{name or 'đã chọn'}» đã hết hạn, hãy chọn lại")
            else:
                saved.append((path, name or path.name))
        elif (nxt := next(rest, None)):
            saved.append(nxt)
    saved.extend(rest)
    return saved, errors
