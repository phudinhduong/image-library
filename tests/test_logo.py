import io
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

import json

from app import db, images, layout, rerender, settings
from app.main import create_app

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


def white_bbox(img):
    return Image.eval(img.convert("L"), lambda v: 255 if v > 245 else 0).getbbox()


def lay(**kw):
    """The default layout with some values changed: lay(logo={"x": .3}, code={"on": False})."""
    out, errors = layout.clean({k: v for k, v in kw.items()})
    assert not errors, errors
    return out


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


class LayoutDrawing(unittest.TestCase):
    def setUp(self):
        self.logo = images.prepare_logo(transparent_logo_png())          # 201 x 81, ratio ~2.5
        self.base = Image.new("RGB", (1000, 1500), BLUE)

    def test_default_is_style_5_logo_bottom_right_with_the_code_under_it(self):
        out = layout.render(self.base, "V3-LL-9001", lay(), self.logo)
        self.assertEqual(out.getpixel((815, 1297)), (255, 255, 255))             # white logo, 30% wide, centred at (.815, .865)
        self.assertEqual(self.base.getpixel((815, 1297)), BLUE)                  # the input is never modified
        box = Image.eval(out.convert("L"), lambda v: 255 if v > 245 else 0).crop((0, 1370, 1000, 1500)).getbbox()
        l, t, r, b = box                                                         # the code text only (logo ends above 1370)
        self.assertTrue(500 < l and r <= 1000 - 30 and b <= 1500 - 30, box)      # right half, inside the margin
        gold = [out.getpixel((x, y)) for y in range(1370, 1500) for x in range(650, 980, 6)]
        self.assertTrue(any(all(abs(c - g) < 30 for c, g in zip(px, (206, 176, 112))) for px in gold))   # the gold rule above the code

    def test_each_slot_lands_in_its_place(self):
        expect = {"top_left": (0, 0), "top_center": (1, 0), "top_right": (2, 0),
                  "bottom_left": (0, 1), "bottom_center": (1, 1), "bottom_right": (2, 1)}
        for slot, (col, row) in expect.items():
            out, (l, t, r, b) = layout.draw_logo(self.base, self.logo, lay()["logo"], "color", slot, 35)
            self.assertEqual(r - l, 300, slot)                                   # 30% of 1000
            self.assertEqual(out.getpixel(((l + r) // 2, (t + b) // 2)), (30, 80, 60), slot)
            cx = (l + r) / 2
            self.assertEqual(0 if cx < 400 else 1 if cx < 600 else 2, col, slot)
            self.assertEqual(0 if (t + b) / 2 < 750 else 1, row, slot)

    def test_free_position_is_the_block_centre_and_stays_inside(self):
        cfg = lay(logo={"x": 0.3, "y": 0.2, "w": 20})["logo"]
        _, (l, t, r, b) = layout.draw_logo(self.base, self.logo, cfg, "color", None, 35)
        self.assertEqual(((l + r) // 2, (t + b) // 2), (300, 300))
        for x, y in ((0, 0), (1, 1)):
            _, (l, t, r, b) = layout.draw_logo(self.base, self.logo, lay(logo={"x": x, "y": y})["logo"], "color", None, 35)
            self.assertTrue(l >= 0 and t >= 0 and r <= 1000 and b <= 1500, (x, y))

    def test_size_opacity_and_height_cap(self):
        out, (l, t, r, b) = layout.draw_logo(self.base, self.logo, lay(logo={"opacity": 50})["logo"], "color", "top_left", 35)
        mid = out.getpixel(((l + r) // 2, (t + b) // 2))
        self.assertNotEqual(mid, (30, 80, 60))                                   # half transparent: mixed with the photo
        self.assertNotEqual(mid, BLUE)
        wide = Image.new("RGB", (3000, 300), BLUE)                               # a very flat photo: height cap 30%
        _, (l2, t2, r2, b2) = layout.draw_logo(wide, self.logo, lay(logo={"w": 60})["logo"], "color", "top_left", 10)
        self.assertLessEqual(b2 - t2, 91)

    def test_white_mode_draws_white_with_a_shadow(self):
        out, (l, t, r, b) = layout.draw_logo(self.base, self.logo, lay()["logo"], "white", "top_left", 35)
        self.assertEqual(out.getpixel(((l + r) // 2, (t + b) // 2)), (255, 255, 255))
        self.assertTrue(differs(out, self.base, (l - 10, t - 10, r + 10, b + 10)))   # shadow spreads a little around it

    def test_code_keeps_clear_of_the_logo(self):
        """Logo and code asked for the same place: the code moves just above (lower half) or below (upper half)."""
        for y, below in ((0.9, False), (0.1, True)):
            conf = lay(logo={"mode": "color", "x": 0.5, "y": y, "w": 30}, code={"x": 0.5, "y": y, "rule": False})
            out = layout.render(self.base, "V3-LL-9001", conf, self.logo)
            logo_box = layout.draw_logo(self.base, self.logo, conf["logo"], "color", None, 35)[1]
            white = white_bbox(out)
            self.assertIsNotNone(white, y)
            self.assertTrue((white[1] >= logo_box[3]) if below else (white[3] <= logo_box[1]), (y, white, logo_box))
            self.assertTrue(0 <= white[1] and white[3] <= self.base.height)
            self.assertEqual(out.getpixel(((logo_box[0] + logo_box[2]) // 2, (logo_box[1] + logo_box[3]) // 2)), (30, 80, 60))

    def test_flat_photo_keeps_the_logo_above_the_code(self):
        """The default layout on a landscape photo: the logo is tall for its height and would cover the code.
        The code stays at the bottom and the logo moves up, never the code above the logo."""
        for size in ((1600, 1204), (1200, 1200), (1000, 1500)):
            base = Image.new("RGB", size, BLUE)
            out = layout.render(base, "V3-LL-9001", lay(logo={"mode": "color"}, code={"rule": False}), self.logo)
            greens = [(x, y) for y in range(0, size[1], 2) for x in range(0, size[0], 2) if out.getpixel((x, y)) == (30, 80, 60)]
            white = white_bbox(out)
            self.assertTrue(greens and white, size)
            self.assertLess(max(y for _, y in greens), white[1], size)             # the whole logo is above the code text
            self.assertGreater(white[1], size[1] * 0.85, size)                      # and the code is still at the bottom

    def test_code_styles_draw_around_the_chosen_centre(self):
        for style in ("text", "pill", "tag"):
            conf = lay(code={"style": style, "x": 0.4, "y": 0.3, "size": 6})
            out = layout.render(self.base, "V3-LL-9001", conf, None)
            l, t, r, b = ImageChops_diff_box(out, self.base)
            self.assertTrue(l < 400 < r and t < 450 < b, (style, (l, t, r, b)))
            self.assertTrue(l >= 0 and t >= 0 and r <= 1000 and b <= 1500, style)
        pill = layout.render(self.base, "V3-LL-9001", lay(code={"style": "pill", "x": 0.4, "y": 0.3}), None)
        text = layout.render(self.base, "V3-LL-9001", lay(code={"style": "text", "x": 0.4, "y": 0.3}), None)
        self.assertNotEqual(ImageChops_diff_box(pill, self.base), ImageChops_diff_box(text, self.base))   # a pill is bigger than bare text

    def test_corner_override_and_long_code_shrinks(self):
        out = layout.render(Image.new("RGB", (300, 600), "black"), "MIX-TT-45001-EXTRA-LONG", lay(), None, corner="top_left")
        l, t, r, b = white_bbox(out)
        self.assertLess(t, 60)
        self.assertLessEqual(r, 300)                                             # still fits the narrow photo

    def test_switches_and_photo_choices(self):
        plain = layout.render(self.base, "V3-LL-9001", lay(logo={"on": False}, code={"on": False}), self.logo)
        self.assertEqual(ImageChops_diff_box(plain, self.base), None)            # both off: nothing drawn
        no_code = layout.render(self.base, "V3-LL-9001", lay(code={"on": False}), self.logo)
        self.assertEqual(no_code.getpixel((815, 1297)), (255, 255, 255))
        self.assertIsNone(white_bbox(layout.render(self.base, "V3-LL-9001", lay(code={"on": False}), None)))   # no logo file: no logo
        no_logo = layout.render(self.base, "V3-LL-9001", lay(), self.logo, mode="none")                          # this photo: no logo
        self.assertEqual(no_logo.getpixel((815, 1297)), BLUE)
        on_again = layout.render(self.base, "V3-LL-9001", lay(logo={"on": False}), self.logo, mode="color")     # this photo: logo on
        self.assertEqual(on_again.getpixel((815, 1297)), (30, 80, 60))
        stamped_off = layout.render(self.base, "V3-LL-9001", lay(), self.logo, enabled=False)                    # collection stamp off
        self.assertEqual(stamped_off.getpixel((815, 1297)), (255, 255, 255))
        self.assertIsNone(white_bbox(stamped_off.crop((0, 1380, 1000, 1500))))                                  # ... and no code


def ImageChops_diff_box(a, b):
    from PIL import ImageChops
    return ImageChops.difference(a.convert("RGB"), b.convert("RGB")).getbbox()


class Stored(unittest.TestCase):
    AT_LOGO = (489, 692)                    # centre of the default logo on a 600 x 800 photo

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

    def test_default_logo_follows_the_layout_and_choices_are_stored_only_when_different(self):
        images.add_photo(self.conn, self.pid, self.src, self.root)                                  # default: white logo, bottom right
        self.assertEqual(self.stamped().getpixel(self.AT_LOGO), (255, 255, 255))
        images.add_photo(self.conn, self.pid, self.src, self.root, logo="white", logo_position="bottom_right")
        self.assertEqual((self.row(2)["logo"], self.row(2)["logo_position"]), (None, None))      # equals default: NULL
        images.add_photo(self.conn, self.pid, self.src, self.root, logo="color", logo_position="top_left")
        self.assertEqual((self.row(3)["logo"], self.row(3)["logo_position"]), ("color", "top_left"))
        with self.stamped(3) as im:
            self.assertLess(im.getpixel((111, 57))[2], 120)                                         # dark green logo at the top left
            self.assertEqual(im.getpixel(self.AT_LOGO), BLUE)                                       # nothing at the default place

    def test_layout_without_logo_means_new_photos_have_none_and_can_opt_in(self):
        self.assertEqual(layout.save(self.conn, {"logo": {"on": False}}), [])
        images.add_photo(self.conn, self.pid, self.src, self.root)
        self.assertIsNone(self.row(1)["logo"])                                                      # follows the layout
        self.assertEqual(self.stamped(1).getpixel(self.AT_LOGO), BLUE)
        images.add_photo(self.conn, self.pid, self.src, self.root, logo="white")
        self.assertEqual(self.row(2)["logo"], "white")                                             # explicit override
        self.assertEqual(self.stamped(2).getpixel(self.AT_LOGO), (255, 255, 255))

    def test_bad_values_and_failures_leave_nothing_behind(self):
        for kw in ({"logo": "pink"}, {"logo_position": "middle"}, {"stamp_position": "middle"}):
            with self.assertRaises(ValueError):
                images.add_photo(self.conn, self.pid, self.src, self.root, **kw)
        with mock.patch.object(images, "_compose", side_effect=RuntimeError("disk full")):
            with self.assertRaises(RuntimeError):
                images.add_photo(self.conn, self.pid, self.src, self.root)
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM photo").fetchone()[0], 0)
        self.assertEqual([p.name for p in self.root.rglob("*") if p.is_file() and "_assets" not in p.parts], [])

    def test_missing_logo_file_never_breaks_a_photo(self):
        images.remove_logo(self.root)
        images.add_photo(self.conn, self.pid, self.src, self.root)                                  # layout wants a logo, file gone
        self.assertEqual(self.stamped().getpixel(self.AT_LOGO), BLUE)
        self.assertTrue((self.root / "_trash" / "_assets").is_dir())                               # kept, not erased

    def test_restyle_redraws_from_the_original(self):
        images.add_photo(self.conn, self.pid, self.src, self.root)
        pid = self.row()["id"]
        self.assertFalse(images.restyle(self.conn, self.root, pid))                                 # nothing to change
        self.assertTrue(images.restyle(self.conn, self.root, pid, logo="none"))
        self.assertEqual(self.stamped().getpixel(self.AT_LOGO), BLUE)
        self.assertEqual(self.row()["logo"], "none")
        self.assertTrue(images.restyle(self.conn, self.root, pid, logo="white"))
        self.assertEqual(self.stamped().getpixel(self.AT_LOGO), (255, 255, 255))
        self.assertIsNone(self.row()["logo"])                                                        # back to default: NULL
        self.assertTrue(images.restyle(self.conn, self.root, pid, force=True))                       # force redraws anyway
        for bad in ({"logo": "pink"}, {"logo_position": "x"}, {"stamp_position": "x"}):
            with self.assertRaises(ValueError):
                images.restyle(self.conn, self.root, pid, **bad)
        self.assertEqual(images.sha256_file(self.root / self.row()["original_path"]), images.sha256_file(self.src))

    def test_changing_the_layout_changes_a_photo_only_when_it_is_redrawn(self):
        images.add_photo(self.conn, self.pid, self.src, self.root)
        pid = self.row()["id"]
        layout.save(self.conn, {"logo": {"x": 0.2, "y": 0.1, "mode": "color"}})
        self.assertEqual(self.stamped().getpixel(self.AT_LOGO), (255, 255, 255))                   # old picture untouched
        self.assertTrue(images.restyle(self.conn, self.root, pid, force=True))
        self.assertEqual(self.stamped().getpixel(self.AT_LOGO), BLUE)                              # logo moved away
        self.assertLess(self.stamped().getpixel((120, 80))[2], 120)                                 # ... to the new place, in colour

    def test_restamp_still_works_and_keeps_the_logo_choice(self):
        images.add_photo(self.conn, self.pid, self.src, self.root, logo="color")
        self.assertTrue(images.restamp(self.conn, self.root, self.row()["id"], "bottom_left"))
        self.assertEqual((self.row()["stamp_position"], self.row()["logo"]), ("bottom_left", "color"))

    def test_rerender_job(self):
        for _ in range(3):
            images.add_photo(self.conn, self.pid, self.src, self.root)
        self.conn.execute("UPDATE photo SET manual_stamp = 1 WHERE photo_no = 3")                  # hand-made: never touched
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

    def test_server_start_redraws_pictures_whose_look_is_out_of_date(self):
        path = Path(self.tmp.name) / "kho.db"
        c = db.connect(path)
        db.migrate(c)
        pid, code = db.create_arrangement(c, [("V3", 1, 3)], "TC")
        images.add_photo(c, pid, self.src, self.root)
        c.execute("DELETE FROM setting WHERE key = 'layout_applied'")
        stale = Image.open(self.root / f"co_ma/{code}_1.jpg").convert("RGB")
        layout.save(c, {"logo": {"x": 0.2, "y": 0.1, "mode": "color"}})                           # changed while the server was off
        c.close()

        def wait():
            for _ in range(200):
                if not rerender.status()["running"]:
                    break
                time.sleep(0.05)

        self.assertTrue(rerender.start_if_stale(path, self.root))
        wait()
        fresh = Image.open(self.root / f"co_ma/{code}_1.jpg").convert("RGB")
        self.assertEqual(stale.getpixel((120, 80)), BLUE)
        self.assertLess(fresh.getpixel((120, 80))[2], 120)                                         # logo now at its new place
        self.assertFalse(rerender.start_if_stale(path, self.root))                                 # up to date: nothing to do
        c = db.connect(path)
        layout.save(c, {"code": {"style": "pill"}})
        c.close()
        self.assertTrue(rerender.start_if_stale(path, self.root))                                  # layout changed again
        wait()

    def test_rerender_only_one_job_at_a_time_and_errors_are_reported(self):
        path = Path(self.tmp.name) / "job2.db"
        c = db.connect(path)
        db.migrate(c)
        pid, _ = db.create_arrangement(c, [("V3", 1, 3)], "TC")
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


class LayoutSettings(unittest.TestCase):
    def setUp(self):
        self.conn = db.connect(":memory:")
        db.migrate(self.conn)
        self.addCleanup(self.conn.close)

    def test_default_is_style_5_and_nothing_stored_means_default(self):
        self.assertEqual(layout.load(self.conn), layout.DEFAULT)
        d = layout.defaults(self.conn)
        self.assertEqual(d, {"mode": "white", "position": "bottom_right", "corner": "bottom_right"})

    def test_validation_stores_nothing_when_anything_is_wrong(self):
        bad = [{"logo": {"w": 99}}, {"logo": {"w": "wide"}}, {"logo": {"opacity": 5}}, {"logo": {"mode": "pink"}},
               {"logo": {"x": 1.5}}, {"code": {"style": "neon"}}, {"code": {"size": 40}}, {"code": {"color": "red"}},
               {"code": {"accent": "#12"}}]
        for raw in bad:
            self.assertTrue(layout.save(self.conn, raw), raw)
        self.assertEqual(layout.load(self.conn), layout.DEFAULT)                                     # nothing was written

    def test_save_load_roundtrip_and_partial_layouts_fill_in_the_defaults(self):
        self.assertEqual(layout.save(self.conn, {"logo": {"x": 0.2, "y": 0.1, "w": 35, "mode": "color"}, "code": {"style": "pill", "size": 6.5}}), [])
        got = layout.load(self.conn)
        self.assertEqual((got["logo"]["x"], got["logo"]["w"], got["logo"]["mode"]), (0.2, 35, "color"))
        self.assertEqual((got["code"]["style"], got["code"]["size"], got["code"]["accent"]), ("pill", 6.5, "#ceb070"))   # accent: default
        self.assertEqual(layout.defaults(self.conn), {"mode": "color", "position": "top_left", "corner": "bottom_right"})

    def test_garbage_in_the_table_falls_back_and_unknown_keys_are_ignored(self):
        for text in ("not json", "[1,2]", '{"logo": {"w": 999}}', "null"):
            settings.put(self.conn, "layout", text)
            self.assertEqual(layout.load(self.conn), layout.DEFAULT, text)
        out, errors = layout.clean({"logo": {"evil": 1}, "other": 2})
        self.assertEqual((out, errors), (layout.DEFAULT, []))

    def test_nearest_slot_and_corner(self):
        self.assertEqual(layout.nearest_slot(0.1, 0.1), "top_left")
        self.assertEqual(layout.nearest_slot(0.5, 0.9), "bottom_center")
        self.assertEqual(layout.nearest_slot(0.9, 0.4), "top_right")
        self.assertEqual(layout.nearest_corner(0.3, 0.7), "bottom_left")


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
        self.assertIn('id="editor"', page.text)                                                      # the code can be laid out without a logo
        self.assertIn('data-has-logo="0"', page.text)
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
        self.assertIn('data-has-logo="1"', self.client.get("/cau-hinh-anh").text)
        self.assertEqual(self.client.get("/cau-hinh-anh/logo.png").headers["content-type"], "image/png")

        for shape, size in (("doc", (667, 1000)), ("vuong", (800, 800)), ("ngang", (1000, 667)), ("zzz", (667, 1000))):
            r = self.client.get("/cau-hinh-anh/mau.jpg", params={"shape": shape})
            self.assertEqual((r.status_code, r.headers["content-type"]), (200, "image/jpeg"))
            self.assertEqual(Image.open(io.BytesIO(r.content)).size, size, shape)

        def preview(**lay):
            r = self.client.get("/cau-hinh-anh/xem-truoc", params={"l": json.dumps(lay)} if lay else {})
            self.assertEqual((r.status_code, r.headers["content-type"]), (200, "image/jpeg"))
            return Image.open(io.BytesIO(r.content)).convert("RGB")

        with_logo, without = preview(), preview(logo={"on": False}, code={"on": False})
        self.assertTrue(differs(with_logo, without, (400, 800, 660, 1000)))                           # logo and code show only when asked
        self.assertEqual(self.client.get("/cau-hinh-anh/xem-truoc", params={"l": json.dumps({"logo": {"w": 99}})}).status_code, 422)
        self.assertEqual(self.client.get("/cau-hinh-anh/xem-truoc", params={"l": "not json"}).status_code, 200)   # falls back to the saved layout

        for body in ({"logo": {"w": 99}}, {"logo": {"mode": "x"}}, {"code": {"style": "neon"}}, {"code": {"color": "red"}}):
            r = self.client.post("/cau-hinh-anh/luu", json=body)
            self.assertEqual(r.status_code, 422, body)
            self.assertTrue(r.json()["errors"])
        self.assertEqual(self.client.post("/cau-hinh-anh/luu", content=b"{oops", headers={"content-type": "application/json"}).status_code, 422)
        done = self.client.post("/cau-hinh-anh/luu", json={"logo": {"x": 0.25, "y": 0.1, "w": 28}, "code": {"style": "pill"}})
        self.assertEqual((done.status_code, done.json()), (200, {"ok": True}))
        saved = layout.load(self.conn)
        self.assertEqual((saved["logo"]["x"], saved["logo"]["w"], saved["code"]["style"]), (0.25, 28, "pill"))
        self.assertIn('"pill"', self.client.get("/cau-hinh-anh").text)                                # the page opens with the saved layout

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
        self.assertEqual(rows, [("color", "top_right"), ("none", "top_left"), (None, "top_left")])   # default = white, bottom right; unknown mode ignored

    def test_edit_form_changes_the_logo_on_an_existing_photo(self):
        self.upload(file_bytes(transparent_logo_png(), "PNG"))
        pid, code = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        images.add_photo(self.conn, pid, self.src, self.photos)
        ph = self.conn.execute("SELECT id FROM photo").fetchone()[0]
        base = {"photo_id": [str(ph)], "main": str(ph)}
        r = self.client.post(f"/p/{pid}/sua", data={**base, "logo_existing": ["color"], "logo_pos_existing": ["top_left"]},
                             follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.conn.execute("SELECT logo FROM photo").fetchone()[0], "color")
        with Image.open(self.photos / f"co_ma/{code}_1.jpg") as im:
            self.assertLess(im.convert("RGB").getpixel((111, 57))[2], 120)                            # dark green logo, top left
        self.client.post(f"/p/{pid}/sua", data={**base, "logo_existing": ["bogus"], "logo_pos_existing": ["nowhere"]})   # ignored
        self.assertEqual(self.conn.execute("SELECT logo FROM photo").fetchone()[0], "color")

    def test_apply_job_and_progress_endpoints(self):
        self.upload(file_bytes(transparent_logo_png(), "PNG"))
        pid, code = db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        images.add_photo(self.conn, pid, self.src, self.photos)
        self.client.post("/cau-hinh-anh/luu", json={"logo": {"x": 0.2, "y": 0.1, "mode": "color"}})
        with Image.open(self.photos / f"co_ma/{code}_1.jpg") as im:
            self.assertEqual(im.convert("RGB").getpixel((120, 80)), BLUE)                            # old photo: logo not moved yet
        self.assertEqual(self.client.post("/cau-hinh-anh/ap-dung", follow_redirects=False).status_code, 303)
        for _ in range(100):
            st = self.client.get("/cau-hinh-anh/tien-do").json()
            if not st["running"] and st["finished"]:
                break
            time.sleep(0.05)
        self.assertEqual((st["done"], st["total"], st["errors"]), (1, 1, []))
        with Image.open(self.photos / f"co_ma/{code}_1.jpg") as im:
            self.assertLess(im.convert("RGB").getpixel((120, 80))[2], 120)                           # redrawn: logo at its new place


if __name__ == "__main__":
    unittest.main()
