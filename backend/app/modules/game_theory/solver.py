"""
M08 — Deterministic Game-Theoretic Analysis Solver
==================================================
Pure Python mathematical solver decoupled from LLMs.
LLMs may propose candidate actors, strategies, or assumed payoffs;
ALL mathematical calculations (best responses, dominance, Nash equilibria,
Pareto efficiency, sensitivity, and intervention shifts) are computed here deterministically.
"""
from __future__ import annotations

import itertools
from typing import Any, Dict, List, Optional, Sequence, Tuple

from backend.app.contracts import (
    EpistemicLabel,
    GameAnalysis,
    GameModel,
    GameType,
    Intervention,
    InterventionEffect,
    PayoffEntry,
    PayoffMatrix,
    PayoffProvenance,
)


def _all_profiles(matrix: PayoffMatrix) -> List[Tuple[str, ...]]:
    strat_lists = [matrix.strategies_by_actor[aid] for aid in matrix.actor_ids]
    return list(itertools.product(*strat_lists))


def _build_lookup(matrix: PayoffMatrix) -> Dict[Tuple[str, Tuple[str, ...]], PayoffEntry]:
    lookup: Dict[Tuple[str, Tuple[str, ...]], PayoffEntry] = {}
    for entry in matrix.entries:
        key = (entry.actor_id, tuple(entry.strategy_profile))
        if key in lookup:
            raise ValueError(f"Duplicate payoff entry for actor={entry.actor_id}, profile={entry.strategy_profile}")
        lookup[key] = entry
    return lookup


def validate_payoff_matrix(matrix: PayoffMatrix) -> Tuple[Dict[Tuple[str, Tuple[str, ...]], PayoffEntry], List[str]]:
    """
    Validates completeness and provenance of a finite normal-form PayoffMatrix.
    Raises ValueError if any (actor, strategy_profile) payoff is missing.
    Returns (lookup, warnings).
    """
    lookup = _build_lookup(matrix)
    profiles = _all_profiles(matrix)
    missing: List[str] = []
    for prof in profiles:
        for aid in matrix.actor_ids:
            if (aid, prof) not in lookup:
                missing.append(f"({aid}, {prof})")
    if missing:
        raise ValueError(f"Incomplete payoff matrix — missing {len(missing)} entries: {', '.join(missing[:6])}")

    warnings: List[str] = []
    provenances = {e.provenance for e in matrix.entries}
    if PayoffProvenance.ILLUSTRATIVE in provenances:
        warnings.append(
            "ILLUSTRATIVE_PAYOFF_WARNING: Payoff matrix contains illustrative placeholders; "
            "mathematical equilibria are conditional on these assumptions, not empirical predictions."
        )
    if PayoffProvenance.MODEL_ASSUMED in provenances:
        warnings.append(
            "MODEL_ASSUMED_PAYOFF_WARNING: Payoff matrix contains model-assumed values; "
            "treat equilibrium outcomes as analytical hypotheses."
        )
    if matrix.is_ordinal_only or all(e.value is None and e.ordinal_rank is not None for e in matrix.entries):
        warnings.append(
            "ORDINAL_ONLY_PAYOFF_NOTE: Payoffs are ordinal rankings only; "
            "pure-strategy best responses and Nash equilibria are valid, but cardinal mixed-strategy probabilities are not computed."
        )
    return lookup, warnings


def compute_best_responses(matrix: PayoffMatrix) -> List[Dict[str, Any]]:
    """
    Computes exact best responses for each actor against every opponent strategy profile.
    Handles payoff ties by returning all tied best-response strategies.
    """
    lookup, _ = validate_payoff_matrix(matrix)
    results: List[Dict[str, Any]] = []

    for idx, aid in enumerate(matrix.actor_ids):
        other_indices = [i for i in range(len(matrix.actor_ids)) if i != idx]
        other_actors = [matrix.actor_ids[i] for i in other_indices]
        other_strat_lists = [matrix.strategies_by_actor[oa] for oa in other_actors]

        for opp_profile in itertools.product(*other_strat_lists):
            best_score: Optional[float] = None
            best_strats: List[str] = []
            scores_by_strat: Dict[str, float] = {}

            for s in matrix.strategies_by_actor[aid]:
                full_profile_list = [""] * len(matrix.actor_ids)
                full_profile_list[idx] = s
                for oi, os_val in zip(other_indices, opp_profile):
                    full_profile_list[oi] = os_val
                full_profile = tuple(full_profile_list)
                sc = lookup[(aid, full_profile)].effective_score()
                scores_by_strat[s] = sc
                if best_score is None or sc > best_score + 1e-12:
                    best_score = sc
                    best_strats = [s]
                elif abs(sc - best_score) <= 1e-12:
                    best_strats.append(s)

            results.append({
                "actor_id": aid,
                "opponent_profile": dict(zip(other_actors, opp_profile)),
                "best_responses": best_strats,
                "best_payoff": best_score,
                "has_tie": len(best_strats) > 1,
                "all_payoffs": scores_by_strat,
            })
    return results


