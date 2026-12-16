import os
import re
from ipaddress import ip_address
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
DATABASE = Path(os.getenv("TESTRO_DB_PATH") or ROOT / "data" / "testro.sqlite3")


def read_public_origin(require_https):
    value = os.getenv("TESTRO_PUBLIC_ORIGIN", "").strip()
    message = "Укажите корректный TESTRO_PUBLIC_ORIGIN, например https://testro.example.com."
    if not value:
        if require_https:
            raise ValueError(message)
        return None
    try:
        parsed = urlsplit(value)
        port = parsed.port
    except ValueError as error:
        raise ValueError(message) from error
    host = parsed.hostname
    if (parsed.scheme not in ("http", "https") or not host or parsed.username is not None
            or parsed.path not in ("", "/") or "?" in value or "#" in value
            or not value.isprintable() or any(char.isspace() for char in value)
            or parsed.netloc.endswith(":") or port == 0):
        raise ValueError(message)
    if require_https and parsed.scheme != "https":
        raise ValueError("За HTTPS-прокси TESTRO_PUBLIC_ORIGIN должен начинаться с https://.")

    # Не пропускаем шаблоны окружения, ошибочные имена и лишние части URL.
    if ":" in host or re.fullmatch(r"[0-9.]+", host):
        if ":" in host and not re.fullmatch(r"\[[0-9a-fA-F:.]+\](:[0-9]+)?", parsed.netloc):
            raise ValueError(message)
        try:
            address = ip_address(host)
        except ValueError as error:
            raise ValueError(message) from error
        if require_https and (address.is_loopback or address.is_unspecified):
            raise ValueError(message)
        host = f"[{address}]" if address.version == 6 else str(address)
    else:
        label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if require_https and (host == "localhost" or host.endswith(".localhost")):
            raise ValueError(message)
        if "[" in parsed.netloc or len(host) > 253 or not all(re.fullmatch(label, part) for part in host.split(".")):
            raise ValueError(message)
    default_port = 443 if parsed.scheme == "https" else 80
    suffix = f":{port}" if port is not None and port != default_port else ""
    return f"{parsed.scheme}://{host}{suffix}"


secure_flag = os.getenv("TESTRO_SECURE_COOKIE", "")
if secure_flag not in ("", "0", "1"):
    raise ValueError("TESTRO_SECURE_COOKIE должен быть равен 0, 1 или пустому значению.")
proxy_flag = os.getenv("TESTRO_HTTPS_PROXY", "0")
if proxy_flag not in ("0", "1"):
    raise ValueError("TESTRO_HTTPS_PROXY должен быть равен 0 или 1.")
# Railway завершает TLS перед контейнером. Для других прокси режим задаётся явно.
railway = any(os.getenv(key) for key in (
    "RAILWAY_PROJECT_ID", "RAILWAY_ENVIRONMENT_ID", "RAILWAY_SERVICE_ID", "RAILWAY_PUBLIC_DOMAIN"
))
PUBLIC_ORIGIN = read_public_origin(railway or proxy_flag == "1" or secure_flag == "1")
public_https = bool(PUBLIC_ORIGIN and PUBLIC_ORIGIN.startswith("https://"))
if public_https and secure_flag == "0":
    raise ValueError("Для публичного HTTPS нельзя отключать Secure cookie.")
SECURE_COOKIE = public_https or secure_flag == "1"
