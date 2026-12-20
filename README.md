# ShelfSpace

ShelfSpace is a small library lending service built in Python. Week 1 provides the domain model, in-memory repositories, and core lending rules. Week 2 extends that foundation with a FastAPI REST API and relevance-ranked book search, while keeping business logic in the service layer.

## Architecture

The project is intentionally split into layers:

1. **Domain models (`models.py`)**  
   Dataclasses for core entities: `Book`, `Copy`, `Loan`, and `BookSearchResult` (used by search).

2. **Repositories (`store.py`)**  
   In-memory storage (`BookRepository`, `CopyRepository`, `LoanRepository`) using dictionaries. Repositories store and retrieve data only; they do not enforce business rules.

3. **Business logic (`library_service.py`)**  
   `LibraryService` owns lending/search rules: checkout, return, loan lookup, book listing, and relevance-ranked search. It depends on repository protocol interfaces (dependency injection), so it stays independent of FastAPI/HTTP.

4. **API layer (`main.py`)**  
   FastAPI app that validates requests, translates service calls to HTTP responses, and maps domain errors to HTTP status codes. HTTP concerns (`HTTPException`, status codes, request/response schemas) stay here, not in the service.

5. **Sample data (`sample_data.py`)**  
   Seeds the in-memory catalog with varied books/copies for local API use. Seeding is separate from business logic and is skipped when repositories already contain data (to avoid duplicate records on repeated initialization).

## Requirements

- Python 3.10+ (tested with Python 3.15 in this workspace)
- pip

## Setup (Windows PowerShell)

```powershell
cd C:\ShelfSpace
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

## Run the API

```powershell
python -m uvicorn main:app --reload
```

The API starts with sample catalog data loaded.

- API root/docs: `http://127.0.0.1:8000/docs`
- OpenAPI JSON: `http://127.0.0.1:8000/openapi.json`

## API Endpoints

| Method | Path | Description | Success | Error cases |
|---|---|---|---:|---|
| `GET` | `/books` | List catalog books | `200` | - |
| `GET` | `/books/search?q=<query>` | Relevance-ranked book search | `200` | Empty/whitespace query returns `[]` |
| `POST` | `/checkout` | Checkout an available copy by ISBN | `201` | `400` invalid body, `404` unknown ISBN, `409` no available copies |
| `POST` | `/return/{loan_id}` | Return a borrowed copy | `200` | `404` unknown loan, `409` already returned |
| `GET` | `/loans/{loan_id}` | Get loan details | `200` | `404` unknown loan |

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

### Search response item (example)

```json
{
  "title": "Clean Code",
  "author": "Robert C. Martin",
  "isbn": "978-0132350884",
  "score": 15
}
```

## Example Requests (PowerShell)

```powershell
# List books
Invoke-RestMethod -Method Get http://127.0.0.1:8000/books

# Search (relevance-ranked)
Invoke-RestMethod -Method Get "http://127.0.0.1:8000/books/search?q=clean%20code"

# Checkout
$body = @{ isbn = "978-0132350884"; borrower_name = "Alice" } | ConvertTo-Json
Invoke-RestMethod -Method Post http://127.0.0.1:8000/checkout -ContentType "application/json" -Body $body

# Get loan (replace LOAN_ID)
Invoke-RestMethod -Method Get http://127.0.0.1:8000/loans/LOAN_ID

# Return loan (replace LOAN_ID)
Invoke-RestMethod -Method Post http://127.0.0.1:8000/return/LOAN_ID
```

## Example Requests (curl)

```bash
curl http://127.0.0.1:8000/books
curl "http://127.0.0.1:8000/books/search?q=python"
curl -X POST http://127.0.0.1:8000/checkout -H "Content-Type: application/json" -d "{\"isbn\":\"978-0132350884\",\"borrower_name\":\"Alice\"}"
curl http://127.0.0.1:8000/loans/LOAN_ID
curl -X POST http://127.0.0.1:8000/return/LOAN_ID
```

## Search Scoring

`LibraryService.search_books(query)` applies case-insensitive substring matching and returns at most 10 results, sorted by score descending (ties broken deterministically by title/ISBN).

Scoring:
- `+10` for an exact title match
- `+5` when the title contains the query
- `+3` when the author contains the query

Example for query `clean code`:
- `Clean Code` (title exact + title contains) = `15`
- `The Clean Coder` (title contains "clean") = `5` (and also contains "code"? no, query is the full normalized string "clean code"; title contains check is substring of the full query)
- `Clean Architecture` (title contains "clean") = `5`

The service also ignores empty/whitespace queries, skips duplicate ISBNs, and keeps HTTP concerns out of the service layer.

## Sample Data

`sample_data.py` loads 22 varied books (with overlapping words such as "Clean", "Python", "Design", "Learning", and author name "Martin") and one or two copies per title. This supports:
- exact title matches (e.g. `Clean Code`)
- partial title matches (e.g. `clean`)
- author matches (e.g. `martin`)
- common-word queries returning multiple results (e.g. `python`)
- >10 matches for limit testing (API tests seed their own data for isolation)

## Running Tests

Run Week 1 unit tests only:

```powershell
python -m pytest -v tests/test_library_service.py
```

Run Week 2 API tests only:

```powershell
python -m pytest -v tests/api/test_api.py
```

Run the full test suite:

```powershell
python -m pytest -v
```

## Notes

- Data is in-memory only (no database).
- Existing Week 1 checkout/return behavior is preserved.
- The API returns `404` for unknown ISBN checkout (service distinguishes missing book via `BookNotFoundError`) and `409` for no available copies / already-returned loans.