def detect_dominant_strategies(matrix: PayoffMatrix) -> Dict[str, Dict[str, List[str]]]:
    """Detects strictly dominant and weakly dominant strategies for each actor."""
    lookup, _ = validate_payoff_matrix(matrix)
    out: Dict[str, Dict[str, List[str]]] = {}

    for idx, aid in enumerate(matrix.actor_ids):
        strats = matrix.strategies_by_actor[aid]
        other_indices = [i for i in range(len(matrix.actor_ids)) if i != idx]
        other_actors = [matrix.actor_ids[i] for i in other_indices]
        opp_profiles = list(itertools.product(*(matrix.strategies_by_actor[oa] for oa in other_actors)))

        strict_dom: List[str] = []
        weak_dom: List[str] = []

        for s in strats:
            others = [o for o in strats if o != s]
            if not others:
                continue
            is_strict = True
            is_weak = True
            has_strict_advantage_somewhere = False

            for o in others:
                for opp in opp_profiles:
                    p_s = [""] * len(matrix.actor_ids)
                    p_o = [""] * len(matrix.actor_ids)
                    p_s[idx], p_o[idx] = s, o
                    for oi, ov in zip(other_indices, opp):
                        p_s[oi] = ov
                        p_o[oi] = ov
                    sc_s = lookup[(aid, tuple(p_s))].effective_score()
                    sc_o = lookup[(aid, tuple(p_o))].effective_score()
                    if sc_s <= sc_o + 1e-12:
                        is_strict = False
                    if sc_s < sc_o - 1e-12:
                        is_weak = False
                    if sc_s > sc_o + 1e-12:
                        has_strict_advantage_somewhere = True

            if is_strict:
                strict_dom.append(s)
            elif is_weak and has_strict_advantage_somewhere:
                weak_dom.append(s)

        out[aid] = {
            "strictly_dominant": strict_dom,
            "weakly_dominant": weak_dom,
        }
    return out


def find_pure_nash_equilibria(matrix: PayoffMatrix) -> List[Dict[str, Any]]:
    """Finds all pure-strategy Nash equilibria via mutual best-response fixed points."""
    lookup, _ = validate_payoff_matrix(matrix)
    br_rows = compute_best_responses(matrix)

    # Map (actor_id, opp_profile_tuple) -> set of best response strategies
    br_map: Dict[Tuple[str, Tuple[Tuple[str, str], ...]], set[str]] = {}
    for row in br_rows:
        opp_key = tuple(sorted(row["opponent_profile"].items()))
        br_map[(row["actor_id"], opp_key)] = set(row["best_responses"])

    equilibria: List[Dict[str, Any]] = []
    for prof in _all_profiles(matrix):
        is_nash = True
        for idx, aid in enumerate(matrix.actor_ids):
            opp_key = tuple(
                sorted((matrix.actor_ids[i], prof[i]) for i in range(len(matrix.actor_ids)) if i != idx)
            )
            if prof[idx] not in br_map[(aid, opp_key)]:
                is_nash = False
                break
        if is_nash:
            payoffs = {aid: lookup[(aid, prof)].effective_score() for aid in matrix.actor_ids}
            equilibria.append({
                "profile": prof,
                "profile_by_actor": dict(zip(matrix.actor_ids, prof)),
                "payoffs": payoffs,
                "type": "PURE_STRATEGY_NASH",
            })
    return equilibria


