from promo import PromoCart


def test_promo_gives_ten_percent():
    cart = PromoCart(100)
    assert cart.apply_code("PROMO10") is True
    assert cart.total == 90.0


def test_promo_is_applied_only_once():
    cart = PromoCart(100)
    assert cart.apply_code("PROMO10") is True
    assert cart.apply_code("PROMO10") is False
    assert cart.total == 90.0


def test_unknown_code_changes_nothing():
    cart = PromoCart(100)
    assert cart.apply_code("FREE") is False
    assert cart.total == 100.0
