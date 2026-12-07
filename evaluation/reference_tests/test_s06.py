import pytest

from loan_service import LoanLimitExceeded, LoanService


def test_five_loans_are_allowed_and_sixth_preserves_active_loans():
    service = LoanService()
    accepted = [f"R{i}" for i in range(5)]
    for identifier in accepted:
        assert service.borrow("M", identifier) is True
    with pytest.raises(LoanLimitExceeded):
        service.borrow("M", "refused")
    assert service.active_loans["M"] == accepted
    assert service.borrow("other-member", "refused") is True
