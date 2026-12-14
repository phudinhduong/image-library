r"""Accounts and login. Everything needs a login except /dang-nhap, /static, /healthz and /api/v1 (API keys).

Roles: 'staff' (look up, add, edit without prices) and 'admin' (everything).
Passwords are PBKDF2 hashes in app_user; a login is a signed cookie holding the user id and session_version,
so locking an account or changing its password ends its old logins. Nothing is kept per session.
Reset a forgotten password:  python -m app.auth reset <username>
"""
import getpass
import hashlib
import hmac
import secrets
import sys
import time

from app import settings

COOKIE = "kho_session"
DAYS = 30
ITER = 200_000
MAX_FAILS = 5
LOCK_SECONDS = 300
# Pages only the admin may open (prefix match).
ADMIN_PATHS = ("/cau-hinh-anh", "/cau-hinh-api", "/danh-muc", "/he-thong", "/thung-rac", "/xuat-csv",
               "/tai-khoan", "/cong-thuc-gia")
PUBLIC_PATHS = ("/dang-nhap", "/healthz", "/static/", "/api/v1/", "/logo.png")     # the login page shows the shop logo
DEFAULT_USERS = (("admin", "Admin", "admin@123456", "admin"), ("user", "Nhân viên", "user@123", "staff"))


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), ITER).hex()


def make_hash(password):
    salt = secrets.token_hex(16)
    return f"{salt}${_hash(password, salt)}"


def _check_hash(stored, password):
    salt, _, good = stored.partition("$")
    return bool(good) and hmac.compare_digest(_hash(password, salt), good)


def check_password(user, password):
    """True when `password` is this account's password. Counts nothing (the caller is already logged in)."""
    return _check_hash(user["password_hash"], password)


def is_public(path):
    return path.startswith(PUBLIC_PATHS)


def is_admin_path(path):
    return path.startswith(ADMIN_PATHS)


def ensure_default_users(conn):
    """First start: create the two ready-made accounts. Does nothing once any account exists."""
    if conn.execute("SELECT 1 FROM app_user LIMIT 1").fetchone():
        return
    for username, name, password, role in DEFAULT_USERS:
        conn.execute("INSERT INTO app_user (username, display_name, password_hash, role) VALUES (?,?,?,?)",
                     (username, name, make_hash(password), role))


def uses_default_password(user, password):
    """True when this account still has the ready-made password from DEFAULT_USERS (anyone who read the code knows it)."""
    return any(user["username"] == name and password == pw for name, _, pw, _ in DEFAULT_USERS)


def check_new_password(password):
    return None if len(password) >= 6 else "Mật khẩu cần ít nhất 6 ký tự"


def create_user(conn, username, display_name, password, role):
    """Returns an error message, or None when created."""
    username = username.strip()
    if not username.isalnum() or len(username) > 30:
        return "Tên đăng nhập chỉ gồm chữ và số (không dấu, không dấu cách), tối đa 30 ký tự"
    if role not in ("staff", "admin"):
        return "Vai trò không hợp lệ"
    if (e := check_new_password(password)):
        return e
    if conn.execute("SELECT 1 FROM app_user WHERE username = ?", (username,)).fetchone():
        return f"Tên đăng nhập {username} đã có"
    conn.execute("INSERT INTO app_user (username, display_name, password_hash, role) VALUES (?,?,?,?)",
                 (username, display_name.strip()[:60] or username, make_hash(password), role))
    return None


def set_password(conn, user_id, password):
    conn.execute("UPDATE app_user SET password_hash = ?, session_version = session_version + 1, failed = 0, locked_until = 0"
                 " WHERE id = ?", (make_hash(password), user_id))


def update_user(conn, user_id, *, role, active, display_name):
    """Role / lock change. Returns an error message, or None. The last active admin cannot be demoted or locked."""
    u = conn.execute("SELECT * FROM app_user WHERE id = ?", (user_id,)).fetchone()
    if u is None:
        return "Không có tài khoản này"
    if role not in ("staff", "admin"):
        return "Vai trò không hợp lệ"
    if u["role"] == "admin" and u["active"] and (role != "admin" or not active):
        others = conn.execute("SELECT COUNT(*) FROM app_user WHERE role = 'admin' AND active = 1 AND id <> ?", (user_id,)).fetchone()[0]
        if not others:
            return "Phải còn ít nhất một admin đang dùng"
    bump = 1 if (u["role"] != role or u["active"] != int(active)) else 0       # role/lock change ends the old logins
    conn.execute("UPDATE app_user SET role = ?, active = ?, display_name = ?, session_version = session_version + ? WHERE id = ?",
                 (role, int(active), display_name.strip()[:60] or u["username"], bump, user_id))
    return None


