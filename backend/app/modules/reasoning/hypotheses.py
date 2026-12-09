"""
M07 — Hypothesis and Causal Analysis
====================================
Generates competing explanations with mechanisms, assumptions, and discriminating observations.
Temporal sequence alone never establishes causation.
"""
from __future__ import annotations

from typing import List

from backend.app.contracts import (
    Claim,
    EpistemicLabel,
    Evidence,
    Hypothesis,
    HypothesisStatus,
)


def generate_competing_hypotheses(
    claims: List[Claim],
    evidences: List[Evidence],
) -> List[Hypothesis]:
    """Always produces at least 2 competing hypotheses grounded in the article's lead claim."""
    sup_ids = [e.id for e in evidences if e.is_independent]
    lead_claim = claims[0].raw_claim[:120] if claims else "Observed event"
    entities = sorted({e for c in claims for e in c.entities})
    actors_str = ", ".join(entities[:3]) if entities else "the involved actors"
    return [
        Hypothesis(
            id="H1",
            statement=f"Cooperative/stated-goal framing: {actors_str} act primarily to achieve the publicly stated goal in '{lead_claim}'.",
            mechanism="Shared standards, verification, or technological adoption reduce mutual risk and expand ecosystem value.",
            supporting_evidence_ids=sup_ids[:2],
            contradictory_evidence_ids=[],
            assumptions=["Stated objectives align with underlying operational incentives."],
            confidence=0.45,
            discriminating_observations=[
                f"Verifiable operational milestones or open releases by {actors_str}",
                "Independent third-party benchmarks confirming reported claims",
            ],
            remaining_uncertainty="Public statements do not establish private strategic intent.",
            status=HypothesisStatus.UNRESOLVED,
            epistemic_label=EpistemicLabel.HYPOTHESIS,
        ),
        Hypothesis(
            id="H2",
            statement=f"Competitive/strategic-positioning framing: {actors_str} use the initiative around '{lead_claim}' to shape market or regulatory advantage.",
            mechanism="Public positioning or selective openness strengthens competitive moat while shifting compliance/adoption costs onto rivals.",
            supporting_evidence_ids=sup_ids[:1],
            contradictory_evidence_ids=[],
            assumptions=["Actors face competitive pressure that rewards strategic signaling and ecosystem lock-in."],
            confidence=0.45,
            discriminating_observations=[
                f"Divergence between public framing and commercial/regulatory lobbying by {actors_str}",
                "Observed impact on smaller competitors or switching costs",
            ],
            remaining_uncertainty="Cannot distinguish strategic signaling from stated goals without internal records.",
            status=HypothesisStatus.UNRESOLVED,
            epistemic_label=EpistemicLabel.HYPOTHESIS,
        ),
    ]
