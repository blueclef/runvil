"""
gate_handler.py - {규칙, 예외} 게이트 + 핸들러 파이프라인 (Validate-and-Fix 루프)

외부 라이선스(Guardrails AI, Instructor, NeMo Guardrails, LLM Guard)의 구조만 차용하고
외부 코드를 import하지 않는 순수 파이썬 어댑터.
- 생성 중 토큰 마스킹이 아닌 생성 후 검수(의미/사실 오류 차단)
- 고칠 수 있는 것(별칭 → 원본 표기 통일)만 교정하고, 고칠 수 없는 것(출처 없는 사실·분모 없는 숫자)은
  환각 방지를 위해 즉시 HOLD로 멈춘다.
"""
from dataclasses import dataclass
import pathlib
import re
from typing import Any, Dict, List, Optional

DEFAULT_TERM_ALIASES: Dict[str, str] = {
    "앤스로픽": "Anthropic",
    "앤트로픽": "Anthropic",
    "앤쓰로픽": "Anthropic",
    "스페이스X": "SpaceX",
    "스페이스엑스": "SpaceX",
    "오픈에이아이": "OpenAI",
    "챗지피티": "ChatGPT",
}


@dataclass
class GateResult:
    verdict: str  # PASS, PASS_ALIAS, HOLD_INSUFFICIENT, HOLD, BLOCKED_NO_CONTEXT
    canonical: str = ""
    note: str = ""
    fixed: str = ""  # 핸들러가 고친 결과. 비어 있으면 고치지 않았다.


