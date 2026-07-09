# Phase 1 — Foundation & Tooling

> **Status:** ✅ Complete (2026-07-09)
> **Depends on:** —
> **Scope:** Small (1–2 days)

## Goal

Turn the prototype into a maintainable project: version control, real migrations,
typed configuration, tests, and consistent error handling — before any new features
are built on top.

## Tasks

### Version control
- [x] `git init`, create `.gitignore` (venv/, `__pycache__/`, `.env`, `*.pyc`, `.pytest_cache/`)
- [x] Add `.env.example` with placeholder values (never commit the real `.env`)
- [x] First commit of the current working state

### Dependencies & config
- [x] Re-save `requirements.txt` as UTF-8 (it is currently UTF-16 from PowerShell `pip freeze >`,
      which breaks `pip install -r` on Linux/CI)
- [x] Add `pydantic-settings`; create `app/core/config.py` with a `Settings` class
      (`DATABASE_URL`, `SECRET_KEY`, `ENV`, token lifetimes) — stop calling `os.getenv` directly
- [x] Split requirements: `requirements.txt` (runtime) and `requirements-dev.txt` (pytest, ruff)

### Database migrations
- [x] `alembic init alembic` (already installed, never initialized)
- [x] Point `alembic/env.py` at `Base.metadata` and the settings `DATABASE_URL`
- [x] Generate the initial migration from existing models
- [x] Remove `Base.metadata.create_all(bind=engine)` from `app/main.py` — schema changes go
      through migrations only from now on

### App structure & quality
- [x] Add `app/api` versioning: mount all routers under `/api/v1`
- [x] Global exception handlers: consistent JSON error shape
      (`{"detail": ..., "code": ...}`) for `HTTPException`, validation errors, and 500s
- [x] Structured logging setup (uvicorn access log + app logger)
- [x] CORS middleware (configurable origins from settings)
- [x] Add `ruff` (lint + format) with a config in `pyproject.toml`

### Testing
- [x] `pytest` + `httpx` with FastAPI `TestClient`
- [x] Test database strategy: separate `truck_crm_test` DB (or SQLite in-memory for unit tests),
      fixture that creates/drops tables per session and overrides `get_db`
- [x] Smoke tests: `/health`, create+get for one entity — proves the harness works

## Acceptance criteria

- [x] Fresh clone + `pip install -r requirements.txt` + `alembic upgrade head` + `uvicorn app.main:app` works on a clean machine
- [x] `pytest` passes; `ruff check .` is clean
- [x] No secrets in the repo; `.env.example` documents every required variable
