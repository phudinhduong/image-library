import socket
import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app import catalog, db, system
from app.main import create_app


class WebCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)                # registered first: runs after the connections are closed
        root = Path(self.tmp.name)
        self.db_path, self.photos = root / "kho.db", root / "photos"
        self.client = TestClient(create_app(self.db_path, self.photos))
        self.conn = db.connect(self.db_path)
        self.addCleanup(self.conn.close)


class Layout(WebCase):
    def test_every_page_has_header_nav_and_footer(self):
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL")
        for url, current in (("/", "Tra cứu"), (f"/p/{pid}", "Tra cứu"), ("/them", "Thêm"), ("/danh-muc", "Quản trị"),
                             ("/he-thong", "Quản trị"), ("/huong-dan", "Quản trị")):
            r = self.client.get(url)
            self.assertEqual(r.status_code, 200, url)
            for href in ('href="/"', 'href="/them"', 'href="/danh-muc"', 'href="/he-thong"', 'href="/huong-dan"'):
                self.assertIn(href, r.text, (url, href))
            self.assertIn('<header class="site">', r.text)
            self.assertIn('<footer class="site-foot">', r.text)
            self.assertEqual(r.text.count('aria-current="page"'), 1, url)                # exactly one highlighted item
            self.assertRegex(r.text, rf'aria-current="page">{current}')
        self.assertIn("1 mẫu", self.client.get("/").text)                               # footer counter

    def test_footer_backup_state(self):
        self.assertIn("Chưa có bản sao lưu nào", self.client.get("/").text)
        db.backup(self.conn, self.db_path.parent / "backups")                           # today
        text = self.client.get("/").text
        self.assertIn("Sao lưu gần nhất", text)
        self.assertIn('class="chip ok"', text)

    def test_backup_chip_only_for_admin_and_admin_menu_grouped(self):
        from tests import login_as
        self.assertIn('class="navmore"', self.client.get("/").text)
        login_as(self.client, "user")
        page = self.client.get("/").text
        self.assertNotIn("sao lưu", page.lower())
        self.assertNotIn("navmore", page)

    def test_skip_link_text_size_and_system_status(self):
        page = self.client.get("/").text
        for needle in ('class="skip"', 'id="content"', 'id="zoombtn"'):
            self.assertIn(needle, page)
        system_page = self.client.get("/he-thong").text
        self.assertIn("Tình trạng", system_page)
        self.assertIn("Ổ đĩa còn trống", system_page)

    def test_catalog_rows_are_saved_in_page_order(self):
        self.client.post("/danh-muc", data={"kind": "style", "code": ["LL", "TC", "TT"], "name": ["Leo lũa", "Tiểu cảnh", "Truyền thống"],
                                            "active": ["LL", "TC", "TT"]}, headers={"Referer": "http://testserver/danh-muc"})
        order = [r[0] for r in self.conn.execute("SELECT code FROM category WHERE kind = 'style' ORDER BY sort_order")]
        self.assertEqual(order, ["LL", "TC", "TT"])

    def test_backup_state_thresholds(self):
        today = date(2026, 11, 12)
        for days_old, state in ((0, "ok"), (1, "ok"), (2, "warn"), (5, "warn")):
            folder = Path(self.tmp.name) / f"case{days_old}"
            db.backup(self.conn, folder / "backups", today=today - timedelta(days=days_old))
            got, text = system.backup_state(folder / "kho.db", today)
            self.assertEqual(got, state, (days_old, text))
            if days_old == 5:
                self.assertIn("Chưa sao lưu 5 ngày", text)

    def test_system_page(self):
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        hidden, _ = db.create_arrangement(self.conn, [("A33", 1, 2)], "TC")
        db.set_hidden(self.conn, hidden)
        r = self.client.get("/he-thong")
        self.assertEqual(r.status_code, 200)
        self.assertRegex(r.text, r"http://[\d.]+:8000")                                   # address for staff
        self.assertIn("Mẫu đang hiện", r.text)
        self.assertIn("Phiên bản dữ liệu", r.text)

    def test_guide_page_renders_the_markdown_file(self):
        r = self.client.get("/huong-dan")
        self.assertEqual(r.status_code, 200)
        self.assertIn("<h2>", r.text)
        self.assertIn("Tìm mẫu", r.text)


