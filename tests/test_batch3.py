"""Đợt 3: sort, wider search, plants/spikes and tag filters, tags, bulk prices, CSV, trash."""
import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import db, images, search
from app.main import create_app


def jpeg(color="red"):
    b = io.BytesIO()
    Image.new("RGB", (400, 300), color).save(b, "JPEG")
    return b.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.photos = root / "photos"
        self.client = TestClient(create_app(root / "kho.db", self.photos))
        self.conn = db.connect(root / "kho.db")
        self.addCleanup(self.conn.close)
        self.a, self.ca = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL", pot_type="BT", pot_price=3000000, note="khai truong")
        self.b, self.cb = db.create_arrangement(self.conn, [("HPT", 2, 5)], "TC", pot_price=1000000)
        self.c, self.cc = db.create_arrangement(self.conn, [("A33", 1, 2)], "TT")      # no price

    def codes(self, **kw):
        return [i["code"] for i in search.search(self.conn, **kw)[0]]


class Filters(Base):
    def test_sort_by_price_puts_unpriced_last(self):
        self.assertEqual(self.codes(sort="gia-tang"), [self.cb, self.ca, self.cc])
        self.assertEqual(self.codes(sort="gia-giam"), [self.ca, self.cb, self.cc])
        self.assertEqual(self.codes(), [self.cc, self.cb, self.ca])

    def test_search_finds_note_and_pot_type(self):
        self.assertEqual(self.codes(q="khai trương"), [self.ca])
        self.assertEqual(self.codes(q="bát tràng"), [self.ca])

    def test_plants_and_spikes(self):
        self.assertEqual(self.codes(plants=5), [self.cb])
        self.assertEqual(self.codes(spikes=10), [self.cb])
        self.assertEqual(self.codes(plants=3, spikes=3), [self.ca])

    def test_tags_filter_and_edit_page(self):
        old, new = db.set_tags(self.conn, self.a, ["tet"], "20/10")
        self.assertEqual((old, new), ([], ["2010", "tet"]))
        self.assertEqual(self.codes(tag="tet"), [self.ca])
        self.assertEqual(self.codes(tag="2010"), [self.ca])
        self.assertEqual(self.codes(tag="chia-buon"), [])
        self.assertIn("Tết", self.client.get(f"/p/{self.a}").text)
        self.assertIn("tag=tet", self.client.get("/", params={"tag": "tet"}).request.url.query.decode())

    def test_page_accepts_the_new_filters(self):
        r = self.client.get("/", params={"sort": "gia-tang", "plants": "5", "spikes": "10", "tag": "tet"})
        self.assertEqual(r.status_code, 200)


class BulkPriceAndCsv(Base):
    def post(self, **data):
        data = {"ids": f"{self.a},{self.b},{self.c}", "mode": "pct", "value": "10", **data}
        return self.client.post("/gia-hang-loat", data=data, follow_redirects=False)

    def price(self, pid):
        return self.conn.execute("SELECT pot_price FROM product WHERE id = ?", (pid,)).fetchone()[0]

    def test_preview_changes_nothing(self):
        r = self.post()
        self.assertEqual(r.status_code, 200)
        self.assertIn("3.300.000", r.text)
        self.assertEqual(self.price(self.a), 3000000)

    def test_percent_applies_rounded_and_skips_unpriced(self):
        self.assertEqual(self.post(confirm="1").status_code, 303)
        self.assertEqual((self.price(self.a), self.price(self.b), self.price(self.c)), (3300000, 1100000, None))
        self.assertIn("3000000 → 3300000", self.client.get(f"/p/{self.a}/sua").text)

    def test_set_price_and_bad_input(self):
        self.post(mode="set", value="1.500.000", confirm="1")
        self.assertEqual((self.price(self.a), self.price(self.c)), (1500000, 1500000))
        self.assertEqual(self.post(value="abc").status_code, 422)

    def test_csv_has_header_bom_and_rows(self):
        r = self.client.get("/xuat-csv")
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.content.startswith(b"\xef\xbb\xbf"))
        self.assertIn(self.ca, r.text)
        self.assertEqual(len(r.text.strip().splitlines()), 4)


class Trash(Base):
    def add(self, color="red"):
        p = Path(self.tmp.name) / f"{color}.jpg"
        p.write_bytes(jpeg(color))
        return images.add_photo(self.conn, self.a, p, self.photos)

    def test_restore_gets_a_new_number_and_empties_the_folder(self):
        code = self.add()
        ph = self.conn.execute("SELECT id FROM photo WHERE photo_code = ?", (code,)).fetchone()[0]
        images.delete_photo(self.conn, self.photos, ph)
        self.assertEqual([t["photo_code"] for t in images.trash_list(self.photos)], [code])
        self.assertIn(code, self.client.get("/thung-rac").text)
        self.assertEqual(self.client.get(f"/thung-rac/img/{code}").status_code, 200)
        self.assertEqual(self.client.post("/thung-rac/khoi-phuc", data={"name": code}, follow_redirects=False).status_code, 303)
        self.assertEqual(self.conn.execute("SELECT photo_code FROM photo").fetchone()[0], self.ca + "_2")
        self.assertEqual(images.trash_list(self.photos), [])

    def test_full_size_view_and_restore_several_at_once(self):
        names = []
        for color in ("red", "blue"):
            code = self.add(color)
            ph = self.conn.execute("SELECT id FROM photo WHERE photo_code = ?", (code,)).fetchone()[0]
            images.delete_photo(self.conn, self.photos, ph)
            names.append(code)
        self.assertEqual(self.client.get(f"/thung-rac/anh/{names[0]}").status_code, 200)
        self.assertEqual(self.client.get("/thung-rac/anh/..%2F..").status_code, 404)
        r = self.client.post("/thung-rac/khoi-phuc", data={"name": list(dict.fromkeys(t["name"] for t in images.trash_list(self.photos)))},
                             follow_redirects=False)
        self.assertEqual((r.status_code, r.headers["location"]), (303, "/thung-rac?saved=restored&n=2"))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM photo").fetchone()[0], 2)

    def test_names_cannot_leave_the_trash_folder(self):
        self.assertEqual(self.client.get("/thung-rac/img/..%2F..").status_code, 404)
        self.assertEqual(self.client.post("/thung-rac/khoi-phuc", data={"name": "../x"}).status_code, 422)

    def test_purge_only_old(self):
        code = self.add()
        images.delete_photo(self.conn, self.photos, self.conn.execute("SELECT id FROM photo").fetchone()[0])
        self.assertEqual(images.purge_trash(self.photos), 0)
        self.assertEqual(images.purge_trash(self.photos, days=-1), 1)
        self.assertEqual(images.trash_list(self.photos), [])

    def test_same_code_deleted_twice_keeps_both(self):
        for _ in range(2):
            code = self.add()
            images.delete_photo(self.conn, self.photos, self.conn.execute("SELECT id FROM photo").fetchone()[0])
        self.assertEqual(len(images.trash_list(self.photos)), 2)
