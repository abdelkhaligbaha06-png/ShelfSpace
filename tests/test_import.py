from __future__ import annotations

from pathlib import Path

from db import initialize_database
from library_service import LibraryService
from models import Book
from sqlite_store import SqliteBookRepository, SqliteCopyRepository, SqliteLoanRepository
from store import BookRepository, CopyRepository, LoanRepository


def make_memory_service() -> tuple[LibraryService, BookRepository]:
    book_repo = BookRepository()
    copy_repo = CopyRepository()
    loan_repo = LoanRepository()
    return LibraryService(book_repo, copy_repo, loan_repo, search_cache_size=8), book_repo


def make_sqlite_service(tmp_path: Path) -> tuple[LibraryService, SqliteBookRepository]:
    db_path = tmp_path / "import.db"
    initialize_database(str(db_path))
    book_repo = SqliteBookRepository(str(db_path))
    copy_repo = SqliteCopyRepository(str(db_path))
    loan_repo = SqliteLoanRepository(str(db_path))
    return LibraryService(book_repo, copy_repo, loan_repo, search_cache_size=8), book_repo


def build_bulk_payload(*, existing_isbn: str) -> list[dict[str, str]]:
    # 520 records total:
    # - 1 existing ISBN
    # - 500 unique new ISBNs
    # - 19 deliberate duplicates of earlier payload ISBNs
    payload: list[dict[str, str]] = [
        {"title": "Existing Book", "author": "Existing Author", "isbn": existing_isbn}
    ]
    for i in range(500):
        payload.append(
            {
                "title": f"Bulk Python Book {i}",
                "author": f"Author {i % 25}",
                "isbn": f"bulk-isbn-{i:04d}",
            }
        )
    for i in range(19):
        payload.append(
            {
                "title": f"Duplicate Payload {i}",
                "author": "Dup Author",
                "isbn": f"bulk-isbn-{i:04d}",  # duplicates within payload
            }
        )
    return payload


def test_import_books_dedupes_payload_and_existing_memory() -> None:
    service, book_repo = make_memory_service()
    existing_isbn = "existing-isbn-1"
    book_repo.add(Book(title="Already There", author="Someone", isbn=existing_isbn))

    payload = build_bulk_payload(existing_isbn=existing_isbn)
    result = service.import_books(payload)

    assert result == {"added": 500, "skipped_duplicates": 20, "total": 520}
    assert len(book_repo.list()) == 501
    # Imported books are retrievable/searchable
    assert book_repo.get("bulk-isbn-0001") is not None
    search_results = service.search_books("Bulk Python Book 1")
    assert any(book.book.isbn == "bulk-isbn-0001" for book in search_results)


def test_import_books_dedupes_payload_and_existing_sqlite(tmp_path: Path) -> None:
    service, book_repo = make_sqlite_service(tmp_path)
    existing_isbn = "existing-isbn-1"
    book_repo.add(Book(title="Already There", author="Someone", isbn=existing_isbn))

    payload = build_bulk_payload(existing_isbn=existing_isbn)
    result = service.import_books(payload)

    assert len(payload) >= 500
    assert result == {"added": 500, "skipped_duplicates": 20, "total": 520}
    stored_books = book_repo.list()
    assert len(stored_books) == 501
    isbns = [book.isbn for book in stored_books]
    assert len(isbns) == len(set(isbns))
    assert book_repo.get("bulk-isbn-0499") is not None
    search_results = service.search_books("Bulk Python Book 499")
    assert any(book.book.isbn == "bulk-isbn-0499" for book in search_results)


def test_import_invalidates_cache_only_when_books_added(tmp_path: Path) -> None:
    service, book_repo = make_sqlite_service(tmp_path)
    calls = {"count": 0}
    original_list = book_repo.list

    def counted_list():
        calls["count"] += 1
        return original_list()

    book_repo.list = counted_list  # type: ignore[method-assign]

    service.search_books("bulk")
    service.search_books("bulk")
    assert calls["count"] == 1

    # No new books added -> cache remains valid
    service.import_books([{"title": "X", "author": "Y", "isbn": "new-isbn"}])
    service.import_books([{"title": "X", "author": "Y", "isbn": "new-isbn"}])  # duplicate only
    service.search_books("bulk")
    assert calls["count"] == 2  # one for first search miss, one after actual add
