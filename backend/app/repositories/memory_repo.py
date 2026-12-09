"""
In-Memory Repository Adapter (Drop-in Interface for PostgreSQL/SQLAlchemy)
==========================================================================
Stores immutable Articles, Analyses, AnalysisRuns, ProcessingEvents, per-module artifacts,
purpose-change history, and analyst feedback without mutating prior frame snapshots.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from backend.app.contracts import Analysis, AnalysisRun, Article, ProcessingEvent


class InMemoryRepository:
    def __init__(self) -> None:
        self.articles: Dict[str, Article] = {}
        self.hash_to_article_id: Dict[str, str] = {}
        self.analyses: Dict[str, Analysis] = {}
        self.runs: Dict[str, AnalysisRun] = {}
        self.events: Dict[str, List[ProcessingEvent]] = {}
        self.bundles: Dict[str, Dict[str, Any]] = {}
        self.frame_history: Dict[str, List[Dict[str, Any]]] = {}
        self.prior_bundles: Dict[str, List[Dict[str, Any]]] = {}
        self.feedback: Dict[str, List[Dict[str, Any]]] = {}

    def save_article(self, article: Article) -> Article:
        self.articles[article.id] = article
        self.hash_to_article_id[article.content_hash] = article.id
        return article

    def get_article(self, article_id: str) -> Optional[Article]:
        return self.articles.get(article_id)

    def save_analysis(self, analysis: Analysis) -> Analysis:
        self.analyses[analysis.id] = analysis
        self.frame_history.setdefault(analysis.id, [])
        self.prior_bundles.setdefault(analysis.id, [])
        self.feedback.setdefault(analysis.id, [])
        return analysis

    def get_analysis(self, analysis_id: str) -> Optional[Analysis]:
        return self.analyses.get(analysis_id)

    def save_run(self, run: AnalysisRun) -> AnalysisRun:
        self.runs[run.run_id] = run
        return run

    def add_event(self, event: ProcessingEvent) -> None:
        self.events.setdefault(event.run_id, []).append(event)

    def save_bundle(self, analysis_id: str, bundle: Dict[str, Any]) -> None:
        self.bundles[analysis_id] = bundle

    def get_bundle(self, analysis_id: str) -> Dict[str, Any]:
        return self.bundles.get(analysis_id, {})

    def archive_current_bundle(self, analysis_id: str) -> None:
        cur = self.bundles.get(analysis_id)
        if cur:
            self.prior_bundles.setdefault(analysis_id, []).append(dict(cur))

    def add_feedback(self, analysis_id: str, item: Dict[str, Any]) -> None:
        self.feedback.setdefault(analysis_id, []).append(item)
