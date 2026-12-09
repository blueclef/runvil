"use client";

import type { EpistemicLabel } from "@/types/harness";

const STYLES: Record<EpistemicLabel, { bg: string; label: string }> = {
  VERIFIED_BY_SOURCE: { bg: "bg-emerald-900/60 text-emerald-200 border-emerald-700", label: "Source-confirmed" },
  COMPUTED: { bg: "bg-sky-900/60 text-sky-200 border-sky-700", label: "Computed" },
  ESTIMATED: { bg: "bg-cyan-900/60 text-cyan-200 border-cyan-700", label: "Estimated" },
  INFERRED: { bg: "bg-indigo-900/60 text-indigo-200 border-indigo-700", label: "Contextually inferred" },
  HYPOTHESIS: { bg: "bg-amber-900/60 text-amber-200 border-amber-700", label: "Hypothesis" },
  ASSUMED: { bg: "bg-orange-900/60 text-orange-200 border-orange-700", label: "Assumed payoff" },
  SPECULATIVE: { bg: "bg-purple-900/60 text-purple-200 border-purple-700", label: "Speculative scenario" },
  UNRESOLVED: { bg: "bg-rose-900/60 text-rose-200 border-rose-700", label: "Material uncertainty" },
};

export function EpistemicBadge({ label }: { label: EpistemicLabel }) {
  const s = STYLES[label] || STYLES.UNRESOLVED;
  return (
    <span className={`inline-flex items-center rounded border px-2 py-0.5 text-xs font-medium ${s.bg}`}>
      {s.label}
    </span>
  );
}
