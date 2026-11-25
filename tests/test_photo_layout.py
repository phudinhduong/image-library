import copy
import json
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import db, images, layout
from app.main import create_app
from tests import login_as


class PhotoLayout(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db_path, self.photos = root / "kho.db", root / "photos"
        self.client = TestClient(create_app(self.db_path, self.photos))
        self.conn = db.connect(self.db_path)
        self.addCleanup(self.conn.close)
        self.pid, self.code = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL")
        src = root / "in.jpg"
        Image.new("RGB", (600, 900), (30, 90, 60)).save(src)
        self.photo = images.add_photo(self.conn, self.pid, src, self.photos)
        self.base = f"/p/{self.pid}/anh/{self.photo}"

    def stamped(self):
        rel = self.conn.execute("SELECT stamped_path FROM photo WHERE photo_code = ?", (self.photo,)).fetchone()[0]
        return (self.photos / rel).read_bytes()

    def moved(self):
        lay = copy.deepcopy(layout.load(self.conn))
        lay["code"].update(x=0.5, y=0.1)                   # code to the top middle
        return lay

    def test_page_and_pictures(self):
        page = self.client.get(f"{self.base}/logo-ma")
        self.assertEqual(page.status_code, 200)
        self.assertIn('data-per-photo="1"', page.text)
        self.assertIn(self.photo, page.text)
        self.assertEqual(self.client.get(f"{self.base}/nen.jpg").status_code, 200)
        self.assertEqual(self.client.get(f"{self.base}/xem-truoc?l=" + json.dumps(self.moved())).status_code, 200)
        self.assertEqual(self.client.get(f"{self.base}/xem-truoc?l=" + json.dumps({"code": {"size": 99}})).status_code, 422)
        self.assertEqual(self.client.get(f"/p/{self.pid}/anh/nope_1/logo-ma").status_code, 404)

    def test_own_layout_is_saved_redrawn_and_can_be_dropped(self):
        before = self.stamped()
        r = self.client.post(f"{self.base}/luu", json=self.moved())
        self.assertEqual(r.status_code, 200)
        self.assertIsNotNone(self.conn.execute("SELECT layout FROM photo WHERE photo_code = ?", (self.photo,)).fetchone()[0])
        self.assertNotEqual(self.stamped(), before)                                  # the picture was drawn again
        self.assertIn("(đã chỉnh riêng)", self.client.get(f"/p/{self.pid}/sua").text)
        self.assertIn("Logo và mã trên ảnh", self.client.get(f"/p/{self.pid}/sua").text)   # change log entry
        self.assertEqual(self.client.post(f"{self.base}/mac-dinh").status_code, 200)
        self.assertIsNone(self.conn.execute("SELECT layout FROM photo WHERE photo_code = ?", (self.photo,)).fetchone()[0])
        self.assertEqual(self.stamped(), before)

    def test_it_survives_a_shop_wide_redraw_and_same_as_shop_is_not_stored(self):
        self.client.post(f"{self.base}/luu", json=self.moved())
        mine = self.stamped()
        images.restyle(self.conn, self.photos, self.conn.execute("SELECT id FROM photo").fetchone()[0], force=True)   # what "apply to all" does
        self.assertEqual(self.stamped(), mine)
        self.client.post(f"{self.base}/luu", json=layout.load(self.conn))
        self.assertIsNone(self.conn.execute("SELECT layout FROM photo WHERE photo_code = ?", (self.photo,)).fetchone()[0])

    def test_bad_layout_manual_stamp_and_staff(self):
        bad = self.moved()
        bad["code"]["style"] = "nope"
        self.assertEqual(self.client.post(f"{self.base}/luu", json=bad).status_code, 422)
        self.assertEqual(self.client.post(f"{self.base}/luu", content=b"not json").status_code, 422)
        login_as(self.client, "user")                                                # staff may use it too
        self.assertEqual(self.client.post(f"{self.base}/luu", json=self.moved()).status_code, 200)
        self.conn.execute("UPDATE photo SET manual_stamp = 1")
        self.assertEqual(self.client.post(f"{self.base}/luu", json=self.moved()).status_code, 422)


if __name__ == "__main__":
    unittest.main()
