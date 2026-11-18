import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image

from app import api, batch, db, images, search, settings
from app.main import create_app

ALL = [s[0] for s in api.SCOPES if s[0] != "url_key"]      # every read permission; url_key changes link format


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.db_path, self.photos = root / "kho.db", root / "photos"
        self.client = TestClient(create_app(self.db_path, self.photos))
        self.conn = db.connect(self.db_path)
        self.addCleanup(self.conn.close)
        src = root / "a.jpg"
        Image.new("RGB", (600, 800), "#1432c8").save(src)
        # A: visible, two photos (second internal), prices
        self.a, self.code_a = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL", pot_type="GS",
                                                    retail_price=1500000, wholesale_price=1100000, note="chậu sóng")
        images.add_photo(self.conn, self.a, src, self.photos)
        images.add_photo(self.conn, self.a, src, self.photos, shareable=0, postable=0)
        # B: mixed flowers with a 2-spike line, no photo, no price
        self.b, self.code_b = db.create_arrangement(self.conn, [("V3", 1, 5), ("A33", 2, 4)], "TC")
        # C: hidden, one photo
        self.c, self.code_c = db.create_arrangement(self.conn, [("HPT", 1, 2)], "TT", retail_price=500000)
        images.add_photo(self.conn, self.c, src, self.photos)
        db.set_hidden(self.conn, self.c)

    def key(self, scopes=ALL, name="Javis"):
        return api.create_key(self.conn, name, scopes)[1]

    def get(self, url, token, **params):
        return self.client.get(url, params=params, headers={"Authorization": f"Bearer {token}"} if token else {})


class Keys(Base):
    def test_token_is_shown_once_and_only_its_hash_is_stored(self):
        kid, token = api.create_key(self.conn, "Javis", ["products"])
        row = self.conn.execute("SELECT * FROM api_key WHERE id = ?", (kid,)).fetchone()
        self.assertTrue(token.startswith("kho_") and len(token) > 30)
        self.assertNotIn(token, " ".join(str(v) for v in tuple(row)))           # the token itself is not in the table
        self.assertEqual(row["token_hint"], token[-4:])

    def test_auth_ways_and_failures(self):
        t = self.key()
        self.assertEqual(self.get("/api/v1/ping", t).json()["key"], "Javis")
        self.assertEqual(self.client.get("/api/v1/ping", headers={"X-API-Key": t}).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/ping", params={"key": t}).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/ping").status_code, 401)
        self.assertEqual(self.get("/api/v1/ping", "kho_wrong").status_code, 401)
        self.assertEqual(self.conn.execute("SELECT use_count FROM api_key").fetchone()[0], 3)

    def test_disable_regenerate_delete(self):
        kid, t = api.create_key(self.conn, "Javis", ALL)
        api.update_key(self.conn, kid, "Javis", ALL, active=False)
        self.assertEqual(self.get("/api/v1/ping", t).status_code, 401)
        api.update_key(self.conn, kid, "Javis 2", ["products"], active=True)
        self.assertEqual(self.get("/api/v1/ping", t).json(), {"ok": True, "key": "Javis 2", "scopes": ["products"]})
        t2 = api.regenerate(self.conn, kid)
        self.assertEqual(self.get("/api/v1/ping", t).status_code, 401)            # old token stops at once
        self.assertEqual(self.get("/api/v1/ping", t2).status_code, 200)
        api.delete_key(self.conn, kid)
        self.assertEqual(self.get("/api/v1/ping", t2).status_code, 401)

    def test_names_and_unknown_scopes(self):
        with self.assertRaises(ValueError):
            api.create_key(self.conn, "  ", ALL)
        kid, _ = api.create_key(self.conn, "x", ["products", "root", "photos"])
        self.assertEqual(api.list_keys(self.conn)[0]["scopes"], ["products", "photos"])


