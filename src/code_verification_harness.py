"""Code Verification Harness - 코드를 제대로 짜는 것을 검증하는 워크플로우
================================================================
설계: 린터/포매터 = 게이트, not 권장. S1~S9 + per-claim + freeze + 1개씩.

Gates:
 S1 Input 고정: 파일 hash 고정, 바뀌면 재검증
 S2 그래프: 함수/호출 그래프
 S3 외부 규칙: 린터 규칙 (S3에 주입, 하드코딩 아님)
 S4 악마의 변호사: 린터 통과해도, 논리 반론 1개 필수
 S5 순서: fmt -> lint -> type -> test, 순서 강제
 S6 증거: 각 claim은 2+ 증거 (린터 통과 + 테스트 통과)
 S7 FP/FN: 린터가 놓친 것 (FN) / 잘못 잡은 것 (FP) 분리
 S8 도달 가능성: 실제로 돌아가? (실행해봄)
 S9 인간 최종: 사람이 승인해야 배포

Human + LLM both:
  Human: 포매터 자동 수정, 린터가 틀린 곳 알려줌, 순서 하네스가 정해줌 -> 편함
  LLM:   게이트 안 통과하면 HOLD, 반론 없이 못 넘어감, 얼린 코드 다시 못 건드림 -> 묶임
"""
import ast
import hashlib
import sys
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def h(s: str) -> str:
    return hashlib.sha256((s or "").encode("utf-8")).hexdigest()[:12]


# --- S2: 함수/호출 그래프 추출기 ---
def build_call_graph(src: str) -> Dict[str, List[str]]:
    """AST에서 함수 정의와 내부 호출 대상을 추출해 S2 호출 그래프를 만든다."""
    try:
        tree = ast.parse(src)
    except SyntaxError:
        return {}
    graph: Dict[str, List[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            calls: List[str] = []
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    if isinstance(sub.func, ast.Name):
                        calls.append(sub.func.id)
                    elif isinstance(sub.func, ast.Attribute):
                        calls.append(sub.func.attr)
            graph[node.name] = sorted(set(calls))
    return graph


# --- S3: 외부 규칙 (린터 규칙을 여기에 주입, 하드코딩 아님) ---
@dataclass
class LintRule:
    id: str
    desc: str
    severity: str  # ERROR / WARN
    check: Callable[[ast.AST, str], List[str]]


def rule_no_unused(tree: ast.AST, src: str) -> List[str]:
    # 간단: 할당 후 사용 안 된 변수 (AST 기반, 완전하지 않음 -> S7에서 FN 명시)
    assigned = {
        n.targets[0].id
        for n in ast.walk(tree)
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name)
    }
    used = {
        n.id
        for n in ast.walk(tree)
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)
    }
    return [f"unused var: {v}" for v in sorted(assigned - used)]


def rule_no_bare_except(tree: ast.AST, src: str) -> List[str]:
    return [
        f"bare except line {n.lineno}"
        for n in ast.walk(tree)
        if isinstance(n, ast.ExceptHandler) and n.type is None
    ]


def rule_no_print_in_lib(tree: ast.AST, src: str) -> List[str]:
    return [
        f"print() in lib line {n.lineno} - use logging"
        for n in ast.walk(tree)
        if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "print"
    ]


def rule_long_function(tree: ast.AST, src: str) -> List[str]:
    out: List[str] = []
    for n in ast.walk(tree):
        if isinstance(n, ast.FunctionDef) and n.end_lineno and (n.end_lineno - n.lineno) > 30:
            out.append(f"long function {n.name} {n.end_lineno - n.lineno} lines >30 - split")
    return out


DEFAULT_RULES: List[LintRule] = [
    LintRule("L1", "unused var", "ERROR", rule_no_unused),
    LintRule("L2", "bare except", "ERROR", rule_no_bare_except),
    LintRule("L3", "print in lib", "WARN", rule_no_print_in_lib),
    LintRule("L4", "long function >30", "WARN", rule_long_function),
]


