import pytest

from cart import Cart


def test_add_item_updates_subtotal_and_count():
    cart = Cart()
    cart.add_item("A1", 10.0, 2)
    cart.add_item("B2", 5.0)
    assert cart.subtotal() == 25.0
    assert cart.count() == 3


def test_add_item_rejects_non_positive_quantity():
    cart = Cart()
    with pytest.raises(ValueError):
        cart.add_item("A1", 10.0, 0)
    assert cart.count() == 0
