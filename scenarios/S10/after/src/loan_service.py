class AlreadyReturnedError(ValueError):
    pass


class LoanService:
    def __init__(self, total_copies=2):
        self.total_copies = total_copies
        self.available_copies = total_copies
        self._active_loans = set()

    def borrow(self, loan_id):
        if self.available_copies <= 0:
            raise ValueError("No copies available")
        self.available_copies -= 1
        self._active_loans.add(loan_id)

    def return_book(self, loan_id):
        # Regression: stock is incremented even for an inactive/already returned loan.
        self._active_loans.discard(loan_id)
        self.available_copies += 1
