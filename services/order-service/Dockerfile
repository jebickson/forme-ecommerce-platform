FROM python:3.13-slim-trixie
RUN apt-get update && apt-get upgrade -y --with-new-pkgs --no-install-recommends && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu-core && rm -rf /var/lib/apt/lists/*

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

COPY requirements.txt ./
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install "pip==26.3" && \
    python -m pip install --no-compile -r requirements.txt && \
    python -m pip check && python -m pip uninstall --yes pip && \
    rm -rf /usr/local/lib/python3.12/ensurepip/_bundled

COPY --from=resilience shop_resilience.py ./shop_resilience.py
COPY --from=api_docs shop_api_docs.py ./shop_api_docs.py
COPY app ./app
ENV UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN=20
COPY alembic ./alembic
COPY alembic.ini .

RUN adduser --disabled-password --gecos "" appuser && \
    install -d -o appuser -g appuser /var/lib/jebicksonshop/invoices
USER appuser

EXPOSE 8004

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8004/health', timeout=3)"

CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8004"]
