from __future__ import annotations

from datetime import date
from pathlib import Path

from library_service import LibraryService
from models import Book, Copy
from sqlite_store import SqliteBookRepository, SqliteCopyRepository, SqliteLoanRepository


def make_service(tmp_path: Path) -> tuple[LibraryService, SqliteBookRepository, SqliteCopyRepository]:
    from db import initialize_database
    from sqlite_store import SqliteCheckoutStore

    db_path = tmp_path / "cache.db"
    initialize_database(str(db_path))
    book_repo = SqliteBookRepository(str(db_path))
    copy_repo = SqliteCopyRepository(str(db_path))
    loan_repo = SqliteLoanRepository(str(db_path))
    service = LibraryService(
        book_repo,
        copy_repo,
        loan_repo,
        search_cache_size=2,
        atomic_store=SqliteCheckoutStore(str(db_path)),
    )
    return service, book_repo, copy_repo


def seed(book_repo: SqliteBookRepository, copy_repo: SqliteCopyRepository) -> None:
    books = [
        Book(title="Clean Code", author="Robert C. Martin", isbn="isbn-clean-code"),
        Book(title="The Clean Coder", author="Robert C. Martin", isbn="isbn-clean-coder"),
        Book(title="Python Crash Course", author="Eric Matthes", isbn="isbn-python"),
    ]
    for book in books:
        book_repo.add(book)
        copy_repo.add(Copy(copy_id=f"{book.isbn}-copy-1", book=book, is_available=True))


def test_repeated_search_avoids_additional_underlying_db_queries(tmp_path: Path) -> None:
    service, book_repo, copy_repo = make_service(tmp_path)
    seed(book_repo, copy_repo)

    calls = {"count": 0}
    original_list = book_repo.list

    def counted_list():
        calls["count"] += 1
        return original_list()

    book_repo.list = counted_list  # type: ignore[method-assign]

    first = service.search_books("clean")
    second = service.search_books("clean")

    assert [r.book.isbn for r in first] == [r.book.isbn for r in second]
    assert calls["count"] == 1


def test_cache_eviction_follows_lru_behavior(tmp_path: Path) -> None:
    service, book_repo, copy_repo = make_service(tmp_path)
    seed(book_repo, copy_repo)

    calls = {"count": 0}
    original_list = book_repo.list

    def counted_list():
        calls["count"] += 1
        return original_list()

    book_repo.list = counted_list  # type: ignore[method-assign]

    service.search_books("clean")    # miss, cache: [clean]
    service.search_books("python")   # miss, cache: [clean, python]
    service.search_books("clean")    # hit, cache: [python, clean]
    service.search_books("coder")    # miss, evicts python, cache: [clean, coder]
    service.search_books("python")   # miss again because evicted

    assert calls["count"] == 4


def test_checkout_invalidates_cached_search_results(tmp_path: Path) -> None:
    service, book_repo, copy_repo = make_service(tmp_path)
    seed(book_repo, copy_repo)

    calls = {"count": 0}
    original_list = book_repo.list

    def counted_list():
        calls["count"] += 1
        return original_list()

    book_repo.list = counted_list  # type: ignore[method-assign]

    service.search_books("clean")
    service.search_books("clean")
    assert calls["count"] == 1

    # checkout mutates availability; search cache should be invalidated
    service.checkout("isbn-clean-code", "Alice", checkout_date=date(2026, 1, 1))
    service.search_books("clean")

    assert calls["count"] == 2
