FROM python:3.12-slim-trixie AS base
RUN apt-get update && apt-get upgrade -y --with-new-pkgs --no-install-recommends && rm -rf /var/lib/apt/lists/*

FROM base AS dependencies

# Set working directory
WORKDIR /app

# Install system dependencies
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    && rm -rf /var/lib/apt/lists/*

# Install Poetry
RUN curl -sSL https://install.python-poetry.org | python3 - && \
    ln -s /root/.local/bin/poetry /usr/local/bin/poetry

# Copy dependency files first (Docker layer caching)
COPY pyproject.toml poetry.lock ./

# Install dependencies only (no dev dependencies in production)
RUN python -m pip install --no-cache-dir "pip==26.3" && \
    poetry config virtualenvs.create false && \
    poetry install --only main --no-interaction --no-ansi && \
    python -m pip check && python -m pip uninstall --yes pip

FROM base
WORKDIR /app

# Copy runtime packages and entry points. Poetry and curl remain in the build stage.
RUN python -m pip uninstall --yes pip && rm -rf /usr/local/lib/python3.12/ensurepip/_bundled
COPY --from=dependencies /usr/local/lib/python3.12/site-packages/ /usr/local/lib/python3.12/site-packages/
COPY --from=dependencies /usr/local/bin/alembic /usr/local/bin/uvicorn /usr/local/bin/

# Copy application code
COPY --from=resilience shop_resilience.py ./shop_resilience.py
COPY --from=api_docs shop_api_docs.py ./shop_api_docs.py
COPY app ./app
ENV UVICORN_TIMEOUT_GRACEFUL_SHUTDOWN=20
COPY alembic ./alembic
COPY alembic.ini .

# Create non-root user for security
RUN adduser --disabled-password --gecos "" appuser
USER appuser

# Expose port
EXPOSE 8001

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8001/health', timeout=3)"

# Run the application
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8001"]
