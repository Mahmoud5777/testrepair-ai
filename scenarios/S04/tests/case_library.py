from library import Library


def test_find_existing_book():
    library = Library([{"id": "B001", "title": "Clean Code"}])
    assert library.find_book("B001") == {"id": "B001", "title": "Clean Code"}


def test_find_missing_book_returns_none():
    library = Library([])
    assert library.find_book("UNKNOWN") is None
