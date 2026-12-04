import pytest
from loan_service import LoanLimitExceeded, LoanService


def test_member_can_have_at_most_three_active_loans():
    service = LoanService()
    for index in range(3):
        assert service.borrow("M001", f"B{index}") is True

    with pytest.raises(LoanLimitExceeded):
        service.borrow("M001", "B003")


def test_rejected_loan_is_not_added():
    service = LoanService()
    for index in range(3):
        service.borrow("M001", f"B{index}")

    with pytest.raises(LoanLimitExceeded):
        service.borrow("M001", "B003")

    assert len(service.active_loans["M001"]) == 3
