import pytest

from library import BookNotFoundError, Library


def test_renamed_lookup_keeps_book_identity_and_unknown_book_error():
    library = Library()
    library.add_book("A", "Réseaux", 1)
    library.add_book("B", "Compilation", 4)

    matched = library.get_book("B")

    assert matched.book_id == "B"
    assert matched.title == "Compilation"
    assert matched.copies == 4
    with pytest.raises(BookNotFoundError):
        library.get_book("missing")
