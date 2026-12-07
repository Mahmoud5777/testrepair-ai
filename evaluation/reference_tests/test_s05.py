import pytest

from library import Library, UnknownBookError


def test_new_exception_applies_only_to_an_unknown_book():
    book = {"id": "R5", "title": "Référence Bibliothèque"}
    library = Library([book])
    assert library.get_book("R5") == book
    with pytest.raises(UnknownBookError):
        library.get_book("absent")
