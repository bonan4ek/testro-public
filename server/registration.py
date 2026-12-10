import hashlib
import hmac
import logging
import secrets
import smtplib
import time

from fastapi import HTTPException

from .database import connect
from .mail import MailSettings

CODE_SECONDS = 300
RESEND_SECONDS = 60
REQUEST_SECONDS = 3600
MAX_ATTEMPTS = 5
MAX_SENDS = 5
logger = logging.getLogger(__name__)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def code_hash(token, code):
    # В SQLite нет исходного токена, без него нельзя перебрать шестизначный код по одному дампу.
    return hmac.digest(token.encode(), code.encode(), "sha256").hex()


def mail_settings():
    try:
        return MailSettings()
    except ValueError as exc:
        raise HTTPException(503, "Отправка писем TESTRO пока не настроена.") from exc


def deliver(mail, email, code):
    try:
        mail.send_code(email, code)
    except (OSError, smtplib.SMTPException, ValueError) as exc:
        # Ответ SMTP может содержать адрес или другие данные, поэтому пишем только тип ошибки.
        logger.warning("TESTRO: ошибка отправки кода (%s)", type(exc).__name__)
        raise HTTPException(
            503, "Не удалось отправить письмо. Повторите отправку через минуту.",
            headers={"Retry-After": str(RESEND_SECONDS)},
        ) from exc


def check_send_limit(row, now):
    if row["send_count"] >= MAX_SENDS:
        wait = row["started_at"] + REQUEST_SECONDS - now
        message = f"Лимит писем исчерпан. Начните регистрацию заново через {(wait + 59) // 60} мин."
    else:
        wait = row["sent_at"] + RESEND_SECONDS - now
        message = f"Повторная отправка будет доступна через {wait} с."
    if wait > 0:
        raise HTTPException(429, message, headers={"Retry-After": str(wait)})


def get_pending(db, token, now):
    row = db.execute(
        "SELECT * FROM pending_registrations WHERE token_hash = ?", (token_hash(token),)
    ).fetchone()
    if not row or row["started_at"] + REQUEST_SECONDS <= now:
        raise HTTPException(404, "Заявка на регистрацию истекла. Заполните форму регистрации снова.")
    return row


def start_registration(data, hasher):
    mail = mail_settings()
    email = str(data.email).casefold()
    password_hash = hasher.hash(data.password)
    token = secrets.token_urlsafe(32)
    code = f"{secrets.randbelow(1000000):06d}"
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        db.execute("DELETE FROM pending_registrations WHERE started_at <= ?", (now - REQUEST_SECONDS,))
        if db.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            raise HTTPException(409, "Пользователь с таким email уже существует.")
        previous = db.execute("SELECT * FROM pending_registrations WHERE email = ?", (email,)).fetchone()
        if previous:
            check_send_limit(previous, now)
        # Новая регистрация с тем же email заменяет заявку и её токен, сохраняя лимит писем.
        db.execute(
            """INSERT OR REPLACE INTO pending_registrations
               (email, name, password_hash, token_hash, code_hash, sent_at, started_at, send_count, attempts_left)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                email, data.name, password_hash, token_hash(token), code_hash(token, code), now,
                previous["started_at"] if previous else now,
                previous["send_count"] + 1 if previous else 1, MAX_ATTEMPTS,
            ),
        )
    # Сетевой запрос выполняется после фиксации, чтобы не блокировать запись заказов.
    deliver(mail, email, code)
    return {"token": token, "email": email, "retry_after": RESEND_SECONDS}


def resend_code(token):
    mail = mail_settings()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        row = get_pending(db, token, now)
        check_send_limit(row, now)
        code = f"{secrets.randbelow(1000000):06d}"
        while code_hash(token, code) == row["code_hash"]:
            code = f"{secrets.randbelow(1000000):06d}"
        db.execute(
            """UPDATE pending_registrations
               SET code_hash = ?, sent_at = ?, send_count = send_count + 1, attempts_left = ?
               WHERE email = ?""",
            (code_hash(token, code), now, MAX_ATTEMPTS, row["email"]),
        )
    deliver(mail, row["email"], code)
    return {"retry_after": RESEND_SECONDS}


def confirm_email(token, code):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        row = get_pending(db, token, now)
        if row["sent_at"] + CODE_SECONDS <= now:
            raise HTTPException(410, "Срок действия кода истёк. Запросите новый код.")
        if row["attempts_left"] <= 0:
            raise HTTPException(429, "Попытки исчерпаны. Запросите новый код.")
        if hmac.compare_digest(code_hash(token, code), row["code_hash"]):
            db.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (row["name"], row["email"], row["password_hash"]),
            )
            db.execute("DELETE FROM pending_registrations WHERE email = ?", (row["email"],))
            return {"message": "Электронная почта подтверждена."}
        attempts_left = row["attempts_left"] - 1
        db.execute("UPDATE pending_registrations SET attempts_left = ? WHERE email = ?", (attempts_left, row["email"]))
    # Счётчик должен сохраниться до ответа об ошибке.
    if attempts_left == 0:
        raise HTTPException(429, "Попытки исчерпаны. Запросите новый код.")
    raise HTTPException(422, f"Неверный код. Осталось попыток: {attempts_left}.")
