# ShelfSpace

ShelfSpace is a beginner-friendly Library Lending Service built in Python. It models books, physical copies, and loans using clean, layered code and an in-memory data store.

## Main Features

- Add books and physical copies to an in-memory catalog
- Check out an available copy by ISBN
- Automatically set a 14-day due date at checkout
- Return a borrowed copy and make it available again
- Clear custom errors for invalid operations
- Unit tests with pytest

## Project Structure

```text
ShelfSpace/
├── models.py
├── store.py
├── library_service.py
├── tests/
│   └── test_library_service.py
├── README.md
└── requirements.txt
```

## Architecture (Three Layers)

1. **Domain models (`models.py`)**  
   Defines the core data objects using Python dataclasses: `Book`, `Copy`, and `Loan`.

2. **Repositories (`store.py`)**  
   Handles in-memory storage and retrieval using plain Python dictionaries. Repositories do not contain business rules.

3. **Business logic (`library_service.py`)**  
   Contains `LibraryService`, which applies the lending rules (finding available copies, creating loans, setting due dates, and processing returns). It depends on repositories passed in through dependency injection.

## Requirements

- Python 3.10+ (or any recent Python 3 version)
- pip

## Installation

From the `ShelfSpace` directory, install the test dependency:

```bash
python -m pip install -r requirements.txt
```

If `python` is not recognized on your system, try `py` instead:

```bash
py -m pip install -r requirements.txt
```

## Running the Tests

Run the full test suite with verbose output:

```bash
python -m pytest -v
```

Or:

```bash
py -m pytest -v
```

## Example: Checkout and Return

```python
from datetime import date

from library_service import LibraryService
from models import Book, Copy
from store import BookRepository, CopyRepository, LoanRepository

book_repo = BookRepository()
copy_repo = CopyRepository()
loan_repo = LoanRepository()
service = LibraryService(book_repo, copy_repo, loan_repo)

book = Book(title="Clean Code", author="Robert C. Martin", isbn="978-0132350884")
book_repo.add(book)
copy_repo.add(Copy(copy_id="copy-1", book=book))

# Checkout: finds an available copy, marks it unavailable, and creates a 14-day loan.
loan = service.checkout("978-0132350884", "Alice", checkout_date=date(2026, 1, 1))
print(loan.due_date)        # 2026-01-15
print(loan.copy.is_available)  # False

# Return: marks the loan as returned and makes the copy available again.
returned_loan = service.return_copy(loan.loan_id)
print(returned_loan.returned)         # True
print(returned_loan.copy.is_available)  # True
```

## Notes

- Data is stored in memory only (no database).
- The project keeps business rules separate from storage to make the code easy to understand and test.
