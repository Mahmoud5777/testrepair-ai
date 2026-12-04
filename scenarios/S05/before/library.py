class BookNotFoundError(Exception):
    pass


class Library:
    def __init__(self, books=None):
        self.books = {book["id"]: book for book in (books or [])}

    def get_book(self, book_id):
        if book_id not in self.books:
            raise BookNotFoundError(f"Book {book_id} not found")
        return self.books[book_id]
