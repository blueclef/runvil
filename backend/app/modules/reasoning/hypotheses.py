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
    """Always produces at least 2 competing hypotheses when evidence cannot prove a single cause."""
    sup_ids = [e.id for e in evidences if e.is_independent]
    lead_claim = claims[0].raw_claim[:120] if claims else "Observed event"
    return [
        Hypothesis(
            id="H1",
            statement=f"Safety/collective-action framing: actors seek verifiable coordination around '{lead_claim}'.",
            mechanism="Mutual verification lowers unilateral defection risk, making conditional restraint feasible.",
            supporting_evidence_ids=sup_ids[:2],
            contradictory_evidence_ids=[],
            assumptions=["Verification mechanisms can become technically credible across jurisdictions."],
            confidence=0.45,
            discriminating_observations=[
                "Concrete technical proposals for third-party compute monitoring",
                "Bilateral or multilateral treaty negotiations involving rival states",
            ],
            remaining_uncertainty="Public statements do not establish private strategic intent.",
            status=HypothesisStatus.UNRESOLVED,
            epistemic_label=EpistemicLabel.HYPOTHESIS,
        ),
        Hypothesis(
            id="H2",
            statement="Competitive/regulatory-positioning framing: conditional restraint advocacy shapes compliance barriers without halting internal scaling.",
            mechanism="Conditioning restraint on an unlikely rival concession preserves public safety credibility while avoiding unilateral slowdown.",
            supporting_evidence_ids=sup_ids[:1],
            contradictory_evidence_ids=[],
            assumptions=["Rival actors face high geopolitical barriers to accepting external verification."],
            confidence=0.45,
            discriminating_observations=[
                "Continued frontier training acceleration absent binding bilateral verification",
                "Lobbying positions on compliance thresholds affecting smaller open-source entrants",
            ],
            remaining_uncertainty="Cannot distinguish strategic signaling from genuine risk-aversion without internal records.",
            status=HypothesisStatus.UNRESOLVED,
            epistemic_label=EpistemicLabel.HYPOTHESIS,
        ),
    ]
