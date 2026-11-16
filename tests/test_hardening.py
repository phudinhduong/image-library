"""Edge cases found by probing the running app: each one used to fail or misbehave."""
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import api, db, entry
from app.main import create_app


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.client = TestClient(create_app(root / "kho.db", root / "photos"))
        self.conn = db.connect(root / "kho.db")
        self.addCleanup(self.conn.close)
        self.pid, self.code = db.create_arrangement(self.conn, [("V3", 1, 3)], "LL", pot_type="GS", retail_price=1500000)

    def products(self):
        return self.conn.execute("SELECT COUNT(*) FROM product").fetchone()[0]

    form = {"style": "TC", "flower_code": ["V3"], "flower_spikes": ["1"], "flower_plants": ["3"]}


class AccentInsensitiveSearch(Base):
    def test_fold(self):
        self.assertEqual(db.fold("Leo LŨA Đẹp"), "leo lua dep")
        self.assertEqual(db.fold(None), "")
        self.assertEqual(db.fold("V3-45"), "v3-45")

    def test_search_without_accents_or_in_capitals(self):
        count = lambda q: self.client.get("/", params={"q": q}).text.count('class="cardwrap"')
        for q in ("leo lua", "leo lũa", "LEO LŨA", "Leo Lua", "lũa"):
            self.assertGreaterEqual(count(q), 1, q)
        self.assertEqual(count("khong co"), 0)
        self.assertEqual(count("v3"), 1)                                       # codes and flower codes still match
        self.assertEqual(count("%"), 0)                                        # wildcards are still plain characters

    def test_api_search_uses_the_same_rule(self):
        token = api.create_key(self.conn, "k", ["products"])[1]
        r = self.client.get("/api/v1/products", params={"q": "leo lua"}, headers={"Authorization": f"Bearer {token}"})
        self.assertEqual(r.json()["total"], 1)


class NoMoreServerErrors(Base):
    def test_numbers_too_big_for_the_database(self):
        for url in ("/p/99999999999999999999", "/p/99999999999999999999/sua", "/?page=99999999999999999999",
                    "/them?from=99999999999999999999"):
            self.assertEqual(self.client.get(url).status_code, 404, url)
        self.assertEqual(self.client.get("/gui-loat", params={"ids": "999999999999999999999"}).status_code, 200)
        r = self.client.post("/p/99999999999999999999/sua", data={"pot_type": ""})
        self.assertIn(r.status_code, (404, 422))

    def test_prices_and_plant_counts_have_limits(self):
        for field, value, message in (("retail_price", "99999999999999999999", "quá lớn"),
                                      ("wholesale_price", "1000000000001", "quá lớn")):
            r = self.client.post("/them", data={**self.form, field: value})
            self.assertEqual(r.status_code, 422, field)
            self.assertIn(message, r.text)
        r = self.client.post("/them", data={**self.form, "flower_plants": ["99999999999999999999"]})
        self.assertEqual(r.status_code, 422)
        self.assertIn("số cây phải là số từ 1 đến 100.000", r.text)
        self.assertEqual(self.client.post("/them", data={**self.form, "retail_price": "1000000000000"},
                                          follow_redirects=False).status_code, 303)           # the limit itself is allowed
        self.assertEqual(entry.parse_int("999999999999999999", "Giá"), (None, "Giá quá lớn"))

    def test_flower_code_length_is_limited(self):
        r = self.client.post("/them", data={**self.form, "flower_code": ["V" * 13]})
        self.assertEqual(r.status_code, 422)
        self.assertIn("tối đa 12 ký tự", r.text)
        self.assertEqual(self.client.post("/them", data={**self.form, "flower_code": ["V" * 12]}, follow_redirects=False).status_code, 303)
        for bad in ([("V" * 13, 1, 1)], [("V3", 1, 100_001)]):
            with self.assertRaises(ValueError):
                db.create_arrangement(self.conn, bad, "TC")

    def test_batch_message_when_everything_selected_is_hidden(self):
        db.set_hidden(self.conn, self.pid)
        text = self.client.get("/gui-loat", params={"ids": str(self.pid)}).text
        self.assertIn("1 mẫu đã chọn không còn hiện", text)
        self.assertIn("Không có mẫu nào để gửi", text)


