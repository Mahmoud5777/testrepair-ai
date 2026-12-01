import pytest

from sut.library import (
    BookNotFoundError,
    BookUnavailableError,
    DuplicateBookError,
    InvalidCopiesError,
    Library,
    LoanLimitError,
    LoanNotActiveError,
)


def test_find_book_returns_catalog_details():
    library = Library()
    library.add_book("B1", "Python", 2)

    book = library.find_book("B1")

    assert (book.book_id, book.title, book.copies) == ("B1", "Python", 2)


def test_duplicate_book_keeps_the_original_entry():
    library = Library()
    library.add_book("B1", "Python", 2)

    with pytest.raises(DuplicateBookError):
        library.add_book("B1", "Git", 5)

    book = library.find_book("B1")
    assert (book.title, book.copies) == ("Python", 2)


@pytest.mark.parametrize("copies", [0, -1, 1.5, "2", True])
def test_invalid_copy_count_does_not_add_a_book(copies):
    library = Library()

    with pytest.raises(InvalidCopiesError):
        library.add_book("B1", "Python", copies)

    with pytest.raises(BookNotFoundError):
        library.find_book("B1")


def test_borrowing_decreases_available_copies():
    library = Library()
    library.add_book("B1", "Python", 2)

    library.borrow_book("U1", "B1")

    assert library.available_copies("B1") == 1
    assert library.find_book("B1").copies == 2


def test_borrowing_when_no_copy_is_available_keeps_stock_at_zero():
    library = Library()
    library.add_book("B1", "Python", 1)
    library.borrow_book("U1", "B1")

    with pytest.raises(BookUnavailableError):
        library.borrow_book("U2", "B1")

    assert library.available_copies("B1") == 0


def test_returning_restores_availability_and_rejects_a_second_return():
    library = Library()
    library.add_book("B1", "Python", 1)
    loan_id = library.borrow_book("U1", "B1")

    library.return_book(loan_id)

    assert library.available_copies("B1") == 1
    with pytest.raises(LoanNotActiveError):
        library.return_book(loan_id)
    assert library.available_copies("B1") == 1


def test_returning_an_unknown_loan_is_rejected():
    library = Library()

    with pytest.raises(LoanNotActiveError):
        library.return_book("L999")


def test_unknown_book_cannot_be_found_or_borrowed():
    library = Library()

    with pytest.raises(BookNotFoundError):
        library.find_book("missing")
    with pytest.raises(BookNotFoundError):
        library.borrow_book("U1", "missing")


def test_three_loan_limit_applies_per_user_across_books():
    library = Library()
    library.add_book("B1", "Python", 2)
    library.add_book("B2", "Git", 3)
    first_loan = library.borrow_book("U1", "B1")
    second_loan = library.borrow_book("U1", "B1")
    third_loan = library.borrow_book("U1", "B2")

    with pytest.raises(LoanLimitError):
        library.borrow_book("U1", "B2")
    assert library.available_copies("B2") == 2

    other_user_loan = library.borrow_book("U2", "B2")
    library.return_book(first_loan)
    next_loan = library.borrow_book("U1", "B2")

    assert len({first_loan, second_loan, third_loan, other_user_loan, next_loan}) == 5
    assert library.available_copies("B1") == 1
    assert library.available_copies("B2") == 0
