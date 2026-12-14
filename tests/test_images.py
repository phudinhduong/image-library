import random
import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageCms

from app import db, images


def pattern(seed, size=(300, 200)):
    """Deterministic photo-like test image: coarse random blocks, scaled up smoothly."""
    r = random.Random(seed)
    small = Image.new("RGB", (8, 6))
    small.putdata([(r.randrange(256), r.randrange(256), r.randrange(256)) for _ in range(48)])
    return small.resize(size, Image.BICUBIC)


def white_bbox(img):
    mask = Image.eval(img.convert("L"), lambda v: 255 if v > 245 else 0)
    return mask.getbbox()


class Normalize(unittest.TestCase):
    def test_exif_rotation_applied(self):
        img = pattern(1, (200, 100))
        exif = img.getexif()
        exif[0x0112] = 6                                   # rotate 90 CW when displayed
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "a.jpg"
            img.save(p, exif=exif.tobytes())
            with Image.open(p) as im:
                self.assertEqual(images.normalize(im).size, (100, 200))

    def test_alpha_flattened_and_srgb_profile_ok(self):
        rgba = Image.new("RGBA", (10, 10), (255, 0, 0, 0))   # fully transparent
        self.assertEqual(images.normalize(rgba).getpixel((5, 5)), (255, 255, 255))
        img = pattern(2)
        img.info["icc_profile"] = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        self.assertEqual(images.normalize(img).mode, "RGB")

    def test_resize_never_upscales(self):
        self.assertEqual(images.resize_long_edge(pattern(3, (3000, 2000)), 1600).size, (1600, 1067))
        self.assertEqual(images.resize_long_edge(pattern(3, (800, 600)), 1600).size, (800, 600))


class Fingerprint(unittest.TestCase):
    def test_near_duplicate_vs_different(self):
        a = pattern(10, (800, 600))
        small = a.resize((400, 300))                                        # what a messaging app does
        self.assertLessEqual(images.hamming(images.dhash(a), images.dhash(small)), 6)
        self.assertGreaterEqual(images.hamming(images.dhash(a), images.dhash(pattern(11, (800, 600)))), 15)


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name) / "photos"
        self.src = Path(self.tmp.name) / "zalo_123.jpg"
        img = pattern(20, (3000, 2000))
        exif = img.getexif()
        exif[0x010F] = "TestPhone"                                         # any EXIF tag stands in for GPS
        img.save(self.src, exif=exif.tobytes())
        self.conn = db.connect(":memory:")
        db.migrate(self.conn)
        self.pid, self.code = db.create_arrangement(self.conn, [("V3", 1, 15)], "TC")

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_photos(self):
        c1 = images.add_photo(self.conn, self.pid, self.src, self.root)
        c2 = images.add_photo(self.conn, self.pid, self.src, self.root)
        self.assertEqual((c1, c2), ("V3-TC-45001_1", "V3-TC-45001_2"))
        row = self.conn.execute("SELECT * FROM photo WHERE photo_code = ?", (c1,)).fetchone()
        for rel in (row["original_path"], row["stamped_path"], row["thumb_path"]):
            self.assertTrue((self.root / rel).is_file(), rel)
        self.assertEqual(row["original_path"], "goc/V3-TC-45001_1.jpg")
        self.assertEqual((self.root / row["original_path"]).read_bytes(), self.src.read_bytes())   # untouched copy
        self.assertEqual(row["old_filename"], "zalo_123.jpg")
        self.assertEqual((row["width_px"], row["height_px"]), (2560, 1707))           # 3000x2000 source, shop size 2560
        self.assertEqual(row["sha256"], images.sha256_file(self.src))
        with Image.open(self.root / row["stamped_path"]) as out:
            self.assertEqual(out.size, (2560, 1707))
            self.assertEqual(len(out.getexif()), 0)                         # EXIF stripped
            self.assertNotIn("icc_profile", out.info)
        with Image.open(self.root / row["thumb_path"]) as th:
            self.assertEqual(max(th.size), images.THUMB_PX)

    def test_redraw_follows_the_shop_size(self):
        code = images.add_photo(self.conn, self.pid, self.src, self.root)
        self.conn.execute("UPDATE collection SET long_edge_px = 1000")
        pid = self.conn.execute("SELECT id FROM photo WHERE photo_code = ?", (code,)).fetchone()[0]
        self.assertTrue(images.restyle(self.conn, self.root, pid, force=True))
        row = self.conn.execute("SELECT * FROM photo WHERE id = ?", (pid,)).fetchone()
        with Image.open(self.root / row["stamped_path"]) as out:
            self.assertEqual(out.size, (1000, 667))
        self.assertEqual((row["width_px"], row["height_px"]), (1000, 667))      # the page reserves the right space

    def test_explicit_number_must_be_free(self):
        images.add_photo(self.conn, self.pid, self.src, self.root, photo_no=1)
        with self.assertRaises(ValueError):
            images.add_photo(self.conn, self.pid, self.src, self.root, photo_no=1)

    def test_two_saves_at_once_never_share_a_number(self):
        from unittest import mock
        real, inner = images.process_photo, []

        def slow(*a, **kw):                                  # another save of the same product lands while this one draws
            if not inner:
                inner.append(None)
                inner[0] = images.add_photo(self.conn, self.pid, self.src, self.root)
            return real(*a, **kw)
        with mock.patch.object(images, "process_photo", slow):
            outer = images.add_photo(self.conn, self.pid, self.src, self.root)
        self.assertEqual(sorted([outer, inner[0]]), ["V3-TC-45001_1", "V3-TC-45001_2"])
        for row in self.conn.execute("SELECT * FROM photo"):
            self.assertTrue((self.root / row["original_path"]).is_file())

    def test_stamp_disabled_by_collection_rule(self):
        solid = Path(self.tmp.name) / "solid.jpg"
        Image.new("RGB", (800, 600), (20, 60, 200)).save(solid)
        images.add_photo(self.conn, self.pid, solid, self.root)                       # stamped
        self.conn.execute("UPDATE collection SET stamp_enabled = 0 WHERE code = 'lan'")
        images.add_photo(self.conn, self.pid, solid, self.root)                       # rule off: plain resized copy
        with Image.open(self.root / "co_ma/V3-TC-45001_1.jpg") as a, Image.open(self.root / "co_ma/V3-TC-45001_2.jpg") as b:
            self.assertIsNotNone(white_bbox(a))
            self.assertIsNone(white_bbox(b))

    def test_heic_input(self):
        heic = Path(self.tmp.name) / "iphone.heic"
        pattern(30, (600, 400)).save(heic)
        code = images.add_photo(self.conn, self.pid, heic, self.root)
        self.assertTrue((self.root / "goc" / f"{code}.heic").is_file())
        self.assertTrue((self.root / "co_ma" / f"{code}.jpg").is_file())


if __name__ == "__main__":
    unittest.main()
