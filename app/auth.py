r"""One owner password. Staff need no login; the owner's pages (settings, lists, system) and deleting/hiding need it.

No password set = everything open (as before). Set one with scripts\dat_mat_khau.bat (python -m app.auth).
The password is stored as a PBKDF2 hash in `setting`; a login is a signed cookie, nothing is kept per session.
"""
import getpass
import hashlib
import hmac
import secrets
import time

from app import settings

COOKIE = "kho_admin"
DAYS = 30
LOCKED = ("/cau-hinh-anh", "/cau-hinh-api", "/danh-muc", "/he-thong", "/thung-rac", "/gia-hang-loat", "/xuat-csv")


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 200_000).hex()


def has_password(conn):
    return bool(settings.get(conn, "admin_hash"))


def set_password(conn, password):
    if len(password) < 6:
        raise ValueError("Mật khẩu cần ít nhất 6 ký tự")
    salt = secrets.token_hex(16)
    settings.put(conn, "admin_hash", f"{salt}${_hash(password, salt)}")
    settings.put(conn, "session_secret", secrets.token_hex(32))      # new secret: every old login stops working
    conn.commit()


def check_password(conn, password):
    salt, _, good = settings.get(conn, "admin_hash").partition("$")
    return bool(good) and hmac.compare_digest(_hash(password, salt), good)


def make_cookie(conn):
    expiry = str(int(time.time()) + DAYS * 86400)
    return f"{expiry}.{hmac.new(settings.get(conn, 'session_secret').encode(), expiry.encode(), 'sha256').hexdigest()}"


def is_admin(conn, request):
    """True when no password is set, or the request carries a valid login cookie."""
    if not has_password(conn):
        return True
    expiry, _, sig = request.cookies.get(COOKIE, "").partition(".")
    good = hmac.new(settings.get(conn, "session_secret").encode(), expiry.encode(), "sha256").hexdigest()
    return expiry.isdigit() and int(expiry) > time.time() and hmac.compare_digest(sig, good)


def is_locked_path(path):
    return path.startswith(LOCKED)


if __name__ == "__main__":
    from app import db
    conn = db.connect(db.DEFAULT_DB)
    db.migrate(conn)
    pw = getpass.getpass("Mật khẩu chủ mới: ")
    if pw != getpass.getpass("Nhập lại: "):
        raise SystemExit("Hai lần nhập không giống nhau.")
    set_password(conn, pw)
    print("Đã đặt mật khẩu chủ.")
