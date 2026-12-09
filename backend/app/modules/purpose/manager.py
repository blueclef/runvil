"""
M02 — Purpose and Frame Manager
===============================
Implements "Purpose before procedure" using explicit qualitative profiles (not arbitrary universal weights).
Supports:
  - 6 initial analytical purposes (FACT_VERIFICATION, TREND_ANALYSIS, CAUSAL_ANALYSIS,
    IMPACT_ANALYSIS, STRATEGIC_ANALYSIS, INDUSTRY_ANALYSIS)
  - Purpose recommendation from user instructions (never silently overrides explicit selection)
  - Purpose switching with preserved transition history
"""
from __future__ import annotations

import datetime
from typing import Any, Dict, List, Tuple

from backend.app.contracts import SCHEMA_VERSION, PurposeFrame, PurposeType

PURPOSE_PROFILES: Dict[PurposeType, Dict[str, Any]] = {
    PurposeType.FACT_VERIFICATION: {
        "primary_objective": "Verify factual claims against independent external sources and deterministic checks.",
        "priorities": {
            "evidence_traceability": "CRITICAL",
            "source_independence": "CRITICAL",
            "numerical_consistency": "HIGH",
            "strategic_modeling": "OPTIONAL",
        },
        "required_evidence_routes": ["EXTERNAL_EVIDENCE", "DETERMINISTIC_COMPUTATION"],
        "ambiguity_tolerance": "LOW",
        "consequence_sensitivity": "HIGH",
        "output_requirements": ["verified_claims", "evidence_assessment", "unresolved_questions"],
    },
    PurposeType.TREND_ANALYSIS: {
        "primary_objective": "Extract signals, aggregate temporal patterns, and distinguish durable trends from noise.",
        "priorities": {
            "signal_extraction": "HIGH",
            "temporal_comparison": "HIGH",
            "evidence_traceability": "MEDIUM",
            "strategic_modeling": "OPTIONAL",
        },
        "required_evidence_routes": ["EXTERNAL_EVIDENCE", "DETERMINISTIC_COMPUTATION", "MODEL_REASONING"],
        "ambiguity_tolerance": "MEDIUM",
        "consequence_sensitivity": "MEDIUM",
        "output_requirements": ["verified_claims", "trend_signals", "indicators"],
    },
    PurposeType.CAUSAL_ANALYSIS: {
        "primary_objective": "Generate competing causal hypotheses, counterfactuals, and discriminating observations.",
        "priorities": {
            "competing_hypotheses": "CRITICAL",
            "counterfactuals": "HIGH",
            "evidence_traceability": "HIGH",
            "strategic_modeling": "OPTIONAL",
        },
        "required_evidence_routes": ["EXTERNAL_EVIDENCE", "MODEL_REASONING"],
        "ambiguity_tolerance": "MEDIUM",
        "consequence_sensitivity": "HIGH",
        "output_requirements": ["verified_claims", "competing_hypotheses", "unresolved_questions"],
    },
    PurposeType.IMPACT_ANALYSIS: {
        "primary_objective": "Map affected stakeholders, transmission mechanisms, and conditional impact scenarios.",
        "priorities": {
            "stakeholder_mapping": "CRITICAL",
            "transmission_mechanisms": "HIGH",
            "conditional_scenarios": "HIGH",
            "strategic_modeling": "MEDIUM",
        },
        "required_evidence_routes": ["EXTERNAL_EVIDENCE", "DETERMINISTIC_COMPUTATION", "MODEL_REASONING"],
        "ambiguity_tolerance": "MEDIUM",
        "consequence_sensitivity": "HIGH",
        "output_requirements": ["actor_analysis", "conditional_scenarios", "indicators"],
    },
    PurposeType.STRATEGIC_ANALYSIS: {
        "primary_objective": "Analyze actor incentives, strategic game structures, equilibria, interventions, and conditional scenarios.",
        "priorities": {
            "actor_incentives": "CRITICAL",
            "game_modeling": "CRITICAL",
            "payoff_transparency": "CRITICAL",
            "intervention_analysis": "HIGH",
            "conditional_scenarios": "HIGH",
        },
        "required_evidence_routes": ["EXTERNAL_EVIDENCE", "DETERMINISTIC_COMPUTATION", "MODEL_REASONING"],
        "ambiguity_tolerance": "MEDIUM",
        "consequence_sensitivity": "HIGH",
        "output_requirements": [
            "verified_claims",
            "actor_analysis",
            "game_model",
            "equilibria",
            "interventions",
            "conditional_scenarios",
            "indicators",
        ],
    },
    PurposeType.INDUSTRY_ANALYSIS: {
        "primary_objective": "Evaluate competitive structure, market incentives, barriers to entry, and regulatory exposure.",
        "priorities": {
            "competitive_structure": "HIGH",
            "regulatory_exposure": "HIGH",
            "numerical_consistency": "HIGH",
            "game_modeling": "MEDIUM",
        },
        "required_evidence_routes": ["EXTERNAL_EVIDENCE", "DETERMINISTIC_COMPUTATION", "MODEL_REASONING"],
        "ambiguity_tolerance": "MEDIUM",
        "consequence_sensitivity": "MEDIUM",
        "output_requirements": ["verified_claims", "actor_analysis", "conditional_scenarios"],
    },
}


