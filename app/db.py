"""SQLite access: connect, migrate, back up, and generate product codes.

CLI:  python -m app.db [path]          create or upgrade the database
      python -m app.db backup [path]   consistent copy to <db folder>/backups/kho-YYYY-MM-DD.db, keeps 14
      python -m app.db restore [file]  put a backup back as the database (server must be stopped; default: newest)
The database is KHO_DB, else data/kho.db.
"""
import os
import re
import shutil
import socket
import sqlite3
import sys
import unicodedata
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path

MIGRATIONS = Path(__file__).parent / "migrations"
DEFAULT_DB = Path("data/kho.db")
_SEQ_TAIL = re.compile(r"-?\{seq[^}]*\}$")   # a trailing -{seq:02d} in code_template


def fold(text):
    """Lower case without accents: 'Leo LŨA' -> 'leo lua' (Vietnamese đ -> d). Used by search."""
    s = unicodedata.normalize("NFD", str(text or "").lower().replace("đ", "d"))
    return "".join(c for c in s if not unicodedata.combining(c))


def connect(path=DEFAULT_DB):
    if str(path) != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    # check_same_thread=False: FastAPI opens a request's connection in one worker thread and may use or close it in
    # another. A connection is only ever used by one request at a time, never concurrently, so this is safe.
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)   # autocommit; see transaction()
    conn.row_factory = sqlite3.Row
    conn.create_function("fold", 1, fold, deterministic=True)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


@contextmanager
def transaction(conn):
    conn.execute("BEGIN IMMEDIATE")      # take the write lock up front so counters cannot race
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def migrate(conn):
    """Apply app/migrations/NNNN_*.sql above PRAGMA user_version. Returns the version."""
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for f in sorted(MIGRATIONS.glob("[0-9]*.sql")):
        n = int(f.name.split("_")[0])
        if n <= current:
            continue
        try:
            conn.executescript(f"BEGIN;\n{f.read_text(encoding='utf-8')}\nPRAGMA user_version = {n};\nCOMMIT;")
        except BaseException:
            if conn.in_transaction:
                conn.execute("ROLLBACK")
            raise
        current = n
    return current


# --- code generation --------------------------------------------------------

def flower_head(flowers):
    """Flower part of a 'lan' code. flowers = [(flower_code, spikes, plants), ...].

    'V3'      one flower code (spikes are not shown: the quantity part counts them, and a clash gets the next seq)
    'MIX'     two or more different flower codes
    The quantity part of the code is total spikes * collection.qty_multiplier.
    """
    codes = {c for c, _, _ in flowers}
    return "MIX" if len(codes) > 1 else next(iter(codes))


def _clean_flowers(flowers):
    if not flowers:
        raise ValueError("at least one flower line is required")
    out = []
    for code, spikes, plants in flowers:
        code = str(code).strip().upper()
        if not re.fullmatch(r"[A-Z0-9]{1,12}", code):    # '-' and '_' are separators in codes and file names
            raise ValueError(f"bad flower code {code!r}: 1 to 12 letters and digits only")
        if spikes not in (1, 2):
            raise ValueError("spikes must be 1 or 2")
        if not 1 <= int(plants) <= 100_000:
            raise ValueError("plants must be between 1 and 100000")
        out.append((code, int(spikes), int(plants)))
    return out


def _require(conn, kind, code, label):
    if code is not None and conn.execute(
            "SELECT 1 FROM category WHERE kind = ? AND code = ?", (kind, code)).fetchone() is None:
        raise ValueError(f"unknown {label}: {code!r}")


def _make_code(conn, template, parts, reserve=True):
    """Fill code_template. A trailing {seq} is counted per prefix and never reused.
    reserve=False only peeks at the next number (for previews); the counter is not touched."""
    m = _SEQ_TAIL.search(template)
    if not m:
        return template.format(**parts).rstrip("-"), None, None
    key = template[:m.start()].format(**parts)
    if reserve:
        seq = conn.execute(
            "INSERT INTO group_counter (group_key, last_seq) VALUES (?, 1) "
            "ON CONFLICT (group_key) DO UPDATE SET last_seq = last_seq + 1 RETURNING last_seq", (key,)
        ).fetchone()[0]
    else:
        row = conn.execute("SELECT last_seq FROM group_counter WHERE group_key = ?", (key,)).fetchone()
        seq = (row[0] if row else 0) + 1
    return template.format(**parts, seq=seq), key, seq


def _collection(conn, code):
    row = conn.execute("SELECT * FROM collection WHERE code = ?", (code,)).fetchone()
    if row is None:
        raise ValueError(f"unknown collection {code!r}")
    return row


def _arrangement_parts(conn, flowers, style, collection):
    """Validate input and return (clean flowers, collection row, template parts)."""
    flowers = _clean_flowers(flowers)
    _require(conn, "style", style, "style")
    col = _collection(conn, collection)
    qty = sum(s * p for _, s, p in flowers) * col["qty_multiplier"]
    return flowers, col, {"flower": flower_head(flowers), "qty": qty, "style": style}


