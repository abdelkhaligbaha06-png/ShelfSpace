from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import List, Optional, Protocol

from cache import LRUCache
from errors import (
    BookNotFoundError,
    LoanAlreadyReturnedError,
    LoanNotFoundError,
    NoCopyAvailableError,
)
from models import Book, BookSearchResult, Copy, Loan

__all__ = [
    "BookRepositoryProtocol",
    "CopyRepositoryProtocol",
    "LoanRepositoryProtocol",
    "SupportsAvailabilityUpdate",
    "SupportsLoanReturnUpdate",
    "SupportsAtomicCheckout",
    "SupportsAtomicReturn",
    "NoCopyAvailableError",
    "BookNotFoundError",
    "LoanNotFoundError",
    "LoanAlreadyReturnedError",
    "LibraryService",
]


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


class SupportsAvailabilityUpdate(Protocol):
    def update_availability(self, copy_id: str, is_available: bool) -> None:
        ...


class SupportsLoanReturnUpdate(Protocol):
    def update_returned(self, loan_id: str, returned: bool) -> None:
        ...


class SupportsAtomicCheckout(Protocol):
    def checkout_atomic(
        self,
        *,
        isbn: str,
        borrower_name: str,
        loan_id: str,
        due_date: date,
    ) -> Loan:
        ...


class SupportsAtomicReturn(Protocol):
    def return_atomic(self, *, loan_id: str) -> Loan:
        ...


class LibraryService:
    """Business logic for checking out and returning library copies."""

    def __init__(
        self,
        book_repo: BookRepositoryProtocol,
        copy_repo: CopyRepositoryProtocol,
        loan_repo: LoanRepositoryProtocol,
        *,
        search_cache: LRUCache[tuple[str, int], list[BookSearchResult]] | None = None,
        search_cache_size: int = 128,
        atomic_store: SupportsAtomicCheckout | SupportsAtomicReturn | None = None,
    ) -> None:
        self._book_repo = book_repo
        self._copy_repo = copy_repo
        self._loan_repo = loan_repo
        self._search_cache = search_cache or LRUCache(max_size=search_cache_size)
        self._atomic_store = atomic_store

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
        due_date = (checkout_date or date.today()) + timedelta(days=14)
        loan_id = str(uuid.uuid4())

        atomic_checkout = getattr(self._atomic_store, "checkout_atomic", None)
        if callable(atomic_checkout):
            loan = atomic_checkout(
                isbn=isbn,
                borrower_name=borrower_name,
                loan_id=loan_id,
                due_date=due_date,
            )
            self._invalidate_search_cache()
            return loan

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
            loan_id=loan_id,
            copy=available_copy,
            borrower_name=borrower_name,
            due_date=due_date,
            returned=False,
        )
        self._loan_repo.add(loan)
        self._maybe_update_copy_availability(available_copy.copy_id, False)
        self._invalidate_search_cache()
        return loan

    def return_copy(self, loan_id: str) -> Loan:
        """Return a borrowed copy and mark its loan as completed."""
        atomic_return = getattr(self._atomic_store, "return_atomic", None)
        if callable(atomic_return):
            loan = atomic_return(loan_id=loan_id)
            self._invalidate_search_cache()
            return loan

        loan = self._loan_repo.get(loan_id)
        if loan is None:
            raise LoanNotFoundError(f"Loan with ID '{loan_id}' was not found.")
        if loan.returned:
            raise LoanAlreadyReturnedError(
                f"Loan with ID '{loan_id}' has already been returned."
            )

        loan.returned = True
        loan.copy.is_available = True
        self._maybe_update_loan_returned(loan.loan_id, True)
        self._maybe_update_copy_availability(loan.copy.copy_id, True)
        self._invalidate_search_cache()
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

    def import_books(self, books: list[dict[str, str]]) -> dict[str, int]:
        """Bulk import books with set-based ISBN deduplication.

        Dedupes repeated ISBNs in the payload and ISBNs already in storage.
        Returns counts for added and skipped duplicate records.
        """
        seen_isbns: set[str] = set()
        added = 0
        skipped_duplicates = 0

        for item in books:
            isbn = item["isbn"]
            if isbn in seen_isbns or self._book_repo.get(isbn) is not None:
                skipped_duplicates += 1
                continue

            seen_isbns.add(isbn)
            self._book_repo.add(Book(title=item["title"], author=item["author"], isbn=isbn))
            added += 1

        if added > 0:
            self._invalidate_search_cache()

        return {
            "added": added,
            "skipped_duplicates": skipped_duplicates,
            "total": len(books),
        }

    def search_books(self, query: str, limit: int = 10) -> List[BookSearchResult]:
        """Search books by title/author and return relevance-ranked results."""
        normalized_query = query.strip().lower()
        safe_limit = max(limit, 0)
        cache_key = (normalized_query, safe_limit)
        if not normalized_query:
            return []

        cached = self._search_cache.get(cache_key)
        if cached is not None:
            return self._copy_search_results(cached)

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
        result = ranked_books[:safe_limit]
        self._search_cache.set(cache_key, result)
        return self._copy_search_results(result)

    def cache_stats(self) -> dict[str, int]:
        """Return current search cache statistics."""
        return self._search_cache.stats()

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

    def _invalidate_search_cache(self) -> None:
        self._search_cache.clear()

    def _maybe_update_copy_availability(self, copy_id: str, is_available: bool) -> None:
        update = getattr(self._copy_repo, "update_availability", None)
        if callable(update):
            update(copy_id, is_available)

    def _maybe_update_loan_returned(self, loan_id: str, returned: bool) -> None:
        update = getattr(self._loan_repo, "update_returned", None)
        if callable(update):
            update(loan_id, returned)

    @staticmethod
    def _copy_search_results(results: list[BookSearchResult]) -> list[BookSearchResult]:
        return [BookSearchResult(book=Book(**item.book.__dict__), score=item.score) for item in results]
