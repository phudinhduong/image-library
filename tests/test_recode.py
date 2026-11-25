import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import batch, db, images, recode, search
from app.main import create_app


class Recode(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db_path, self.photos = root / "kho.db", root / "photos"
        self.client = TestClient(create_app(self.db_path, self.photos))
        self.conn = db.connect(self.db_path)
        self.addCleanup(self.conn.close)
        self.pid, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL")
        src = root / "in.jpg"
        Image.new("RGB", (600, 800), "red").save(src)
        images.add_photo(self.conn, self.pid, src, self.photos)
        self.make_old("V3-9-LL-01")

    def make_old(self, old):
        """Turn the product into one made before the renumbering: old code, old photo code, old file names."""
        ph = self.conn.execute("SELECT * FROM photo WHERE product_id = ?", (self.pid,)).fetchone()
        paths = {}
        for col in images.PHOTO_FILES:
            new = ph[col].replace(self.conn.execute("SELECT code FROM product WHERE id = ?", (self.pid,)).fetchone()[0], old)
            (self.photos / ph[col]).rename(self.photos / new)
            paths[col] = new
        self.conn.execute("UPDATE product SET code = ?, group_key = 'V3-9-LL', seq = 1 WHERE id = ?", (old, self.pid))
        self.conn.execute("UPDATE photo SET photo_code = ?, original_path = ?, stamped_path = ?, thumb_path = ? WHERE id = ?",
                          (old + "_1", paths["original_path"], paths["stamped_path"], paths["thumb_path"], ph["id"]))

    def test_old_code_becomes_the_new_one_everywhere(self):
        done, problems = recode.convert(self.conn, self.photos)
        self.assertEqual(problems, [])
        (old, new), = done
        self.assertEqual(old, "V3-9-LL-01")
        self.assertRegex(new, r"^V3-LL-9\d{3}$")
        ph = self.conn.execute("SELECT * FROM photo WHERE product_id = ?", (self.pid,)).fetchone()
        self.assertEqual(ph["photo_code"], new + "_1")
        for col in images.PHOTO_FILES:
            self.assertTrue((self.photos / ph[col]).is_file(), ph[col])
            self.assertIn(new, ph[col])
        self.assertFalse(list(self.photos.rglob("*V3-9-LL-01*")))                  # no file left under the old name
        self.assertEqual(self.client.get(f"/img/{new}_1").status_code, 200)
        self.assertEqual(self.client.get(f"/p/{self.pid}").status_code, 200)
        self.assertIn(new, self.client.get("/").text)
        self.assertNotIn("V3-9-LL-01", self.client.get("/").text)

    def test_old_code_still_finds_the_product(self):
        recode.convert(self.conn, self.photos)
        items, total = search.search(self.conn, q="V3-9-LL-01")
        self.assertEqual(total, 1)
        self.assertEqual(batch.ids_for_codes(self.conn, "v3-9-ll-01"), ([self.pid], []))

    def test_running_again_changes_nothing_and_new_codes_do_not_clash(self):
        recode.convert(self.conn, self.photos)
        self.assertEqual(recode.convert(self.conn, self.photos), ([], []))
        pid2, code2 = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL")
        self.assertNotEqual(code2, self.conn.execute("SELECT code FROM product WHERE id = ?", (self.pid,)).fetchone()[0])

    def test_two_spike_code_loses_its_2v(self):
        self.make_old("V3-2v-LL-9001")                              # a code made while "2v" was still written
        self.conn.execute("UPDATE product SET group_key = 'V3-2v-LL-9', seq = 1 WHERE id = ?", (self.pid,))
        done, problems = recode.convert(self.conn, self.photos)
        self.assertEqual(problems, [])
        (old, new), = done
        self.assertEqual((old, new), ("V3-2v-LL-9001", "V3-LL-9002"))   # 9001 is taken by the product made in setUp
        self.assertEqual(batch.ids_for_codes(self.conn, "v3-2v-ll-9001"), ([self.pid], []))   # the old code still finds it
        self.assertEqual(self.client.get(f"/img/{new}_1").status_code, 200)
        self.assertEqual(recode.convert(self.conn, self.photos), ([], []))


if __name__ == "__main__":
    unittest.main()
