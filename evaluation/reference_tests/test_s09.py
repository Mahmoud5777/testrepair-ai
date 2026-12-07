import pytest

from library import DuplicateBookError, Library


def test_duplicate_preserves_original_entry():
    catalog = Library()
    catalog.add_book("R9", "Titre d’origine")
    with pytest.raises(DuplicateBookError):
        catalog.add_book("R9", "Autre titre")
    assert catalog.count() == 1
    assert catalog.get_book("R9") == "Titre d’origine"
