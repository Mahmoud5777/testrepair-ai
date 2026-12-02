import pytest
from loan_service import AlreadyReturnedError, LoanService


def test_returning_same_loan_twice_is_rejected_without_stock_change():
    service = LoanService(total_copies=1)
    service.borrow("L-001")
    service.return_book("L-001")
    assert service.available_copies == 1

    with pytest.raises(AlreadyReturnedError):
        service.return_book("L-001")

    assert service.available_copies == 1
    assert service.available_copies <= service.total_copies


def test_return_of_active_loan_increases_stock_once():
    service = LoanService(total_copies=2)
    service.borrow("L-002")
    assert service.available_copies == 1
    service.return_book("L-002")
    assert service.available_copies == 2
