import pytest

from basket import Basket


def test_basket_accepts_lines_up_to_the_limit():
    basket = Basket()
    for index in range(20):
        basket.add(f"SKU{index}")
    assert len(basket.lines) == 20


def test_basket_refuses_a_line_beyond_the_limit():
    basket = Basket()
    for index in range(20):
        basket.add(f"SKU{index}")
    with pytest.raises(OverflowError):
        basket.add("EXTRA")
    assert len(basket.lines) == 20
