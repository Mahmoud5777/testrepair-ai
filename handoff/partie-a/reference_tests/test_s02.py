from library import Library


def test_named_quantity_remains_the_stock_total_through_a_loan():
    library = Library()
    library.add_book("A", "Réseaux", quantity=4)

    assert library.available_copies("A") == 4
    loan = library.borrow_book("U", "A")
    assert library.available_copies("A") == 3
    library.return_book(loan)
    assert library.available_copies("A") == 4
