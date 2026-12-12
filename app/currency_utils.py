from decimal import Decimal

from app.exceptions import InvalidInput

PAISE_PER_RUPEE = 100


def parse_paise(value: object) -> int:
    if not isinstance(value, str) or not value.isascii():
        raise InvalidInput("amount must be a rupee string with two decimal places")
    rupees, _, paise = value.partition(".")
    if not rupees.isdecimal() or len(paise) != 2 or not paise.isdecimal():
        raise InvalidInput("amount must be a rupee string with two decimal places")
    try:
        return int(rupees) * PAISE_PER_RUPEE + int(paise)
    except ValueError as exc:
        raise InvalidInput("amount is too large") from exc


def format_paise(amount: int) -> str:
    rupees, paise = divmod(abs(amount), PAISE_PER_RUPEE)
    sign = "-" if amount < 0 else ""
    return f"{sign}{Decimal(rupees):f}.{paise:02d}"
