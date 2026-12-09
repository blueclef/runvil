"""M03 Claims & M04 Heuristic Resolver unit tests."""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from backend.app.contracts import Claim, ClaimType, ImpactLevel, ResolutionLevel
from backend.app.modules.claims import extract_claims
from backend.app.modules.heuristic import resolve_claim_context
from backend.app.modules.ingestion import ingest_fixture, ingest_text


class TestM03M04(unittest.TestCase):
    def test_extract_claims_exact_source_spans_and_types(self) -> None:
        fx = ROOT / "fixtures" / "articles" / "ai_restraint_fixture.json"
        art = ingest_fixture(fx)
        claims = extract_claims(art)
        self.assertGreaterEqual(len(claims), 4)
        for c in claims:
            span = c.source_spans[0]
            self.assertEqual(art.raw_content[span["start"] : span["end"]], c.raw_claim)
        types = {c.claim_type for c in claims}
        self.assertIn(ClaimType.STRATEGIC_INTENTION, types)
        self.assertIn(ClaimType.FORECAST, types)

    def test_heuristic_l1_l2_l3_l4_preserves_original(self) -> None:
        c_l1 = Claim(id="C1", article_id="A1", raw_claim="나이트팰컨이  공개되었다.", claim_type=ClaimType.EVENT)
        r1 = resolve_claim_context(c_l1)
        self.assertEqual(r1.resolution_level, ResolutionLevel.L1)
        self.assertEqual(r1.original_text, c_l1.raw_claim)

        c_l2 = Claim(id="C2", article_id="A1", raw_claim="권한 공백은 10건 중 3건이었다.", claim_type=ClaimType.QUANTITATIVE)
        r2 = resolve_claim_context(c_l2)
        self.assertEqual(r2.resolution_level, ResolutionLevel.L2)
        self.assertIn("30.00%", r2.inferred_meaning or "")

        c_l3 = Claim(id="C3", article_id="A1", raw_claim="Strict rules might raise barriers to entry.", claim_type=ClaimType.FORECAST)
        r3 = resolve_claim_context(c_l3)
        self.assertEqual(r3.resolution_level, ResolutionLevel.L3)
        self.assertGreaterEqual(len(r3.alternative_interpretations), 2)

        c_l4 = Claim(id="C4", article_id="A1", raw_claim="It is not always true that restraint fails.", claim_type=ClaimType.OPINION)
        r4 = resolve_claim_context(c_l4)
        self.assertEqual(r4.resolution_level, ResolutionLevel.L4)
        self.assertEqual(r4.consequence_risk, ImpactLevel.CRITICAL)
        self.assertFalse(r4.usable_for_analysis)
        self.assertEqual(r4.original_text, c_l4.raw_claim)


if __name__ == "__main__":
    unittest.main(verbosity=2)
