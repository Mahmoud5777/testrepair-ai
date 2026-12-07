import pytest

from loan_service import AlreadyReturnedError, LoanService


def test_return_is_allowed_exactly_once():
    service = LoanService(total_copies=3)
    service.borrow("R10")
    service.return_book("R10")
    assert service.available_copies == 3
    with pytest.raises(AlreadyReturnedError):
        service.return_book("R10")
    assert service.available_copies == service.total_copies == 3
