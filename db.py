from __future__ import annotations

import sqlite3
from pathlib import Path


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS books (
    isbn TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    author TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS copies (
    copy_id TEXT PRIMARY KEY,
    isbn TEXT NOT NULL,
    is_available INTEGER NOT NULL CHECK (is_available IN (0, 1)),
    FOREIGN KEY (isbn) REFERENCES books(isbn)
);

CREATE TABLE IF NOT EXISTS loans (
    loan_id TEXT PRIMARY KEY,
    copy_id TEXT NOT NULL,
    borrower_name TEXT NOT NULL,
    due_date TEXT NOT NULL,
    returned INTEGER NOT NULL CHECK (returned IN (0, 1)),
    FOREIGN KEY (copy_id) REFERENCES copies(copy_id)
);

CREATE INDEX IF NOT EXISTS idx_copies_isbn_available ON copies(isbn, is_available);
CREATE INDEX IF NOT EXISTS idx_loans_copy_id ON loans(copy_id);
"""


def connect(db_path: str) -> sqlite3.Connection:
    """Create a SQLite connection configured for this application."""
    if db_path != ":memory:":
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, timeout=30, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON;")
    connection.execute("PRAGMA busy_timeout = 30000;")
    return connection


def initialize_database(db_path: str) -> None:
    """Create database schema if it does not already exist."""
    connection = connect(db_path)
    try:
        connection.executescript(SCHEMA_SQL)
    finally:
        connection.close()
