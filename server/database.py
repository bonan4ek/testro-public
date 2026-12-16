import json
import sqlite3
from contextlib import contextmanager
from .settings import DATABASE, ROOT

# Каждая группа команд — следующая версия. Новые группы добавляем в конец.
MIGRATIONS = (
    ("CREATE INDEX IF NOT EXISTS orders_by_owner ON orders(user_id, id DESC)",),
    (
        """CREATE TABLE checkout_receipts (
               order_id INTEGER PRIMARY KEY REFERENCES orders(id),
               user_id INTEGER NOT NULL REFERENCES users(id),
               cart_key TEXT NOT NULL,
               cleared_at TEXT
           )""",
        """CREATE UNIQUE INDEX one_pending_cart ON checkout_receipts(user_id, cart_key)
           WHERE cleared_at IS NULL""",
    ),
    (
        """CREATE TABLE password_attempts (
               user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
               attempts INTEGER NOT NULL,
               reset_at INTEGER NOT NULL
           )""",
    ),
)


@contextmanager
def connect():
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def migrate(db):
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if not 0 <= version <= len(MIGRATIONS):
        raise RuntimeError(f"Неподдерживаемая версия базы TESTRO: {version}.")

    for number, commands in enumerate(MIGRATIONS, start=1):
        if number <= version:
            continue
        for command in commands:
            db.execute(command)
        # PRAGMA не принимает параметры. Номер берём только из списка миграций.
        db.execute(f"PRAGMA user_version = {number}")


def initialize():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    schema = (ROOT / "server" / "schema.sql").read_text(encoding="utf-8")
    seed = json.loads((ROOT / "server" / "products.json").read_text(encoding="utf-8"))
    with connect() as db:
        # executescript завершает ранее открытую транзакцию, поэтому BEGIN ставим
        # в самом скрипте. Схема, миграции и товары сохранятся вместе при выходе.
        db.executescript("BEGIN IMMEDIATE;\n" + schema)
        migrate(db)
        # При повторном запуске цены и другие данные уже добавленных товаров сохраняются.
        db.executemany(
            """INSERT INTO products (id, name, category, price, image, description, specs)
               VALUES (:id, :name, :category, :price, :image, :description, :specs)
               ON CONFLICT(id) DO NOTHING""",
            [{**item, "specs": json.dumps(item["specs"], ensure_ascii=False)} for item in seed],
        )
