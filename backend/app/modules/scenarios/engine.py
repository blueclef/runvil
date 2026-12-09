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
    actor_names = [a.name for a in lead.actors]
    actor_pair = " vs ".join(actor_names[:2]) if actor_names else lead.title
    base_eq = lead.equilibria[0]["profile_by_actor"] if lead.equilibria else {}
    scenarios.append(
        Scenario(
            id="SC-BASELINE",
            title=f"Baseline Equilibrium Persistence: {actor_pair} ({lead.game_type.value})",
            initial_conditions=[f"Game '{lead.title}' operates under current modeled incentives."],
            actor_assumptions=list(lead.assumptions[:2]) or [f"{actor_pair} optimize modeled payoffs."],
            strategy_profile=dict(base_eq),
            trigger_events=[f"No binding coordination or verification shift between {actor_pair}"],
            expected_responses=[f"Actors maintain baseline strategies ({base_eq}) to avoid unilateral disadvantage."],
            possible_outcomes=[f"Persistent baseline equilibrium: {base_eq}"],
            supporting_evidence=[h.id for h in hypotheses[:2]],
            unresolved_assumptions=["Assumed payoff ordering may differ from actors' private priorities."],
            indicators=[
                f"Observed actions by {actor_names[0] if actor_names else 'primary actor'} matching {base_eq}",
                f"Lack of credible agreement or joint standard between {actor_pair}",
            ],
            confidence="LOW",
            scenario_type=ScenarioType.BASELINE,
            epistemic_label=EpistemicLabel.SPECULATIVE,
        )
    )

    # Upside scenario from equilibrium-shifting intervention if available
    shifted_iv = next((iv for iv in lead.interventions if iv.equilibrium_changed), None)
    if shifted_iv is not None:
        after_prof = (
            dict(zip(lead.payoff_model.get("actor_ids", []), shifted_iv.equilibria_after[0]))
            if shifted_iv.equilibria_after
            else {}
        )
        scenarios.append(
            Scenario(
                id="SC-UPSIDE",
                title=f"Intervention-Enabled Shift: {shifted_iv.intervention_name}",
                initial_conditions=[shifted_iv.mechanism],
                actor_assumptions=[f"{actor_pair} accept the credibility of '{shifted_iv.intervention_name}'."],
                strategy_profile=after_prof,
                trigger_events=[f"Adoption of {shifted_iv.intervention_name}"],
                expected_responses=["Altered payoffs shift best responses away from unilateral defection."],
                possible_outcomes=[f"Shifted equilibrium set: {shifted_iv.equilibria_after}"],
                supporting_evidence=[h.id for h in hypotheses[:1]],
                unresolved_assumptions=["Enforcement credibility and political/commercial feasibility of the intervention."],
                indicators=[
                    f"Concrete announcement or pilot of {shifted_iv.intervention_name}",
                    f"Verifiable behavioral shift by {actor_pair} toward {after_prof}",
                ],
                confidence="LOW",
                scenario_type=ScenarioType.UPSIDE,
                epistemic_label=EpistemicLabel.SPECULATIVE,
            )
        )

    alt_lead = game_analyses[-1]
    alt_eq = alt_lead.equilibria[0]["profile_by_actor"] if alt_lead.equilibria else {}
    scenarios.append(
        Scenario(
            id="SC-ALTERNATIVE",
            title=f"Partial / Asymmetric Compromise ({alt_lead.title})",
            initial_conditions=[f"Full coordination in '{lead.title}' proves infeasible; actors adjust incrementally."],
            actor_assumptions=[f"Stakeholders in '{alt_lead.title}' seek bounded, lower-cost compromises."],
            strategy_profile=dict(alt_eq),
            trigger_events=[f"External shock, regulatory ruling, or market shift affecting {actor_pair}"],
            expected_responses=["Selective cooperation on narrow technical/compliance issues while core rivalry continues."],
            possible_outcomes=[f"Mixed/partial outcome around {alt_eq or base_eq} with residual strategic tension."],
            supporting_evidence=[h.id for h in hypotheses],
            unresolved_assumptions=["Whether partial compromises remain stable under competitive pressure."],
            indicators=[
                f"Narrow bilateral or industry-level announcements involving {actor_pair}",
                "Divergence between public statements and observed resource allocation",
            ],
            confidence="MEDIUM",
            scenario_type=ScenarioType.ALTERNATIVE,
            epistemic_label=EpistemicLabel.SPECULATIVE,
        )
    )
    return scenarios
