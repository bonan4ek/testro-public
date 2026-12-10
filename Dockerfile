FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000 \
    TESTRO_DB_PATH=/app/data/testro.sqlite3
WORKDIR /app

COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt \
    && groupadd --gid 10001 testro \
    && useradd --uid 10001 --gid 10001 --no-create-home testro \
    && install -d -m 0750 -o testro -g testro /app/data

COPY server/ ./server/
COPY css/ ./css/
COPY js/ ./js/
COPY images/ ./images/
COPY index.html catalog.html product.html order.html contacts.html register.html verify.html login.html profile.html ./

USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import os, urllib.request; urllib.request.urlopen('http://127.0.0.1:' + os.environ['PORT'] + '/healthz', timeout=3).close()"]

CMD ["python", "-m", "server.docker_start"]