def preview_arrangement_code(conn, flowers, style, *, collection="lan"):
    """The code create_arrangement would give right now (another save may take it first)."""
    flowers, col, parts = _arrangement_parts(conn, flowers, style, collection)
    return _make_code(conn, col["code_template"], parts, reserve=False)[0]


def create_arrangement(conn, flowers, style, *, pot_type=None, pot_product_id=None,
                       pot_price=None, note=None, collection="lan", maker=None, extras=()):
    """Create a flower arrangement with its flower lines. Returns (product_id, code).
    A flower code not yet in the colour list is added to it (colour left blank)."""
    _require(conn, "pot_type", pot_type, "pot_type")
    _require(conn, "maker", maker, "maker")
    for x in extras:
        _require(conn, "extra", x, "extra")
    with transaction(conn):
        flowers, col, parts = _arrangement_parts(conn, flowers, style, collection)
        code, key, seq = _make_code(conn, col["code_template"], parts)
        pid = conn.execute(
            "INSERT INTO product (collection_id, code, group_key, seq, style, pot_type, pot_product_id,"
            " pot_price, note, maker) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (col["id"], code, key, seq, style, pot_type, pot_product_id,
             pot_price, note, maker)).lastrowid
        set_extras(conn, pid, extras)
        conn.executemany("INSERT OR IGNORE INTO category (kind, code, name) VALUES ('flower', ?, '')",
                         [(c,) for c, _, _ in flowers])
        conn.executemany(
            "INSERT INTO product_flower (product_id, position, flower_code, spikes, plants) VALUES (?,?,?,?,?)",
            [(pid, i, c, s, p) for i, (c, s, p) in enumerate(flowers, 1)])
    return pid, code


def set_extras(conn, product_id, codes):
    """Replace the ticked price adjustments of a product (call inside a transaction)."""
    conn.execute("DELETE FROM product_extra WHERE product_id = ?", (product_id,))
    conn.executemany("INSERT OR IGNORE INTO product_extra (product_id, code) VALUES (?, ?)", [(product_id, c) for c in codes])


