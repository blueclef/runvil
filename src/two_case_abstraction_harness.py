"""
two_case_abstraction_harness.py
===============================
Two-Case Abstraction Harness:
NightFalcon (code verification) + NewsBot (news verification)
-> ONE abstract workflow (9 stages, 9 gates: S1..S9).

Core idea:
  Target differs (code vs news vs hardware).
  Structure is SAME (9 stages, 9 gates).
  So: abstract the WORKFLOW, keep the TARGET as a plug-in.
"""
from dataclasses import dataclass, field
from enum import Enum
import hashlib
import re
import sys
from typing import Dict, List, Optional


class Verdict(Enum):
    PASS = "PASS"
    WARN = "WARN"   # show with caveat, do NOT block
    HOLD = "HOLD"   # do not publish / do not merge
    FAIL = "FAIL"
    NA = "N/A"      # not applicable (e.g. non-percentage claim in denominator gate)


@dataclass
class GateResult:
    gate_id: str
    verdict: Verdict
    reason: str
    display: str = ""


@dataclass
class Finding:
    """Abstract finding. Code finding OR news claim - same shape."""
    id: str
    statement: str
    evidence: List[str] = field(default_factory=list)
    denominator: Optional[str] = None
    n: Optional[int] = None
    reachable: Optional[bool] = None
    adversarial_notes: List[str] = field(default_factory=list)


@dataclass
class Target:
    """Plug-in: what are we verifying?"""
    name: str
    input_id: str
    input_hash: Optional[str]
    rules: List[str] = field(default_factory=list)
    findings: List[Finding] = field(default_factory=list)
    source_urls: List[str] = field(default_factory=list)
    collected_at: str = ""


RATIO_STATEMENT_RE = re.compile(
    r"%|퍼센트|비율|\d+\s*(?:건|명|개|곳|회)\s*중\s*\d+|\d+\s*in\s*\d+|\d+분의\s*\d+",
    re.IGNORECASE,
)


def compute_input_hash(urls: List[str], collected_at: str) -> str:
    """S1 해시: 손으로 쓰지 않고 sorted(urls) + collected_at로 결정론적 SHA-256 계산."""
    raw = "|".join(sorted(u.strip() for u in urls if u.strip())) + "|" + (collected_at or "")
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


