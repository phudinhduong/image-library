import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import db, images
from app.main import create_app


def jpeg(color, size=(600, 800)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


class PhotoOps(unittest.TestCase):
    """images.make_main / delete_photo / set_internal on real files."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "photos"
        self.conn = db.connect(":memory:")
        db.migrate(self.conn)
        self.addCleanup(self.conn.close)
        self.pid, self.code = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        self.srcs = []
        for name, color in (("a.jpg", "red"), ("b.jpg", "green"), ("c.jpg", "blue")):
            p = Path(self.tmp.name) / name
            Image.new("RGB", (400, 500), color).save(p)
            self.srcs.append(p)
            images.add_photo(self.conn, self.pid, p, self.root)

    def by_no(self):
        return {r["photo_no"]: r for r in self.conn.execute("SELECT * FROM photo ORDER BY photo_no")}

    def test_make_main_swaps_numbers_files_and_codes(self):
        before = {r["old_filename"]: r["sha256"] for r in self.conn.execute("SELECT * FROM photo")}
        images.make_main(self.conn, self.root, self.by_no()[3]["id"])           # c.jpg -> #1, a.jpg -> #3
        rows = self.by_no()
        self.assertEqual([rows[n]["old_filename"] for n in (1, 2, 3)], ["c.jpg", "b.jpg", "a.jpg"])
        for n, r in rows.items():
            self.assertEqual(r["photo_code"], f"{self.code}_{n}")
            for col in images.PHOTO_FILES:
                self.assertEqual(Path(r[col]).stem, f"{self.code}_{n}")
                self.assertTrue((self.root / r[col]).is_file(), r[col])
            self.assertEqual(images.sha256_file(self.root / r["original_path"]), before[r["old_filename"]])  # files followed their rows
        self.assertEqual([p.name for p in self.root.rglob("*.moving")], [])      # no leftovers
        images.make_main(self.conn, self.root, self.by_no()[1]["id"])           # already main: no-op
        self.assertEqual(self.by_no()[1]["old_filename"], "c.jpg")

    def test_make_main_when_number_one_was_deleted(self):
        images.delete_photo(self.conn, self.root, self.by_no()[1]["id"])
        images.make_main(self.conn, self.root, self.by_no()[3]["id"])
        self.assertEqual(sorted(self.by_no()), [1, 2])
        self.assertTrue((self.root / self.by_no()[1]["stamped_path"]).is_file())

    def test_delete_moves_files_to_trash_and_numbers_are_not_reused(self):
        victim = self.by_no()[2]
        images.delete_photo(self.conn, self.root, victim["id"])
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM photo").fetchone()[0], 2)
        self.assertFalse((self.root / victim["original_path"]).exists())
        self.assertTrue((self.root / "_trash" / victim["photo_code"] / victim["original_path"]).is_file())
        self.assertTrue((self.root / "_trash" / victim["photo_code"] / victim["stamped_path"]).is_file())
        self.assertEqual(images.add_photo(self.conn, self.pid, self.srcs[0], self.root), f"{self.code}_4")

    def test_number_of_the_last_photo_is_not_reused(self):
        images.delete_photo(self.conn, self.root, self.by_no()[3]["id"])
        self.assertEqual(images.add_photo(self.conn, self.pid, self.srcs[0], self.root), f"{self.code}_4")

    def test_set_internal_toggles_only_when_needed(self):
        pid = self.by_no()[1]["id"]
        images.set_internal(self.conn, pid, True)
        row = self.conn.execute("SELECT shareable, postable FROM photo WHERE id = ?", (pid,)).fetchone()
        self.assertEqual(tuple(row), (0, 0))
        images.set_internal(self.conn, pid, False)
        row = self.conn.execute("SELECT shareable, postable FROM photo WHERE id = ?", (pid,)).fetchone()
        self.assertEqual(tuple(row), (None, None))
        self.conn.execute("UPDATE photo SET postable = 0 WHERE id = ?", (pid,))   # sendable but not postable
        images.set_internal(self.conn, pid, False)                               # state matches: untouched
        self.assertEqual(self.conn.execute("SELECT postable FROM photo WHERE id = ?", (pid,)).fetchone()[0], 0)


class EditScreen(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db_path, self.photos = root / "kho.db", root / "photos"
        self.client = TestClient(create_app(self.db_path, self.photos))
        self.conn = db.connect(self.db_path)
        self.addCleanup(self.conn.close)
        self.pid, self.code = db.create_arrangement(self.conn, [("V3", 1, 5), ("A33", 2, 4)], "TT", pot_type="BT", pot_price=900000)
        for name, color, internal in (("a.jpg", "red", None), ("card.jpg", "blue", 0)):
            p = root / name
            Image.new("RGB", (600, 800), color).save(p)
            images.add_photo(self.conn, self.pid, p, self.photos, shareable=internal, postable=internal)
        self.other, self.other_code = db.create_arrangement(self.conn, [("HPT", 1, 2)], "TC")

    def photo(self, no):
        return self.conn.execute("SELECT * FROM photo WHERE product_id = ? AND photo_no = ?", (self.pid, no)).fetchone()

    def test_hide_show_delete_buttons(self):
        self.assertIn(f"/p/{self.pid}/an", self.client.get(f"/p/{self.pid}").text)
        r = self.client.post(f"/p/{self.pid}/xoa", follow_redirects=False)                 # not hidden yet: refused
        self.assertEqual(r.status_code, 409)
        self.assertIsNotNone(self.conn.execute("SELECT 1 FROM product WHERE id = ?", (self.pid,)).fetchone())
        self.assertEqual(self.client.post(f"/p/{self.pid}/an", follow_redirects=False).status_code, 303)
        self.assertEqual(self.client.get(f"/p/{self.pid}").status_code, 404)
        self.assertIn(f"/p/{self.pid}/xoa", self.client.get(f"/p/{self.pid}/sua").text)
        self.client.post(f"/p/{self.pid}/hien")
        self.assertEqual(self.client.get(f"/p/{self.pid}").status_code, 200)
        self.client.post(f"/p/{self.pid}/an")
        r = self.client.post(f"/p/{self.pid}/xoa", follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        for t in ("product", "product_flower", "photo", "change_log"):
            col = "id" if t == "product" else "product_id"
            self.assertEqual(self.conn.execute(f"SELECT COUNT(*) FROM {t} WHERE {col} = ?", (self.pid,)).fetchone()[0], 0, t)
        self.assertEqual(self.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertTrue((self.photos / "_trash" / f"{self.code}_1").is_dir())               # photos wait in the trash
        _, again = db.create_arrangement(self.conn, [("V3", 1, 5), ("A33", 2, 4)], "TT")
        self.assertNotEqual(again, self.code)                                              # the code is never reused
        self.assertEqual(self.client.post(f"/p/{self.pid}/an").status_code, 404)

    def test_change_style_renames_and_extras(self):
        r = self.client.post(f"/p/{self.pid}/kieu", data={"style": "LL", "extra": ["NHUOM"]}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        p = self.conn.execute("SELECT code, style FROM product WHERE id = ?", (self.pid,)).fetchone()
        self.assertEqual(p["style"], "LL")
        self.assertEqual([r[0] for r in self.conn.execute("SELECT code FROM product_extra WHERE product_id = ?", (self.pid,))], ["NHUOM"])
        self.assertIn("-LL-", p["code"])
        self.assertNotEqual(p["code"], self.code)
        self.assertEqual(self.conn.execute("SELECT product_id FROM product_alias WHERE old_code = ?", (self.code,)).fetchone()[0], self.pid)
        for ph in self.conn.execute("SELECT photo_code, original_path FROM photo WHERE product_id = ?", (self.pid,)):
            self.assertTrue(ph["photo_code"].startswith(p["code"]))
            self.assertTrue((self.photos / ph["original_path"]).is_file())
        self.assertIn("(nhuộm)", self.client.get(f"/p/{self.pid}").text)
        self.assertEqual(self.client.post(f"/p/{self.pid}/kieu", data={"style": "ZZZZ"}, follow_redirects=False).status_code, 422)

    def test_staff_cannot_hide_or_delete(self):
        self.client.cookies.clear()
        self.conn.execute("UPDATE app_user SET role = 'staff' WHERE role = 'admin'")
        for act in ("an", "hien", "xoa"):
            self.assertIn(self.client.post(f"/p/{self.pid}/{act}").status_code, (401, 403, 200))
        self.assertEqual(self.conn.execute("SELECT hidden FROM product WHERE id = ?", (self.pid,)).fetchone()[0], 0)

    def post(self, files=(), **over):
        ids = [self.photo(1)["id"], self.photo(2)["id"]]
        data = {"pot_type": "BT", "pot_price": "900000", "note": "", "photo_id": [str(i) for i in ids],
                "internal": [str(ids[1])], "main": str(ids[0])}
        data["version"] = self.conn.execute("SELECT COALESCE(updated_at, '') FROM product WHERE id = ?", (self.pid,)).fetchone()[0]
        data.update(over)
        return self.client.post(f"/p/{self.pid}/sua", data=data, files=[("photos", f) for f in files], follow_redirects=False)

    def test_edit_page_shows_internal_photos_but_public_routes_do_not(self):
        r = self.client.get(f"/p/{self.pid}/sua")
        self.assertEqual(r.status_code, 200)
        self.assertIn(self.code, r.text)
        self.assertIn(f"/sua/img/{self.code}_2", r.text)                          # internal photo is manageable here
        self.assertEqual(self.client.get(f"/p/{self.pid}/sua/img/{self.code}_2").status_code, 200)
        self.assertEqual(self.client.get(f"/img/{self.code}_2").status_code, 404)  # but not served publicly
        self.assertEqual(self.client.get(f"/p/{self.other}/sua/img/{self.code}_2").status_code, 404)   # wrong product
        self.assertEqual(self.client.get("/p/999/sua").status_code, 404)

    def test_update_fields_and_hide_unhide(self):
        r = self.post(pot_type="GS", pot_price="1.200.000", note="đã sửa", hide="1")
        self.assertEqual((r.status_code, r.headers["location"]), (303, f"/p/{self.pid}/sua?saved=1"))
        row = self.conn.execute("SELECT code, pot_type, pot_price, note, hidden FROM product WHERE id = ?", (self.pid,)).fetchone()
        self.assertEqual(tuple(row), (self.code, "GS", 1200000, "đã sửa", 1))   # code never changes
        self.assertNotIn(self.code, self.client.get("/").text)                          # hidden from lookup
        self.assertEqual(self.client.get(f"/p/{self.pid}").status_code, 404)
        self.assertEqual(self.client.get(f"/img/{self.code}_1").status_code, 404)
        shown = self.client.get("/", params={"hidden": "1"}).text
        self.assertIn(self.code, shown)
        self.assertIn(f"/p/{self.pid}/sua", shown)                                      # hidden items link to the edit page
        self.assertNotIn(f"/img/{self.code}_1", shown)
        self.post(pot_type="GS")                                                        # no "hide" field: visible again
        self.assertIn(self.code, self.client.get("/").text)

    def test_flags_main_delete_and_add_in_one_save(self):
        ids = {n: self.photo(n)["id"] for n in (1, 2)}
        new = [("n1.jpg", jpeg("green"), "image/jpeg"), ("n2.jpg", jpeg("yellow"), "image/jpeg")]
        r = self.post(files=new, internal=[], main=str(ids[2]), new_internal=["1"])    # card photo: now sendable and main
        self.assertEqual(r.status_code, 303)
        rows = {x["photo_no"]: x for x in self.conn.execute("SELECT * FROM photo WHERE product_id = ?", (self.pid,))}
        self.assertEqual(sorted(rows), [1, 2, 3, 4])
        self.assertEqual((rows[1]["old_filename"], rows[2]["old_filename"]), ("card.jpg", "a.jpg"))
        self.assertIsNone(rows[1]["shareable"])                                         # internal flag cleared
        self.assertEqual((rows[3]["old_filename"], rows[3]["shareable"]), ("n1.jpg", None))
        self.assertEqual((rows[4]["old_filename"], rows[4]["shareable"]), ("n2.jpg", 0))   # new_internal index 1
        page = self.client.get(f"/p/{self.pid}").text
        for n in (1, 2, 3):
            self.assertIn(f"/img/{self.code}_{n}", page)
        self.assertNotIn(f"/img/{self.code}_4", page)
        # now delete photo #2
        r = self.post(photo_id=[str(rows[n]["id"]) for n in (1, 2, 3, 4)], internal=[], delete=[str(rows[2]["id"])], main=str(rows[1]["id"]))
        self.assertEqual(r.status_code, 303)
        self.assertEqual(sorted(x[0] for x in self.conn.execute("SELECT photo_no FROM photo WHERE product_id = ?", (self.pid,))), [1, 3, 4])
        self.assertTrue((self.photos / "_trash").is_dir())

    def test_second_person_saving_from_an_old_page_is_refused(self):
        self.assertEqual(self.post().status_code, 303)
        self.conn.execute("UPDATE product SET updated_at = '2000-01-01 00:00:00' WHERE id = ?", (self.pid,))
        r = self.post(version="1999-01-01 00:00:00", pot_price="1")
        self.assertEqual(r.status_code, 409)
        self.assertEqual(self.conn.execute("SELECT pot_price FROM product WHERE id = ?", (self.pid,)).fetchone()[0], 900000)

    def test_changes_are_logged_and_shown(self):
        self.post(pot_price="1.000.000")
        self.assertIn("900000 → 1000000", self.client.get(f"/p/{self.pid}/sua").text)

    def test_missing_original_does_not_stop_the_rest(self):
        ph = self.photo(1)
        (self.photos / ph["original_path"]).unlink()
        r = self.post(pot_price="777000", position_existing=["top_left", "top_left"])
        self.assertEqual(self.conn.execute("SELECT pot_price FROM product WHERE id = ?", (self.pid,)).fetchone()[0], 777000)
        self.assertIn(r.status_code, (200, 303))

    def test_other_products_photos_are_ignored(self):
        p = Path(self.tmp.name) / "o.jpg"
        Image.new("RGB", (300, 400), "white").save(p)
        images.add_photo(self.conn, self.other, p, self.photos)
        foreign = self.conn.execute("SELECT id FROM photo WHERE product_id = ?", (self.other,)).fetchone()[0]
        self.post(photo_id=[str(foreign)], delete=[str(foreign)], main=str(foreign))
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM photo WHERE product_id = ?", (self.other,)).fetchone()[0], 1)

    def test_errors_change_nothing(self):
        r = self.post(files=[("x.jpg", b"not an image", "image/jpeg")], pot_price="abc", note="mới", hide="1")
        self.assertEqual(r.status_code, 422)
        self.assertIn("Giá chậu phải là số", r.text)
        self.assertIn("bị hỏng", r.text)
        self.assertIn("mới", r.text)                                                    # input kept in the form
        row = self.conn.execute("SELECT pot_price, note, hidden FROM product WHERE id = ?", (self.pid,)).fetchone()
        self.assertEqual(tuple(row), (900000, None, 0))
        self.assertEqual(self.post(pot_type="ZZ").status_code, 422)                     # tampered pot type

    def test_new_version_flow(self):
        r = self.client.get("/them", params={"from": self.pid})
        self.assertEqual(r.status_code, 200)
        self.assertIn(f"Tạo bản mới từ {self.code}", r.text)
        self.assertIn('name="hide_old"', r.text)
        self.assertIn('value="A33"', r.text)                                            # flowers prefilled
        self.assertEqual(self.client.get("/them", params={"from": 999}).status_code, 404)
        data = {"style": "TT", "pot_type": "BT", "flower_code": ["V3", "A33"], "flower_spikes": ["1", "2"],
                "flower_plants": ["6", "4"], "pot_price": "900000", "note": "", "from_id": str(self.pid),
                "hide_old": "1", "copy_photos": "1"}                                    # one more V3 plant -> new code
        r = self.client.post("/them", data=data, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        new = self.conn.execute("SELECT id, code, hidden FROM product WHERE id != ? AND id != ?", (self.pid, self.other)).fetchone()
        self.assertNotEqual(new["code"], self.code)
        self.assertEqual(new["hidden"], 0)
        self.assertEqual(self.conn.execute("SELECT hidden FROM product WHERE id = ?", (self.pid,)).fetchone()[0], 1)   # old one hidden
        copied = self.conn.execute("SELECT * FROM photo WHERE product_id = ? ORDER BY photo_no", (new["id"],)).fetchall()
        self.assertEqual([(c["photo_code"], c["shareable"], c["old_filename"]) for c in copied],
                         [(f"{new['code']}_1", None, "a.jpg"), (f"{new['code']}_2", 0, "card.jpg")])   # flags carried over
        for c in copied:
            self.assertTrue((self.photos / c["stamped_path"]).is_file())
        old_stamp = self.photo(1)
        self.assertTrue((self.photos / old_stamp["stamped_path"]).is_file())              # old product's files untouched

    def test_new_version_without_hiding_or_copying(self):
        data = {"style": "TT", "flower_code": ["V3"], "flower_spikes": ["1"], "flower_plants": ["2"], "from_id": str(self.pid)}
        self.assertEqual(self.client.post("/them", data=data, follow_redirects=False).status_code, 303)
        self.assertEqual(self.conn.execute("SELECT hidden FROM product WHERE id = ?", (self.pid,)).fetchone()[0], 0)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM photo").fetchone()[0], 2)

    def test_links(self):
        self.assertIn(f'/p/{self.pid}/sua"', self.client.get(f"/p/{self.pid}").text)


if __name__ == "__main__":
    unittest.main()
