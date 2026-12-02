import pytest
from library import DuplicateBookError, Library


def test_duplicate_identifier_is_rejected():
    library = Library()
    library.add_book("B-001", "Algorithms")
    with pytest.raises(DuplicateBookError):
        library.add_book("B-001", "Different title")
    assert library.count() == 1
    assert library.get_book("B-001") == "Algorithms"


def test_unique_identifiers_are_accepted():
    library = Library()
    library.add_book("B-001", "Algorithms")
    library.add_book("B-002", "Databases")
    assert library.count() == 2
