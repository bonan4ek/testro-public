import os
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
DATABASE = Path(os.getenv("TESTRO_DB_PATH") or ROOT / "data" / "testro.sqlite3")


def read_public_origin():
    value = os.getenv("TESTRO_PUBLIC_ORIGIN", "").strip()
    if not value:
        return None
    parsed = urlsplit(value)
    if (parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username is not None
            or parsed.path not in ("", "/") or parsed.query or parsed.fragment
            or any(char.isspace() for char in value)):
        raise ValueError("TESTRO_PUBLIC_ORIGIN должен содержать только схему, хост и при необходимости порт.")
    port = parsed.port
    host = parsed.hostname
    if ":" in host:
        host = f"[{host}]"
    default_port = 443 if parsed.scheme == "https" else 80
    suffix = f":{port}" if port is not None and port != default_port else ""
    return f"{parsed.scheme}://{host}{suffix}"


PUBLIC_ORIGIN = read_public_origin()
secure_flag = os.getenv("TESTRO_SECURE_COOKIE", "")
if secure_flag not in ("", "0", "1"):
    raise ValueError("TESTRO_SECURE_COOKIE должен быть равен 0, 1 или пустому значению.")
public_https = bool(PUBLIC_ORIGIN and PUBLIC_ORIGIN.startswith("https://"))
if public_https and secure_flag == "0":
    raise ValueError("Для публичного HTTPS нельзя отключать Secure cookie.")
SECURE_COOKIE = public_https or secure_flag == "1"
