"""
M04 — Heuristic and Context Resolver
====================================
Resolves harmless surface variations (L1), recoverable contextual/unit expressions (L2),
preserves multiple plausible interpretations (L3), and isolates material semantic/factual risk (L4).
Never overwrites original_text. Keeps confidence separate from usable_for_analysis.
"""
from __future__ import annotations

import re
from typing import List

from backend.app.contracts import (
    Claim,
    EpistemicLabel,
    ImpactLevel,
    Interpretation,
    ResolutionLevel,
)

_FRAC_RE = re.compile(r"(\d+(?:\.\d+)?)\s*건\s*중\s*(\d+(?:\.\d+)?)\s*건")
_ENTITY_ALIASES = {
    "나이트팰컨": "나이트팔콘(NightFalcon)",
    "U.S.": "United States",
    "오픈AI": "OpenAI",
}


def resolve_claim_context(claim: Claim, context_window: str = "") -> Interpretation:
    orig = claim.raw_claim
    low = orig.lower()

    # L4: Material semantic/factual risk (meaning-changing negation conflict or missing denominator on high-stakes claim)
    if ("not " in low and "always" in low) or ("never" in low and "only if" in low) or ("부정" in orig and "사실" in orig):
        return Interpretation(
            original_text=orig,
            normalized_text=re.sub(r"\s+", " ", orig).strip(),
            inferred_meaning=None,
            alternative_interpretations=[
                f"Literal reading: {orig}",
                "Qualified negation reading — requires direct source verification before relying on conclusion.",
            ],
            resolution_level=ResolutionLevel.L4,
            semantic_distance="HIGH",
            consequence_risk=ImpactLevel.CRITICAL,
            confidence=0.25,
            usable_for_analysis=False,
            explanation="L4 material semantic/negation risk isolated; original text preserved.",
            epistemic_label=EpistemicLabel.UNRESOLVED,
        )

    # L3: Ambiguous conditional / competing interpretations (e.g., 'might', 'could', 'ambiguous pronoun')
    if any(k in low for k in ("might ", "could ", "it ", "they ", "가능성", "해석")):
        alts: List[str] = [
            f"Direct reading: {orig}",
            "Conditional/qualified interpretation: outcome depends on unstated assumptions or actor context.",
        ]
        return Interpretation(
            original_text=orig,
            normalized_text=re.sub(r"\s+", " ", orig).strip(),
            inferred_meaning=alts[0],
            alternative_interpretations=alts,
            resolution_level=ResolutionLevel.L3,
            semantic_distance="MEDIUM",
            consequence_risk=ImpactLevel.MEDIUM,
            confidence=0.5,
            usable_for_analysis=True,
            explanation="L3 multiple plausible meanings preserved for downstream hypothesis comparison.",
            epistemic_label=EpistemicLabel.INFERRED,
        )

    # L2: Recoverable ratio/unit/rounding variation (e.g. '10건 중 3건' -> '약 30% (3/10)')
    m_frac = _FRAC_RE.search(orig)
    if m_frac:
        total, part = float(m_frac.group(1)), float(m_frac.group(2))
        pct = round(part / total * 100.0, 2) if total else 0.0
        inferred = f"{orig} [해석: {part:g}/{total:g} = {pct:.2f}% (근사/반올림 주의)]"
        return Interpretation(
            original_text=orig,
            normalized_text=re.sub(r"\s+", " ", orig).strip(),
            inferred_meaning=inferred,
            alternative_interpretations=[],
            resolution_level=ResolutionLevel.L2,
            semantic_distance="LOW",
            consequence_risk=ImpactLevel.LOW,
            confidence=0.85,
            usable_for_analysis=True,
            explanation="L2 recoverable fraction-to-percentage expression; original preserved verbatim.",
            epistemic_label=EpistemicLabel.COMPUTED,
        )

    # L1: Surface normalization (whitespace / entity naming alias)
    norm = re.sub(r"\s+", " ", orig).strip()
    applied_aliases = []
    for k, v in _ENTITY_ALIASES.items():
        if k in norm and v not in norm:
            applied_aliases.append(f"{k}->{v}")
    return Interpretation(
        original_text=orig,
        normalized_text=norm,
        inferred_meaning=norm,
        alternative_interpretations=[],
        resolution_level=ResolutionLevel.L1,
        semantic_distance="LOW",
        consequence_risk=ImpactLevel.LOW,
        confidence=0.9,
        usable_for_analysis=True,
        explanation=(
            f"L1 surface normalization ({', '.join(applied_aliases)})"
            if applied_aliases
            else "L1 clean surface text; no intervention needed."
        ),
        epistemic_label=EpistemicLabel.VERIFIED_BY_SOURCE,
    )
