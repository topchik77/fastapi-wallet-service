import asyncio
import uuid
from decimal import Decimal

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.db.session import SessionFactory
from app.main import create_app
from app.models.operation import Operation
from app.models.wallet import Wallet


async def create_wallet(client: AsyncClient, metadata: dict | None = None) -> dict:
    response = await client.post("/wallets", json={"metadata": metadata})
    assert response.status_code == 201
    return response.json()


async def deposit(client: AsyncClient, wallet_id: str, amount: str, key: str | None = None):
    return await client.post(
        f"/wallets/{wallet_id}/deposits",
        json={"amount": amount},
        headers={"Idempotency-Key": key or str(uuid.uuid4())},
    )


async def transfer(
    client: AsyncClient,
    source_id: str,
    destination_id: str,
    amount: str,
    key: str | None = None,
):
    return await client.post(
        "/transfers",
        json={
            "from_wallet_id": source_id,
            "to_wallet_id": destination_id,
            "amount": amount,
        },
        headers={"Idempotency-Key": key or str(uuid.uuid4())},
    )


@pytest.mark.asyncio
async def test_create_wallet_with_zero_balance(client: AsyncClient) -> None:
    wallet = await create_wallet(client, {"owner": "Alice"})

    assert wallet["balance"] == "0.00"
    assert wallet["wallet_id"]
    assert wallet["created_at"]


@pytest.mark.asyncio
async def test_successful_deposit(client: AsyncClient) -> None:
    wallet = await create_wallet(client)

    response = await deposit(client, wallet["wallet_id"], "125.50")

    assert response.status_code == 201
    assert response.json()["amount"] == "125.50"
    state = await client.get(f"/wallets/{wallet['wallet_id']}")
    assert state.json()["balance"] == "125.50"


@pytest.mark.asyncio
async def test_repeated_deposit_is_idempotent(client: AsyncClient) -> None:
    wallet = await create_wallet(client)
    key = "deposit-retry"

    first = await deposit(client, wallet["wallet_id"], "10.00", key)
    second = await deposit(client, wallet["wallet_id"], "10.00", key)

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    state = (await client.get(f"/wallets/{wallet['wallet_id']}")).json()
    assert state["balance"] == "10.00"
    assert len(state["operations"]) == 1


@pytest.mark.asyncio
async def test_parallel_same_key_deposit_executes_once(client: AsyncClient) -> None:
    wallet = await create_wallet(client)
    key = "parallel-deposit"

    first, second = await asyncio.gather(
        deposit(client, wallet["wallet_id"], "12.00", key),
        deposit(client, wallet["wallet_id"], "12.00", key),
    )

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    async with SessionFactory() as session:
        balance = await session.scalar(
            select(Wallet.balance).where(Wallet.id == uuid.UUID(wallet["wallet_id"]))
        )
        deposit_count = await session.scalar(
            select(func.count()).select_from(Operation).where(Operation.type == "deposit")
        )
    assert balance == Decimal("12.00")
    assert deposit_count == 1


@pytest.mark.asyncio
async def test_same_key_with_different_payload_conflicts(client: AsyncClient) -> None:
    wallet = await create_wallet(client)
    key = "reused-with-different-body"
    assert (await deposit(client, wallet["wallet_id"], "10.00", key)).status_code == 201

    conflict = await deposit(client, wallet["wallet_id"], "11.00", key)

    assert conflict.status_code == 409
    state = (await client.get(f"/wallets/{wallet['wallet_id']}")).json()
    assert state["balance"] == "10.00"


@pytest.mark.asyncio
async def test_successful_transfer(client: AsyncClient) -> None:
    source = await create_wallet(client)
    destination = await create_wallet(client)
    await deposit(client, source["wallet_id"], "100.00")

    response = await transfer(client, source["wallet_id"], destination["wallet_id"], "35.25")

    assert response.status_code == 201
    assert response.json()["type"] == "transfer"
    source_state = (await client.get(f"/wallets/{source['wallet_id']}")).json()
    destination_state = (await client.get(f"/wallets/{destination['wallet_id']}")).json()
    assert source_state["balance"] == "64.75"
    assert destination_state["balance"] == "35.25"


@pytest.mark.asyncio
async def test_insufficient_balance(client: AsyncClient) -> None:
    source = await create_wallet(client)
    destination = await create_wallet(client)

    response = await transfer(client, source["wallet_id"], destination["wallet_id"], "0.01")

    assert response.status_code == 409
    assert response.json() == {"detail": "Insufficient funds"}


@pytest.mark.asyncio
async def test_transfer_to_same_wallet(client: AsyncClient) -> None:
    wallet = await create_wallet(client)

    response = await transfer(client, wallet["wallet_id"], wallet["wallet_id"], "1.00")

    assert response.status_code == 422


