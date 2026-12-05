import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import api, db, quick
from app.main import create_app


def jpeg(color="red"):
    buf = io.BytesIO()
    Image.new("RGB", (600, 800), color).save(buf, "JPEG")
    return buf.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db_path, self.photos = root / "kho.db", root / "photos"
        self.client = TestClient(create_app(self.db_path, self.photos))
        self.conn = db.connect(self.db_path)
        self.addCleanup(self.conn.close)
        self.conn.execute("INSERT INTO category (kind, code, name) VALUES ('maker','KH','Khánh'),('maker','LAN','Lan'),('flower','V3','Trắng')")

    def parse(self, text):
        return quick.parse(self.conn, text, allow_price=True)


class Parse(Base):
    def test_plan_examples(self):
        r = self.parse("242 - 4 bầu - tc - anh khanh")
        self.assertEqual((r["flowers"], r["style"], r["maker"], r["code"], r["errors"]), ([["242", 1, 4]], "TC", "KH", "242-TC-12001", []))
        self.assertEqual(r["warnings"], ["Mã hoa mới: 242 (chưa có màu)"])
        r = self.parse("V3 x5 + A33 x10 - tt - bt - 1.5tr - chị lan")
        self.assertEqual((r["flowers"], r["style"], r["pot_type"], r["pot_price"], r["maker"], r["errors"]),
                         ([["V3", 1, 5], ["A33", 1, 10]], "TT", "BT", 1500000, "LAN", []))
        r = self.parse("V3 2v x3 - ll - khanh - thiệp sinh nhật")
        self.assertEqual((r["flowers"], r["internal"], r["note"], r["errors"]), ([["V3", 2, 3]], True, "thiệp sinh nhật", []))

    def test_count_and_price_spellings(self):
        for t in ("242 x4", "242 4c", "242 4 bầu", "242x4", "242 - x4", "242 - 4"):
            self.assertEqual(self.parse(t + " - tc")["flowers"], [["242", 1, 4]], t)
        for t, n in (("850k", 850000), ("1.5tr", 1500000), ("1tr5", 1500000), ("1.500.000đ", 1500000), ("1,5tr", 1500000)):
            self.assertEqual(self.parse(f"V3 x1 - ll - {t}")["pot_price"], n, t)
        r = quick.parse(self.conn, "V3 x1 - ll - 2tr")                              # staff: the price is ignored, with a warning
        self.assertEqual((r["pot_price"], r["errors"]), (None, []))
        self.assertTrue(any("chỉ admin" in w for w in r["warnings"]))

    def test_one_flower_per_line_or_joined_by_plus(self):
        want = [["3", 1, 11], ["S22M", 1, 11], ["243", 1, 6]]
        for text in ("3 - 11 cây" + chr(10) + "S22 M - 11 cây" + chr(10) + "243 - 6 cây" + chr(10) + "tt - anh khanh",
                     "3 - 11 cây + S22 M - 11 cây + 243 - 6 cây - tt - anh khanh"):
            r = self.parse(text)
            self.assertEqual((r["flowers"], r["style"], r["maker"], r["errors"]), (want, "TT", "KH", []), text)

    def test_spikes(self):
        for t in ("242 mini 4 bầu", "242 mini x4", "mini 242 4 cây", "242 - mini - 4 bầu", "242 2v 4 cây", "242 2 vòi 4 bầu", "242mini x4"):
            self.assertEqual(self.parse(t + " - tc")["flowers"], [["242", 2, 4]], t)
        for t in ("242 4 bầu", "242 4 cây", "242 1v 4 cây"):
            self.assertEqual(self.parse(t + " - tc")["flowers"], [["242", 1, 4]], t)
        self.assertEqual(self.parse("V3 mini x2 + A33 x3 - tc")["flowers"], [["V3", 2, 2], ["A33", 1, 3]])

    def test_errors_and_warnings(self):
        self.assertIn("Thiếu kiểu trồng (TT/TC/LL)", self.parse("V3 x4 - khanh")["errors"])
        self.assertTrue(any("500" in e for e in self.parse("V3 x4 - ll - 500")["errors"]))        # a bare number is never guessed
        self.assertIn("Không có thợ tên hung. Thêm ở /danh-muc", self.parse("V3 x4 - ll - anh Hưng")["errors"])
        self.assertIn("Chưa có thợ làm", self.parse("V3 x4 - ll")["warnings"])
        r = self.parse("V3 x4 - ll - khach dat tet")                                                # unknown part becomes a note
        self.assertEqual(r["note"], "khach dat tet")
        self.assertTrue(r["warnings"] and not r["errors"])
        self.assertTrue(self.parse("V3 - ll")["errors"])                                           # flower without a count
        self.assertTrue(self.parse("")["errors"])

    def test_catalog_is_read_fresh(self):
        self.assertEqual(self.parse("V3 x1 - ll - kh")["maker"], "KH")
        self.conn.execute("INSERT INTO category (kind, code, name) VALUES ('maker','HG','Hùng')")
        self.assertEqual(self.parse("V3 x1 - ll - a hùng")["maker"], "HG")