def login(conn, username, password):
    """(user row, None) or (None, error message). Five wrong passwords lock the account for 5 minutes."""
    u = conn.execute("SELECT * FROM app_user WHERE username = ?", (username.strip(),)).fetchone()
    if u is None or not u["active"]:
        _check_hash("00$00", password)                                   # same time as a real check
        return None, "Sai tên đăng nhập hoặc mật khẩu."
    now = int(time.time())
    claimed = conn.execute(                                              # one statement: the 5th claim also sets the lock
        "UPDATE app_user SET locked_until = CASE WHEN failed + 1 >= ? THEN ? ELSE 0 END,"
        " failed = CASE WHEN failed + 1 >= ? THEN 0 ELSE failed + 1 END WHERE id = ? AND locked_until <= ? RETURNING id",
        (MAX_FAILS, now + LOCK_SECONDS, MAX_FAILS, u["id"], now)).fetchall()
    if not claimed:
        until = conn.execute("SELECT locked_until FROM app_user WHERE id = ?", (u["id"],)).fetchone()[0]
        minutes = max(1, round((until - now) / 60))
        return None, f"Nhập sai nhiều lần nên tài khoản đang bị khóa. Thử lại sau khoảng {minutes} phút."
    if _check_hash(u["password_hash"], password):
        conn.execute("UPDATE app_user SET failed = 0, locked_until = 0 WHERE id = ?", (u["id"],))
        return u, None
    return None, f"Sai tên đăng nhập hoặc mật khẩu. Sai {MAX_FAILS} lần liên tiếp sẽ bị khóa {LOCK_SECONDS // 60} phút."


def _secret(conn):
    s = settings.get(conn, "session_secret")
    if not s:
        s = secrets.token_hex(32)
        settings.put(conn, "session_secret", s)
    return s


def _sign(conn, text):
    return hmac.new(_secret(conn).encode(), text.encode(), "sha256").hexdigest()


def make_cookie(conn, user):
    body = f"{user['id']}.{user['session_version']}.{int(time.time()) + DAYS * 86400}"
    return f"{body}.{_sign(conn, body)}"


def current_user(conn, request):
    """The logged-in, active user (a dict) or None."""
    body, _, sig = request.cookies.get(COOKIE, "").rpartition(".")
    parts = body.split(".")
    if len(parts) != 3 or not all(p.isdigit() for p in parts) or not hmac.compare_digest(sig, _sign(conn, body)):
        return None
    uid, version, expiry = map(int, parts)
    if expiry <= time.time():
        return None
    u = conn.execute("SELECT * FROM app_user WHERE id = ? AND active = 1 AND session_version = ?", (uid, version)).fetchone()
    return dict(u) if u else None


def is_admin(user):
    return bool(user) and user["role"] == "admin"


if __name__ == "__main__":
    from app import db
    conn = db.connect(db.DEFAULT_DB)
    db.migrate(conn)
    if len(sys.argv) != 3 or sys.argv[1] != "reset":
        raise SystemExit("Cách dùng: python -m app.auth reset <tên đăng nhập>")
    row = conn.execute("SELECT id FROM app_user WHERE username = ?", (sys.argv[2],)).fetchone()
    if row is None:
        raise SystemExit(f"Không có tài khoản {sys.argv[2]}")
    pw = getpass.getpass("Mật khẩu mới: ")
    if pw != getpass.getpass("Nhập lại: "):
        raise SystemExit("Hai lần nhập không giống nhau.")
    if (e := check_new_password(pw)):
        raise SystemExit(e)
    set_password(conn, row[0], pw)
    conn.execute("UPDATE app_user SET active = 1 WHERE id = ?", (row[0],))
    print("Đã đặt lại mật khẩu.")
