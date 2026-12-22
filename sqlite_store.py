from __future__ import annotations

import sqlite3
from datetime import date
from typing import List, Optional

from db import connect
from errors import BookNotFoundError, LoanAlreadyReturnedError, LoanNotFoundError, NoCopyAvailableError
from models import Book, Copy, Loan


class SqliteBookRepository:
    """SQLite-backed storage for books."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def add(self, book: Book) -> None:
        with connect(self._db_path) as connection:
            connection.execute(
                """
                INSERT INTO books (isbn, title, author)
                VALUES (?, ?, ?)
                ON CONFLICT(isbn) DO UPDATE SET
                    title = excluded.title,
                    author = excluded.author
                """,
                (book.isbn, book.title, book.author),
            )

    def get(self, isbn: str) -> Optional[Book]:
        with connect(self._db_path) as connection:
            row = connection.execute(
                "SELECT isbn, title, author FROM books WHERE isbn = ?",
                (isbn,),
            ).fetchone()
        if row is None:
            return None
        return Book(title=row["title"], author=row["author"], isbn=row["isbn"])

    def list(self) -> List[Book]:
        with connect(self._db_path) as connection:
            rows = connection.execute(
                "SELECT isbn, title, author FROM books ORDER BY title, isbn"
            ).fetchall()
        return [Book(title=row["title"], author=row["author"], isbn=row["isbn"]) for row in rows]


class SqliteCopyRepository:
    """SQLite-backed storage for copies."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def add(self, copy: Copy) -> None:
        with connect(self._db_path) as connection:
            connection.execute(
                """
                INSERT INTO copies (copy_id, isbn, is_available)
                VALUES (?, ?, ?)
                ON CONFLICT(copy_id) DO UPDATE SET
                    isbn = excluded.isbn,
                    is_available = excluded.is_available
                """,
                (copy.copy_id, copy.book.isbn, 1 if copy.is_available else 0),
            )

    def get(self, copy_id: str) -> Optional[Copy]:
        with connect(self._db_path) as connection:
            row = connection.execute(
                """
                SELECT c.copy_id, c.is_available, b.isbn, b.title, b.author
                FROM copies c
                JOIN books b ON b.isbn = c.isbn
                WHERE c.copy_id = ?
                """,
                (copy_id,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_copy(row)

    def list(self) -> List[Copy]:
        with connect(self._db_path) as connection:
            rows = connection.execute(
                """
                SELECT c.copy_id, c.is_available, b.isbn, b.title, b.author
                FROM copies c
                JOIN books b ON b.isbn = c.isbn
                ORDER BY c.copy_id
                """
            ).fetchall()
        return [self._row_to_copy(row) for row in rows]

    def update_availability(self, copy_id: str, is_available: bool) -> None:
        with connect(self._db_path) as connection:
            connection.execute(
                "UPDATE copies SET is_available = ? WHERE copy_id = ?",
                (1 if is_available else 0, copy_id),
            )

    @staticmethod
    def _row_to_copy(row: sqlite3.Row) -> Copy:
        return Copy(
            copy_id=row["copy_id"],
            book=Book(title=row["title"], author=row["author"], isbn=row["isbn"]),
            is_available=bool(row["is_available"]),
        )


class SqliteLoanRepository:
    """SQLite-backed storage for loans."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def add(self, loan: Loan) -> None:
        with connect(self._db_path) as connection:
            connection.execute(
                """
                INSERT INTO loans (loan_id, copy_id, borrower_name, due_date, returned)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(loan_id) DO UPDATE SET
                    copy_id = excluded.copy_id,
                    borrower_name = excluded.borrower_name,
                    due_date = excluded.due_date,
                    returned = excluded.returned
                """,
                (
                    loan.loan_id,
                    loan.copy.copy_id,
                    loan.borrower_name,
                    loan.due_date.isoformat(),
                    1 if loan.returned else 0,
                ),
            )

    def get(self, loan_id: str) -> Optional[Loan]:
        with connect(self._db_path) as connection:
            row = connection.execute(
                """
                SELECT
                    l.loan_id,
                    l.borrower_name,
                    l.due_date,
                    l.returned,
                    c.copy_id,
                    c.is_available,
                    b.isbn,
                    b.title,
                    b.author
                FROM loans l
                JOIN copies c ON c.copy_id = l.copy_id
                JOIN books b ON b.isbn = c.isbn
                WHERE l.loan_id = ?
                """,
                (loan_id,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_loan(row)

    def list(self) -> List[Loan]:
        with connect(self._db_path) as connection:
            rows = connection.execute(
                """
                SELECT
                    l.loan_id,
                    l.borrower_name,
                    l.due_date,
                    l.returned,
                    c.copy_id,
                    c.is_available,
                    b.isbn,
                    b.title,
                    b.author
                FROM loans l
                JOIN copies c ON c.copy_id = l.copy_id
                JOIN books b ON b.isbn = c.isbn
                ORDER BY l.loan_id
                """
            ).fetchall()
        return [self._row_to_loan(row) for row in rows]

    def update_returned(self, loan_id: str, returned: bool) -> None:
        with connect(self._db_path) as connection:
            connection.execute(
                "UPDATE loans SET returned = ? WHERE loan_id = ?",
                (1 if returned else 0, loan_id),
            )

    @staticmethod
    def _row_to_loan(row: sqlite3.Row) -> Loan:
        return Loan(
            loan_id=row["loan_id"],
            copy=Copy(
                copy_id=row["copy_id"],
                book=Book(title=row["title"], author=row["author"], isbn=row["isbn"]),
                is_available=bool(row["is_available"]),
            ),
            borrower_name=row["borrower_name"],
            due_date=date.fromisoformat(row["due_date"]),
            returned=bool(row["returned"]),
        )


class SqliteCheckoutStore:
    """Storage-level atomic checkout/return operations for SQLite."""

    def __init__(self, db_path: str) -> None:
        self._db_path = db_path

    def checkout_atomic(
        self,
        *,
        isbn: str,
        borrower_name: str,
        loan_id: str,
        due_date: date,
    ) -> Loan:
        connection = connect(self._db_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            book_row = connection.execute(
                "SELECT isbn, title, author FROM books WHERE isbn = ?",
                (isbn,),
            ).fetchone()
            if book_row is None:
                connection.execute("ROLLBACK")
                raise BookNotFoundError(f"No book found for ISBN '{isbn}'.")

            copy_row = connection.execute(
                """
                SELECT copy_id
                FROM copies
                WHERE isbn = ? AND is_available = 1
                ORDER BY copy_id
                LIMIT 1
                """,
                (isbn,),
            ).fetchone()
            if copy_row is None:
                connection.execute("ROLLBACK")
                raise NoCopyAvailableError(
                    f"No available copies for '{book_row['title']}' (ISBN: {isbn})."
                )

            connection.execute(
                "UPDATE copies SET is_available = 0 WHERE copy_id = ?",
                (copy_row["copy_id"],),
            )
            connection.execute(
                """
                INSERT INTO loans (loan_id, copy_id, borrower_name, due_date, returned)
                VALUES (?, ?, ?, ?, 0)
                """,
                (loan_id, copy_row["copy_id"], borrower_name, due_date.isoformat()),
            )
            connection.execute("COMMIT")
        except Exception:
            try:
                connection.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            connection.close()

        book = Book(title=book_row["title"], author=book_row["author"], isbn=book_row["isbn"])
        copy = Copy(copy_id=copy_row["copy_id"], book=book, is_available=False)
        return Loan(
            loan_id=loan_id,
            copy=copy,
            borrower_name=borrower_name,
            due_date=due_date,
            returned=False,
        )

    def return_atomic(self, *, loan_id: str) -> Loan:
        connection = connect(self._db_path)
        try:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                """
                SELECT
                    l.loan_id,
                    l.borrower_name,
                    l.due_date,
                    l.returned,
                    c.copy_id,
                    c.is_available,
                    b.isbn,
                    b.title,
                    b.author
                FROM loans l
                JOIN copies c ON c.copy_id = l.copy_id
                JOIN books b ON b.isbn = c.isbn
                WHERE l.loan_id = ?
                """,
                (loan_id,),
            ).fetchone()
            if row is None:
                connection.execute("ROLLBACK")
                raise LoanNotFoundError(f"Loan with ID '{loan_id}' was not found.")
            if bool(row["returned"]):
                connection.execute("ROLLBACK")
                raise LoanAlreadyReturnedError(
                    f"Loan with ID '{loan_id}' has already been returned."
                )

            connection.execute(
                "UPDATE loans SET returned = 1 WHERE loan_id = ?",
                (loan_id,),
            )
            connection.execute(
                "UPDATE copies SET is_available = 1 WHERE copy_id = ?",
                (row["copy_id"],),
            )
            connection.execute("COMMIT")
        except Exception:
            try:
                connection.execute("ROLLBACK")
            except sqlite3.Error:
                pass
            raise
        finally:
            connection.close()

        book = Book(title=row["title"], author=row["author"], isbn=row["isbn"])
        copy = Copy(copy_id=row["copy_id"], book=book, is_available=True)
        return Loan(
            loan_id=row["loan_id"],
            copy=copy,
            borrower_name=row["borrower_name"],
            due_date=date.fromisoformat(row["due_date"]),
            returned=True,
        )