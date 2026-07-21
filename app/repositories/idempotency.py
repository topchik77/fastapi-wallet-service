from dataclasses import dataclass
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.idempotency import IdempotencyRecord


@dataclass(frozen=True)
class ClaimResult:
    is_owner: bool
    record: IdempotencyRecord | None = None


async def claim(
    session: AsyncSession,
    *,
    key: str,
    operation_type: str,
    payload_hash: str,
) -> ClaimResult:
    statement = (
        insert(IdempotencyRecord)
        .values(key=key, operation_type=operation_type, payload_hash=payload_hash)
        .on_conflict_do_nothing(index_elements=[IdempotencyRecord.key])
        .returning(IdempotencyRecord.key)
    )
    inserted_key = (await session.execute(statement)).scalar_one_or_none()
    if inserted_key is not None:
        return ClaimResult(is_owner=True)

    record = (
        await session.execute(select(IdempotencyRecord).where(IdempotencyRecord.key == key))
    ).scalar_one()
    return ClaimResult(is_owner=False, record=record)


async def complete(
    session: AsyncSession,
    *,
    key: str,
    status_code: int,
    response: dict[str, Any],
) -> None:
    await session.execute(
        update(IdempotencyRecord)
        .where(IdempotencyRecord.key == key)
        .values(status_code=status_code, response=response)
    )
