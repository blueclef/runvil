"""M02 Purpose & Frame Manager unit tests."""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from backend.app.contracts import PurposeType
from backend.app.modules.purpose import build_purpose_frame, change_purpose, recommend_purpose


class TestM02Purpose(unittest.TestCase):
    def test_all_six_purposes_have_distinct_profiles(self) -> None:
        frames = {p: build_purpose_frame(p) for p in PurposeType}
        self.assertEqual(len(frames), 6)
        self.assertEqual(frames[PurposeType.FACT_VERIFICATION].ambiguity_tolerance, "LOW")
        self.assertIn("game_model", frames[PurposeType.STRATEGIC_ANALYSIS].output_requirements)

    def test_recommend_purpose_korean_and_english(self) -> None:
        p1, _ = recommend_purpose("미중 AI 개발 중단 인센티브와 균형 분석")
        self.assertEqual(p1, PurposeType.STRATEGIC_ANALYSIS)
        p2, _ = recommend_purpose("Check if this statistic is true or false")
        self.assertEqual(p2, PurposeType.FACT_VERIFICATION)
        p3, _ = recommend_purpose("Why did this outage happen? Explore causal hypotheses.")
        self.assertEqual(p3, PurposeType.CAUSAL_ANALYSIS)

    def test_change_purpose_preserves_history(self) -> None:
        f1 = build_purpose_frame(PurposeType.FACT_VERIFICATION)
        history = []
        f2, history = change_purpose(f1, PurposeType.STRATEGIC_ANALYSIS, history, reason="User wants actor game model")
        self.assertEqual(f2.purpose, PurposeType.STRATEGIC_ANALYSIS)
        self.assertEqual(len(history), 1)
        self.assertEqual(history[0]["from_purpose"], "FACT_VERIFICATION")
        self.assertEqual(history[0]["to_purpose"], "STRATEGIC_ANALYSIS")


if __name__ == "__main__":
    unittest.main(verbosity=2)
