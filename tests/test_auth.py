import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import auth, db
from app.main import create_app


class OwnerLogin(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.client = TestClient(create_app(root / "kho.db", root / "photos"))
        self.conn = db.connect(root / "kho.db")
        self.addCleanup(self.conn.close)

    def test_open_until_a_password_is_set(self):
        self.assertEqual(self.client.get("/danh-muc").status_code, 200)

    def test_owner_pages_need_login_but_lookup_does_not(self):
        auth.set_password(self.conn, "secret1")
        self.assertEqual(self.client.get("/").status_code, 200)
        r = self.client.get("/he-thong", follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/dang-nhap?next=%2Fhe-thong"))
        self.assertEqual(self.client.post("/cau-hinh-api/khoa", data={"name": "x"}).status_code, 403)

    def test_login_wrong_and_right(self):
        auth.set_password(self.conn, "secret1")
        self.assertEqual(self.client.post("/dang-nhap", data={"password": "no", "next": "/he-thong"}).status_code, 401)
        r = self.client.post("/dang-nhap", data={"password": "secret1", "next": "/he-thong"}, follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/he-thong"))
        self.assertEqual(self.client.get("/he-thong").status_code, 200)             # cookie kept by the client
        self.assertEqual(self.client.post("/dang-nhap", data={"password": "secret1", "next": "//evil.com"},
                                          follow_redirects=False).headers["location"], "/")

    def test_staff_cannot_hide_or_delete_photos(self):
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL")
        auth.set_password(self.conn, "secret1")
        self.client.post(f"/p/{pid}/sua", data={"hide": "1", "version": ""})
        self.assertEqual(self.conn.execute("SELECT hidden FROM product WHERE id = ?", (pid,)).fetchone()[0], 0)
