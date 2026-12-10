import os
import smtplib
import ssl
from email.message import EmailMessage


class MailSettings:
    def __init__(self):
        self.host = os.getenv("TESTRO_SMTP_HOST", "").strip()
        self.sender = os.getenv("TESTRO_SMTP_FROM", "").strip()
        self.security = os.getenv("TESTRO_SMTP_SECURITY", "starttls").strip().lower()
        self.username = os.getenv("TESTRO_SMTP_USERNAME", "")
        self.password = os.getenv("TESTRO_SMTP_PASSWORD", "")
        default_port = 465 if self.security == "ssl" else 587
        self.port = int(os.getenv("TESTRO_SMTP_PORT") or default_port)
        if (not self.host or not self.sender or any(char.isspace() for char in self.sender)
                or "@" not in self.sender or self.security not in ("starttls", "ssl")
                or not 1 <= self.port <= 65535 or bool(self.username) != bool(self.password)):
            raise ValueError("Проверьте настройки SMTP.")

    def send_code(self, email: str, code: str):
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = email
        message["Subject"] = "Код подтверждения TESTRO"
        message.set_content(
            f"Ваш код подтверждения электронной почты TESTRO: {code}\n\n"
            "Код действует 5 минут. Если вы не регистрировались, проигнорируйте письмо."
        )
        context = ssl.create_default_context()
        if self.security == "ssl":
            connection = smtplib.SMTP_SSL(self.host, self.port, timeout=10, context=context)
        else:
            connection = smtplib.SMTP(self.host, self.port, timeout=10)
        with connection as smtp:
            if self.security == "starttls":
                smtp.starttls(context=context)
            if self.username:
                smtp.login(self.username, self.password)
            smtp.send_message(message)
