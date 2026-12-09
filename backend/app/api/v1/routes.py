"""
Versioned REST API v1 (Document 2 Section 17)
=============================================
Implements all 14 versioned endpoints:
  POST   /api/v1/articles
  GET    /api/v1/articles/{article_id}
  POST   /api/v1/analyses
  GET    /api/v1/analyses/{analysis_id}
  POST   /api/v1/analyses/{analysis_id}/run
  POST   /api/v1/analyses/{analysis_id}/change-purpose
  GET    /api/v1/analyses/{analysis_id}/claims
  GET    /api/v1/analyses/{analysis_id}/evidence
  GET    /api/v1/analyses/{analysis_id}/hypotheses
  GET    /api/v1/analyses/{analysis_id}/actors
  GET    /api/v1/analyses/{analysis_id}/games
  GET    /api/v1/analyses/{analysis_id}/scenarios
  POST   /api/v1/analyses/{analysis_id}/feedback
  GET    /api/v1/analyses/{analysis_id}/report
"""
from __future__ import annotations

import datetime
from typing import Any, Dict, Optional

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from backend.app.contracts import PurposeType
from backend.app.modules.ingestion import detect_duplicate, ingest_text, ingest_url, validate_safe_url
from backend.app.orchestration import AnalysisOrchestrator
from backend.app.repositories import InMemoryRepository
from backend.app.services import generate_report


class ArticleCreateRequest(BaseModel):
    raw_content: Optional[str] = None
    title: Optional[str] = None
    requested_url: Optional[str] = None
    acquisition_mode: str = "MANUAL_TEXT"


class ArticleFetchRequest(BaseModel):
    url: str = Field(..., min_length=1)
    title: Optional[str] = None


class AnalysisCreateRequest(BaseModel):
    article_id: str = Field(..., min_length=1)
    purpose: PurposeType = PurposeType.STRATEGIC_ANALYSIS


class ChangePurposeRequest(BaseModel):
    purpose: PurposeType
    reason: str = ""


class FeedbackRequest(BaseModel):
    target_id: str = Field(..., min_length=1)
    comment: str = Field(..., min_length=1)
    analyst_action: str = "NOTE"