class AbstractVerificationHarness:
    """
    Abstract workflow:
      S1 fix input -> S2 graph -> S3 inject rules -> S4 multi-verify
      -> S5 gate -> S6 evidence+repro -> S7 FP/FN -> S8 reachability
      -> S9 human final
    """

    def __init__(self, target: Target):
        self.target = target
        self.gates: List[GateResult] = []
        self.graph_nodes: List[str] = []
        self.graph_edges: List[str] = []

    def s1_fix_input(self) -> GateResult:
        if not self.target.input_hash:
            return GateResult(
                "S1", Verdict.HOLD,
                "Input has no hash / no fixed version. Cannot verify.",
                "HOLD - input not fixed",
            )
        if self.target.source_urls:
            expected = compute_input_hash(self.target.source_urls, self.target.collected_at)
            if self.target.input_hash != expected:
                return GateResult(
                    "S1", Verdict.HOLD,
                    f"Hash mismatch (expected {expected[:12]}..., got {self.target.input_hash[:12]}...). Fabricated hash blocked.",
                    "HOLD - hash not verified against source URLs",
                )
            return GateResult(
                "S1", Verdict.PASS,
                f"Input fixed & verified: {self.target.input_id} / sha256({len(self.target.source_urls)} URLs + ts) = {self.target.input_hash[:12]}...",
            )
        return GateResult(
            "S1", Verdict.PASS,
            f"Input fixed: {self.target.input_id} / hash {self.target.input_hash[:12]}...",
        )

    def s2_build_graph(self) -> GateResult:
        if not self.target.findings:
            return GateResult("S2", Verdict.HOLD, "No findings, no graph.")
        self.graph_nodes = [f.id for f in self.target.findings]
        ev_edges: List[str] = []
        rel_edges: List[str] = []
        for f in self.target.findings:
            ev_edges.append(f"{f.id} -> evidence({len(f.evidence)})")
        for i in range(len(self.target.findings)):
            for j in range(i + 1, len(self.target.findings)):
                fi, fj = self.target.findings[i], self.target.findings[j]
                shared_ev = set(fi.evidence) & set(fj.evidence)
                if shared_ev:
                    rel_edges.append(f"{fi.id} <-> {fj.id} (shared_evidence={len(shared_ev)})")
        self.graph_edges = ev_edges + rel_edges
        self.graph_edge_breakdown = {"claim_to_evidence": len(ev_edges), "claim_to_claim": len(rel_edges)}
        return GateResult(
            "S2", Verdict.PASS,
            f"Graph built: {len(self.graph_nodes)} nodes, {len(self.graph_edges)} edges (주장→증거 {len(ev_edges)}개 + 주장↔주장 공유증거 {len(rel_edges)}개)",
        )

    def s3_inject_rules(self) -> GateResult:
        if not self.target.rules:
            return GateResult(
                "S3", Verdict.WARN,
                "No external rules injected. Model-only judgement.",
                "WARN - no rules injected (model-only)",
            )
        return GateResult(
            "S3", Verdict.PASS,
            f"{len(self.target.rules)} external rules injected: {', '.join(self.target.rules)}",
        )

    def s4_multi_verify(self) -> GateResult:
        with_notes = [f for f in self.target.findings if f.adversarial_notes]
        if not with_notes:
            return GateResult(
                "S4", Verdict.HOLD,
                "No adversarial review. Single judgement only.",
                "HOLD - no Devil's Advocate",
            )
        return GateResult(
            "S4", Verdict.PASS,
            f"Adversarial review on {len(with_notes)}/{len(self.target.findings)} findings",
        )

    def s5_gate(self) -> GateResult:
        holds = [g for g in self.gates if g.verdict == Verdict.HOLD]
        if holds:
            return GateResult("S5", Verdict.HOLD, f"Blocked by prior HOLD: {[g.gate_id for g in holds]}")
        return GateResult("S5", Verdict.PASS, "All prior gates passed / warned. Sequencing enforced.")

    def s6_evidence_repro(self) -> GateResult:
        no_evidence = [f.id for f in self.target.findings if not f.evidence]
        if no_evidence:
            return GateResult("S6", Verdict.HOLD, f"Findings without evidence: {no_evidence}", "HOLD - no evidence")
        single_source = [f.id for f in self.target.findings if len(set(f.evidence)) == 1]
        if single_source:
            return GateResult(
                "S6", Verdict.WARN,
                f"Single-source dependency on {single_source} (교차 대조 필요 — 독립 출처 2곳 이상 권장)",
                f"WARN - single-source dependency on {single_source}",
            )
        return GateResult(
            "S6", Verdict.PASS,
            f"All {len(self.target.findings)} findings backed by 2+ independent sources",
        )

    def s7_fp_fn(self, denominator_gate_results: Dict[str, GateResult]) -> GateResult:
        applicable = {k: v for k, v in denominator_gate_results.items() if v.verdict != Verdict.NA}
        holds = [k for k, v in applicable.items() if v.verdict == Verdict.HOLD]
        if applicable and len(holds) == len(applicable):
            return GateResult("S7", Verdict.HOLD, "Cannot split FP/FN: all applicable denominators HOLD")
        return GateResult(
            "S7", Verdict.PASS,
            f"FP/FN split checked (applicable={len(applicable)}, N/A={len(denominator_gate_results) - len(applicable)})",
        )

    def s8_reachability(self) -> GateResult:
        unknown = [f.id for f in self.target.findings if f.reachable is None]
        if unknown:
            return GateResult(
                "S8", Verdict.WARN,
                f"Reachability unknown for: {unknown}",
                f"WARN - reachability unknown for {unknown} (show with caveat)",
            )
        return GateResult("S8", Verdict.PASS, "Reachability checked for all findings")

    def s9_human_final(self) -> GateResult:
        return GateResult(
            "S9", Verdict.WARN,
            "Single run is not complete. Human must validate.",
            "HUMAN_REVIEW_REQUIRED - do not auto-publish / auto-merge",
        )

    def denominator_gate(self, f: Finding) -> GateResult:
        """규칙: %/비율/N건 중 M건/N in M 주장이 아니면 N/A (S6 증거 게이트로 넘김). N을 지어내지 않는다."""
        has_ratio = bool(RATIO_STATEMENT_RE.search(f.statement or ""))
        if not has_ratio:
            return GateResult(
                f"DENOM:{f.id}", Verdict.NA,
                "N/A - %/비율 주장이 아님. 분모 게이트 대상 제외 -> S6 증거 게이트로 검증",
                "N/A (%·비율 주장 아님 -> S6 증거 게이트 대상)",
            )
        if f.n is not None:
            return GateResult(f"DENOM:{f.id}", Verdict.PASS, f"N={f.n}, denominator={f.denominator}")
        if f.denominator:
            return GateResult(
                f"DENOM:{f.id}", Verdict.WARN,
                f"N undisclosed, denominator={f.denominator}. Original did not disclose N.",
                f"{f.statement} (N 미공개, {f.denominator}) - 원문이 N을 밝히지 않음",
            )
        return GateResult(
            f"DENOM:{f.id}", Verdict.HOLD,
            "No N, no denominator. What is this % of?",
            "HOLD - denominator unknown",
        )

    def run(self) -> Dict:
        self.gates = []
        self.gates.append(self.s1_fix_input())
        self.gates.append(self.s2_build_graph())
        self.gates.append(self.s3_inject_rules())
        self.gates.append(self.s4_multi_verify())
        self.gates.append(self.s5_gate())

        denom = {f.id: self.denominator_gate(f) for f in self.target.findings}
        self.gates.append(self.s6_evidence_repro())
        self.gates.append(self.s7_fp_fn(denom))
        self.gates.append(self.s8_reachability())
        self.gates.append(self.s9_human_final())

        holds = [g for g in self.gates if g.verdict == Verdict.HOLD]
        warns = [g for g in self.gates if g.verdict == Verdict.WARN]
        passes = [g for g in self.gates if g.verdict == Verdict.PASS]

        if holds:
            overall = Verdict.HOLD
        elif warns:
            overall = Verdict.WARN
        else:
            overall = Verdict.PASS

        return {
            "target": self.target.name,
            "overall": overall.value,
            "passes": len(passes),
            "warns": len(warns),
            "holds": len(holds),
            "gates": self.gates,
            "denominators": denom,
            "graph": {
                "nodes": self.graph_nodes,
                "edges": self.graph_edges,
                "breakdown": getattr(self, "graph_edge_breakdown", {}),
            },
        }


