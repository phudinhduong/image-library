import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import db, entry
from app.main import create_app


def jpeg(color, size=(600, 800)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


class Parse(unittest.TestCase):
    def test_flowers(self):
        self.assertEqual(entry.parse_flowers(["v3", "", "V3", "a33"], ["1", "1", "1", "2"], ["2", "", "3", "4"]),
                         ([("V3", 1, 5), ("A33", 2, 4)], []))                 # merged, blank row skipped, upper-cased
        for codes, spikes, plants in ((["V-3"], ["1"], ["1"]), (["V3"], ["3"], ["1"]), (["V3"], ["1"], ["0"]),
                                      (["V3"], ["1"], ["x"]), (["V3"], ["1"], [""]), ([""], ["1"], [""])):
            flowers, errors = entry.parse_flowers(codes, spikes, plants)
            self.assertTrue(errors and not flowers, (codes, spikes, plants))

    def test_prices(self):
        self.assertEqual(entry.parse_int("1.500.000", "x"), (1500000, None))
        self.assertEqual(entry.parse_int("1.500.000đ", "x"), (1500000, None))
        self.assertEqual(entry.parse_int("2 000 VND", "x"), (2000, None))
        self.assertEqual(entry.parse_int(" ", "x"), (None, None))
        self.assertIsNotNone(entry.parse_int("-5", "Giá chậu")[1])
        self.assertIsNotNone(entry.parse_int("abc", "Giá chậu")[1])


class AddScreen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)               # registered first: runs after the connections are closed
        root = Path(self.tmp.name)
        self.db_path, self.photos = root / "kho.db", root / "photos"
        self.client = TestClient(create_app(self.db_path, self.photos))
        self.conn = db.connect(self.db_path)
        self.addCleanup(self.conn.close)

    def count(self, table="product"):
        return self.conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    def post(self, files=(), **over):
        data = {"style": "LL", "flower_code": ["v3"], "flower_spikes": ["1"], "flower_plants": ["3"], "note": "chậu sóng"}
        data.update(over)
        return self.client.post("/them", data=data, files=[("photos", f) for f in files], follow_redirects=False)

    def test_form_page(self):
        r = self.client.get("/them")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Leo lũa", r.text)
        self.assertIn('name="flower_code"', r.text)
        self.assertIn('enctype="multipart/form-data"', r.text)

    def test_preview_does_not_consume_the_counter(self):
        q = {"style": "LL", "flower_code": ["v3"], "flower_spikes": ["1"], "flower_plants": ["3"]}
        for _ in range(2):
            self.assertEqual(self.client.get("/them/ma", params=q).json(), {"code": "V3-LL-9001"})
        self.assertEqual(self.count("group_counter"), 0)
        self.post()
        self.assertEqual(self.client.get("/them/ma", params=q).json(), {"code": "V3-LL-9002"})
        self.assertIn("error", self.client.get("/them/ma", params={**q, "style": ""}).json())
        self.assertIn("error", self.client.get("/them/ma", params={**q, "flower_plants": ["0"]}).json())

    def test_save_with_photos_main_and_internal(self):
        a, b = ("a.jpg", jpeg("red"), "image/jpeg"), ("b.jpg", jpeg("blue"), "image/jpeg")
        r = self.post(files=[a, b], main="1", internal=["0"])                  # b is main, a is internal-only
        self.assertEqual(r.status_code, 303)
        row = self.conn.execute("SELECT id, code, style, note FROM product").fetchone()
        self.assertEqual(r.headers["location"], f"/p/{row['id']}?moi=1")
        self.assertEqual(tuple(row)[1:], ("V3-LL-9001", "LL", "chậu sóng"))
        photos = {p["photo_code"]: p for p in self.conn.execute("SELECT * FROM photo")}
        self.assertEqual(set(photos), {"V3-LL-9001_1", "V3-LL-9001_2"})
        self.assertEqual(photos["V3-LL-9001_1"]["old_filename"], "b.jpg")      # chosen main photo became _1
        self.assertIsNone(photos["V3-LL-9001_1"]["shareable"])                  # collection default
        self.assertEqual((photos["V3-LL-9001_2"]["shareable"], photos["V3-LL-9001_2"]["postable"]), (0, 0))
        for p in photos.values():
            self.assertTrue((self.photos / p["stamped_path"]).is_file())
        page = self.client.get(f"/p/{row['id']}?moi=1").text                          # staff view hides the internal one
        self.assertIn("/img/V3-LL-9001_1", page)
        self.assertNotIn("/img/V3-LL-9001_2", page)

    def test_save_without_photos_and_merged_flower_lines(self):
        r = self.post(flower_code=["v3", "V3", "a33"], flower_spikes=["1", "1", "2"], flower_plants=["2", "3", "4"])
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.conn.execute("SELECT code FROM product").fetchone()[0], "MIX-LL-39001")   # (5 + 8) * 3
        self.assertEqual([tuple(x) for x in self.conn.execute("SELECT flower_code, spikes, plants FROM product_flower ORDER BY position")],
                         [("V3", 1, 5), ("A33", 2, 4)])
        self.assertEqual(self.count("photo"), 0)

    def test_validation_errors_create_nothing_and_keep_input(self):
        r = self.post(style="", flower_code=["V-3"], flower_plants=["3"])
        self.assertEqual(r.status_code, 422)
        for msg in ("Chọn kiểu trồng", "mã hoa chỉ gồm chữ và số"):
            self.assertIn(msg, r.text)
        self.assertIn("chậu sóng", r.text)                                              # the note is kept in the form
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.count("group_counter"), 0)

    def test_bad_uploads_create_nothing(self):
        for f, msg in ((("x.jpg", b"not an image", "image/jpeg"), "bị hỏng"),
                       (("x.exe", b"MZ", "application/octet-stream"), "chỉ nhận")):
            r = self.post(files=[("a.jpg", jpeg("red"), "image/jpeg"), f])
            self.assertEqual(r.status_code, 422)
            self.assertIn(msg, r.text)
            self.assertEqual((self.count(), self.count("photo")), (0, 0))              # the good photo is not stored either

    def test_tampered_style_is_rejected(self):
        r = self.post(style="ZZ")
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.count(), 0)

    def test_saved_banner_and_similar_copy(self):
        self.post()
        pid = self.conn.execute("SELECT id FROM product").fetchone()[0]
        self.assertIn("Đã lưu", self.client.get(f"/p/{pid}?moi=1").text)
        self.assertNotIn("Đã lưu", self.client.get(f"/p/{pid}").text)
        page = self.client.get(f"/them?from={pid}&same=1").text
        self.assertNotRegex(page, r'name="hide_old"[^>]*checked')

    def stash(self, color="red"):
        j = self.client.post("/anh/tam", files={"photo": ("x.jpg", jpeg(color), "image/jpeg")}).json()
        self.assertIn("token", j)
        return j["token"]

    def test_photo_uploaded_early_is_saved_without_resending_it(self):
        t = self.stash()
        self.assertEqual(len(list((self.photos / "_tmp").iterdir())), 1)
        r = self.post(photo_token=[t], photo_name=["x.jpg"])
        self.assertEqual(r.status_code, 303)
        row = self.conn.execute("SELECT old_filename FROM photo").fetchone()
        self.assertEqual(row["old_filename"], "x.jpg")
        self.assertEqual(list((self.photos / "_tmp").iterdir()), [])             # token used up

    def test_early_photo_survives_an_error_and_can_be_saved_again(self):
        t = self.stash()
        r = self.post(photo_token=[t], photo_name=["x.jpg"], style="")           # no style: refused
        self.assertEqual(r.status_code, 422)
        self.assertIn(t, r.text)                                                 # handed back to the page
        self.assertEqual(self.client.get(f"/anh/tam/{t}").status_code, 200)      # preview still works
        self.assertEqual(self.count("photo"), 0)
        self.assertEqual(self.post(photo_token=[t], photo_name=["x.jpg"]).status_code, 303)
        self.assertEqual(self.count("photo"), 1)

    def test_mix_of_early_and_normal_photos_keeps_order_and_bad_token_is_refused(self):
        t = self.stash("red")
        r = self.post(files=[("b.jpg", jpeg("blue"), "image/jpeg")], photo_token=[t, ""], photo_name=["x.jpg", "b.jpg"], main="1")
        self.assertEqual(r.status_code, 303)
        names = [x[0] for x in self.conn.execute("SELECT old_filename FROM photo ORDER BY photo_no")]
        self.assertEqual(names, ["b.jpg", "x.jpg"])                              # item 1 was main
        bad = self.post(photo_token=["0" * 32], photo_name=["y.jpg"])
        self.assertEqual(bad.status_code, 422)
        self.assertIn("hết hạn", bad.text)
        self.assertEqual(self.client.get("/anh/tam/..%2f..%2fkho.db").status_code, 404)

    def test_old_stashed_photos_are_swept(self):
        import os, time
        from app import entry
        t = self.stash()
        f = next((self.photos / "_tmp").iterdir())
        os.utime(f, (time.time() - 2 * 86400,) * 2)
        entry.stash_sweep(self.photos / "_tmp")
        self.assertIsNone(entry.stash_get(self.photos / "_tmp", t))

    def test_edit_saves_an_early_photo(self):
        import re
        self.post()
        pid = self.conn.execute("SELECT id FROM product").fetchone()[0]
        version = re.search(r'name="version" value="([^"]*)"', self.client.get(f"/p/{pid}/sua").text).group(1)
        t = self.stash()
        r = self.client.post(f"/p/{pid}/sua", data={"version": version, "photo_token": [t], "photo_name": ["x.jpg"]}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.count("photo"), 1)
        self.assertEqual(list((self.photos / "_tmp").iterdir()), [])

    def test_photos_can_be_enlarged(self):
        self.post(files=[("a.jpg", jpeg("red"), "image/jpeg")])
        pid, code = self.conn.execute("SELECT p.id, ph.photo_code FROM product p JOIN photo ph ON ph.product_id = p.id").fetchone()
        self.assertIn(f'data-zoom="/img/{code}"', self.client.get("/").text)               # magnifier on the search card
        edit = self.client.get(f"/p/{pid}/sua").text
        self.assertIn(f"/sua/img/{code}?size=full", edit)
        thumb, full = (self.client.get(f"/p/{pid}/sua/img/{code}{q}") for q in ("", "?size=full"))
        self.assertEqual((thumb.status_code, full.status_code), (200, 200))
        self.assertGreater(len(full.content), len(thumb.content))

    def test_three_prices_on_detail_and_table(self):
        self.post()
        pid = self.conn.execute("SELECT id FROM product").fetchone()[0]
        self.conn.execute("UPDATE category SET price = 100000 WHERE kind = 'style' AND code = 'LL'")
        self.conn.commit()
        page = self.client.get(f"/p/{pid}").text           # 3 plants x 1 spike, pot 1.500.000
        self.assertIn('<p class="pvalue">300.000 đ</p>', page)                       # only the flower price is shown
        self.assertIn("× 3 cành = 300.000 đ", page)                                    # with how it was reached
        self.assertNotIn("Giá chậu", page)
        self.assertNotIn("1.800.000 đ", page)
        table = self.client.get("/bang").text
        self.assertIn("300.000 đ", table)                   # /bang shows the flower price only
        self.assertNotIn("1.800.000 đ", table)

    def test_theme_button_and_fresh_static(self):
        self.assertIn('id="themebtn"', self.client.get("/them").text)
        self.assertIn("<script>try { var t = localStorage", self.client.get("/them").text)       # theme applied before first paint
        self.assertEqual(self.client.get("/static/app.js").headers["cache-control"], "no-cache")

    def test_edit_page_has_photo_dropbox(self):
        self.post()
        pid = self.conn.execute("SELECT id FROM product").fetchone()[0]
        page = self.client.get(f"/p/{pid}/sua").text
        for needle in ('id="editform"', 'id="photocam"', 'class="dropbox"', 'id="savebtn"'):
            self.assertIn(needle, page)

    def test_list_links_to_form(self):
        self.assertIn('href="/them"', self.client.get("/").text)


if __name__ == "__main__":
    unittest.main()
