import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import auth, db, pricing
from app.main import create_app
from tests import login_as


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.client = TestClient(create_app(root / "kho.db", root / "photos"))     # logged in as admin (tests/__init__)
        self.conn = db.connect(root / "kho.db")
        self.addCleanup(self.conn.close)


class Login(Base):
    def test_everything_needs_a_login(self):
        self.client.cookies.clear()
        for path in ("/", "/bang", "/them", "/danh-muc", "/p/1", "/huong-dan"):
            r = self.client.get(path, follow_redirects=False)
            self.assertEqual((r.status_code, r.headers["location"]), (303, "/dang-nhap?next=" + path.replace("/", "%2F")), path)
        self.assertEqual(self.client.post("/them", data={}).status_code, 401)
        self.assertEqual(self.client.get("/dang-nhap").status_code, 200)             # open
        self.assertEqual(self.client.get("/healthz").status_code, 200)               # open (watchdog)
        self.assertEqual(self.client.get("/static/app.css").status_code, 200)        # open
        self.assertEqual(self.client.get("/api/v1/ping").status_code, 401)           # API: its own key, not a login

    def test_ready_made_accounts(self):
        for name, password, role in (("admin", "admin@123456", "admin"), ("user", "user@123", "staff")):
            self.client.cookies.clear()
            r = self.client.post("/dang-nhap", data={"username": name, "password": password, "next": "/bang"}, follow_redirects=False)
            # still the ready-made password (public in the code): sent to change it first
            self.assertEqual((r.status_code, r.headers["location"]), (303, "/doi-mat-khau?mac-dinh=1"))
            self.assertIn("mật khẩu có sẵn", self.client.get(r.headers["location"]).text)
            self.assertEqual(self.conn.execute("SELECT role FROM app_user WHERE username = ?", (name,)).fetchone()[0], role)
            self.assertEqual(self.client.get("/bang").status_code, 200)

    def test_wrong_password_and_open_redirect(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.post("/dang-nhap", data={"username": "user", "password": "no"}).status_code, 401)
        self.assertEqual(self.client.post("/dang-nhap", data={"username": "nobody", "password": "no"}).status_code, 401)
        uid = self.conn.execute("SELECT id FROM app_user WHERE username = 'user'").fetchone()[0]
        auth.set_password(self.conn, uid, "rieng@2026")
        r = self.client.post("/dang-nhap", data={"username": "USER", "password": "rieng@2026", "next": "//evil.com"}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/")                                 # name is not case sensitive; no open redirect
        r = self.client.post("/dang-nhap", data={"username": "user", "password": "rieng@2026", "next": "/bang"}, follow_redirects=False)
        self.assertEqual(r.headers["location"], "/bang")                             # own password: straight to where it was going
        self.assertEqual(self.client.get("/dang-nhap?next=/them", follow_redirects=False).headers["location"], "/them")   # already logged in

    def test_empty_fields_and_lock_minutes(self):
        self.client.cookies.clear()
        self.assertEqual(self.client.post("/dang-nhap", data={"username": "", "password": ""}).status_code, 422)
        for _ in range(auth.MAX_FAILS):
            self.client.post("/dang-nhap", data={"username": "user", "password": "no"})
        self.assertIn("5 phút", self.client.post("/dang-nhap", data={"username": "user", "password": "no"}).text)
        self.assertEqual(self.client.get("/logo.png").status_code, 404)              # public (no logo uploaded here), not a login redirect

    def test_five_wrong_passwords_lock_the_account(self):
        self.client.cookies.clear()
        for _ in range(auth.MAX_FAILS):
            self.client.post("/dang-nhap", data={"username": "user", "password": "no"})
        r = self.client.post("/dang-nhap", data={"username": "user", "password": "user@123"})
        self.assertEqual(r.status_code, 401)
        self.assertIn("khóa", r.text)

    def test_logout(self):
        self.assertEqual(self.client.post("/dang-xuat", follow_redirects=False).status_code, 303)
        self.assertEqual(self.client.get("/", follow_redirects=False).status_code, 303)


class Roles(Base):
    ADMIN_ONLY = ("/danh-muc", "/cau-hinh-api", "/cau-hinh-anh", "/he-thong", "/thung-rac", "/xuat-csv",
                  "/tai-khoan", "/cong-thuc-gia")

    def test_staff_gets_403_on_admin_pages_and_can_use_the_rest(self):
        login_as(self.client, "user")
        for path in self.ADMIN_ONLY:
            r = self.client.get(path)
            self.assertEqual(r.status_code, 403, path)
            self.assertIn("chỉ dành cho admin", r.text)
        self.assertEqual(self.client.post("/tai-khoan/them", data={"username": "x1", "password": "secret1"}).status_code, 403)
        self.assertEqual(self.client.post("/cong-thuc-gia", data={"formula": "1", "save": "1"}).status_code, 403)
        for path in ("/", "/bang", "/them", "/huong-dan", "/doi-mat-khau"):
            self.assertEqual(self.client.get(path).status_code, 200, path)
        page = self.client.get("/").text
        self.assertNotIn('href="/danh-muc"', page)
        self.assertNotIn('href="/tai-khoan"', page)

    def test_staff_cannot_hide_or_delete_photos(self):
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL")
        login_as(self.client, "user")
        version = self.conn.execute("SELECT updated_at FROM product WHERE id = ?", (pid,)).fetchone()[0] or ""
        self.client.post(f"/p/{pid}/sua", data={"hide": "1", "note": "ok", "version": version})
        row = self.conn.execute("SELECT hidden, note FROM product WHERE id = ?", (pid,)).fetchone()
        self.assertEqual(tuple(row), (0, "ok"))                                      # note saved; hide ignored

    def test_staff_add_and_the_log_names_the_person(self):
        login_as(self.client, "user")
        data = {"style": "LL", "flower_code": ["V3"], "flower_spikes": ["1"], "flower_plants": ["3"]}
        r = self.client.post("/them", data=data, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        pid = self.conn.execute("SELECT id FROM product").fetchone()[0]
        self.client.post(f"/p/{pid}/sua", data={"note": "đổi", "version": self.conn.execute("SELECT updated_at FROM product").fetchone()[0] or ""})
        self.assertEqual(db.change_history(self.conn, pid)[0]["user"], "user")
        self.assertIn("(user", self.client.get(f"/p/{pid}/sua").text)


class Accounts(Base):
    def test_admin_adds_changes_and_locks_accounts(self):
        r = self.client.post("/tai-khoan/them", data={"username": "lan1", "display_name": "Lan", "password": "abcdef", "role": "staff"},
                             follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.client.post("/tai-khoan/them", data={"username": "lan1", "password": "abcdef"}).status_code, 422)   # duplicate
        self.assertEqual(self.client.post("/tai-khoan/them", data={"username": "x y", "password": "abcdef"}).status_code, 422)
        self.assertEqual(self.client.post("/tai-khoan/them", data={"username": "ok1", "password": "123"}).status_code, 422)         # short
        uid = self.conn.execute("SELECT id FROM app_user WHERE username = 'lan1'").fetchone()[0]
        other = TestClient(self.client.app)
        login_as(other, "lan1", "abcdef")
        self.assertEqual(other.get("/bang").status_code, 200)
        self.client.post(f"/tai-khoan/{uid}", data={"display_name": "Lan", "role": "staff"})              # no "active" = locked
        self.assertEqual(other.get("/bang", follow_redirects=False).status_code, 303)                       # old login ended
        self.assertEqual(login_as(other, "lan1", "abcdef").status_code, 401)

    def test_password_reset_ends_old_logins(self):
        other = TestClient(self.client.app)
        login_as(other, "user")
        uid = self.conn.execute("SELECT id FROM app_user WHERE username = 'user'").fetchone()[0]
        self.client.post(f"/tai-khoan/{uid}", data={"display_name": "x", "role": "staff", "active": "1", "password": "newpass1"})
        self.assertEqual(other.get("/bang", follow_redirects=False).status_code, 303)
        self.assertEqual(login_as(other, "user", "newpass1").status_code, 303)

    def test_last_admin_stays_and_cannot_lock_themselves(self):
        uid = self.conn.execute("SELECT id FROM app_user WHERE username = 'admin'").fetchone()[0]
        self.assertEqual(self.client.post(f"/tai-khoan/{uid}", data={"role": "staff", "active": "1"}).status_code, 422)
        self.assertEqual(self.client.post(f"/tai-khoan/{uid}", data={"role": "admin"}).status_code, 422)
        self.assertEqual(self.conn.execute("SELECT role, active FROM app_user WHERE id = ?", (uid,)).fetchone()[:], ("admin", 1))

    def test_change_own_password(self):
        for _ in range(auth.MAX_FAILS):                                             # typos here are not failed logins: no lock
            bad = self.client.post("/doi-mat-khau", data={"old": "wrong", "new": "abcdef", "again": "abcdef"})
            self.assertEqual(bad.status_code, 422)
        self.assertEqual(self.conn.execute("SELECT failed, locked_until FROM app_user WHERE username = 'admin'").fetchone()[:], (0, 0))
        self.assertEqual(self.client.post("/doi-mat-khau", data={"old": "admin@123456", "new": "abcdef", "again": "abcdeg"}).status_code, 422)
        ok = self.client.post("/doi-mat-khau", data={"old": "admin@123456", "new": "abcdef", "again": "abcdef"}, follow_redirects=False)
        self.assertEqual(ok.status_code, 303)
        self.assertEqual(self.client.get("/bang").status_code, 200)                  # still logged in
        self.assertEqual(login_as(TestClient(self.client.app), "admin", "abcdef").status_code, 303)


class Formula(Base):
    def test_explain_shows_the_working(self):
        fl = [("V3", 2, 3)]                                                         # 6 spikes, 3 plants
        e = lambda f, price=100000, extras=(): pricing.explain(f, style_price=price, style_name="Leo lũa", flowers=fl, extras=extras)
        self.assertEqual(e("gia_kieu * so_canh"), ["Giá 1 cành Leo lũa: 100.000 đ", "100.000 đ × 6 cành = 600.000 đ"])
        self.assertEqual(e("gia_kieu * so_canh", extras=(("U", "Uốn cành", 30000, None), ("N", "Nhuộm", None, 2))),
                         ["Giá 1 cành Leo lũa: 100.000 đ × 2 (Nhuộm) = 200.000 đ", "200.000 đ × 6 cành = 1.200.000 đ",
                          "+ Uốn cành: 30.000 đ × 6 cành = 180.000 đ"])                  # 1.380.000 = compute()
        self.assertEqual(e("(gia_kieu + 5000) * so_canh - so_cay * 1000")[1], "(100.000 đ + 5.000) × 6 cành − 3 cây × 1.000 = 627.000 đ")
        self.assertIn("chưa có giá 1 cành", e("gia_kieu * so_canh", price=None)[0])

    def test_compute(self):
        fl = [("V3", 2, 3)]                                                         # 3 plants, 6 spikes
        c = lambda f, style=150000: pricing.compute(f, style_price=style, flowers=fl)
        self.assertEqual(c("gia_kieu * so_canh"), 900000)
        self.assertEqual(c("gia_kieu * so_cay"), 450000)
        self.assertEqual(c("(gia_kieu + 100000) / 2"), 125000)
        self.assertIsNone(c("gia_kieu * so_canh", style=None))                     # a missing input: no guess
        self.assertEqual(c("so_canh * 2", style=None), 12)                          # style price unused: not needed
        self.assertIsNone(c("gia_kieu / 0"))
        self.assertIsNotNone(pricing.check("gia_chau + gia_kieu"))                  # the pot price is gone

    def test_dangerous_or_wrong_formulas_are_refused(self):
        for bad in ("__import__('os').system('x')", "gia_kieu.real", "gia_kieu ** 9", "open('f')", "x + 1", "", "1 +", "'a'",
                    "gia_kieu if 1 else 2", "[1]", "a" * 300, "lambda: 1", "True"):
            self.assertIsNotNone(pricing.check(bad), bad)
        self.assertIsNone(pricing.check("gia_kieu * so_canh"))
        self.assertIsNone(pricing.check("-(so_cay + 2.5) * 3"))

    def test_page_saves_previews_and_rejects(self):
        self.assertIn("gia_kieu * so_canh", self.client.get("/cong-thuc-gia").text)
        self.assertEqual(self.client.post("/cong-thuc-gia", data={"formula": "gia_kieu +", "save": "1"}).status_code, 422)
        self.assertEqual(self.client.post("/cong-thuc-gia", data={"formula": "gia_kieu * 3"}).status_code, 200)    # preview only
        self.assertEqual(pricing.formula(self.conn), "gia_kieu * so_canh")
        r = self.client.post("/cong-thuc-gia", data={"formula": "gia_kieu * 3", "save": "1"}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(pricing.formula(self.conn), "gia_kieu * 3")

    def test_reference_price_shows_in_table_detail_list_and_never_goes_out(self):
        self.client.post("/danh-muc", data={"kind": "style", "code": ["TT", "TC", "LL"], "name": ["Truyền thống", "Tiểu cảnh", "Leo lũa"],
                                            "active": ["TT", "TC", "LL"], "price": ["150.000", "", ""]})
        self.assertEqual(self.conn.execute("SELECT price FROM category WHERE code = 'TT'").fetchone()[0], 150000)
        pid, code = db.create_arrangement(self.conn, [("V3", 2, 3)], "TT")
        for page in (f"/p/{pid}", "/", "/bang"):
            self.assertIn("900.000 đ", self.client.get(page).text, page)             # flower price: 150.000 * 6 spikes
        other, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL")       # style LL has no price: "—"
        self.assertIn('<p class="pvalue">—</p>', self.client.get(f"/p/{other}").text)
        from app import search
        self.assertNotIn("900.000", search.detail(self.conn, pid)["text"])         # not in the customer description
        csv = self.client.get("/xuat-csv").text
        self.assertNotIn("1400000", csv)
        self.assertNotIn("500000", csv)
        self.assertNotIn("Giá", csv)

    def test_style_price_must_be_a_number(self):
        r = self.client.post("/danh-muc", data={"kind": "style", "code": ["TT"], "name": ["Truyền thống"], "active": ["TT"], "price": ["abc"]})
        self.assertEqual(r.status_code, 422)


if __name__ == "__main__":
    unittest.main()