def update_product(conn, product_id, *, pot_type=None, pot_price=None,
                   note=None, hidden=False, maker=None):
    """Edit the fields that do not affect the code. Style, flowers and plants are not editable:
    a change there means a new product with a new code (see the 'new version' flow)."""
    _require(conn, "pot_type", pot_type, "pot_type")
    _require(conn, "maker", maker, "maker")
    with transaction(conn):
        n = conn.execute(
            "UPDATE product SET pot_type = ?, pot_price = ?, note = ?, hidden = ?, maker = ?,"
            " updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (pot_type, pot_price, note, int(bool(hidden)), maker, product_id)).rowcount
        if n == 0:
            raise ValueError(f"unknown product {product_id}")


def product_tags(conn, product_id):
    """[(code, name)] of the occasion tags on a product."""
    return [tuple(r) for r in conn.execute(
        "SELECT t.code, t.name FROM product_tag pt JOIN tag t ON t.id = pt.tag_id WHERE pt.product_id = ? ORDER BY t.name",
        (product_id,))]


def set_tags(conn, product_id, codes, new_name=""):
    """Replace the product's tags with `codes` (unknown codes ignored); a non-empty new_name is created first.
    Returns (old_codes, new_codes)."""
    import re
    old = [c for c, _ in product_tags(conn, product_id)]
    new_name = " ".join(new_name.split())[:30]
    if new_name:
        code = re.sub(r"[^a-z0-9-]+", "", fold(new_name).replace(" ", "-")) or "the"
        conn.execute("INSERT OR IGNORE INTO tag (code, name) VALUES (?, ?)", (code, new_name))
        codes = list(codes) + [code]
    ids = {r[0]: r[1] for r in conn.execute("SELECT code, id FROM tag")}
    keep = [c for c in dict.fromkeys(codes) if c in ids]
    conn.execute("DELETE FROM product_tag WHERE product_id = ?", (product_id,))
    conn.executemany("INSERT INTO product_tag (product_id, tag_id) VALUES (?, ?)", [(product_id, ids[c]) for c in keep])
    return old, sorted(keep)


def log_change(conn, product_id, action, old=None, new=None, ip=None, username=None):
    conn.execute("INSERT INTO change_log (product_id, action, old_value, new_value, ip, username) VALUES (?,?,?,?,?,?)",
                 (product_id, action, None if old is None else str(old), None if new is None else str(new), ip, username))


def change_history(conn, product_id, limit=20):
    """Newest first, time converted from UTC to this PC's local time."""
    from datetime import datetime, timezone
    out = []
    for r in conn.execute("SELECT * FROM change_log WHERE product_id = ? ORDER BY id DESC LIMIT ?", (product_id, limit)):
        at = datetime.fromisoformat(r["at"]).replace(tzinfo=timezone.utc).astimezone()
        out.append({"at": at.strftime("%d/%m/%Y %H:%M"), "action": r["action"], "old": r["old_value"],
                    "new": r["new_value"], "ip": r["ip"], "user": r["username"]})
    return out


def set_hidden(conn, product_id, hidden=True):
    conn.execute("UPDATE product SET hidden = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                 (int(bool(hidden)), product_id))


def create_pot_item(conn, model_code, finish, pattern="", *, note=None, collection="pot"):
    """Create a sellable pot = model x finish x pattern. Returns (product_id, code)."""
    _require(conn, "finish", finish, "finish")
    if pattern:
        row = conn.execute("SELECT parent_code FROM category WHERE kind = 'pattern' AND code = ?",
                           (pattern,)).fetchone()
        if row is None or row["parent_code"] != finish:
            raise ValueError(f"pattern {pattern!r} does not belong to finish {finish!r}")
    with transaction(conn):
        model = conn.execute("SELECT id, code FROM pot_model WHERE code = ?", (model_code,)).fetchone()
        if model is None:
            raise ValueError(f"unknown pot model {model_code!r}")
        col = _collection(conn, collection)
        code, key, seq = _make_code(conn, col["code_template"],
                                    {"model": model["code"], "finish": finish, "pattern": pattern})
        pid = conn.execute(
            "INSERT INTO product (collection_id, code, group_key, seq, note) VALUES (?,?,?,?,?)",
            (col["id"], code, key, seq, note)).lastrowid
        conn.execute("INSERT INTO pot_item (product_id, pot_model_id, finish_code, pattern_code) VALUES (?,?,?,?)",
                     (pid, model["id"], finish, pattern))
    return pid, code


def backup(conn, dest_dir, keep=14, today=None):
    """Copy the live database to dest_dir/kho-<date>.db with SQLite's online backup (safe while the
    server is running), verify the copy, and delete all but the newest `keep` copies. Returns the path.
    Running twice on the same day replaces that day's copy."""
    dest_dir = Path(dest_dir)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"kho-{(today or date.today()).isoformat()}.db"
    part = dest.with_name(dest.name + ".part")
    out = sqlite3.connect(part)
    try:
        conn.backup(out)
        out.execute("PRAGMA journal_mode = DELETE")        # one self-contained file, no -wal/-shm to sync or lose
        verdict = out.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        out.close()
    if verdict != "ok":
        part.unlink(missing_ok=True)
        raise RuntimeError(f"backup failed the integrity check: {verdict}")
    part.replace(dest)
    for old in sorted(dest_dir.glob("kho-*.db"))[:-keep]:
        old.unlink()
    return dest


def newest_backup(db_path):
    """Path of the latest kho-*.db in <db folder>/backups, or None."""
    found = sorted((Path(db_path).parent / "backups").glob("kho-*.db"))
    return found[-1] if found else None


def restore(backup_file, db_path, *, server_port=None):
    """Replace the database with a backup. The current database is kept next to it as
    <name>.before-restore-<time>, so nothing is lost. An older backup is upgraded by migrate().
    Refuses while something listens on server_port (a running server would keep the old file open)."""
    backup_file, db_path = Path(backup_file), Path(db_path)
    if server_port:
        try:
            socket.create_connection(("127.0.0.1", server_port), timeout=0.5).close()
        except OSError:
            pass
        else:
            raise RuntimeError(f"the server is still running on port {server_port}: stop it first")
    src = sqlite3.connect(f"file:{backup_file.as_posix()}?mode=ro", uri=True)
    try:
        verdict = src.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        src.close()
    if verdict != "ok":
        raise RuntimeError(f"{backup_file.name} is damaged: {verdict}")
    kept = None
    if db_path.exists():
        kept = db_path.with_name(f"{db_path.name}.before-restore-{datetime.now():%Y%m%d-%H%M%S}")
        db_path.rename(kept)
    for suffix in ("-wal", "-shm"):
        Path(str(db_path) + suffix).unlink(missing_ok=True)
    shutil.copyfile(backup_file, db_path)
    conn = connect(db_path)
    try:
        migrate(conn)
    finally:
        conn.close()
    return kept


if __name__ == "__main__":
    args = sys.argv[1:]
    cmd = args[0] if args and args[0] in ("backup", "restore") else "init"
    rest = args[1:] if cmd != "init" else args
    default_db = os.environ.get("KHO_DB", DEFAULT_DB)
    if cmd == "restore":
        db_path = rest[1] if len(rest) > 1 else default_db
        src = Path(rest[0]) if rest else newest_backup(db_path)
        if src is None or not src.is_file():
            sys.exit("Khong tim thay ban sao luu de khoi phuc.")
        try:
            kept = restore(src, db_path, server_port=int(os.environ.get("KHO_PORT", "8000")))
        except RuntimeError as e:
            sys.exit(f"KHONG khoi phuc: {e}")
        print(f"Da khoi phuc tu {src.name}. Co so du lieu cu duoc giu o: {kept}")
    else:
        path = rest[0] if rest else default_db
        c = connect(path)
        if cmd == "backup":
            print(f"backup written: {backup(c, Path(path).parent / 'backups')}")
        else:
            print(f"{path}: schema version {migrate(c)}")
