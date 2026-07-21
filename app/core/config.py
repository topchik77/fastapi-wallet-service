import os

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+asyncpg://wallet:wallet@localhost:5432/wallet",
)
