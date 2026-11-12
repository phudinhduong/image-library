import io
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import db, images
from app.main import create_app
from tests.test_images import pattern, white_bbox


def jpeg_bytes(img, quality=90):
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=quality)
    return buf.getvalue()


def solid(color="#1432c8", size=(600, 800)):
    return Image.new("RGB", size, color)


class Corners(unittest.TestCase):
    """Stamp position per photo, and writing the stamped picture again."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "photos"
        self.src = Path(self.tmp.name) / "a.jpg"
        solid().save(self.src)
        self.conn = db.connect(":memory:")
        db.migrate(self.conn)
        self.addCleanup(self.conn.close)
        self.pid, self.code = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")

    def stamped_box(self, photo_no):
        with Image.open(self.root / f"co_ma/{self.code}_{photo_no}.jpg") as im:
            return white_bbox(im), im.size

    def row(self, no):
        return self.conn.execute("SELECT * FROM photo WHERE photo_no = ?", (no,)).fetchone()

    def test_each_corner(self):
        for no, pos in enumerate(images.POSITIONS, 1):
            images.add_photo(self.conn, self.pid, self.src, self.root, stamp_position=pos)
            (l, t, r, b), (w, h) = self.stamped_box(no)
            self.assertEqual((l > w / 2, t > h / 2), (pos.endswith("right"), pos.startswith("bottom")), pos)
        self.assertIsNone(self.row(1)["stamp_position"])                      # bottom_right is the default: stored as NULL
        self.assertEqual(self.row(2)["stamp_position"], "bottom_left")

    def test_bad_position_is_rejected(self):
        with self.assertRaises(ValueError):
            images.add_photo(self.conn, self.pid, self.src, self.root, stamp_position="middle")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM photo").fetchone()[0], 0)
        self.assertEqual(list(self.root.rglob("*.jpg")) if self.root.exists() else [], [])    # no files left behind

    def test_restamp_moves_the_code_from_the_original(self):
        images.add_photo(self.conn, self.pid, self.src, self.root)
        pid = self.row(1)["id"]
        self.assertFalse(images.restamp(self.conn, self.root, pid, "bottom_right"))          # nothing to do
        self.assertTrue(images.restamp(self.conn, self.root, pid, "top_left"))
        (l, t, r, b), (w, h) = self.stamped_box(1)
        self.assertTrue(l < w / 2 and t < h / 2)
        self.assertEqual(self.row(1)["stamp_position"], "top_left")
        self.assertEqual(images.sha256_file(self.root / self.row(1)["original_path"]), images.sha256_file(self.src))
        self.assertTrue(images.restamp(self.conn, self.root, pid, "bottom_right"))           # back to the default
        self.assertIsNone(self.row(1)["stamp_position"])
        with self.assertRaises(ValueError):
            images.restamp(self.conn, self.root, pid, "centre")

    def test_main_swap_keeps_positions(self):
        images.add_photo(self.conn, self.pid, self.src, self.root, stamp_position="top_left")
        images.add_photo(self.conn, self.pid, self.src, self.root)
        images.make_main(self.conn, self.root, self.row(2)["id"])
        self.assertEqual(self.row(2)["stamp_position"], "top_left")                           # the row moved with its file
        (l, t, _, _), (w, h) = self.stamped_box(2)
        self.assertTrue(l < w / 2 and t < h / 2)


class Duplicates(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.photos = root / "photos"
        self.client = TestClient(create_app(root / "kho.db", self.photos))
        self.conn = db.connect(root / "kho.db")
        self.addCleanup(self.conn.close)
        self.original = pattern(7, (900, 1200))
        self.path = root / "orig.jpg"
        self.original.save(self.path, "JPEG", quality=92)
        self.pid, self.code = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        images.add_photo(self.conn, self.pid, self.path, self.photos)

    def check(self, data, name="x.jpg"):
        return self.client.post("/anh/kiem-tra", files={"photo": (name, data, "image/jpeg")}).json()

    def test_same_file_and_recompressed_copy_are_found(self):
        exact = self.check(self.path.read_bytes())["matches"]
        self.assertEqual([(m["product"], m["exact"], m["distance"]) for m in exact], [(self.code, True, 0)])
        small = self.check(jpeg_bytes(self.original.resize((450, 600)), 60))["matches"]       # what a messaging app does
        self.assertEqual((len(small), small[0]["exact"], small[0]["product"]), (1, False, self.code))
        self.assertEqual(small[0]["photo"], f"{self.code}_1")

    def test_different_photo_and_broken_file(self):
        self.assertEqual(self.check(jpeg_bytes(pattern(99, (900, 1200))))["matches"], [])
        self.assertIn("error", self.check(b"not an image"))
        self.assertIn("error", self.check(b"MZ", name="x.exe"))

    def test_hidden_product_is_flagged(self):
        db.set_hidden(self.conn, self.pid)
        m = self.check(self.path.read_bytes())["matches"][0]
        self.assertTrue(m["hidden"])
        self.assertEqual(m["product_id"], self.pid)

    def test_nothing_is_stored_by_a_check(self):
        before = sorted(p.name for p in self.photos.rglob("*") if p.is_file())
        self.check(self.path.read_bytes())
        self.assertEqual(sorted(p.name for p in self.photos.rglob("*") if p.is_file()), before)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM photo").fetchone()[0], 1)

    def test_find_duplicates_orders_by_distance_and_limits(self):
        for _ in range(4):
            images.add_photo(self.conn, self.pid, self.path, self.photos)
        sha, ph = images.fingerprint(self.path)
        found = images.find_duplicates(self.conn, sha, ph, limit=3)
        self.assertEqual(len(found), 3)
        self.assertTrue(all(m["exact"] for m in found))


class Forms(unittest.TestCase):
    """Positions through the add and edit forms."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.photos = root / "photos"
        self.client = TestClient(create_app(root / "kho.db", self.photos))
        self.conn = db.connect(root / "kho.db")
        self.addCleanup(self.conn.close)

    def positions(self, product_id):
        return [r[0] for r in self.conn.execute("SELECT stamp_position FROM photo WHERE product_id = ? ORDER BY photo_no", (product_id,))]

    def test_add_form_sends_one_position_per_photo(self):
        files = [("photos", (n, jpeg_bytes(solid()), "image/jpeg")) for n in ("a.jpg", "b.jpg", "c.jpg")]
        data = {"style": "TC", "flower_code": ["V3"], "flower_spikes": ["1"], "flower_plants": ["3"],
                "position": ["top_left", "bottom_right", "bogus"], "main": "0"}
        r = self.client.post("/them", data=data, files=files, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        pid = self.conn.execute("SELECT id FROM product").fetchone()[0]
        self.assertEqual(self.positions(pid), ["top_left", None, None])               # default and unknown values -> NULL

    def test_add_and_edit_pages_expose_the_picker_settings(self):
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        add = self.client.get("/them").text
        self.assertIn('data-position-name="position"', add)
        self.assertIn('data-default-position="bottom_right"', add)
        p = Path(self.tmp.name) / "a.jpg"
        solid().save(p)
        images.add_photo(self.conn, pid, p, self.photos)
        edit = self.client.get(f"/p/{pid}/sua").text
        self.assertIn('name="position_existing"', edit)
        self.assertIn('data-position-name="new_position"', edit)
        self.assertIn('value="bottom_right" selected', edit)                          # current position preselected

    def test_edit_moves_the_code_and_adds_photos_with_positions(self):
        pid, code = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        p = Path(self.tmp.name) / "a.jpg"
        solid().save(p)
        images.add_photo(self.conn, pid, p, self.photos)
        ph = self.conn.execute("SELECT id FROM photo").fetchone()[0]
        files = [("photos", ("n.jpg", jpeg_bytes(solid()), "image/jpeg"))]
        r = self.client.post(f"/p/{pid}/sua", data={
            "photo_id": [str(ph)], "main": str(ph), "position_existing": ["top_right"], "new_position": ["bottom_left"],
        }, files=files, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.positions(pid), ["top_right", "bottom_left"])
        with Image.open(self.photos / f"co_ma/{code}_1.jpg") as im:
            l, t, r_, b = white_bbox(im)
            self.assertTrue(l > im.width / 2 and t < im.height / 2)                    # moved to the top right
        # an unknown value changes nothing
        self.client.post(f"/p/{pid}/sua", data={"photo_id": [str(ph)], "main": str(ph), "position_existing": ["bogus"]},
                         follow_redirects=False)
        self.assertEqual(self.positions(pid), ["top_right", "bottom_left"])

    def test_new_version_copies_positions(self):
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        p = Path(self.tmp.name) / "a.jpg"
        solid().save(p)
        images.add_photo(self.conn, pid, p, self.photos, stamp_position="top_left")
        data = {"style": "TC", "flower_code": ["V3"], "flower_spikes": ["1"], "flower_plants": ["4"],
                "from_id": str(pid), "copy_photos": "1"}
        self.client.post("/them", data=data, follow_redirects=False)
        new = self.conn.execute("SELECT id FROM product WHERE id != ?", (pid,)).fetchone()[0]
        self.assertEqual(self.positions(new), ["top_left"])


if __name__ == "__main__":
    unittest.main()