def compare_pareto_efficiency(matrix: PayoffMatrix) -> List[Dict[str, Any]]:
    """
    Identifies Pareto-optimal profiles and checks whether each profile is Pareto-dominated.
    Explicitly distinguishes Nash equilibrium from Pareto efficiency.
    """
    lookup, _ = validate_payoff_matrix(matrix)
    profiles = _all_profiles(matrix)
    nash_profiles = {e["profile"] for e in find_pure_nash_equilibria(matrix)}
    scores = {p: [lookup[(aid, p)].effective_score() for aid in matrix.actor_ids] for p in profiles}

    out: List[Dict[str, Any]] = []
    for p in profiles:
        dominated_by: List[Tuple[str, ...]] = []
        for q in profiles:
            if q == p:
                continue
            ge_all = all(scores[q][i] >= scores[p][i] - 1e-12 for i in range(len(matrix.actor_ids)))
            gt_one = any(scores[q][i] > scores[p][i] + 1e-12 for i in range(len(matrix.actor_ids)))
            if ge_all and gt_one:
                dominated_by.append(q)
        out.append({
            "profile": p,
            "payoffs": dict(zip(matrix.actor_ids, scores[p])),
            "is_pareto_optimal": len(dominated_by) == 0,
            "pareto_dominated_by": dominated_by,
            "is_nash_equilibrium": p in nash_profiles,
        })
    return out


def classify_2x2_game(matrix: PayoffMatrix) -> Tuple[GameType, str]:
    """
    Classifies a 2-player 2x2 normal-form game into standard structures when valid,
    otherwise returns CUSTOM_GAME with an explanation (never forces a misleading label).
    """
    if len(matrix.actor_ids) != 2:
        return (GameType.CUSTOM_GAME, f"{len(matrix.actor_ids)}-player game; not a standard 2x2 canonical game.")
    a1, a2 = matrix.actor_ids
    s1, s2 = matrix.strategies_by_actor[a1], matrix.strategies_by_actor[a2]
    if len(s1) != 2 or len(s2) != 2:
        return (GameType.CUSTOM_GAME, f"Strategy counts ({len(s1)}x{len(s2)}) are not 2x2.")

    nash = find_pure_nash_equilibria(matrix)
    pareto = compare_pareto_efficiency(matrix)
    dom = detect_dominant_strategies(matrix)

    nash_profs = [e["profile"] for e in nash]
    pareto_by_prof = {p["profile"]: p for p in pareto}

    # 1. Prisoner's Dilemma: unique pure Nash from strictly dominant strategies, and Nash is Pareto-dominated
    if (
        len(nash_profs) == 1
        and len(dom[a1]["strictly_dominant"]) == 1
        and len(dom[a2]["strictly_dominant"]) == 1
        and not pareto_by_prof[nash_profs[0]]["is_pareto_optimal"]
    ):
        return (
            GameType.PRISONERS_DILEMMA,
            f"Unique strictly dominant Nash equilibrium {nash_profs[0]} is Pareto-dominated by "
            f"{pareto_by_prof[nash_profs[0]]['pareto_dominated_by']}.",
        )

    # 2. Two pure Nash equilibria -> distinguish Coordination, Stag Hunt, and Chicken
    if len(nash_profs) == 2:
        p1, p2 = nash_profs[0], nash_profs[1]
        diag = (p1[0] != p2[0]) and (p1[1] != p2[1])
        if diag:
            # Check if one Nash strictly Pareto-dominates the other (Stag Hunt)
            p1_scores = [pareto_by_prof[p1]["payoffs"][a1], pareto_by_prof[p1]["payoffs"][a2]]
            p2_scores = [pareto_by_prof[p2]["payoffs"][a1], pareto_by_prof[p2]["payoffs"][a2]]
            p1_dom_p2 = (p1_scores[0] > p2_scores[0] and p1_scores[1] > p2_scores[1])
            p2_dom_p1 = (p2_scores[0] > p1_scores[0] and p2_scores[1] > p1_scores[1])

            # Check anti-coordination / Chicken: the two equilibria are off-diagonal AND
            # each player prefers the equilibrium where they play different roles (asymmetric payoffs)
            asym_preference = (
                (p1_scores[0] > p2_scores[0] and p1_scores[1] < p2_scores[1])
                or (p1_scores[0] < p2_scores[0] and p1_scores[1] > p2_scores[1])
            )
            # In Chicken, the mutual-aggression off-equilibrium gives worst payoff to BOTH players
            non_nash = [pr for pr in _all_profiles(matrix) if pr not in nash_profs]
            has_mutual_crash = any(
                all(
                    pareto_by_prof[pr]["payoffs"][aid] < min(pareto_by_prof[p1]["payoffs"][aid], pareto_by_prof[p2]["payoffs"][aid])
                    for aid in (a1, a2)
                )
                for pr in non_nash
            )
            if asym_preference and has_mutual_crash:
                return (
                    GameType.CHICKEN_GAME,
                    f"Two asymmetric pure Nash equilibria {nash_profs} with a mutually worst crash outcome.",
                )
            if p1_dom_p2 or p2_dom_p1:
                best_eq = p1 if p1_dom_p2 else p2
                safe_eq = p2 if p1_dom_p2 else p1
                return (
                    GameType.STAG_HUNT,
                    f"Two pure Nash equilibria: payoff-dominant {best_eq} strictly Pareto-dominates risk-safe {safe_eq}.",
                )
            return (
                GameType.COORDINATION_GAME,
                f"Two pure Nash equilibria {nash_profs} without strict Pareto dominance between them.",
            )

    return (
        GameType.CUSTOM_GAME,
        f"Structure with {len(nash_profs)} pure Nash equilibrium(s) does not match a canonical 2x2 archetype; kept as CUSTOM_GAME.",
    )


