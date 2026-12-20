from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import List, Optional, Protocol

from models import Book, BookSearchResult, Copy, Loan


class BookRepositoryProtocol(Protocol):
    """Interface for book storage used by LibraryService."""

    def get(self, isbn: str) -> Optional[Book]:
        """Return a book by ISBN, or None if not found."""
        ...

    def list(self) -> List[Book]:
        """Return all stored books."""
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


class BookNotFoundError(NoCopyAvailableError):
    """Raised when a checkout is requested for an ISBN that does not exist."""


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
            raise BookNotFoundError(f"No book found for ISBN '{isbn}'.")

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

    def get_loan(self, loan_id: str) -> Loan:
        """Return a loan by ID or raise if it does not exist."""
        loan = self._loan_repo.get(loan_id)
        if loan is None:
            raise LoanNotFoundError(f"Loan with ID '{loan_id}' was not found.")
        return loan

    def list_books(self) -> List[Book]:
        """Return all books in the catalog."""
        return self._book_repo.list()

    def search_books(self, query: str, limit: int = 10) -> List[BookSearchResult]:
        """Search books by title/author and return relevance-ranked results."""
        normalized_query = query.strip().lower()
        if not normalized_query:
            return []

        scored_books: List[BookSearchResult] = []
        seen_isbns: set[str] = set()
        for book in self._book_repo.list():
            if book.isbn in seen_isbns:
                continue
            seen_isbns.add(book.isbn)

            score = self._score_book(book, normalized_query)
            if score > 0:
                scored_books.append(BookSearchResult(book=book, score=score))

        ranked_books = sorted(
            scored_books,
            key=lambda result: (result.book.title.lower(), result.book.isbn),
        )
        ranked_books = sorted(ranked_books, key=lambda result: result.score, reverse=True)
        return ranked_books[: max(limit, 0)]

    def _score_book(self, book: Book, normalized_query: str) -> int:
        """Calculate relevance score for a book against a normalized query."""
        title = book.title.lower()
        author = book.author.lower()
        score = 0
        if title == normalized_query:
            score += 10
        if normalized_query in title:
            score += 5
        if normalized_query in author:
            score += 3
        return score

    def _find_available_copy(self, isbn: str) -> Optional[Copy]:
        """Find the first available copy that belongs to the given ISBN."""
        for copy in self._copy_repo.list():
            if copy.book.isbn == isbn and copy.is_available:
                return copy
        return None
