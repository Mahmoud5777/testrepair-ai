from library import Library


def test_the_last_copy_remains_borrowable():
    library = Library()
    library.add_book("B7", "Algorithmique", 1)

    loan_id = library.borrow_book("U1", "B7")

    assert isinstance(loan_id, str)
    assert library.available_copies("B7") == 0


def test_new_book_has_its_initial_stock():
    library = Library()
    library.add_book("B2", "Git", 2)

    assert library.available_copies("B2") == 2
