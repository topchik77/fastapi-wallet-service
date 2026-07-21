from decimal import Decimal
from typing import Annotated, Any

from pydantic import BeforeValidator, PlainSerializer


def validate_money(value: Any) -> Decimal:
    if isinstance(value, bool):
        raise ValueError("amount must be a decimal number")
    try:
        amount = Decimal(str(value))
    except (ArithmeticError, ValueError) as exc:
        raise ValueError("amount must be a decimal number") from exc
    if not amount.is_finite():
        raise ValueError("amount must be finite")
    if amount.as_tuple().exponent < -2:
        raise ValueError("amount must have at most two decimal places")
    if amount <= 0:
        raise ValueError("amount must be greater than zero")
    if amount.adjusted() > 17:
        raise ValueError("amount exceeds NUMERIC(20, 2)")
    return amount.quantize(Decimal("0.01"))


Money = Annotated[
    Decimal,
    BeforeValidator(validate_money),
    PlainSerializer(lambda value: format(value, ".2f"), return_type=str),
]


MoneyOutput = Annotated[
    Decimal,
    PlainSerializer(lambda value: format(value, ".2f"), return_type=str),
]
