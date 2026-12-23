# ShelfSpace

ShelfSpace is a small library lending service built in Python. Week 1 provides the domain model and in-memory lending rules, Week 2 adds a FastAPI REST API and relevance-ranked search, and Week 3 adds SQLite persistence, LRU search caching, and atomic checkout protection.

## Architecture

The project is intentionally split into layers:

1. **Domain models (`models.py`)**  
   Dataclasses for core entities: `Book`, `Copy`, `Loan`, and `BookSearchResult`.

2. **In-memory repositories (`store.py`)**  
   Dict-backed `BookRepository`, `CopyRepository`, `LoanRepository` used by unit tests and the default in-memory mode.

3. **SQLite persistence (`db.py`, `sqlite_store.py`)**  
   `db.py` creates/configures SQLite connections and initializes schema (`books`, `copies`, `loans`) with foreign keys and constraints. `sqlite_store.py` provides `SqliteBookRepository`, `SqliteCopyRepository`, `SqliteLoanRepository`, and `SqliteCheckoutStore` for atomic checkout/return operations.

4. **Business logic (`library_service.py`)**  
   `LibraryService` owns checkout/return/search rules. It depends on repository interfaces (and an optional atomic store capability) so business rules stay independent of HTTP and concrete storage. It also owns LRU cache invalidation for search results.

5. **Caching (`cache.py`)**  
   `LRUCache` uses `collections.OrderedDict` for O(1)-style get/set + eviction order and stores deep-copied values for safe returns.

6. **API layer (`main.py`)**  
   FastAPI app handles validation/serialization and maps domain errors to HTTP responses.

7. **Composition/config (`sample_data.py`)**  
   Builds the service based on environment config and seeds sample data only when the selected storage is empty.

## Requirements

- Python 3.10+ (tested with Python 3.15 in this workspace)
- pip
- SQLite (Python built-in `sqlite3`, no extra package)

## Setup (Windows PowerShell)

```powershell
cd C:\ShelfSpace
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Storage Configuration

ShelfSpace supports two backends (default is in-memory):

- `SHELFSPACE_STORAGE=memory` (default)
- `SHELFSPACE_STORAGE=sqlite`
- `SHELFSPACE_DB_PATH=shelfspace.db` (SQLite file path; used when storage is `sqlite`)
- `SHELFSPACE_SEARCH_CACHE_SIZE=128` (LRU cache max entries, default `128`)

Examples:

```powershell
# In-memory (default)
$env:SHELFSPACE_STORAGE = "memory"
python -m uvicorn main:app --reload

# SQLite persistent backend
$env:SHELFSPACE_STORAGE = "sqlite"
$env:SHELFSPACE_DB_PATH = "shelfspace.db"
$env:SHELFSPACE_SEARCH_CACHE_SIZE = "256"
python -m uvicorn main:app --reload
```

Notes:
- SQLite schema is created automatically on startup.
- Sample data is seeded only when the database/catalog is empty (no duplicate seeding on restart).
- Existing tests still inject in-memory repositories directly.

## Run the API

```powershell
python -m uvicorn main:app --reload
```

- Docs: `http://127.0.0.1:8000/docs`
- OpenAPI: `http://127.0.0.1:8000/openapi.json`

## API Endpoints

| Method | Path | Description | Success | Error cases |
|---|---|---|---:|---|
| `GET` | `/books` | List catalog books | `200` | - |
| `POST` | `/books/import` | Bulk import books (set-based ISBN dedupe) | `201` | `400` invalid body |
| `GET` | `/books/search?q=<query>` | Relevance-ranked book search (cached) | `200` | Empty/whitespace query returns `[]` |
| `POST` | `/checkout` | Checkout an available copy by ISBN | `201` | `400` invalid body, `404` unknown ISBN, `409` no available copies |
| `POST` | `/return/{loan_id}` | Return a borrowed copy | `200` | `404` unknown loan, `409` already returned |
| `GET` | `/loans/{loan_id}` | Get loan details | `200` | `404` unknown loan |
| `GET` | `/health` | Health check (storage, DB connectivity, cache size) | `200` | `503` when SQLite DB is unavailable |

## Request/Response Examples

### Checkout request body

```json
{
  "isbn": "978-0132350884",
  "borrower_name": "Alice"
}
```

### Checkout success response (example)

