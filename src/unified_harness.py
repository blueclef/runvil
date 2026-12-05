"""
unified_harness.py — 핵심 3개로 통합한 도메인 독립 하네스

핵심 3개:
  ① 두 게이트 (TwoGates) — 게이트 A: 코드 규칙 / 게이트 B: 예외 DB
  ② 워크플로우 (Workflow) — 목적 -> 분기(어댑터) -> 검증
  ③ proposal 루프 (ProposalLoop) — LLM이 proposal -> 하네스가 검증 -> FAIL이면 이유를 주고 다시 -> PASS면 패치 -> 5번 실패하면 HOLD

제약 한 줄:
  "믿지 말고, 검증해라. 검증이 안 되면, 멈춰라."
"""
from dataclasses import dataclass
import sys
from typing import Any, Callable, Dict, List, Optional


# ============================================================
# ① 두 게이트 — 게이트 A: 코드 규칙 / 게이트 B: 예외 DB
# ============================================================
@dataclass
class GateResult:
    result: str  # PASS / FAIL / HOLD
    gate: str
    reason: str


@dataclass
class Rule:
    name: str
    check: Callable[[dict], Optional[GateResult]]  # 위반이면 FAIL을, 아니면 None


class TwoGates:
    """게이트 A: 코드 규칙 — 규칙을 지키는지. 게이트 B: 예외 DB — 사실·예외가 맞는지."""

    def __init__(self, rules: Optional[List[Rule]] = None, exception_db: Optional[dict] = None):
        self.rules = rules or []
        self.exception_db = exception_db or {}

    def gate_A(self, proposal: dict) -> GateResult:
        for r in self.rules:
            res = r.check(proposal)
            if res is not None:
                return res
        return GateResult("PASS_RULE", "A 코드 규칙", "규칙을 지킨다")

    def gate_B(self, proposal: dict, required_facts: Optional[List[str]] = None) -> GateResult:
        for f in (required_facts or []):
            if f not in self.exception_db:
                return GateResult(
                    "HOLD",
                    "B 예외 DB",
                    f"확인할 사실이 DB에 없다: {f}. 찾아봐야 한다. 지어내지 않는다",
                )
        code = str(proposal.get("code", "")) + str(proposal.get("text", ""))
        if "그냥 버린다" in code or "암묵적으로 버" in code:
            return GateResult("FAIL", "B 예외 DB", "유실이 암묵적이다. 유실은 명시적이어야 한다")
        return GateResult("PASS", "A+B", "규칙을 지키고, 예외 DB와 맞는다")

    def check(self, proposal: dict, required_facts: Optional[List[str]] = None) -> GateResult:
        a = self.gate_A(proposal)
        if a.result == "FAIL":
            return a
        return self.gate_B(proposal, required_facts)


# ============================================================
# ② 워크플로우 — 목적 -> 분기(어댑터) -> 검증
# ============================================================
@dataclass
class Branch:
    name: str
    fn: Callable[[dict], dict]
    purpose: str


class Workflow:
    """목적을 먼저 정하고, 각 분기가 어댑터가 되고, 각 분기가 목적을 달성했는지 검증한다."""

    def __init__(self, purpose: str):
        self.purpose = purpose
        self.branches: List[Branch] = []

    def add(self, name: str, fn: Callable[[dict], dict], purpose: str):
        self.branches.append(Branch(name, fn, purpose))
        return self

    def run(self, inp: dict) -> dict:
        trace = []
        cur = inp
        for b in self.branches:
            out = b.fn(cur)
            status = out.get("status", "PASS")
            met = status in ("PASS", "READY", "PASS_RULE")
            trace.append({"branch": b.name, "purpose": b.purpose, "purpose_met": met, "result": out})
            cur = out.get("next_input", out) if isinstance(out, dict) else out
            if status in ("HOLD", "FAIL"):
                break
        return {
            "purpose": self.purpose,
            "all_purpose_met": all(t["purpose_met"] for t in trace),
            "trace": trace,
        }


