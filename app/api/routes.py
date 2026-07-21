import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from fastapi.responses import JSONResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_session
from app.schemas.operation import DepositCreate, OperationResponse, TransferCreate
from app.schemas.wallet import WalletCreate, WalletCreated, WalletDetail
from app.services.idempotency import IdempotencyConflictError
from app.services.wallets import (
    PersistenceConflictError,
    create_wallet,
    deposit,
    get_wallet_detail,
    transfer,
)

router = APIRouter()
Session = Annotated[AsyncSession, Depends(get_session)]
IdempotencyKey = Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=255)]


def _validated_key(key: str) -> str:
    if not key.strip():
        raise HTTPException(status_code=422, detail="Idempotency-Key must not be blank")
    return key


@router.get("/health", tags=["system"])
async def health() -> dict[str, str]:
    return {"status": "ok"}


@router.post("/wallets", response_model=WalletCreated, status_code=201, tags=["wallets"])
async def create_wallet_endpoint(body: WalletCreate, session: Session) -> WalletCreated:
    try:
        return await create_wallet(session, body.metadata)
    except PersistenceConflictError as exc:
        logging.exception("Failed to create wallet")
        raise HTTPException(status_code=409, detail="Database conflict") from exc


@router.get("/wallets/{wallet_id}", response_model=WalletDetail, tags=["wallets"])
async def get_wallet_endpoint(
    wallet_id: uuid.UUID,
    session: Session,
    limit: Annotated[int, Query(ge=10, le=100)] = 10,
) -> WalletDetail:
    wallet = await get_wallet_detail(session, wallet_id, limit)
    if wallet is None:
        raise HTTPException(status_code=404, detail="Wallet not found")
    return wallet


@router.post(
    "/wallets/{wallet_id}/deposits",
    response_model=OperationResponse,
    status_code=201,
    tags=["wallets"],
)
async def deposit_endpoint(
    wallet_id: uuid.UUID,
    body: DepositCreate,
    session: Session,
    idempotency_key: IdempotencyKey,
) -> JSONResponse:
    try:
        result = await deposit(
            session,
            wallet_id=wallet_id,
            amount=body.amount,
            idempotency_key=_validated_key(idempotency_key),
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=409, detail="Idempotency-Key was already used with a different request"
        ) from exc
    except PersistenceConflictError as exc:
        logging.exception("Deposit transaction failed")
        raise HTTPException(status_code=409, detail="Database conflict") from exc
    return JSONResponse(status_code=result.status_code, content=result.response)


@router.post("/transfers", response_model=OperationResponse, status_code=201, tags=["transfers"])
async def transfer_endpoint(
    body: TransferCreate,
    session: Session,
    idempotency_key: IdempotencyKey,
) -> JSONResponse:
    try:
        result = await transfer(
            session,
            from_wallet_id=body.from_wallet_id,
            to_wallet_id=body.to_wallet_id,
            amount=body.amount,
            idempotency_key=_validated_key(idempotency_key),
        )
    except IdempotencyConflictError as exc:
        raise HTTPException(
            status_code=409, detail="Idempotency-Key was already used with a different request"
        ) from exc
    except PersistenceConflictError as exc:
        logging.exception("Transfer transaction failed")
        raise HTTPException(status_code=409, detail="Database conflict") from exc
    return JSONResponse(status_code=result.status_code, content=result.response)