@pytest.mark.asyncio
@pytest.mark.parametrize("amount", ["0", "-1.00", "1.001"])
async def test_invalid_amounts_are_rejected(client: AsyncClient, amount: str) -> None:
    source = await create_wallet(client)
    destination = await create_wallet(client)

    response = await transfer(client, source["wallet_id"], destination["wallet_id"], amount)

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_two_concurrent_transfers_cannot_overdraw(client: AsyncClient) -> None:
    source = await create_wallet(client)
    first_destination = await create_wallet(client)
    second_destination = await create_wallet(client)
    await deposit(client, source["wallet_id"], "100.00")

    responses = await asyncio.gather(
        transfer(client, source["wallet_id"], first_destination["wallet_id"], "100.00", "a"),
        transfer(client, source["wallet_id"], second_destination["wallet_id"], "100.00", "b"),
    )

    assert sorted(response.status_code for response in responses) == [201, 409]
    wallet_ids = [
        uuid.UUID(source["wallet_id"]),
        uuid.UUID(first_destination["wallet_id"]),
        uuid.UUID(second_destination["wallet_id"]),
    ]
    async with SessionFactory() as session:
        balances = list(
            (
                await session.execute(
                    select(Wallet.balance).where(Wallet.id.in_(wallet_ids)).order_by(Wallet.id)
                )
            ).scalars()
        )
        transfer_count = await session.scalar(
            select(func.count()).select_from(Operation).where(Operation.type == "transfer")
        )
    assert all(balance >= Decimal("0.00") for balance in balances)
    assert sum(balances, Decimal("0.00")) == Decimal("100.00")
    assert transfer_count == 1


@pytest.mark.asyncio
async def test_parallel_same_idempotency_key_executes_once(client: AsyncClient) -> None:
    source = await create_wallet(client)
    destination = await create_wallet(client)
    await deposit(client, source["wallet_id"], "100.00")
    key = "parallel-transfer"

    first, second = await asyncio.gather(
        transfer(client, source["wallet_id"], destination["wallet_id"], "40.00", key),
        transfer(client, source["wallet_id"], destination["wallet_id"], "40.00", key),
    )

    assert first.status_code == second.status_code == 201
    assert first.json() == second.json()
    async with SessionFactory() as session:
        source_balance = await session.scalar(
            select(Wallet.balance).where(Wallet.id == uuid.UUID(source["wallet_id"]))
        )
        destination_balance = await session.scalar(
            select(Wallet.balance).where(Wallet.id == uuid.UUID(destination["wallet_id"]))
        )
        transfer_count = await session.scalar(
            select(func.count()).select_from(Operation).where(Operation.type == "transfer")
        )
    assert source_balance == Decimal("60.00")
    assert destination_balance == Decimal("40.00")
    assert transfer_count == 1


@pytest.mark.asyncio
async def test_history_contains_one_logical_transfer_for_both_wallets(client: AsyncClient) -> None:
    source = await create_wallet(client)
    destination = await create_wallet(client)
    deposit_response = await deposit(client, source["wallet_id"], "20.00")
    transfer_response = await transfer(
        client, source["wallet_id"], destination["wallet_id"], "5.00"
    )

    source_history = (await client.get(f"/wallets/{source['wallet_id']}?limit=10")).json()
    destination_history = (await client.get(f"/wallets/{destination['wallet_id']}?limit=10")).json()

    assert [item["operation_id"] for item in source_history["operations"]] == [
        transfer_response.json()["operation_id"],
        deposit_response.json()["operation_id"],
    ]
    assert destination_history["operations"] == [transfer_response.json()]


@pytest.mark.asyncio
@pytest.mark.parametrize("limit", [9, 101])
async def test_limit_validation(client: AsyncClient, limit: int) -> None:
    wallet = await create_wallet(client)

    response = await client.get(f"/wallets/{wallet['wallet_id']}?limit={limit}")

    assert response.status_code == 422


@pytest.mark.asyncio
async def test_data_survives_api_application_recreation(client: AsyncClient) -> None:
    wallet = await create_wallet(client)
    await deposit(client, wallet["wallet_id"], "7.00", "before-restart")

    restarted_app = create_app()
    async with LifespanManager(restarted_app):
        async with AsyncClient(
            transport=ASGITransport(app=restarted_app), base_url="http://testserver"
        ) as restarted_client:
            response = await restarted_client.get(f"/wallets/{wallet['wallet_id']}")

    assert response.status_code == 200
    assert response.json()["balance"] == "7.00"


@pytest.mark.asyncio
async def test_root_docs_and_health(client: AsyncClient) -> None:
    root = await client.get("/", follow_redirects=False)
    docs = await client.get("/docs")
    health = await client.get("/health")

    assert root.status_code == 307
    assert root.headers["location"] == "/docs"
    assert docs.status_code == 200
    assert health.json() == {"status": "ok"}
