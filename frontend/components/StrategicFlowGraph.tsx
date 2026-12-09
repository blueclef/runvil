"use client";

import { Background, Controls, MarkerType, ReactFlow, type Edge, type Node } from "@xyflow/react";
import type { GameAnalysis } from "@/types/harness";

export function StrategicFlowGraph({
  games,
  dependencies,
}: {
  games: GameAnalysis[];
  dependencies: string[];
}) {
  const nodes: Node[] = games.map((g, idx) => ({
    id: g.game_id,
    position: { x: idx * 320 + 20, y: 40 },
    data: {
      label: (
        <div className="text-left text-xs text-slate-100">
          <div className="font-semibold text-sky-300">{g.level}</div>
          <div className="mt-1 font-medium">{g.title}</div>
          <div className="mt-1 text-slate-300">Type: {g.game_type}</div>
          <div className="mt-1 text-emerald-300">
            Nash: {g.equilibria.map((e) => `(${e.profile.join(", ")})`).join(" | ") || "None"}
          </div>
        </div>
      ),
    },
    style: {
      background: "#111827",
      border: "1px solid #334155",
      borderRadius: 10,
      padding: 10,
      width: 270,
    },
  }));

  const edges: Edge[] = [];
  if (games.length >= 2) {
    edges.push({
      id: "e-l1-l2",
      source: games[0].game_id,
      target: games[1].game_id,
      label: "L1 -> L2",
      animated: true,
      markerEnd: { type: MarkerType.ArrowClosed },
      style: { stroke: "#38bdf8" },
    });
  }
  if (games.length >= 3) {
    edges.push({
      id: "e-l3-l2",
      source: games[2].game_id,
      target: games[1].game_id,
      label: "L3 <-> L2",
      animated: true,
      markerEnd: { type: MarkerType.ArrowClosed },
      style: { stroke: "#a78bfa" },
    });
  }

  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-3">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-sm font-semibold text-slate-200">Multi-Level Strategic Interaction Graph (React Flow)</h3>
        <span className="text-xs text-slate-400">{dependencies.length} cross-level dependencies</span>
      </div>
      <div className="h-64 w-full rounded-lg border border-slate-800 bg-slate-900">
        <ReactFlow nodes={nodes} edges={edges} fitView>
          <Background color="#1e293b" gap={18} />
          <Controls />
        </ReactFlow>
      </div>
    </div>
  );
}
