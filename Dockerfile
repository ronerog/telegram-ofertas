# syntax=docker/dockerfile:1

# ---------------------------------------------------------------- dependencias
FROM python:3.12-slim AS deps

ENV PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app
COPY requirements.txt .
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install -r requirements.txt

# ---------------------------------------------------------------- imagem final
FROM python:3.12-slim

LABEL org.opencontainers.image.title="telegram-ofertas" \
      org.opencontainers.image.description="Monitor de ofertas do Telegram com busca aproximada" \
      org.opencontainers.image.source="https://github.com/ronerog/telegram-ofertas" \
      org.opencontainers.image.licenses="MIT"

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080 \
    DB_PATH=/app/data/ofertas.db

# Usuario sem privilegios: o processo nunca roda como root.
RUN useradd --create-home --uid 10001 app

WORKDIR /app
COPY --from=deps /opt/venv /opt/venv
COPY main.py ./
COPY ofertas ./ofertas
COPY scripts/gerar_sessao.py ./scripts/
RUN mkdir -p /app/data && chown app:app /app/data

USER app
VOLUME ["/app/data"]
EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ[\"PORT\"]}/static/favicon.svg', timeout=4)"

CMD ["python", "main.py"]
