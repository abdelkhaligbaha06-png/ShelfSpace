from __future__ import annotations

from datetime import date

import pytest

from library_service import (
    LibraryService,
    LoanAlreadyReturnedError,
    LoanNotFoundError,
    NoCopyAvailableError,
)
from models import Book, Copy
from store import BookRepository, CopyRepository, LoanRepository


def make_service() -> tuple[LibraryService, BookRepository, CopyRepository, LoanRepository]:
    book_repo = BookRepository()
    copy_repo = CopyRepository()
    loan_repo = LoanRepository()
    service = LibraryService(book_repo, copy_repo, loan_repo)
    return service, book_repo, copy_repo, loan_repo


def seed_book_with_copies(
    book_repo: BookRepository,
    copy_repo: CopyRepository,
    *,
    title: str = "Clean Code",
    author: str = "Robert C. Martin",
    isbn: str = "978-0132350884",
    copy_ids: list[str] | None = None,
) -> Book:
    book = Book(title=title, author=author, isbn=isbn)
    book_repo.add(book)
    for copy_id in copy_ids or ["copy-1"]:
        copy_repo.add(Copy(copy_id=copy_id, book=book))
    return book


def test_successful_checkout() -> None:
    service, book_repo, copy_repo, loan_repo = make_service()
    seed_book_with_copies(book_repo, copy_repo, copy_ids=["copy-1"])

    loan = service.checkout("978-0132350884", "Alice", checkout_date=date(2026, 1, 1))

    assert loan.borrower_name == "Alice"
    assert loan.copy.copy_id == "copy-1"
    assert loan.returned is False
    assert loan.copy.is_available is False
    assert loan_repo.get(loan.loan_id) == loan
    assert len(loan_repo.list()) == 1


def test_checkout_when_no_copies_available() -> None:
    service, book_repo, copy_repo, _ = make_service()
    seed_book_with_copies(book_repo, copy_repo, copy_ids=["copy-1"])
    service.checkout("978-0132350884", "Alice", checkout_date=date(2026, 1, 1))

    with pytest.raises(NoCopyAvailableError, match="No available copies"):
        service.checkout("978-0132350884", "Bob", checkout_date=date(2026, 1, 2))


def test_checkout_when_isbn_does_not_exist() -> None:
    service, _, _, _ = make_service()

    with pytest.raises(NoCopyAvailableError, match="No book found for ISBN"):
        service.checkout("missing-isbn", "Alice", checkout_date=date(2026, 1, 1))


def test_due_date_is_exactly_14_days_after_checkout() -> None:
    service, book_repo, copy_repo, _ = make_service()
    seed_book_with_copies(book_repo, copy_repo)

    loan = service.checkout("978-0132350884", "Alice", checkout_date=date(2026, 3, 1))

    assert loan.due_date == date(2026, 3, 15)


def test_successful_return() -> None:
    service, book_repo, copy_repo, _ = make_service()
    seed_book_with_copies(book_repo, copy_repo, copy_ids=["copy-1"])
    loan = service.checkout("978-0132350884", "Alice", checkout_date=date(2026, 1, 1))

    returned_loan = service.return_copy(loan.loan_id)

    assert returned_loan.loan_id == loan.loan_id
    assert returned_loan.returned is True
    assert returned_loan.copy.is_available is True


def test_returning_already_returned_loan_raises() -> None:
    service, book_repo, copy_repo, _ = make_service()
    seed_book_with_copies(book_repo, copy_repo)
    loan = service.checkout("978-0132350884", "Alice", checkout_date=date(2026, 1, 1))
    service.return_copy(loan.loan_id)

    with pytest.raises(LoanAlreadyReturnedError, match="already been returned"):
        service.return_copy(loan.loan_id)


def test_returning_nonexistent_loan_raises() -> None:
    service, _, _, _ = make_service()

    with pytest.raises(LoanNotFoundError, match="was not found"):
        service.return_copy("missing-loan")


def test_returned_copy_becomes_available_for_another_borrower() -> None:
    service, book_repo, copy_repo, _ = make_service()
    seed_book_with_copies(book_repo, copy_repo, copy_ids=["copy-1"])
    first_loan = service.checkout("978-0132350884", "Alice", checkout_date=date(2026, 1, 1))

    service.return_copy(first_loan.loan_id)
    second_loan = service.checkout("978-0132350884", "Bob", checkout_date=date(2026, 1, 20))

    assert second_loan.borrower_name == "Bob"
    assert second_loan.copy.copy_id == "copy-1"
    assert second_loan.loan_id != first_loan.loan_id
    assert second_loan.copy.is_available is False


def test_service_works_with_repository_interfaces() -> None:
    """LibraryService should work with any objects matching the repository protocols."""

    class FakeBookRepo:
        def __init__(self) -> None:
            self._book = Book(title="DDD", author="Eric Evans", isbn="isbn-1")

        def get(self, isbn: str):
            return self._book if isbn == "isbn-1" else None

    class FakeCopyRepo:
        def __init__(self) -> None:
            self._copies = [Copy(copy_id="c1", book=Book(title="DDD", author="Eric Evans", isbn="isbn-1"))]

        def list(self):
            return list(self._copies)

    class FakeLoanRepo:
        def __init__(self) -> None:
            self._loans: dict[str, object] = {}

        def add(self, loan) -> None:
            self._loans[loan.loan_id] = loan

        def get(self, loan_id: str):
            return self._loans.get(loan_id)

    service = LibraryService(FakeBookRepo(), FakeCopyRepo(), FakeLoanRepo())

    loan = service.checkout("isbn-1", "Sam", checkout_date=date(2026, 2, 1))

    assert loan.borrower_name == "Sam"
    assert loan.due_date == date(2026, 2, 15)
    assert loan.copy.is_available is False
