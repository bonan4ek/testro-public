import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from typing import Annotated
from uuid import UUID

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Path, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .database import ROOT, connect, initialize
from .models import Feedback, Login, Order, PasswordChange, ProfileName, Register
from .settings import PUBLIC_ORIGIN, SECURE_COOKIE

COOKIE = "testro_session"
SESSION_SECONDS = 7 * 24 * 3600
PASSWORD_ATTEMPTS = 5
PASSWORD_WINDOW = 5 * 60
hasher = PasswordHasher()
PAGES = {"index", "catalog", "product", "order", "contacts", "register", "login", "profile"}


@asynccontextmanager
async def lifespan(app: FastAPI):
    initialize()
    # Неизвестный email требует той же операции Argon2, что и неверный пароль.
    app.state.dummy_hash = hasher.hash(secrets.token_urlsafe(32))
    yield


app = FastAPI(title="TESTRO API", version="1.0", lifespan=lifespan)


@app.get("/healthz", include_in_schema=False)
def health():
    try:
        with connect() as db:
            ready = db.execute("SELECT 1 FROM products LIMIT 1").fetchone() is not None
    except sqlite3.Error:
        ready = False
    if not ready:
        raise HTTPException(503, "База данных недоступна.")
    return {"status": "ok"}


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    messages = []
    for error in exc.errors():
        message = error["msg"].removeprefix("Value error, ")
        field = ".".join(str(part) for part in error["loc"][1:])
        if error["type"] == "extra_forbidden":
            message = "В запросе есть лишние поля."
        elif field == "name":
            message = "Введите имя от 1 до 80 символов."
        elif field in ("current_password", "new_password", "new_password_confirmation"):
            message = "Заполните все поля паролей. Длина пароля от 8 до 128 символов."
        elif error["type"] != "value_error" or not message.endswith("."):
            message = f"Проверьте поле «{field}»." if field else "Проверьте данные запроса."
        messages.append(message)
    return JSONResponse({"detail": " ".join(dict.fromkeys(messages))}, status_code=422)


def protect_post(request: Request, marker: Annotated[str | None, Header(alias="X-Testro-Request")] = None):
    # Браузер не отправляет нестандартный заголовок с чужого сайта без разрешения CORS.
    # Origin дополнительно проверяется, включая запросы из песочницы с origin null.
    origin = request.headers.get("origin")
    # При завершении TLS на прокси внутренний запрос приходит по HTTP.
    own_origin = PUBLIC_ORIGIN or f"{request.url.scheme}://{request.url.netloc}"
    if marker != "1" or (origin is not None and origin != own_origin):
        raise HTTPException(403, "Запрос должен быть отправлен со страницы TESTRO.")


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_user(response: Response, testro_session: Annotated[str | None, Cookie()] = None):
    response.headers["Cache-Control"] = "no-store"
    if testro_session and len(testro_session) == 43:
        with connect() as db:
            user = db.execute(
                """SELECT u.id, u.name, u.email, u.created_at
                   FROM users u JOIN sessions s ON s.user_id = u.id
                   WHERE s.token_hash = ? AND s.expires_at > ?""",
                (digest(testro_session), int(time.time())),
            ).fetchone()
        if user:
            return dict(user)
    raise HTTPException(401, "Войдите в личный кабинет.")


User = Annotated[dict, Depends(current_user)]
Post = [Depends(protect_post)]


def product_data(row):
    return {**dict(row), "specs": json.loads(row["specs"])}


@app.get("/api/products", tags=["Каталог"])
def products(q: str = ""):
    query = q.strip().lower().replace("ё", "е")
    with connect() as db:
        rows = db.execute("SELECT * FROM products ORDER BY id")
        return [product_data(row) for row in rows if query in row["name"].lower().replace("ё", "е")]


@app.get("/api/products/{product_id}", tags=["Каталог"])
def product(product_id: Annotated[int, Path(ge=1, le=2147483647)]):
    with connect() as db:
        row = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Товар не найден.")
    return product_data(row)


@app.post("/api/register", status_code=201, dependencies=Post, tags=["Пользователи"])
def register(data: Register):
    email = str(data.email).casefold()
    password_hash = hasher.hash(data.password)
    try:
        with connect() as db:
            row = db.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?) RETURNING id, name, email",
                (data.name, email, password_hash),
            ).fetchone()
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Пользователь с таким email уже существует.") from exc
    return dict(row)