def isomorphism_proof(result_a: Dict, result_b: Dict) -> Dict:
    rows = []
    for ga, gb in zip(result_a["gates"], result_b["gates"]):
        same_structure = ga.gate_id == gb.gate_id
        rows.append({
            "gate": ga.gate_id,
            "target_a": f"{ga.verdict.value} - {ga.reason[:140]}",
            "target_b": f"{gb.verdict.value} - {gb.reason[:140]}",
            "structure_same": same_structure,
        })
    isomorphic = sum(1 for r in rows if r["structure_same"])
    return {
        "score": f"{isomorphic}/9 gates share structure",
        "verdict": (
            "FULLY ISOMORPHIC (structure) - targets differ, workflow is SAME"
            if isomorphic == 9
            else "NOT ISOMORPHIC"
        ),
        "rows": rows,
        "note": "Isomorphism is about WORKFLOW structure, not about verdicts. Verdicts differ because implementation differs.",
    }


def demo():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    nightfalcon = Target(
        name="NightFalcon / code verification",
        input_id="commit abc123",
        input_hash="8c43fa2b" + "0" * 56,
        rules=["authorization rules", "excessive permission policy", "business workflow rule"],
        findings=[
            Finding(
                id="F1",
                statement="87% of closed findings were real and fixed",
                evidence=["Intuit blog", "OpenAI story"],
                denominator="closed findings",
                n=None,
                reachable=True,
                adversarial_notes=["Devil's Advocate: is it reachable? yes"],
            ),
            Finding(
                id="F2",
                statement="Missing authorization check on reimbursement edit",
                evidence=["code path", "PoC"],
                denominator="closed findings",
                n=None,
                reachable=True,
                adversarial_notes=["Devil's Advocate: gateway may block? checked"],
            ),
        ],
    )

    newsbot = Target(
        name="NewsBot / news verification",
        input_id="NEWS-20261206_081045",
        input_hash="8c43fa2b" + "1" * 56,
        rules=["denominator rule", "original-text rule"],
        findings=[
            Finding(
                id="C1",
                statement="87% of closed findings were real and fixed",
                evidence=["Intuit blog quote"],
                denominator="closed findings",
                n=None,
                reachable=None,
                adversarial_notes=[],
            ),
            Finding(
                id="C2",
                statement="30% authorization gaps",
                evidence=["OpenAI story"],
                denominator="closed findings",
                n=None,
                reachable=None,
                adversarial_notes=[],
            ),
        ],
    )

    ra = AbstractVerificationHarness(nightfalcon).run()
    rb = AbstractVerificationHarness(newsbot).run()
    proof = isomorphism_proof(ra, rb)
    print(f"[{ra['target']}] overall={ra['overall']} PASS={ra['passes']} WARN={ra['warns']} HOLD={ra['holds']}")
    print(f"[{rb['target']}] overall={rb['overall']} PASS={rb['passes']} WARN={rb['warns']} HOLD={rb['holds']}")
    print(f"ISOMORPHISM: {proof['score']} -> {proof['verdict']}")
    return {"nightfalcon": ra, "newsbot": rb, "proof": proof}


if __name__ == "__main__":
    demo()
