"""M08 — Game-Theoretic Analysis Engine package."""
from .benchmarks import (
    chicken_game_model,
    coordination_game_model,
    global_ai_restraint_multilevel_benchmark,
    prisoners_dilemma_model,
    stag_hunt_model,
)
from .solver import (
    analyze_game,
    analyze_multi_level_game,
    classify_2x2_game,
    compare_pareto_efficiency,
    compute_best_responses,
    detect_dominant_strategies,
    evaluate_intervention,
    find_pure_nash_equilibria,
    run_sensitivity_analysis,
    validate_payoff_matrix,
)

__all__ = [
    "analyze_game",
    "analyze_multi_level_game",
    "chicken_game_model",
    "classify_2x2_game",
    "compare_pareto_efficiency",
    "compute_best_responses",
    "coordination_game_model",
    "detect_dominant_strategies",
    "evaluate_intervention",
    "find_pure_nash_equilibria",
    "global_ai_restraint_multilevel_benchmark",
    "prisoners_dilemma_model",
    "run_sensitivity_analysis",
    "stag_hunt_model",
    "validate_payoff_matrix",
]
