import tempfile
import threading
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from app import auth, db, search, settings
from app.main import create_app
from tests import login_as


class ReviewFixes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "kho.db"
        self.client = TestClient(create_app(self.path, Path(tmp.name) / "photos"))
        login_as(self.client)
        self.conn = db.connect(self.path)
        self.addCleanup(self.conn.close)
        self.style = self.conn.execute("SELECT code FROM category WHERE kind = 'style'").fetchone()[0]
        self.conn.execute("UPDATE category SET price = 100000 WHERE kind = 'style' AND code = ?", (self.style,))

    def test_table_and_csv_apply_a_typed_price(self):
        _, cheap = db.create_arrangement(self.conn, [("V3", 1, 3)], self.style)
        _, dear = db.create_arrangement(self.conn, [("V3", 1, 20)], self.style)
        rows, total, plants = search.table(self.conn, q="dưới 500k")
        self.assertEqual(([r["code"] for r in rows], total, plants), ([cheap], 1, 3))
        self.assertNotIn(dear, self.client.get("/xuat-csv", params={"q": "dưới 500k"}).text)

    def test_parallel_wrong_passwords_lock_the_account(self):
        answers = []

        def guess():
            conn = db.connect(self.path)
            try:
                answers.append(auth.login(conn, "admin", "wrong")[1])
            finally:
                conn.close()

        threads = [threading.Thread(target=guess) for _ in range(20)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual(sum("đang bị khóa" not in a for a in answers), auth.MAX_FAILS)   # only 5 were really checked
        self.assertGreater(self.conn.execute("SELECT locked_until FROM app_user WHERE username = 'admin'").fetchone()[0], 0)

    def test_csv_cells_are_not_formulas(self):
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 3)], self.style, note="=1+1")
        self.assertIn("'=1+1", self.client.get("/xuat-csv").text)


if __name__ == "__main__":
    unittest.main()