class Endpoints(Base):
    def test_products_with_every_scope(self):
        t = self.key()
        r = self.get("/api/v1/products", t)
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual(data["total"], 3)                                         # hidden scope: C included
        a = next(p for p in data["items"] if p["code"] == self.code_a)
        self.assertEqual((a["retail_price"], a["wholesale_price"], a["hidden"]), (1500000, 1100000, False))
        self.assertEqual(a["style"], {"code": "LL", "name": "Leo lũa"})
        self.assertEqual(a["flowers"], [{"code": "V3", "spikes": 1, "plants": 3, "label": "V3", "color": ""}])
        self.assertEqual([(p["code"], p["main"], p["internal"]) for p in a["photos"]],
                         [(f"{self.code_a}_1", True, False), (f"{self.code_a}_2", False, True)])
        self.assertTrue(a["photos"][0]["url"].endswith(f"/api/v1/photos/{self.code_a}_1"))
        self.assertIn("size=thumb", a["photos"][0]["thumb_url"])
        b = next(p for p in data["items"] if p["code"] == self.code_b)
        self.assertEqual([f["label"] for f in b["flowers"]], ["V3", "A33-2v"])
        self.assertIsNone(b["retail_price"])

    def test_scopes_limit_what_is_returned(self):
        t = self.key(["products"])
        data = self.get("/api/v1/products", t).json()
        self.assertEqual(data["total"], 2)                                         # no hidden scope
        a = next(p for p in data["items"] if p["code"] == self.code_a)
        for field in ("retail_price", "wholesale_price", "hidden", "photos"):
            self.assertNotIn(field, a)
        self.assertEqual(self.get(f"/api/v1/products/{self.code_c}", t).status_code, 404)
        self.assertEqual(self.get("/api/v1/catalog", t).status_code, 403)
        self.assertEqual(self.get(f"/api/v1/photos/{self.code_a}_1", t).status_code, 403)
        self.assertIn("catalog", self.get("/api/v1/catalog", t).json()["detail"])
        t2 = self.key(["catalog"])
        self.assertEqual(self.get("/api/v1/products", t2).status_code, 403)

    def test_internal_photos_need_their_own_scope(self):
        t = self.key([s for s in ALL if s != "internal_photos"])
        a = self.get(f"/api/v1/products/{self.code_a}", t).json()
        self.assertEqual([p["code"] for p in a["photos"]], [f"{self.code_a}_1"])
        self.assertNotIn("internal", a["photos"][0])
        self.assertEqual(self.get(f"/api/v1/photos/{self.code_a}_2", t).status_code, 404)
        ok = self.get(f"/api/v1/photos/{self.code_a}_1", t)
        self.assertEqual((ok.status_code, ok.headers["content-type"]), (200, "image/jpeg"))
        self.assertEqual(self.get(f"/api/v1/photos/{self.code_a}_1", t, size="thumb").status_code, 200)
        self.assertEqual(self.get(f"/api/v1/photos/{self.code_a}_2", self.key()).status_code, 200)

    def test_hidden_photo_needs_hidden_scope(self):
        t = self.key(["products", "photos"])
        self.assertEqual(self.get(f"/api/v1/photos/{self.code_c}_1", t).status_code, 404)
        self.assertEqual(self.get(f"/api/v1/photos/{self.code_c}_1", self.key(["photos", "hidden"])).status_code, 200)

    def test_product_by_code_any_case_or_id(self):
        t = self.key()
        self.assertEqual(self.get(f"/api/v1/products/{self.code_b.lower()}", t).json()["id"], self.b)
        self.assertEqual(self.get(f"/api/v1/products/{self.a}", t).json()["code"], self.code_a)
        self.assertEqual(self.get("/api/v1/products/NOPE-1", t).status_code, 404)

    def test_search_filters(self):
        t = self.key()
        codes = lambda **p: sorted(x["code"] for x in self.get("/api/v1/products", t, **p).json()["items"])
        self.assertEqual(codes(q="a33"), [self.code_b])
        self.assertEqual(codes(style="LL"), [self.code_a])
        self.assertEqual(codes(pmin=1000000), [self.code_a])
        no_price = self.key(["products"])
        self.assertEqual(len(self.get("/api/v1/products", no_price, pmin=1000000).json()["items"]), 2)   # price filter ignored

    def test_url_key_puts_the_key_in_photo_links(self):
        t = self.key(ALL + ["url_key"])
        url = self.get(f"/api/v1/products/{self.code_a}", t).json()["photos"][0]["url"]
        self.assertIn(f"key={t}", url)
        self.assertEqual(self.client.get(url.replace("http://testserver", "")).status_code, 200)   # works with no header
        plain = self.get(f"/api/v1/products/{self.code_a}", self.key()).json()["photos"][0]["url"]
        self.assertNotIn("key=", plain)

    def test_catalog(self):
        data = self.get("/api/v1/catalog", self.key()).json()
        self.assertIn({"code": "LL", "name": "Leo lũa"}, data["styles"])
        self.assertEqual(data["flowers"], ["A33", "V3"])

    def test_batch_json_and_zip(self):
        t = self.key()
        r = self.get("/api/v1/batch", t, codes=f"{self.code_a},{self.code_b},NOPE", photos="main").json()
        self.assertEqual([i["code"] for i in r["items"]], [self.code_a, self.code_b])
        self.assertEqual(r["not_found"], ["NOPE"])
        self.assertEqual(len(r["items"][0]["photos"]), 1)
        self.assertIn(f"Mã: {self.code_a}", r["items"][0]["caption"])
        self.assertIn(r["items"][0]["caption"], r["text"])
        allp = self.get("/api/v1/batch", t, codes=self.code_a, photos="all").json()
        self.assertEqual(len(allp["items"][0]["photos"]), 2)                      # internal included with that scope
        z = self.get("/api/v1/batch.zip", t, codes=f"{self.code_a},{self.code_b}")
        self.assertEqual(z.headers["content-type"], "application/zip")
        names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
        self.assertEqual(sorted(names), sorted([f"{self.code_a}_1.jpg", "mo-ta.txt"]))
        self.assertEqual(self.get("/api/v1/batch.zip", t, codes="NOPE").status_code, 404)
        self.assertEqual(self.get("/api/v1/batch", self.key(["products"]), codes=self.code_a).status_code, 403)

    def test_batch_without_price_scope_hides_the_price_in_captions(self):
        t = self.key(["products", "batch"])
        cap = self.get("/api/v1/batch", t, codes=self.code_a).json()["items"][0]["caption"]
        self.assertIn("Giá: Liên hệ", cap)
        self.assertNotIn("1.500.000", cap)


