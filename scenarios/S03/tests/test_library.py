from library import Library


def test_lookup_returns_the_expected_book_fields():
    library = Library()
    library.add_book("B7", "Algorithmique", 3)

    result = library.find_book("B7")

    assert (result.book_id, result.title, result.copies) == ("B7", "Algorithmique", 3)


def test_new_book_has_its_initial_stock():
    library = Library()
    library.add_book("B2", "Git", 2)

    assert library.available_copies("B2") == 2
