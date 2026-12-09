"""
M10 — Purpose Fit and Uncertainty Evaluator
===========================================
Checks whether analytical outputs satisfy the selected PurposeFrame, flags missing required
dimensions, catches unsupported certainty / ungrounded scenario probabilities, and recommends
targeted next steps without automatically stopping analysis on low confidence.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Sequence

from backend.app.contracts import (
    Claim,
    GameAnalysis,
    ImpactLevel,
    PurposeFrame,
    PurposeType,
    Scenario,
)

_UNGROUNDED_PROB_RE = re.compile(r"\b\d{1,3}%\s*(?:chance|probability|확률)", re.IGNORECASE)


def evaluate_purpose_fit(
    frame: PurposeFrame,
    claims: Sequence[Claim],
    game_analyses: Sequence[GameAnalysis],
    scenarios: Sequence[Scenario],
) -> Dict[str, Any]:
    missing_requirements: List[str] = []
    warnings: List[str] = []
    recommendations: List[str] = []

    if not claims:
        missing_requirements.append("verified_claims")
        recommendations.append("Run M03 claim extraction before finalizing report.")

    if frame.purpose == PurposeType.STRATEGIC_ANALYSIS:
        if not game_analyses:
            missing_requirements.append("game_model")
            recommendations.append("Construct at least one actor/payoff GameModel via M08.")
        if not scenarios:
            missing_requirements.append("conditional_scenarios")
            recommendations.append("Generate conditional scenarios via M09.")

    # Detect ungrounded scenario probabilities or missing assumptions/indicators
    for sc in scenarios:
        if not sc.unresolved_assumptions:
            warnings.append(f"Scenario '{sc.id}' lacks explicit unresolved_assumptions.")
        if not sc.indicators:
            warnings.append(f"Scenario '{sc.id}' lacks observable monitoring indicators.")
        joined = " ".join([sc.title] + sc.possible_outcomes)
        if _UNGROUNDED_PROB_RE.search(joined):
            warnings.append(f"Scenario '{sc.id}' contains an ungrounded numerical probability claim.")

    # Assess impact level
    if missing_requirements:
        impact = ImpactLevel.CRITICAL
    elif any("ungrounded numerical probability" in w for w in warnings):
        impact = ImpactLevel.HIGH
    elif warnings:
        impact = ImpactLevel.MEDIUM
    else:
        impact = ImpactLevel.LOW

    usable_claims = sum(1 for c in claims if c.usable_for_analysis)
    return {
        "purpose": frame.purpose.value,
        "fit_ok": len(missing_requirements) == 0,
        "impact_level": impact.value,
        "usable_claims_count": usable_claims,
        "total_claims_count": len(claims),
        "missing_requirements": missing_requirements,
        "warnings": warnings,
        "recommendations": recommendations,
    }
