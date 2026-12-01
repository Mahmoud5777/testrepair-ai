"""In-memory library used by the TestRepair AI scenarios."""

from dataclasses import dataclass
from itertools import count


class LibraryError(Exception):
    """A library rule prevented an operation."""


class DuplicateBookError(LibraryError):
    """The catalog already contains this book ID."""


class InvalidCopiesError(LibraryError):
    """The number of copies must be a strictly positive integer."""


class BookNotFoundError(LibraryError):
    """The catalog does not contain this book ID."""


class BookUnavailableError(LibraryError):
    """All copies of this book are on loan."""


class LoanLimitError(LibraryError):
    """The user has reached the active loan limit."""


class LoanNotActiveError(LibraryError):
    """The loan ID is unknown or the loan was already returned."""


@dataclass(frozen=True)
class Book:
    book_id: str
    title: str
    copies: int


@dataclass(frozen=True)
class _Loan:
    user_id: str
    book_id: str


class Library:
    """Catalog and loans for a single library."""

    def __init__(self) -> None:
        self._books: dict[str, Book] = {}
        self._active_loans: dict[str, _Loan] = {}
        self._loan_ids = count(1)

    def add_book(self, book_id: str, title: str, copies: int) -> None:
        if book_id in self._books:
            raise DuplicateBookError(f"Book {book_id!r} already exists")
        if not isinstance(copies, int) or isinstance(copies, bool) or copies <= 0:
            raise InvalidCopiesError("Copies must be a strictly positive integer")
        self._books[book_id] = Book(book_id, title, copies)

    def find_book(self, book_id: str) -> dict[str, str | int]:
        book = self._find_book(book_id)
        return {"book_id": book.book_id, "title": book.title, "copies": book.copies}

    def _find_book(self, book_id: str) -> Book:
        try:
            return self._books[book_id]
        except KeyError:
            raise BookNotFoundError(f"Unknown book {book_id!r}") from None

    def available_copies(self, book_id: str) -> int:
        book = self._find_book(book_id)
        borrowed_copies = sum(
            loan.book_id == book_id for loan in self._active_loans.values()
        )
        return book.copies - borrowed_copies

    def borrow_book(self, user_id: str, book_id: str) -> str:
        if self.available_copies(book_id) == 0:
            raise BookUnavailableError(f"No available copies of book {book_id!r}")

        active_loan_count = sum(
            loan.user_id == user_id for loan in self._active_loans.values()
        )
        if active_loan_count >= 3:
            raise LoanLimitError(f"User {user_id!r} already has three active loans")

        loan_id = f"L{next(self._loan_ids)}"
        self._active_loans[loan_id] = _Loan(user_id, book_id)
        return loan_id

    def return_book(self, loan_id: str) -> None:
        try:
            del self._active_loans[loan_id]
        except KeyError:
            raise LoanNotActiveError(f"Loan {loan_id!r} is not active") from None