# --- Per-claim: 1개 함수 = 1개 claim ---
@dataclass
class CodeClaim:
    id: str
    func_name: str
    code: str
    prev_hash: str = ""
    prev_verdict: str = ""
    s4_note: str = ""  # 악마의 변호사: 구체적 위험 1개 필수

    @property
    def text_hash(self) -> str:
        return h(self.code)

    def is_frozen(self) -> bool:
        return bool(
            self.prev_hash
            and self.prev_hash == self.text_hash
            and self.prev_verdict in ("PASS", "WARN")
        )


@dataclass
class HarnessResult:
    claim_id: str
    func_name: str
    text_hash: str
    verdict: str
    reasons: List[str]
    frozen: bool
    call_graph: Dict[str, List[str]]


class CodeHarness:
    def __init__(self, rules: Optional[List[LintRule]] = None):
        self.rules = rules if rules is not None else list(DEFAULT_RULES)
        self.frozen: Dict[str, Tuple[str, str]] = {}

    def fmt_check(self, src: str) -> List[str]:
        # 포매터 게이트: 탭 사용, trailing whitespace, 120자 초과 -> HOLD (실제론 ruff format --check)
        errs: List[str] = []
        for i, line in enumerate(src.splitlines(), 1):
            if "\t" in line:
                errs.append(f"line {i}: tab - use spaces")
            if line != line.rstrip():
                errs.append(f"line {i}: trailing whitespace")
            if len(line) > 120:
                errs.append(f"line {i}: >120 chars")
        return errs

    def lint(self, src: str) -> List[str]:
        try:
            tree = ast.parse(src)
        except SyntaxError as e:
            return [f"SyntaxError line {e.lineno}: {e.msg}"]
        errs: List[str] = []
        for r in self.rules:
            for msg in r.check(tree, src):
                errs.append(f"[{r.id} {r.severity}] {msg}")
        return errs

    def run_tests(self, src: str, tests: List[str]) -> List[str]:
        # S8: 실제로 돌아가? - 테스트 코드를 실행해봄
        errs: List[str] = []
        ns: Dict[str, object] = {}
        try:
            exec(src, ns)
        except Exception as e:
            return [f"exec failed: {e}"]
        for t in tests:
            try:
                exec(t, ns)
            except Exception as e:
                errs.append(f"test failed: {t} -> {type(e).__name__}: {e}")
        return errs

    def verify_one(self, claim: CodeClaim, tests: Optional[List[str]] = None) -> HarnessResult:
        tests = tests or []
        cgraph = build_call_graph(claim.code)
        # S1: hash 고정 / Frozen: copy-paste, 재검증 안 함
        if claim.is_frozen():
            return HarnessResult(
                claim.id,
                claim.func_name,
                claim.text_hash,
                "PASS" if claim.prev_verdict == "PASS" else "WARN",
                [f"FROZEN copy-paste hash {claim.text_hash} (재검증 생략)"],
                True,
                cgraph,
            )
        reasons: List[str] = [f"S1 hash: {claim.text_hash}", f"S2 call_graph: {cgraph}"]
        # S5 순서: fmt -> lint -> S4 -> test, 순서 강제
        fmt = self.fmt_check(claim.code)
        if fmt:
            reasons.append(f"S5 fmt HOLD: {fmt}")
            return HarnessResult(claim.id, claim.func_name, claim.text_hash, "HOLD", reasons, False, cgraph)
        lint = self.lint(claim.code)
        errs = [x for x in lint if "ERROR" in x or "SyntaxError" in x]
        warns = [x for x in lint if "WARN" in x]
        if errs:
            reasons.append(f"S3 lint HOLD: {errs}")
            return HarnessResult(claim.id, claim.func_name, claim.text_hash, "HOLD", reasons, False, cgraph)
        if warns:
            reasons.append(f"S3 lint WARN: {warns}")
        # S4: 반론 필수 - '확인해 봐' 금지, 구체적 위험 1개
        if (
            not claim.s4_note
            or len(claim.s4_note.strip()) < 10
            or ("확인해" in claim.s4_note and "뭐가" not in claim.s4_note)
        ):
            reasons.append("S4 HOLD: 반론이 generic - 구체적 위험 1개를 적어 (예: N=0일 때, 빈 리스트일 때)")
            return HarnessResult(claim.id, claim.func_name, claim.text_hash, "HOLD", reasons, False, cgraph)
        # S6/S8: 증거 2+ (lint 통과 + test 통과)
        t = self.run_tests(claim.code, tests)
        if t:
            reasons.append(f"S8 test HOLD: {t}")
            return HarnessResult(claim.id, claim.func_name, claim.text_hash, "HOLD", reasons, False, cgraph)
        # S7: FP/FN 명시 - 이 하네스는 AST 기반이라 FN이 있다
        reasons.append("S7 FN note: AST 린터는 동적 호출/데코레이터/타입 불일치를 놓칠 수 있음 - 수동 리뷰 필요")
        reasons.append(f"S4: {claim.s4_note}")
        reasons.append(f"S6: lint PASS + test PASS ({len(tests)}건 실행 통과 -> 증거 2+)")
        v = "WARN" if warns else "PASS"
        self.frozen[claim.id] = (claim.text_hash, v)
        return HarnessResult(claim.id, claim.func_name, claim.text_hash, v, reasons, False, cgraph)

    def run_all(self, claims: List[CodeClaim], tests_map: Dict[str, List[str]], verbose: bool = True) -> List[HarnessResult]:
        if verbose:
            print("=" * 70)
            print("CODE VERIFICATION HARNESS - 1개 함수씩, 순서 fmt->lint->S4->test")
            print("=" * 70)
        results: List[HarnessResult] = []
        for c in claims:
            r = self.verify_one(c, tests_map.get(c.id, []))
            results.append(r)
            if verbose:
                print(f"\n[{c.id} {c.func_name}] {r.verdict} frozen={r.frozen}")
                for x in r.reasons:
                    print(f"  - {x}")
        holds = [r for r in results if r.verdict == "HOLD"]
        if verbose:
            print(f"\nOVERALL: {'HOLD' if holds else 'WARN/PASS'} - HOLD 있으면 배포 금지, S9 인간 승인 필요")
        return results


