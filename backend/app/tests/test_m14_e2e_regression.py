"""
M14 — End-to-End & Regression Test Suite Across All 7 Benchmark Fixtures
========================================================================
Tests structure, traceability, epistemic labeling, heuristic resolution,
computational anomaly detection, and mathematical correctness across all 7 required fixtures.
Does NOT encode preferred political narratives as test oracles.
"""
from __future__ import annotations

import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from backend.app.main import create_app
from backend.app.services import REQUIRED_REPORT_SECTIONS

FIXTURE_SPECS = [
    ("ai_interoperability_fixture.json", "INDUSTRY_ANALYSIS"),
    ("ai_customer_service_agent_fixture.json", "IMPACT_ANALYSIS"),
    ("ai_restraint_fixture.json", "STRATEGIC_ANALYSIS"),
    ("numerical_inconsistency_fixture.json", "FACT_VERIFICATION"),
    ("ambiguous_causal_fixture.json", "CAUSAL_ANALYSIS"),
    ("contextual_error_fixture.json", "FACT_VERIFICATION"),
    ("competing_incentives_fixture.json", "STRATEGIC_ANALYSIS"),
]


class TestM14BenchmarkRegression(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(create_app())

    def test_all_seven_benchmark_fixtures_end_to_end(self) -> None:
        fixture_dir = ROOT / "fixtures" / "articles"
        for fname, purpose in FIXTURE_SPECS:
            with self.subTest(fixture=fname, purpose=purpose):
                payload = json.loads((fixture_dir / fname).read_text(encoding="utf-8"))
                r_art = self.client.post(
                    "/api/v1/articles",
                    json={
                        "raw_content": payload["raw_content"],
                        "title": payload["title"],
                        "requested_url": payload["requested_url"],
                        "acquisition_mode": "FIXTURE",
                    },
                )
                self.assertEqual(r_art.status_code, 200)
                art = r_art.json()["article"]
                self.assertEqual(art["raw_content"], payload["raw_content"])

                r_an = self.client.post(
                    "/api/v1/analyses",
                    json={"article_id": art["id"], "purpose": purpose},
                )
                self.assertEqual(r_an.status_code, 200)
                an_id = r_an.json()["id"]

                r_run = self.client.post(f"/api/v1/analyses/{an_id}/run")
                self.assertEqual(r_run.status_code, 200)
                self.assertEqual(r_run.json()["state"], "COMPLETED")

                # Traceability: every extracted claim span maps verbatim to raw_content
                claims_res = self.client.get(f"/api/v1/analyses/{an_id}/claims").json()
                self.assertGreaterEqual(len(claims_res["claims"]), 2)
                for c in claims_res["claims"]:
                    sp = c["source_spans"][0]
                    self.assertEqual(payload["raw_content"][sp["start"] : sp["end"]], c["raw_claim"])

                # All 16 report sections present in Markdown export
                rep_md = self.client.get(f"/api/v1/analyses/{an_id}/report?format=markdown").json()["report"]
                for sec in REQUIRED_REPORT_SECTIONS:
                    self.assertIn(f"## {sec}", rep_md)

                # Fixture-specific regression assertions
                if fname == "numerical_inconsistency_fixture.json":
                    ev_res = self.client.get(f"/api/v1/analyses/{an_id}/evidence").json()
                    comps = ev_res["computations"]
                    self.assertTrue(any(c.get("within_0_100") is False for c in comps))
                    self.assertTrue(any(len(c.get("fraction_conversions", [])) >= 1 for c in comps))

                if fname == "contextual_error_fixture.json":
                    levels = {i["resolution_level"] for i in claims_res["interpretations"]}
                    self.assertIn("L2", levels)
                    self.assertIn("L4", levels)

                if purpose == "STRATEGIC_ANALYSIS":
                    games_res = self.client.get(f"/api/v1/analyses/{an_id}/games").json()
                    self.assertEqual(len(games_res["games"]), 3)
                    self.assertEqual(len(games_res["cross_level_dependencies"]), 3)
                    # Epistemic boundary must be explicit (never claim private motives established)
                    for g in games_res["games"]:
                        self.assertTrue(any("EPISTEMIC_BOUNDARY" in lim for lim in g["limitations"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
