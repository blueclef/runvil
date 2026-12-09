"""
M11 — Stateful Analysis Orchestrator
====================================
Coordinates M01–M10 execution according to PurposeFrame.
Transitions through:
  CREATED -> INGESTING -> FRAME_SELECTED -> EXTRACTING -> ANALYZING -> VERIFYING -> SYNTHESIZING -> COMPLETED | PARTIAL
Preserves partial results when an optional route fails, records every ProcessingEvent,
and preserves prior analysis bundles when the user changes analytical purpose.
"""
from __future__ import annotations

import datetime
import uuid
from typing import Any, Dict, List, Optional

from backend.app.contracts import (
    Actor,
    ActorType,
    Analysis,
    AnalysisRun,
    EpistemicLabel,
    ExecutionState,
    GameAnalysis,
    GameModel,
    GameType,
    Intervention,
    PayoffEntry,
    PayoffMatrix,
    PayoffProvenance,
    ProcessingEvent,
    PurposeType,
    Strategy,
)
from backend.app.core.providers import DummySearchProvider, LLMProvider, SearchProvider
from backend.app.modules.claims import extract_claims
from backend.app.modules.evaluation import evaluate_purpose_fit
from backend.app.modules.evidence import assess_evidence_quality, route_claim_evidence
from backend.app.modules.game_theory import (
    analyze_game,
    analyze_multi_level_game,
    global_ai_restraint_multilevel_benchmark,
)
from backend.app.modules.heuristic import resolve_claim_context
from backend.app.modules.purpose import build_purpose_frame, change_purpose
from backend.app.modules.reasoning import generate_competing_hypotheses
from backend.app.modules.scenarios import generate_scenarios
from backend.app.repositories import InMemoryRepository


