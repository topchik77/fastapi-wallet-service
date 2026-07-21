import hashlib
import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.repositories import idempotency as repository


@dataclass(frozen=True)
class StoredResult:
    status_code: int
    response: dict[str, Any]


class IdempotencyConflictError(Exception):
    pass


def payload_hash(payload: dict[str, Any]) -> str:
    normalized = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(normalized.encode()).hexdigest()


async def claim_request(
    session: AsyncSession,
    *,
    key: str,
    operation_type: str,
    payload: dict[str, Any],
) -> bool | StoredResult:
    digest = payload_hash(payload)
    result = await repository.claim(
        session,
        key=key,
        operation_type=operation_type,
        payload_hash=digest,
    )
    if result.is_owner:
        return True

    record = result.record
    if record is None or record.operation_type != operation_type or record.payload_hash != digest:
        raise IdempotencyConflictError
    if record.status_code is None or record.response is None:
        raise RuntimeError("Committed idempotency record is incomplete")
    return StoredResult(status_code=record.status_code, response=record.response)
