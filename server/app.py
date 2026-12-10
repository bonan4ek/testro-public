import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from typing import Annotated

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Cookie, Depends, FastAPI, Header, HTTPException, Path, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .database import ROOT, connect, initialize
from .models import Feedback, Login, Order, Register, RegistrationCode, RegistrationToken
from .registration import confirm_email, resend_code, start_registration
from .settings import PUBLIC_ORIGIN, SECURE_COOKIE

COOKIE = "testro_session"
SESSION_SECONDS = 7 * 24 * 3600
hasher = PasswordHasher()
PAGES = {"index", "catalog", "product", "order", "contacts", "register", "verify", "login", "profile"}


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
        if error["type"] != "value_error" or not message.endswith("."):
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
def products():
    with connect() as db:
        return [product_data(row) for row in db.execute("SELECT * FROM products ORDER BY id")]


@app.get("/api/products/{product_id}", tags=["Каталог"])
def product(product_id: Annotated[int, Path(ge=1, le=2147483647)]):
    with connect() as db:
        row = db.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Товар не найден.")
    return product_data(row)


@app.post("/api/register", status_code=202, dependencies=Post, tags=["Пользователи"])
def register(data: Register, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return start_registration(data, hasher)


@app.post("/api/register/resend", dependencies=Post, tags=["Пользователи"])
def resend_registration(data: RegistrationToken):
    return resend_code(data.token)


@app.post("/api/register/verify", status_code=201, dependencies=Post, tags=["Пользователи"])
def verify_registration(data: RegistrationCode):
    return confirm_email(data.token, data.code)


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
    now = int(time.time())
    previous = request.cookies.get(COOKIE)
    with connect() as db:
        db.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
        if previous and len(previous) == 43:
            db.execute("DELETE FROM sessions WHERE token_hash = ?", (digest(previous),))
        db.execute(
            "INSERT INTO sessions VALUES (?, ?, ?)", (digest(token), user["id"], now + SESSION_SECONDS)
        )
        if hasher.check_needs_rehash(user["password_hash"]):
            db.execute("UPDATE users SET password_hash = ? WHERE id = ?", (hasher.hash(data.password), user["id"]))
    response.set_cookie(COOKIE, token, max_age=SESSION_SECONDS, httponly=True, secure=SECURE_COOKIE, samesite="lax")
    response.headers["Cache-Control"] = "no-store"
    return {"id": user["id"], "name": user["name"], "email": user["email"]}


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


def order_summary(row):
    return {key: row[key] for key in ("id", "created_at", "delivery", "payment", "subtotal", "delivery_price", "total", "status")}


@app.post("/api/orders", status_code=201, dependencies=Post, tags=["Заказы"])
def create_order(data: Order, user: User):
    with connect() as db:
        # Заказ и его позиции сохраняются атомарно. Повтор запроса возвращает тот же номер.
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute(
            "SELECT * FROM orders WHERE user_id = ? AND request_id = ?", (user["id"], str(data.request_id))
        ).fetchone()
        if previous:
            return order_summary(previous)
        items = []
        for item in data.items:
            row = db.execute("SELECT name, price FROM products WHERE id = ?", (item.id,)).fetchone()
            if not row:
                raise HTTPException(422, f"Товар №{item.id} отсутствует в каталоге.")
            items.append((item.id, row["name"], item.qty, row["price"]))
        subtotal = sum(quantity * price for _, _, quantity, price in items)
        delivery_price = 0 if data.delivery == "pickup" else 990
        fields = data.model_dump(exclude={"items", "agreement", "request_id"})
        row = db.execute(
            """INSERT INTO orders (
                   user_id, request_id, first_name, last_name, phone, email, city, address,
                   delivery, payment, comment, subtotal, delivery_price, total
               ) VALUES (
                   :user_id, :request_id, :firstName, :lastName, :phone, :email, :city, :address,
                   :delivery, :payment, :comment, :subtotal, :delivery_price, :total
               ) RETURNING *""",
            {
                **fields, "user_id": user["id"], "request_id": str(data.request_id),
                "subtotal": subtotal, "delivery_price": delivery_price, "total": subtotal + delivery_price,
            },
        ).fetchone()
        db.executemany(
            """INSERT INTO order_items (order_id, product_id, product_name, quantity, unit_price)
               VALUES (?, ?, ?, ?, ?)""",
            [(row["id"], *item) for item in items],
        )
    return order_summary(row)


@app.get("/api/orders", tags=["Заказы"])
def own_orders(user: User):
    with connect() as db:
        rows = db.execute("SELECT * FROM orders WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()
        return [
            {
                **order_summary(row),
                "items": [dict(item) for item in db.execute(
                    """SELECT product_id, product_name, quantity, unit_price
                       FROM order_items WHERE order_id = ? ORDER BY product_id""", (row["id"],)
                )],
            }
            for row in rows
        ]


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
