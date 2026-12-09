"""
M06 — Evidence Quality and Claim Comparison
===========================================
Assesses source independence (duplicate press-release / wire reporting is NOT independent corroboration)
and distinguishes company statements from verified empirical outcomes.
"""
from __future__ import annotations

from typing import Any, Dict, List

from backend.app.contracts import Claim, Evidence, EvidenceRelation


def assess_evidence_quality(claim: Claim, evidences: List[Evidence]) -> Dict[str, Any]:
    """
    Evaluates independence and overall relation for a claim's evidence set.
    Marks duplicated wire_origin / identical excerpts as `is_independent=False`.
    """
    seen_origins: set[str] = set()
    seen_excerpts: set[str] = set()
    assessed: List[Evidence] = []
    independent_count = 0

    for ev in evidences:
        origin = str(ev.provenance.get("wire_origin") or ev.source_domain or "").strip().lower()
        norm_excerpt = " ".join(ev.excerpt.lower().split())[:120]
        is_dup = (bool(origin) and origin in seen_origins) or (norm_excerpt in seen_excerpts)
        if origin:
            seen_origins.add(origin)
        seen_excerpts.add(norm_excerpt)

        ev_copy = ev.model_copy(update={"is_independent": not is_dup})
        if ev_copy.is_independent:
            independent_count += 1
        assessed.append(ev_copy)

    if independent_count == 0:
        relation = EvidenceRelation.INSUFFICIENT
        note = "No independent external evidence found."
    elif independent_count == 1:
        relation = EvidenceRelation.INSUFFICIENT
        note = "Single independent source only (duplicate wire/press-release copies excluded from corroboration)."
    else:
        relations = {e.relation for e in assessed if e.is_independent}
        if EvidenceRelation.SUPPORTS in relations and EvidenceRelation.CONTRADICTS in relations:
            relation = EvidenceRelation.MIXED
            note = f"Conflicting independent sources ({independent_count} independent)."
        elif EvidenceRelation.CONTRADICTS in relations:
            relation = EvidenceRelation.CONTRADICTS
            note = f"Contradicted by {independent_count} independent sources."
        else:
            relation = EvidenceRelation.SUPPORTS
            note = f"Corroborated by {independent_count} independent sources."

    return {
        "claim_id": claim.id,
        "overall_relation": relation.value,
        "independent_source_count": independent_count,
        "total_evidence_count": len(assessed),
        "assessed_evidences": assessed,
        "explanation": note,
    }
