"""Facts about the running system for the footer and the "Hệ thống" page."""
import os
import shutil
import sqlite3
import sys
from datetime import date, datetime
from pathlib import Path

STARTED = datetime.now()
BACKUP_WARN_DAYS = 2            # the backup runs at night, so "yesterday" is normal; 2 days old means one was missed


def _size(path):
    path = Path(path)
    if path.is_file():
        return path.stat().st_size
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.is_dir() else 0


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024


def backups(db_path):
    """[(date, path, size)] newest first."""
    out = []
    for f in sorted((Path(db_path).parent / "backups").glob("kho-*.db"), reverse=True):
        try:
            out.append((date.fromisoformat(f.stem[4:]), f, f.stat().st_size))
        except ValueError:
            pass
    return out


def backup_state(db_path, today=None):
    """('ok'|'warn', text) for the footer."""
    today = today or date.today()
    found = backups(db_path)
    if not found:
        return "warn", "Chưa có bản sao lưu nào"
    age = (today - found[0][0]).days
    day = found[0][0].strftime("%d/%m")
    if age >= BACKUP_WARN_DAYS:
        return "warn", f"Chưa sao lưu {age} ngày (gần nhất {day})"
    return "ok", f"Sao lưu gần nhất: {day}"


def footer(db_path):
    state, text = backup_state(db_path)
    try:
        conn = sqlite3.connect(f"file:{Path(db_path).as_posix()}?mode=ro", uri=True)
        try:
            count = conn.execute("SELECT COUNT(*) FROM product WHERE hidden = 0").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error:
        count = None
    return {"backup_state": state, "backup_text": text, "count": count}


def collect(db_path, photos_root, address):
    """Everything on the "Hệ thống" page."""
    db_path, photos_root = Path(db_path), Path(photos_root)
    conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        q = lambda sql: conn.execute(sql).fetchone()[0]
        counts = {"products": q("SELECT COUNT(*) FROM product WHERE hidden = 0"),
                  "hidden": q("SELECT COUNT(*) FROM product WHERE hidden = 1"),
                  "photos": q("SELECT COUNT(*) FROM photo"),
                  "internal": q("SELECT COUNT(*) FROM photo ph JOIN product p ON p.id = ph.product_id"
                                " JOIN collection c ON c.id = p.collection_id"
                                " WHERE COALESCE(ph.shareable, c.default_shareable) = 0")}
        version = q("PRAGMA user_version")
    finally:
        conn.close()
    disk_root = db_path.resolve().anchor or str(db_path.resolve().parent)
    free = shutil.disk_usage(db_path.resolve().parent).free
    state, text = backup_state(db_path)
    gb = free / 2 ** 30
    disk_state = "ok" if gb >= 10 else "warn"
    return {
        "disk_state": disk_state,
        "disk_text": f"Ổ đĩa còn trống {human(free)}" + ("" if disk_state == "ok" else " (sắp đầy, dọn bớt hoặc chuyển ảnh sang ổ khác)"),
        "address": address, "version": version, "counts": counts,
        "db_size": human(_size(db_path)), "photos_size": human(_size(photos_root)),
        "trash_size": human(_size(photos_root / "_trash")), "free": human(free), "disk": disk_root,
        "backup_state": state, "backup_text": text,
        "backups": [(d.strftime("%d/%m/%Y"), f.name, human(sz)) for d, f, sz in backups(db_path)],
        "started": STARTED.strftime("%d/%m/%Y %H:%M"), "python": sys.version.split()[0],
    }
