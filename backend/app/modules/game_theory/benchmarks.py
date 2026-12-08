"""
M08 — Canonical Game-Theoretic Benchmarks & Reference Strategic Use Case
========================================================================
Provides:
  1. Four canonical 2x2 benchmark games (Prisoner's Dilemma, Coordination, Chicken, Stag Hunt).
  2. Reference Use Case (PRD Section 5): Global AI Development Restraint (Dario Amodei
     conditional pause debate) across 3 interacting levels (International, Corporate, Regulatory).
"""
from __future__ import annotations

from typing import Dict, List, Tuple

from backend.app.contracts import (
    Actor,
    ActorType,
    EpistemicLabel,
    GameModel,
    GameType,
    Intervention,
    PayoffDimension,
    PayoffEntry,
    PayoffMatrix,
    PayoffProvenance,
    Strategy,
)


def _make_2x2_entries(
    a1: str,
    a2: str,
    table: Dict[Tuple[str, str], Tuple[float, float]],
    provenance: PayoffProvenance = PayoffProvenance.ILLUSTRATIVE,
    ordinal_only: bool = False,
) -> List[PayoffEntry]:
    entries: List[PayoffEntry] = []
    for (s1, s2), (u1, u2) in table.items():
        if ordinal_only:
            entries.append(
                PayoffEntry(
                    actor_id=a1,
                    strategy_profile=(s1, s2),
                    ordinal_rank=int(u1),
                    provenance=provenance,
                    epistemic_label=EpistemicLabel.ASSUMED,
                )
            )
            entries.append(
                PayoffEntry(
                    actor_id=a2,
                    strategy_profile=(s1, s2),
                    ordinal_rank=int(u2),
                    provenance=provenance,
                    epistemic_label=EpistemicLabel.ASSUMED,
                )
            )
        else:
            entries.append(
                PayoffEntry(
                    actor_id=a1,
                    strategy_profile=(s1, s2),
                    value=float(u1),
                    provenance=provenance,
                    epistemic_label=EpistemicLabel.ASSUMED,
                )
            )
            entries.append(
                PayoffEntry(
                    actor_id=a2,
                    strategy_profile=(s1, s2),
                    value=float(u2),
                    provenance=provenance,
                    epistemic_label=EpistemicLabel.ASSUMED,
                )
            )
    return entries


def prisoners_dilemma_model() -> GameModel:
    a1, a2 = "P1", "P2"
    table = {
        ("Cooperate", "Cooperate"): (3, 3),
        ("Cooperate", "Defect"): (0, 5),
        ("Defect", "Cooperate"): (5, 0),
        ("Defect", "Defect"): (1, 1),
    }
    return GameModel(
        game_id="BENCH-PD",
        title="Canonical Prisoner's Dilemma",
        actors=[Actor(id=a1, name="Player 1"), Actor(id=a2, name="Player 2")],
        strategies=[
            Strategy(id="S1", actor_id=a1, name="Cooperate"),
            Strategy(id="S2", actor_id=a1, name="Defect"),
            Strategy(id="S3", actor_id=a2, name="Cooperate"),
            Strategy(id="S4", actor_id=a2, name="Defect"),
        ],
        declared_game_type=GameType.PRISONERS_DILEMMA,
        payoff_matrix=PayoffMatrix(
            actor_ids=[a1, a2],
            strategies_by_actor={a1: ["Cooperate", "Defect"], a2: ["Cooperate", "Defect"]},
            entries=_make_2x2_entries(a1, a2, table),
        ),
        assumptions=["One-shot simultaneous move; T > R > P > S (5 > 3 > 1 > 0)."],
    )


