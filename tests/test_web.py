import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import db, images, search
from app.main import create_app


class Lookup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)            # registered first, so it runs after other cleanups (conn.close)
        root = Path(self.tmp.name)
        self.photos = root / "photos"
        self.db_path = root / "kho.db"
        jpg = root / "x.jpg"
        Image.new("RGB", (900, 1200), (120, 40, 160)).save(jpg)

        conn = db.connect(self.db_path)
        db.migrate(conn)
        # A: V3 x3, leo lũa, one sendable photo + one internal-only photo
        self.a, self.code_a = db.create_arrangement(conn, [("V3", 1, 3)], "LL", pot_type="GS", retail_price=1500000, wholesale_price=1100000)
        images.add_photo(conn, self.a, jpg, self.photos)
        images.add_photo(conn, self.a, jpg, self.photos, shareable=0, postable=0)
        # B: mix, tiểu cảnh, no price, no photo
        self.b, self.code_b = db.create_arrangement(conn, [("V3", 1, 5), ("A33", 2, 4)], "TC")
        # C: hidden
        self.c, self.code_c = db.create_arrangement(conn, [("HPT", 1, 9)], "TT", retail_price=500000)
        conn.execute("UPDATE product SET hidden = 1 WHERE id = ?", (self.c,))
        conn.close()
        self.client = TestClient(create_app(self.db_path, self.photos))

    def test_list_search_and_filters(self):
        r = self.client.get("/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.code_a, r.text)
        self.assertIn(self.code_b, r.text)
        self.assertNotIn(self.code_c, r.text)                      # hidden products never listed
        self.assertIn("2 mẫu", r.text)
        self.assertIn("Chưa có ảnh", r.text)                        # B has no sendable photo
        self.assertIn(f"/img/{self.code_a}_1?size=thumb", r.text)   # A's main photo is #1, not the internal #2

        def codes(**params):
            text = self.client.get("/", params=params).text
            return [c for c in (self.code_a, self.code_b) if c in text]

        self.assertEqual(codes(q="v3-9"), [self.code_a])             # partial code
        self.assertEqual(codes(q="a33"), [self.code_b])              # any flower line
        self.assertEqual(codes(q="leo lũa"), [self.code_a])          # style name
        self.assertEqual(codes(style="TC"), [self.code_b])
        self.assertEqual(codes(flower="V3"), [self.code_a, self.code_b])
        self.assertEqual(codes(pot="GS"), [self.code_a])
        self.assertEqual(codes(pmin="1.000.000"), [self.code_a])     # price filter skips items without price
        self.assertEqual(codes(pmax="1000000"), [])
        self.assertIn("Không có mẫu nào khớp", self.client.get("/", params={"q": "zzz"}).text)
        self.assertEqual(self.client.get("/", params={"q": "%"}).text.count('class="card"'), 0)   # LIKE wildcards escaped

    def test_detail_hides_wholesale_and_internal_photo(self):
        r = self.client.get(f"/p/{self.a}")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Lan leo lũa – V3 ×3 – chậu Gốm sứ khác", r.text)
        self.assertIn("1.500.000đ", r.text)
        self.assertNotIn("1.100.000", r.text)                       # wholesale price hidden (price_visibility = retail)
        self.assertIn(f"/img/{self.code_a}_1", r.text)
        self.assertNotIn(f"/img/{self.code_a}_2", r.text)           # internal-only photo not listed
        self.assertIn("Liên hệ", self.client.get(f"/p/{self.b}").text)   # no price
        self.assertEqual(self.client.get(f"/p/{self.c}").status_code, 404)   # hidden
        self.assertEqual(self.client.get("/p/9999").status_code, 404)

    def test_wholesale_shown_only_when_collection_allows(self):
        conn = db.connect(self.db_path)
        conn.execute("UPDATE collection SET price_visibility = 'all' WHERE code = 'lan'")
        conn.close()
        self.assertIn("1.100.000đ", self.client.get(f"/p/{self.a}").text)

    def test_image_endpoint_enforces_rules(self):
        ok = self.client.get(f"/img/{self.code_a}_1")
        self.assertEqual((ok.status_code, ok.headers["content-type"]), (200, "image/jpeg"))
        self.assertEqual(self.client.get(f"/img/{self.code_a}_1?size=thumb").status_code, 200)
        self.assertEqual(self.client.get(f"/img/{self.code_a}_2").status_code, 404)    # shareable = 0
        self.assertEqual(self.client.get("/img/nope_1").status_code, 404)
        self.assertEqual(self.client.get("/photos/goc/x.jpg").status_code, 404)        # originals are not served

    def test_copy_text(self):
        conn = db.connect(self.db_path)
        self.addCleanup(conn.close)
        d = search.detail(conn, self.a)
        self.assertEqual(d["text"], f"Lan leo lũa – V3 ×3 – chậu Gốm sứ khác\nGiá: 1.500.000đ\nMã: {self.code_a}")
        self.assertEqual((d["plants"], d["spikes"]), (3, 3))


if __name__ == "__main__":
    unittest.main()
