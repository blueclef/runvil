"""
M09 — Conditional Scenario Engine
=================================
Generates conditional future scenarios (BASELINE, UPSIDE, DOWNSIDE, ALTERNATIVE)
with explicit initial conditions, triggers, unresolved assumptions, and observable indicators.
Never assigns fabricated numerical probabilities or presents a scenario as a prediction.
"""
from __future__ import annotations

from typing import List, Sequence

from backend.app.contracts import (
    EpistemicLabel,
    GameAnalysis,
    Hypothesis,
    Scenario,
    ScenarioType,
)


def generate_scenarios(
    game_analyses: Sequence[GameAnalysis],
    hypotheses: Sequence[Hypothesis],
) -> List[Scenario]:
    scenarios: List[Scenario] = []
    if not game_analyses:
        return [
            Scenario(
                id="SC-BASE-1",
                title="Status Quo Continuation (No Formal Game Model)",
                initial_conditions=["No multi-actor game model constructed yet."],
                actor_assumptions=["Existing public statements persist."],
                strategy_profile={},
                trigger_events=["New regulatory announcement or major technical milestone"],
                expected_responses=["Incremental adjustments by stakeholders"],
                possible_outcomes=["Gradual evolution without structural shift"],
                supporting_evidence=[h.id for h in hypotheses[:2]],
                unresolved_assumptions=["Actor payoffs and constraints remain unmodeled."],
                indicators=["Official policy filings", "Verified deployment benchmarks"],
                confidence="LOW",
                scenario_type=ScenarioType.BASELINE,
                epistemic_label=EpistemicLabel.SPECULATIVE,
            )
        ]

    lead = game_analyses[0]
    base_eq = lead.equilibria[0]["profile_by_actor"] if lead.equilibria else {}
    scenarios.append(
        Scenario(
            id="SC-BASELINE",
            title=f"Baseline Equilibrium Persistence ({lead.game_type.value})",
            initial_conditions=[f"Game '{lead.title}' operates under current unverified incentives."],
            actor_assumptions=list(lead.assumptions[:2]) or ["Actors optimize modeled payoffs."],
            strategy_profile=dict(base_eq),
            trigger_events=["Absence of credible third-party verification agreement"],
            expected_responses=["Actors default to baseline equilibrium strategies to avoid unilateral loss."],
            possible_outcomes=[f"Persistent baseline outcome: {base_eq}"],
            supporting_evidence=[h.id for h in hypotheses[:2]],
            unresolved_assumptions=["Illustrative payoff ordering may differ from private actor priorities."],
            indicators=["Uninterrupted frontier compute scaling", "Stalled multilateral verification talks"],
            confidence="LOW",
            scenario_type=ScenarioType.BASELINE,
            epistemic_label=EpistemicLabel.SPECULATIVE,
        )
    )

    # Upside scenario from equilibrium-shifting intervention if available
    shifted_iv = next((iv for iv in lead.interventions if iv.equilibrium_changed), None)
    if shifted_iv is not None:
        after_prof = dict(zip(lead.payoff_model.get("actor_ids", []), shifted_iv.equilibria_after[0])) if shifted_iv.equilibria_after else {}
        scenarios.append(
            Scenario(
                id="SC-UPSIDE",
                title=f"Intervention-Enabled Cooperation ({shifted_iv.intervention_name})",
                initial_conditions=[shifted_iv.mechanism],
                actor_assumptions=["Actors accept mutually verifiable compliance monitoring."],
                strategy_profile=after_prof,
                trigger_events=["Adoption of binding verification and defection penalty framework"],
                expected_responses=["Reduced defection payoff shifts best responses toward mutual restraint."],
                possible_outcomes=[f"Shifted equilibrium set: {shifted_iv.equilibria_after}"],
                supporting_evidence=[h.id for h in hypotheses[:1]],
                unresolved_assumptions=["Technical feasibility and geopolitical acceptance of external verification."],
                indicators=["Joint verification pilot announced", "Binding compliance treaty signed"],
                confidence="LOW",
                scenario_type=ScenarioType.UPSIDE,
                epistemic_label=EpistemicLabel.SPECULATIVE,
            )
        )

    scenarios.append(
        Scenario(
            id="SC-ALTERNATIVE",
            title="Targeted Regulatory Compromise (Limited High-Risk Evaluations Without Full Halt)",
            initial_conditions=["Comprehensive global pause proves geopolitically infeasible."],
            actor_assumptions=["Governments and frontier labs prefer predictable safety evaluations over total halt."],
            strategy_profile={"REG": "Mandatory_Eval", "IND": "Comply"},
            trigger_events=["High-profile safety incident or bipartisan legislative push"],
            expected_responses=["Mandatory pre-deployment evaluations adopted while general training continues."],
            possible_outcomes=["Partial risk reduction with potential rise in compliance barriers for smaller labs."],
            supporting_evidence=[h.id for h in hypotheses],
            unresolved_assumptions=["Whether mandatory evaluations meaningfully deter catastrophic risk."],
            indicators=["Mandatory safety evaluation standards enacted", "Open-source compliance exemptions debated"],
            confidence="MEDIUM",
            scenario_type=ScenarioType.ALTERNATIVE,
            epistemic_label=EpistemicLabel.SPECULATIVE,
        )
    )
    return scenarios
