"""FastAPI /api/v1 integration tests (all 14 endpoints)."""
from __future__ import annotations

import json
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from fastapi.testclient import TestClient

from backend.app.main import create_app


class TestApiV1(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(create_app())
        self.fixture = json.loads(
            (ROOT / "fixtures" / "articles" / "ai_restraint_fixture.json").read_text(encoding="utf-8")
        )

    def test_full_v1_workflow_and_ssrf_rejection(self) -> None:
        # 1. SSRF URL blocked
        bad = self.client.post(
            "/api/v1/articles",
            json={"raw_content": "test", "requested_url": "http://127.0.0.1:8000/secret"},
        )
        self.assertEqual(bad.status_code, 400)
        self.assertIn("SSRF_BLOCKED", bad.json()["detail"])

        # 2. Submit article
        r_art = self.client.post(
            "/api/v1/articles",
            json={
                "raw_content": self.fixture["raw_content"],
                "title": self.fixture["title"],
                "requested_url": self.fixture["requested_url"],
                "acquisition_mode": "FIXTURE",
            },
        )
        self.assertEqual(r_art.status_code, 200)
        article_id = r_art.json()["article"]["id"]

        # GET article
        self.assertEqual(self.client.get(f"/api/v1/articles/{article_id}").status_code, 200)

        # 3. Create analysis (FACT_VERIFICATION) -> Run -> Change purpose -> Run (STRATEGIC_ANALYSIS)
        r_an = self.client.post(
            "/api/v1/analyses",
            json={"article_id": article_id, "purpose": "FACT_VERIFICATION"},
        )
        self.assertEqual(r_an.status_code, 200)
        an_id = r_an.json()["id"]

        r_run1 = self.client.post(f"/api/v1/analyses/{an_id}/run")
        self.assertEqual(r_run1.status_code, 200)
        self.assertEqual(r_run1.json()["state"], "COMPLETED")

        r_chg = self.client.post(
            f"/api/v1/analyses/{an_id}/change-purpose",
            json={"purpose": "STRATEGIC_ANALYSIS", "reason": "Need game model"},
        )
        self.assertEqual(r_chg.status_code, 200)
        self.assertEqual(r_chg.json()["prior_bundles_preserved"], 1)

        r_run2 = self.client.post(f"/api/v1/analyses/{an_id}/run")
        self.assertEqual(r_run2.status_code, 200)

        # 4. Inspect all analytical endpoints
        self.assertGreaterEqual(len(self.client.get(f"/api/v1/analyses/{an_id}/claims").json()["claims"]), 4)
        self.assertIn("assessments", self.client.get(f"/api/v1/analyses/{an_id}/evidence").json())
        self.assertGreaterEqual(len(self.client.get(f"/api/v1/analyses/{an_id}/hypotheses").json()["hypotheses"]), 2)
        self.assertGreaterEqual(len(self.client.get(f"/api/v1/analyses/{an_id}/actors").json()["actors"]), 4)
        self.assertEqual(len(self.client.get(f"/api/v1/analyses/{an_id}/games").json()["games"]), 3)
        self.assertGreaterEqual(len(self.client.get(f"/api/v1/analyses/{an_id}/scenarios").json()["scenarios"]), 3)

        # 5. Feedback & Report (markdown + json)
        r_fb = self.client.post(
            f"/api/v1/analyses/{an_id}/feedback",
            json={"target_id": "AI-RESTRAINT-L1-INTL", "comment": "Payoff assumption reviewed", "analyst_action": "APPROVE"},
        )
        self.assertEqual(r_fb.status_code, 200)
        self.assertTrue(r_fb.json()["saved"])

        r_md = self.client.get(f"/api/v1/analyses/{an_id}/report?format=markdown")
        self.assertEqual(r_md.status_code, 200)
        self.assertIn("## 10. Equilibrium and Strategic Interaction", r_md.json()["report"])

        r_js = self.client.get(f"/api/v1/analyses/{an_id}/report?format=json")
        self.assertEqual(r_js.status_code, 200)
        self.assertEqual(len(r_js.json()["report"]["games"]), 3)


if __name__ == "__main__":
    unittest.main(verbosity=2)