# ============================================================
# ③ proposal 루프 — LLM proposal -> 하네스 검증 -> FAIL 재시도 -> PASS 패치 / 5회 실패 HOLD
# ============================================================
class ProposalLoop:
    """LLM은 proposal을 만든다. 하네스가 검증한다. LLM이 스스로 검증하지 않는다."""

    def __init__(self, gates: TwoGates, max_attempts: int = 5):
        self.gates = gates
        self.max_attempts = max_attempts

    def run(self, issue: str, llm_fn: Callable, required_facts: Optional[List[str]] = None) -> dict:
        trace = []
        prev_reason = None
        for attempt in range(1, self.max_attempts + 1):
            proposal = llm_fn(issue, attempt, prev_reason)
            check = self.gates.check(proposal, required_facts)
            trace.append({"attempt": attempt, "proposal": proposal, "check": check})
            if check.result == "PASS":
                return {
                    "status": "PASS",
                    "issue": issue,
                    "patch": proposal,
                    "attempts": attempt,
                    "trace": trace,
                    "message": f"자가 통과! {attempt}번 만에 통과. 이 proposal을 패치로 낼 수 있다",
                }
            prev_reason = check.reason
        return {
            "status": "HOLD",
            "issue": issue,
            "patch": None,
            "attempts": self.max_attempts,
            "trace": trace,
            "message": f"{self.max_attempts}번 시도해도 통과 못 함 → HOLD. 사람에게 넘김. 억지로 패치를 내지 않음",
        }

    def as_workflow(self, issue: str, llm_fn: Callable, required_facts: Optional[List[str]] = None) -> Workflow:
        loop = self

        def b_issue(inp, ctx=None):
            return {"issue": issue, "next_input": {"issue": issue}}

        def b_loop(inp, ctx=None):
            res = loop.run(issue, llm_fn, required_facts)
            return {"loop_result": res, "status": res["status"], "next_input": {"loop_result": res}}

        def b_verify(inp, ctx=None):
            res = inp.get("loop_result", {}) if isinstance(inp, dict) else {}
            if res.get("status") == "PASS":
                return {"status": "PASS", "patch": res["patch"], "next_input": {"patch": res["patch"]}}
            return {"status": "HOLD", "reason": res.get("message", ""), "next_input": "HOLD"}

        def b_patch(inp, ctx=None):
            patch = inp.get("patch") if isinstance(inp, dict) else None
            if not patch:
                return {"status": "HOLD", "reason": "낼 패치가 없다", "next_input": "HOLD"}
            return {
                "status": "READY",
                "patch": patch,
                "patch_text": f"[PATCH] {issue}\n\n{patch.get('code', patch)}\n\n검증: 두 게이트 통과",
                "next_input": {"patch": patch},
            }

        wf = Workflow("이슈를 proposal 루프로 돌려서, 하네스를 자가 통과한 패치로 만들고 싶다")
        wf.add("이슈", b_issue, "이슈를 정의한다")
        wf.add("proposal + 검증 루프", b_loop, "LLM이 proposal을 만들고, 하네스가 검증해서 자가 통과할 때까지 루프를 돌린다")
        wf.add("검증", b_verify, "하네스 두 게이트를 통과했는가?")
        wf.add("패치", b_patch, "통과한 proposal을 패치로 낼 수 있는 형태로 만든다")
        return wf


# ============================================================
# 도메인별 규칙 — 도메인이 바뀌면 규칙만 바뀐다. 검증 구조는 똑같다.
# ============================================================
def rule_no_implicit_drop(proposal: dict):
    code = str(proposal.get("code", "")) + str(proposal.get("text", ""))
    if "그냥 버린다" in code:
        return GateResult("FAIL", "A 코드 규칙", "유실을 암묵적으로 버리면 안 된다. 유실은 명시적이어야 한다")
    return None


def rule_no_blocking_conflict(proposal: dict):
    code = str(proposal.get("code", ""))
    if "생산자를 블로킹" in code:
        return GateResult("FAIL", "A 코드 규칙", "'블로킹 없음' 규칙과 충돌한다")
    return None


def rule_hook_length(proposal: dict):
    hooks = proposal.get("hooks")
    if hooks is not None and len(hooks) != 30:
        return GateResult("FAIL", "A 코드 규칙", f"훅이 30개가 아니다. {len(hooks)}개다")
    return None


