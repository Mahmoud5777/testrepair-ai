from catalog.library import Library


def test_moved_library_finds_only_existing_books():
    book = {"id": "REF-14", "title": "Référence Catalogue"}
    catalog = Library([book])
    assert catalog.find_book("REF-14") == book
    assert catalog.find_book("REF-99") is None
