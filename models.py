from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass
class Book:
    """Represents a book in the library catalog."""

    title: str
    author: str
    isbn: str


@dataclass
class Copy:
    """Represents a physical copy of a book that can be borrowed."""

    copy_id: str
    book: Book
    is_available: bool = True


@dataclass
class Loan:
    """Represents a loan of a copy to a borrower."""

    loan_id: str
    copy: Copy
    borrower_name: str
    due_date: date
    returned: bool = False


@dataclass
class BookSearchResult:
    """Represents a book matched by a search query with its relevance score."""

    book: Book
    score: int
