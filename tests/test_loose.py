import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import db, images, layout, loose
from app.main import create_app
from tests import login_as


def jpg(color=(30, 90, 60), size=(600, 900)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG")
    return buf.getvalue()


class Loose(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.photos = root / "photos"
        self.client = TestClient(create_app(root / "kho.db", self.photos))
        self.conn = db.connect(root / "kho.db")
        self.addCleanup(self.conn.close)
        logo = root / "logo.png"
        Image.new("RGBA", (200, 80), (200, 30, 30, 255)).save(logo)
        images.save_logo(self.photos, logo)
        login_as(self.client, "user")                      # staff may use the page

    def upload(self, *names):
        return self.client.post("/anh-roi/tai-len", files=[("photo", (n, jpg(), "image/jpeg")) for n in names], follow_redirects=False)

    def stamped(self, pid):
        return (self.photos / loose.get(self.conn, pid)["stamped_path"]).read_bytes()

    def test_upload_edit_zip_delete_restore(self):
        r = self.upload("a.jpg", "b.jpg", "bad.txt")
        self.assertEqual(r.status_code, 303)
        self.assertIn("n=2", r.headers["location"])
        self.assertIn("err=", r.headers["location"])
        a, b = sorted(p["id"] for p in loose.all_photos(self.conn))
        page = self.client.get("/anh-roi")
        self.assertIn("a.jpg", page.text)
        self.assertEqual(self.client.get(f"/anh-roi/{a}/sua").status_code, 200)
        self.assertEqual(self.client.get("/anh-roi/0/sua").status_code, 200)
        self.assertEqual(self.client.get("/logo.png").status_code, 200)        # the editor sketch works for staff
        self.assertEqual(self.client.get(f"/anh-roi/{a}/xem-truoc?t=Giảm 20%").status_code, 200)
        self.assertEqual(self.client.get(f"/anh-roi/{a}/xem-truoc?t=" + "x" * 61).status_code, 422)

        # common look with a text: both photos change
        before_a, before_b = self.stamped(a), self.stamped(b)
        lay = layout.load(self.conn)
        r = self.client.post("/anh-roi/0/luu", json={"layout": lay, "text": "Tết  2027"})
        self.assertEqual(r.json(), {"ok": True})
        self.assertNotEqual(self.stamped(a), before_a)
        self.assertNotEqual(self.stamped(b), before_b)
        self.assertEqual(loose.common(self.conn)[1], "Tết 2027")

        # own look for b only: a is untouched, then b follows the common look again
        after_a, common_b = self.stamped(a), self.stamped(b)
        own = json.loads(json.dumps(lay))
        own["code"].update(x=0.5, y=0.1)
        self.assertEqual(self.client.post(f"/anh-roi/{b}/luu", json={"layout": own, "text": "Riêng"}).json(), {"ok": True})
        self.assertEqual(self.stamped(a), after_a)
        self.assertNotEqual(self.stamped(b), common_b)
        self.assertEqual(self.client.post(f"/anh-roi/{b}/luu", json={"layout": {"code": {"size": 99}}, "text": ""}).status_code, 422)
        self.client.post(f"/anh-roi/{b}/mac-dinh")
        self.assertEqual(self.stamped(b), common_b)

        with zipfile.ZipFile(io.BytesIO(self.client.get("/anh-roi/zip").content)) as z:
            self.assertEqual(len(z.namelist()), 2)
        with zipfile.ZipFile(io.BytesIO(self.client.get(f"/anh-roi/zip?id={a}").content)) as z:
            self.assertEqual(z.namelist(), [f"{a}-a.jpg"])
        self.assertIn("attachment", self.client.get(f"/anh-roi/{a}/anh.jpg?tai=1").headers["content-disposition"])

        self.client.post("/anh-roi/xoa", data={"id": [str(a)]})
        self.assertIsNone(loose.get(self.conn, a))
        self.assertEqual(self.client.get(f"/anh-roi/{a}/sua").status_code, 404)
        self.assertTrue(any(self.photos.glob(f"_trash/roi-{a}/goc/*")))
        login_as(self.client)                                                  # the trash page is admin only
        self.assertIn(f"roi-{a}", self.client.get("/thung-rac").text)
        self.client.post("/thung-rac/khoi-phuc", data={"name": [f"roi-{a}"]})
        self.assertEqual(len(loose.all_photos(self.conn)), 2)
        self.assertFalse((self.photos / "_trash" / f"roi-{a}").exists())


if __name__ == "__main__":
    unittest.main()
