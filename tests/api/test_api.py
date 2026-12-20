from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from library_service import LibraryService
from main import create_app
from models import Book, Copy
from store import BookRepository, CopyRepository, LoanRepository


def make_client(*, seed: bool = False) -> tuple[TestClient, BookRepository, CopyRepository, LoanRepository]:
    book_repo = BookRepository()
    copy_repo = CopyRepository()
    loan_repo = LoanRepository()
    service = LibraryService(book_repo, copy_repo, loan_repo)
    app = create_app(service=service)
    client = TestClient(app)

    # Ensure deterministic due-date behavior by using service directly where needed
    # in tests that care about exact date; API uses today's date by design.
    _ = seed
    return client, book_repo, copy_repo, loan_repo


def seed_book(
    book_repo: BookRepository,
    copy_repo: CopyRepository,
    *,
    title: str,
    author: str,
    isbn: str,
    copies: int = 1,
) -> Book:
    book = Book(title=title, author=author, isbn=isbn)
    book_repo.add(book)
    for i in range(copies):
        copy_repo.add(Copy(copy_id=f"{isbn}-copy-{i + 1}", book=book))
    return book


def seed_catalog(book_repo: BookRepository, copy_repo: CopyRepository) -> None:
    # 12 books total (enough to test limit with the right query); titles/authors overlap.
    data = [
        ("Clean Code", "Robert C. Martin", "isbn-clean-code"),
        ("The Clean Coder", "Robert C. Martin", "isbn-clean-coder"),
        ("Clean Architecture", "Robert C. Martin", "isbn-clean-arch"),
        ("Domain-Driven Design", "Eric Evans", "isbn-ddd"),
        ("Implementing Domain-Driven Design", "Vaughn Vernon", "isbn-iddd"),
        ("Refactoring", "Martin Fowler", "isbn-refactoring"),
        ("Patterns of Enterprise Application Architecture", "Martin Fowler", "isbn-poeaa"),
        ("Python Crash Course", "Eric Matthes", "isbn-python-crash"),
        ("Fluent Python", "Luciano Ramalho", "isbn-fluent-python"),
        ("Effective Python", "Brett Slatkin", "isbn-effective-python"),
        ("Learning Python", "Mark Lutz", "isbn-learning-python"),
        ("Deep Learning", "Ian Goodfellow", "isbn-deep-learning"),
    ]
    for title, author, isbn in data:
        seed_book(book_repo, copy_repo, title=title, author=author, isbn=isbn, copies=1)


def test_successful_checkout() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_book(book_repo, copy_repo, title="Clean Code", author="Robert C. Martin", isbn="978-0132350884")

    response = client.post(
        "/checkout",
        json={"isbn": "978-0132350884", "borrower_name": "Alice"},
    )

    assert response.status_code == 201
    data = response.json()
    assert data["borrower_name"] == "Alice"
    assert data["returned"] is False
    assert data["book"]["isbn"] == "978-0132350884"
    assert data["copy_id"] == "978-0132350884-copy-1"
    assert "loan_id" in data
    assert "due_date" in data


def test_checkout_no_available_copies_returns_409() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_book(book_repo, copy_repo, title="Clean Code", author="Robert C. Martin", isbn="978-0132350884", copies=1)

    first = client.post("/checkout", json={"isbn": "978-0132350884", "borrower_name": "Alice"})
    second = client.post("/checkout", json={"isbn": "978-0132350884", "borrower_name": "Bob"})

    assert first.status_code == 201
    assert second.status_code == 409
    assert "No available copies" in second.json()["detail"]


def test_checkout_unknown_isbn_returns_404() -> None:
    client, _, _, _ = make_client()

    response = client.post("/checkout", json={"isbn": "missing-isbn", "borrower_name": "Alice"})

    assert response.status_code == 404
    assert "No book found for ISBN" in response.json()["detail"]


def test_get_unknown_loan_returns_404() -> None:
    client, _, _, _ = make_client()

    response = client.get("/loans/does-not-exist")

    assert response.status_code == 404
    assert "was not found" in response.json()["detail"]


def test_search_returns_correctly_ordered_results() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_catalog(book_repo, copy_repo)

    response = client.get("/books/search", params={"q": "clean code"})

    assert response.status_code == 200
    data = response.json()
    assert [book["title"] for book in data] == [
        "Clean Code",
        "The Clean Coder",
    ]
    assert data[0]["score"] == 15
    assert data[1]["score"] == 5
    assert data[0]["score"] > data[1]["score"]


