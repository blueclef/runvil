"""
M05 — Adaptive Evidence Router
==============================
Routes claims across:
  - Route A: EXTERNAL_EVIDENCE (isolated search provider)
  - Route B: DETERMINISTIC_COMPUTATION (arithmetic, %, ratio checks)
  - Route C: MODEL_REASONING (assumptions, counterarguments, strategic interpretation)
Failure in one route NEVER erases successful independent routes (returns partial=True).
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

from backend.app.contracts import (
    Claim,
    EpistemicLabel,
    Evidence,
    EvidenceRelation,
    PurposeFrame,
)
from backend.app.core.providers import LLMProvider, SearchProvider


def _run_deterministic_check(claim: Claim) -> Dict[str, Any]:
    nums = [float(m.group(1)) for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", claim.raw_claim)]
    fracs = []
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*건\s*중\s*(\d+(?:\.\d+)?)\s*건", claim.raw_claim):
        total, part = float(m.group(1)), float(m.group(2))
        if total > 0:
            fracs.append({"expr": m.group(0), "computed_pct": round(part / total * 100.0, 2)})
    return {
        "percentages": nums,
        "fraction_conversions": fracs,
        "within_0_100": all(0.0 <= n <= 100.0 for n in nums),
        "epistemic_label": EpistemicLabel.COMPUTED.value,
    }


def route_claim_evidence(
    claim: Claim,
    frame: PurposeFrame,
    search_provider: Optional[SearchProvider] = None,
    llm_provider: Optional[LLMProvider] = None,
) -> Dict[str, Any]:
    routes = list(frame.required_evidence_routes)
    evidences: List[Evidence] = []
    computation: Optional[Dict[str, Any]] = None
    reasoning: Optional[Dict[str, Any]] = None
    route_errors: Dict[str, str] = {}

    if "EXTERNAL_EVIDENCE" in routes and search_provider is not None:
        try:
            hits = search_provider.search(claim.raw_claim[:120])
            for idx, hit in enumerate(hits, 1):
                evidences.append(
                    Evidence(
                        id=f"EV-{claim.id}-{idx}",
                        claim_id=claim.id,
                        source_url=hit.get("url"),
                        source_domain=hit.get("domain"),
                        excerpt=hit.get("excerpt", ""),
                        relation=EvidenceRelation.SUPPORTS,
                        is_independent=True,
                        epistemic_label=EpistemicLabel.VERIFIED_BY_SOURCE,
                        provenance={
                            "route": "EXTERNAL_EVIDENCE",
                            "wire_origin": hit.get("wire_origin", hit.get("domain", "")),
                        },
                    )
                )
        except Exception as exc:
            route_errors["EXTERNAL_EVIDENCE"] = f"{type(exc).__name__}: {exc}"

    if "DETERMINISTIC_COMPUTATION" in routes:
        try:
            computation = _run_deterministic_check(claim)
        except Exception as exc:
            route_errors["DETERMINISTIC_COMPUTATION"] = f"{type(exc).__name__}: {exc}"

    if "MODEL_REASONING" in routes:
        try:
            if llm_provider is not None:
                resp = llm_provider.generate({"claim": claim.raw_claim, "purpose": frame.purpose.value})
                reasoning = {
                    "analysis": resp.get("text", ""),
                    "epistemic_label": EpistemicLabel.INFERRED.value,
                }
            else:
                reasoning = {
                    "analysis": f"Offline deterministic cue: check hidden assumptions and counterarguments for {claim.claim_type.value} claim.",
                    "epistemic_label": EpistemicLabel.INFERRED.value,
                }
        except Exception as exc:
            route_errors["MODEL_REASONING"] = f"{type(exc).__name__}: {exc}"

    succeeded = sum(1 for x in (bool(evidences), computation is not None, reasoning is not None) if x)
    return {
        "claim_id": claim.id,
        "evidences": evidences,
        "computation": computation,
        "reasoning": reasoning,
        "route_errors": route_errors,
        "partial": bool(route_errors) and succeeded > 0,
    }