def demo() -> None:
    harness = CodeHarness()
    # Bad: bare except + unused + print + trailing ws
    bad = CodeClaim(
        id="C1",
        func_name="divide",
        code=(
            "def divide(a, b):\n"
            "    tmp = 999\n"
            "    try:\n"
            "        return a / b\n"
            "    except:\n"
            "        print('err')\n"
            "        return 0 \n"
        ),
        s4_note="반론: b=0일 때 0을 반환하는데, 호출자가 0을 정상값으로 착각할 수 있다",
    )
    # Good: passes
    good_code = (
        "def divide_safe(a, b):\n"
        "    if b == 0:\n"
        "        raise ValueError('b must not be 0')\n"
        "    return a / b\n"
    )
    good = CodeClaim(
        id="C2",
        func_name="divide_safe",
        code=good_code,
        s4_note="반론: b가 float 0.0이거나 NaN일 때 ValueError가 안 나올 수 있다 - 호출자가 검증해야 함",
    )
    # Frozen: same code, prev PASS
    frozen = CodeClaim(
        id="C3",
        func_name="divide_safe",
        code=good_code,
        prev_hash=h(good_code),
        prev_verdict="PASS",
        s4_note="ignored - frozen",
    )
    tests = {
        "C1": ["assert divide(6, 3) == 2"],
        "C2": ["assert divide_safe(6, 3) == 2"],
        "C3": [],
    }
    harness.run_all([bad, good, frozen], tests)
    print("\n--- S9 Human Gate ---")
    print("[ ] fmt/lint/test 통과 확인했나?  [ ] S4 반론 읽었나?  [ ] S7 FN (놓친 것) 확인했나?  [ ] 배포 승인하나?")


if __name__ == "__main__":
    demo()
