"""Calcul des frais de livraison."""

FREE_SHIPPING_THRESHOLD = 80.0
FLAT_FEE = 5.0


def shipping_cost(subtotal):
    if subtotal < 0:
        raise ValueError("subtotal cannot be negative")
    return 0.0 if subtotal >= FREE_SHIPPING_THRESHOLD else FLAT_FEE