def run_sensitivity_analysis(matrix: PayoffMatrix, delta: float = 1.0) -> List[Dict[str, Any]]:
    """
    Perturbs each payoff entry by +delta and -delta to check whether the pure Nash equilibrium set changes.
    """
    validate_payoff_matrix(matrix)
    base_eq = sorted(e["profile"] for e in find_pure_nash_equilibria(matrix))
    results: List[Dict[str, Any]] = []

    for idx, entry in enumerate(matrix.entries):
        base_score = entry.effective_score()
        for sign, label in ((1.0, f"+{delta:g}"), (-1.0, f"-{delta:g}")):
            new_entries = list(matrix.entries)
            if entry.value is not None:
                new_entries[idx] = entry.model_copy(update={"value": base_score + sign * delta})
            else:
                new_rank = max(1, int(round(base_score + sign * delta)))
                new_entries[idx] = entry.model_copy(update={"ordinal_rank": new_rank})
            perturbed = matrix.model_copy(update={"entries": new_entries})
            new_eq = sorted(e["profile"] for e in find_pure_nash_equilibria(perturbed))
            if new_eq != base_eq:
                results.append({
                    "actor_id": entry.actor_id,
                    "profile": entry.strategy_profile,
                    "perturbation": label,
                    "equilibria_before": base_eq,
                    "equilibria_after": new_eq,
                    "sensitive": True,
                })
    return results


def evaluate_intervention(matrix: PayoffMatrix, intervention: Intervention) -> InterventionEffect:
    """
    Applies an intervention's payoff deltas to a copy of the PayoffMatrix and compares
    Nash equilibria before vs after.
    """
    validate_payoff_matrix(matrix)
    eq_before = sorted(e["profile"] for e in find_pure_nash_equilibria(matrix))

    new_entries: List[PayoffEntry] = []
    for entry in matrix.entries:
        prof_key = "|".join(entry.strategy_profile)
        actor_deltas = intervention.payoff_deltas.get(prof_key, {})
        delta = actor_deltas.get(entry.actor_id, 0.0)
        if delta != 0.0:
            if entry.value is not None:
                new_entries.append(entry.model_copy(update={"value": entry.value + delta}))
            else:
                assert entry.ordinal_rank is not None
                new_entries.append(entry.model_copy(update={"ordinal_rank": max(1, int(round(entry.ordinal_rank + delta)))}))
        else:
            new_entries.append(entry)

    modified = matrix.model_copy(update={"entries": new_entries})
    eq_after = sorted(e["profile"] for e in find_pure_nash_equilibria(modified))
    changed = eq_before != eq_after
    summary = (
        f"Intervention '{intervention.name}' shifted equilibrium from {eq_before} to {eq_after}."
        if changed
        else f"Intervention '{intervention.name}' did not change the pure Nash equilibrium set ({eq_before})."
    )
    return InterventionEffect(
        intervention_id=intervention.id,
        intervention_name=intervention.name,
        mechanism=intervention.mechanism,
        equilibria_before=eq_before,
        equilibria_after=eq_after,
        equilibrium_changed=changed,
        incentive_shift_summary=summary,
        epistemic_label=EpistemicLabel.COMPUTED,
    )


