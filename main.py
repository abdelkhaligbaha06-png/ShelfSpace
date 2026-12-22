from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from errors import (
    BookNotFoundError,
    LoanAlreadyReturnedError,
    LoanNotFoundError,
    NoCopyAvailableError,
)
from library_service import LibraryService
from models import Book, BookSearchResult, Loan
from sample_data import build_library_service


class CheckoutRequest(BaseModel):
    isbn: str = Field(..., min_length=1)
    borrower_name: str = Field(..., min_length=1)

    model_config = ConfigDict(extra="forbid")


class BookResponse(BaseModel):
    title: str
    author: str
    isbn: str


class BookSearchResponse(BookResponse):
    score: int


class LoanResponse(BaseModel):
    loan_id: str
    borrower_name: str
    due_date: str
    returned: bool
    copy_id: str
    book: BookResponse


def book_to_response(book: Book) -> BookResponse:
    return BookResponse(title=book.title, author=book.author, isbn=book.isbn)


def search_result_to_response(result: BookSearchResult) -> BookSearchResponse:
    return BookSearchResponse(
        title=result.book.title,
        author=result.book.author,
        isbn=result.book.isbn,
        score=result.score,
    )


def loan_to_response(loan: Loan) -> LoanResponse:
    return LoanResponse(
        loan_id=loan.loan_id,
        borrower_name=loan.borrower_name,
        due_date=loan.due_date.isoformat(),
        returned=loan.returned,
        copy_id=loan.copy.copy_id,
        book=book_to_response(loan.copy.book),
    )


def create_app(
    service: LibraryService | None = None,
    *,
    seed: bool = True,
    storage: str | None = None,
    db_path: str | None = None,
) -> FastAPI:
    """Create a FastAPI app wired to a LibraryService."""
    app = FastAPI(title="ShelfSpace", version="0.3.0")
    app.state.service = service or build_library_service(
        seed=seed,
        storage=storage,
        db_path=db_path,
    )

    @app.exception_handler(RequestValidationError)
    def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": "Invalid request", "errors": exc.errors()},
        )

    def get_service() -> LibraryService:
        return app.state.service

    @app.get("/books", response_model=list[BookResponse])
    def list_books() -> list[BookResponse]:
        return [book_to_response(book) for book in get_service().list_books()]

    @app.get("/books/search", response_model=list[BookSearchResponse])
    def search_books(q: str = Query("", description="Search query")) -> list[BookSearchResponse]:
        results = get_service().search_books(q)
        return [search_result_to_response(result) for result in results]

    @app.get("/loans/{loan_id}", response_model=LoanResponse)
    def get_loan(loan_id: str) -> LoanResponse:
        try:
            loan = get_service().get_loan(loan_id)
        except LoanNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return loan_to_response(loan)

    @app.post("/checkout", response_model=LoanResponse, status_code=201)
    def checkout(payload: CheckoutRequest) -> LoanResponse:
        try:
            loan = get_service().checkout(payload.isbn, payload.borrower_name)
        except BookNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except NoCopyAvailableError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return loan_to_response(loan)

    @app.post("/return/{loan_id}", response_model=LoanResponse)
    def return_copy(loan_id: str) -> LoanResponse:
        try:
            loan = get_service().return_copy(loan_id)
        except LoanNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except LoanAlreadyReturnedError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return loan_to_response(loan)

    return app


app = create_app()
