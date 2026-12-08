# Purpose-Adaptive Strategic News Analysis Harness (M01–M14) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` (recommended) or `superpowers:executing-plans` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the remaining modular monolith components (**M01–M07, M09–M14**) on top of the completed & tested **M00 (Shared Contracts)** and **M08 (Game-Theoretic Engine)** so a researcher can submit an article (URL, pasted text, or fixture), choose an analytical purpose, run evidence/heuristic/hypothesis/game-theory/scenario workflows, and inspect/export traceable reports via FastAPI (`/api/v1/*`) and Next.js.

**Architecture:** Modular monolith inside `C:\Users\Kim Youngjune\runvil\backend\app\` (Python 3.14 + FastAPI + Pydantic v2 + `unittest`) and `frontend/` (Next.js + TypeScript + Tailwind + React Flow), preserving 100% of existing `runvil/src/*.py` modules untouched. Every analytical module communicates strictly through M00 Pydantic contracts, runs independently with dummy fixtures when external providers are unconfigured, and persists partial results through a repository adapter (in-memory/JSON initially, PostgreSQL/SQLAlchemy drop-in ready).

**Tech Stack:** Python 3.14 (`C:\Python314\python.exe`), FastAPI, Pydantic v2, NumPy, `unittest` (built-in), Next.js + TypeScript + Tailwind CSS + React Flow, Docker Compose.

**Spec:** User-provided PRD v1.0 & Modular Implementation Work Instructions v1.0 (completed baseline: `backend/app/contracts/schemas.py`, `backend/app/modules/game_theory/solver.py`, `backend/app/modules/game_theory/benchmarks.py`, verified by 16/16 passing tests in `backend/app/tests/test_m00_m08.py`).

## Global Constraints

- Preserve all existing `runvil/src/*.py` modules and contracts without modification; bridge via adapters (`from_collector_article`).
- Never mutate `Article.raw_content` (`Article` is `frozen=True`); maintain strict separation across original text, claims, interpretations, evidence, computations, inferences, and assumptions.
- Every derived statement/payoff/scenario MUST carry an explicit `EpistemicLabel` and `provenance` dict; never present an equilibrium or conditional scenario as an observed fact.
- Keep `Claim.confidence` and `Claim.usable_for_analysis` strictly separate; low confidence must not reject an entire article.
- Treat all user URLs and external content as untrusted data: enforce SSRF protection (block loopback, link-local, RFC1918 private IPs, non-http(s) schemes) and content size/timeout limits.
- Never commit `data/`, `runs/`, `__pycache__/`, `*.pyc`, or `.env`.
- Run all Python tests with `C:\Python314\python.exe -m unittest discover -s backend/app/tests -v` (since `pytest` and `sqlalchemy` are not installed in the current global Python 3.14 environment).

## Review Focus

1. **SSRF & private-network URL bypass** (`http://127.0.0.1`, `http://169.254.169.254`, `file:///etc/passwd`, `http://localhost:11434`): M01 fetcher must reject with `ValueError("SSRF_BLOCKED")` before opening any socket. *(Pinned in Task 1)*
2. **Duplicate reporting counted as independent evidence** (two articles from the same wire/press release): M06 must mark `is_independent=False` and refuse to upgrade evidence relation to multi-source corroboration. *(Pinned in Task 4)*
3. **Partial route failure erasing completed routes** (e.g., `EXTERNAL_EVIDENCE` times out while `DETERMINISTIC_COMPUTATION` succeeds): M05/M11 must transition run state to `ExecutionState.PARTIAL` and preserve all completed module outputs. *(Pinned in Task 4 & Task 6)*
4. **Purpose switch losing previous analysis** (`POST /api/v1/analyses/{id}/change-purpose`): M02/M11 must preserve prior frame results and append a frame-transition record rather than overwriting. *(Pinned in Task 2 & Task 7)*
5. **Overconfident / ungrounded conclusion without assumptions** (e.g., claiming private motives or assigning ungrounded numerical probabilities to scenarios): M09/M10 must flag `ImpactLevel.HIGH`/`CRITICAL` and require explicit `unresolved_assumptions` and `indicators`. *(Pinned in Task 5)*

---

## File Map

| Module | Files to Create | Test File |
| :--- | :--- | :--- |
| **M01** | `backend/app/modules/ingestion/__init__.py`, `backend/app/modules/ingestion/service.py`, `fixtures/articles/ai_restraint_fixture.json` | `backend/app/tests/test_m01_ingestion.py` |
| **M02** | `backend/app/modules/purpose/__init__.py`, `backend/app/modules/purpose/manager.py` | `backend/app/tests/test_m02_purpose.py` |
| **M03–M04** | `backend/app/modules/claims/__init__.py`, `extractor.py`, `backend/app/modules/heuristic/__init__.py`, `resolver.py` | `backend/app/tests/test_m03_m04_claims_heuristic.py` |
| **M05–M07** | `backend/app/modules/evidence/router.py`, `quality.py`, `backend/app/modules/reasoning/hypotheses.py`, `backend/app/core/providers.py` | `backend/app/tests/test_m05_m07_evidence_hypotheses.py` |
| **M09–M10** | `backend/app/modules/scenarios/engine.py`, `backend/app/modules/evaluation/purpose_fit.py` | `backend/app/tests/test_m09_m10_scenarios_eval.py` |
| **M11–M12** | `backend/app/orchestration/orchestrator.py`, `backend/app/services/report_generator.py`, `backend/app/repositories/memory_repo.py` | `backend/app/tests/test_m11_m12_orchestrator_report.py` |
| **API** | `backend/app/api/v1/routes.py`, `backend/app/main.py` | `backend/app/tests/test_api_v1.py` |
| **M13** | `frontend/` (Next.js App Router: Screens A–E + React Flow + Docker Compose) | `frontend/tests/` |
| **M14** | `fixtures/articles/*.json` (7 benchmark fixtures), `backend/app/tests/test_m14_e2e_regression.py` | `backend/app/tests/test_m14_e2e_regression.py` |

---

### Task 1: M01 — Article Ingestion, SSRF Guard, Provenance & Fixtures

**Files:**
- Create: `backend/app/modules/ingestion/__init__.py`
- Create: `backend/app/modules/ingestion/service.py`
- Create: `fixtures/articles/ai_restraint_fixture.json`
- Test: `backend/app/tests/test_m01_ingestion.py`

**Interfaces:**
- Consumes: `Article`, `compute_content_hash` from `backend.app.contracts`
- Produces:
  - `validate_safe_url(url: str) -> str` (raises `ValueError("SSRF_BLOCKED: ...")`)
  - `ingest_text(raw_content: str, title: Optional[str] = None, requested_url: Optional[str] = None, acquisition_mode: str = "MANUAL_TEXT") -> Article`
  - `ingest_fixture(path: pathlib.Path) -> Article`
  - `ingest_url(url: str, fetcher: Optional[Callable[[str], Tuple[str, str, Dict[str, Any]]]] = None) -> Tuple[Optional[Article], Dict[str, Any]]`
  - `detect_duplicate(article: Article, existing_hashes: Dict[str, str]) -> Optional[str]`

- [ ] **Step 1: Write failing tests in `backend/app/tests/test_m01_ingestion.py`**
  - Cover: manual text ingestion + hash reproducibility, empty content rejection (`ValidationError`), SSRF blocking (`http://127.0.0.1:8000`, `http://localhost:11434`, `http://169.254.169.254/latest`, `file:///etc/passwd`), injected mock fetcher for valid URL + timeout/HTTP error preservation without crash, duplicate detection across different URLs, fixture loading (`acquisition_mode == "FIXTURE"` vs `"LIVE_HTTP"`).
- [ ] **Step 2: Run test to verify failure**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m01_ingestion.py -v`
  - Expected: `ModuleNotFoundError: No module named 'backend.app.modules.ingestion'`
- [ ] **Step 3: Implement `backend/app/modules/ingestion/service.py` and `fixtures/articles/ai_restraint_fixture.json`**
  - Use `urllib.parse.urlparse`, `ipaddress`, and `socket.getaddrinfo` for SSRF validation; never mutate `raw_content`; record `retrieval_status`, `acquisition_mode`, and `adapter_version` in `provenance`.
- [ ] **Step 4: Run tests to verify pass**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m01_ingestion.py -v`
  - Expected: all tests `OK`.
- [ ] **Step 5: Commit**
  - `git add backend/app/modules/ingestion fixtures/articles/ai_restraint_fixture.json backend/app/tests/test_m01_ingestion.py`
  - `git commit -m "feat(m01): add article ingestion, SSRF guard, provenance, and AI restraint fixture"`

---

### Task 2: M02 — Purpose & Frame Manager (Qualitative Profiles + Frame Transition History)

**Files:**
- Create: `backend/app/modules/purpose/__init__.py`
- Create: `backend/app/modules/purpose/manager.py`
- Test: `backend/app/tests/test_m02_purpose.py`

**Interfaces:**
- Consumes: `PurposeFrame`, `PurposeType` from `backend.app.contracts`
- Produces:
  - `build_purpose_frame(purpose: PurposeType) -> PurposeFrame`
  - `recommend_purpose(user_instruction: str) -> Tuple[PurposeType, str]`
  - `change_purpose(current_frame: PurposeFrame, new_purpose: PurposeType, history: List[Dict[str, Any]], reason: str = "") -> Tuple[PurposeFrame, List[Dict[str, Any]]]`

- [ ] **Step 1: Write failing tests in `backend/app/tests/test_m02_purpose.py`**
  - Cover: all 6 `PurposeType` qualitative profiles (distinct `required_evidence_routes`, `ambiguity_tolerance`, `output_requirements`), recommendation from Korean/English prompts (`"인센티브·균형 분석"` → `STRATEGIC_ANALYSIS`, `"사실 검증"` → `FACT_VERIFICATION`), user override never silently replaced, `change_purpose` preserves prior frame in `history` without mutating original records.
- [ ] **Step 2: Run test to verify failure**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m02_purpose.py -v`
  - Expected: `ModuleNotFoundError`
- [ ] **Step 3: Implement `backend/app/modules/purpose/manager.py`**
  - Explicit qualitative profile dictionary (no arbitrary universal numeric weights).
- [ ] **Step 4: Run tests to verify pass**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m02_purpose.py -v`
  - Expected: `OK`
- [ ] **Step 5: Commit**
  - `git add backend/app/modules/purpose backend/app/tests/test_m02_purpose.py`
  - `git commit -m "feat(m02): add purpose-adaptive frame profiles and frame transition history"`

---

### Task 3: M03 & M04 — Claim Extraction, Normalization & Heuristic Context Resolver

**Files:**
- Create: `backend/app/modules/claims/__init__.py`, `backend/app/modules/claims/extractor.py`
- Create: `backend/app/modules/heuristic/__init__.py`, `backend/app/modules/heuristic/resolver.py`
- Test: `backend/app/tests/test_m03_m04_claims_heuristic.py`

**Interfaces:**
- Consumes: `Article`, `Claim`, `ClaimType`, `Interpretation`, `ResolutionLevel`, `ImpactLevel`, `EpistemicLabel` from `backend.app.contracts`
- Produces:
  - `extract_claims(article: Article) -> List[Claim]` (deterministic sentence/clause splitter with exact `source_spans: [{"start": int, "end": int}]`, entity/date/number extraction, and `ClaimType` classification)
  - `resolve_claim_context(claim: Claim, context_window: str = "") -> Interpretation` (assigns `L1`..`L4`, preserves `original_text` untouched, keeps `alternative_interpretations` on `L3`/`L4`, separates `confidence` from `usable_for_analysis`)

- [ ] **Step 1: Write failing tests in `backend/app/tests/test_m03_m04_claims_heuristic.py`**
  - Cover: compound sentence split into atomic claims, exact `source_spans` slice equality (`article.raw_content[start:end] == claim.raw_claim`), numerical/date/forecast/opinion/strategic-intention classification, `L1` typo/spacing normalization, `L2` recoverable unit/rounding (`"10건 중 3건"` ↔ `"30%"`), `L3` competing interpretations preserved, `L4` meaning-changing negation/material risk isolated (`consequence_risk == ImpactLevel.CRITICAL`) without overwriting `original_text`.
- [ ] **Step 2: Run test to verify failure**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m03_m04_claims_heuristic.py -v`
- [ ] **Step 3: Implement `extractor.py` and `resolver.py`**
  - Reuse deterministic ratio/number patterns cleanly without importing/mutating `runvil/src`.
- [ ] **Step 4: Run tests to verify pass**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m03_m04_claims_heuristic.py -v`
- [ ] **Step 5: Commit**
  - `git add backend/app/modules/claims backend/app/modules/heuristic backend/app/tests/test_m03_m04_claims_heuristic.py`
  - `git commit -m "feat(m03-m04): add atomic claim extractor with source spans and L1-L4 heuristic resolver"`

---

### Task 4: M05, M06 & M07 — Provider Adapters, Adaptive Evidence Router, Quality Evaluator & Hypothesis Engine

**Files:**
- Create: `backend/app/core/__init__.py`, `backend/app/core/providers.py` (`LLMProvider`, `SearchProvider`, `ArticleFetcher` ABCs + deterministic dummy/offline defaults)
- Create: `backend/app/modules/evidence/__init__.py`, `router.py`, `quality.py`
- Create: `backend/app/modules/reasoning/__init__.py`, `hypotheses.py`
- Test: `backend/app/tests/test_m05_m07_evidence_hypotheses.py`

**Interfaces:**
- Consumes: `Claim`, `PurposeFrame`, `Evidence`, `EvidenceRelation`, `Hypothesis`, `HypothesisStatus`, `EpistemicLabel`
- Produces:
  - `route_claim_evidence(claim: Claim, frame: PurposeFrame, search_provider: Optional[SearchProvider] = None, llm_provider: Optional[LLMProvider] = None) -> Dict[str, Any]` (executes Routes A/B/C independently; catches per-route exceptions so partial results survive!)
  - `assess_evidence_quality(claim: Claim, evidences: List[Evidence]) -> Dict[str, Any]` (detects wire/press-release duplication -> sets `is_independent=False`, distinguishes company announcement from verified outcome)
  - `generate_competing_hypotheses(claims: List[Claim], evidences: List[Evidence]) -> List[Hypothesis]` (always generates >=2 competing hypotheses when evidence is insufficient; never equates temporal sequence with causation)

- [ ] **Step 1: Write failing tests in `backend/app/tests/test_m05_m07_evidence_hypotheses.py`**
  - Cover: Route A failure (timeout exception) still returns Route B deterministic calculation result (`partial=True`), duplicate press-release sources marked `is_independent=False` (Review Focus #2 & #3), competing hypotheses generated with `discriminating_observations` and `EpistemicLabel.HYPOTHESIS`.
- [ ] **Step 2: Run test to verify failure**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m05_m07_evidence_hypotheses.py -v`
- [ ] **Step 3: Implement `providers.py`, `router.py`, `quality.py`, `hypotheses.py`**
- [ ] **Step 4: Run tests to verify pass**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m05_m07_evidence_hypotheses.py -v`
- [ ] **Step 5: Commit**
  - `git add backend/app/core backend/app/modules/evidence backend/app/modules/reasoning backend/app/tests/test_m05_m07_evidence_hypotheses.py`
  - `git commit -m "feat(m05-m07): add provider interfaces, partial-safe evidence router, independence evaluator, and hypothesis engine"`

---

### Task 5: M09 & M10 — Scenario Engine & Purpose Fit / Uncertainty Evaluator

**Files:**
- Create: `backend/app/modules/scenarios/__init__.py`, `backend/app/modules/scenarios/engine.py`
- Create: `backend/app/modules/evaluation/__init__.py`, `backend/app/modules/evaluation/purpose_fit.py`
- Test: `backend/app/tests/test_m09_m10_scenarios_eval.py`

**Interfaces:**
- Consumes: `GameAnalysis`, `Hypothesis`, `PurposeFrame`, `Scenario`, `ScenarioType`, `ImpactLevel`, `EpistemicLabel`
- Produces:
  - `generate_scenarios(game_analyses: List[GameAnalysis], hypotheses: List[Hypothesis]) -> List[Scenario]` (produces `BASELINE`, `UPSIDE`, `DOWNSIDE`, `ALTERNATIVE` conditional scenarios with `trigger_events`, `unresolved_assumptions`, `indicators`, zero fabricated probabilities, `epistemic_label=SPECULATIVE`)
  - `evaluate_purpose_fit(frame: PurposeFrame, claims: List[Claim], game_analyses: List[GameAnalysis], scenarios: List[Scenario]) -> Dict[str, Any]` (flags missing required outputs, overconfident claims, ungrounded probabilities, and returns `impact_level: ImpactLevel`)

- [ ] **Step 1: Write failing tests in `backend/app/tests/test_m09_m10_scenarios_eval.py`**
  - Cover: scenarios generated from M08 `global_ai_restraint_multilevel_benchmark()` contain `trigger_events`, `unresolved_assumptions`, `indicators`, and `EpistemicLabel.SPECULATIVE`; M10 flags `ImpactLevel.HIGH`/`CRITICAL` when strategic analysis omits actors/equilibria or contains ungrounded certainty (Review Focus #5).
- [ ] **Step 2: Run test to verify failure**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m09_m10_scenarios_eval.py -v`
- [ ] **Step 3: Implement `scenarios/engine.py` and `evaluation/purpose_fit.py`**
- [ ] **Step 4: Run tests to verify pass**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m09_m10_scenarios_eval.py -v`
- [ ] **Step 5: Commit**
  - `git add backend/app/modules/scenarios backend/app/modules/evaluation backend/app/tests/test_m09_m10_scenarios_eval.py`
  - `git commit -m "feat(m09-m10): add conditional scenario engine and purpose-fit uncertainty evaluator"`

---

### Task 6: M11 & M12 — Stateful Analysis Orchestrator, Repository Adapter & Traceable Report Exporter

**Files:**
- Create: `backend/app/repositories/__init__.py`, `backend/app/repositories/memory_repo.py`
- Create: `backend/app/orchestration/__init__.py`, `backend/app/orchestration/orchestrator.py`
- Create: `backend/app/services/__init__.py`, `backend/app/services/report_generator.py`
- Test: `backend/app/tests/test_m11_m12_orchestrator_report.py`

**Interfaces:**
- Consumes: M00–M10 modules
- Produces:
  - `InMemoryRepository` (save/load `Article`, `Analysis`, `AnalysisRun`, `ProcessingEvent`, feedback, and per-module artifacts; interface mirrors future SQLAlchemy repo)
  - `AnalysisOrchestrator.run(analysis_id: str, ...) -> AnalysisRun` (state machine `CREATED -> INGESTING -> FRAME_SELECTED -> EXTRACTING -> ANALYZING -> VERIFYING -> SYNTHESIZING -> COMPLETED/PARTIAL`, logs every `ProcessingEvent`, preserves partial outputs on optional route failure, skips completed modules when inputs/versions unchanged)
  - `generate_report(bundle: Dict[str, Any], fmt: str = "markdown") -> Union[str, Dict[str, Any]]` (outputs all 16 required sections from PRD/M12 in Markdown or JSON)

- [ ] **Step 1: Write failing tests in `backend/app/tests/test_m11_m12_orchestrator_report.py`**
  - Cover: end-to-end run on `ai_restraint_fixture.json` under `STRATEGIC_ANALYSIS` reaches `COMPLETED` with all 16 report sections present in Markdown & JSON; simulated search-provider failure transitions to `PARTIAL` while retaining claims + M08 game analysis + scenarios; purpose switch preserves prior run artifacts.
- [ ] **Step 2: Run test to verify failure**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m11_m12_orchestrator_report.py -v`
- [ ] **Step 3: Implement `memory_repo.py`, `orchestrator.py`, `report_generator.py`**
- [ ] **Step 4: Run tests to verify pass**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_m11_m12_orchestrator_report.py -v`
- [ ] **Step 5: Commit**
  - `git add backend/app/repositories backend/app/orchestration backend/app/services backend/app/tests/test_m11_m12_orchestrator_report.py`
  - `git commit -m "feat(m11-m12): add stateful orchestrator, repository adapter, and 16-section traceable report exporter"`

---

### Task 7: REST API v1 (`FastAPI`) — Full Endpoint Surface

**Files:**
- Create: `backend/app/api/__init__.py`, `backend/app/api/v1/__init__.py`, `backend/app/api/v1/routes.py`
- Create: `backend/app/main.py`
- Test: `backend/app/tests/test_api_v1.py`

**Interfaces:**
- Consumes: `InMemoryRepository`, `AnalysisOrchestrator`, `generate_report`, M00–M12
- Produces: FastAPI `app` exposing all 14 versioned endpoints from Document 2 Section 17:
  - `POST /api/v1/articles`, `GET /api/v1/articles/{article_id}`
  - `POST /api/v1/analyses`, `GET /api/v1/analyses/{analysis_id}`, `POST /api/v1/analyses/{analysis_id}/run`, `POST /api/v1/analyses/{analysis_id}/change-purpose`
  - `GET /api/v1/analyses/{analysis_id}/{claims,evidence,hypotheses,actors,games,scenarios,report}`
  - `POST /api/v1/analyses/{analysis_id}/feedback`

- [ ] **Step 1: Write failing tests in `backend/app/tests/test_api_v1.py`**
  - Use `fastapi.testclient.TestClient(app)` to test article submission, analysis creation, run execution, purpose switching without losing prior results, inspecting games/scenarios/report (Markdown + JSON), feedback submission, and 422/400 validation errors on SSRF/empty input.
- [ ] **Step 2: Run test to verify failure**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_api_v1.py -v`
- [ ] **Step 3: Implement `routes.py` and `main.py`**
- [ ] **Step 4: Run tests to verify pass**
  - Run: `C:\Python314\python.exe -m unittest backend/app/tests/test_api_v1.py -v`
- [ ] **Step 5: Commit**
  - `git add backend/app/api backend/app/main.py backend/app/tests/test_api_v1.py`
  - `git commit -m "feat(api): add versioned FastAPI /api/v1 endpoints for strategic news harness"`

---

### Task 8: M14 — 7 Benchmark Fixtures & End-to-End Regression Suite

**Files:**
- Create: `fixtures/articles/` (remaining 6 benchmark JSON fixtures: interoperability, customer-service agent, numerical inconsistency, ambiguous causal language, contextual error, competing incentives)
- Create: `backend/app/tests/test_m14_e2e_regression.py`

**Interfaces:**
- Consumes: FastAPI `/api/v1/*`, M00–M12, M08 benchmarks
- Produces: Repeatable regression suite verifying traceability, epistemic labels, non-forced political conclusions, and mathematical correctness across all 7 benchmark fixtures.

- [ ] **Step 1: Create the 6 remaining benchmark fixtures & write `test_m14_e2e_regression.py`**
- [ ] **Step 2: Run full test suite**
  - Run: `C:\Python314\python.exe -m unittest discover -s backend/app/tests -v`
  - Expected: All M00–M14 tests `OK`.
- [ ] **Step 3: Commit**
  - `git add fixtures/articles backend/app/tests/test_m14_e2e_regression.py`
  - `git commit -m "test(m14): add 7 benchmark fixtures and end-to-end regression suite"`

---

### Task 9: M13 — Web Application UX (`Next.js` + TypeScript + Tailwind + React Flow) & Docker Compose

*(Separate frontend track — can execute after Task 7 stabilizes `/api/v1/*` contracts.)*

**Files:**
- Create: `frontend/` (Next.js App Router, Tailwind CSS, TanStack Query, React Flow, Screens A–E: Main Workspace, Article Analysis, Strategic Analysis with editable payoff matrix & provenance badges, Scenario Comparison, Report View with Markdown/JSON export)
- Create: `docker-compose.yml`, `.env.example`, `backend/Dockerfile`, `frontend/Dockerfile`

- [ ] **Step 1: Scaffold Next.js TypeScript app + typed API client matching `/api/v1/*` OpenAPI schema**
- [ ] **Step 2: Implement Screens A–E with explicit epistemic/uncertainty badges (`Source-confirmed`, `Computed`, `Assumed payoff`, `Speculative`)**
- [ ] **Step 3: Add React Flow actor/multi-level game graph + interactive payoff matrix sensitivity panel**
- [ ] **Step 4: Build & smoke-test frontend (`npm run build`) against local FastAPI `/api/v1/*`**
- [ ] **Step 5: Add `docker-compose.yml` + `.env.example` and commit**
