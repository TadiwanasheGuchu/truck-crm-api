# syntax=docker/dockerfile:1
# ---------- build stage: compile wheels ----------
FROM python:3.13-slim AS builder

WORKDIR /build
COPY requirements.txt .
RUN pip wheel --no-cache-dir --wheel-dir /build/wheels -r requirements.txt

# ---------- runtime stage: slim, non-root ----------
FROM python:3.13-slim

RUN addgroup --system app && adduser --system --ingroup app app

WORKDIR /app
COPY --from=builder /build/wheels /wheels
COPY requirements.txt .
RUN pip install --no-cache-dir --no-index --find-links=/wheels -r requirements.txt \
    && rm -rf /wheels

COPY alembic.ini .
COPY alembic ./alembic
COPY app ./app

RUN mkdir -p /app/uploads && chown -R app:app /app
USER app

EXPOSE 8000
# migrations run as a release step (see docs/OPERATIONS.md), not at boot
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
