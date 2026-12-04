import pytest

from library import Library, LoanLimitError


def test_a_fourth_active_loan_is_refused():
    library = Library()
    library.add_book("B7", "Algorithmique", 5)
    for _ in range(3):
        library.borrow_book("U1", "B7")

    with pytest.raises(LoanLimitError):
        library.borrow_book("U1", "B7")

    assert library.available_copies("B7") == 2


def test_new_book_has_its_initial_stock():
    library = Library()
    library.add_book("B2", "Git", 2)

    assert library.available_copies("B2") == 2
