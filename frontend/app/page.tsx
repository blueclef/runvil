"use client";

import { useState } from "react";
import { EpistemicBadge } from "@/components/EpistemicBadge";
import { StrategicFlowGraph } from "@/components/StrategicFlowGraph";
import {
  AI_RESTRAINT_SAMPLE,
  changePurpose,
  createAnalysis,
  createArticle,
  fetchAnalysisBundle,
  fetchArticleFromUrl,
  runAnalysis,
  submitFeedback,
} from "@/lib/api";
import type {
  Actor,
  AnalysisRecord,
  Article,
  Claim,
  GameAnalysis,
  Hypothesis,
  Interpretation,
  PurposeType,
  Scenario,
} from "@/types/harness";

type ScreenTab = "A" | "B" | "C" | "D" | "E";

const PURPOSES: PurposeType[] = [
  "STRATEGIC_ANALYSIS",
  "FACT_VERIFICATION",
  "CAUSAL_ANALYSIS",
  "IMPACT_ANALYSIS",
  "INDUSTRY_ANALYSIS",
  "TREND_ANALYSIS",
];

export default function HomePage() {
  const [tab, setTab] = useState<ScreenTab>("A");
  const [title, setTitle] = useState(AI_RESTRAINT_SAMPLE.title);
  const [url, setUrl] = useState(AI_RESTRAINT_SAMPLE.requested_url);
  const [rawContent, setRawContent] = useState(AI_RESTRAINT_SAMPLE.raw_content);
  const [loadedUrl, setLoadedUrl] = useState(AI_RESTRAINT_SAMPLE.requested_url);
  const [purpose, setPurpose] = useState<PurposeType>("STRATEGIC_ANALYSIS");

  const [article, setArticle] = useState<Article | null>(null);
  const [analysis, setAnalysis] = useState<AnalysisRecord | null>(null);
  const [priorCount, setPriorCount] = useState(0);
  const [statusMsg, setStatusMsg] = useState("Ready — load fixture or paste an article.");
  const [errorMsg, setErrorMsg] = useState("");
  const [loading, setLoading] = useState(false);

  const [claims, setClaims] = useState<Claim[]>([]);
  const [interpretations, setInterpretations] = useState<Interpretation[]>([]);
  const [hypotheses, setHypotheses] = useState<Hypothesis[]>([]);
  const [actors, setActors] = useState<Actor[]>([]);
  const [games, setGames] = useState<GameAnalysis[]>([]);
  const [crossDeps, setCrossDeps] = useState<string[]>([]);
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [reportMd, setReportMd] = useState("");
  const [reportJson, setReportJson] = useState<Record<string, unknown>>({});

  const [fbTarget, setFbTarget] = useState("AI-RESTRAINT-L1-INTL");
  const [fbComment, setFbComment] = useState("");
  const [fbSaved, setFbSaved] = useState("");

  function resetResults() {
    setAnalysis(null);
    setPriorCount(0);
    setClaims([]);
    setInterpretations([]);
    setHypotheses([]);
    setActors([]);
    setGames([]);
    setCrossDeps([]);
    setScenarios([]);
    setReportMd("");
    setReportJson({});
  }

  async function handleFetchUrl() {
    if (!url.trim()) {
      setErrorMsg("Enter a news article URL first.");
      return;
    }
    setErrorMsg("");
    resetResults();
    setLoading(true);
    try {
      setStatusMsg("Fetching live article from URL (SSRF-guarded + trafilatura)...");
      const res = await fetchArticleFromUrl(url.trim());
      setArticle(res.article);
      setTitle(res.article.title || "");
      setRawContent(res.article.raw_content);
      setLoadedUrl(url.trim());
      setStatusMsg(`Scraped live article (${res.article.raw_content.length} chars) — click 'Run Purpose-Adaptive Analysis'!`);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
      setStatusMsg("URL fetch failed");
    } finally {
      setLoading(false);
    }
  }

  async function handleRunPipeline() {
    setErrorMsg("");
    resetResults();
    setLoading(true);
    try {
      const trimmedUrl = url.trim();
      const shouldScrapeLive = Boolean(trimmedUrl) && (!rawContent.trim() || trimmedUrl !== loadedUrl);
      let activeArticle: Article;

      if (shouldScrapeLive) {
        setStatusMsg("1/3 Scraping new live article from URL...");
        const fetched = await fetchArticleFromUrl(trimmedUrl);
        activeArticle = fetched.article;
        setLoadedUrl(trimmedUrl);
      } else {
        setStatusMsg("1/3 Ingesting immutable article...");
        const artRes = await createArticle({
          raw_content: rawContent.trim() || undefined,
          title: title.trim() || undefined,
          requested_url: trimmedUrl || undefined,
          acquisition_mode: "MANUAL_TEXT",
        });
        activeArticle = artRes.article;
      }

      setArticle(activeArticle);
      if (activeArticle.title) setTitle(activeArticle.title);
      setRawContent(activeArticle.raw_content);

      setStatusMsg(`2/3 Creating ${purpose} analysis and running orchestrator...`);
      const an = await createAnalysis(activeArticle.id, purpose);
      const run = await runAnalysis(an.id);
      setAnalysis({ ...an, state: run.state });

      setStatusMsg("3/3 Loading claims, games, scenarios, and traceable report...");
      const bundle = await fetchAnalysisBundle(an.id);
      setClaims(bundle.claims);
      setInterpretations(bundle.interpretations);
      setHypotheses(bundle.hypotheses);
      setActors(bundle.actors);
      setGames(bundle.games);
      setCrossDeps(bundle.cross_level_dependencies);
      setScenarios(bundle.scenarios);
      setReportMd(bundle.reportMarkdown);
      setReportJson(bundle.reportJson);
      setStatusMsg(`Completed (${run.state}) — Run ID: ${run.run_id}`);
      setTab(purpose === "STRATEGIC_ANALYSIS" ? "C" : "B");
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
      setStatusMsg("Failed");
    } finally {
      setLoading(false);
    }
  }

  async function handleSwitchPurpose(nextPurpose: PurposeType) {
    setPurpose(nextPurpose);
    if (!analysis) return;
    setErrorMsg("");
    setLoading(true);
    try {
      const chg = await changePurpose(analysis.id, nextPurpose, "User switched analytical frame in UI");
      setPriorCount(chg.prior_bundles_preserved);
      const run = await runAnalysis(analysis.id);
      setAnalysis({ ...chg.analysis, state: run.state });
      const bundle = await fetchAnalysisBundle(analysis.id);
      setClaims(bundle.claims);
      setInterpretations(bundle.interpretations);
      setHypotheses(bundle.hypotheses);
      setActors(bundle.actors);
      setGames(bundle.games);
      setCrossDeps(bundle.cross_level_dependencies);
      setScenarios(bundle.scenarios);
      setReportMd(bundle.reportMarkdown);
      setReportJson(bundle.reportJson);
      setStatusMsg(`Switched to ${nextPurpose} (preserved ${chg.prior_bundles_preserved} prior frame bundle)`);
    } catch (e) {
      setErrorMsg(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }

  function downloadFile(filename: string, content: string, mime: string) {
    const blob = new Blob([content], { type: mime });
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = filename;
    link.click();
  }

  async function handleSaveFeedback() {
    if (!analysis || !fbComment.trim()) return;
    await submitFeedback(analysis.id, fbTarget, fbComment.trim(), "REVIEWED");
    setFbSaved("Feedback recorded.");
    setFbComment("");
  }

  return (
    <main className="mx-auto max-w-7xl px-6 py-6">
      <header className="mb-6 flex flex-wrap items-center justify-between gap-4 border-b border-slate-800 pb-4">
        <div>
          <h1 className="text-xl font-bold text-slate-100">Purpose-Adaptive Strategic News Analysis Harness</h1>
          <p className="text-xs text-slate-400">
            Purpose before procedure · Immutable source provenance · Deterministic Game-Theoretic Solver
          </p>
        </div>
        <div className="flex items-center gap-2 text-xs">
          <span className="rounded bg-slate-800 px-2.5 py-1 text-slate-300">{statusMsg}</span>
          {priorCount > 0 && (
            <span className="rounded bg-indigo-950 px-2.5 py-1 text-indigo-300">
              Archived prior frames: {priorCount}
            </span>
          )}
        </div>
      </header>

      {errorMsg && (
        <div className="mb-4 rounded-lg border border-rose-700 bg-rose-950/60 p-3 text-sm text-rose-200">{errorMsg}</div>
      )}

      <nav className="mb-6 flex flex-wrap gap-2">
        {(
          [
            ["A", "Screen A: Main Workspace"],
            ["B", "Screen B: Article & Claims"],
            ["C", "Screen C: Strategic & Game Model"],
            ["D", "Screen D: Scenarios"],
            ["E", "Screen E: Report & Export"],
          ] as [ScreenTab, string][]
        ).map(([k, label]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={`rounded-lg px-3.5 py-2 text-sm font-medium transition ${
              tab === k ? "bg-sky-600 text-white" : "bg-slate-900 text-slate-300 hover:bg-slate-800"
            }`}
          >
            {label}
          </button>
        ))}
      </nav>

      {/* Screen A: Main Workspace */}
      {tab === "A" && (
        <section className="grid gap-6 md:grid-cols-3">
          <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5 md:col-span-2">
            <h2 className="text-base font-semibold">Article Input (Immutable Provenance)</h2>
            <input
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Article Title"
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
            />
            <div className="flex gap-2">
              <input
                value={url}
                onChange={(e) => setUrl(e.target.value)}
                placeholder="Paste any live news URL (https://...) — SSRF-validated"
                className="flex-1 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
              />
              <button
                type="button"
                disabled={loading}
                onClick={handleFetchUrl}
                className="rounded-lg bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50"
              >
                Fetch from URL
              </button>
              <button
                type="button"
                onClick={() => {
                  setTitle("");
                  setUrl("");
                  setRawContent("");
                  setArticle(null);
                  resetResults();
                  setStatusMsg("Cleared — paste a new URL or article text.");
                }}
                className="rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300 hover:bg-slate-800"
              >
                Clear
              </button>
            </div>
            <textarea
              rows={8}
              value={rawContent}
              onChange={(e) => setRawContent(e.target.value)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 p-3 text-sm"
            />
          </div>
          <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <h2 className="text-base font-semibold">Analytical Purpose Selector</h2>
            <select
              value={purpose}
              onChange={(e) => handleSwitchPurpose(e.target.value as PurposeType)}
              className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm"
            >
              {PURPOSES.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
            <button
              disabled={loading}
              onClick={handleRunPipeline}
              className="w-full rounded-lg bg-sky-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-sky-500 disabled:opacity-50"
            >
              {loading ? "Running Harness..." : "Run Purpose-Adaptive Analysis"}
            </button>
            <button
              onClick={() => {
                setTitle(AI_RESTRAINT_SAMPLE.title);
                setUrl(AI_RESTRAINT_SAMPLE.requested_url);
                setRawContent(AI_RESTRAINT_SAMPLE.raw_content);
                setLoadedUrl(AI_RESTRAINT_SAMPLE.requested_url);
                setPurpose("STRATEGIC_ANALYSIS");
              }}
              className="w-full rounded-lg border border-slate-700 px-4 py-2 text-xs text-slate-300 hover:bg-slate-800"
            >
              Load Reference AI Restraint Fixture
            </button>
            {article && (
              <div className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs text-slate-400">
                <div>Article ID: {article.id}</div>
                <div className="truncate">SHA-256: {article.content_hash}</div>
              </div>
            )}
          </div>
        </section>
      )}

      {/* Screen B: Article & Claims */}
      {tab === "B" && (
        <section className="space-y-6">
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
            <h2 className="mb-2 text-base font-semibold">Immutable Original Article</h2>
            <p className="text-sm leading-relaxed text-slate-300">{article?.raw_content || rawContent}</p>
          </div>
          <div className="grid gap-4 md:grid-cols-2">
            {claims.map((c, idx) => (
              <div key={c.id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
                <div className="mb-2 flex items-center justify-between gap-2">
                  <span className="font-mono text-xs text-sky-400">
                    {c.id} · {c.claim_type}
                  </span>
                  <EpistemicBadge label={c.epistemic_label} />
                </div>
                <p className="text-sm text-slate-100">{c.raw_claim}</p>
                {interpretations[idx] && (
                  <p className="mt-2 text-xs text-slate-400">
                    [{interpretations[idx].resolution_level}] {interpretations[idx].explanation}
                  </p>
                )}
              </div>
            ))}
          </div>
          {hypotheses.length > 0 && (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
              <h2 className="mb-3 text-base font-semibold">Competing Hypotheses</h2>
              <div className="grid gap-4 md:grid-cols-2">
                {hypotheses.map((h) => (
                  <div key={h.id} className="rounded-lg border border-slate-800 bg-slate-950 p-4 text-sm">
                    <div className="mb-1 flex items-center justify-between">
                      <span className="font-semibold text-amber-300">{h.id}</span>
                      <EpistemicBadge label={h.epistemic_label} />
                    </div>
                    <p className="text-slate-200">{h.statement}</p>
                    <p className="mt-2 text-xs text-slate-400">Uncertainty: {h.remaining_uncertainty}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </section>
      )}

      {/* Screen C: Strategic & Game-Theoretic Analysis */}
      {tab === "C" && (
        <section className="space-y-6">
          {games.length > 0 ? (
            <>
              <StrategicFlowGraph games={games} dependencies={crossDeps} />
              <div className="grid gap-4 md:grid-cols-3">
                {games.map((g) => (
                  <div key={g.game_id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-4 text-sm">
                    <div className="mb-2 flex items-center justify-between">
                      <span className="font-mono text-xs text-sky-400">{g.level}</span>
                      <EpistemicBadge label={g.epistemic_label} />
                    </div>
                    <h3 className="font-semibold text-slate-100">{g.title}</h3>
                    <p className="mt-1 text-xs text-slate-400">Structure: {g.game_type}</p>
                    <div className="mt-3 rounded bg-slate-950 p-2 text-xs">
                      <div className="font-semibold text-emerald-300">Pure Nash Equilibria (Computed):</div>
                      {g.equilibria.map((eq, i) => (
                        <div key={i} className="text-slate-200">
                          ({eq.profile.join(", ")}) → {JSON.stringify(eq.payoffs)}
                        </div>
                      ))}
                    </div>
                    {g.interventions.map((iv) => (
                      <div key={iv.intervention_id} className="mt-3 rounded border border-indigo-800 bg-indigo-950/40 p-2 text-xs">
                        <div className="font-semibold text-indigo-300">Intervention: {iv.intervention_name}</div>
                        <div className="mt-1 text-slate-200">{iv.incentive_shift_summary}</div>
                      </div>
                    ))}
                    <div className="mt-3 text-xs text-orange-300">{g.limitations[0]}</div>
                  </div>
                ))}
              </div>
              <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-5">
                <h2 className="mb-3 text-base font-semibold">Actors: Observed vs Inferred Objectives</h2>
                <div className="grid gap-3 md:grid-cols-2">
                  {actors.map((a) => (
                    <div key={a.id} className="rounded-lg border border-slate-800 bg-slate-950 p-3 text-xs">
                      <div className="font-semibold text-slate-100">
                        {a.name} <span className="text-slate-400">({a.actor_type})</span>
                      </div>
                      <div className="mt-1 text-emerald-300">Observed: {a.publicly_observable_objectives.join("; ")}</div>
                      <div className="mt-1 text-amber-300">Inferred: {a.inferred_objectives.join("; ") || "None"}</div>
                    </div>
                  ))}
                </div>
              </div>
            </>
          ) : (
            <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-6 text-sm text-slate-400">
              No game model generated under current purpose ({purpose}). Switch purpose to STRATEGIC_ANALYSIS in Screen A.
            </div>
          )}
        </section>
      )}

      {/* Screen D: Scenario Comparison */}
      {tab === "D" && (
        <section className="grid gap-4 md:grid-cols-3">
          {scenarios.map((sc) => (
            <div key={sc.id} className="rounded-xl border border-slate-800 bg-slate-900/70 p-5 text-sm">
              <div className="mb-2 flex items-center justify-between">
                <span className="font-mono text-xs text-purple-300">{sc.scenario_type}</span>
                <EpistemicBadge label={sc.epistemic_label} />
              </div>
              <h3 className="font-semibold text-slate-100">{sc.title}</h3>
              <div className="mt-3 space-y-2 text-xs text-slate-300">
                <div>
                  <span className="font-semibold text-slate-400">Triggers:</span> {sc.trigger_events.join("; ")}
                </div>
                <div>
                  <span className="font-semibold text-slate-400">Outcomes:</span> {sc.possible_outcomes.join("; ")}
                </div>
                <div>
                  <span className="font-semibold text-amber-300">Unresolved Assumptions:</span>{" "}
                  {sc.unresolved_assumptions.join("; ")}
                </div>
                <div>
                  <span className="font-semibold text-sky-300">Indicators:</span> {sc.indicators.join("; ")}
                </div>
              </div>
            </div>
          ))}
        </section>
      )}

      {/* Screen E: Report View & Export */}
      {tab === "E" && (
        <section className="space-y-4">
          <div className="flex flex-wrap gap-3">
            <button
              disabled={!reportMd}
              onClick={() => downloadFile("strategic-report.md", reportMd, "text/markdown")}
              className="rounded-lg bg-emerald-600 px-4 py-2 text-sm font-medium text-white hover:bg-emerald-500 disabled:opacity-40"
            >
              Export Markdown (.md)
            </button>
            <button
              disabled={!reportMd}
              onClick={() => downloadFile("strategic-report.json", JSON.stringify(reportJson, null, 2), "application/json")}
              className="rounded-lg bg-slate-700 px-4 py-2 text-sm font-medium text-white hover:bg-slate-600 disabled:opacity-40"
            >
              Export JSON (.json)
            </button>
          </div>
          <pre className="max-h-[540px] overflow-auto rounded-xl border border-slate-800 bg-slate-950 p-5 text-xs leading-relaxed text-slate-200">
            {reportMd || "Run an analysis first to view the 16-section traceable report."}
          </pre>
          <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-4">
            <h3 className="mb-2 text-sm font-semibold">Analyst Feedback / Human Final Judgment</h3>
            <div className="flex flex-wrap gap-2">
              <input
                value={fbTarget}
                onChange={(e) => setFbTarget(e.target.value)}
                className="rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs"
                placeholder="Target ID"
              />
              <input
                value={fbComment}
                onChange={(e) => setFbComment(e.target.value)}
                className="flex-1 rounded border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs"
                placeholder="Record assumption review or analyst correction..."
              />
              <button
                onClick={handleSaveFeedback}
                className="rounded bg-sky-600 px-3 py-1.5 text-xs font-semibold text-white"
              >
                Submit Feedback
              </button>
            </div>
            {fbSaved && <p className="mt-2 text-xs text-emerald-300">{fbSaved}</p>}
          </div>
        </section>
      )}
    </main>
  );
}
