import pytest

from shipping import shipping_cost


def test_fee_below_threshold():
    assert shipping_cost(49.99) == 5.0
    assert shipping_cost(0) == 5.0


def test_free_shipping_from_threshold():
    assert shipping_cost(50.0) == 0.0
    assert shipping_cost(120.0) == 0.0


def test_negative_subtotal_is_rejected():
    with pytest.raises(ValueError):
        shipping_cost(-1)
