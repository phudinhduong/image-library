"""Add-product form: read and check what the browser sent, save uploaded photos to temp files.

All messages are shown to staff, so they are in Vietnamese.
"""
import re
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
