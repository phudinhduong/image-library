"""One-off: give every product that still has an old-style code the new one (see migration 0012).

    old  V3-45-TC-01   V3-2v-18-TC-01   V3-2v-TC-18001   MIX-39-LL-02
    new  V3-TC-45001   V3-TC-18001      V3-TC-18002      MIX-LL-39002
(the spikes are counted in the quantity part, so "2v" is no longer written in the code)

Per product: a new code from the normal counter (so it can never clash), the photo codes and file names follow, the
stamped pictures are drawn again with the new code, and the old code is kept in `product_alias` so searching or
sending by the old code (it is on photos already sent to customers) still finds the product.
Run with the server stopped:  python -m app.recode   (a backup of the database is taken first)
"""
import os
import re
import sys
from pathlib import Path, PurePosixPath

from app import db, images

OLD = re.compile(r"(?P<head>[A-Z0-9]+)(?:-2v)?-(?P<qty>\d+)-(?P<style>[A-Z0-9]+)-(?P<seq>\d{2,})", re.I)
TWO_V = re.compile(r"(?P<head>[A-Z0-9]+)-2v-(?P<style>[A-Z0-9]+)-(?P<qty>\d+)", re.I)     # matched on group_key (no seq)


def _convert_one(conn, root, template, product, m, style=None):
    """Rename one product and its photos. Files are renamed inside the DB transaction and put back if anything fails."""
    moved = []
    try:
        with db.transaction(conn):
            code, key, seq = db._make_code(conn, template, {"flower": m["head"], "qty": m["qty"], "style": m["style"]})
            conn.execute("UPDATE product SET code = ?, group_key = ?, seq = ?, style = COALESCE(?, style),"
                         " updated_at = CURRENT_TIMESTAMP WHERE id = ?", (code, key, seq, style, product["id"]))
            conn.execute("INSERT OR REPLACE INTO product_alias (old_code, product_id) VALUES (?, ?)", (product["code"], product["id"]))
            for ph in conn.execute("SELECT * FROM photo WHERE product_id = ? ORDER BY photo_no", (product["id"],)).fetchall():
                new = {}
                for col in images.PHOTO_FILES:
                    old = ph[col]
                    if not old:
                        new[col] = None
                        continue
                    p = PurePosixPath(old)
                    new[col] = str(p.with_name(f"{code}_{ph['photo_no']}{p.suffix}"))
                    if (root / old).exists():
                        if (root / new[col]).exists():
                            raise FileExistsError(new[col])
                        (root / old).rename(root / new[col])
                        moved.append((old, new[col]))
                conn.execute("UPDATE photo SET photo_code = ?, original_path = ?, stamped_path = ?, thumb_path = ? WHERE id = ?",
                             (f"{code}_{ph['photo_no']}", *[new[c] for c in images.PHOTO_FILES], ph["id"]))
    except BaseException:
        for old, new in reversed(moved):
            if (root / new).exists():
                (root / new).rename(root / old)
        raise
    return code


def change_style(conn, root, product_id, style):
    """Give an arrangement another planting style: new code (old one stays searchable), photos renamed and redrawn.
    Returns the new code. ValueError for an unknown style or a product that is not an arrangement."""
    p = conn.execute("SELECT p.id, p.code, c.code AS col, c.code_template FROM product p JOIN collection c ON c.id = p.collection_id"
                     " WHERE p.id = ?", (product_id,)).fetchone()
    if p is None or p["col"] != "lan":
        raise ValueError("Chỉ đổi được kiểu trồng của mẫu lan")
    flowers = [(r[0], r[1], r[2]) for r in conn.execute(
        "SELECT flower_code, spikes, plants FROM product_flower WHERE product_id = ? ORDER BY position", (product_id,))]
    _, _, parts = db._arrangement_parts(conn, flowers, style, "lan")
    code = _convert_one(conn, Path(root), p["code_template"], p, {"head": parts["flower"], "qty": parts["qty"], "style": style}, style)
    for ph in conn.execute("SELECT id FROM photo WHERE product_id = ? AND manual_stamp = 0", (product_id,)).fetchall():
        try:
            images.restyle(conn, Path(root), ph["id"], force=True)
        except Exception:
            pass                                             # the stamped picture keeps the old code until it is redrawn from the edit page
    return code


def convert(conn, root):
    """Convert every old-style code. Returns ([(old, new)], [problems]); safe to run again (new codes are skipped)."""
    root = Path(root)
    lan = conn.execute("SELECT id, code_template FROM collection WHERE code = 'lan'").fetchone()
    done, problems = [], []
    for p in conn.execute("SELECT id, code, group_key FROM product WHERE collection_id = ? ORDER BY id", (lan["id"],)).fetchall():
        m = OLD.fullmatch(p["code"]) or TWO_V.fullmatch(p["group_key"] or "")
        if not m:
            continue
        try:
            new = _convert_one(conn, root, lan["code_template"], p, m)
        except Exception as e:
            problems.append(f"{p['code']}: {e}")
            continue
        done.append((p["code"], new))
        for ph in conn.execute("SELECT id, photo_code FROM photo WHERE product_id = ? AND manual_stamp = 0", (p["id"],)).fetchall():
            try:
                images.restyle(conn, root, ph["id"], force=True)           # the code printed on the picture changes too
            except Exception as e:
                problems.append(f"{ph['photo_code']}: chưa vẽ lại được mã trên ảnh ({e})")
    return done, problems


def main():
    db_path = Path(os.environ.get("KHO_DB", db.DEFAULT_DB))
    root = Path(os.environ.get("KHO_PHOTOS", "photos"))
    conn = db.connect(db_path)
    db.migrate(conn)
    backup = db.backup(conn, db_path.parent / "backups")
    print(f"Đã sao lưu: {backup}")
    done, problems = convert(conn, root)
    for old, new in done:
        print(f"  {old}  ->  {new}")
    print(f"Đã đổi {len(done)} mã.")
    for t in problems:
        print("LỖI:", t)
    conn.close()
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