def coordination_game_model() -> GameModel:
    a1, a2 = "P1", "P2"
    table = {
        ("StandardA", "StandardA"): (3, 3),
        ("StandardA", "StandardB"): (0, 0),
        ("StandardB", "StandardA"): (0, 0),
        ("StandardB", "StandardB"): (3, 3),
    }
    return GameModel(
        game_id="BENCH-COORD",
        title="Canonical Coordination Game",
        actors=[Actor(id=a1, name="Player 1"), Actor(id=a2, name="Player 2")],
        strategies=[
            Strategy(id="S1", actor_id=a1, name="StandardA"),
            Strategy(id="S2", actor_id=a1, name="StandardB"),
            Strategy(id="S3", actor_id=a2, name="StandardA"),
            Strategy(id="S4", actor_id=a2, name="StandardB"),
        ],
        declared_game_type=GameType.COORDINATION_GAME,
        payoff_matrix=PayoffMatrix(
            actor_ids=[a1, a2],
            strategies_by_actor={a1: ["StandardA", "StandardB"], a2: ["StandardA", "StandardB"]},
            entries=_make_2x2_entries(a1, a2, table),
        ),
        assumptions=["Symmetric mutual benefit from choosing the same standard."],
    )


def chicken_game_model() -> GameModel:
    a1, a2 = "P1", "P2"
    table = {
        ("Swerve", "Swerve"): (0, 0),
        ("Swerve", "Straight"): (-1, 2),
        ("Straight", "Swerve"): (2, -1),
        ("Straight", "Straight"): (-10, -10),
    }
    return GameModel(
        game_id="BENCH-CHICKEN",
        title="Canonical Chicken (Hawk-Dove) Game",
        actors=[Actor(id=a1, name="Player 1"), Actor(id=a2, name="Player 2")],
        strategies=[
            Strategy(id="S1", actor_id=a1, name="Swerve"),
            Strategy(id="S2", actor_id=a1, name="Straight"),
            Strategy(id="S3", actor_id=a2, name="Swerve"),
            Strategy(id="S4", actor_id=a2, name="Straight"),
        ],
        declared_game_type=GameType.CHICKEN_GAME,
        payoff_matrix=PayoffMatrix(
            actor_ids=[a1, a2],
            strategies_by_actor={a1: ["Swerve", "Straight"], a2: ["Swerve", "Straight"]},
            entries=_make_2x2_entries(a1, a2, table),
        ),
        assumptions=["Mutual escalation produces worst outcome (-10, -10)."],
    )


def stag_hunt_model() -> GameModel:
    a1, a2 = "P1", "P2"
    table = {
        ("Stag", "Stag"): (4, 4),
        ("Stag", "Hare"): (0, 2),
        ("Hare", "Stag"): (2, 0),
        ("Hare", "Hare"): (2, 2),
    }
    return GameModel(
        game_id="BENCH-STAG",
        title="Canonical Stag Hunt (Assurance) Game",
        actors=[Actor(id=a1, name="Player 1"), Actor(id=a2, name="Player 2")],
        strategies=[
            Strategy(id="S1", actor_id=a1, name="Stag"),
            Strategy(id="S2", actor_id=a1, name="Hare"),
            Strategy(id="S3", actor_id=a2, name="Stag"),
            Strategy(id="S4", actor_id=a2, name="Hare"),
        ],
        declared_game_type=GameType.STAG_HUNT,
        payoff_matrix=PayoffMatrix(
            actor_ids=[a1, a2],
            strategies_by_actor={a1: ["Stag", "Hare"], a2: ["Stag", "Hare"]},
            entries=_make_2x2_entries(a1, a2, table),
        ),
        assumptions=["Mutual cooperation (Stag, Stag) Pareto-dominates safe fallback (Hare, Hare)."],
    )


