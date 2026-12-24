FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY backend/pyproject.toml backend/requirements.lock ./
RUN pip install -r requirements.lock
COPY backend/app ./app
RUN pip install --no-deps .
COPY backend/alembic.ini ./
COPY backend/migrations ./migrations
RUN useradd --create-home documind \
    && mkdir -p /app/data/exports \
    && chown -R documind:documind /app/data

FROM base AS test
COPY backend/requirements-test.lock ./
RUN pip install -r requirements-test.lock
COPY tests ./tests
USER documind
CMD ["pytest", "-v", "-p", "no:cacheprovider", "tests"]

FROM base AS runtime
USER documind
EXPOSE 8000
CMD ["uvicorn", "app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
