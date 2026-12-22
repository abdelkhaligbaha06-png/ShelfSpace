from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from errors import BookNotFoundError, LoanNotFoundError, NoCopyAvailableError
from library_service import LibraryService
from models import Book, Copy
from sqlite_store import SqliteBookRepository, SqliteCopyRepository, SqliteLoanRepository


def make_sqlite_service(db_path: Path) -> tuple[LibraryService, SqliteBookRepository, SqliteCopyRepository, SqliteLoanRepository]:
    from db import initialize_database
    from sqlite_store import SqliteCheckoutStore

    initialize_database(str(db_path))
    book_repo = SqliteBookRepository(str(db_path))
    copy_repo = SqliteCopyRepository(str(db_path))
    loan_repo = SqliteLoanRepository(str(db_path))
    service = LibraryService(
        book_repo,
        copy_repo,
        loan_repo,
        atomic_store=SqliteCheckoutStore(str(db_path)),
    )
    return service, book_repo, copy_repo, loan_repo


def seed_one_book(book_repo: SqliteBookRepository, copy_repo: SqliteCopyRepository, copies: int = 1) -> None:
    book = Book(title="Clean Code", author="Robert C. Martin", isbn="978-0132350884")
    book_repo.add(book)
    for i in range(copies):
        copy_repo.add(Copy(copy_id=f"copy-{i+1}", book=book, is_available=True))


def test_sqlite_persistence_across_service_recreation(tmp_path: Path) -> None:
    db_path = tmp_path / "library.db"
    service, book_repo, copy_repo, _ = make_sqlite_service(db_path)
    seed_one_book(book_repo, copy_repo, copies=1)

    loan = service.checkout("978-0132350884", "Alice", checkout_date=date(2026, 1, 1))

    # Recreate service/repos against same DB file
    service2, _, copy_repo2, loan_repo2 = make_sqlite_service(db_path)
    persisted_loan = service2.get_loan(loan.loan_id)
    persisted_copy = copy_repo2.get("copy-1")

    assert persisted_loan.borrower_name == "Alice"
    assert persisted_loan.due_date == date(2026, 1, 15)
    assert persisted_loan.returned is False
    assert persisted_copy is not None
    assert persisted_copy.is_available is False
    assert loan_repo2.get(loan.loan_id) is not None


def test_sqlite_checkout_and_return_persist_state(tmp_path: Path) -> None:
    db_path = tmp_path / "library.db"
    service, book_repo, copy_repo, _ = make_sqlite_service(db_path)
    seed_one_book(book_repo, copy_repo, copies=1)

    loan = service.checkout("978-0132350884", "Alice", checkout_date=date(2026, 1, 1))
    returned = service.return_copy(loan.loan_id)

    service2, _, copy_repo2, loan_repo2 = make_sqlite_service(db_path)
    persisted_loan = loan_repo2.get(loan.loan_id)
    persisted_copy = copy_repo2.get("copy-1")

    assert returned.returned is True
    assert persisted_loan is not None
    assert persisted_loan.returned is True
    assert persisted_copy is not None
    assert persisted_copy.is_available is True


def test_sqlite_sold_out_checkout_raises(tmp_path: Path) -> None:
    db_path = tmp_path / "library.db"
    service, book_repo, copy_repo, _ = make_sqlite_service(db_path)
    seed_one_book(book_repo, copy_repo, copies=1)

    service.checkout("978-0132350884", "Alice", checkout_date=date(2026, 1, 1))

    with pytest.raises(NoCopyAvailableError):
        service.checkout("978-0132350884", "Bob", checkout_date=date(2026, 1, 2))


def test_sqlite_unknown_isbn_and_loan_errors(tmp_path: Path) -> None:
    db_path = tmp_path / "library.db"
    service, _, _, _ = make_sqlite_service(db_path)

    with pytest.raises(BookNotFoundError):
        service.checkout("missing", "Alice")

    with pytest.raises(LoanNotFoundError):
        service.return_copy("missing-loan")
