from __future__ import annotations

from typing import Dict, List, Optional

from models import Book, Copy, Loan


class BookRepository:
    """In-memory storage for books, keyed by ISBN."""

    def __init__(self) -> None:
        self._books: Dict[str, Book] = {}

    def add(self, book: Book) -> None:
        """Store a book using its ISBN as the key."""
        self._books[book.isbn] = book

    def get(self, isbn: str) -> Optional[Book]:
        """Return the book with the given ISBN, or None if not found."""
        return self._books.get(isbn)

    def list(self) -> List[Book]:
        """Return all stored books."""
        return list(self._books.values())


class CopyRepository:
    """In-memory storage for copies, keyed by copy ID."""

    def __init__(self) -> None:
        self._copies: Dict[str, Copy] = {}

    def add(self, copy: Copy) -> None:
        """Store a copy using its copy_id as the key."""
        self._copies[copy.copy_id] = copy

    def get(self, copy_id: str) -> Optional[Copy]:
        """Return the copy with the given ID, or None if not found."""
        return self._copies.get(copy_id)

    def list(self) -> List[Copy]:
        """Return all stored copies."""
        return list(self._copies.values())


class LoanRepository:
    """In-memory storage for loans, keyed by loan ID."""

    def __init__(self) -> None:
        self._loans: Dict[str, Loan] = {}

    def add(self, loan: Loan) -> None:
        """Store a loan using its loan_id as the key."""
        self._loans[loan.loan_id] = loan

    def get(self, loan_id: str) -> Optional[Loan]:
        """Return the loan with the given ID, or None if not found."""
        return self._loans.get(loan_id)

    def list(self) -> List[Loan]:
        """Return all stored loans."""
        return list(self._loans.values())