class SameOrigin(Base):
    """A page on another website must not be able to post into the library."""

    def post(self, headers):
        return self.client.post("/danh-muc", data={"kind": "style", "code": ["TT"], "name": ["HACKED"], "active": ["TT"]},
                                headers=headers, follow_redirects=False)

    def tt_name(self):
        return self.conn.execute("SELECT name FROM category WHERE kind = 'style' AND code = 'TT'").fetchone()[0]

    def test_foreign_origin_or_referer_is_refused(self):
        for headers in ({"Origin": "http://evil.example"}, {"Referer": "http://evil.example/page"},
                        {"Origin": "null"}, {"Origin": "http://testserver:9999"}):
            r = self.post(headers)
            self.assertEqual(r.status_code, 403, headers)
        self.assertNotEqual(self.tt_name(), "HACKED")
        self.assertEqual(self.products(), 1)
        r = self.client.post("/them", data=self.form, headers={"Origin": "http://evil.example"})
        self.assertEqual((r.status_code, self.products()), (403, 1))

    def test_same_origin_and_plain_requests_work(self):
        self.assertEqual(self.post({"Origin": "http://testserver"}).status_code, 303)       # the page itself
        self.assertEqual(self.tt_name(), "HACKED")
        self.assertEqual(self.post({"Referer": "http://testserver/danh-muc"}).status_code, 303)
        self.assertEqual(self.post({}).status_code, 303)                                    # scripts and tests send neither
        self.assertEqual(self.client.get("/", headers={"Origin": "http://evil.example"}).status_code, 200)   # reading is fine

    def test_the_api_is_read_only_and_not_affected(self):
        token = api.create_key(self.conn, "k", ["products"])[1]
        r = self.client.get("/api/v1/ping", headers={"Authorization": f"Bearer {token}", "Origin": "http://anywhere.example"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.post("/api/v1/ping", headers={"Authorization": f"Bearer {token}"}).status_code, 405)


class Details(Base):
    def test_times_in_the_api_are_marked_utc(self):
        token = api.create_key(self.conn, "k", ["products"])[1]
        item = self.client.get(f"/api/v1/products/{self.code}", headers={"Authorization": f"Bearer {token}"}).json()
        self.assertRegex(item["created_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertIsNone(item["updated_at"])

    def test_healthz_answers_only_when_app_and_database_work(self):
        r = self.client.get("/healthz")
        self.assertEqual((r.status_code, r.json()), (200, {"ok": True}))
        self.conn.execute("PRAGMA foreign_keys = OFF")
        self.conn.execute("ALTER TABLE collection RENAME TO collection_gone")             # a broken database
        broken = TestClient(self.client.app, raise_server_exceptions=False).get("/healthz")
        self.assertEqual(broken.status_code, 500)

    def test_double_submit_guard_is_in_the_script(self):
        js = (Path(__file__).parent.parent / "app" / "static" / "app.js").read_text(encoding="utf-8")
        self.assertIn("addEventListener('submit'", js)
        self.assertIn("pageshow", js)                                                       # Back button re-enables the buttons


if __name__ == "__main__":
    unittest.main()


class ErrorsAndAccess(Base):
    def test_missing_product_shows_a_page_for_people_but_json_for_scripts(self):
        r = self.client.get("/p/99999", headers={"accept": "text/html"})
        self.assertEqual(r.status_code, 404)
        self.assertIn("Về Tra cứu", r.text)
        self.assertIn("detail", self.client.get("/p/99999").json())

    def test_photos_are_revalidated_not_cached_for_an_hour(self):
        self.assertNotIn("max-age", self.client.get("/img/none").headers.get("cache-control", ""))

    def test_tailscale_devices_reach_only_the_api(self):
        ts = TestClient(create_app(Path(self.tmp.name) / "kho.db", Path(self.tmp.name) / "photos"), client=("100.100.1.1", 5))
        self.assertEqual(ts.get("/").status_code, 403)
        self.assertEqual(ts.get("/cau-hinh-api").status_code, 403)
        self.assertEqual(ts.get("/healthz").status_code, 200)
