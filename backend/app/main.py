"""FastAPI application entrypoint for Purpose-Adaptive Strategic News Analysis Harness."""
from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.app.api.v1 import create_v1_router
from backend.app.orchestration import AnalysisOrchestrator
from backend.app.repositories import InMemoryRepository


def create_app() -> FastAPI:
    app = FastAPI(
        title="Purpose-Adaptive Strategic News Analysis Harness API",
        version="1.0.0",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:3001",
            "http://127.0.0.1:3001",
            "http://localhost:3002",
            "http://127.0.0.1:3002",
        ],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    repo = InMemoryRepository()
    orchestrator = AnalysisOrchestrator(repo)
    app.include_router(create_v1_router(repo, orchestrator))

    @app.get("/health")
    def health():
        return {"status": "ok", "version": "1.0.0"}

    return app


app = create_app()
