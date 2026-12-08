"""
Executable Contract, Unit & Benchmark Test Suite for M00 + M08
==============================================================
Covers:
  - M00: Article immutability, content_hash reproducibility, invalid payload rejection,
         confidence vs usable_for_analysis separation, Actor observed vs inferred separation,
         and compatibility adapter with existing `runvil/src/collector.py`.
  - M08: Prisoner's Dilemma, Coordination Game, Chicken Game, Stag Hunt,
         multiple equilibria, payoff tie, missing payoff rejection, ordinal-only payoffs,
         payoff sensitivity, non-standard CUSTOM_GAME classification,
         intervention shifting equilibrium, and 3-level Global AI Restraint benchmark.
"""
from __future__ import annotations

import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from pydantic import ValidationError

from backend.app.contracts import (
    SCHEMA_VERSION,
    Actor,
    ActorType,
    Article,
    Claim,
    ClaimType,
    EpistemicLabel,
    GameModel,
    GameType,
    PayoffEntry,
    PayoffMatrix,
    PayoffProvenance,
    PurposeFrame,
    PurposeType,
    compute_content_hash,
    from_collector_article,
)
from backend.app.modules.game_theory import (
    analyze_game,
    analyze_multi_level_game,
    chicken_game_model,
    classify_2x2_game,
    compare_pareto_efficiency,
    compute_best_responses,
    coordination_game_model,
    detect_dominant_strategies,
    find_pure_nash_equilibria,
    global_ai_restraint_multilevel_benchmark,
    prisoners_dilemma_model,
    run_sensitivity_analysis,
    stag_hunt_model,
    validate_payoff_matrix,
)
import collector


class TestM00Contracts(unittest.TestCase):
    def test_article_immutability_and_hash(self) -> None:
        raw = "Anthropic CEO Dario Amodei discussed conditional global AI pause."
        art = Article(id="ART-1", raw_content=raw, title="AI Pause Debate")
        self.assertEqual(art.content_hash, compute_content_hash(raw))
        self.assertEqual(art.schema_version, SCHEMA_VERSION)
        with self.assertRaises(ValidationError):
            art.raw_content = "mutated content"  # type: ignore[misc]

    def test_article_rejects_mismatched_hash_and_empty_content(self) -> None:
        with self.assertRaises(ValidationError):
            Article(id="ART-BAD", raw_content="")
        with self.assertRaises(ValidationError):
            Article(id="ART-BAD2", raw_content="hello", content_hash="wronghash")

    def test_claim_separates_confidence_and_usability(self) -> None:
        c = Claim(
            id="C1",
            article_id="ART-1",
            raw_claim="Verification could enable mutual restraint.",
            claim_type=ClaimType.FORECAST,
            confidence=0.25,
            usable_for_analysis=True,
            epistemic_label=EpistemicLabel.HYPOTHESIS,
        )
        self.assertEqual(c.confidence, 0.25)
        self.assertTrue(c.usable_for_analysis)

    def test_actor_separates_observed_and_inferred(self) -> None:
        actor = Actor(
            id="US",
            name="United States",
            actor_type=ActorType.GOVERNMENT,
            publicly_observable_objectives=["Publish AI safety guidelines"],
            inferred_objectives=["Preserve relative strategic advantage"],
        )
        self.assertNotEqual(actor.publicly_observable_objectives, actor.inferred_objectives)

    def test_collector_article_bridge_preserves_existing_contract(self) -> None:
        legacy = collector.Article(
            title="Legacy News",
            url="https://example.com/news",
            domain="example.com",
            text="Original body text from collector.",
            cosine_similarity=0.81,
            matched_query="test query",
            route_channel="ddgs_web",
        )
        adapted = from_collector_article(legacy)
        self.assertEqual(adapted.raw_content, legacy.text)
        self.assertEqual(adapted.final_url, legacy.url)
        self.assertEqual(adapted.source_metadata["domain"], "example.com")

    def test_purpose_frame_validation(self) -> None:
        pf = PurposeFrame(
            purpose=PurposeType.STRATEGIC_ANALYSIS,
            primary_objective="Analyze actor incentives and equilibria",
            required_evidence_routes=["EXTERNAL_EVIDENCE", "DETERMINISTIC_COMPUTATION", "MODEL_REASONING"],
        )
        self.assertEqual(pf.purpose, PurposeType.STRATEGIC_ANALYSIS)


