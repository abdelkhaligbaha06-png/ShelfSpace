# DEPLOY.md

## Overview

ShelfSpace is a FastAPI application with two storage backends:
- **memory** (default): in-memory repositories, non-persistent, useful for local development/tests.
- **sqlite**: persistent SQLite storage with automatic schema initialization.

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `SHELFSPACE_STORAGE` | `memory` | Storage backend: `memory` or `sqlite`. |
| `SHELFSPACE_DB_PATH` | `shelfspace.db` | SQLite database file path (used when `SHELFSPACE_STORAGE=sqlite`). |
| `SHELFSPACE_SEARCH_CACHE_SIZE` | `128` | Max entries for the in-process LRU search cache (integer, >= 1). |

Example (PowerShell):

```powershell
$env:SHELFSPACE_STORAGE = "sqlite"
$env:SHELFSPACE_DB_PATH = "data/shelfspace.db"
$env:SHELFSPACE_SEARCH_CACHE_SIZE = "256"
```

## Database Initialization

- SQLite schema is created automatically on startup when `SHELFSPACE_STORAGE=sqlite`.
- The app creates the DB directory/path as needed and runs `CREATE TABLE IF NOT EXISTS` for `books`, `copies`, and `loans`.
- Foreign key enforcement is enabled per connection (`PRAGMA foreign_keys=ON`).
- Sample catalog data is seeded only when the database/catalog is empty (no duplicate seeding on restart).

## Install Dependencies

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Run Tests (CI / Local)

```bash
python -m pytest -v
```

GitHub Actions CI (`.github/workflows/ci.yml`) runs this same command on every push and pull request.

## Production Startup

Set environment variables, then start with Uvicorn (example):

```bash
export SHELFSPACE_STORAGE=sqlite
export SHELFSPACE_DB_PATH=/var/lib/shelfspace/shelfspace.db
export SHELFSPACE_SEARCH_CACHE_SIZE=256
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

Windows PowerShell equivalent:

```powershell
$env:SHELFSPACE_STORAGE = "sqlite"
$env:SHELFSPACE_DB_PATH = "C:\data\shelfspace.db"
$env:SHELFSPACE_SEARCH_CACHE_SIZE = "256"
python -m uvicorn main:app --host 0.0.0.0 --port 8000
```

For production, run behind a process manager/reverse proxy (systemd, NSSM, container orchestrator, etc.) and use a persistent writable path for `SHELFSPACE_DB_PATH`.

## Health Check Verification

The app exposes `GET /health`.

- In `memory` mode: reports storage backend and cache size; DB connectivity check is not required.
- In `sqlite` mode: performs a real lightweight SQLite connectivity check (`SELECT 1`).

Healthy example:

```bash
curl -i http://127.0.0.1:8000/health
```

Expected:
- HTTP `200` with JSON containing `"status":"ok"`, storage backend, database connectivity info, and cache `size`/`max_size`.
- If SQLite is unavailable, endpoint returns HTTP `503` with `"status":"degraded"`.
