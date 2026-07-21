import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import RedirectResponse

from app.api.routes import router


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    logging.getLogger("uvicorn.error").info(
        "API ready: http://localhost:8000\n"
        "Swagger:   http://localhost:8000/docs\n"
        "Health:    http://localhost:8000/health"
    )
    yield


def create_app() -> FastAPI:
    application = FastAPI(title="Wallet Service", version="1.0.0", lifespan=lifespan)
    application.include_router(router)

    @application.get("/", include_in_schema=False)
    async def root() -> RedirectResponse:
        return RedirectResponse(url="/docs")

    return application


app = create_app()
