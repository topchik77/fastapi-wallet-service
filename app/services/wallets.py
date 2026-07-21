import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operation import Operation
from app.models.wallet import Wallet
from app.repositories import idempotency as idempotency_repository
from app.repositories import wallets as wallet_repository
from app.schemas.operation import OperationResponse
from app.schemas.wallet import WalletCreated, WalletDetail
from app.services.idempotency import StoredResult, claim_request


@dataclass(frozen=True)
class ServiceResult:
    status_code: int
    response: dict[str, Any]


class PersistenceConflictError(Exception):
    pass


def _operation_payload(operation: Operation) -> dict[str, Any]:
    response = OperationResponse(
        operation_id=operation.id,
        type=operation.type,
        amount=operation.amount,
        from_wallet_id=operation.from_wallet_id,
        to_wallet_id=operation.to_wallet_id,
        created_at=operation.created_at,
    )
    return jsonable_encoder(response.model_dump(mode="json"))


async def create_wallet(session: AsyncSession, metadata: dict[str, Any] | None) -> WalletCreated:
    wallet = Wallet(metadata_=metadata)
    try:
        async with session.begin():
            session.add(wallet)
            await session.flush()
            await session.refresh(wallet)
    except IntegrityError as exc:
        await session.rollback()
        raise PersistenceConflictError from exc
    return WalletCreated(wallet_id=wallet.id, balance=wallet.balance, created_at=wallet.created_at)


async def get_wallet_detail(
    session: AsyncSession, wallet_id: uuid.UUID, limit: int
) -> WalletDetail | None:
    wallet = await wallet_repository.get_wallet(session, wallet_id)
    if wallet is None:
        return None
    operations = await wallet_repository.get_history(session, wallet_id, limit)
    return WalletDetail(
        wallet_id=wallet.id,
        balance=wallet.balance,
        created_at=wallet.created_at,
        operations=[
            OperationResponse(
                operation_id=operation.id,
                type=operation.type,
                amount=operation.amount,
                from_wallet_id=operation.from_wallet_id,
                to_wallet_id=operation.to_wallet_id,
                created_at=operation.created_at,
            )
            for operation in operations
        ],
    )


async def deposit(
    session: AsyncSession,
    *,
    wallet_id: uuid.UUID,
    amount: Decimal,
    idempotency_key: str,
) -> ServiceResult:
    request_payload = {"wallet_id": str(wallet_id), "amount": format(amount, ".2f")}
    try:
        async with session.begin():
            claim = await claim_request(
                session,
                key=idempotency_key,
                operation_type="deposit",
                payload=request_payload,
            )
            if isinstance(claim, StoredResult):
                return ServiceResult(claim.status_code, claim.response)

            wallets = await wallet_repository.lock_wallets(session, [wallet_id])
            wallet = wallets.get(wallet_id)
            if wallet is None:
                result = ServiceResult(404, {"detail": "Wallet not found"})
            else:
                wallet.balance += amount
                operation = Operation(type="deposit", amount=amount, to_wallet_id=wallet_id)
                session.add(operation)
                await session.flush()
                await session.refresh(operation)
                result = ServiceResult(201, _operation_payload(operation))

            await idempotency_repository.complete(
                session,
                key=idempotency_key,
                status_code=result.status_code,
                response=result.response,
            )
            return result
    except IntegrityError as exc:
        await session.rollback()
        raise PersistenceConflictError from exc


async def transfer(
    session: AsyncSession,
    *,
    from_wallet_id: uuid.UUID,
    to_wallet_id: uuid.UUID,
    amount: Decimal,
    idempotency_key: str,
) -> ServiceResult:
    request_payload = {
        "from_wallet_id": str(from_wallet_id),
        "to_wallet_id": str(to_wallet_id),
        "amount": format(amount, ".2f"),
    }
    try:
        async with session.begin():
            claim = await claim_request(
                session,
                key=idempotency_key,
                operation_type="transfer",
                payload=request_payload,
            )
            if isinstance(claim, StoredResult):
                return ServiceResult(claim.status_code, claim.response)

            if from_wallet_id == to_wallet_id:
                result = ServiceResult(
                    422, {"detail": "Source and destination wallets must differ"}
                )
            else:
                wallets = await wallet_repository.lock_wallets(
                    session, [from_wallet_id, to_wallet_id]
                )
                if len(wallets) != 2:
                    result = ServiceResult(404, {"detail": "Wallet not found"})
                else:
                    source = wallets[from_wallet_id]
                    destination = wallets[to_wallet_id]
                    if source.balance < amount:
                        result = ServiceResult(409, {"detail": "Insufficient funds"})
                    else:
                        source.balance -= amount
                        destination.balance += amount
                        operation = Operation(
                            type="transfer",
                            amount=amount,
                            from_wallet_id=from_wallet_id,
                            to_wallet_id=to_wallet_id,
                        )
                        session.add(operation)
                        await session.flush()
                        await session.refresh(operation)
                        result = ServiceResult(201, _operation_payload(operation))

            await idempotency_repository.complete(
                session,
                key=idempotency_key,
                status_code=result.status_code,
                response=result.response,
            )
            return result
    except IntegrityError as exc:
        await session.rollback()
        raise PersistenceConflictError from exc