@app.post("/api/login", dependencies=Post, tags=["Пользователи"])
def login(data: Login, request: Request, response: Response):
    with connect() as db:
        user = db.execute("SELECT * FROM users WHERE email = ?", (str(data.email).casefold(),)).fetchone()
    try:
        hasher.verify(user["password_hash"] if user else request.app.state.dummy_hash, data.password)
    except VerifyMismatchError as exc:
        raise HTTPException(401, "Неверный email или пароль.") from exc
    if not user:
        raise HTTPException(401, "Неверный email или пароль.")

    token = secrets.token_urlsafe(32)
    rehash = hasher.hash(data.password) if hasher.check_needs_rehash(user["password_hash"]) else None
    now = int(time.time())
    previous = request.cookies.get(COOKIE)
    with connect() as db:
        # Пока Argon2 проверял пароль, пользователь мог сменить его и отозвать сессии.
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone()
        if not current or current["password_hash"] != user["password_hash"]:
            raise HTTPException(401, "Неверный email или пароль.")
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        if previous and len(previous) == 43:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (digest(previous),))
        db.execute(
            "INSERT INTO sessions VALUES (?, ?, ?)", (digest(token), user["id"], now + SESSION_SECONDS)
        )
        if rehash:
            db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (rehash, user["id"]))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=SECURE_COOKIE, samesite="lax")
    response.headers["Cache-Control"] = "no-store"
    return {"id": current["id"], "name": current["name"], "email": current["email"]}


@app.post("/api/logout", dependencies=Post, tags=["Пользователи"])
def logout(request: Request, response: Response):
    token = request.cookies.get(COOKIE)
    if token and len(token) == 43:
        with connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (digest(token),))
    response.delete_cookie(COOKIE, httponly=True, secure=SECURE_COOKIE, samesite="lax")
    response.headers["Cache-Control"] = "no-store"
    return {"message": "Вы вышли из аккаунта."}


@app.get("/api/profile", tags=["Пользователи"])
def profile(user: User):
    return user


def begin_user_write(db, request, user):
    # Повторно проверяем сессию под блокировкой записи, в том числе после Argon2.
    db.execute("BEGIN IMMEDIATE")
    row = db.execute(
        """SELECT u.password_hash FROM users u JOIN sessions s ON s.user_id = u.id
           WHERE u.id = ? AND s.token_hash = ? AND s.expires_at > ?""",
        (user["id"], digest(request.cookies[COOKIE]), int(time.time())),
    ).fetchone()
    if not row:
        raise HTTPException(401, "Сессия завершена. Войдите заново.")
    return row["password_hash"]


@app.post("/api/profile/name", dependencies=Post, tags=["Пользователи"])
def change_name(data: ProfileName, user: User, request: Request):
    with connect() as db:
        begin_user_write(db, request, user)
        db.execute("UPDATE users SET name = ? WHERE id = ?", (data.name, user["id"]))
    return {"name": data.name}


def reserve_password_attempt(request, user):
    # Лимит общий для всех сессий аккаунта. Учитываем и параллельные запросы
    # до проверки пароля, не удерживая блокировку SQLite во время работы Argon2.
    with connect() as db:
        password_hash = begin_user_write(db, request, user)
        now = int(time.time())
        limit = db.execute("SELECT * FROM password_attempts WHERE user_id = ?", (user["id"],)).fetchone()
        if not limit or limit["reset_at"] <= now:
            db.execute(
                """INSERT INTO password_attempts (user_id, attempts, reset_at) VALUES (?, 1, ?)
                   ON CONFLICT(user_id) DO UPDATE SET attempts = 1, reset_at = excluded.reset_at""",
                (user["id"], now + PASSWORD_WINDOW),
            )
        elif limit["attempts"] >= PASSWORD_ATTEMPTS:
            wait = limit["reset_at"] - now
            raise HTTPException(429, f"Слишком много попыток. Повторите через {wait} сек.",
                                headers={"Retry-After": str(wait)})
        else:
            db.execute("UPDATE password_attempts SET attempts = attempts + 1 WHERE user_id = ?", (user["id"],))
    return password_hash


