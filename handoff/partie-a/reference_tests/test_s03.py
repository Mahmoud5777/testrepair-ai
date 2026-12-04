import pytest

from library import BookNotFoundError, Library


def test_lookup_returns_dictionary_and_still_rejects_missing_id():
    library = Library()
    library.add_book("A", "Réseaux", 4)
    library.borrow_book("U", "A")

    assert library.find_book("A") == {"book_id": "A", "title": "Réseaux", "copies": 4}
    assert library.available_copies("A") == 3
    with pytest.raises(BookNotFoundError):
        library.find_book("missing")
