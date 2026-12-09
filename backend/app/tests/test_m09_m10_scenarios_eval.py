"""M09 Scenarios & M10 Purpose-Fit Evaluator tests."""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))

from backend.app.contracts import EpistemicLabel, ImpactLevel, PurposeType, Scenario, ScenarioType
from backend.app.modules.evaluation import evaluate_purpose_fit
from backend.app.modules.game_theory import analyze_multi_level_game, global_ai_restraint_multilevel_benchmark
from backend.app.modules.purpose import build_purpose_frame
from backend.app.modules.scenarios import generate_scenarios


class TestM09M10(unittest.TestCase):
    def test_scenarios_from_multilevel_ai_restraint(self) -> None:
        levels, deps = global_ai_restraint_multilevel_benchmark()
        multi = analyze_multi_level_game(levels, deps)
        scenarios = generate_scenarios(multi["levels"], [])
        self.assertGreaterEqual(len(scenarios), 3)
        types = {s.scenario_type for s in scenarios}
        self.assertIn(ScenarioType.BASELINE, types)
        self.assertIn(ScenarioType.UPSIDE, types)
        for s in scenarios:
            self.assertEqual(s.epistemic_label, EpistemicLabel.SPECULATIVE)
            self.assertGreater(len(s.unresolved_assumptions), 0)
            self.assertGreater(len(s.indicators), 0)

    def test_purpose_fit_flags_missing_game_and_ungrounded_probability(self) -> None:
        frame = build_purpose_frame(PurposeType.STRATEGIC_ANALYSIS)
        bad_eval = evaluate_purpose_fit(frame, claims=[], game_analyses=[], scenarios=[])
        self.assertFalse(bad_eval["fit_ok"])
        self.assertEqual(bad_eval["impact_level"], ImpactLevel.CRITICAL.value)

        bad_sc = Scenario(
            id="SC-BAD",
            title="85% probability of global pause",
            unresolved_assumptions=[],
            indicators=[],
        )
        levels, deps = global_ai_restraint_multilevel_benchmark()
        multi = analyze_multi_level_game(levels, deps)
        from backend.app.contracts import Claim, ClaimType
        c = Claim(id="C1", article_id="A1", raw_claim="Test claim", claim_type=ClaimType.EVENT)
        ev = evaluate_purpose_fit(frame, claims=[c], game_analyses=multi["levels"], scenarios=[bad_sc])
        self.assertEqual(ev["impact_level"], ImpactLevel.HIGH.value)
        self.assertTrue(any("ungrounded numerical probability" in w for w in ev["warnings"]))


if __name__ == "__main__":
    unittest.main(verbosity=2)