def _builtin_number_check(
    text: str,
    domain: str = "ECON",
    number_defs: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """DuckDB number_defs 사전 + 결정론적 숫자·배율·분모 가드."""
    t = text or ""
    matched_defs: List[Dict[str, Any]] = []
    for nd in (number_defs or []):
        pat = (nd.get("pattern") or "").strip()
        if not pat:
            continue
        try:
            if re.search(pat, t, re.IGNORECASE):
                matched_defs.append({
                    "def_key": nd.get("def_key"),
                    "definition": nd.get("definition"),
                    "denominator": nd.get("denominator"),
                    "timebase": nd.get("timebase"),
                    "pitfall": nd.get("pitfall"),
                })
        except re.error:
            continue

    bare_mult = re.findall(r"(?<!\S)\d+(?:\.\d+)?배(?!\s*(?:이상|이하|기준|대비))", t)
    has_baseline = any(k in t for k in ("대비", "기준", "전년", "기존", "벤치마크", "분모"))
    if bare_mult and not has_baseline:
        return {
            "gate": "HOLD_INSUFFICIENT",
            "note": f"기준/분모 없는 배수 표현({', '.join(bare_mult)})",
            "matched_defs": matched_defs,
        }
    return {
        "gate": "OK",
        "note": f"숫자/단위 게이트 통과 (number_defs 매칭 {len(matched_defs)}건)",
        "matched_defs": matched_defs,
    }


def _builtin_domain_check(
    text: str,
    aliases: Dict[str, str],
    rules: Optional[List[Dict[str, Any]]] = None,
    exceptions: Optional[List[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """외부 domain_checker 모듈이 없을 때 동작하는 DuckDB 규칙+예외+별칭 스캐너."""
    t = text or ""
    # 1) 별칭 미통일 감지 (고칠 수 있는 항목 -> PASS_ALIAS가 아닌 FIX_NEEDED로 유도)
    found_aliases = [w for w in aliases if w in t]
    if found_aliases:
        return {"verdict": "HOLD_ALIAS", "note": f"별칭 통일 필요: {', '.join(found_aliases)}"}

    # 2) 한국어 문법 결정론적 게이트 (korean_grammar)
    try:
        import korean_grammar as _kg
        kg_res = _kg.correct(t)
        if kg_res.get("verdict") != "PASS":
            viol = ", ".join(v["rule"] for v in kg_res["gate1"]["violations"])
            return {"verdict": kg_res["verdict"], "note": f"한국어 문법 게이트 차단: {viol}"}
    except Exception:
        pass

    # 3) DuckDB regex 규칙 / 예외 차단 패턴 검사
    for r in (rules or []):
        if r.get("enabled", True) and r.get("condition_type") == "regex_text" and r.get("pattern"):
            if re.search(r["pattern"], t):
                return {"verdict": "HOLD", "note": f"규칙 차단({r.get('rule_id')}): {r.get('description', '')}"}
    for ex in (exceptions or []):
        if ex.get("enabled", True) and ex.get("condition_type") == "regex_hold" and ex.get("pattern"):
            if re.search(ex["pattern"], t):
                return {"verdict": "HOLD", "note": f"예외 게이트 차단({ex.get('exception_id')}): {ex.get('reason', '')}"}
    return {"verdict": "PASS", "note": "도메인 규칙·예외 스캐너 통과"}


def run_gate_pipeline(
    text: str,
    domain: str = "ECON",
    max_fix: int = 3,
    db_path: Optional[pathlib.Path] = None,
) -> Dict[str, Any]:
    """
    파싱 → 검수 → 고치기 → 다시 검수 (validate-and-fix 루프).
    max_fix: 최대 교정 횟수. 고칠 수 있는 항목이 없으면 환각 방지를 위해 즉시 HOLD로 중단한다.
    """
    import duckdb_saver

    aliases = duckdb_saver.load_term_aliases(db_path)
    rules = duckdb_saver.load_review_rules("article", db_path)
    exceptions = duckdb_saver.load_review_exceptions("article", db_path)
    number_defs = duckdb_saver.load_number_defs(db_path=db_path)

    # 선택적 외부 모듈(사용자가 추후 업로드 시 자동 연동)
    num_mod = None
    dom_mod = None
    mem_mod = None
    try:
        import number_interpreter as num_mod  # type: ignore
    except Exception:
        pass
    try:
        import domain_checker as dom_mod  # type: ignore
    except Exception:
        pass
    try:
        import memory as mem_mod  # type: ignore
    except Exception:
        pass

    fixes: List[str] = []
    current = text or ""

    for attempt in range(max_fix + 1):
        # 1. 파싱 + 검수: 숫자 게이트 + 도메인 스캐너
        if num_mod is not None:
            num = num_mod.interpret(current, domain=domain)
        else:
            num = _builtin_number_check(current, domain=domain, number_defs=number_defs)

        if dom_mod is not None:
            dom = dom_mod.check_submission(current, domains=["korean_grammar", "numbers", "terms"])
        else:
            dom = _builtin_domain_check(current, aliases=aliases, rules=rules, exceptions=exceptions)
        dom_verdict = dom.get("verdict")

        # 2. 판정: 둘 다 통과해야 PASS. 하나라도 안 되면 핸들러로 이동.
        if num.get("gate") == "OK" and dom_verdict in ("PASS", "PASS_ALIAS"):
            return {
                "verdict": "PASS",
                "attempts": attempt,
                "fixes": fixes,
                "text": current,
                "note": "규칙 + 예외 게이트를 둘 다 통과했다. 송고 가능.",
            }

        # 3. 핸들러: 고칠 수 있는 것(별칭 통일)만 고친다. 고칠 수 없는 건 HOLD.
        fixed = current
        for word, default_canon in aliases.items():
            if word in fixed:
                canon = mem_mod.canonical_of(word) if (mem_mod and hasattr(mem_mod, "canonical_of")) else default_canon
                if canon and canon != word:
                    fixed = fixed.replace(word, canon)
                    fixes.append(f"별칭 {word} → 원본 {canon}으로 통일")

        if fixed == current:
            return {
                "verdict": "HOLD",
                "attempts": attempt,
                "fixes": fixes,
                "text": current,
                "note": (
                    "고칠 수 있는 게 없는데도 게이트를 못 통과했다. 모델이 더 고치면 지어내는 거다. HOLD. "
                    f"숫자 게이트: {num.get('gate')}, 도메인: {dom_verdict} ({dom.get('note', '')})"
                ),
            }
        current = fixed

    return {
        "verdict": "HOLD",
        "attempts": max_fix,
        "fixes": fixes,
        "text": current,
        "note": "고치는 횟수를 다 썼는데도 안 통과했다. HOLD.",
    }
