export type PurposeType =
  | "FACT_VERIFICATION"
  | "TREND_ANALYSIS"
  | "CAUSAL_ANALYSIS"
  | "IMPACT_ANALYSIS"
  | "STRATEGIC_ANALYSIS"
  | "INDUSTRY_ANALYSIS";

export type EpistemicLabel =
  | "VERIFIED_BY_SOURCE"
  | "COMPUTED"
  | "ESTIMATED"
  | "INFERRED"
  | "HYPOTHESIS"
  | "ASSUMED"
  | "SPECULATIVE"
  | "UNRESOLVED";

export interface Article {
  id: string;
  requested_url?: string | null;
  final_url?: string | null;
  title?: string | null;
  raw_content: string;
  content_hash: string;
  provenance: Record<string, unknown>;
}

export interface Claim {
  id: string;
  article_id: string;
  raw_claim: string;
  normalized_claim?: string | null;
  claim_type: string;
  source_spans: Array<{ start: number; end: number }>;
  entities: string[];
  confidence?: number | null;
  usable_for_analysis: boolean;
  epistemic_label: EpistemicLabel;
}

export interface Interpretation {
  original_text: string;
  normalized_text?: string | null;
  inferred_meaning?: string | null;
  alternative_interpretations: string[];
  resolution_level: "L1" | "L2" | "L3" | "L4";
  consequence_risk: string;
  usable_for_analysis: boolean;
  explanation: string;
}

export interface Hypothesis {
  id: string;
  statement: string;
  mechanism: string;
  assumptions: string[];
  discriminating_observations: string[];
  remaining_uncertainty: string;
  status: string;
  epistemic_label: EpistemicLabel;
}

export interface Actor {
  id: string;
  name: string;
  actor_type: string;
  publicly_observable_objectives: string[];
  observed_behavior: string[];
  inferred_objectives: string[];
  constraints: string[];
}

export interface InterventionEffect {
  intervention_id: string;
  intervention_name: string;
  mechanism: string;
  equilibria_before: string[][];
  equilibria_after: string[][];
  equilibrium_changed: boolean;
  incentive_shift_summary: string;
}

export interface GameAnalysis {
  game_id: string;
  title: string;
  level: string;
  actors: Actor[];
  game_type: string;
  game_type_rationale: string;
  payoff_model: {
    actor_ids: string[];
    strategies_by_actor: Record<string, string[]>;
    is_ordinal_only: boolean;
    provenance_counts: Record<string, number>;
  };
  assumptions: string[];
  equilibria: Array<{ profile: string[]; profile_by_actor: Record<string, string>; payoffs: Record<string, number> }>;
  pareto_comparison: Array<{
    profile: string[];
    payoffs: Record<string, number>;
    is_pareto_optimal: boolean;
    is_nash_equilibrium: boolean;
  }>;
  interventions: InterventionEffect[];
  limitations: string[];
  epistemic_label: EpistemicLabel;
}

export interface Scenario {
  id: string;
  title: string;
  initial_conditions: string[];
  trigger_events: string[];
  possible_outcomes: string[];
  unresolved_assumptions: string[];
  indicators: string[];
  confidence: string;
  scenario_type: string;
  epistemic_label: EpistemicLabel;
}

export interface AnalysisRecord {
  id: string;
  article_id: string;
  state: string;
  purpose_frame: {
    purpose: PurposeType;
    primary_objective: string;
    required_evidence_routes: string[];
  };
}
