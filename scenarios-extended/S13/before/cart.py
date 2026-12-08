"""Panier d'achat."""


class Cart:
    def __init__(self):
        self._lines = {}

    def add_item(self, sku, unit_price, quantity=1):
        if quantity <= 0:
            raise ValueError("quantity must be positive")
        _, current = self._lines.get(sku, (unit_price, 0))
        self._lines[sku] = (unit_price, current + quantity)

    def subtotal(self):
        return sum(price * qty for price, qty in self._lines.values())

    def count(self):
        return sum(qty for _, qty in self._lines.values())
