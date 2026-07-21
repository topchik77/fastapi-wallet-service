from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.schemas.operation import DepositCreate


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("1", Decimal("1.00")), ("1.2", Decimal("1.20")), ("1.20", Decimal("1.20"))],
)
def test_money_is_normalized(raw: str, expected: Decimal) -> None:
    assert DepositCreate(amount=raw).amount == expected


@pytest.mark.parametrize("raw", ["0", "-0.01", "1.001", "NaN", "Infinity", True])
def test_invalid_money_is_rejected(raw: object) -> None:
    with pytest.raises(ValidationError):
        DepositCreate(amount=raw)