```json
{
  "loan_id": "2d4f...",
  "borrower_name": "Alice",
  "due_date": "2026-04-02",
  "returned": false,
  "copy_id": "978-0132350884-copy-1",
  "book": {
    "title": "Clean Code",
    "author": "Robert C. Martin",
    "isbn": "978-0132350884"
  }
}
```

## Bulk Import (Week 4)

`POST /books/import` accepts:

```json
{
  "books": [
    {"title": "Clean Code", "author": "Robert C. Martin", "isbn": "978-0132350884"}
  ]
}
```

Response:

```json
{
  "added": 1,
  "skipped_duplicates": 0,
  "total": 1
}
```

Import behavior:
- Business logic is in `LibraryService.import_books()` (API only validates/maps).
- Uses a set of seen ISBNs for efficient deduplication.
- Dedupes repeated ISBNs inside the payload and ISBNs already present in storage.
- Each unique new ISBN is added once.
- Works with both memory and SQLite backends.
- Search cache is invalidated only when at least one book is actually added.

## Search Scoring and LRU Cache

`LibraryService.search_books(query, limit=10)`:
- Normalizes query (`strip().lower()`), returns `[]` for empty/whitespace.
- Case-insensitive substring matching over title/author; dedupes by ISBN.
- Scoring: `+10` exact title match, `+5` title contains query, `+3` author contains query.
- Ordering: score descending (`sorted(..., reverse=True)`) with deterministic title/ISBN tie handling.
- Returns at most 10 results by default.

LRU cache behavior:
- Cache key is `(normalized_query, limit)`.
- Backed by `collections.OrderedDict` (LRU eviction when max size exceeded).
- Max size is configurable via `SHELFSPACE_SEARCH_CACHE_SIZE` (default `128`).
- Cache is invalidated after successful checkout, successful return, and successful bulk imports that add books.
- Cached values are copied on get/set to prevent callers from mutating cached entries.

## SQLite Persistence and Concurrency Protection

SQLite schema (auto-created):
- `books(isbn PK, title, author)`
- `copies(copy_id PK, isbn FK -> books.isbn, is_available CHECK 0/1)`
- `loans(loan_id PK, copy_id FK -> copies.copy_id, borrower_name, due_date TEXT ISO-8601, returned CHECK 0/1)`

Atomic checkout (SQLite mode):
- Checkout uses a storage-level atomic operation in `SqliteCheckoutStore.checkout_atomic()`.
- It opens a SQLite connection, executes `BEGIN IMMEDIATE`, then:
  1. verifies the book exists,
  2. selects one available copy (`LIMIT 1`) for the ISBN,
  3. marks the copy unavailable,
  4. inserts the loan row,
  5. commits.
- If no copy is available, it rolls back and raises `NoCopyAvailableError` (same domain error used by the service/API).
- `BEGIN IMMEDIATE` takes a write lock up front, preventing two concurrent checkout transactions from both claiming the last copy.

Atomic return (SQLite mode):
- `return_atomic()` also runs in a transaction (`BEGIN IMMEDIATE`) to validate loan state, mark loan returned, and mark copy available consistently.

## Structured Logging and Health

- FastAPI middleware logs each request with `method`, `path`, `status`, and `duration_ms` using Python `logging` (no `print()`).
- `GET /health` returns app health, storage backend, DB connectivity, and cache `size`/`max_size`.
- In SQLite mode, `/health` performs a real lightweight DB check (`SELECT 1`); it returns `503` when unavailable.

## Running Tests

Run Week 1 unit tests only:

```powershell
python -m pytest -v tests/test_library_service.py
```

Run Week 2 API tests only:

```powershell
python -m pytest -v tests/api/test_api.py
```

Run Week 3 tests only:

```powershell
python -m pytest -v tests/test_sqlite_persistence.py tests/test_cache.py tests/test_concurrency.py
```

Run Week 4 tests only:

```powershell
python -m pytest -v tests/test_import.py tests/api/test_import_and_health.py
```

Run the full test suite:

```powershell
python -m pytest -v
```

## CI and Deployment

- GitHub Actions workflow: `.github/workflows/ci.yml` (runs on every push and pull request; installs `requirements.txt`; runs `python -m pytest -v`).
- Deployment and operations guide: `DEPLOY.md`.

## Notes / Limitations

- In-memory mode remains supported and is the default.
- The concurrency test proves SQLite atomic checkout prevents double-checkout for the last copy (one success, one `NoCopyAvailableError`).
- FastAPI `TestClient` currently emits a Starlette deprecation warning on this dependency set; tests still pass.
- No Git actions were performed.