class Catalog:
    def describe(self, book):
        # New representation observed in the implementation.
        # The supplied requirements do not define migration/compatibility rules.
        return {
            "book_id": book["id"],
            "name": book["title"],
            "availability": "unknown"
        }
