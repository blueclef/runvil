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

const API_BASE = process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8002";

async function reqJson<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  if (!res.ok) {
    const errText = await res.text();
    throw new Error(`HTTP ${res.status}: ${errText}`);
  }
  return (await res.json()) as T;
}

export const AI_RESTRAINT_SAMPLE = {
  title: "Dario Amodei Signals Conditional Support for a Globally Verifiable AI Development Pause",
  requested_url: "https://example.org/fixtures/ai-restraint-debate",
  raw_content:
    "Anthropic CEO Dario Amodei stated on November 18, 2026 that he would support a temporary global pause on frontier AI training runs only if China and rival frontier labs participate under verifiable international monitoring. Industry analysts noted that unilateral restraint by a single U.S. lab could cost up to 30% of enterprise market share within 12 months. Meanwhile, U.S. regulators and international safety bodies are debating whether mandatory third-party compute evaluations can substitute for a full development halt. Critics warned that strict licensing rules might raise barriers to entry for smaller open-source developers, while proponents argued that without credible verification mechanisms, both nations and companies face strong incentives to accelerate.",
};

export async function createArticle(payload: {
  raw_content?: string;
  title?: string;
  requested_url?: string;
  acquisition_mode?: string;
}): Promise<{ duplicate: boolean; article: Article }> {
  return reqJson("/api/v1/articles", { method: "POST", body: JSON.stringify(payload) });
}

export async function fetchArticleFromUrl(
  url: string,
  title?: string
): Promise<{ duplicate: boolean; retrieval: Record<string, unknown>; article: Article }> {
  return reqJson("/api/v1/articles/fetch", { method: "POST", body: JSON.stringify({ url, title }) });
}

export async function createAnalysis(article_id: string, purpose: PurposeType): Promise<AnalysisRecord> {
  return reqJson("/api/v1/analyses", { method: "POST", body: JSON.stringify({ article_id, purpose }) });
}

export async function runAnalysis(analysis_id: string): Promise<{ run_id: string; state: string }> {
  return reqJson(`/api/v1/analyses/${analysis_id}/run`, { method: "POST" });
}

export async function changePurpose(
  analysis_id: string,
  purpose: PurposeType,
  reason: string
): Promise<{ analysis: AnalysisRecord; prior_bundles_preserved: number }> {
  return reqJson(`/api/v1/analyses/${analysis_id}/change-purpose`, {
    method: "POST",
    body: JSON.stringify({ purpose, reason }),
  });
}

export async function fetchAnalysisBundle(analysis_id: string): Promise<{
  claims: Claim[];
  interpretations: Interpretation[];
  hypotheses: Hypothesis[];
  actors: Actor[];
  games: GameAnalysis[];
  cross_level_dependencies: string[];
  scenarios: Scenario[];
  reportMarkdown: string;
  reportJson: Record<string, unknown>;
}> {
  const [c, h, a, g, s, rMd, rJs] = await Promise.all([
    reqJson<{ claims: Claim[]; interpretations: Interpretation[] }>(`/api/v1/analyses/${analysis_id}/claims`),
    reqJson<{ hypotheses: Hypothesis[] }>(`/api/v1/analyses/${analysis_id}/hypotheses`),
    reqJson<{ actors: Actor[] }>(`/api/v1/analyses/${analysis_id}/actors`),
    reqJson<{ games: GameAnalysis[]; cross_level_dependencies: string[] }>(`/api/v1/analyses/${analysis_id}/games`),
    reqJson<{ scenarios: Scenario[] }>(`/api/v1/analyses/${analysis_id}/scenarios`),
    reqJson<{ report: string }>(`/api/v1/analyses/${analysis_id}/report?format=markdown`),
    reqJson<{ report: Record<string, unknown> }>(`/api/v1/analyses/${analysis_id}/report?format=json`),
  ]);
  return {
    claims: c.claims,
    interpretations: c.interpretations,
    hypotheses: h.hypotheses,
    actors: a.actors,
    games: g.games,
    cross_level_dependencies: g.cross_level_dependencies,
    scenarios: s.scenarios,
    reportMarkdown: rMd.report,
    reportJson: rJs.report,
  };
}

export async function submitFeedback(analysis_id: string, target_id: string, comment: string, analyst_action: string) {
  return reqJson(`/api/v1/analyses/${analysis_id}/feedback`, {
    method: "POST",
    body: JSON.stringify({ target_id, comment, analyst_action }),
  });
}
