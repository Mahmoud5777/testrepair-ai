from library import Library


def test_keyword_sets_the_initial_stock():
    library = Library()
    library.add_book("B7", "Algorithmique", copies=3)

    assert library.available_copies("B7") == 3


def test_new_book_has_its_initial_stock():
    library = Library()
    library.add_book("B2", "Git", 2)

    assert library.available_copies("B2") == 2
