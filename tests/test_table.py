import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from tests import login_as

from app import auth, db, search
from app.main import create_app


class Table(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db_path = root / "kho.db"
        self.client = TestClient(create_app(self.db_path, root / "photos"))
        self.conn = db.connect(self.db_path)
        self.addCleanup(self.conn.close)
        self.conn.execute("INSERT INTO category (kind, code, name) VALUES ('maker','KH','Khánh'),('flower','V3','Trắng'),('flower','A33','Tím')")
        self.a = db.create_arrangement(self.conn, [("V3", 1, 4)], "LL", maker="KH", pot_price=900000)
        self.b = db.create_arrangement(self.conn, [("A33", 1, 2)], "TC", pot_price=1500000)
        self.c = db.create_arrangement(self.conn, [("V3", 1, 1)], "TT")
        db.set_hidden(self.conn, self.c[0])

    def codes(self, **kw):
        return [r["code"] for r in search.table(self.conn, **kw)[0]]

    def test_filters(self):
        self.assertEqual(sorted(self.codes()), sorted([self.a[1], self.b[1]]))                       # hidden left out
        self.assertEqual(self.codes(maker="KH"), [self.a[1]])
        self.assertEqual(self.codes(color="trắng"), [self.a[1]])
        self.assertEqual(self.codes(q="tim"), [self.b[1]])
        self.assertEqual(self.codes(status="hidden"), [self.c[1]])
        self.assertEqual(len(self.codes(status="all")), 3)
        self.assertEqual(self.codes(photo="yes"), [])
        self.assertEqual(len(self.codes(photo="no")), 2)
        self.assertEqual(self.codes(price_min=1000000), [self.b[1]])
        self.assertEqual(self.codes(created_from="2999-01-01"), [])
        self.assertEqual(len(self.codes(created_to="2999-01-01")), 2)

    def test_sort_total_and_bad_sort_key(self):
        self.assertEqual(self.codes(sort="pot_price"), [self.a[1], self.b[1]])
        self.assertEqual(self.codes(sort="-pot_price"), [self.b[1], self.a[1]])
        self.assertEqual(search.table(self.conn, sort="x; DROP TABLE product")[1:], (2, 6))         # unknown key: default order
        rows, total, plants = search.table(self.conn, page=2, page_size=1)
        self.assertEqual((len(rows), total, plants), (1, 2, 6))

    def test_page_and_csv(self):
        r = self.client.get("/bang", params={"maker": "KH", "sort": "-plants"})
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.a[1], r.text)
        self.assertNotIn(self.b[1], r.text)
        self.assertIn("Tìm thấy 1 mẫu", r.text)
        csv = self.client.get("/xuat-csv", params={"maker": "KH"})
        self.assertIn(self.a[1], csv.text)
        self.assertNotIn(self.b[1], csv.text)
        self.assertIn("Khánh", csv.text)

    def test_table_columns_and_staff_view(self):
        page = self.client.get("/bang").text                                                         # admin
        self.assertIn("Giá chậu hoa tham khảo", page)
        self.assertIn("Giá chậu", page)
        self.assertNotIn("Giá lẻ", page)
        self.assertNotIn("Tổng giá", page)
        self.assertIn("/xuat-csv", page)
        login_as(self.client, "user")
        page = self.client.get("/bang").text
        self.assertNotIn("/xuat-csv", page)
        self.assertEqual(self.client.get("/xuat-csv").status_code, 403)

    def edit(self, pid, field, value):
        return self.client.post("/bang/sua", data={"pid": pid, "field": field, "value": value})

    def test_inline_edit_saves_logs_and_validates(self):
        pid = self.a[0]
        r = self.edit(pid, "pot_price", "1.200.000đ")
        self.assertEqual((r.status_code, r.json()), (200, {"value": 1200000}))
        self.assertEqual(search.edit_view(self.conn, pid)["pot_price"], 1200000)
        self.assertEqual(db.change_history(self.conn, pid)[0]["new"], "1200000")
        self.edit(pid, "pot_price", "1200000")                                                         # same value: no new log line
        self.assertEqual(len(db.change_history(self.conn, pid)), 1)
        self.assertEqual(self.edit(pid, "pot_price", "abc").status_code, 422)
        self.assertEqual(search.edit_view(self.conn, pid)["pot_price"], 1200000)
        self.assertEqual(self.edit(pid, "pot_price", "").json(), {"value": None})                       # emptying a price is allowed
        self.assertEqual(self.edit(pid, "note", "  chậu sóng ").json(), {"value": "chậu sóng"})
        self.assertEqual(self.edit(pid, "pot_type", "BT").status_code, 403)                          # only price and note
        self.assertEqual(self.edit(self.c[0], "note", "x").status_code, 404)                         # hidden product

    def test_inline_pot_price_is_admin_only(self):
        login_as(self.client, "user")
        self.assertEqual(self.edit(self.a[0], "pot_price", "1").status_code, 403)
        self.assertEqual(self.edit(self.a[0], "note", "ok").status_code, 200)                         # staff still edit notes


    def test_edit_button_popup_and_photo_column(self):
        page = self.client.get("/bang").text
        self.assertIn('data-edit="', page)                    # a Sửa button on every row
        self.assertIn('id="editdlg"', page)                   # the pop-up the edit page opens in
        self.assertIn('id="thumbtoggle"', page)               # show / hide photos
        self.assertIn('data-col="thumb"', page)
        pid = self.conn.execute("SELECT id FROM product").fetchone()[0]
        embedded = self.client.get(f"/p/{pid}/sua?embed=1").text
        self.assertIn('<body class="embed">', embedded)
        self.assertIn("data-embed-close", embedded)
        self.assertIn('action="/p/%d/sua?embed=1"' % pid, embedded)