def global_ai_restraint_multilevel_benchmark() -> Tuple[List[Tuple[GameModel, List[Intervention]]], List[str]]:
    """
    Reference Use Case (PRD Section 5):
    Public debate on Dario Amodei's conditional support for a globally verifiable AI development pause.
    Modeled across 3 interacting levels: International, Corporate, Regulatory.
    """
    # Level 1: International Game (US vs China) — Prisoner's Dilemma without verification
    us = Actor(
        id="US",
        name="United States",
        actor_type=ActorType.GOVERNMENT,
        publicly_observable_objectives=["Maintain frontier AI leadership", "Mitigate catastrophic AI risk"],
        observed_behavior=["Export controls on advanced semiconductors", "AI safety institute initiatives"],
        inferred_objectives=["Avoid unilateral capability disadvantage relative to China"],
        constraints=["Domestic political competition", "Verification limits on foreign compute clusters"],
    )
    cn = Actor(
        id="CN",
        name="China",
        actor_type=ActorType.GOVERNMENT,
        publicly_observable_objectives=["Achieve domestic AI self-reliance", "Ensure domestic governance stability"],
        observed_behavior=["Large-scale domestic compute investment", "Targeted AI regulation"],
        inferred_objectives=["Close frontier capability gap and resist external technological containment"],
        constraints=["Hardware access constraints", "Strategic distrust of Western-led verification"],
    )
    l1_table = {
        ("Restrain", "Restrain"): (3, 3),
        ("Restrain", "Accelerate"): (0, 5),
        ("Accelerate", "Restrain"): (5, 0),
        ("Accelerate", "Accelerate"): (1, 1),
    }
    l1_model = GameModel(
        game_id="AI-RESTRAINT-L1-INTL",
        title="Level 1 — International AI Restraint Game (US vs China)",
        level="LEVEL_1_INTERNATIONAL",
        actors=[us, cn],
        strategies=[
            Strategy(id="L1-US-R", actor_id="US", name="Restrain"),
            Strategy(id="L1-US-A", actor_id="US", name="Accelerate"),
            Strategy(id="L1-CN-R", actor_id="CN", name="Restrain"),
            Strategy(id="L1-CN-A", actor_id="CN", name="Accelerate"),
        ],
        declared_game_type=GameType.PRISONERS_DILEMMA,
        payoff_matrix=PayoffMatrix(
            actor_ids=["US", "CN"],
            strategies_by_actor={"US": ["Restrain", "Accelerate"], "CN": ["Restrain", "Accelerate"]},
            entries=_make_2x2_entries("US", "CN", l1_table, provenance=PayoffProvenance.ILLUSTRATIVE),
        ),
        assumptions=[
            "Illustrative ordinal-scale payoffs representing unilateral restraint penalty without verification.",
            "Does not claim to establish private motives of any policymaker or CEO.",
        ],
    )
    l1_intervention = Intervention(
        id="IV-VERIFY-PENALTY",
        name="Globally Verifiable Compute Inspection + Binding Defection Penalty",
        mechanism="Hardware-enabled compute monitoring plus credible sanctions reduces defection payoff by 3 and raises mutual-restraint safety payoff by 1.",
        payoff_deltas={
            "Restrain|Restrain": {"US": 1.0, "CN": 1.0},
            "Restrain|Accelerate": {"CN": -3.0},
            "Accelerate|Restrain": {"US": -3.0},
        },
        affected_dimensions=[PayoffDimension.NATIONAL_SECURITY, PayoffDimension.SAFETY],
        information_change="Converts unobservable training runs into verifiable compliance signals.",
        credibility_note="Requires mutually accepted third-party verification infrastructure.",
    )

    # Level 2: Corporate Competition (Anthropic vs Frontier Peer)
    anth = Actor(
        id="ANTHROPIC",
        name="Anthropic",
        actor_type=ActorType.COMPANY,
        publicly_observable_objectives=["Responsible Scaling Policy", "Conditional support for verifiable global pause"],
        inferred_objectives=["Avoid losing commercial viability from unilateral pause"],
    )
    peer = Actor(
        id="PEER",
        name="Frontier AI Peer (e.g., OpenAI/Google)",
        actor_type=ActorType.COMPANY,
        publicly_observable_objectives=["Frontier capability scaling", "Enterprise market capture"],
        inferred_objectives=["Maintain capital access and market leadership"],
    )
    l2_table = {
        ("Restrain_Safety", "Restrain_Safety"): (3, 3),
        ("Restrain_Safety", "Accelerate"): (0, 5),
        ("Accelerate", "Restrain_Safety"): (5, 0),
        ("Accelerate", "Accelerate"): (1, 1),
    }
    l2_model = GameModel(
        game_id="AI-RESTRAINT-L2-CORP",
        title="Level 2 — Corporate Frontier AI Competition",
        level="LEVEL_2_CORPORATE",
        actors=[anth, peer],
        strategies=[
            Strategy(id="L2-A-R", actor_id="ANTHROPIC", name="Restrain_Safety"),
            Strategy(id="L2-A-A", actor_id="ANTHROPIC", name="Accelerate"),
            Strategy(id="L2-P-R", actor_id="PEER", name="Restrain_Safety"),
            Strategy(id="L2-P-A", actor_id="PEER", name="Accelerate"),
        ],
        declared_game_type=GameType.PRISONERS_DILEMMA,
        payoff_matrix=PayoffMatrix(
            actor_ids=["ANTHROPIC", "PEER"],
            strategies_by_actor={
                "ANTHROPIC": ["Restrain_Safety", "Accelerate"],
                "PEER": ["Restrain_Safety", "Accelerate"],
            },
            entries=_make_2x2_entries("ANTHROPIC", "PEER", l2_table, provenance=PayoffProvenance.ILLUSTRATIVE),
        ),
        assumptions=[
            "Illustrative payoffs showing why unilateral corporate restraint faces severe market-share loss.",
            "Public statements supporting conditional pauses do not establish private corporate motives.",
        ],
    )

    # Level 3: Regulatory Interaction (Regulators vs Frontier Companies) — Stag Hunt / Assurance
    reg = Actor(
        id="REG",
        name="Governments & Regulators",
        actor_type=ActorType.REGULATOR,
        publicly_observable_objectives=["Prevent severe safety incidents", "Preserve national innovation capacity"],
    )
    ind = Actor(
        id="IND",
        name="Frontier AI Industry",
        actor_type=ActorType.INDUSTRY_COALITION,
        publicly_observable_objectives=["Predictable compliance rules", "Competitive parity"],
    )
    l3_table = {
        ("Mandatory_Eval", "Comply"): (4, 4),
        ("Mandatory_Eval", "Resist"): (0, 2),
        ("Voluntary_Only", "Comply"): (2, 0),
        ("Voluntary_Only", "Resist"): (2, 2),
    }
    l3_model = GameModel(
        game_id="AI-RESTRAINT-L3-REG",
        title="Level 3 — Regulatory & Verification Game",
        level="LEVEL_3_REGULATORY",
        actors=[reg, ind],
        strategies=[
            Strategy(id="L3-R-M", actor_id="REG", name="Mandatory_Eval"),
            Strategy(id="L3-R-V", actor_id="REG", name="Voluntary_Only"),
            Strategy(id="L3-I-C", actor_id="IND", name="Comply"),
            Strategy(id="L3-I-R", actor_id="IND", name="Resist"),
        ],
        declared_game_type=GameType.STAG_HUNT,
        payoff_matrix=PayoffMatrix(
            actor_ids=["REG", "IND"],
            strategies_by_actor={
                "REG": ["Mandatory_Eval", "Voluntary_Only"],
                "IND": ["Comply", "Resist"],
            },
            entries=_make_2x2_entries("REG", "IND", l3_table, provenance=PayoffProvenance.ILLUSTRATIVE),
        ),
        assumptions=[
            "Illustrative assurance structure: credible mandatory evaluations + industry compliance Pareto-dominate weak voluntary status quo."
        ],
    )

    cross_deps = [
        "L1 -> L2: Without credible US-China verification (L1), domestic frontier labs (L2) face heightened pressure to accelerate.",
        "L3 -> L2: Mandatory, uniform safety evaluations (L3) reduce the unilateral restraint penalty in corporate competition (L2).",
        "L2 -> L3: Frontier labs' public support for conditional standards (L2) lowers political cost of enacting mandatory evaluations (L3), though it may also raise entry barriers.",
    ]
    return [(l1_model, [l1_intervention]), (l2_model, []), (l3_model, [])], cross_deps