class Catalog(WebCase):
    def codes(self, kind):
        return [c["code"] for c in catalog.listing(self.conn, kind)]

    def test_add_rename_hide_keeps_old_products(self):
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL", pot_type="BT")
        self.assertEqual(catalog.save(self.conn, "style", [("TT", "Truyền thống", True), ("TC", "Tiểu cảnh", True),
                                                          ("LL", "Leo lũa", True)], "ng", "Ngâm nước"), [])
        self.assertIn("NG", self.codes("style"))                                          # code upper-cased
        self.assertIn(("NG", "Ngâm nước"), search_styles(self.conn))
        self.assertIn("Ngâm nước", self.client.get("/them").text)                         # appears in the add form
        # hide "Leo lũa": gone from the form, still shown on the product that uses it
        self.assertEqual(catalog.save(self.conn, "style", [("LL", "Leo lũa", False)]), [])
        self.assertNotIn(("LL", "Leo lũa"), search_styles(self.conn))
        self.assertIn("Lan leo lũa", self.client.get(f"/p/{pid}").text)
        # rename a pot type
        self.assertEqual(catalog.save(self.conn, "pot_type", [("BT", "Bát Tràng (cũ)", True)]), [])
        self.assertIn("Bát Tràng (cũ)", self.client.get(f"/p/{pid}").text)

    def test_errors_change_nothing(self):
        before = catalog.listing(self.conn, "style")
        for rows, code, name, expect in (
                ([("TT", "Đổi tên", True)], "TT", "x", "đã có"),                          # duplicate code
                ([("TT", "Đổi tên", True)], "TOOLONG", "x", "1 đến 4"),                    # bad code
                ([("TT", "Đổi tên", True)], "A B", "x", "1 đến 4"),
                ([("TT", "Đổi tên", True)], "ZZ", "", "Nhập tên"),                        # new code without a name
                ([("TT", "  ", True)], "", "", "tên không được để trống"),                 # blank name
                ([("TT", "a", False), ("TC", "b", False), ("LL", "c", False)], "", "", "ít nhất một")):
            errors = catalog.save(self.conn, "style", rows, code, name)
            self.assertTrue(any(expect in e for e in errors), (expect, errors))
            self.assertEqual(catalog.listing(self.conn, "style"), before)               # nothing was written

    def test_usage_count(self):
        db.create_arrangement(self.conn, [("V3", 1, 3)], "LL", pot_type="BT")
        db.create_arrangement(self.conn, [("V3", 1, 4)], "LL")
        used = {r["code"]: r["used"] for r in catalog.listing(self.conn, "style")}
        self.assertEqual((used["LL"], used["TT"]), (2, 0))
        self.assertEqual({r["code"]: r["used"] for r in catalog.listing(self.conn, "pot_type")}["BT"], 1)

    def test_page_and_form(self):
        r = self.client.get("/danh-muc")
        self.assertEqual(r.status_code, 200)
        for text in ("Kiểu trồng", "Loại chậu", "Leo lũa", "Bát Tràng"):
            self.assertIn(text, r.text)
        ok = self.client.post("/danh-muc", data={"kind": "style", "code": ["TT"], "name": ["Truyền thống"], "active": ["TT"],
                                                 "new_code": "xx", "new_name": "Kiểu mới"}, follow_redirects=False)
        self.assertEqual((ok.status_code, ok.headers["location"]), (303, "/danh-muc?saved=style"))
        self.assertIn("XX", self.codes("style"))
        bad = self.client.post("/danh-muc", data={"kind": "style", "code": ["TT"], "name": ["Truyền thống"], "active": ["TT"],
                                                  "new_code": "TT", "new_name": "Trùng"})
        self.assertEqual(bad.status_code, 422)
        self.assertIn("đã có", bad.text)
        self.assertIn('value="Trùng"', bad.text)                                          # typed value kept
        self.assertEqual(self.client.post("/danh-muc", data={"kind": "nope"}).status_code, 404)

    def test_edit_page_keeps_a_pot_type_that_is_no_longer_active(self):
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC", pot_type="NH")
        catalog.save(self.conn, "pot_type", [("NH", "Nhựa", False)])
        page = self.client.get(f"/p/{pid}/sua").text
        self.assertIn("(không còn dùng)", page)
        self.client.post(f"/p/{pid}/sua", data={"pot_type": "NH", "photo_id": []}, follow_redirects=False)
        self.assertEqual(self.conn.execute("SELECT pot_type FROM product WHERE id = ?", (pid,)).fetchone()[0], "NH")


def search_styles(conn):
    from app import search
    return search.filter_options(conn)["styles"]


class Restore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "kho.db"
        self.conn = db.connect(self.path)
        db.migrate(self.conn)
        db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        self.backup = db.backup(self.conn, self.path.parent / "backups")
        db.create_arrangement(self.conn, [("A33", 1, 5)], "TC")             # made after the backup
        self.conn.close()

    def codes(self, path):
        c = sqlite3.connect(path)
        try:
            return [r[0] for r in c.execute("SELECT code FROM product ORDER BY id")]
        finally:
            c.close()

    def test_restore_brings_back_the_backup_and_keeps_the_current_file(self):
        self.assertEqual(self.codes(self.path), ["V3-TC-9001", "A33-TC-15001"])
        kept = db.restore(self.backup, self.path)
        self.assertEqual(self.codes(self.path), ["V3-TC-9001"])
        self.assertEqual(self.codes(kept), ["V3-TC-9001", "A33-TC-15001"])          # nothing is lost
        self.assertEqual(db.newest_backup(self.path), self.backup)
        c = sqlite3.connect(self.path)
        self.addCleanup(c.close)
        self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_refuses_while_the_server_is_running(self):
        srv = socket.socket()
        self.addCleanup(srv.close)
        srv.bind(("127.0.0.1", 0))
        srv.listen()
        with self.assertRaises(RuntimeError):
            db.restore(self.backup, self.path, server_port=srv.getsockname()[1])
        self.assertEqual(self.codes(self.path), ["V3-TC-9001", "A33-TC-15001"])    # untouched

    def test_refuses_a_damaged_backup_and_leaves_the_database_alone(self):
        bad = Path(self.tmp.name) / "bad.db"
        bad.write_bytes(b"this is not a database" * 100)
        with self.assertRaises((RuntimeError, sqlite3.DatabaseError)):
            db.restore(bad, self.path)
        self.assertEqual(self.codes(self.path), ["V3-TC-9001", "A33-TC-15001"])


if __name__ == "__main__":
    unittest.main()