def analyze_game(
    model: GameModel,
    interventions: Optional[Sequence[Intervention]] = None,
    sensitivity_delta: float = 1.0,
) -> GameAnalysis:
    """
    Full deterministic M08 analysis of a single GameModel.
    Separates mathematical correctness (COMPUTED) from payoff/model assumptions (ASSUMED/ILLUSTRATIVE).
    """
    _, warnings = validate_payoff_matrix(model.payoff_matrix)
    detected_type, rationale = classify_2x2_game(model.payoff_matrix)
    final_type = detected_type
    if model.declared_game_type is not None and model.declared_game_type != detected_type:
        rationale += f" (Note: declared={model.declared_game_type.value}, mathematically classified={detected_type.value})"

    br = compute_best_responses(model.payoff_matrix)
    dom = detect_dominant_strategies(model.payoff_matrix)
    eq = find_pure_nash_equilibria(model.payoff_matrix)
    pareto = compare_pareto_efficiency(model.payoff_matrix)
    sens = run_sensitivity_analysis(model.payoff_matrix, delta=sensitivity_delta)
    int_effects = [evaluate_intervention(model.payoff_matrix, iv) for iv in (interventions or [])]

    limitations = list(model.limitations) + warnings
    limitations.append(
        "EPISTEMIC_BOUNDARY: Mathematical equilibrium reflects modeled payoffs only; "
        "it does not establish actors' private motives or guarantee real-world outcomes."
    )

    return GameAnalysis(
        game_id=model.game_id,
        title=model.title,
        level=model.level,
        actors=model.actors,
        strategies=model.strategies,
        game_type=final_type,
        game_type_rationale=rationale,
        payoff_model={
            "actor_ids": model.payoff_matrix.actor_ids,
            "strategies_by_actor": model.payoff_matrix.strategies_by_actor,
            "is_ordinal_only": model.payoff_matrix.is_ordinal_only,
            "provenance_counts": {
                prov.value: sum(1 for e in model.payoff_matrix.entries if e.provenance == prov)
                for prov in PayoffProvenance
                if any(e.provenance == prov for e in model.payoff_matrix.entries)
            },
        },
        assumptions=list(model.assumptions),
        best_responses=br,
        dominant_strategies=dom,
        equilibria=eq,
        pareto_comparison=pareto,
        sensitivity_results=sens,
        interventions=int_effects,
        limitations=limitations,
        epistemic_label=EpistemicLabel.COMPUTED,
        provenance={
            "solver": "backend.app.modules.game_theory.solver",
            "version": "1.0.0",
            **model.provenance,
        },
    )


def analyze_multi_level_game(
    levels: Sequence[Tuple[GameModel, Sequence[Intervention]]],
    cross_level_dependencies: Sequence[str],
) -> Dict[str, Any]:
    """
    Analyzes a nested multi-level strategic interaction (e.g., International + Corporate + Regulatory)
    and records explicit cross-level dependencies.
    """
    analyses: List[GameAnalysis] = []
    for model, ivs in levels:
        res = analyze_game(model, interventions=ivs)
        res.cross_level_dependencies = list(cross_level_dependencies)
        analyses.append(res)
    return {
        "game_type": GameType.MULTI_LEVEL_GAME.value,
        "level_count": len(analyses),
        "levels": analyses,
        "cross_level_dependencies": list(cross_level_dependencies),
        "epistemic_label": EpistemicLabel.COMPUTED.value,
        "disclaimer": (
            "Multi-level equilibria are conditional analytical models based on explicit assumptions; "
            "they do not prove private actor motives or deterministically predict geopolitical outcomes."
        ),
    }
