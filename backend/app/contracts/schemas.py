"""
M00 — Shared Contracts & Domain Model Foundation
================================================
Pydantic v2 contracts for the Purpose-Adaptive Strategic News Analysis Harness.
Enforces:
  - Strict immutability of original source content (Article is frozen)
  - Strict separation of observed facts, deterministic computations, model inferences, and assumptions
  - Explicit epistemic labels and payoff provenance on every derived artifact
  - Adapter compatibility with existing `runvil/src/collector.py` Article objects
"""
from __future__ import annotations

import datetime
import hashlib
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

SCHEMA_VERSION = "1.0.0"


def compute_content_hash(raw_content: str) -> str:
    return hashlib.sha256((raw_content or "").encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Controlled Enumerations
# ---------------------------------------------------------------------------
class EpistemicLabel(str, Enum):
    VERIFIED_BY_SOURCE = "VERIFIED_BY_SOURCE"
    COMPUTED = "COMPUTED"
    ESTIMATED = "ESTIMATED"
    INFERRED = "INFERRED"
    HYPOTHESIS = "HYPOTHESIS"
    ASSUMED = "ASSUMED"
    SPECULATIVE = "SPECULATIVE"
    UNRESOLVED = "UNRESOLVED"


class PurposeType(str, Enum):
    FACT_VERIFICATION = "FACT_VERIFICATION"
    TREND_ANALYSIS = "TREND_ANALYSIS"
    CAUSAL_ANALYSIS = "CAUSAL_ANALYSIS"
    IMPACT_ANALYSIS = "IMPACT_ANALYSIS"
    STRATEGIC_ANALYSIS = "STRATEGIC_ANALYSIS"
    INDUSTRY_ANALYSIS = "INDUSTRY_ANALYSIS"


class ClaimType(str, Enum):
    EVENT = "EVENT"
    QUANTITATIVE = "QUANTITATIVE"
    ACTOR_ACTION = "ACTOR_ACTION"
    TECHNOLOGY = "TECHNOLOGY"
    POLICY = "POLICY"
    CAUSAL = "CAUSAL"
    FORECAST = "FORECAST"
    OPINION = "OPINION"
    STRATEGIC_INTENTION = "STRATEGIC_INTENTION"


class ResolutionLevel(str, Enum):
    L1 = "L1"
    L2 = "L2"
    L3 = "L3"
    L4 = "L4"


class ImpactLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class EvidenceRelation(str, Enum):
    SUPPORTS = "SUPPORTS"
    CONTRADICTS = "CONTRADICTS"
    MIXED = "MIXED"
    IRRELEVANT = "IRRELEVANT"
    INSUFFICIENT = "INSUFFICIENT"
    UNASSESSED = "UNASSESSED"


class HypothesisStatus(str, Enum):
    SUPPORTED = "SUPPORTED"
    WEAKENED = "WEAKENED"
    REFUTED = "REFUTED"
    UNRESOLVED = "UNRESOLVED"
    OUT_OF_SCOPE = "OUT_OF_SCOPE"


class ExecutionState(str, Enum):
    CREATED = "CREATED"
    INGESTING = "INGESTING"
    FRAME_SELECTED = "FRAME_SELECTED"
    EXTRACTING = "EXTRACTING"
    ANALYZING = "ANALYZING"
    VERIFYING = "VERIFYING"
    SYNTHESIZING = "SYNTHESIZING"
    COMPLETED = "COMPLETED"
    PARTIAL = "PARTIAL"
    RETRYABLE = "RETRYABLE"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ActorType(str, Enum):
    GOVERNMENT = "GOVERNMENT"
    REGULATOR = "REGULATOR"
    COMPANY = "COMPANY"
    INDUSTRY_COALITION = "INDUSTRY_COALITION"
    INTERNATIONAL_ORG = "INTERNATIONAL_ORG"
    POLITICAL_ORG = "POLITICAL_ORG"
    CONSUMER_GROUP = "CONSUMER_GROUP"
    OTHER = "OTHER"


class GameType(str, Enum):
    PRISONERS_DILEMMA = "PRISONERS_DILEMMA"
    COORDINATION_GAME = "COORDINATION_GAME"
    CHICKEN_GAME = "CHICKEN_GAME"
    STAG_HUNT = "STAG_HUNT"
    PUBLIC_GOODS_GAME = "PUBLIC_GOODS_GAME"
    PRINCIPAL_AGENT = "PRINCIPAL_AGENT"
    SIGNALING_GAME = "SIGNALING_GAME"
    BARGAINING_GAME = "BARGAINING_GAME"
    REPEATED_GAME = "REPEATED_GAME"
    SEQUENTIAL_GAME = "SEQUENTIAL_GAME"
    MULTI_LEVEL_GAME = "MULTI_LEVEL_GAME"
    CUSTOM_GAME = "CUSTOM_GAME"


class PayoffDimension(str, Enum):
    TECHNOLOGICAL_ADVANTAGE = "TECHNOLOGICAL_ADVANTAGE"
    ECONOMIC_RETURN = "ECONOMIC_RETURN"
    NATIONAL_SECURITY = "NATIONAL_SECURITY"
    POLITICAL_CONTROL = "POLITICAL_CONTROL"
    SAFETY = "SAFETY"
    MARKET_POSITION = "MARKET_POSITION"
    REGULATORY_EXPOSURE = "REGULATORY_EXPOSURE"
    REPUTATION = "REPUTATION"
    STRATEGIC_FLEXIBILITY = "STRATEGIC_FLEXIBILITY"


class PayoffProvenance(str, Enum):
    OBSERVED_OR_ESTIMATED = "OBSERVED_OR_ESTIMATED"
    DATA_DERIVED = "DATA_DERIVED"
    ANALYST_ASSIGNED = "ANALYST_ASSIGNED"
    MODEL_ASSUMED = "MODEL_ASSUMED"
    ILLUSTRATIVE = "ILLUSTRATIVE"


class ScenarioType(str, Enum):
    BASELINE = "BASELINE"
    UPSIDE = "UPSIDE"
    DOWNSIDE = "DOWNSIDE"
    ALTERNATIVE = "ALTERNATIVE"
    TAIL_RISK = "TAIL_RISK"


# ---------------------------------------------------------------------------
# Core Domain Entities (M00)
# ---------------------------------------------------------------------------
class Article(BaseModel):
    """Immutable original article contract. Downstream modules must never mutate raw_content."""

    model_config = ConfigDict(frozen=True)

    id: str = Field(..., min_length=1)
    requested_url: Optional[str] = None
    final_url: Optional[str] = None
    title: Optional[str] = None
    raw_content: str = Field(..., min_length=1)
    normalized_content: Optional[str] = None
    published_at: Optional[datetime.datetime] = None
    collected_at: datetime.datetime = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    content_hash: str = ""
    source_metadata: Dict[str, Any] = Field(default_factory=dict)
    provenance: Dict[str, Any] = Field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION

    @model_validator(mode="after")
    def _ensure_content_hash(self) -> "Article":
        expected = compute_content_hash(self.raw_content)
        if not self.content_hash:
            object.__setattr__(self, "content_hash", expected)
        elif self.content_hash != expected:
            raise ValueError(
                f"Article content_hash mismatch: provided={self.content_hash}, expected={expected}"
            )
        return self


class PurposeFrame(BaseModel):
    purpose: PurposeType
    primary_objective: str = Field(..., min_length=1)
    priorities: Dict[str, Any] = Field(default_factory=dict)
    required_evidence_routes: List[str] = Field(default_factory=list)
    ambiguity_tolerance: str = "MEDIUM"
    consequence_sensitivity: str = "MEDIUM"
    output_requirements: List[str] = Field(default_factory=list)
    version: str = SCHEMA_VERSION


class Claim(BaseModel):
    id: str = Field(..., min_length=1)
    article_id: str = Field(..., min_length=1)
    raw_claim: str = Field(..., min_length=1)
    normalized_claim: Optional[str] = None
    claim_type: ClaimType
    source_spans: List[Dict[str, Any]] = Field(default_factory=list)
    entities: List[str] = Field(default_factory=list)
    temporal_context: Optional[Dict[str, Any]] = None
    evidence_ids: List[str] = Field(default_factory=list)
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    uncertainty: Dict[str, Any] = Field(default_factory=dict)
    usable_for_analysis: bool = True
    epistemic_label: EpistemicLabel = EpistemicLabel.VERIFIED_BY_SOURCE
    provenance: Dict[str, Any] = Field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION


class Interpretation(BaseModel):
    original_text: str = Field(..., min_length=1)
    normalized_text: Optional[str] = None
    inferred_meaning: Optional[str] = None
    alternative_interpretations: List[str] = Field(default_factory=list)
    resolution_level: ResolutionLevel
    semantic_distance: str = "LOW"
    consequence_risk: ImpactLevel = ImpactLevel.LOW
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    usable_for_analysis: bool = True
    explanation: str = ""
    epistemic_label: EpistemicLabel = EpistemicLabel.INFERRED
    schema_version: str = SCHEMA_VERSION


class Evidence(BaseModel):
    id: str = Field(..., min_length=1)
    claim_id: str = Field(..., min_length=1)
    source_url: Optional[str] = None
    source_domain: Optional[str] = None
    excerpt: str = Field(..., min_length=1)
    relation: EvidenceRelation = EvidenceRelation.UNASSESSED
    is_independent: bool = True
    epistemic_label: EpistemicLabel = EpistemicLabel.VERIFIED_BY_SOURCE
    provenance: Dict[str, Any] = Field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION


class Hypothesis(BaseModel):
    id: str = Field(..., min_length=1)
    statement: str = Field(..., min_length=1)
    mechanism: str = ""
    supporting_evidence_ids: List[str] = Field(default_factory=list)
    contradictory_evidence_ids: List[str] = Field(default_factory=list)
    assumptions: List[str] = Field(default_factory=list)
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    discriminating_observations: List[str] = Field(default_factory=list)
    remaining_uncertainty: str = ""
    status: HypothesisStatus = HypothesisStatus.UNRESOLVED
    epistemic_label: EpistemicLabel = EpistemicLabel.HYPOTHESIS
    schema_version: str = SCHEMA_VERSION


# ---------------------------------------------------------------------------
# Game-Theoretic Contracts (M00 + M08)
# ---------------------------------------------------------------------------
class Actor(BaseModel):
    """Separates publicly observable objectives/actions from inferred private preferences."""

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    actor_type: ActorType = ActorType.OTHER
    publicly_observable_objectives: List[str] = Field(default_factory=list)
    observed_behavior: List[str] = Field(default_factory=list)
    inferred_objectives: List[str] = Field(default_factory=list)
    available_actions: List[str] = Field(default_factory=list)
    constraints: List[str] = Field(default_factory=list)
    information_available: List[str] = Field(default_factory=list)
    dependencies: List[str] = Field(default_factory=list)
    resources: List[str] = Field(default_factory=list)
    evidence_ids: List[str] = Field(default_factory=list)
    uncertainties: List[str] = Field(default_factory=list)
    schema_version: str = SCHEMA_VERSION


class Strategy(BaseModel):
    id: str = Field(..., min_length=1)
    actor_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    description: str = ""
    evidence_ids: List[str] = Field(default_factory=list)
    epistemic_label: EpistemicLabel = EpistemicLabel.ASSUMED


class PayoffEntry(BaseModel):
    """Single actor payoff under a strategy profile. Supports scalar value or ordinal rank."""

    actor_id: str = Field(..., min_length=1)
    strategy_profile: Tuple[str, ...] = Field(..., min_length=2)
    value: Optional[float] = None
    ordinal_rank: Optional[int] = Field(default=None, ge=1)
    dimension_scores: Dict[PayoffDimension, float] = Field(default_factory=dict)
    provenance: PayoffProvenance
    confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    explanation: str = ""
    epistemic_label: EpistemicLabel = EpistemicLabel.ASSUMED

    @model_validator(mode="after")
    def _require_value_or_ordinal(self) -> "PayoffEntry":
        if self.value is None and self.ordinal_rank is None:
            raise ValueError(
                f"PayoffEntry for actor={self.actor_id} profile={self.strategy_profile} "
                "must specify either numeric `value` or `ordinal_rank`."
            )
        return self

    def effective_score(self) -> float:
        """Numeric score used by deterministic best-response/Nash comparisons."""
        if self.value is not None:
            return float(self.value)
        assert self.ordinal_rank is not None
        return float(self.ordinal_rank)


class PayoffMatrix(BaseModel):
    """Normal-form payoff matrix for finite N-player games (2-player primary in MVP)."""

    actor_ids: List[str] = Field(..., min_length=2)
    strategies_by_actor: Dict[str, List[str]] = Field(..., min_length=2)
    entries: List[PayoffEntry] = Field(default_factory=list)
    is_ordinal_only: bool = False
    schema_version: str = SCHEMA_VERSION

    @field_validator("actor_ids")
    @classmethod
    def _unique_actors(cls, v: List[str]) -> List[str]:
        if len(set(v)) != len(v):
            raise ValueError("actor_ids must be unique")
        return v

    @model_validator(mode="after")
    def _validate_structure(self) -> "PayoffMatrix":
        for aid in self.actor_ids:
            if aid not in self.strategies_by_actor or len(self.strategies_by_actor[aid]) < 1:
                raise ValueError(f"Actor '{aid}' must have at least 1 strategy in strategies_by_actor")
        return self


class Intervention(BaseModel):
    """Strategic intervention (verification, penalty, commitment, export control, etc.)."""

    id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    mechanism: str = Field(..., min_length=1)
    payoff_deltas: Dict[str, Dict[str, float]] = Field(
        default_factory=dict,
        description="Mapping of 's1|s2' profile key -> {actor_id: delta}",
    )
    affected_dimensions: List[PayoffDimension] = Field(default_factory=list)
    information_change: str = ""
    credibility_note: str = ""


class InterventionEffect(BaseModel):
    intervention_id: str
    intervention_name: str
    mechanism: str
    equilibria_before: List[Tuple[str, ...]]
    equilibria_after: List[Tuple[str, ...]]
    equilibrium_changed: bool
    incentive_shift_summary: str
    epistemic_label: EpistemicLabel = EpistemicLabel.COMPUTED


class GameModel(BaseModel):
    game_id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    level: str = "SINGLE"
    actors: List[Actor] = Field(..., min_length=2)
    strategies: List[Strategy] = Field(default_factory=list)
    declared_game_type: Optional[GameType] = None
    payoff_matrix: PayoffMatrix
    assumptions: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    provenance: Dict[str, Any] = Field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION


class GameAnalysis(BaseModel):
    """M08 Game Engine Output Contract (Section 10.8)."""

    game_id: str
    title: str = ""
    level: str = "SINGLE"
    actors: List[Actor]
    strategies: List[Strategy]
    game_type: GameType
    game_type_rationale: str = ""
    payoff_model: Dict[str, Any]
    assumptions: List[str] = Field(default_factory=list)
    best_responses: List[Dict[str, Any]] = Field(default_factory=list)
    dominant_strategies: Dict[str, Dict[str, List[str]]] = Field(default_factory=dict)
    equilibria: List[Dict[str, Any]] = Field(default_factory=list)
    pareto_comparison: List[Dict[str, Any]] = Field(default_factory=list)
    sensitivity_results: List[Dict[str, Any]] = Field(default_factory=list)
    interventions: List[InterventionEffect] = Field(default_factory=list)
    cross_level_dependencies: List[str] = Field(default_factory=list)
    limitations: List[str] = Field(default_factory=list)
    epistemic_label: EpistemicLabel = EpistemicLabel.COMPUTED
    provenance: Dict[str, Any] = Field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION


class Scenario(BaseModel):
    id: str = Field(..., min_length=1)
    title: str = Field(..., min_length=1)
    initial_conditions: List[str] = Field(default_factory=list)
    actor_assumptions: List[str] = Field(default_factory=list)
    strategy_profile: Dict[str, str] = Field(default_factory=dict)
    trigger_events: List[str] = Field(default_factory=list)
    expected_responses: List[str] = Field(default_factory=list)
    possible_outcomes: List[str] = Field(default_factory=list)
    supporting_evidence: List[str] = Field(default_factory=list)
    unresolved_assumptions: List[str] = Field(default_factory=list)
    indicators: List[str] = Field(default_factory=list)
    confidence: str = "LOW"
    scenario_type: ScenarioType = ScenarioType.BASELINE
    epistemic_label: EpistemicLabel = EpistemicLabel.SPECULATIVE
    schema_version: str = SCHEMA_VERSION


class Analysis(BaseModel):
    id: str = Field(..., min_length=1)
    article_id: str = Field(..., min_length=1)
    purpose_frame: PurposeFrame
    state: ExecutionState = ExecutionState.CREATED
    created_at: datetime.datetime = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    schema_version: str = SCHEMA_VERSION


class AnalysisRun(BaseModel):
    run_id: str = Field(..., min_length=1)
    analysis_id: str = Field(..., min_length=1)
    state: ExecutionState = ExecutionState.CREATED
    started_at: datetime.datetime = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    completed_at: Optional[datetime.datetime] = None
    module_statuses: Dict[str, str] = Field(default_factory=dict)
    schema_version: str = SCHEMA_VERSION


class ProcessingEvent(BaseModel):
    event_id: str = Field(..., min_length=1)
    run_id: str = Field(..., min_length=1)
    module: str = Field(..., min_length=1)
    state: ExecutionState
    message: str = ""
    timestamp: datetime.datetime = Field(
        default_factory=lambda: datetime.datetime.now(datetime.timezone.utc)
    )
    schema_version: str = SCHEMA_VERSION


# ---------------------------------------------------------------------------
# Bridge Adapter: Existing `runvil/src/collector.py` Article -> M00 Article
# ---------------------------------------------------------------------------
def from_collector_article(
    collector_art: Any,
    article_id: Optional[str] = None,
    acquisition_mode: str = "LIVE_COLLECTOR",
) -> Article:
    """Preserves existing `collector.Article` contract while adapting into M00 `Article`."""
    raw = getattr(collector_art, "text", "") or ""
    url = getattr(collector_art, "url", None)
    aid = article_id or f"ART-{compute_content_hash(raw)[:12]}"
    return Article(
        id=aid,
        requested_url=url,
        final_url=url,
        title=getattr(collector_art, "title", None),
        raw_content=raw,
        source_metadata={
            "domain": getattr(collector_art, "domain", ""),
            "cosine_similarity": getattr(collector_art, "cosine_similarity", None),
            "matched_query": getattr(collector_art, "matched_query", ""),
            "route_channel": getattr(collector_art, "route_channel", ""),
        },
        provenance={
            "adapter": "from_collector_article",
            "acquisition_mode": acquisition_mode,
        },
    )
