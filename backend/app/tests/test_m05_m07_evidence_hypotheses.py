"""M05–M07 Evidence Router, Independence Quality & Hypothesis tests."""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from backend.app.contracts import Claim, ClaimType, Evidence, EvidenceRelation, PurposeType
from backend.app.core.providers import SearchProvider
from backend.app.modules.evidence import assess_evidence_quality, route_claim_evidence
from backend.app.modules.purpose import build_purpose_frame
from backend.app.modules.reasoning import generate_competing_hypotheses


class FailingSearchProvider(SearchProvider):
    def search(self, query: str):
        raise TimeoutError("External search timed out")


class TestM05M07(unittest.TestCase):
    def test_partial_route_failure_preserves_other_routes(self) -> None:
        c = Claim(id="C1", article_id="A1", raw_claim="Unilateral restraint could cost 30% market share.", claim_type=ClaimType.QUANTITATIVE)
        frame = build_purpose_frame(PurposeType.STRATEGIC_ANALYSIS)
        res = route_claim_evidence(c, frame, search_provider=FailingSearchProvider())
        self.assertTrue(res["partial"])
        self.assertIn("EXTERNAL_EVIDENCE", res["route_errors"])
        self.assertIsNotNone(res["computation"])
        self.assertEqual(res["computation"]["percentages"], [30.0])
        self.assertIsNotNone(res["reasoning"])

    def test_duplicate_press_release_not_counted_as_independent(self) -> None:
        c = Claim(id="C1", article_id="A1", raw_claim="Company announced new policy.", claim_type=ClaimType.POLICY)
        evs = [
            Evidence(
                id="E1", claim_id="C1", source_domain="news-a.com",
                excerpt="Company announced new policy today.",
                relation=EvidenceRelation.SUPPORTS,
                provenance={"wire_origin": "pr_newswire_001"},
            ),
            Evidence(
                id="E2", claim_id="C1", source_domain="news-b.com",
                excerpt="Company announced new policy today.",
                relation=EvidenceRelation.SUPPORTS,
                provenance={"wire_origin": "pr_newswire_001"},
            ),
        ]
        q = assess_evidence_quality(c, evs)
        self.assertEqual(q["independent_source_count"], 1)
        self.assertEqual(q["overall_relation"], EvidenceRelation.INSUFFICIENT.value)
        self.assertFalse(q["assessed_evidences"][1].is_independent)

    def test_competing_hypotheses_generated(self) -> None:
        c = Claim(id="C1", article_id="A1", raw_claim="CEO backed conditional AI pause.", claim_type=ClaimType.STRATEGIC_INTENTION)
        hyps = generate_competing_hypotheses([c], [])
        self.assertGreaterEqual(len(hyps), 2)
        self.assertTrue(all(len(h.discriminating_observations) >= 1 for h in hyps))


if __name__ == "__main__":
    unittest.main(verbosity=2)
