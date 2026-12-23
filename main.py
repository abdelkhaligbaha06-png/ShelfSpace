from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from db import connect, initialize_database
from errors import (
    BookNotFoundError,
    LoanAlreadyReturnedError,
    LoanNotFoundError,
    NoCopyAvailableError,
)
from library_service import LibraryService
from models import Book, BookSearchResult, Loan
from sample_data import build_library_service, get_storage_config

logger = logging.getLogger("shelfspace")
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)
logger.setLevel(logging.INFO)
logger.propagate = False


class CheckoutRequest(BaseModel):
    isbn: str = Field(..., min_length=1)
    borrower_name: str = Field(..., min_length=1)

    model_config = ConfigDict(extra="forbid")


class BookImportItem(BaseModel):
    title: str = Field(..., min_length=1)
    author: str = Field(..., min_length=1)
    isbn: str = Field(..., min_length=1)

    model_config = ConfigDict(extra="forbid")


class BookImportRequest(BaseModel):
    books: list[BookImportItem]

    model_config = ConfigDict(extra="forbid")


class BookImportResponse(BaseModel):
    added: int
    skipped_duplicates: int
    total: int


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
    search_cache_size: int | None = None,
) -> FastAPI:
    """Create a FastAPI app wired to a LibraryService."""
    selected_storage, selected_db_path, configured_cache_size = get_storage_config()
    resolved_storage = (storage or selected_storage).strip().lower()
    resolved_db_path = db_path or selected_db_path

    app = FastAPI(title="ShelfSpace", version="0.4.0")
    app.state.storage = resolved_storage
    app.state.db_path = resolved_db_path
    app.state.service = service or build_library_service(
        seed=seed,
        storage=storage,
        db_path=db_path,
        search_cache_size=search_cache_size,
    )

    @app.middleware("http")
    async def request_logging_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        except Exception:
            status_code = 500
            raise
        finally:
            duration_ms = round((time.perf_counter() - start) * 1000, 2)
            logger.info(
                "request method=%s path=%s status=%s duration_ms=%.2f",
                request.method,
                request.url.path,
                status_code,
                duration_ms,
            )

    @app.exception_handler(RequestValidationError)
    def validation_exception_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=400,
            content={"detail": "Invalid request", "errors": exc.errors()},
        )

    def get_service() -> LibraryService:
        return app.state.service

    def check_database_connectivity() -> tuple[bool, str | None]:
        if app.state.storage != "sqlite":
            return True, None
        try:
            initialize_database(app.state.db_path)
            with connect(app.state.db_path) as connection:
                connection.execute("SELECT 1")
            return True, None
        except Exception as exc:  # noqa: BLE001 - health endpoint reports failure
            return False, str(exc)

    @app.get("/health")
    def health() -> JSONResponse:
        db_ok, db_error = check_database_connectivity()
        cache = get_service().cache_stats()
        payload: dict[str, Any] = {
            "status": "ok" if db_ok else "degraded",
            "storage": app.state.storage,
            "database": {
                "connected": db_ok,
                "path": app.state.db_path if app.state.storage == "sqlite" else None,
            },
            "cache": {
                "size": cache["size"],
                "max_size": cache["max_size"],
            },
        }
        if db_error:
            payload["database"]["error"] = "unavailable"
        return JSONResponse(status_code=200 if db_ok else 503, content=payload)

    @app.get("/books", response_model=list[BookResponse])
    def list_books() -> list[BookResponse]:
        return [book_to_response(book) for book in get_service().list_books()]

    @app.post("/books/import", response_model=BookImportResponse, status_code=201)
    def import_books(payload: BookImportRequest) -> BookImportResponse:
        result = get_service().import_books([book.model_dump() for book in payload.books])
        return BookImportResponse(**result)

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
