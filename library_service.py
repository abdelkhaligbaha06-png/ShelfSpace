from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import List, Optional, Protocol

from models import Book, Copy, Loan


class BookRepositoryProtocol(Protocol):
    """Interface for book storage used by LibraryService."""

    def get(self, isbn: str) -> Optional[Book]:
        """Return a book by ISBN, or None if not found."""
        ...


class CopyRepositoryProtocol(Protocol):
    """Interface for copy storage used by LibraryService."""

    def list(self) -> List[Copy]:
        """Return all stored copies."""
        ...


class LoanRepositoryProtocol(Protocol):
    """Interface for loan storage used by LibraryService."""

    def add(self, loan: Loan) -> None:
        """Store a loan."""
        ...

    def get(self, loan_id: str) -> Optional[Loan]:
        """Return a loan by ID, or None if not found."""
        ...


class NoCopyAvailableError(Exception):
    """Raised when a checkout is requested but no available copy exists."""


class LoanNotFoundError(Exception):
    """Raised when a loan cannot be found by its ID."""


class LoanAlreadyReturnedError(Exception):
    """Raised when attempting to return a loan that was already returned."""


class LibraryService:
    """Business logic for checking out and returning library copies."""

    def __init__(
        self,
        book_repo: BookRepositoryProtocol,
        copy_repo: CopyRepositoryProtocol,
        loan_repo: LoanRepositoryProtocol,
    ) -> None:
        self._book_repo = book_repo
        self._copy_repo = copy_repo
        self._loan_repo = loan_repo

    def checkout(
        self,
        isbn: str,
        borrower_name: str,
        checkout_date: Optional[date] = None,
    ) -> Loan:
        """
        Check out an available copy of the book with the given ISBN.

        The checkout_date parameter defaults to today and exists to make testing
        deterministic.
        """
        book = self._book_repo.get(isbn)
        if book is None:
            raise NoCopyAvailableError(f"No book found for ISBN '{isbn}'.")

        available_copy = self._find_available_copy(isbn)
        if available_copy is None:
            raise NoCopyAvailableError(
                f"No available copies for '{book.title}' (ISBN: {isbn})."
            )

        available_copy.is_available = False
        loan = Loan(
            loan_id=str(uuid.uuid4()),
            copy=available_copy,
            borrower_name=borrower_name,
            due_date=(checkout_date or date.today()) + timedelta(days=14),
            returned=False,
        )
        self._loan_repo.add(loan)
        return loan

    def return_copy(self, loan_id: str) -> Loan:
        """Return a borrowed copy and mark its loan as completed."""
        loan = self._loan_repo.get(loan_id)
        if loan is None:
            raise LoanNotFoundError(f"Loan with ID '{loan_id}' was not found.")
        if loan.returned:
            raise LoanAlreadyReturnedError(
                f"Loan with ID '{loan_id}' has already been returned."
            )

        loan.returned = True
        loan.copy.is_available = True
        return loan

    def _find_available_copy(self, isbn: str) -> Optional[Copy]:
        """Find the first available copy that belongs to the given ISBN."""
        for copy in self._copy_repo.list():
            if copy.book.isbn == isbn and copy.is_available:
                return copy
        return None
