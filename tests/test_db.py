import sqlite3
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from app import db


def fresh():
    conn = db.connect(":memory:")
    db.migrate(conn)
    return conn


def add_pot_model(conn, code="BOM85"):
    conn.execute("INSERT INTO pot_model (code, name, family, length_cm, width_cm, height_cm)"
                 " VALUES (?, 'Bom 85', 'composite', 50, 50, 85)", (code,))


class Migrate(unittest.TestCase):
    def test_idempotent_and_seeded(self):
        conn = fresh()
        self.assertEqual(db.migrate(conn), 10)          # second run changes nothing
        self.assertEqual(conn.execute("SELECT qty_multiplier FROM collection WHERE code='lan'").fetchone()[0], 3)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM category WHERE kind='style'").fetchone()[0], 3)

    def test_foreign_keys_on(self):
        conn = fresh()
        with self.assertRaises(sqlite3.IntegrityError):
            conn.execute("INSERT INTO photo (photo_code, product_id, photo_no, original_path) VALUES ('x_1', 999, 1, 'p')")


class Arrangement(unittest.TestCase):
    def setUp(self):
        self.conn = fresh()

    def code(self, flowers, style="TC", **kw):
        return db.create_arrangement(self.conn, flowers, style, **kw)[1]

    def test_code_shapes(self):
        self.assertEqual(self.code([("v3", 1, 15)]), "V3-45-TC-01")                    # 15 spikes * 3
        self.assertEqual(self.code([("V3", 2, 3)]), "V3-2v-18-TC-01")                  # 3 plants * 2 spikes * 3
        self.assertEqual(self.code([("V3", 1, 5), ("V3", 2, 3)]), "V3-33-TC-01")       # same flower, mixed spikes: no -2v
        self.assertEqual(self.code([("V3", 1, 5), ("A33", 1, 10)], "TT"), "MIX-45-TT-01")

    def test_sequence_per_group_and_never_reused(self):
        self.assertEqual(self.code([("V3", 1, 15)]), "V3-45-TC-01")
        pid, c2 = db.create_arrangement(self.conn, [("V3", 1, 15)], "TC")
        self.assertEqual(c2, "V3-45-TC-02")
        self.assertEqual(self.code([("V3", 1, 15)], "TT"), "V3-45-TT-01")              # other group restarts
        self.conn.execute("DELETE FROM product WHERE id = ?", (pid,))                  # delete the last one...
        self.assertEqual(self.code([("V3", 1, 15)]), "V3-45-TC-03")                    # ...its code is not reused

    def test_totals_and_flower_lines(self):
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 5), ("A33", 2, 10)], "TT", pot_type="BT", retail_price=900000)
        self.assertEqual(tuple(self.conn.execute("SELECT plants, spikes FROM product_totals WHERE product_id=?", (pid,)).fetchone()), (15, 25))
        self.assertEqual([r[0] for r in self.conn.execute("SELECT flower_code FROM product_flower WHERE product_id=? ORDER BY position", (pid,))], ["V3", "A33"])

    def test_rejects_bad_input(self):
        for flowers in ([], [("V-3", 1, 1)], [("V_3", 1, 1)], [("V3", 3, 1)], [("V3", 1, 0)]):
            with self.assertRaises(ValueError, msg=flowers):
                db.create_arrangement(self.conn, flowers, "TC")
        with self.assertRaises(ValueError):
            db.create_arrangement(self.conn, [("V3", 1, 1)], "ZZ")
        with self.assertRaises(ValueError):
            db.create_arrangement(self.conn, [("V3", 1, 1)], "TC", pot_type="ZZ")

    def test_failed_insert_rolls_back_counter(self):
        with self.assertRaises(sqlite3.IntegrityError):                                 # duplicate flower line
            db.create_arrangement(self.conn, [("V3", 1, 1), ("V3", 1, 2)], "TC")
        self.assertEqual(self.conn.execute("SELECT COUNT(*) FROM group_counter").fetchone()[0], 0)
        self.assertEqual(self.code([("V3", 1, 1)]), "V3-3-TC-01")
        self.assertFalse(self.conn.in_transaction)


