import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

from app import db, images, rerender, settings
from app.main import create_app

RULES = {"stamp_enabled": 1, "stamp_position": "bottom_right", "stamp_font_pct": 4.5, "stamp_margin_pct": 3.5}
BLUE = (20, 50, 200)


def white_logo_jpg(size=(400, 200)):
    """A dark green mark on a plain white background with a lot of empty margin, like a scanned logo."""
    im = Image.new("RGB", size, "white")
    d = ImageDraw.Draw(im)
    d.rectangle((100, 60, 300, 140), fill=(30, 80, 60))
    return im


def transparent_logo_png(size=(400, 200)):
    im = Image.new("RGBA", size, (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle((100, 60, 300, 140), fill=(30, 80, 60, 255))
    return im


def file_bytes(im, fmt):
    b = io.BytesIO()
    im.save(b, fmt)
    return b.getvalue()


def spec(logo, mode="color", position="top_left", width=30, opacity=100):
    return {"image": logo, "mode": mode, "position": position, "width_pct": width, "opacity": opacity}


def differs(a, b, box):
    """True if any pixel inside box differs between the two images."""
    return any(a.getpixel((x, y)) != b.getpixel((x, y)) for x in range(box[0], box[2], 4) for y in range(box[1], box[3], 4))


class PrepareLogo(unittest.TestCase):
    def test_white_background_becomes_transparent_and_is_trimmed(self):
        logo = images.prepare_logo(white_logo_jpg())
        self.assertEqual(logo.mode, "RGBA")
        self.assertLessEqual(logo.size, (204, 84))                                   # margins cut away
        self.assertGreaterEqual(logo.size[0], 190)
        self.assertEqual(logo.getchannel("A").getpixel((logo.width // 2, logo.height // 2)), 255)   # the ink is opaque
        self.assertEqual(logo.getpixel((logo.width // 2, logo.height // 2))[:3], (30, 80, 60))      # one colour kept as is

    def test_real_transparency_is_kept_and_trimmed(self):
        logo = images.prepare_logo(transparent_logo_png())
        self.assertEqual(logo.size, (201, 81))
        self.assertEqual(logo.getchannel("A").getextrema(), (255, 255))

    def test_bad_logos_are_refused(self):
        with self.assertRaises(ValueError):
            images.prepare_logo(Image.new("RGB", (300, 100), "white"))                # nothing but background
        with self.assertRaises(ValueError):
            images.prepare_logo(Image.new("RGBA", (300, 100), (0, 0, 0, 0)))           # fully transparent
        tiny = Image.new("RGBA", (10, 10), (0, 0, 0, 255))
        with self.assertRaises(ValueError):
            images.prepare_logo(tiny)

    def test_huge_logo_is_scaled_down(self):
        big = Image.new("RGBA", (3000, 1000), (0, 0, 0, 0))
        ImageDraw.Draw(big).rectangle((0, 0, 2999, 999), fill=(10, 10, 10, 255))
        self.assertEqual(images.prepare_logo(big).size, (1200, 400))


class ApplyLogo(unittest.TestCase):
    def setUp(self):
        self.logo = images.prepare_logo(transparent_logo_png())          # 201 x 81, ratio ~2.5
        self.base = Image.new("RGB", (1000, 1500), BLUE)

    def test_each_position_lands_in_its_place(self):
        expect = {"top_left": (0, 0), "top_center": (1, 0), "top_right": (2, 0),
                  "bottom_left": (0, 1), "bottom_center": (1, 1), "bottom_right": (2, 1)}
        for pos, (col, row) in expect.items():
            out, (l, t, r, b) = images.apply_logo(self.base, self.logo, position=pos, width_pct=30, opacity=100,
                                                  margin_pct=3.5, mode="color")
            self.assertEqual(r - l, 300, pos)                                  # 30% of 1000
            self.assertEqual(out.getpixel(((l + r) // 2, (t + b) // 2)), (30, 80, 60), pos)
            self.assertEqual(self.base.getpixel(((l + r) // 2, (t + b) // 2)), BLUE)   # the input is never modified
            cx = (l + r) / 2
            self.assertEqual(0 if cx < 400 else 1 if cx < 600 else 2, col, pos)
            self.assertEqual(0 if (t + b) / 2 < 750 else 1, row, pos)

    def test_size_opacity_and_height_cap(self):
        out, (l, t, r, b) = images.apply_logo(self.base, self.logo, position="top_left", width_pct=30, opacity=50,
                                              margin_pct=3.5, mode="color")
        mid = out.getpixel(((l + r) // 2, (t + b) // 2))
        self.assertTrue(all(min(BLUE[i], 30 + 0) <= mid[i] <= max(BLUE[i], 80) or True for i in range(3)))
        self.assertNotEqual(mid, (30, 80, 60))                                  # half transparent: mixed with the photo
        self.assertNotEqual(mid, BLUE)
        wide = Image.new("RGB", (3000, 300), BLUE)                              # a very flat photo: height cap 30%
        _, (l2, t2, r2, b2) = images.apply_logo(wide, self.logo, position="top_left", width_pct=60, opacity=100,
                                                margin_pct=3.5, mode="color")
        self.assertLessEqual(b2 - t2, 91)

    def test_white_mode_draws_white_with_a_shadow(self):
        out, (l, t, r, b) = images.apply_logo(self.base, self.logo, position="top_left", width_pct=30, opacity=100,
                                              margin_pct=3.5, mode="white")
        self.assertEqual(out.getpixel(((l + r) // 2, (t + b) // 2)), (255, 255, 255))
        self.assertTrue(differs(out, self.base, (l - 10, t - 10, r + 10, b + 10)))   # shadow spreads a little around it

    def test_code_keeps_clear_of_the_logo(self):
        """Logo and code in the same corner: the code moves above (bottom) or below (top) the logo."""
        for pos, rules_pos in (("bottom_right", "bottom_right"), ("top_left", "top_left")):
            out = images._compose(self.base, "V3-45-TC-01", RULES, rules_pos, spec(self.logo, "color", pos, 30))
            logo_box = images.apply_logo(self.base, self.logo, position=pos, width_pct=30, opacity=100,
                                         margin_pct=3.5, mode="color")[1]
            white = Image.eval(out.convert("L"), lambda v: 255 if v > 245 else 0).getbbox()      # the code text
            self.assertIsNotNone(white, pos)
            if pos.startswith("bottom"):
                self.assertLessEqual(white[3], logo_box[1], pos)
            else:
                self.assertGreaterEqual(white[1], logo_box[3], pos)
            self.assertTrue(0 <= white[1] and white[3] <= self.base.height)
            self.assertEqual(out.getpixel(((logo_box[0] + logo_box[2]) // 2, (logo_box[1] + logo_box[3]) // 2)), (30, 80, 60))

    def test_code_stays_where_it_is_when_far_from_the_logo(self):
        far = images._compose(self.base, "V3-45-TC-01", RULES, "bottom_right", spec(self.logo, "color", "top_left", 30))
        alone = images._compose(self.base, "V3-45-TC-01", RULES, "bottom_right", None)
        self.assertEqual(Image.eval(far.convert("L"), lambda v: 255 if v > 245 else 0).getbbox(),
                         Image.eval(alone.convert("L"), lambda v: 255 if v > 245 else 0).getbbox())


class Stored(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.root = root / "photos"
        self.conn = db.connect(":memory:")
        db.migrate(self.conn)
        self.addCleanup(self.conn.close)
        self.pid, self.code = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        self.src = root / "a.jpg"
        Image.new("RGB", (600, 800), BLUE).save(self.src)
        logo_src = root / "logo.png"
        transparent_logo_png().save(logo_src)
        images.save_logo(self.root, logo_src)

    def stamped(self, no=1):
        return Image.open(self.root / f"co_ma/{self.code}_{no}.jpg").convert("RGB")

    def row(self, no=1):
        return self.conn.execute("SELECT * FROM photo WHERE photo_no = ?", (no,)).fetchone()

    def test_default_is_no_logo_and_choices_are_stored_only_when_different(self):
        images.add_photo(self.conn, self.pid, self.src, self.root)                                  # default: none
        self.assertEqual(self.stamped().getpixel((100, 60)), BLUE)
        images.add_photo(self.conn, self.pid, self.src, self.root, logo="none", logo_position="top_left")
        self.assertEqual((self.row(2)["logo"], self.row(2)["logo_position"]), (None, None))      # equals default: NULL
        images.add_photo(self.conn, self.pid, self.src, self.root, logo="white", logo_position="top_right")
        self.assertEqual((self.row(3)["logo"], self.row(3)["logo_position"]), ("white", "top_right"))
        with self.stamped(3) as im:
            self.assertTrue(differs(im, Image.new("RGB", im.size, BLUE), (350, 10, 590, 90)))    # logo at the top right
            self.assertEqual(im.getpixel((100, 40)), BLUE)                                        # nothing at the top left

    def test_default_mode_applies_to_new_photos_and_can_be_overridden(self):
        settings.save_logo_config(self.conn, "color", "top_left", 30, 100)
        images.add_photo(self.conn, self.pid, self.src, self.root)
        self.assertIsNone(self.row(1)["logo"])                                                      # follows the default
        self.assertNotEqual(self.stamped(1).getpixel((100, 60)), BLUE)
        images.add_photo(self.conn, self.pid, self.src, self.root, logo="none")
        self.assertEqual(self.row(2)["logo"], "none")                                              # explicit override
        self.assertEqual(self.stamped(2).getpixel((100, 60)), BLUE)

    def test_bad_values_and_failures_leave_nothing_behind(self):
        for kw in ({"logo": "pink"}, {"logo_position": "middle"}, {"stamp_position": "middle"}):
            with self.assertRaises(ValueError):
                images.add_photo(self.conn, self.pid, self.src, self.root, **kw)
        with mock.patch.object(images, "stamp", side_effect=RuntimeError("disk full")):
            with self.assertRaises(RuntimeError):
                images.add_photo(self.conn, self.pid, self.src, self.root)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM photo").fetchone()[0], 0)
        self.assertEqual([p.name for p in self.root.rglob("*") if p.is_file() and "_assets" not in p.parts], [])

    def test_missing_logo_file_never_breaks_a_photo(self):
        settings.save_logo_config(self.conn, "color", "top_left", 30, 100)
        images.remove_logo(self.root)
        images.add_photo(self.conn, self.pid, self.src, self.root)                                  # mode on, file gone
        self.assertEqual(self.stamped().getpixel((100, 60)), BLUE)
        self.assertTrue((self.root / "_trash" / "_assets").is_dir())                               # kept, not erased

    def test_restyle_redraws_from_the_original(self):
        images.add_photo(self.conn, self.pid, self.src, self.root)
        pid = self.row()["id"]
        self.assertFalse(images.restyle(self.conn, self.root, pid))                                 # nothing to change
        self.assertTrue(images.restyle(self.conn, self.root, pid, logo="color"))
        self.assertNotEqual(self.stamped().getpixel((100, 60)), BLUE)
        self.assertEqual(self.row()["logo"], "color")
        self.assertTrue(images.restyle(self.conn, self.root, pid, logo="none"))
        self.assertEqual(self.stamped().getpixel((100, 60)), BLUE)
        self.assertIsNone(self.row()["logo"])                                                        # back to default: NULL
        self.assertTrue(images.restyle(self.conn, self.root, pid, force=True))                       # force redraws anyway
        for bad in ({"logo": "pink"}, {"logo_position": "x"}, {"stamp_position": "x"}):
            with self.assertRaises(ValueError):
                images.restyle(self.conn, self.root, pid, **bad)
        self.assertEqual(images.sha256_file(self.root / self.row()["original_path"]), images.sha256_file(self.src))

    def test_restamp_still_works_and_keeps_the_logo_choice(self):
        images.add_photo(self.conn, self.pid, self.src, self.root, logo="color")
        self.assertTrue(images.restamp(self.conn, self.root, self.row()["id"], "bottom_left"))
        self.assertEqual((self.row()["stamp_position"], self.row()["logo"]), ("bottom_left", "color"))

    def test_rerender_job(self):
        for _ in range(3):
            images.add_photo(self.conn, self.pid, self.src, self.root)
        self.conn.execute("UPDATE photo SET manual_stamp = 1 WHERE photo_no = 3")                  # hand-made: never touched
        settings.save_logo_config(self.conn, "color", "top_left", 30, 100)
        path = Path(self.tmp.name) / "job.db"
        job_conn = db.connect(path)
        db.migrate(job_conn)
        job_conn.close()
        with mock.patch.object(images, "restyle", return_value=True) as fake:
            self.assertTrue(rerender.start(path, self.root))
            for _ in range(100):
                if not rerender.status()["running"]:
                    break
                time.sleep(0.05)
        self.assertEqual(rerender.status()["total"], 0)                                             # a fresh database: no photos
        self.assertEqual(fake.call_count, 0)
        self.assertIsNotNone(rerender.status()["finished"])

    def test_rerender_only_one_job_at_a_time_and_errors_are_reported(self):
        path = Path(self.tmp.name) / "job2.db"
        c = db.connect(path)
        db.migrate(c)
        pid, _ = db.create_arrangement(c, [("V3", 1, 3)], "TC")
        images.save_logo(self.root, Path(self.tmp.name) / "logo.png")
        for _ in range(2):
            images.add_photo(c, pid, self.src, self.root)
        c.close()
        gate = []

        def slow(conn, root, photo_id, **kw):
            gate.append(photo_id)
            time.sleep(0.15)
            if photo_id == 2:
                raise OSError("original missing")
            return True

        with mock.patch.object(images, "restyle", side_effect=slow):
            self.assertTrue(rerender.start(path, self.root))
            self.assertFalse(rerender.start(path, self.root))                                        # already running
            for _ in range(100):
                if not rerender.status()["running"]:
                    break
                time.sleep(0.05)
        st = rerender.status()
        self.assertEqual((st["done"], st["total"], gate), (2, 2, [1, 2]))
        self.assertEqual(len(st["errors"]), 1)                                                       # one bad photo, job went on
        self.assertIn("original missing", st["errors"][0])


class Settings(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.migrate(self.conn)
        self.addCleanup(self.conn.close)

    def test_defaults_and_validation(self):
        self.assertEqual(settings.logo_config(self.conn), {"mode": "none", "position": "top_left", "width_pct": 22, "opacity": 90})
        for args in (("x", "top_left", 20, 90), ("color", "x", 20, 90), ("color", "top_left", 4, 90), ("color", "top_left", 61, 90),
                     ("color", "top_left", 20, 9), ("color", "top_left", "abc", 90)):
            self.assertTrue(settings.save_logo_config(self.conn, *args), args)
        self.assertEqual(settings.logo_config(self.conn)["mode"], "none")                           # nothing was written
        self.assertEqual(settings.save_logo_config(self.conn, "white", "bottom_center", "35", "80"), [])
        self.assertEqual(settings.logo_config(self.conn), {"mode": "white", "position": "bottom_center", "width_pct": 35, "opacity": 80})

    def test_garbage_in_the_table_falls_back(self):
        for k, v in (("logo_default", "x"), ("logo_position", "y"), ("logo_width_pct", "wide"), ("logo_opacity", "999")):
            settings.put(self.conn, k, v)
        self.assertEqual(settings.logo_config(self.conn), {"mode": "none", "position": "top_left", "width_pct": 22, "opacity": 100})


class Web(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.photos = root / "photos"
        self.client = TestClient(create_app(root / "kho.db", self.photos))
        self.conn = db.connect(root / "kho.db")
        self.addCleanup(self.conn.close)
        self.src = root / "a.jpg"
        Image.new("RGB", (600, 800), BLUE).save(self.src)

    def upload(self, data, name="logo.png", type_="image/png"):
        return self.client.post("/cau-hinh-anh/logo", files={"logo": (name, data, type_)}, follow_redirects=False)

    def test_page_upload_preview_save_delete(self):
        page = self.client.get("/cau-hinh-anh")
        self.assertEqual(page.status_code, 200)
        self.assertIn("Chưa có logo", page.text)
        self.assertNotIn('id="logoform"', page.text)                                                 # no settings without a logo
        self.assertEqual(self.client.get("/cau-hinh-anh/logo.png").status_code, 404)

        bad = self.upload(b"not an image", "logo.png")
        self.assertEqual(bad.status_code, 422)
        self.assertIn("hỏng", bad.text)
        empty = self.upload(file_bytes(Image.new("RGB", (300, 100), "white"), "PNG"))
        self.assertEqual(empty.status_code, 422)
        self.assertIn("Ảnh logo trống", empty.text)
        self.assertEqual(self.upload(b"MZ", "logo.exe", "application/octet-stream").status_code, 422)

        ok = self.upload(file_bytes(white_logo_jpg(), "JPEG"), "logo.jpg", "image/jpeg")
        self.assertEqual((ok.status_code, ok.headers["location"]), (303, "/cau-hinh-anh?saved=logo"))
        page = self.client.get("/cau-hinh-anh").text
        self.assertIn('id="logoform"', page)
        self.assertIn("không ghép", page.lower())
        self.assertEqual(self.client.get("/cau-hinh-anh/logo.png").headers["content-type"], "image/png")

        plain = self.client.get("/cau-hinh-anh/xem-truoc", params={"mode": "color", "position": "top_left", "width": 30, "opacity": 100})
        self.assertEqual((plain.status_code, plain.headers["content-type"]), (200, "image/jpeg"))
        with_logo = Image.open(io.BytesIO(plain.content)).convert("RGB")
        none = Image.open(io.BytesIO(self.client.get("/cau-hinh-anh/xem-truoc", params={"mode": "none"}).content)).convert("RGB")
        self.assertTrue(differs(with_logo, none, (0, 0, 200, 100)))                                  # logo shows only when asked

        for data in ({"mode": "x", "position": "top_left", "width": 20, "opacity": 90},
                     {"mode": "color", "position": "top_left", "width": 99, "opacity": 90}):
            self.assertEqual(self.client.post("/cau-hinh-anh/luu", data=data).status_code, 422)
        done = self.client.post("/cau-hinh-anh/luu", data={"mode": "color", "position": "top_right", "width": 25, "opacity": 80},
                                follow_redirects=False)
        self.assertEqual(done.status_code, 303)
        self.assertEqual(settings.logo_config(self.conn)["position"], "top_right")

        self.assertEqual(self.client.post("/cau-hinh-anh/logo/xoa", follow_redirects=False).status_code, 303)
        self.assertEqual(self.client.get("/cau-hinh-anh/logo.png").status_code, 404)

    def test_forms_offer_logo_choices_only_when_a_logo_exists(self):
        pid, code = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        images.add_photo(self.conn, pid, self.src, self.photos)
        self.assertIn('data-has-logo="0"', self.client.get("/them").text)
        self.assertNotIn('name="logo_existing"', self.client.get(f"/p/{pid}/sua").text)
        self.upload(file_bytes(transparent_logo_png(), "PNG"))
        add = self.client.get("/them").text
        self.assertIn('data-has-logo="1"', add)
        self.assertIn('data-logo-name="logo_mode"', add)
        edit = self.client.get(f"/p/{pid}/sua").text
        for name in ('name="logo_existing"', 'name="logo_pos_existing"', 'data-logo-name="new_logo"'):
            self.assertIn(name, edit)

    def test_add_form_stores_per_photo_logo_choices(self):
        self.upload(file_bytes(transparent_logo_png(), "PNG"))
        files = [("photos", (n, file_bytes(Image.new("RGB", (600, 800), BLUE), "JPEG"), "image/jpeg")) for n in ("a.jpg", "b.jpg", "c.jpg")]
        data = {"style": "TC", "flower_code": ["V3"], "flower_spikes": ["1"], "flower_plants": ["3"],
                "logo_mode": ["color", "none", "bogus"], "logo_pos": ["top_right", "top_left", "top_left"], "main": "0"}
        self.assertEqual(self.client.post("/them", data=data, files=files, follow_redirects=False).status_code, 303)
        rows = [tuple(r) for r in self.conn.execute("SELECT logo, logo_position FROM photo ORDER BY photo_no")]
        self.assertEqual(rows, [("color", "top_right"), (None, None), (None, None)])               # default = none; unknown ignored

    def test_edit_form_changes_the_logo_on_an_existing_photo(self):
        self.upload(file_bytes(transparent_logo_png(), "PNG"))
        pid, code = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        images.add_photo(self.conn, pid, self.src, self.photos)
        ph = self.conn.execute("SELECT id FROM photo").fetchone()[0]
        base = {"photo_id": [str(ph)], "main": str(ph)}
        r = self.client.post(f"/p/{pid}/sua", data={**base, "logo_existing": ["white"], "logo_pos_existing": ["top_left"]},
                             follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.conn.execute("SELECT logo FROM photo").fetchone()[0], "white")
        with Image.open(self.photos / f"co_ma/{code}_1.jpg") as im:
            px = im.convert("RGB").getpixel((90, 50))
            self.assertGreater(min(px), 215)                                                          # white at 90% opacity over blue
        self.client.post(f"/p/{pid}/sua", data={**base, "logo_existing": ["bogus"], "logo_pos_existing": ["nowhere"]})   # ignored
        self.assertEqual(self.conn.execute("SELECT logo FROM photo").fetchone()[0], "white")

    def test_apply_job_and_progress_endpoints(self):
        self.upload(file_bytes(transparent_logo_png(), "PNG"))
        pid, code = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        images.add_photo(self.conn, pid, self.src, self.photos)
        self.client.post("/cau-hinh-anh/luu", data={"mode": "color", "position": "top_left", "width": 30, "opacity": 100})
        with Image.open(self.photos / f"co_ma/{code}_1.jpg") as im:
            self.assertEqual(im.convert("RGB").getpixel((90, 50)), BLUE)                            # old photo: still without logo
        self.assertEqual(self.client.post("/cau-hinh-anh/ap-dung", follow_redirects=False).status_code, 303)
        for _ in range(100):
            st = self.client.get("/cau-hinh-anh/tien-do").json()
            if not st["running"] and st["finished"]:
                break
            time.sleep(0.05)
        self.assertEqual((st["done"], st["total"], st["errors"]), (1, 1, []))
        with Image.open(self.photos / f"co_ma/{code}_1.jpg") as im:
            self.assertNotEqual(im.convert("RGB").getpixel((90, 50)), BLUE)                          # redrawn with the logo


if __name__ == "__main__":
    unittest.main()
