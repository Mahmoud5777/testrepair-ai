class DuplicateBookError(ValueError):
    pass


class Library:
    def __init__(self):
        self._books = {}

    def add_book(self, book_id, title):
        if book_id in self._books:
            raise DuplicateBookError(f"Book ID already exists: {book_id}")
        self._books[book_id] = title

    def get_book(self, book_id):
        return self._books[book_id]

    def count(self):
        return len(self._books)