class PotCatalog(unittest.TestCase):
    def setUp(self):
        self.conn = fresh()
        add_pot_model(self.conn)
        self.conn.execute("INSERT INTO category (kind, code, name, parent_code) VALUES ('pattern', 'KTR', 'Khảm trứng', 'BK')")

    def test_item_code_and_uniqueness(self):
        pid, code = db.create_pot_item(self.conn, "BOM85", "BK", "KTR")
        self.assertEqual(code, "BOM85-BK-KTR")
        self.assertEqual(db.create_pot_item(self.conn, "BOM85", "SA")[1], "BOM85-SA")  # no pattern: no trailing '-'
        with self.assertRaises(sqlite3.IntegrityError):
            db.create_pot_item(self.conn, "BOM85", "BK", "KTR")
        self.assertFalse(self.conn.in_transaction)

    def test_pattern_must_belong_to_finish(self):
        with self.assertRaises(ValueError):
            db.create_pot_item(self.conn, "BOM85", "SA", "KTR")

    def test_price_matrix_statuses(self):
        mid = self.conn.execute("SELECT id FROM pot_model").fetchone()[0]
        ins = "INSERT INTO pot_price (pot_model_id, finish_code, price_list, status, price) VALUES (?,?,?,?,?)"
        self.conn.execute(ins, (mid, "BK", "supplier", "price", 1600000))
        self.conn.execute(ins, (mid, "SO", "supplier", "contact", None))
        with self.assertRaises(sqlite3.IntegrityError):                                 # 'contact' must not carry a price
            self.conn.execute(ins, (mid, "SA", "supplier", "contact", 1))

    def test_arrangement_can_reference_pot(self):
        pot_id, _ = db.create_pot_item(self.conn, "BOM85", "BK", "KTR")
        pid, _ = db.create_arrangement(self.conn, [("V3", 1, 5)], "TC", pot_product_id=pot_id)
        self.assertEqual(self.conn.execute("SELECT pot_product_id FROM product WHERE id=?", (pid,)).fetchone()[0], pot_id)


class Threads(unittest.TestCase):
    def test_a_connection_can_be_opened_used_and_closed_in_different_threads(self):
        """FastAPI does exactly this with a yield dependency; it used to raise ProgrammingError at random."""
        import threading
        box, errors = {}, []

        def step(fn):
            def run():
                try:
                    fn()
                except Exception as e:
                    errors.append(repr(e))
            t = threading.Thread(target=run)
            t.start()
            t.join()

        step(lambda: box.update(conn=db.connect(":memory:")))
        step(lambda: db.migrate(box["conn"]))
        step(lambda: box.update(n=box["conn"].execute("SELECT COUNT(*) FROM category").fetchone()[0]))
        step(lambda: box["conn"].close())
        self.assertEqual(errors, [])
        self.assertGreater(box["n"], 0)


class Backup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.conn = db.connect(Path(self.tmp.name) / "kho.db")
        db.migrate(self.conn)
        self.addCleanup(self.conn.close)
        db.create_arrangement(self.conn, [("V3", 1, 3)], "TC")
        self.dest = Path(self.tmp.name) / "backups"

    def test_copy_is_complete_and_readable(self):
        path = db.backup(self.conn, self.dest, today=date(2026, 11, 11))
        self.assertEqual(path.name, "kho-2026-11-11.db")
        self.assertEqual([p.name for p in self.dest.iterdir()], ["kho-2026-11-11.db"])       # one file: no .part, -wal or -shm
        copy = sqlite3.connect(path)
        self.addCleanup(copy.close)
        self.assertEqual(copy.execute("SELECT code FROM product").fetchone()[0], "V3-9-TC-01")
        self.assertEqual(copy.execute("PRAGMA user_version").fetchone()[0], 10)

    def test_same_day_replaces_and_old_copies_are_pruned(self):
        day = date(2026, 11, 1)
        for i in range(20):
            db.backup(self.conn, self.dest, keep=14, today=day + timedelta(days=i))
        db.backup(self.conn, self.dest, keep=14, today=day + timedelta(days=19))              # again, same day
        names = sorted(p.name for p in self.dest.iterdir())
        self.assertEqual(len(names), 14)
        self.assertEqual((names[0], names[-1]), ("kho-2026-11-07.db", "kho-2026-11-20.db"))   # newest 14 kept


if __name__ == "__main__":
    unittest.main()
