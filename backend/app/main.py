from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.config import get_settings
from app.errors import register_error_handlers
from app.rate_limit import RateLimiter
from app.repositories import build_repository
from app.routers import analysis, analytics, chat, days, health, series


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    # El dataset se carga y valida una sola vez; si los datos son inválidos, la app no arranca.
    settings = get_settings()
    app.state.repository = build_repository(settings.data_path, settings.timezone)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="Disponibilidad de tiendas — API",
        version=__version__,
        lifespan=lifespan,
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )
    register_error_handlers(app)
    app.state.chat_limiter = RateLimiter(
        settings.chat_rate_limit, settings.chat_rate_window_seconds
    )
    app.include_router(health.router)
    for module in (series, analytics, days, analysis, chat):
        app.include_router(module.router, prefix="/api/v1")
    return app


app = create_app()