def build_purpose_frame(purpose: PurposeType) -> PurposeFrame:
    if purpose not in PURPOSE_PROFILES:
        raise ValueError(f"Unsupported purpose: {purpose}")
    prof = PURPOSE_PROFILES[purpose]
    return PurposeFrame(
        purpose=purpose,
        primary_objective=prof["primary_objective"],
        priorities=dict(prof["priorities"]),
        required_evidence_routes=list(prof["required_evidence_routes"]),
        ambiguity_tolerance=prof["ambiguity_tolerance"],
        consequence_sensitivity=prof["consequence_sensitivity"],
        output_requirements=list(prof["output_requirements"]),
        version=SCHEMA_VERSION,
    )


def recommend_purpose(user_instruction: str) -> Tuple[PurposeType, str]:
    """Recommends a PurposeType from Korean/English instruction text without overriding explicit user choice."""
    low = (user_instruction or "").lower()
    if any(k in low for k in ("게임", "균형", "인센티브", "전략", "행위자", "game", "equilibrium", "incentive", "strategic", "restraint", "pause")):
        return PurposeType.STRATEGIC_ANALYSIS, "Detected strategic interaction / incentive / game-theoretic cues."
    if any(k in low for k in ("사실", "팩트", "검증", "진위", "fact", "verify", "true or false")):
        return PurposeType.FACT_VERIFICATION, "Detected factual verification cues."
    if any(k in low for k in ("원인", "인과", "왜", "가설", "causal", "why", "hypothesis", "counterfactual")):
        return PurposeType.CAUSAL_ANALYSIS, "Detected causal / explanatory cues."
    if any(k in low for k in ("파급", "영향", "시나리오", "impact", "consequence", "stakeholder")):
        return PurposeType.IMPACT_ANALYSIS, "Detected stakeholder impact / scenario cues."
    if any(k in low for k in ("산업", "시장", "경쟁", "비즈니스", "규제", "industry", "market", "business", "competit")):
        return PurposeType.INDUSTRY_ANALYSIS, "Detected industry / market / competitive analysis cues."
    if any(k in low for k in ("트렌드", "추세", "흐름", "trend", "signal", "temporal")):
        return PurposeType.TREND_ANALYSIS, "Detected trend / temporal signal cues."
    return PurposeType.FACT_VERIFICATION, "Default fallback to FACT_VERIFICATION when no specialized cue is detected."


def change_purpose(
    current_frame: PurposeFrame,
    new_purpose: PurposeType,
    history: List[Dict[str, Any]],
    reason: str = "",
) -> Tuple[PurposeFrame, List[Dict[str, Any]]]:
    """Transitions to a new PurposeFrame while preserving prior frame metadata in history."""
    new_frame = build_purpose_frame(new_purpose)
    updated_history = list(history)
    updated_history.append({
        "from_purpose": current_frame.purpose.value,
        "to_purpose": new_frame.purpose.value,
        "reason": reason,
        "changed_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    })
    return new_frame, updated_history