def create_v1_router(repo: InMemoryRepository, orchestrator: AnalysisOrchestrator) -> APIRouter:
    router = APIRouter(prefix="/api/v1", tags=["v1"])

    @router.post("/articles/fetch")
    def fetch_article_url(req: ArticleFetchRequest) -> Dict[str, Any]:
        try:
            art, status = ingest_url(req.url, title=req.title)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if art is None:
            raise HTTPException(status_code=502, detail=status.get("error") or status.get("retrieval_status"))
        dup_id = detect_duplicate(art, repo.hash_to_article_id)
        if dup_id:
            existing = repo.get_article(dup_id)
            return {
                "duplicate": True,
                "retrieval": status,
                "article": existing.model_dump(mode="json") if existing else art.model_dump(mode="json"),
            }
        repo.save_article(art)
        return {"duplicate": False, "retrieval": status, "article": art.model_dump(mode="json")}

    @router.post("/articles")
    def create_article(req: ArticleCreateRequest) -> Dict[str, Any]:
        raw = (req.raw_content or "").strip()
        if not raw:
            if not req.requested_url:
                raise HTTPException(status_code=422, detail="Either raw_content or requested_url must be provided")
            try:
                art, status = ingest_url(req.requested_url, title=req.title)
            except ValueError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc
            if art is None:
                raise HTTPException(status_code=502, detail=status.get("error") or status.get("retrieval_status"))
        else:
            if req.requested_url:
                try:
                    validate_safe_url(req.requested_url)
                except ValueError as exc:
                    raise HTTPException(status_code=400, detail=str(exc)) from exc
            art = ingest_text(
                raw_content=raw,
                title=req.title,
                requested_url=req.requested_url,
                acquisition_mode=req.acquisition_mode,
            )
        dup_id = detect_duplicate(art, repo.hash_to_article_id)
        if dup_id:
            existing = repo.get_article(dup_id)
            return {"duplicate": True, "article": existing.model_dump(mode="json") if existing else art.model_dump(mode="json")}
        repo.save_article(art)
        return {"duplicate": False, "article": art.model_dump(mode="json")}

    @router.get("/articles/{article_id}")
    def get_article(article_id: str) -> Dict[str, Any]:
        art = repo.get_article(article_id)
        if art is None:
            raise HTTPException(status_code=404, detail=f"Article not found: {article_id}")
        return art.model_dump(mode="json")

    @router.post("/analyses")
    def create_analysis(req: AnalysisCreateRequest) -> Dict[str, Any]:
        try:
            an = orchestrator.create_analysis(req.article_id, req.purpose)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return an.model_dump(mode="json")

    @router.get("/analyses/{analysis_id}")
    def get_analysis(analysis_id: str) -> Dict[str, Any]:
        an = repo.get_analysis(analysis_id)
        if an is None:
            raise HTTPException(status_code=404, detail=f"Analysis not found: {analysis_id}")
        return {
            "analysis": an.model_dump(mode="json"),
            "frame_history": repo.frame_history.get(analysis_id, []),
            "prior_bundles_count": len(repo.prior_bundles.get(analysis_id, [])),
        }

    @router.post("/analyses/{analysis_id}/run")
    def run_analysis(analysis_id: str) -> Dict[str, Any]:
        try:
            run = orchestrator.run(analysis_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return run.model_dump(mode="json")

    @router.post("/analyses/{analysis_id}/change-purpose")
    def change_analysis_purpose(analysis_id: str, req: ChangePurposeRequest) -> Dict[str, Any]:
        try:
            updated = orchestrator.switch_purpose(analysis_id, req.purpose, reason=req.reason)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {
            "analysis": updated.model_dump(mode="json"),
            "frame_history": repo.frame_history.get(analysis_id, []),
            "prior_bundles_preserved": len(repo.prior_bundles.get(analysis_id, [])),
        }

    def _require_bundle(analysis_id: str) -> Dict[str, Any]:
        bundle = repo.get_bundle(analysis_id)
        if not bundle:
            raise HTTPException(status_code=404, detail=f"No executed analysis bundle for: {analysis_id}")
        return bundle

    @router.get("/analyses/{analysis_id}/claims")
    def get_claims(analysis_id: str) -> Dict[str, Any]:
        b = _require_bundle(analysis_id)
        return {
            "claims": [c.model_dump(mode="json") for c in b["claims"]],
            "interpretations": [i.model_dump(mode="json") for i in b["interpretations"]],
        }

    @router.get("/analyses/{analysis_id}/evidence")
    def get_evidence(analysis_id: str) -> Dict[str, Any]:
        b = _require_bundle(analysis_id)
        return {
            "evidences": [e.model_dump(mode="json") for e in b["evidences"]],
            "assessments": [
                {k: v for k, v in ea.items() if k != "assessed_evidences"} for ea in b["evidence_assessments"]
            ],
            "computations": b["computations"],
            "route_errors": b["route_errors"],
        }

    @router.get("/analyses/{analysis_id}/hypotheses")
    def get_hypotheses(analysis_id: str) -> Dict[str, Any]:
        b = _require_bundle(analysis_id)
        return {"hypotheses": [h.model_dump(mode="json") for h in b["hypotheses"]]}

    @router.get("/analyses/{analysis_id}/actors")
    def get_actors(analysis_id: str) -> Dict[str, Any]:
        b = _require_bundle(analysis_id)
        return {"actors": [a.model_dump(mode="json") for a in b["actors"]]}

    @router.get("/analyses/{analysis_id}/games")
    def get_games(analysis_id: str) -> Dict[str, Any]:
        b = _require_bundle(analysis_id)
        return {
            "games": [g.model_dump(mode="json") for g in b["games"]],
            "cross_level_dependencies": b["cross_level_dependencies"],
        }

    @router.get("/analyses/{analysis_id}/scenarios")
    def get_scenarios(analysis_id: str) -> Dict[str, Any]:
        b = _require_bundle(analysis_id)
        return {"scenarios": [s.model_dump(mode="json") for s in b["scenarios"]]}

    @router.post("/analyses/{analysis_id}/feedback")
    def post_feedback(analysis_id: str, req: FeedbackRequest) -> Dict[str, Any]:
        if repo.get_analysis(analysis_id) is None:
            raise HTTPException(status_code=404, detail=f"Analysis not found: {analysis_id}")
        item = {
            "target_id": req.target_id,
            "comment": req.comment,
            "analyst_action": req.analyst_action,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        }
        repo.add_feedback(analysis_id, item)
        return {"saved": True, "feedback": item, "total_feedback": len(repo.feedback[analysis_id])}

    @router.get("/analyses/{analysis_id}/report")
    def get_report(analysis_id: str, format: str = Query(default="markdown", pattern="^(markdown|json)$")) -> Dict[str, Any]:
        b = _require_bundle(analysis_id)
        content = generate_report(b, fmt=format)
        return {"analysis_id": analysis_id, "format": format, "report": content}

    return router
