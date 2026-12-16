import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier, Event
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from server import app, database


class StoreCase(unittest.TestCase):
    def setUp(self):
        # Подменяем путь до запуска FastAPI, включая создание схемы и каталога.
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.object(database, "DATABASE", Path(folder) / "store.sqlite3"))
        self.enterContext(patch.object(app, "PUBLIC_ORIGIN", None))
        self.enterContext(patch.object(app, "SECURE_COOKIE", False))
        self.client = self.enterContext(TestClient(app.app))
        self.client.headers.update({"X-Testro-Request": "1", "Origin": "http://testserver"})
        self.email = "ivan@example.com"
        self.order = {
            "request_id": str(uuid4()), "items": [{"id": 1, "qty": 2}],
            "firstName": "Иван", "lastName": "Петров", "email": self.email,
            "phone": "8 (900) 000-00-00", "city": "Тула", "address": "Дом 1",
            "delivery": "courier", "payment": "receipt", "agreement": True,
        }

    def sign_in(self, email, password=None, client=None):
        client = client or self.client
        credentials = {"email": email, "password": password or str(uuid4())}
        registration = {**credentials, "name": "Иван", "password_confirmation": credentials["password"]}
        self.assertEqual(client.post("/api/register", json=registration).status_code, 201)
        login = client.post("/api/login", json=credentials)
        self.assertEqual(login.status_code, 200)
        self.assertNotIn("password_hash", login.json())
        self.assertIn("HttpOnly", login.headers["set-cookie"])
        return login


