FROM python:3.12-slim AS dependencies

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
    poetry install --only main --no-interaction --no-ansi

FROM python:3.12-slim
WORKDIR /app

# Copy runtime packages and entry points. Poetry and curl remain in the build stage.
RUN python -m pip uninstall --yes pip
COPY --from=dependencies /usr/local/lib/python3.12/site-packages/ /usr/local/lib/python3.12/site-packages/
COPY --from=dependencies /usr/local/bin/alembic /usr/local/bin/uvicorn /usr/local/bin/pip /usr/local/bin/pip3 /usr/local/bin/pip3.12 /usr/local/bin/

# Copy application code
COPY app ./app
COPY alembic ./alembic
COPY alembic.ini .

# Create non-root user for security
RUN adduser --disabled-password --gecos "" appuser && \
    chown -R appuser:appuser /app
USER appuser

# Expose port
EXPOSE 8001

# Health check
HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8001/health', timeout=3)"

# Run the application
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port 8001"]
