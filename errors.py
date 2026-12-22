from __future__ import annotations


class NoCopyAvailableError(Exception):
    """Raised when a checkout is requested but no available copy exists."""


class BookNotFoundError(NoCopyAvailableError):
    """Raised when a checkout is requested for an ISBN that does not exist."""


class LoanNotFoundError(Exception):
    """Raised when a loan cannot be found by its ID."""


class LoanAlreadyReturnedError(Exception):
    """Raised when attempting to return a loan that was already returned."""