class CaptionTemplate(Base):
    def test_check(self):
        self.assertIsNone(settings.check_template("{code} - {name}\n{price}"))
        self.assertIn("{bogus}", settings.check_template("{code} {bogus}"))
        self.assertIsNotNone(settings.check_template("{code"))
        self.assertIsNotNone(settings.check_template("   "))

    def test_template_is_used_everywhere(self):
        settings.put(self.conn, "caption_template", "🌸 {code} | {flowers} | {price} | {note}")
        expected = f"🌸 {self.code_a} | V3 ×3 | 1.500.000đ | chậu sóng"
        self.assertEqual(search.detail(self.conn, self.a)["text"], expected)               # detail page copy button
        self.assertEqual(batch.collect(self.conn, [self.a])[0][0]["caption"], expected)    # batch page
        api_caption = self.get("/api/v1/batch", self.key(), codes=self.code_a).json()["items"][0]["caption"]
        self.assertEqual(api_caption, expected)

    def test_settings_page_saves_and_rejects(self):
        r = self.client.post("/cau-hinh-api/mau-mo-ta", data={"template": "{code}\r\n{price}"}, follow_redirects=False)
        self.assertEqual(r.status_code, 303)
        self.assertEqual(settings.get(self.conn, "caption_template"), "{code}\n{price}")
        bad = self.client.post("/cau-hinh-api/mau-mo-ta", data={"template": "{code} {gia}"})
        self.assertEqual(bad.status_code, 422)
        self.assertIn("{gia}", bad.text)
        self.assertEqual(settings.get(self.conn, "caption_template"), "{code}\n{price}")       # unchanged