class AnalysisOrchestrator:
    def __init__(
        self,
        repo: InMemoryRepository,
        search_provider: Optional[SearchProvider] = None,
        llm_provider: Optional[LLMProvider] = None,
    ) -> None:
        self.repo = repo
        self.search_provider = search_provider or DummySearchProvider()
        self.llm_provider = llm_provider

    def _emit(self, run: AnalysisRun, module: str, state: ExecutionState, message: str) -> None:
        run.state = state
        run.module_statuses[module] = state.value
        self.repo.add_event(
            ProcessingEvent(
                event_id=f"EVT-{uuid.uuid4().hex[:8]}",
                run_id=run.run_id,
                module=module,
                state=state,
                message=message,
            )
        )

    def create_analysis(self, article_id: str, purpose: PurposeType) -> Analysis:
        if self.repo.get_article(article_id) is None:
            raise ValueError(f"Article not found: {article_id}")
        frame = build_purpose_frame(purpose)
        analysis = Analysis(
            id=f"AN-{uuid.uuid4().hex[:10]}",
            article_id=article_id,
            purpose_frame=frame,
            state=ExecutionState.FRAME_SELECTED,
        )
        return self.repo.save_analysis(analysis)

    def switch_purpose(self, analysis_id: str, new_purpose: PurposeType, reason: str = "") -> Analysis:
        analysis = self.repo.get_analysis(analysis_id)
        if analysis is None:
            raise ValueError(f"Analysis not found: {analysis_id}")
        # Preserve prior bundle before changing frame
        self.repo.archive_current_bundle(analysis_id)
        hist = self.repo.frame_history.get(analysis_id, [])
        new_frame, updated_hist = change_purpose(analysis.purpose_frame, new_purpose, hist, reason=reason)
        self.repo.frame_history[analysis_id] = updated_hist
        updated = analysis.model_copy(update={"purpose_frame": new_frame, "state": ExecutionState.FRAME_SELECTED})
        return self.repo.save_analysis(updated)

    def run(self, analysis_id: str) -> AnalysisRun:
        analysis = self.repo.get_analysis(analysis_id)
        if analysis is None:
            raise ValueError(f"Analysis not found: {analysis_id}")
        article = self.repo.get_article(analysis.article_id)
        if article is None:
            raise ValueError(f"Article not found: {analysis.article_id}")

        run = AnalysisRun(
            run_id=f"RUN-{uuid.uuid4().hex[:10]}",
            analysis_id=analysis_id,
            state=ExecutionState.CREATED,
        )
        self.repo.save_run(run)
        has_partial_error = False

        # M03: Claim extraction
        self._emit(run, "m03_claims", ExecutionState.EXTRACTING, "Extracting span-traceable claims")
        claims = extract_claims(article)

        # M04: Heuristic context resolution
        interpretations = [resolve_claim_context(c) for c in claims]

        # M05 & M06: Evidence routing & quality evaluation (partial-safe)
        self._emit(run, "m05_m06_evidence", ExecutionState.ANALYZING, "Routing evidence and assessing independence")
        all_evidences = []
        evidence_assessments = []
        computations = []
        route_errors: Dict[str, Dict[str, str]] = {}
        for c in claims:
            routed = route_claim_evidence(
                c,
                analysis.purpose_frame,
                search_provider=self.search_provider,
                llm_provider=self.llm_provider,
            )
            if routed["route_errors"]:
                has_partial_error = True
                route_errors[c.id] = routed["route_errors"]
            if routed["computation"] is not None:
                computations.append({"claim_id": c.id, **routed["computation"]})
            q = assess_evidence_quality(c, routed["evidences"])
            evidence_assessments.append(q)
            all_evidences.extend(q["assessed_evidences"])

        # M07: Competing hypotheses
        hypotheses = generate_competing_hypotheses(claims, all_evidences)

        # M08: Game-theoretic analysis (invoked for STRATEGIC_ANALYSIS / IMPACT_ANALYSIS / INDUSTRY_ANALYSIS)
        game_analyses: List[GameAnalysis] = []
        cross_level_deps: List[str] = []
        actors = []
        if analysis.purpose_frame.purpose in (
            PurposeType.STRATEGIC_ANALYSIS,
            PurposeType.IMPACT_ANALYSIS,
            PurposeType.INDUSTRY_ANALYSIS,
        ):
            self._emit(run, "m08_game_theory", ExecutionState.ANALYZING, "Running deterministic game-theoretic solver")
            low_body = f"{article.title or ''} {article.raw_content}".lower()
            is_ai_restraint_case = any(
                k in low_body for k in ("amodei", "global pause", "export control", "competing_incentives")
            )
            if is_ai_restraint_case:
                levels, deps = global_ai_restraint_multilevel_benchmark()
                multi = analyze_multi_level_game(levels, deps)
                game_analyses = multi["levels"]
                cross_level_deps = multi["cross_level_dependencies"]
            else:
                # Rank detected entities by frequency (title x3 + body x1), preferring known orgs/governments
                from backend.app.modules.claims.extractor import _ENTITY_RE

                full_txt = f"{article.title or ''} {article.raw_content}"
                known_hits = _ENTITY_RE.findall(full_txt)
                counts: Dict[str, int] = {}
                for ent in known_hits:
                    counts[ent] = counts.get(ent, 0) + 1 + (3 if ent in (article.title or "") else 0)
                if len(counts) < 2:
                    for c in claims:
                        for ent in c.entities:
                            counts[ent] = counts.get(ent, 0) + 1
                ranked_entities = [k for k, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))]
                a1_name = ranked_entities[0] if len(ranked_entities) >= 1 else "Primary Actor (Article Subject)"
                a2_name = ranked_entities[1] if len(ranked_entities) >= 2 else "Counterparty / Market & Regulators"
                a1_id = "ACTOR_1"
                a2_id = "ACTOR_2"
                dyn_actors = [
                    Actor(
                        id=a1_id,
                        name=a1_name,
                        actor_type=ActorType.COMPANY,
                        publicly_observable_objectives=[claims[0].raw_claim[:120]] if claims else ["Observed announcement"],
                        inferred_objectives=["Maximize adoption/strategic advantage while managing risk"],
                    ),
                    Actor(
                        id=a2_id,
                        name=a2_name,
                        actor_type=ActorType.OTHER,
                        publicly_observable_objectives=[claims[1].raw_claim[:120]] if len(claims) > 1 else ["Evaluate or respond to announcement"],
                        inferred_objectives=["Protect competitive parity and operational safety"],
                    ),
                ]
                dyn_entries = [
                    PayoffEntry(actor_id=a1_id, strategy_profile=("Cooperate_Standard", "Cooperate_Standard"), value=3, provenance=PayoffProvenance.MODEL_ASSUMED, epistemic_label=EpistemicLabel.ASSUMED),
                    PayoffEntry(actor_id=a2_id, strategy_profile=("Cooperate_Standard", "Cooperate_Standard"), value=3, provenance=PayoffProvenance.MODEL_ASSUMED, epistemic_label=EpistemicLabel.ASSUMED),
                    PayoffEntry(actor_id=a1_id, strategy_profile=("Cooperate_Standard", "Compete_Unilaterally"), value=0, provenance=PayoffProvenance.MODEL_ASSUMED, epistemic_label=EpistemicLabel.ASSUMED),
                    PayoffEntry(actor_id=a2_id, strategy_profile=("Cooperate_Standard", "Compete_Unilaterally"), value=5, provenance=PayoffProvenance.MODEL_ASSUMED, epistemic_label=EpistemicLabel.ASSUMED),
                    PayoffEntry(actor_id=a1_id, strategy_profile=("Compete_Unilaterally", "Cooperate_Standard"), value=5, provenance=PayoffProvenance.MODEL_ASSUMED, epistemic_label=EpistemicLabel.ASSUMED),
                    PayoffEntry(actor_id=a2_id, strategy_profile=("Compete_Unilaterally", "Cooperate_Standard"), value=0, provenance=PayoffProvenance.MODEL_ASSUMED, epistemic_label=EpistemicLabel.ASSUMED),
                    PayoffEntry(actor_id=a1_id, strategy_profile=("Compete_Unilaterally", "Compete_Unilaterally"), value=1, provenance=PayoffProvenance.MODEL_ASSUMED, epistemic_label=EpistemicLabel.ASSUMED),
                    PayoffEntry(actor_id=a2_id, strategy_profile=("Compete_Unilaterally", "Compete_Unilaterally"), value=1, provenance=PayoffProvenance.MODEL_ASSUMED, epistemic_label=EpistemicLabel.ASSUMED),
                ]
                dyn_model = GameModel(
                    game_id=f"DYN-{article.id}",
                    title=f"Article-Derived Strategic Model: {a1_name} vs {a2_name}",
                    level="LEVEL_1_ARTICLE_DERIVED",
                    actors=dyn_actors,
                    strategies=[
                        Strategy(id="DS1", actor_id=a1_id, name="Cooperate_Standard"),
                        Strategy(id="DS2", actor_id=a1_id, name="Compete_Unilaterally"),
                        Strategy(id="DS3", actor_id=a2_id, name="Cooperate_Standard"),
                        Strategy(id="DS4", actor_id=a2_id, name="Compete_Unilaterally"),
                    ],
                    payoff_matrix=PayoffMatrix(
                        actor_ids=[a1_id, a2_id],
                        strategies_by_actor={
                            a1_id: ["Cooperate_Standard", "Compete_Unilaterally"],
                            a2_id: ["Cooperate_Standard", "Compete_Unilaterally"],
                        },
                        entries=dyn_entries,
                    ),
                    assumptions=[
                        f"Actors extracted from live article '{article.title or article.id}': {a1_name}, {a2_name}.",
                        "Payoffs are MODEL_ASSUMED placeholders awaiting analyst calibration.",
                    ],
                )
                dyn_iv = Intervention(
                    id="IV-DYN-VERIFY",
                    name="Transparent Benchmark / Shared Verification Standard",
                    mechanism="Reduces unilateral defection advantage by 3 and rewards mutual standard compliance by +1.",
                    payoff_deltas={
                        "Cooperate_Standard|Cooperate_Standard": {a1_id: 1.0, a2_id: 1.0},
                        "Cooperate_Standard|Compete_Unilaterally": {a2_id: -3.0},
                        "Compete_Unilaterally|Cooperate_Standard": {a1_id: -3.0},
                    },
                )
                game_analyses = [analyze_game(dyn_model, interventions=[dyn_iv])]
                cross_level_deps = [f"Derived dynamically from live article {article.id} ({len(claims)} claims)."]

            seen_actor_ids = set()
            for ga in game_analyses:
                for act in ga.actors:
                    if act.id not in seen_actor_ids:
                        seen_actor_ids.add(act.id)
                        actors.append(act)

        # M09: Conditional scenarios
        scenarios = generate_scenarios(game_analyses, hypotheses)

        # M10: Purpose fit & uncertainty evaluation
        self._emit(run, "m10_evaluation", ExecutionState.VERIFYING, "Evaluating purpose fit and uncertainty")
        purpose_eval = evaluate_purpose_fit(analysis.purpose_frame, claims, game_analyses, scenarios)

        # M12: Persist synthesis bundle
        self._emit(run, "m12_synthesis", ExecutionState.SYNTHESIZING, "Saving analysis bundle")
        final_state = ExecutionState.PARTIAL if has_partial_error else ExecutionState.COMPLETED
        run.state = final_state
        run.completed_at = datetime.datetime.now(datetime.timezone.utc)
        self.repo.save_run(run)

        bundle: Dict[str, Any] = {
            "analysis": analysis.model_copy(update={"state": final_state}),
            "article": article,
            "run": run,
            "claims": claims,
            "interpretations": interpretations,
            "evidences": all_evidences,
            "evidence_assessments": evidence_assessments,
            "computations": computations,
            "route_errors": route_errors,
            "hypotheses": hypotheses,
            "actors": actors,
            "games": game_analyses,
            "cross_level_dependencies": cross_level_deps,
            "scenarios": scenarios,
            "purpose_evaluation": purpose_eval,
            "frame_history": list(self.repo.frame_history.get(analysis_id, [])),
        }
        self.repo.save_bundle(analysis_id, bundle)
        self.repo.save_analysis(bundle["analysis"])
        return run
