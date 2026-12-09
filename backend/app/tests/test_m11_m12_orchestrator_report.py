"""M11 Orchestrator & M12 Report Generator tests."""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from backend.app.contracts import ExecutionState, PurposeType
from backend.app.core.providers import SearchProvider
from backend.app.modules.ingestion import ingest_fixture
from backend.app.orchestration import AnalysisOrchestrator
from backend.app.repositories import InMemoryRepository
from backend.app.services import REQUIRED_REPORT_SECTIONS, generate_report


class FailingSearch(SearchProvider):
    def search(self, query: str):
        raise RuntimeError("Search provider unavailable")


class TestM11M12(unittest.TestCase):
    def test_e2e_strategic_run_and_16_section_report(self) -> None:
        repo = InMemoryRepository()
        art = ingest_fixture(ROOT / "fixtures" / "articles" / "ai_restraint_fixture.json")
        repo.save_article(art)
        orch = AnalysisOrchestrator(repo)
        an = orch.create_analysis(art.id, PurposeType.STRATEGIC_ANALYSIS)
        run = orch.run(an.id)
        self.assertEqual(run.state, ExecutionState.COMPLETED)

        bundle = repo.get_bundle(an.id)
        md = generate_report(bundle, fmt="markdown")
        assert isinstance(md, str)
        for sec in REQUIRED_REPORT_SECTIONS:
            self.assertIn(f"## {sec}", md)

        js = generate_report(bundle, fmt="json")
        assert isinstance(js, dict)
        self.assertEqual(len(js["games"]), 3)
        self.assertGreaterEqual(len(js["scenarios"]), 3)

    def test_partial_failure_preserves_game_and_scenarios(self) -> None:
        repo = InMemoryRepository()
        art = ingest_fixture(ROOT / "fixtures" / "articles" / "ai_restraint_fixture.json")
        repo.save_article(art)
        orch = AnalysisOrchestrator(repo, search_provider=FailingSearch())
        an = orch.create_analysis(art.id, PurposeType.STRATEGIC_ANALYSIS)
        run = orch.run(an.id)
        self.assertEqual(run.state, ExecutionState.PARTIAL)
        bundle = repo.get_bundle(an.id)
        self.assertEqual(len(bundle["games"]), 3)
        self.assertGreaterEqual(len(bundle["scenarios"]), 3)

    def test_purpose_switch_archives_prior_bundle(self) -> None:
        repo = InMemoryRepository()
        art = ingest_fixture(ROOT / "fixtures" / "articles" / "ai_restraint_fixture.json")
        repo.save_article(art)
        orch = AnalysisOrchestrator(repo)
        an = orch.create_analysis(art.id, PurposeType.FACT_VERIFICATION)
        orch.run(an.id)
        self.assertEqual(len(repo.get_bundle(an.id)["games"]), 0)

        orch.switch_purpose(an.id, PurposeType.STRATEGIC_ANALYSIS, reason="Switch to game analysis")
        self.assertEqual(len(repo.prior_bundles[an.id]), 1)
        orch.run(an.id)
        self.assertEqual(len(repo.get_bundle(an.id)["games"]), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
