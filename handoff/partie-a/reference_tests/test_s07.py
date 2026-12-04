from library import Library


def test_loans_decrease_availability_without_affecting_other_books():
    library = Library()
    library.add_book("A", "Réseaux", 2)
    library.add_book("B", "Compilation", 5)

    loan = library.borrow_book("U", "A")

    assert library.available_copies("A") == 1
    assert library.available_copies("B") == 5
    library.return_book(loan)
    assert library.available_copies("A") == 2
