"""Search box: words, codes without dashes, ranking, '10 bầu' / '3 vòi' / 'dưới 500k', 'Có phải ...'."""
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from app import db, images, search, settings


class Search(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.conn = db.connect(root / "kho.db")
        self.addCleanup(self.conn.close)
        db.migrate(self.conn)
        settings.put(self.conn, "price_formula", "gia_kieu * so_canh")  # flower price = 100k per spike, easy to check
        self.conn.execute("UPDATE category SET price = 100000 WHERE kind = 'style' AND code IN ('LL', 'TC')")
        c = self.conn
        self.a, self.ca = db.create_arrangement(c, [("V3", 1, 3)], "LL")
        self.b, self.cb = db.create_arrangement(c, [("V3", 1, 10)], "TC")
        self.d, self.cd = db.create_arrangement(c, [("A33", 1, 15)], "TC", note="hoa v3 đẹp")
        jpg = root / "x.jpg"
        Image.new("RGB", (900, 1200), (120, 40, 160)).save(jpg)
        images.add_photo(c, self.a, jpg, root / "photos")
        db.set_tags(c, self.b, [], new_name="Tết")

    def codes(self, q, **kw):
        return [i["code"] for i in search.search(self.conn, q=q, **kw)[0]]

    def test_every_word_must_match(self):
        self.assertEqual(self.codes("V3 leo lũa"), [self.ca])
        self.assertEqual(set(self.codes("v3 tiểu cảnh")), {self.cb, self.cd})      # D: V3 only in its note
        self.assertEqual(self.codes("V3 leo lũa tiểu cảnh"), [])

    def test_code_ignores_dashes_spaces_and_case(self):
        compact = self.cb.replace("-", "").lower()
        self.assertEqual(self.codes(compact), [self.cb])
        self.assertEqual(self.codes(" ".join(self.cb.split("-"))), [self.cb])
        self.assertEqual(self.codes("%"), [])                                     # LIKE wildcards still escaped

    def test_tag_name(self):
        self.assertEqual(self.codes("tet"), [self.cb])

    def test_ranking(self):
        self.assertEqual(self.codes(self.cd)[0], self.cd)                         # exact code first
        # 'v3': flower code V3 (rank 2) before the note-only match D; A has a photo, so before B
        self.assertEqual(self.codes("v3"), [self.ca, self.cb, self.cd])
        self.assertEqual(self.codes("v3", sort="gia-giam"), [self.cd, self.cb, self.ca])   # an explicit sort still wins
        qty = str(30)                                                             # B: 10 spikes x 3
        self.assertEqual(self.codes(qty)[0], self.cb)

    def test_parse_query(self):
        p = search.parse_query("V3 10 bầu dưới 500k")
        self.assertEqual((p["words"], p["plants_min"], p["plants_max"], p["ref_max"], p["ref_min"]), (["v3"], 10, 10, 500000, None))
        self.assertEqual(search.parse_query("10c")["spikes_min"], 10)                       # 'cây' = cây/vòi = spikes
        self.assertEqual(search.parse_query("10 cây")["spikes_max"], 10)
        p = search.parse_query("5-10 bầu")
        self.assertEqual((p["plants_min"], p["plants_max"], p["words"]), (5, 10, []))
        self.assertEqual(search.parse_query("6 vòi")["spikes_max"], 6)
        self.assertEqual(search.understood(search.parse_query("5-10 bầu")), ["5–10 bầu"])
        p = search.parse_query("300-500k")
        self.assertEqual((p["ref_min"], p["ref_max"]), (300000, 500000))
        p = search.parse_query("1tr")
        self.assertEqual((p["ref_min"], p["ref_max"]), (900000, 1100000))
        self.assertEqual(search.parse_query("trên 1,5tr")["ref_min"], 1500000)
        self.assertEqual(search.parse_query("V3-2v TC")["words"], ["v3-2v", "tc"])     # '2v' stays part of the code
        self.assertEqual(search.understood(search.parse_query("10 bầu 3 vòi dưới 500k")), ["10 bầu", "3 cành/cây/vòi", "giá dưới 500.000 đ"])

    def test_plants_spikes_and_price_in_query(self):
        self.assertEqual(self.codes("10 bầu"), [self.cb])
        self.assertEqual(self.codes("3 cây"), [self.ca])                                      # A: 3 bầu x 1 vòi
        self.assertEqual(self.codes("15 vòi"), [self.cd])
        self.assertEqual(self.codes("dưới 500k"), [self.ca])
        self.assertEqual(set(self.codes("trên 800k")), {self.cb, self.cd})
        self.assertEqual(self.codes("tc 1tr"), [self.cb])                         # 900k is within 10% of 1tr
        self.assertEqual(search.search(self.conn, q="tc 1tr")[1], 1)              # total counts after the price filter

    def test_typed_colour_and_adjustment_words(self):
        self.conn.execute("UPDATE category SET name = 'Đỏ cam' WHERE kind = 'flower' AND code = 'A33'")
        self.assertEqual(self.codes("", color="do"), [self.cd])                              # part of the colour, no accents
        db.set_extras(self.conn, self.b, ["NHUOM"])
        self.assertEqual(self.codes("nhuộm"), [self.cb])                                     # adjustment name in the search box

    def test_suggestion(self):
        self.assertEqual(search.suggest(self.conn, "V33"), "V3")
        self.assertEqual(search.suggest(self.conn, "leo lau"), "leo lũa")
        self.assertIsNone(search.suggest(self.conn, "v3"))                        # found: nothing to suggest
        self.assertIsNone(search.suggest(self.conn, "qqqqqqqq"))
        db.set_tags(self.conn, self.b, [])                                        # no product has Tết any more
        self.assertNotEqual(search.suggest(self.conn, "tet"), "Tết")              # not the same word back


class Filters(Search):
    """The filter box: several values per box, ranges, reference price, counts per choice."""

    def test_several_values_in_one_box_mean_any(self):
        self.assertEqual(set(self.codes("", flower=["V3", "A33"])), {self.ca, self.cb, self.cd})
        self.assertEqual(set(self.codes("", style=["LL", "TC"], flower="A33")), {self.cd})     # boxes: all must match
        self.assertEqual(set(self.codes("", flower="v3,a33")), {self.ca, self.cb, self.cd})     # API: commas, any case

    def test_ranges_dates_extras_and_no_price(self):
        self.assertEqual(set(self.codes("", plants_min=5)), {self.cb, self.cd})
        self.assertEqual(self.codes("", plants_min=5, plants_max=12), [self.cb])
        self.assertEqual(self.codes("", spikes_max=3), [self.ca])
        self.assertEqual(self.codes("5-12 bầu"), [self.cb])
        self.assertEqual(self.codes("", created_from="2999-01-01"), [])
        db.set_extras(self.conn, self.d, ["UON"])
        self.assertEqual(self.codes("", extra="UON"), [self.cd])
        self.assertEqual(self.codes("", ref_min=1_900_000), [self.cd])                      # 1.5tr + 30k x 15 spikes
        self.conn.execute("UPDATE category SET price = NULL WHERE kind = 'style' AND code = 'LL'")   # A: no style price
        self.assertEqual(self.codes("", no_price=True), [self.ca])
        self.assertEqual(self.codes("", ref_max=1_000_000), [self.cb])                       # the form, not the pot price
        self.assertEqual(self.codes("dưới 2tr", ref_max=1_000_000), [self.cb])               # the form wins over typed

    def test_sorts(self):
        self.assertEqual(self.codes("", sort="gia-tang"), [self.ca, self.cb, self.cd])
        self.assertEqual(self.codes("", sort="cay-giam"), [self.cd, self.cb, self.ca])
        self.assertEqual(self.codes("", sort="voi-tang"), [self.ca, self.cb, self.cd])
        self.assertEqual(self.codes("v3", sort="moi"), [self.cd, self.cb, self.ca])          # newest, not best match
        items, total = search.search(self.conn, sort="gia-giam", page=2)
        self.assertEqual((items, total), ([], 3))

    def test_facets_count_with_the_other_filters(self):
        db.set_tags(self.conn, self.d, [], new_name="Tết")                                      # B and D (both TC) have Tết
        f = search.facets(self.conn, style="TC")
        self.assertEqual({v: n for v, _, n, _ in f["tag"]}, {"tet": 2})                       # only TC products counted
        self.assertEqual({v: (n, on) for v, _, n, on in f["style"]}, {"LL": (1, False), "TC": (2, True)})   # own box ignored
        self.assertNotIn("TT", [v for v, *_ in f["style"]])                                   # 0 products: left out
        self.assertEqual(search.facets(self.conn, q="leo lũa")["tag"], [])                    # A has no tag
        self.assertEqual(search.facets(self.conn, tag="tet")["tag"][0][2:], (2, True))

    def test_home_page(self):
        from fastapi.testclient import TestClient
        from app.main import create_app
        root = Path(self.conn.execute("PRAGMA database_list").fetchone()[2]).parent
        client = TestClient(create_app(root / "kho.db", root / "photos"))
        r = client.get("/", params=[("flower", "V3"), ("flower", "A33"), ("style", "TC"), ("cay_so", "10")])
        self.assertEqual(r.status_code, 200)
        self.assertIn("<strong>1</strong> mẫu", r.text)                                    # B: 10 bầu, 10 vòi
        self.assertIn('data-clear="flower" data-value="A33"', r.text)                       # one chip per value
        self.assertIn("10 cành/cây/vòi", r.text)
        self.assertIn('value="TC" checked>Tiểu cảnh <small>1</small>', r.text)              # button with its count
        self.assertNotIn('name="bau"', r.text)                                                # no bầu box any more
        self.assertIn('type="hidden" name="flower" value="A33"', r.text)                      # old link: kept by live search
        self.assertNotIn('value="TT"', r.text)                                                # style giving 0: no button
        self.assertIn('<option value="" selected>Mới nhất</option>', r.text)                # no keyword: '' = newest
        self.assertIn("Phù hợp nhất", client.get("/", params={"q": "v3"}).text)
        self.assertEqual(client.get("/", params={"plants": "10"}).text.count('class="card"'), 1)   # old ?plants= links

    def test_home_typed_numbers(self):
        from fastapi.testclient import TestClient
        from app.main import _k, create_app
        self.assertEqual([_k(x) for x in ("500", "500k", "1.500", "1tr", "1,5tr", "", "abc")],
                         [500000, 500000, 1500000, 1000000, 1500000, None, None])
        root = Path(self.conn.execute("PRAGMA database_list").fetchone()[2]).parent
        client = TestClient(create_app(root / "kho.db", root / "photos"))
        cards = lambda **p: [c for c in (self.ca, self.cb, self.cd) if c in client.get("/", params=p).text]
        self.assertEqual(cards(gia_so="950"), [self.cb])                       # 900k is within 10% of 950k
        self.assertIn("Giá khoảng 950.000 đ", client.get("/", params={"gia_so": "950"}).text)
        self.assertEqual(cards(pmin="500", pmax="1tr"), [self.cb])
        self.assertEqual(cards(gia_so="950", gia="5000000-"), [self.cb])       # typed wins over the button
        self.assertEqual(cards(cay="11-20"), [self.cd])                        # D: 15 vòi


if __name__ == "__main__":
    unittest.main()
