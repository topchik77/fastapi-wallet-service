import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict

from app.schemas.common import MoneyOutput
from app.schemas.operation import OperationResponse


class WalletCreate(BaseModel):
    metadata: dict[str, Any] | None = None


class WalletCreated(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    wallet_id: uuid.UUID
    balance: MoneyOutput
    created_at: datetime


class WalletDetail(WalletCreated):
    operations: list[OperationResponse]
