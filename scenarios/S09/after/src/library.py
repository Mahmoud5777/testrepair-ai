class DuplicateBookError(ValueError):
    pass


class Library:
    def __init__(self):
        self._books = {}

    def add_book(self, book_id, title):
        # Regression: duplicate identifiers overwrite the existing entry.
        self._books[book_id] = title

    def get_book(self, book_id):
        return self._books[book_id]

    def count(self):
        return len(self._books)