class Screen(Base):
    def test_fill_endpoint(self):
        j = self.client.post("/them/doc-nhanh", data={"text": "V3 x3 - ll - kh"}).json()
        self.assertEqual((j["flowers"], j["maker"], j["colors"]), ([["V3", 1, 3]], "KH", {"V3": "Trắng"}))
        self.assertIn('id="quicktext"', self.client.get("/them").text)

    def test_maker_saved_listed_and_colour_shown(self):
        r = self.client.post("/them", data={"style": "LL", "maker": "KH", "flower_code": ["v3"], "flower_spikes": ["1"],
                                            "flower_plants": ["3"]}, follow_redirects=False)
        pid = int(r.headers["location"].rsplit("/", 1)[1].split("?")[0])
        page = self.client.get(f"/p/{pid}").text
        self.assertIn("Khánh", page)
        self.assertIn("Trắng", page)
        self.assertEqual(self.client.get("/", params={"q": "trang"}).text.count(f"/p/{pid}"), 1)   # search by colour
        self.assertEqual(self.client.get("/", params={"q": "khanh"}).text.count(f"/p/{pid}"), 1)   # and by maker
        version = self.conn.execute("SELECT COALESCE(updated_at, '') FROM product WHERE id = ?", (pid,)).fetchone()[0]
        self.client.post(f"/p/{pid}/sua", data={"maker": "LAN", "version": version})
        self.assertEqual(self.conn.execute("SELECT maker FROM product WHERE id = ?", (pid,)).fetchone()[0], "LAN")
        self.assertEqual(self.conn.execute("SELECT action FROM change_log WHERE product_id = ?", (pid,)).fetchone()[0], "maker")

    def test_new_flower_code_joins_the_colour_list(self):
        db.create_arrangement(self.conn, [("A33", 1, 2)], "LL")
        self.assertEqual(self.conn.execute("SELECT name FROM category WHERE kind='flower' AND code='A33'").fetchone()[0], "")

    def test_catalog_page_edits_flower_colour(self):
        r = self.client.post("/danh-muc", data={"kind": "flower", "code": ["V3"], "name": ["Hồng"]}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(tuple(self.conn.execute("SELECT name, active FROM category WHERE kind='flower' AND code='V3'").fetchone()), ("Hồng", 1))


class Extras(Base):
    def test_extra_alone_or_after_the_flower(self):
        for line in ("v3 nhuộm - 3 cây - ll", "v3 - 3 cây - ll - nhuộm", "V3 NHUOM x3, ll"):
            j = quick.parse(self.conn, line)
            self.assertEqual((j["errors"], j["extras"], j["flowers"], j["style"]), ([], ["NHUOM"], [["V3", 1, 3]], "LL"), line)
        j = quick.parse(self.conn, "v3 - 3 cây - ll - uốn cành - nhuộm")
        self.assertEqual((j["errors"], j["extras"]), ([], ["UON", "NHUOM"]))
        self.assertEqual(quick.parse(self.conn, "v3 - 3 cây - ll")["extras"], [])

    def test_catalog_saves_factor_and_money(self):
        from app import catalog
        rows = [("UON", "Uốn cành", True), ("NHUOM", "Nhuộm", True)]
        self.assertEqual(catalog.save(self.conn, "extra", rows, prices={"UON": "30000", "NHUOM": ""}, factors={"UON": "", "NHUOM": "1,5"}), [])
        got = {r["code"]: (r["price"], r["factor"]) for r in catalog.listing(self.conn, "extra")}
        self.assertEqual(got, {"UON": (30000, None), "NHUOM": (None, 1.5)})
        self.assertTrue(catalog.save(self.conn, "extra", rows, factors={"UON": "abc", "NHUOM": ""}))      # refused, nothing changed

    def test_price_adds_per_spike_and_waits_for_a_price(self):
        from app import pricing
        fl = [("V3", 2, 3)]                                  # 6 spikes
        f = "gia_chau + gia_kieu * so_canh"
        c = lambda *x: pricing.compute(f, pot_price=100, style_price=10, flowers=fl, extras=x)
        uon, nhuom = ("UON", "Uốn cành", 30000, None), ("NHUOM", "Nhuộm", None, 2)
        self.assertEqual((c(), c(uon), c(nhuom), c(uon, nhuom)), (160, 160 + 180000, 100 + 20 * 6, 100 + 20 * 6 + 180000))
        self.assertIsNone(c(("X", "Chưa giá", None, None)))  # ticked but no price: no guess


class WriteApi(Base):
    def setUp(self):
        super().setUp()
        self.token = api.create_key(self.conn, "Javis", ["products", "write"])[1]
        self.read_only = api.create_key(self.conn, "Doc", ["products"])[1]

    def post(self, token=None, files=(), **data):
        data = {"text": "V3 x3 - ll - khanh", "message_id": "m1", "sender": "Hoa", **data}
        return self.client.post("/api/v1/nhap-nhanh", data=data, files=[("photos", f) for f in files],
                                headers={"Authorization": f"Bearer {token or self.token}"})

    def test_needs_write_scope(self):
        self.assertEqual(self.post(self.read_only).status_code, 403)
        self.assertEqual(self.client.post("/api/v1/nhap-nhanh", data={"text": "x"}).status_code, 401)

    def test_dry_run_creates_nothing(self):
        r = self.post(dry_run="1")
        self.assertEqual((r.status_code, r.json()["code"]), (200, "V3-LL-9001"))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM product").fetchone()[0], 0)

    def test_create_log_photos_and_duplicate(self):
        r = self.post(files=[("a.jpg", jpeg(), "image/jpeg")], text="V3 x3 - ll - khanh - có thiệp")
        self.assertEqual(r.status_code, 201, r.text)
        j = r.json()
        self.assertEqual((j["code"], j["photos"]), ("V3-LL-9001", ["V3-LL-9001_1"]))
        self.assertEqual(self.conn.execute("SELECT maker FROM product WHERE id = ?", (j["id"],)).fetchone()[0], "KH")
        self.assertEqual(self.conn.execute("SELECT shareable FROM photo").fetchone()[0], 0)          # "thiệp" = internal photo
        log = self.conn.execute("SELECT action, ip FROM change_log WHERE product_id = ?", (j["id"],)).fetchone()
        self.assertEqual(tuple(log), ("quick_created", "api:Javis:Hoa"))
        again = self.post()
        self.assertEqual((again.status_code, again.json()["duplicate"], again.json()["id"]), (200, True, j["id"]))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM product").fetchone()[0], 1)

    def test_errors_create_nothing(self):
        r = self.post(text="V3 x3 - khanh", message_id="m2")                                       # no style
        self.assertEqual(r.status_code, 422)
        self.assertIn("Thiếu kiểu trồng", r.json()["errors"][0])
        self.assertEqual(self.post(files=[("a.jpg", b"not a picture", "image/jpeg")], message_id="m3").status_code, 422)
        self.assertEqual(self.post(message_id="").status_code, 422)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM product").fetchone()[0], 0)
