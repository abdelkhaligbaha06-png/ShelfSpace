from __future__ import annotations

from library_service import LibraryService
from models import Book, Copy
from store import BookRepository, CopyRepository, LoanRepository


SAMPLE_BOOKS: list[tuple[Book, int]] = [
    (Book(title="Clean Code", author="Robert C. Martin", isbn="978-0132350884"), 2),
    (Book(title="The Clean Coder", author="Robert C. Martin", isbn="978-0137081073"), 1),
    (Book(title="Clean Architecture", author="Robert C. Martin", isbn="978-0134494166"), 2),
    (Book(title="Refactoring", author="Martin Fowler", isbn="978-0201485677"), 1),
    (Book(title="Patterns of Enterprise Application Architecture", author="Martin Fowler", isbn="978-0321127426"), 1),
    (Book(title="Domain-Driven Design", author="Eric Evans", isbn="978-0321125217"), 2),
    (Book(title="Implementing Domain-Driven Design", author="Vaughn Vernon", isbn="978-0321834577"), 1),
    (Book(title="Design Patterns", author="Erich Gamma", isbn="978-0201633610"), 1),
    (Book(title="The Pragmatic Programmer", author="Andrew Hunt", isbn="978-0201616224"), 2),
    (Book(title="Pragmatic Thinking and Learning", author="Andy Hunt", isbn="978-1934356050"), 1),
    (Book(title="Test-Driven Development", author="Kent Beck", isbn="978-0321146533"), 1),
    (Book(title="Extreme Programming Explained", author="Kent Beck", isbn="978-0321278654"), 1),
    (Book(title="Python Crash Course", author="Eric Matthes", isbn="978-1593279288"), 2),
    (Book(title="Fluent Python", author="Luciano Ramalho", isbn="978-1491946008"), 1),
    (Book(title="Effective Python", author="Brett Slatkin", isbn="978-0134853987"), 1),
    (Book(title="The Mythical Man-Month", author="Frederick P. Brooks Jr.", isbn="978-0201835953"), 1),
    (Book(title="Code Complete", author="Steve McConnell", isbn="978-0735619678"), 1),
    (Book(title="Introduction to Algorithms", author="Thomas H. Cormen", isbn="978-0262033848"), 1),
    (Book(title="Algorithms", author="Robert Sedgewick", isbn="978-0321573513"), 1),
    (Book(title="Deep Learning", author="Ian Goodfellow", isbn="978-0262035613"), 1),
    (Book(title="Learning Python", author="Mark Lutz", isbn="978-1449355739"), 2),
    (Book(title="Programming Pearls", author="Jon Bentley", isbn="978-0201657883"), 1),
]


def seed_repositories(
    book_repo: BookRepository,
    copy_repo: CopyRepository,
    *,
    force: bool = False,
) -> None:
    """Populate repositories with sample catalog data.

    Seeding is skipped when data already exists unless force is True.
    """
    if not force and (book_repo.list() or copy_repo.list()):
        return

    copy_count = 0
    for book, copies in SAMPLE_BOOKS:
        existing = book_repo.get(book.isbn)
        if existing is None:
            book_repo.add(book)
            catalog_book = book
        else:
            catalog_book = existing

        for i in range(copies):
            copy_id = f"{catalog_book.isbn}-copy-{i + 1}"
            if copy_repo.get(copy_id) is None:
                copy_repo.add(Copy(copy_id=copy_id, book=catalog_book))
                copy_count += 1

    # copy_count is intentionally not returned; function is a simple setup helper.
    _ = copy_count


def build_library_service(
    *,
    seed: bool = True,
    book_repo: BookRepository | None = None,
    copy_repo: CopyRepository | None = None,
    loan_repo: LoanRepository | None = None,
) -> LibraryService:
    """Create a LibraryService wired to in-memory repositories."""
    books = book_repo or BookRepository()
    copies = copy_repo or CopyRepository()
    loans = loan_repo or LoanRepository()
    if seed:
        seed_repositories(books, copies)
    return LibraryService(books, copies, loans)