def test_search_common_word_returns_multiple_books() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_catalog(book_repo, copy_repo)

    response = client.get("/books/search", params={"q": "python"})

    assert response.status_code == 200
    titles = [book["title"] for book in response.json()]
    assert len(titles) >= 4
    assert "Fluent Python" in titles
    assert "Learning Python" in titles


def test_exact_title_match_appears_before_partial_title_matches() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_catalog(book_repo, copy_repo)

    response = client.get("/books/search", params={"q": "clean code"})

    assert response.status_code == 200
    data = response.json()
    assert data[0]["title"] == "Clean Code"
    assert data[0]["score"] == 15  # exact title (+10) + title contains (+5)
    assert all(item["title"] != "Clean Code" for item in data[1:])


def test_search_is_case_insensitive() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_catalog(book_repo, copy_repo)

    lower = client.get("/books/search", params={"q": "python"})
    upper = client.get("/books/search", params={"q": "PYTHON"})
    mixed = client.get("/books/search", params={"q": "PyThOn"})

    assert lower.status_code == 200
    assert lower.json() == upper.json() == mixed.json()
    assert len(lower.json()) > 0


def test_search_returns_no_more_than_10_results() -> None:
    client, book_repo, copy_repo, _ = make_client()
    # Create 12 books that all match "Python" in the title.
    for i in range(12):
        seed_book(
            book_repo,
            copy_repo,
            title=f"Python Tips Volume {i + 1}",
            author=f"Author {i + 1}",
            isbn=f"isbn-python-{i + 1}",
        )

    response = client.get("/books/search", params={"q": "python"})

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 10
    assert all("python" in item["title"].lower() for item in data)


def test_return_endpoint_works() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_book(book_repo, copy_repo, title="Clean Code", author="Robert C. Martin", isbn="978-0132350884")
    checkout = client.post("/checkout", json={"isbn": "978-0132350884", "borrower_name": "Alice"})
    loan_id = checkout.json()["loan_id"]

    returned = client.post(f"/return/{loan_id}")

    assert returned.status_code == 200
    data = returned.json()
    assert data["loan_id"] == loan_id
    assert data["returned"] is True


def test_return_already_returned_loan_returns_409() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_book(book_repo, copy_repo, title="Clean Code", author="Robert C. Martin", isbn="978-0132350884")
    checkout = client.post("/checkout", json={"isbn": "978-0132350884", "borrower_name": "Alice"})
    loan_id = checkout.json()["loan_id"]

    first_return = client.post(f"/return/{loan_id}")
    second_return = client.post(f"/return/{loan_id}")

    assert first_return.status_code == 200
    assert second_return.status_code == 409
    assert "already been returned" in second_return.json()["detail"]


def test_invalid_checkout_request_body_returns_400() -> None:
    client, _, _, _ = make_client()

    response = client.post("/checkout", json={"isbn": "978-0132350884"})

    assert response.status_code == 400
    body = response.json()
    assert body["detail"] == "Invalid request"
    assert "errors" in body


def test_empty_search_query_returns_empty_list() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_catalog(book_repo, copy_repo)

    response = client.get("/books/search", params={"q": "   "})

    assert response.status_code == 200
    assert response.json() == []


def test_list_books_endpoint_returns_catalog() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_catalog(book_repo, copy_repo)

    response = client.get("/books")

    assert response.status_code == 200
    data = response.json()
    assert len(data) == 12
    assert {"title", "author", "isbn"} == set(data[0].keys())


def test_get_loan_endpoint_returns_loan() -> None:
    client, book_repo, copy_repo, _ = make_client()
    seed_book(book_repo, copy_repo, title="Clean Code", author="Robert C. Martin", isbn="978-0132350884")
    checkout = client.post("/checkout", json={"isbn": "978-0132350884", "borrower_name": "Alice"})
    loan_id = checkout.json()["loan_id"]

    response = client.get(f"/loans/{loan_id}")

    assert response.status_code == 200
    data = response.json()
    assert data["loan_id"] == loan_id
    assert data["borrower_name"] == "Alice"
    assert data["book"]["isbn"] == "978-0132350884"
