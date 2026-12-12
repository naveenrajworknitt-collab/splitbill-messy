import pytest

from app.currency_utils import format_paise, parse_paise
from app.exceptions import InvalidInput
from app.settlement_engine import balances_for


@pytest.mark.parametrize(
    ("amount", "paise", "canonical"),
    [
        ("0.00", 0, "0.00"),
        ("0007.01", 701, "7.01"),
        ("9007199254740993.97", 900719925474099397, "9007199254740993.97"),
    ],
)
def test_currency_converts_exactly_to_and_from_paise(amount, paise, canonical):
    assert parse_paise(amount) == paise
    assert format_paise(paise) == canonical


@pytest.mark.parametrize("amount", ["₹10.00", "１２.５０", "10.999", " 10.00 "])
def test_currency_rejects_noncanonical_syntax(amount):
    with pytest.raises(InvalidInput, match="two decimal places"):
        parse_paise(amount)


@pytest.mark.parametrize("amount", ["0.01", "1.50", "2.00", "5.99", "100.00", "101.25"])
@pytest.mark.parametrize("order", [["Asha", "Rhea", "Dev"], ["Dev", "Asha", "Rhea"]])
def test_allocations_conserve_the_exact_expense_for_each_payer(amount, order):
    for payer in order:
        expense = {"payer": payer, "amount": amount, "participants": order}
        balances = balances_for([expense], order)
        assert sum(balances.values()) == 0
        assert balances[payer] >= 0
        assert all(balances[member] <= 0 for member in order if member != payer)