class StoreTests(StoreCase):
    def test_product_search(self):
        def find(query):
            return self.client.get("/api/products", params={"q": query}).json()

        products = self.client.get("/api/products").json()
        self.assertEqual(find("   "), products)
        expected = [item for item in products if item["category"] == "machines"]
        self.assertEqual(find("  ТрЕНАЖЕР "), expected)
        self.assertEqual(find("ТРЕНАЖЁР"), expected)
        self.assertEqual(find("%"), [])
        self.assertEqual(find("нёсуществующий"), [])

    def test_order_pages_by_owner_and_id(self):
        self.sign_in(self.email)
        def create(qty):
            data = {**self.order, "request_id": str(uuid4()), "items": [{"id": 1, "qty": qty}]}
            return self.client.post("/api/orders", json=data).json()["id"]

        ids = [create(qty) for qty in range(1, 13)][::-1]
        url = "/api/orders?limit=5"
        def page(before):
            return [row["id"] for row in self.client.get(url + "&before_id=" + str(before)).json()]

        first = [row["id"] for row in self.client.get(url).json()]
        newest = create(13)
        second = page(first[-1])
        last = page(second[-1])
        self.assertEqual([len(first), len(second), len(last)], [5, 5, 2])
        self.assertEqual(first + second + last, ids)
        self.assertEqual(self.client.get(url).json()[0]["id"], newest)
        self.assertEqual(page(last[-1]), [])
        for invalid in ("limit=0", "limit=101", "before_id=-1", "before_id=abc"):
            self.assertEqual(self.client.get("/api/orders?" + invalid).status_code, 422)
        self.sign_in("different@example.com")
        self.assertEqual(page(newest), [])
        self.assertEqual(self.client.post(f"/api/orders/{last[0]}/cancel").status_code, 404)

    def test_owner_history_and_logout(self):
        self.assertEqual(self.client.get("/api/orders").status_code, 401)
        self.assertEqual(self.client.post("/api/orders", json=self.order).status_code, 401)
        owner = self.sign_in(self.email).json()
        self.assertEqual(self.client.get("/api/profile").json()["email"], self.email)
        result = self.client.post("/api/orders", json=self.order)
        self.assertEqual(result.status_code, 201)
        self.assertNotIn("phone", result.json())
        repeated = self.client.post("/api/orders", json=self.order)
        self.assertEqual(result.json(), repeated.json())
        history = self.client.get("/api/orders")
        self.assertEqual(history.headers["cache-control"], "no-store")
        self.assertEqual(len(history.json()), 1)
        row = history.json()[0]
        self.assertEqual((row["first_name"], row["last_name"]), ("Иван", "Петров"))
        self.assertEqual((row["phone"], row["email"]), ("+79000000000", self.email))
        self.assertEqual((row["city"], row["address"]), ("Тула", "Дом 1"))
        self.assertEqual(row["total"], 2 * row["items"][0]["unit_price"] + 990)
        self.assertNotIn("request_id", row)
        self.assertNotIn("user_id", row)

        old_token = self.client.cookies[app.COOKIE]
        self.assertEqual(self.client.post("/api/logout").status_code, 200)
        self.client.cookies.set(app.COOKIE, old_token)
        self.assertEqual(self.client.get("/api/orders").status_code, 401)
        self.client.cookies.clear()
        self.sign_in("another@example.com")
        history = self.client.get("/api/orders", params={"user_id": owner["id"]})
        self.assertEqual(history.json(), [])
        self.assertEqual(self.client.get("/api/orders/" + str(row["id"])).status_code, 404)

    def test_email_must_match_account(self):
        self.sign_in(self.email)
        wrong = {**self.order, "email": "other@example.com"}
        self.assertEqual(self.client.post("/api/orders", json=wrong).status_code, 422)
        self.assertEqual(self.client.get("/api/orders").json(), [])
        own = {**self.order, "email": self.email.upper()}
        self.assertEqual(self.client.post("/api/orders", json=own).status_code, 201)
        self.assertEqual(self.client.get("/api/orders").json()[0]["email"], self.email)
        self.assertEqual(self.client.post("/api/orders", json=wrong).status_code, 422)

    def test_pickup_and_old_order_contacts(self):
        self.sign_in(self.email)
        pickup = {**self.order, "delivery": "pickup", "city": "", "address": ""}
        response = self.client.post("/api/orders", json=pickup)
        self.assertEqual(response.json()["delivery_price"], 0)
        # В старой версии адрес заказа мог отличаться от адреса аккаунта.
        with database.connect() as db:
            db.execute("UPDATE orders SET email = 'historical@example.com'")
            db.execute("UPDATE users SET name = 'Другое имя'")
        database.initialize()
        row = self.client.get("/api/orders").json()[0]
        self.assertEqual(row["email"], "historical@example.com")
        self.assertEqual(row["first_name"], "Иван")
        self.assertEqual(row["address"], "")

    def test_https_proxy_and_post_protection(self):
        # Внутри прокси запрос HTTP, снаружи браузер работает по HTTPS.
        origin = "https://shop.example.com"
        self.enterContext(patch.object(app, "PUBLIC_ORIGIN", origin))
        self.enterContext(patch.object(app, "SECURE_COOKIE", True))
        for value in ("null", "https://another.example.com", "http://testserver"):
            response = self.client.post("/api/logout", headers={"Origin": value})
            self.assertEqual(response.status_code, 403)
        self.client.headers["Origin"] = origin
        self.assertEqual(self.client.post("/api/logout", headers={"X-Testro-Request": ""}).status_code, 403)
        self.assertIn("Secure", self.sign_in(self.email).headers["set-cookie"])

    def test_catalog_feedback_and_order_validation(self):
        self.assertEqual(self.client.get("/healthz").json(), {"status": "ok"})
        self.assertEqual(len(self.client.get("/api/products").json()), 15)
        self.assertEqual(self.client.get("/api/products/1").json()["id"], 1)
        message = {"name": "Иван", "email": self.email, "topic": "other",
                   "message": "Тестовое сообщение", "agreement": True}
        self.assertEqual(self.client.post("/api/feedback", json=message).status_code, 201)
        self.sign_in(self.email)
        for change in ({"address": ""}, {"items": [{"id": 1, "qty": 100}]}, {"user_id": 2}):
            self.assertEqual(self.client.post("/api/orders", json={**self.order, **change}).status_code, 422)
        self.assertEqual(self.client.get("/api/orders").json(), [])

    def test_request_id_is_bound_to_items(self):
        self.sign_in(self.email)
        order = {**self.order, "items": [{"id": 2, "qty": 1}, {"id": 1, "qty": 2}]}
        first = self.client.post("/api/orders", json=order)
        self.assertEqual(first.status_code, 201)
        repeat = self.client.post("/api/orders", json={**order, "items": order["items"][::-1]})
        self.assertEqual(first.json(), repeat.json())
        for items in (self.order["items"], [{"id": 1, "qty": 1}, {"id": 2, "qty": 1}]):
            self.assertEqual(self.client.post("/api/orders", json={**order, "items": items}).status_code, 409)
        self.assertEqual(len(self.client.get("/api/orders").json()), 1)

    def test_duplicate_until_confirmed_and_late_retry(self):
        self.sign_in(self.email)
        path = "/api/checkout/" + self.order["request_id"]
        self.assertIsNone(self.client.get(path).json()["order"])
        items = [{"id": 2, "qty": 1}, {"id": 1, "qty": 2}]
        order = {**self.order, "items": items}
        first = self.client.post("/api/orders", json=order).json()
        # После потери ответа и рестарта восстанавливаем номер по исходному UUID.
        database.initialize()
        saved = self.client.get(path).json()
        self.assertEqual(saved["order"], first)
        self.assertFalse(saved["cleared"])
        self.assertEqual(saved["items"], items[::-1])
        other = {**order, "request_id": str(uuid4()), "items": items[::-1], "comment": "Новая попытка"}
        conflict = self.client.post("/api/orders", json=other)
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json()["pending_id"], order["request_id"])
        self.assertEqual(len(self.client.get("/api/orders").json()), 1)

        self.assertEqual(self.client.post(path + "/complete").status_code, 200)
        self.assertTrue(self.client.get(path).json()["cleared"])
        second = self.client.post("/api/orders", json=other)
        self.assertEqual(second.status_code, 201)
        self.assertNotEqual(second.json()["id"], first["id"])
        self.assertEqual(self.client.post("/api/orders", json=order).json(), first)
        # Запоздалое подтверждение первой покупки не разблокирует вторую.
        self.assertEqual(self.client.post(path + "/complete").json()["order_id"], first["id"])
        third = {**order, "request_id": str(uuid4())}
        self.assertEqual(self.client.post("/api/orders", json=third).status_code, 409)
        self.assertEqual(len(self.client.get("/api/orders").json()), 2)

    def test_parallel_orders(self):
        self.sign_in(self.email)
        for qty, same_id in ((2, False), (3, True)):
            with self.subTest(same_id=same_id):
                barrier = Barrier(2)
                order = {**self.order, "request_id": str(uuid4()), "items": [{"id": 1, "qty": qty}]}
                other = order if same_id else {**order, "request_id": str(uuid4())}

                def send(data):
                    barrier.wait(timeout=5)
                    return self.client.post("/api/orders", json=data)

                with ThreadPoolExecutor(max_workers=2) as pool:
                    responses = list(pool.map(send, [order, other]))
                if same_id:
                    self.assertEqual(responses[0].json(), responses[1].json())
                    self.assertEqual([r.status_code for r in responses], [201, 201])
                else:
                    self.assertEqual(sorted(r.status_code for r in responses), [201, 409])
        with database.connect() as db:
            for table in ("orders", "order_items", "checkout_receipts"):
                self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 2)

    def test_checkout_is_private(self):
        self.sign_in(self.email)
        self.assertEqual(self.client.post("/api/orders", json=self.order).status_code, 201)
        path = "/api/checkout/" + self.order["request_id"]
        self.assertEqual(self.client.post(path + "/complete", headers={"Origin": "null"}).status_code, 403)
        self.client.post("/api/logout")
        self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post(path + "/complete").status_code, 401)
        email = "other@example.com"
        self.sign_in(email)
        self.assertIsNone(self.client.get(path).json()["order"])
        self.assertEqual(self.client.post(path + "/complete").status_code, 404)
        self.assertEqual(self.client.post("/api/orders", json={**self.order, "email": email}).status_code, 201)
        self.assertEqual(self.client.post(path + "/complete").status_code, 200)
        with database.connect() as db:
            pending = db.execute("SELECT user_id FROM checkout_receipts WHERE cleared_at IS NULL").fetchone()
            self.assertEqual(pending["user_id"], 1)

    def test_receipt_failure_rolls_back_order_and_items(self):
        self.sign_in(self.email)
        # Ошибка последней записи в транзакции не должна оставить заказ без защиты.
        with database.connect() as db:
            db.execute("""CREATE TRIGGER fail_receipt BEFORE INSERT ON checkout_receipts
                          BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.client.post("/api/orders", json=self.order)
        with database.connect() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM orders").fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM order_items").fetchone()[0], 0)


class ProfileTests(StoreCase):
    def setUp(self):
        super().setUp()
        self.old = str(uuid4())
        self.new = str(uuid4())
        self.passwords = {"current_password": self.old, "new_password": self.new,
                          "new_password_confirmation": self.new}
        self.owner = self.sign_in(self.email, self.old).json()
        self.other = TestClient(app.app)
        self.addCleanup(self.other.close)
        self.other.headers.update({"X-Testro-Request": "1", "Origin": "http://testserver"})

    def login(self, client, password):
        return client.post("/api/login", json={"email": self.email, "password": password}).status_code

    def test_password_revokes_all_own_sessions_only(self):
        third = TestClient(app.app, headers={"X-Testro-Request": "1"})
        self.addCleanup(third.close)
        self.sign_in("other@example.com", client=third)
        self.assertEqual(self.login(self.other, self.old), 200)
        old_token = self.client.cookies[app.COOKIE]
        result = self.client.post("/api/profile/password", json=self.passwords)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(set(result.json()), {"message"})
        self.assertNotIn(app.COOKIE, self.client.cookies)
        self.client.cookies.set(app.COOKIE, old_token)
        for client in (self.client, self.other):
            self.assertEqual(client.get("/api/profile").status_code, 401)
            self.assertEqual(client.get("/api/orders").status_code, 401)
        self.assertEqual(third.get("/api/profile").json()["email"], "other@example.com")
        self.assertEqual(self.login(self.other, self.old), 401)
        self.assertEqual(self.login(self.other, self.new), 200)
        with database.connect() as db:
            saved = db.execute("SELECT password_hash FROM users WHERE id = ?", (self.owner["id"],)).fetchone()[0]
            self.assertTrue(saved.startswith("$argon2"))
            self.assertTrue(app.hasher.verify(saved, self.new))
            self.assertEqual(db.execute("SELECT COUNT(*) FROM password_attempts").fetchone()[0], 0)

    def test_password_validation_and_no_echo(self):
        for password in ("x" * 7, "x" * 129):
            data = {**self.passwords, "new_password": password, "new_password_confirmation": password}
            result = self.client.post("/api/profile/password", json=data)
            self.assertEqual(result.status_code, 422)
            self.assertNotIn(password, result.text)
        for change, status in (({"current_password": str(uuid4())}, 400),
                               ({"new_password_confirmation": str(uuid4())}, 422),
                               ({"new_password": self.old, "new_password_confirmation": self.old}, 422),
                               ({"user_id": 2}, 422)):
            data = {**self.passwords, **change}
            result = self.client.post("/api/profile/password", json=data)
            self.assertEqual(result.status_code, status)
            for key in self.passwords:
                self.assertNotIn(data[key], result.text)
        self.assertEqual(self.client.get("/api/profile").status_code, 200)
        self.assertEqual(self.login(self.other, self.old), 200)

    def test_password_limit_across_sessions_and_restart(self):
        self.assertEqual(self.login(self.other, self.old), 200)
        wrong = {**self.passwords, "current_password": str(uuid4())}
        for _ in range(app.PASSWORD_ATTEMPTS):
            self.assertEqual(self.client.post("/api/profile/password", json=wrong).status_code, 400)
        database.initialize()
        result = self.other.post("/api/profile/password", json=self.passwords)
        self.assertEqual(result.status_code, 429)
        self.assertTrue(0 < int(result.headers["Retry-After"]) <= app.PASSWORD_WINDOW)
        with database.connect() as db:
            db.execute("UPDATE password_attempts SET reset_at = 0")
        self.assertEqual(self.other.post("/api/profile/password", json=self.passwords).status_code, 200)

    def test_password_rollback_when_revocation_fails(self):
        with database.connect() as db:
            db.execute("""CREATE TRIGGER fail_revoke BEFORE DELETE ON sessions
                          BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.client.post("/api/profile/password", json=self.passwords)
        self.assertEqual(self.client.get("/api/profile").status_code, 200)
        self.assertEqual(self.login(self.other, self.new), 401)
        self.assertEqual(self.login(self.other, self.old), 200)

    def test_parallel_password_changes(self):
        self.assertEqual(self.login(self.other, self.old), 200)
        barrier = Barrier(2)
        verify = app.hasher.verify

        def verify_together(*args):
            # Оба запроса уже прочитали один старый хеш.
            barrier.wait(timeout=10)
            return verify(*args)

        def change(client, password):
            data = {**self.passwords, "new_password": password, "new_password_confirmation": password}
            return client.post("/api/profile/password", json=data).status_code

        passwords = [self.new, str(uuid4())]
        with patch.object(app, "hasher", wraps=app.hasher) as hasher:
            hasher.verify.side_effect = verify_together
            with ThreadPoolExecutor(max_workers=2) as pool:
                codes = list(pool.map(change, [self.client, self.other], passwords))
        self.assertEqual(sorted(codes), [200, 401])
        self.assertEqual(self.login(self.client, passwords[codes.index(401)]), 401)
        self.assertEqual(self.login(self.client, passwords[codes.index(200)]), 200)

    def test_old_login_cannot_issue_session_after_password_change(self):
        verified, resume = Event(), Event()

        def wait_before_login_write(old_hash):
            verified.set()
            self.assertTrue(resume.wait(10))
            return True

        with patch.object(app, "hasher", wraps=app.hasher) as hasher:
            hasher.check_needs_rehash.side_effect = wait_before_login_write
            with ThreadPoolExecutor(max_workers=1) as pool:
                pending = pool.submit(self.login, self.other, self.old)
                try:
                    self.assertTrue(verified.wait(10))
                    self.assertEqual(self.client.post("/api/profile/password", json=self.passwords).status_code, 200)
                finally:
                    resume.set()
                self.assertEqual(pending.result(), 401)
        self.assertEqual(self.other.get("/api/profile").status_code, 401)
        self.assertEqual(self.login(self.other, self.new), 200)

    def test_own_name_and_historical_recipient(self):
        self.sign_in("other@example.com", client=self.other)
        self.assertEqual(self.client.post("/api/orders", json=self.order).status_code, 201)
        history = self.client.get("/api/orders").json()
        for data in ({"name": "  "}, {"name": "я" * 81}, {"name": "Борис", "user_id": 2}):
            self.assertEqual(self.client.post("/api/profile/name", json=data).status_code, 422)
        for name in ("Я", "а" * 80, "<b>Анна</b>"):
            result = self.client.post("/api/profile/name", json={"name": "  " + name + "  "})
            self.assertEqual(result.json(), {"name": name})
            self.assertEqual(self.client.get("/api/profile").json()["name"], name)
        self.assertEqual(self.other.get("/api/profile").json()["name"], "Иван")
        self.assertEqual(self.client.get("/api/orders").json(), history)

    def test_session_and_csrf_for_profile_actions(self):
        for path, data in (("/api/profile/name", {"name": "Анна"}), ("/api/profile/password", self.passwords),
                           ("/api/orders/1/cancel", {})):
            self.assertEqual(self.other.post(path, json=data).status_code, 401)
            for headers in ({"Origin": "null"}, {"Origin": "https://other.example.com"}, {"X-Testro-Request": ""}):
                self.assertEqual(self.client.post(path, headers=headers, json=data).status_code, 403)

    def test_cancel_only_own_accepted_order(self):
        order = self.client.post("/api/orders", json=self.order).json()
        self.sign_in("other@example.com", client=self.other)
        path = f"/api/orders/{order['id']}/cancel"
        self.assertEqual(self.other.post(path).status_code, 404)
        self.assertEqual(self.client.post("/api/orders/999/cancel").status_code, 404)
        self.assertEqual(self.client.get("/api/orders").json()[0]["status"], "Принят")
        with database.connect() as db:
            db.execute("UPDATE orders SET status = 'Доставлен'")
        self.assertEqual(self.client.post(path).status_code, 409)
        self.assertEqual(self.client.get("/api/orders").json()[0]["status"], "Доставлен")

    def test_parallel_cancel_changes_only_status(self):
        order = {**self.order, "items": [{"id": 2, "qty": 1}, {"id": 1, "qty": 3}], "comment": "Тест"}
        number = self.client.post("/api/orders", json=order).json()["id"]
        receipt = "/api/checkout/" + order["request_id"]
        self.assertEqual(self.client.post(receipt + "/complete").status_code, 200)
        path = f"/api/orders/{number}/cancel"
        before = self.client.get("/api/orders").json()[0]
        with database.connect() as db:
            original = dict(db.execute("SELECT * FROM orders").fetchone())
            completed = db.execute("SELECT * FROM checkout_receipts").fetchall()
        barrier = Barrier(2)

        def cancel(client):
            barrier.wait(timeout=5)
            return client.post(path)

        self.assertEqual(self.login(self.other, self.old), 200)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(cancel, [self.client, self.other]))
        for result in results + [self.client.post(path)]:
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json(), {"id": number, "status": "Отменён"})
        self.assertEqual(self.client.get("/api/orders").json(), [{**before, "status": "Отменён"}])
        with database.connect() as db:
            self.assertEqual(dict(db.execute("SELECT * FROM orders").fetchone()), {**original, "status": "Отменён"})
            self.assertEqual(db.execute("SELECT * FROM checkout_receipts").fetchall(), completed)

    def test_cancel_before_cleanup_preserves_recovery(self):
        first = self.client.post("/api/orders", json=self.order).json()
        path = "/api/checkout/" + self.order["request_id"]
        self.assertEqual(self.client.post(f"/api/orders/{first['id']}/cancel").status_code, 200)
        database.initialize()
        saved = self.client.get(path).json()
        self.assertFalse(saved["cleared"])
        self.assertEqual(saved["items"], self.order["items"])
        self.assertEqual(saved["order"], {**first, "status": "Отменён"})
        self.assertEqual(self.client.post("/api/orders", json=self.order).json(), saved["order"])
        other = {**self.order, "request_id": str(uuid4())}
        self.assertEqual(self.client.post("/api/orders", json=other).status_code, 409)
        self.assertEqual(self.client.post(path + "/complete").status_code, 200)
        self.assertEqual(self.client.post("/api/orders", json=other).status_code, 201)
        self.assertEqual([row["status"] for row in self.client.get("/api/orders").json()], ["Принят", "Отменён"])