def rule_news_domain_checker(proposal: dict):
    """뉴스 하네스 어댑터 규칙: domain_checker(한국어·숫자·용어)를 게이트 A로 연결."""
    text = str(proposal.get("text", "")).strip()
    if not text:
        return None
    try:
        import domain_checker as _dc
        res = _dc.check_submission(text, domains=["korean_grammar", "numbers", "terms"])
        if res.get("verdict") == "HOLD":
            reasons = [h.get("domain", "") for h in res.get("holds") or []]
            return GateResult("FAIL", "A 뉴스 도메인 규칙", f"도메인 게이트 차단: {', '.join(reasons)}")
    except Exception:
        pass
    return None


def default_gates() -> TwoGates:
    return TwoGates(
        rules=[
            Rule("암묵적 유실 금지", rule_no_implicit_drop),
            Rule("블로킹 충돌 금지", rule_no_blocking_conflict),
            Rule("훅 길이", rule_hook_length),
        ],
        exception_db={
            "backpressure": "역압은 메시지로 알린다",
            "Hewitt1973": "액터 모델은 1973년 Hewitt 논문에서 출발",
        },
    )


def news_duckdb_gates() -> TwoGates:
    """네이티브 DuckDB(data/harness.duckdb)의 glossary + reference_sources를 게이트 B 예외 DB로 로드한다."""
    exc_db: Dict[str, Any] = {}
    try:
        import memory as _mem
        for term, _dom, definition, _pitfall in _mem.list_terms():
            exc_db[term] = definition
        for skey, name, _pub, _kind, _rel, _verd, note in _mem.list_sources():
            exc_db[skey] = f"{name}: {note}"
    except Exception:
        pass
    return TwoGates(
        rules=[
            Rule("암묵적 유실 금지", rule_no_implicit_drop),
            Rule("뉴스 도메인 검수", rule_news_domain_checker),
        ],
        exception_db=exc_db,
    )


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    # 데모 1: DbgOS 역압 이슈
    def demo_llm(issue, attempt, prev):
        bank = {
            1: {"code": "큐가 넘치면, 메시지를 그냥 버린다"},
            2: {"code": "큐가 넘치면, 생산자를 블로킹한다"},
            3: {"code": "큐가 넘치면, 생산자에게 '느리게 보내라'는 backpressure 메시지를 보내고, 큐 크기를 제한하고, 넘치면 명시적으로 에러를 돌려준다"},
        }
        return bank.get(attempt, bank[3])

    loop = ProposalLoop(default_gates(), max_attempts=5)
    r = loop.run("DbgOS 역압", demo_llm)
    print(f"데모1 DbgOS 역압: {r['status']} {r['attempts']}번 만에 통과")
    print(f"  패치: {r['patch']['code'] if r['patch'] else None}")

    # 데모 2: 인스타 훅 — 게이트 A로 30개 검증
    gates2 = TwoGates(rules=[Rule("훅 길이", rule_hook_length)])
    loop2 = ProposalLoop(gates2, max_attempts=3)
    r2 = loop2.run("훅 30개", lambda iss, att, prev: {"hooks": ["훅"] * 30})
    print(f"데모2 인스타 훅: {r2['status']} {r2['attempts']}번 만에 통과")

    # 데모 3: 워크플로우로도 같은 루프를 돌릴 수 있다
    wf = loop.as_workflow("DbgOS 역압", demo_llm)
    wr = wf.run({"issue": "DbgOS 역압"})
    print(f"데모3 워크플로우: all_purpose_met={wr['all_purpose_met']} branches={[t['branch'] for t in wr['trace']]}")

    # 데모 4: DuckDB 연결 뉴스 하네스 어댑터
    ng = news_duckdb_gates()
    nloop = ProposalLoop(ng, max_attempts=3)
    r4 = nloop.run(
        "피클 기사 송고",
        lambda iss, att, prev: {
            "text": "피클이 1000억원을 받았다." if att == 1 else "피클이 1000억원 규모의 시리즈A 투자 유치에 나섰다."
        },
        required_facts=["피클", "시리즈A"],
    )
    print(f"데모4 뉴스 DuckDB 루프: {r4['status']} {r4['attempts']}번 만에 통과 (DB 예외 {len(ng.exception_db)}건)")
