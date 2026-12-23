from __future__ import annotations

import logging
from pathlib import Path

from fastapi.testclient import TestClient

from db import initialize_database
from library_service import LibraryService
from main import create_app
from models import Book
from sqlite_store import SqliteBookRepository, SqliteCheckoutStore, SqliteCopyRepository, SqliteLoanRepository
from store import BookRepository, CopyRepository, LoanRepository


def make_memory_client() -> tuple[TestClient, BookRepository]:
    book_repo = BookRepository()
    copy_repo = CopyRepository()
    loan_repo = LoanRepository()
    service = LibraryService(book_repo, copy_repo, loan_repo, search_cache_size=16)
    app = create_app(service=service, storage="memory")
    return TestClient(app), book_repo


def make_sqlite_client(tmp_path: Path) -> tuple[TestClient, SqliteBookRepository]:
    db_path = tmp_path / "api.db"
    initialize_database(str(db_path))
    book_repo = SqliteBookRepository(str(db_path))
    copy_repo = SqliteCopyRepository(str(db_path))
    loan_repo = SqliteLoanRepository(str(db_path))
    service = LibraryService(
        book_repo,
        copy_repo,
        loan_repo,
        search_cache_size=16,
        atomic_store=SqliteCheckoutStore(str(db_path)),
    )
    app = create_app(service=service, storage="sqlite", db_path=str(db_path))
    return TestClient(app), book_repo


def build_payload(existing_isbn: str) -> list[dict[str, str]]:
    payload = [{"title": "Existing", "author": "Author", "isbn": existing_isbn}]
    for i in range(500):
        payload.append({"title": f"Bulk Python Book {i}", "author": f"Author {i}", "isbn": f"bulk-{i:04d}"})
    for i in range(20):
        payload.append({"title": f"Dup {i}", "author": "Author", "isbn": f"bulk-{i:04d}"})
    return payload


def test_import_endpoint_returns_counts_and_dedupes_memory() -> None:
    client, book_repo = make_memory_client()
    book_repo.add(Book(title="Existing", author="Author", isbn="existing-1"))

    response = client.post("/books/import", json={"books": build_payload("existing-1")})

    assert response.status_code == 201
    assert response.json() == {"added": 500, "skipped_duplicates": 21, "total": 521}

    # verify retrievable/searchable
    books = client.get("/books").json()
    assert any(book["isbn"] == "bulk-0123" for book in books)
    search = client.get("/books/search", params={"q": "Bulk Python Book 123"}).json()
    assert any(book["isbn"] == "bulk-0123" for book in search)


def test_import_endpoint_returns_counts_and_dedupes_sqlite(tmp_path: Path) -> None:
    client, book_repo = make_sqlite_client(tmp_path)
    book_repo.add(Book(title="Existing", author="Author", isbn="existing-1"))

    response = client.post("/books/import", json={"books": build_payload("existing-1")})

    assert response.status_code == 201
    assert response.json() == {"added": 500, "skipped_duplicates": 21, "total": 521}
    assert book_repo.get("bulk-0499") is not None


def test_import_endpoint_validation_error() -> None:
    client, _ = make_memory_client()

    response = client.post("/books/import", json={"books": [{"title": "Missing fields"}]})

    assert response.status_code == 400
    assert response.json()["detail"] == "Invalid request"


def test_health_endpoint_memory_reports_cache_size() -> None:
    client, book_repo = make_memory_client()
    book_repo.add(Book(title="Clean Code", author="Robert C. Martin", isbn="isbn-1"))
    client.get("/books/search", params={"q": "clean"})

    response = client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["storage"] == "memory"
    assert data["database"]["connected"] is True
    assert data["cache"]["size"] >= 1
    assert data["cache"]["max_size"] == 16


def test_health_endpoint_sqlite_reports_connectivity(tmp_path: Path) -> None:
    client, _ = make_sqlite_client(tmp_path)

    response = client.get("/health")

    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "ok"
    assert data["storage"] == "sqlite"
    assert data["database"]["connected"] is True
    assert data["database"]["path"].endswith("api.db")


def test_health_endpoint_sqlite_unavailable_returns_503(tmp_path: Path) -> None:
    client, _ = make_sqlite_client(tmp_path)
    # Point app at a directory path so sqlite connect fails.
    client.app.state.db_path = str(tmp_path)  # type: ignore[attr-defined]

    response = client.get("/health")

    assert response.status_code == 503
    data = response.json()
    assert data["status"] == "degraded"
    assert data["database"]["connected"] is False


def test_request_logging_middleware_logs_requests(caplog) -> None:
    client, _ = make_memory_client()

    with caplog.at_level(logging.INFO, logger="shelfspace"):
        response = client.get("/books")

    assert response.status_code == 200
    messages = [record.getMessage() for record in caplog.records]
    assert any("method=GET" in msg and "path=/books" in msg and "status=200" in msg and "duration_ms=" in msg for msg in messages)


def test_request_logging_middleware_logs_errors(caplog) -> None:
    client, _ = make_memory_client()

    with caplog.at_level(logging.INFO, logger="shelfspace"):
        response = client.get("/loans/missing")

    assert response.status_code == 404
    messages = [record.getMessage() for record in caplog.records]
    assert any("method=GET" in msg and "path=/loans/missing" in msg and "status=404" in msg for msg in messages)
