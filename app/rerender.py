"""Redraw every sendable picture from its original, in the background (after the logo defaults changed).

One job at a time. Progress lives in memory only: if the server restarts the job stops and can be started again;
photos already redrawn keep their new look, the rest keep the old one (nothing is half-written).
"""
import hashlib
import json
import threading
from datetime import datetime
from pathlib import Path

from app import db, images, layout, loose, settings

STATE = {"running": False, "done": 0, "total": 0, "errors": [], "finished": None}
_lock = threading.Lock()


DRAWING = "3"          # change this when layout.render draws differently, so every picture is drawn again once at the next start


def signature(conn, photos_root):
    """What the sendable pictures should look like right now: the layout plus the logo file. Stored in
    setting.layout_applied once every picture has been drawn that way."""
    try:
        st = images.logo_file(photos_root).stat()
        logo = f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        logo = "none"
    return hashlib.sha1((DRAWING + json.dumps(layout.load(conn), sort_keys=True) + logo).encode()).hexdigest()


def start_if_stale(db_path, photos_root):
    """Redraw everything when the layout or logo changed since the last full redraw (called when the server starts,
    so pictures never stay in an old look). Returns True if a job was started."""
    conn = db.connect(db_path)
    try:
        stale = settings.get(conn, "layout_applied") != signature(conn, photos_root)
    finally:
        conn.close()
    return stale and start(db_path, photos_root)


def start(db_path, photos_root):
    """Start the job. Returns False if one is already running."""
    with _lock:
        if STATE["running"]:
            return False
        STATE.update(running=True, done=0, total=0, errors=[], finished=None)
    threading.Thread(target=_run, args=(db_path, photos_root), daemon=True, name="rerender").start()
    return True


def _run(db_path, photos_root):
    conn = db.connect(db_path)
    try:
        for _ in range(3):                               # the layout may change while we work: go round again
            sig = signature(conn, photos_root)
            jobs = [(f"ảnh #{r[0]}", lambda i: images.restyle(conn, photos_root, i, force=True), r[0])
                    for r in conn.execute("SELECT id FROM photo WHERE manual_stamp = 0 ORDER BY id")]
            jobs += [(f"ảnh rời #{r[0]}", lambda i: loose.redraw(conn, photos_root, i), r[0])     # loose photos carry the logo too
                     for r in conn.execute("SELECT id FROM loose_photo ORDER BY id")]
            STATE.update(total=len(jobs), done=0)
            errors = len(STATE["errors"])
            for label, redraw, photo_id in jobs:
                try:
                    redraw(photo_id)
                except Exception as e:                   # one bad photo (missing original ...) must not stop the rest
                    STATE["errors"].append(f"{label}: {e}")
                STATE["done"] += 1
            if len(STATE["errors"]) == errors:
                settings.put(conn, "layout_applied", sig)
            if signature(conn, photos_root) == sig:
                break
    finally:
        conn.close()
        STATE.update(running=False, finished=datetime.now().strftime("%H:%M:%S"))


def status():
    return {k: (list(v) if isinstance(v, list) else v) for k, v in STATE.items()}
