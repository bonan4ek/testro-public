import os
import stat
import sys
from pathlib import Path


DATA_DIR = Path("/app/data")
APP_UID = 10001
APP_GID = 10001


def prepare_database(database):
    # Ограничиваем операции с правами root каталогом тома и файлами SQLite.
    if database.parent != DATA_DIR or database.name in ("", ".", ".."):
        raise ValueError("TESTRO_DB_PATH должен указывать на файл в /app/data.")

    directory = os.open(DATA_DIR, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for suffix in ("", "-journal", "-wal", "-shm"):
            filename = database.name + suffix
            try:
                file = os.open(filename, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            except FileNotFoundError:
                continue
            try:
                info = os.fstat(file)
                if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
                    raise ValueError(f"Ожидался обычный файл SQLite без ссылок: {filename}.")
                os.fchown(file, APP_UID, APP_GID)
                os.fchmod(file, 0o600)
            finally:
                os.close(file)

        os.fchown(directory, APP_UID, APP_GID)
        os.fchmod(directory, 0o750)
    finally:
        os.close(directory)


def main():
    database = Path(os.getenv("TESTRO_DB_PATH") or DATA_DIR / "testro.sqlite3")
    if database.parent != DATA_DIR or database.name in ("", ".", ".."):
        raise ValueError("TESTRO_DB_PATH должен указывать на файл в /app/data.")
    if os.getenv("RAILWAY_ENVIRONMENT_ID") and os.getenv("RAILWAY_VOLUME_MOUNT_PATH") != str(DATA_DIR):
        raise ValueError("В Railway подключите том к /app/data и укажите файл SQLite внутри него.")

    if os.geteuid() == 0:
        prepare_database(database)
        # Uvicorn заменяет этот процесс после полного сброса прав root.
        os.setgroups([])
        os.setgid(APP_GID)
        os.setuid(APP_UID)

    port = os.environ.get("PORT", "8000")
    os.execv(sys.executable, [sys.executable, "-m", "uvicorn", "server.app:app", "--host", "0.0.0.0", "--port", port])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as error:
        sys.exit(f"TESTRO: ошибка запуска контейнера: {error}")
