import pytest

from library import BookUnavailableError, Library


def test_last_copy_can_be_loaned_returned_and_loaned_again():
    library = Library()
    library.add_book("A", "Réseaux", 1)

    loan = library.borrow_book("U", "A")
    with pytest.raises(BookUnavailableError):
        library.borrow_book("V", "A")
    library.return_book(loan)
    library.borrow_book("V", "A")

    assert library.available_copies("A") == 0
