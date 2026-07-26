from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from commerce_ai_api.api.routes.auth import router as auth_router
from commerce_ai_api.api.routes.health import router as health_router
from commerce_ai_api.api.routes.imports import router as imports_router
from commerce_ai_api.api.routes.products import router as products_router
from commerce_ai_api.api.routes.readiness import router as readiness_router
from commerce_ai_api.api.routes.search import router as search_router
from commerce_ai_api.core.config import get_settings
from commerce_ai_api.db.session import dispose_database_runtime
from commerce_ai_api.db.model_registry import load_persistence_models


@asynccontextmanager
async def application_lifespan(_app: FastAPI):
    try:
        yield
    finally:
        dispose_database_runtime()


def create_app() -> FastAPI:
    load_persistence_models()
    settings = get_settings()
    app = FastAPI(title=settings.api_name, version=settings.api_version, lifespan=application_lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.web_origin],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(auth_router)
    app.include_router(health_router)
    app.include_router(imports_router)
    app.include_router(products_router)
    app.include_router(readiness_router)
    app.include_router(search_router)
    return app


app = create_app()

