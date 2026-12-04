from library import Library


def test_borrowing_reduces_stock_by_one():
    library = Library()
    library.add_book("B7", "Algorithmique", 3)
    before = library.available_copies("B7")

    library.borrow_book("U1", "B7")

    assert library.available_copies("B7") == before - 1


def test_new_book_has_its_initial_stock():
    library = Library()
    library.add_book("B2", "Git", 2)

    assert library.available_copies("B2") == 2
