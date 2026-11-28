import json
import sqlite3
from contextlib import contextmanager
from .settings import DATABASE, ROOT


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


def initialize():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    schema = (ROOT / "server" / "schema.sql").read_text(encoding="utf-8")
    seed = json.loads((ROOT / "server" / "products.json").read_text(encoding="utf-8"))
    with connect() as db:
        db.executescript(schema)
        # При повторном запуске цены и другие данные уже добавленных товаров сохраняются.
        db.executemany(
            """INSERT INTO products (id, name, category, price, image, description, specs)
               VALUES (:id, :name, :category, :price, :image, :description, :specs)
               ON CONFLICT(id) DO NOTHING""",
            [{**item, "specs": json.dumps(item["specs"], ensure_ascii=False)} for item in seed],
        )