@app.post("/api/profile/password", dependencies=Post, tags=["Пользователи"])
def change_password(data: PasswordChange, user: User, request: Request, response: Response):
    old_hash = reserve_password_attempt(request, user)
    try:
        hasher.verify(old_hash, data.current_password)
    except VerifyMismatchError as exc:
        raise HTTPException(400, "Неверный текущий пароль.") from exc
    if data.current_password == data.new_password:
        raise HTTPException(422, "Выберите пароль, отличный от текущего.")
    new_hash = hasher.hash(data.new_password)
    with connect() as db:
        if begin_user_write(db, request, user) != old_hash:
            raise HTTPException(409, "Данные аккаунта изменились. Повторите попытку.")
        db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user["id"]))
        db.execute("DELETE FROM sessions WHERE user_id = ?", (user["id"],))
        db.execute("DELETE FROM password_attempts WHERE user_id = ?", (user["id"],))
    response.delete_cookie(COOKIE, httponly=True, secure=SECURE_COOKIE, samesite="lax")
    return {"message": "Пароль изменён. Войдите заново."}


def order_summary(row):
    return {key: row[key] for key in ("id", "created_at", "delivery", "payment", "subtotal", "delivery_price", "total", "status")}


def order_quantities(db, order_id):
    rows = db.execute(
        "SELECT product_id, quantity FROM order_items WHERE order_id = ? ORDER BY product_id", (order_id,)
    )
    return [(row["product_id"], row["quantity"]) for row in rows]


@app.post("/api/orders", status_code=201, dependencies=Post, tags=["Заказы"])
def create_order(data: Order, user: User, request: Request):
    # Сравниваем так же, как при входе. В заказ записываем адрес из аккаунта.
    if str(data.email).casefold() != user["email"].casefold():
        raise HTTPException(422, "Email заказа не совпадает с аккаунтом. Обновите страницу.")
    # Порядок строк и реквизиты доставки не меняют состав корзины.
    quantities = sorted((item.id, item.qty) for item in data.items)
    cart_key = json.dumps(quantities, separators=(",", ":"))
    with connect() as db:
        # Заказ и его позиции сохраняются атомарно. Повтор запроса возвращает тот же номер.
        begin_user_write(db, request, user)
        previous = db.execute(
            "SELECT * FROM orders WHERE user_id = ? AND request_id = ?", (user["id"], str(data.request_id))
        ).fetchone()
        if previous:
            if order_quantities(db, previous["id"]) != quantities:
                raise HTTPException(409, "Этот номер запроса уже использован для другого состава заказа.")
            return order_summary(previous)

        pending = db.execute(
            """SELECT o.id, o.request_id, o.status FROM checkout_receipts r JOIN orders o ON o.id = r.order_id
               WHERE r.user_id = ? AND r.cart_key = ? AND r.cleared_at IS NULL""",
            (user["id"], cart_key),
        ).fetchone()
        if pending:
            state = "отменён" if pending["status"] == "Отменён" else "уже оформлен"
            return JSONResponse({
                "detail": f"Заказ №{pending['id']} с таким составом {state}.",
                "pending_id": pending["request_id"],
            }, status_code=409, headers={"Cache-Control": "no-store"})

        items = []
        for item in data.items:
            row = db.execute("SELECT name, price FROM products WHERE id = ?", (item.id,)).fetchone()
            if not row:
                raise HTTPException(422, f"Товар №{item.id} отсутствует в каталоге.")
            items.append((item.id, row["name"], item.qty, row["price"]))
        subtotal = sum(quantity * price for _, _, quantity, price in items)
        delivery_price = 0 if data.delivery == "pickup" else 990
        fields = data.model_dump(exclude={"items", "agreement", "request_id", "email"})
        row = db.execute(
            """INSERT INTO orders (
                   user_id, request_id, first_name, last_name, phone, email, city, address,
                   delivery, payment, comment, subtotal, delivery_price, total
               ) VALUES (
                   :user_id, :request_id, :firstName, :lastName, :phone, :email, :city, :address,
                   :delivery, :payment, :comment, :subtotal, :delivery_price, :total
               ) RETURNING *""",
            {
                **fields, "user_id": user["id"], "email": user["email"], "request_id": str(data.request_id),
                "subtotal": subtotal, "delivery_price": delivery_price, "total": subtotal + delivery_price,
            },
        ).fetchone()
        db.executemany(
            """INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price)
               VALUES (?, ?, ?, ?, ?)""",
            [(row["id"], *item) for item in items],
        )
        db.execute(
            "INSERT INTO checkout_receipts (order_id, user_id, cart_key) VALUES (?, ?, ?)",
            (row["id"], user["id"], cart_key),
        )
    return order_summary(row)


