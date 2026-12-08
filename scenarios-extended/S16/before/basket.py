"""Panier limité en nombre de lignes."""

MAX_LINES = 20


class Basket:
    def __init__(self):
        self.lines = []

    def add(self, sku):
        if len(self.lines) >= MAX_LINES:
            raise OverflowError("basket is full")
        self.lines.append(sku)
