"""FastAPI app factory."""
from __future__ import annotations

from fastapi import FastAPI

from .router import router


def create_app() -> FastAPI:
    app = FastAPI(title="Admin Academy Course Management", version="1.0.0")
    app.include_router(router)
    return app


app = create_app()
