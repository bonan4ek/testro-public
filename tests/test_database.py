import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import database


class MigrationTests(unittest.TestCase):
    def setUp(self):
        # Даже при заданном TESTRO_DB_PATH тесты работают с отдельным файлом.
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(database, "DATABASE", Path(folder) / "test.sqlite3"))

    def create_old_store(self):
        with database.connect() as db:
            db.executescript((database.ROOT / "server/schema.sql").read_text(encoding="utf-8"))
            db.execute("CREATE TABLE pending_registrations (email TEXT PRIMARY KEY, attempts_left INTEGER)")
            db.execute("INSERT INTO pending_registrations VALUES ('old@example.com', 3)")
            db.execute("INSERT INTO users (name, email, password_hash) VALUES ('Иван', 'user@example.com', 'test')")
            db.execute("INSERT INTO products VALUES (1, 'Гриф', 'barbells', 18000, '1.jpg', 'Описание', '{}')")
            db.execute("""INSERT INTO orders (user_id, request_id, first_name, last_name, phone, email,
                          city, address, delivery, payment, comment, subtotal, delivery_price, total)
                          VALUES (1, 'old', 'Иван', 'Иванов', '+79000000000', 'old@example.com',
                                  'Тула', 'Дом 1', 'courier', 'card', '', 10000, 990, 10990)""")
            db.execute("INSERT INTO order_items VALUES (1, 1, 'Гриф старый', 1, 10000)")
            return db.execute("SELECT * FROM orders").fetchone()

    def test_existing_database_and_second_start(self):
        original = self.create_old_store()
        database.initialize()
        database.initialize()
        with database.connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(database.MIGRATIONS))
            self.assertEqual(db.execute("SELECT * FROM orders").fetchall(), [original])
            self.assertEqual(db.execute("SELECT price FROM products WHERE id = 1").fetchone()[0], 18000)
            self.assertEqual(db.execute("SELECT unit_price FROM order_items").fetchone()[0], 10000)
            self.assertEqual(tuple(db.execute("SELECT * FROM pending_registrations").fetchone()),
                             ("old@example.com", 3))
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertIn("orders_by_owner", [row["name"] for row in db.execute("PRAGMA index_list(orders)")])
            self.assertEqual(db.execute("SELECT COUNT(*) FROM checkout_receipts").fetchone()[0], 0)

    def test_upgrade_from_first_version(self):
        with patch.object(database, "MIGRATIONS", database.MIGRATIONS[:1]):
            database.initialize()
        database.initialize()
        with database.connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(database.MIGRATIONS))
            indexes = db.execute("PRAGMA index_list(checkout_receipts)").fetchall()
            self.assertTrue(any(row["unique"] and row["partial"] for row in indexes))

    def test_upgrade_with_pending_checkout(self):
        original = self.create_old_store()
        with patch.object(database, "MIGRATIONS", database.MIGRATIONS[:2]):
            database.initialize()
        with database.connect() as db:
            db.execute("INSERT INTO checkout_receipts VALUES (1, 1, '[[1,1]]', NULL)")
            pending = db.execute("SELECT * FROM checkout_receipts").fetchone()
        database.initialize()
        database.initialize()
        with database.connect() as db:
            self.assertEqual(db.execute("SELECT * FROM password_attempts").fetchall(), [])
            self.assertEqual(db.execute("SELECT * FROM orders").fetchall(), [original])
            self.assertEqual(db.execute("SELECT * FROM checkout_receipts").fetchall(), [pending])
            self.assertEqual(db.execute("SELECT attempts_left FROM pending_registrations").fetchone()[0], 3)
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_failed_migration_rolls_back(self):
        database.initialize()
        # Проверяем откат и DDL, и данных, и промежуточного номера версии.
        extra = (("CREATE TABLE example (id INTEGER)", "UPDATE products SET price = 0"),
                 ("INSERT INTO no_such_table VALUES (1)",))
        with patch.object(database, "MIGRATIONS", database.MIGRATIONS + extra):
            with self.assertRaises(sqlite3.OperationalError):
                database.initialize()
        with database.connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], len(database.MIGRATIONS))
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='example'").fetchone())
            self.assertGreater(db.execute("SELECT price FROM products WHERE id = 1").fetchone()[0], 0)

    def test_newer_version_is_not_downgraded(self):
        with database.connect() as db:
            db.execute("PRAGMA user_version = 9999")
        with self.assertRaises(RuntimeError):
            database.initialize()
        with database.connect() as db:
            self.assertEqual(db.execute("PRAGMA user_version").fetchone()[0], 9999)
            self.assertIsNone(db.execute("SELECT name FROM sqlite_master WHERE name='products'").fetchone())
