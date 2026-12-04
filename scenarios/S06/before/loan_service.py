class LoanLimitExceeded(Exception):
    pass


class LoanService:
    MAX_ACTIVE_LOANS = 3

    def __init__(self):
        self.active_loans = {}

    def borrow(self, member_id, book_id):
        loans = self.active_loans.setdefault(member_id, [])
        if len(loans) >= self.MAX_ACTIVE_LOANS:
            raise LoanLimitExceeded("Maximum active loans reached")
        loans.append(book_id)
        return True