class SettingsPage(Base):
    def test_create_shows_token_once_and_lists_key(self):
        r = self.client.post("/cau-hinh-api/khoa", data={"name": "Javis", "scope": ["products", "photos"]})
        self.assertEqual(r.status_code, 200)
        token = r.text.split('data-copy="')[1].split('"')[0]
        self.assertTrue(token.startswith("kho_"))
        self.assertEqual(self.get("/api/v1/ping", token).json()["scopes"], ["photos", "products"])
        page = self.client.get("/cau-hinh-api").text
        self.assertNotIn(token, page)                                                       # never shown again
        self.assertIn(f"…{token[-4:]}", page)

    def test_update_regenerate_delete_through_the_page(self):
        kid, t = api.create_key(self.conn, "Javis", ["products"])
        r = self.client.post(f"/cau-hinh-api/khoa/{kid}", data={"name": "Javis", "scope": ["products", "catalog"]},
                             follow_redirects=False)                                        # no "active": switched off
        self.assertEqual(r.status_code, 303)
        self.assertEqual(self.get("/api/v1/ping", t).status_code, 401)
        self.client.post(f"/cau-hinh-api/khoa/{kid}", data={"name": "Javis", "scope": ["catalog"], "active": "1"})
        self.assertEqual(self.get("/api/v1/ping", t).json()["scopes"], ["catalog"])
        new = self.client.post(f"/cau-hinh-api/khoa/{kid}/doi").text.split('data-copy="')[1].split('"')[0]
        self.assertEqual(self.get("/api/v1/ping", t).status_code, 401)
        self.assertEqual(self.get("/api/v1/ping", new).status_code, 200)
        self.client.post(f"/cau-hinh-api/khoa/{kid}/xoa")
        self.assertEqual(api.list_keys(self.conn), [])
        self.assertEqual(self.client.post("/cau-hinh-api/khoa", data={"name": ""}).status_code, 422)

    def test_page_documents_endpoints_and_scopes(self):
        page = self.client.get("/cau-hinh-api").text
        for path, *_ in api.ENDPOINTS:
            self.assertIn(path, page)
        for name, label, *_ in api.SCOPES:
            self.assertIn(label, page)
        self.assertIn("Tailscale", page)


class BatchPage(Base):
    def test_page_lists_selected_products_without_internal_or_hidden(self):
        r = self.client.get("/gui-loat", params={"ids": f"{self.b},{self.a},{self.c},999"})
        self.assertEqual(r.status_code, 200)
        self.assertLess(r.text.index(self.code_b), r.text.index(self.code_a))                # order kept
        self.assertNotIn(self.code_c, r.text)
        self.assertIn("2 mẫu đã chọn không còn hiện", r.text)
        self.assertIn(f'src="/img/{self.code_a}_1"', r.text)                                 # full photo, so dragging sends it sharp
        self.assertNotIn(f"{self.code_a}_2", r.text)                                         # internal never on this page
        self.assertNotIn("1.100.000", r.text)                                                # no wholesale for staff

    def test_zip_and_empty_states(self):
        z = self.client.get("/gui-loat/zip", params={"ids": f"{self.a},{self.b}"})
        self.assertEqual(sorted(zipfile.ZipFile(io.BytesIO(z.content)).namelist()), sorted([f"{self.code_a}_1.jpg", "mo-ta.txt"]))
        text = zipfile.ZipFile(io.BytesIO(z.content)).read("mo-ta.txt").decode("utf-8")
        self.assertIn(self.code_a, text)
        self.assertIn(self.code_b, text)
        self.assertEqual(self.client.get("/gui-loat/zip", params={"ids": ""}).status_code, 404)
        self.assertIn("Không có mẫu nào để gửi", self.client.get("/gui-loat").text)

    def test_parse_ids(self):
        self.assertEqual(batch.parse_ids("3,1,3,x,2, 7"), [3, 1, 2, 7])
        self.assertEqual(len(batch.parse_ids(",".join(str(i) for i in range(500)))), batch.MAX_ITEMS)

    def test_tick_boxes_on_list_and_detail(self):
        self.assertIn(f'data-pick="{self.a}"', self.client.get("/").text)
        self.assertIn(f'data-pick="{self.a}"', self.client.get(f"/p/{self.a}").text)
        self.assertIn('id="pickbar"', self.client.get("/").text)


if __name__ == "__main__":
    unittest.main()
