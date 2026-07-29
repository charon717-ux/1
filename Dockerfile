FROM python:3.12.7-slim-bookworm AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1
WORKDIR /build

COPY pyproject.toml README.md ./
COPY app ./app
RUN python -m pip install --prefix=/install .

FROM python:3.12.7-slim-bookworm AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/home/appuser/.local/bin:${PATH}"
WORKDIR /app

RUN groupadd --system appgroup \
    && useradd --system --gid appgroup --home-dir /home/appuser appuser \
    && mkdir -p /app/artifacts/evaluation \
    && chown -R appuser:appgroup /app/artifacts

COPY --from=builder /install /usr/local
COPY --chown=appuser:appgroup alembic.ini ./
COPY --chown=appuser:appgroup app ./app
COPY --chown=appuser:appgroup data ./data

USER appuser
EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
