import pytest
from library import BookNotFoundError, Library


def test_get_existing_book():
    library = Library([{"id": "B001", "title": "Clean Code"}])
    assert library.get_book("B001")["title"] == "Clean Code"


def test_get_unknown_book_raises_documented_exception():
    library = Library([])
    with pytest.raises(BookNotFoundError):
        library.get_book("MISSING")