class TestM08GameTheoryBenchmarks(unittest.TestCase):
    def test_prisoners_dilemma(self) -> None:
        model = prisoners_dilemma_model()
        res = analyze_game(model)
        self.assertEqual(res.game_type, GameType.PRISONERS_DILEMMA)
        self.assertEqual(res.dominant_strategies["P1"]["strictly_dominant"], ["Defect"])
        self.assertEqual(res.dominant_strategies["P2"]["strictly_dominant"], ["Defect"])
        eq_profs = [e["profile"] for e in res.equilibria]
        self.assertEqual(eq_profs, [("Defect", "Defect")])
        pareto_by_prof = {p["profile"]: p for p in res.pareto_comparison}
        self.assertFalse(pareto_by_prof[("Defect", "Defect")]["is_pareto_optimal"])
        self.assertIn(("Cooperate", "Cooperate"), pareto_by_prof[("Defect", "Defect")]["pareto_dominated_by"])
        self.assertTrue(pareto_by_prof[("Cooperate", "Cooperate")]["is_pareto_optimal"])

    def test_coordination_game_multiple_equilibria(self) -> None:
        model = coordination_game_model()
        res = analyze_game(model)
        self.assertEqual(res.game_type, GameType.COORDINATION_GAME)
        eq_profs = sorted(e["profile"] for e in res.equilibria)
        self.assertEqual(eq_profs, [("StandardA", "StandardA"), ("StandardB", "StandardB")])

    def test_chicken_game_asymmetric_equilibria(self) -> None:
        model = chicken_game_model()
        res = analyze_game(model)
        self.assertEqual(res.game_type, GameType.CHICKEN_GAME)
        eq_profs = sorted(e["profile"] for e in res.equilibria)
        self.assertEqual(eq_profs, [("Straight", "Swerve"), ("Swerve", "Straight")])

    def test_stag_hunt_payoff_vs_risk_equilibria(self) -> None:
        model = stag_hunt_model()
        res = analyze_game(model)
        self.assertEqual(res.game_type, GameType.STAG_HUNT)
        eq_profs = sorted(e["profile"] for e in res.equilibria)
        self.assertEqual(eq_profs, [("Hare", "Hare"), ("Stag", "Stag")])
        pareto_by_prof = {p["profile"]: p for p in res.pareto_comparison}
        self.assertTrue(pareto_by_prof[("Stag", "Stag")]["is_pareto_optimal"])
        self.assertFalse(pareto_by_prof[("Hare", "Hare")]["is_pareto_optimal"])

    def test_payoff_tie_returns_both_best_responses(self) -> None:
        m = PayoffMatrix(
            actor_ids=["A", "B"],
            strategies_by_actor={"A": ["X", "Y"], "B": ["L", "R"]},
            entries=[
                PayoffEntry(actor_id="A", strategy_profile=("X", "L"), value=2, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="A", strategy_profile=("Y", "L"), value=2, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="A", strategy_profile=("X", "R"), value=1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="A", strategy_profile=("Y", "R"), value=3, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="B", strategy_profile=("X", "L"), value=1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="B", strategy_profile=("Y", "L"), value=1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="B", strategy_profile=("X", "R"), value=1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="B", strategy_profile=("Y", "R"), value=1, provenance=PayoffProvenance.ILLUSTRATIVE),
            ],
        )
        br = compute_best_responses(m)
        a_vs_l = [r for r in br if r["actor_id"] == "A" and r["opponent_profile"] == {"B": "L"}][0]
        self.assertTrue(a_vs_l["has_tie"])
        self.assertEqual(sorted(a_vs_l["best_responses"]), ["X", "Y"])

    def test_missing_payoff_raises_error(self) -> None:
        incomplete = PayoffMatrix(
            actor_ids=["A", "B"],
            strategies_by_actor={"A": ["X", "Y"], "B": ["L", "R"]},
            entries=[
                PayoffEntry(actor_id="A", strategy_profile=("X", "L"), value=1, provenance=PayoffProvenance.ILLUSTRATIVE),
            ],
        )
        with self.assertRaises(ValueError):
            validate_payoff_matrix(incomplete)

    def test_ordinal_only_payoffs_supported(self) -> None:
        m = PayoffMatrix(
            actor_ids=["P1", "P2"],
            strategies_by_actor={"P1": ["C", "D"], "P2": ["C", "D"]},
            is_ordinal_only=True,
            entries=[
                PayoffEntry(actor_id="P1", strategy_profile=("C", "C"), ordinal_rank=3, provenance=PayoffProvenance.ANALYST_ASSIGNED),
                PayoffEntry(actor_id="P2", strategy_profile=("C", "C"), ordinal_rank=3, provenance=PayoffProvenance.ANALYST_ASSIGNED),
                PayoffEntry(actor_id="P1", strategy_profile=("C", "D"), ordinal_rank=1, provenance=PayoffProvenance.ANALYST_ASSIGNED),
                PayoffEntry(actor_id="P2", strategy_profile=("C", "D"), ordinal_rank=4, provenance=PayoffProvenance.ANALYST_ASSIGNED),
                PayoffEntry(actor_id="P1", strategy_profile=("D", "C"), ordinal_rank=4, provenance=PayoffProvenance.ANALYST_ASSIGNED),
                PayoffEntry(actor_id="P2", strategy_profile=("D", "C"), ordinal_rank=1, provenance=PayoffProvenance.ANALYST_ASSIGNED),
                PayoffEntry(actor_id="P1", strategy_profile=("D", "D"), ordinal_rank=2, provenance=PayoffProvenance.ANALYST_ASSIGNED),
                PayoffEntry(actor_id="P2", strategy_profile=("D", "D"), ordinal_rank=2, provenance=PayoffProvenance.ANALYST_ASSIGNED),
            ],
        )
        _, warns = validate_payoff_matrix(m)
        self.assertTrue(any("ORDINAL_ONLY" in w for w in warns))
        self.assertEqual([e["profile"] for e in find_pure_nash_equilibria(m)], [("D", "D")])

    def test_unsuitable_game_classified_as_custom_game(self) -> None:
        # Matching Pennies has 0 pure Nash equilibria -> must be CUSTOM_GAME, never forced
        mp = PayoffMatrix(
            actor_ids=["P1", "P2"],
            strategies_by_actor={"P1": ["H", "T"], "P2": ["H", "T"]},
            entries=[
                PayoffEntry(actor_id="P1", strategy_profile=("H", "H"), value=1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="P2", strategy_profile=("H", "H"), value=-1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="P1", strategy_profile=("H", "T"), value=-1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="P2", strategy_profile=("H", "T"), value=1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="P1", strategy_profile=("T", "H"), value=-1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="P2", strategy_profile=("T", "H"), value=1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="P1", strategy_profile=("T", "T"), value=1, provenance=PayoffProvenance.ILLUSTRATIVE),
                PayoffEntry(actor_id="P2", strategy_profile=("T", "T"), value=-1, provenance=PayoffProvenance.ILLUSTRATIVE),
            ],
        )
        gtype, _ = classify_2x2_game(mp)
        self.assertEqual(gtype, GameType.CUSTOM_GAME)
        self.assertEqual(find_pure_nash_equilibria(mp), [])

    def test_sensitivity_analysis_detects_equilibrium_flip(self) -> None:
        # Perturbing Prisoner's Dilemma by delta=3.0 flips Nash equilibrium
        pd = prisoners_dilemma_model()
        sens = run_sensitivity_analysis(pd.payoff_matrix, delta=3.0)
        self.assertGreater(len(sens), 0)
        self.assertTrue(all(s["sensitive"] for s in sens))

    def test_global_ai_restraint_multilevel_and_intervention_shift(self) -> None:
        levels, deps = global_ai_restraint_multilevel_benchmark()
        multi = analyze_multi_level_game(levels, deps)
        self.assertEqual(multi["level_count"], 3)
        self.assertEqual(len(multi["cross_level_dependencies"]), 3)

        l1_res = multi["levels"][0]
        self.assertEqual(l1_res.game_type, GameType.PRISONERS_DILEMMA)
        self.assertEqual([e["profile"] for e in l1_res.equilibria], [("Accelerate", "Accelerate")])
        # Verification + binding penalty intervention shifts equilibrium to include (Restrain, Restrain)!
        self.assertEqual(len(l1_res.interventions), 1)
        iv = l1_res.interventions[0]
        self.assertTrue(iv.equilibrium_changed)
        self.assertIn(("Restrain", "Restrain"), iv.equilibria_after)
        # Illustrative warning and epistemic boundary must be explicitly surfaced
        self.assertTrue(any("ILLUSTRATIVE_PAYOFF_WARNING" in lim for lim in l1_res.limitations))
        self.assertTrue(any("EPISTEMIC_BOUNDARY" in lim for lim in l1_res.limitations))

        # Level 3 Regulatory is Stag Hunt
        l3_res = multi["levels"][2]
        self.assertEqual(l3_res.game_type, GameType.STAG_HUNT)


if __name__ == "__main__":
    unittest.main(verbosity=2)
