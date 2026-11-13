"""Redraw every sendable picture from its original, in the background (after the logo defaults changed).

One job at a time. Progress lives in memory only: if the server restarts the job stops and can be started again;
photos already redrawn keep their new look, the rest keep the old one (nothing is half-written).
"""
import threading
from datetime import datetime

from app import db, images

STATE = {"running": False, "done": 0, "total": 0, "errors": [], "finished": None}
_lock = threading.Lock()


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
        ids = [r[0] for r in conn.execute("SELECT id FROM photo WHERE manual_stamp = 0 ORDER BY id")]
        STATE["total"] = len(ids)
        for photo_id in ids:
            try:
                images.restyle(conn, photos_root, photo_id, force=True)
            except Exception as e:                       # one bad photo (missing original ...) must not stop the rest
                STATE["errors"].append(f"ảnh #{photo_id}: {e}")
            STATE["done"] += 1
    finally:
        conn.close()
        STATE.update(running=False, finished=datetime.now().strftime("%H:%M:%S"))


def status():
    return {k: (list(v) if isinstance(v, list) else v) for k, v in STATE.items()}
