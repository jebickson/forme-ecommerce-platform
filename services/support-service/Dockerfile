FROM python:3.12-slim
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
COPY requirements.txt .
RUN python -m pip install --no-cache-dir "pip==26.3" && \
    python -m pip install --no-cache-dir -r requirements.txt && adduser --disabled-password --gecos "" appuser && mkdir -p /var/lib/jebicksonshop/support && chown -R appuser:appuser /app /var/lib/jebicksonshop
COPY --chown=appuser:appuser app ./app
COPY --chown=appuser:appuser alembic ./alembic
COPY alembic.ini .
USER appuser
EXPOSE 8008
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8008/health', timeout=3)"
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8008 --ws-max-size 32768"]