@app.get("/api/checkout/{request_id}", tags=["Заказы"])
def checkout_status(request_id: UUID, user: User):
    # Потеря ответа на POST не требует повторно отправлять персональные данные.
    with connect() as db:
        row = db.execute(
            """SELECT o.*, r.cleared_at FROM orders o JOIN checkout_receipts r ON r.order_id = o.id
               WHERE o.user_id = ? AND o.request_id = ?""",
            (user["id"], str(request_id)),
        ).fetchone()
        if not row:
            return {"order": None}
        return {
            "order": order_summary(row),
            "cleared": row["cleared_at"] is not None,
            "items": [{"id": key, "qty": qty} for key, qty in order_quantities(db, row["id"])],
        }


@app.post("/api/checkout/{request_id}/complete", dependencies=Post, tags=["Заказы"])
def complete_checkout(request_id: UUID, user: User, request: Request):
    with connect() as db:
        begin_user_write(db, request, user)
        # Повтор подтверждения после сетевой ошибки безопасен даже при новой покупке.
        row = db.execute(
            """UPDATE checkout_receipts SET cleared_at = COALESCE(cleared_at, CURRENT_TIMESTAMP)
               WHERE user_id = ? AND order_id = (
                   SELECT id FROM orders WHERE user_id = ? AND request_id = ?
               ) RETURNING order_id""",
            (user["id"], user["id"], str(request_id)),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Оформление не найдено.")
    return {"order_id": row["order_id"], "cleared": True}


@app.get("/api/orders", tags=["Заказы"])
def own_orders(user: User, limit: Annotated[int | None, Query(ge=1, le=100)] = None,
               before_id: Annotated[int | None, Query(ge=1, le=9223372036854775807)] = None):
    with connect() as db:
        # Контакты берём из заказа на момент покупки, а не из текущего профиля.
        # Строгая граница по ID не сдвигается при добавлении новых заказов.
        sql = "SELECT * FROM orders WHERE user_id = ?"
        params = [user["id"]]
        if before_id is not None:
            sql += " AND id < ?"
            params.append(before_id)
        rows = db.execute(sql + " ORDER BY id DESC LIMIT ?", (*params, limit or -1)).fetchall()
        return [
            {
                **order_summary(row),
                "first_name": row["first_name"],
                "last_name": row["last_name"],
                "phone": row["phone"],
                "email": row["email"],
                "city": row["city"],
                "address": row["address"],
                "items": [dict(item) for item in db.execute(
                    """SELECT product_id, product_name, quantity, unit_price
                       FROM order_items WHERE order_id = ? ORDER BY product_id""", (row["id"],)
                )],
            }
            for row in rows
        ]


@app.post("/api/orders/{id}/cancel", dependencies=Post, tags=["Заказы"])
def cancel_order(id: Annotated[int, Path(ge=1, le=9223372036854775807)], user: User, request: Request):
    with connect() as db:
        begin_user_write(db, request, user)
        # Отмена не подтверждает очистку корзины. Состав и квитанцию сохраняем.
        row = db.execute(
            """UPDATE orders SET status = 'Отменён'
               WHERE id = ? AND user_id = ? AND status = 'Принят' RETURNING id, status""",
            (id, user["id"]),
        ).fetchone()
        if not row:
            row = db.execute("SELECT id, status FROM orders WHERE id = ? AND user_id = ?",
                             (id, user["id"])).fetchone()
            if not row:
                raise HTTPException(404, "Заказ не найден.")
            if row["status"] != "Отменён":
                raise HTTPException(409, "Отменить можно только заказ со статусом «Принят».")
    return dict(row)


@app.post("/api/feedback", status_code=201, dependencies=Post, tags=["Обратная связь"])
def create_feedback(data: Feedback):
    with connect() as db:
        row = db.execute(
            "INSERT INTO feedback (name, email, phone, topic, message) VALUES (?, ?, ?, ?, ?) RETURNING id",
            (data.name, data.email, data.phone, data.topic, data.message),
        ).fetchone()
    return {"id": row["id"]}


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "index.html")


@app.get("/{page}.html", include_in_schema=False)
def page_file(page: str):
    if page not in PAGES:
        raise HTTPException(404, "Страница не найдена.")
    return FileResponse(ROOT / f"{page}.html")


# Публикуются только ресурсы интерфейса. Каталоги сервера и базы закрыты.
for folder in ("css", "js", "images"):
    app.mount(f"/{folder}", StaticFiles(directory=ROOT / folder), name=folder)
