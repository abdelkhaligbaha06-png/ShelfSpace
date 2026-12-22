from __future__ import annotations

import threading
from pathlib import Path

from db import initialize_database
from errors import NoCopyAvailableError
from library_service import LibraryService
from models import Book, Copy
from sqlite_store import SqliteBookRepository, SqliteCopyRepository, SqliteLoanRepository


def make_service(db_path: Path) -> LibraryService:
    from sqlite_store import SqliteCheckoutStore

    initialize_database(str(db_path))
    return LibraryService(
        SqliteBookRepository(str(db_path)),
        SqliteCopyRepository(str(db_path)),
        SqliteLoanRepository(str(db_path)),
        atomic_store=SqliteCheckoutStore(str(db_path)),
    )


def seed_single_copy(db_path: Path) -> None:
    book_repo = SqliteBookRepository(str(db_path))
    copy_repo = SqliteCopyRepository(str(db_path))
    book = Book(title="Clean Code", author="Robert C. Martin", isbn="978-0132350884")
    book_repo.add(book)
    copy_repo.add(Copy(copy_id="copy-1", book=book, is_available=True))


def test_concurrent_checkout_only_one_succeeds_for_last_copy(tmp_path: Path) -> None:
    db_path = tmp_path / "concurrent.db"
    initialize_database(str(db_path))
    seed_single_copy(db_path)

    barrier = threading.Barrier(2)
    results: list[str] = []
    errors: list[Exception] = []
    lock = threading.Lock()

    def worker(name: str) -> None:
        service = make_service(db_path)
        try:
            barrier.wait(timeout=5)
            loan = service.checkout("978-0132350884", name)
            with lock:
                results.append(loan.loan_id)
        except Exception as exc:  # noqa: BLE001 - test records outcome
            with lock:
                errors.append(exc)

    t1 = threading.Thread(target=worker, args=("Alice",))
    t2 = threading.Thread(target=worker, args=("Bob",))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    assert len(results) == 1
    assert len(errors) == 1
    assert isinstance(errors[0], NoCopyAvailableError)

    # Verify final persisted state: single loan, copy unavailable.
    loan_repo = SqliteLoanRepository(str(db_path))
    copy_repo = SqliteCopyRepository(str(db_path))
    loans = loan_repo.list()
    copy = copy_repo.get("copy-1")
    assert len(loans) == 1
    assert copy is not None
    assert copy.is_available is False
