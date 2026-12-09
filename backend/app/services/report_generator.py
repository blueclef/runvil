"""
M12 — Report Synthesis and Export
=================================
Produces traceable reports in Markdown or JSON with all 16 required PRD/M12 sections.
Explicitly separates observed facts, computations, inferences, assumptions, and speculative scenarios.
"""
from __future__ import annotations

from typing import Any, Dict, List, Union

REQUIRED_REPORT_SECTIONS = [
    "1. Executive Summary",
    "2. Analytical Purpose",
    "3. Event and Context",
    "4. Verified Claims",
    "5. Contextual Interpretations",
    "6. Evidence Assessment",
    "7. Competing Hypotheses",
    "8. Actor and Incentive Analysis",
    "9. Game-Theoretic Model",
    "10. Equilibrium and Strategic Interaction",
    "11. Intervention Analysis",
    "12. Conditional Scenarios",
    "13. Unresolved Questions",
    "14. Indicators to Monitor",
    "15. Limitations and Assumptions",
    "16. Sources and Provenance",
]


def generate_report(bundle: Dict[str, Any], fmt: str = "markdown") -> Union[str, Dict[str, Any]]:
    article = bundle["article"]
    analysis = bundle["analysis"]
    run = bundle["run"]
    claims = bundle.get("claims", [])
    interps = bundle.get("interpretations", [])
    ev_assessments = bundle.get("evidence_assessments", [])
    hyps = bundle.get("hypotheses", [])
    actors = bundle.get("actors", [])
    games = bundle.get("games", [])
    cross_deps = bundle.get("cross_level_dependencies", [])
    scenarios = bundle.get("scenarios", [])
    purpose_eval = bundle.get("purpose_evaluation", {})

    if fmt.lower() == "json":
        return {
            "report_sections": REQUIRED_REPORT_SECTIONS,
            "analysis_id": analysis.id,
            "run_id": run.run_id,
            "state": run.state.value,
            "purpose": analysis.purpose_frame.model_dump(mode="json"),
            "article": article.model_dump(mode="json"),
            "claims": [c.model_dump(mode="json") for c in claims],
            "interpretations": [i.model_dump(mode="json") for i in interps],
            "evidence_assessments": [
                {k: v for k, v in ea.items() if k != "assessed_evidences"} for ea in ev_assessments
            ],
            "hypotheses": [h.model_dump(mode="json") for h in hyps],
            "actors": [a.model_dump(mode="json") for a in actors],
            "games": [g.model_dump(mode="json") for g in games],
            "cross_level_dependencies": cross_deps,
            "scenarios": [s.model_dump(mode="json") for s in scenarios],
            "purpose_evaluation": purpose_eval,
        }

    lines: List[str] = [
        f"# Strategic News Analysis Report — {article.title or article.id}",
        "",
        "## 1. Executive Summary",
        f"- Analysis ID: `{analysis.id}` | Run ID: `{run.run_id}` | State: `{run.state.value}`",
        f"- Extracted `{len(claims)}` atomic claims, `{len(hyps)}` competing hypotheses, `{len(games)}` game models, and `{len(scenarios)}` conditional scenarios.",
        f"- Purpose Fit: `fit_ok={purpose_eval.get('fit_ok')}` | Uncertainty Impact: `{purpose_eval.get('impact_level')}`",
        "",
        "## 2. Analytical Purpose",
        f"- Purpose: `{analysis.purpose_frame.purpose.value}`",
        f"- Objective: {analysis.purpose_frame.primary_objective}",
        f"- Required Routes: `{', '.join(analysis.purpose_frame.required_evidence_routes)}`",
        "",
        "## 3. Event and Context",
        f"- Article ID: `{article.id}` | Content Hash: `{article.content_hash[:16]}...` | Acquisition: `{article.provenance.get('acquisition_mode')}`",
        f"- Excerpt: {article.raw_content[:260]}",
        "",
        "## 4. Verified Claims",
    ]
    for c in claims:
        lines.append(f"- `{c.id}` [{c.claim_type.value} | {c.epistemic_label.value} | conf={c.confidence}]: {c.raw_claim}")

    lines.extend(["", "## 5. Contextual Interpretations"])
    for c, it in zip(claims, interps):
        lines.append(f"- `{c.id}` [{it.resolution_level.value} | usable={it.usable_for_analysis}]: {it.explanation}")

    lines.extend(["", "## 6. Evidence Assessment"])
    for ea in ev_assessments:
        lines.append(
            f"- `{ea['claim_id']}`: relation=`{ea['overall_relation']}` (independent={ea['independent_source_count']}/{ea['total_evidence_count']}) — {ea['explanation']}"
        )

    lines.extend(["", "## 7. Competing Hypotheses"])
    for h in hyps:
        lines.append(f"- `{h.id}` [{h.status.value} | {h.epistemic_label.value}]: {h.statement}")

    lines.extend(["", "## 8. Actor and Incentive Analysis"])
    if actors:
        for a in actors:
            lines.append(
                f"- **{a.name}** (`{a.actor_type.value}`): observed={a.publicly_observable_objectives} | inferred={a.inferred_objectives}"
            )
    else:
        lines.append("- No actor model constructed under current purpose frame.")

    lines.extend(["", "## 9. Game-Theoretic Model"])
    for g in games:
        lines.append(f"- `{g.game_id}` ({g.level}): **{g.game_type.value}** — {g.game_type_rationale}")

    lines.extend(["", "## 10. Equilibrium and Strategic Interaction"])
    for g in games:
        eqs = [e["profile"] for e in g.equilibria]
        lines.append(f"- `{g.game_id}` Pure Nash Equilibria (`COMPUTED`): `{eqs}`")
    for dep in cross_deps:
        lines.append(f"- Cross-Level Dependency: {dep}")

    lines.extend(["", "## 11. Intervention Analysis"])
    iv_found = False
    for g in games:
        for iv in g.interventions:
            iv_found = True
            lines.append(f"- `{iv.intervention_id}` ({iv.intervention_name}): {iv.incentive_shift_summary}")
    if not iv_found:
        lines.append("- No interventions evaluated.")

    lines.extend(["", "## 12. Conditional Scenarios"])
    for sc in scenarios:
        lines.append(f"- `{sc.id}` [{sc.scenario_type.value} | {sc.epistemic_label.value}]: **{sc.title}** — outcomes={sc.possible_outcomes}")

    lines.extend(["", "## 13. Unresolved Questions"])
    for h in hyps:
        lines.append(f"- ({h.id}) {h.remaining_uncertainty}")
    if bundle.get("route_errors"):
        lines.append(f"- Partial route errors recorded: `{bundle['route_errors']}`")

    lines.extend(["", "## 14. Indicators to Monitor"])
    indicators = sorted({ind for sc in scenarios for ind in sc.indicators})
    for ind in indicators:
        lines.append(f"- {ind}")

    lines.extend(["", "## 15. Limitations and Assumptions"])
    for g in games:
        for lim in g.limitations[:2]:
            lines.append(f"- ({g.game_id}) {lim}")

    lines.extend([
        "",
        "## 16. Sources and Provenance",
        f"- Requested URL: `{article.requested_url}` | Final URL: `{article.final_url}`",
        f"- Immutable Source Hash: `{article.content_hash}` | Schema Version: `{article.schema_version}`",
    ])
    return "\n".join(lines)
