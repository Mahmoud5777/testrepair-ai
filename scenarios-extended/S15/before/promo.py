"""Codes promotionnels."""


class PromoCart:
    def __init__(self, total):
        self.total = float(total)
        self._applied = set()

    def apply_code(self, code):
        if code != "PROMO10" or code in self._applied:
            return False
        self._applied.add(code)
        self.total = round(self.total * 0.9, 2)
        return True
