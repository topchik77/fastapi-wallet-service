import uuid
from datetime import datetime

from pydantic import BaseModel

from app.schemas.common import Money, MoneyOutput


class DepositCreate(BaseModel):
    amount: Money


class TransferCreate(BaseModel):
    from_wallet_id: uuid.UUID
    to_wallet_id: uuid.UUID
    amount: Money


class OperationResponse(BaseModel):
    operation_id: uuid.UUID
    type: str
    amount: MoneyOutput
    from_wallet_id: uuid.UUID | None
    to_wallet_id: uuid.UUID
    created_at: datetime
