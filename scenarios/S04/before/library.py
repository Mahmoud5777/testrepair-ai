class Library:
    def __init__(self, books=None):
        self.books = list(books or [])

    def find_book(self, book_id):
        for book in self.books:
            if book["id"] == book_id:
                return book
        return None
