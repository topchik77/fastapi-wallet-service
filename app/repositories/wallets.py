import uuid

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.operation import Operation
from app.models.wallet import Wallet


async def get_wallet(session: AsyncSession, wallet_id: uuid.UUID) -> Wallet | None:
    return await session.get(Wallet, wallet_id)


async def lock_wallets(
    session: AsyncSession, wallet_ids: list[uuid.UUID]
) -> dict[uuid.UUID, Wallet]:
    ordered_ids = sorted(set(wallet_ids), key=str)
    result = await session.execute(
        select(Wallet).where(Wallet.id.in_(ordered_ids)).order_by(Wallet.id).with_for_update()
    )
    return {wallet.id: wallet for wallet in result.scalars()}


async def get_history(session: AsyncSession, wallet_id: uuid.UUID, limit: int) -> list[Operation]:
    result = await session.execute(
        select(Operation)
        .where(
            or_(
                Operation.from_wallet_id == wallet_id,
                Operation.to_wallet_id == wallet_id,
            )
        )
        .order_by(Operation.created_at.desc(), Operation.id.desc())
        .limit(limit)
    )
    return list(result.scalars())
