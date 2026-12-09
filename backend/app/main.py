"""FastAPI application entrypoint for Purpose-Adaptive Strategic News Analysis Harness."""
from __future__ import annotations

from fastapi import FastAPI

from backend.app.api.v1 import create_v1_router
from backend.app.orchestration import AnalysisOrchestrator
from backend.app.repositories import InMemoryRepository


def create_app() -> FastAPI:
    app = FastAPI(
        title="Purpose-Adaptive Strategic News Analysis Harness API",
        version="1.0.0",
    )
    repo = InMemoryRepository()
    orchestrator = AnalysisOrchestrator(repo)
    app.include_router(create_v1_router(repo, orchestrator))

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "1.0.0"}

    return app


app = create_app()
