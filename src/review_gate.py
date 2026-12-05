"""
review_gate.py - 도메인 독립 이중 게이트(규칙 게이트 + 예외 게이트) & 브랜치 워크플로우 검수 엔진
DuckDB(data/harness.duckdb)의 review_rules, review_exceptions, workflow_branches, review_results 테이블과 연동한다.

핵심 구조:
  1. THESIS  : 이 원고(또는 모듈)가 주장/수행하는 바 (한 문장)
  2. PLAN    : 도메인 체크리스트 기반 확인 항목 계획
  3. WORKERS : 파트별 독립 검수 (article: fact/number/quote/logic/language 등)
  4. GATES   : [Gate 1: 규칙 게이트] -> [Gate 2: 예외 게이트] 이중 통과
  5. CORRECT : 모델 등급별 교정 한도 (LOW=8, MID=3, HIGH=1)
  6. HUMAN   : 최종 판단은 사람이 문단/논지 단위로 수행
"""
import dataclasses
import datetime
import json
import re
from typing import Any, Dict, List, Optional, Sequence

CORRECTION_BUDGET = {
    "LOW": 8,
    "MID": 3,
    "HIGH": 1,
}

# 도메인별 체크리스트 — 구조는 동일하고 체크리스트만 교체한다.
DOMAIN_CHECKLISTS: Dict[str, Dict[str, Any]] = {
    "article": {
        "thesis": "이 기사가 주장하는 논지는 무엇인가? (한 문장)",
        "workers": [
            ("fact", "사실 — 날짜, 이름, 장소가 맞는가? 1차 출처와 대조했나?"),
            ("number", "숫자 — 단위, 분모, 기준 연도가 맞는가? 순증과 총량을 구분했나?"),
            ("quote", "인용 — 누가, 언제, 어디서 한 말인가? 맥락이 잘렸나?"),
            ("logic", "논리 — 원인-결과가 맞는가? 상관관계를 인과관계로 쓴 건 아닌가?"),
            ("language", "문장 — 모호한 표현, 이중 부정, 수동태 남용이 있나?"),
        ],
        "gates": [
            "사실이 1차 출처와 안 맞으면 HOLD",
            "숫자의 분모가 안 나오면 HOLD",
            "인용 맥락이 잘렸으면 HOLD",
        ],
        "example_fail": "제목 'AI가 일자리 1,900만개 만들고 1,800만개 없앤다' — 숫자는 맞는데, 순증 +100만개를 가렸다. 논지 게이트에서 막아야 한다.",
    },
    "python": {
        "thesis": "이 함수가 하는 일은 무엇인가? (한 문장, 입력→출력)",
        "workers": [
            ("correctness", "동작 — 엣지 케이스(빈 리스트, None, 0)에서 터지나? 테스트가 있나?"),
            ("type", "타입 — 타입 힌트가 맞나? mypy가 통과하나?"),
            ("security", "보안 — SQL 인젝션, 경로 순회, 비밀키 하드코딩이 있나?"),
            ("style", "스타일 — 네이밍, 길이, 중복이 읽기 쉽게 되어 있나?"),
            ("design", "설계 — 이 함수가 한 가지 일만 하나? 부작용이 있나?"),
        ],
        "gates": [
            "테스트 없이 머지하면 HOLD",
            "보안 취약점이 있으면 HOLD",
            "함수가 두 가지 일을 하면 HOLD (분리하라)",
        ],
        "example_fail": "def get_user(id): return db.query(f'SELECT * FROM users WHERE id={id}') — 동작은 하는데 SQL 인젝션이 있다.",
    },
    "court": {
        "thesis": "이 서면이 구하는 것은 무엇인가? (청구 취지, 한 문장)",
        "workers": [
            ("fact", "사실 — 날짜, 계약, 금액이 증거와 맞는가?"),
            ("statute", "법조문 — 인용한 조문이 현행법인가? 개정됐나?"),
            ("precedent", "판례 — 인용한 판례가 뒤집혔나? 사실관계가 같은가?"),
            ("procedure", "절차 — 기한, 관할, 송달이 맞나?"),
            ("argument", "주장 — 사실→법리→결론이 이어지나? 논리적 비약이 있나?"),
        ],
        "gates": [
            "인용한 조문이 개정됐으면 HOLD",
            "판례가 뒤집혔으면 HOLD",
            "사실과 증거가 안 맞으면 HOLD",
        ],
        "example_fail": "2023년 전원합의체로 뒤집힌 2020년 판례를 인용했다 — 판례 게이트에서 막아야 한다.",
    },
    "medical_billing": {
        "thesis": "이 청구가 청구하는 것은 무엇인가? (어떤 환자에게, 어떤 시술을, 얼마를)",
        "workers": [
            ("diagnosis", "진단 — 진단 코드(ICD)가 차트와 맞는가?"),
            ("procedure", "시술 — 시술 코드(CPT)가 실제로 한 시술과 맞는가?"),
            ("medical_necessity", "의학적 필요성 — 이 시술이 이 진단에 필요했나?"),
            ("payer", "보험 — 이 보험이 이 시술을 커버하나? 사전 승인 필요했나?"),
            ("documentation", "기록 — 차트에 시술 기록이 있나? 서명이 있나?"),
        ],
        "gates": [
            "진단과 시술이 안 맞으면 HOLD",
            "의학적 필요성이 없으면 HOLD",
            "차트에 기록이 없으면 HOLD (기록 없으면, 안 한 것이다)",
        ],
        "example_fail": "CPT 99213(외래 진료)을 청구했는데 차트에는 전화 상담만 있다 — 기록 게이트에서 막아야 한다.",
    },
}


@dataclasses.dataclass
class WorkflowBranch:
    """각 브랜치는 {입력, 출력, 목적, 모델 유형}을 가지며 이웃 브랜치의 출력을 입력으로 받는다."""
    branch_id: str
    workflow_name: str
    seq: int
    name: str
    purpose: str
    input_desc: str
    output_desc: str
    model_type: str  # 'deterministic' | 'embedding' | 'llm' | 'ocr'
    domain: str = "article"


DEFAULT_NEWS_BRANCHES: List[WorkflowBranch] = [
    WorkflowBranch("B1_COLLECT", "news-harness", 1, "수집·정규화", "상관검색어 라우팅 및 코사인 유사도 5건+ 1차 출처 확보", "topic", "primary_articles(5+)", "embedding"),
    WorkflowBranch("B2_STRUCTURE", "news-harness", 2, "내용구조 판정", "주제+논거 구조 판정 및 검증 방법론 라우팅", "primary_articles", "structures+methodology", "deterministic"),
    WorkflowBranch("B3_SUMMARY_SPLIT", "news-harness", 3, "요약·주장 분해", "문건별 개별 요약 및 핵심 주장 3가지 유형 태깅", "primary_articles+structures", "top_3_claims", "llm"),
    WorkflowBranch("B4_EVIDENCE", "news-harness", 4, "백과사전·2차 증거", "용어 참조 및 방법론별 2차 독립 외부 증거 매칭", "top_3_claims+methodology", "term_refs+evidences", "deterministic"),
    WorkflowBranch("B5_VERDICT", "news-harness", 5, "결정론적 판정", "정규식 원문 대조 및 3단계 판정(승인/불충분/보류)", "top_3_claims+evidences", "ledger", "deterministic"),
    WorkflowBranch("B6_DUAL_GATE", "news-harness", 6, "이중 게이트 검수", "DuckDB 규칙 게이트 + 예외 게이트 이중 검수", "thesis+ledger+primary_articles", "review_result", "deterministic"),
    WorkflowBranch("B7_ARCHIVE", "news-harness", 7, "저장·인간 게이트", "DuckDB 적재 및 옵시디언 최종 검토 문서 생성", "pipeline_out+review_result", "duckdb+obsidian_md", "deterministic"),
]


DEFAULT_REVIEW_RULES: List[Dict[str, Any]] = [
    {
        "rule_id": "ART_R01_FACT_UNVERIFIED",
        "domain": "article",
        "worker_name": "fact",
        "rule_name": "외부 독립 출처 미확인/충돌 차단",
        "condition_type": "worker_fail",
        "pattern": "fact",
        "action": "HOLD",
        "description": "사실 주장이 1차 출처 외 독립 2차 출처와 불일치하거나 충돌하면 HOLD",
    },
    {
        "rule_id": "ART_R02_NUMBER_NO_DENOM",
        "domain": "article",
        "worker_name": "number",
        "rule_name": "수치·배수 분모/원문 미일치 차단",
        "condition_type": "worker_fail",
        "pattern": "number",
        "action": "HOLD",
        "description": "숫자·비율·배수 주장의 분모나 원문 대조가 누락·충돌하면 HOLD",
    },
    {
        "rule_id": "ART_R03_QUOTE_CONTEXT",
        "domain": "article",
        "worker_name": "quote",
        "rule_name": "인용 발언 원문 맥락 누락 차단",
        "condition_type": "worker_fail",
        "pattern": "quote",
        "action": "HOLD",
        "description": "인용 발언의 원문 출처·맥락이 확인되지 않으면 HOLD",
    },
    {
        "rule_id": "ART_R04_LOGIC_CAUSAL",
        "domain": "article",
        "worker_name": "logic",
        "rule_name": "인과 비약·제목-본문 괴리 차단",
        "condition_type": "worker_fail",
        "pattern": "logic",
        "action": "HOLD",
        "description": "상관관계를 인과관계로 단정하거나 제목-본문 괴리가 크면 HOLD",
    },
    {
        "rule_id": "ART_R05_LANG_ABSOLUTE",
        "domain": "article",
        "worker_name": "language",
        "rule_name": "과장·절대 표현·모호한 수동태 차단",
        "condition_type": "regex_text",
        "pattern": r"(무조건|100% 확실|절대적|반드시 성공|알려졌다|전해진다)",
        "action": "HOLD",
        "description": "근거 없는 절대 표현이나 출처 불명 피동 표현 감지 시 HOLD",
    },
]


DEFAULT_REVIEW_EXCEPTIONS: List[Dict[str, Any]] = [
    {
        "exception_id": "ART_E01_NET_CHANGE_TRAP",
        "domain": "article",
        "rule_id": "ART_R02_NUMBER_NO_DENOM",
        "exception_name": "순증/총량 은폐 감지 예외 게이트",
        "condition_type": "regex_hold",
        "pattern": r"(만들고.*없앤다|창출.*감소|증가.*감소)",
        "override_action": "HOLD",
        "reason": "숫자 개별 값은 맞더라도 순증(net)을 가린 논지 왜곡 의심 — 예외 게이트에서 강제 HOLD",
    },
    {
        "exception_id": "ART_E02_FORECAST_SOFTEN",
        "domain": "article",
        "rule_id": "ART_R01_FACT_UNVERIFIED",
        "exception_name": "전망/평가 주장 보류 완화 예외",
        "condition_type": "claim_type_override",
        "pattern": "전망/평가",
        "override_action": "WARN_PASS",
        "reason": "단정 사실이 아닌 전망/평가 항목은 명시적 근거 평가 태그를 유지하는 조건으로 예외 통과 허용",
    },
    {
        "exception_id": "ART_E03_PRESS_RELEASE_COPY",
        "domain": "article",
        "rule_id": "ART_R01_FACT_UNVERIFIED",
        "exception_name": "보도자료 단일 복사본 예외 차단",
        "condition_type": "regex_hold",
        "pattern": r"(보도자료에 따르면|관계자는 밝혔다)",
        "override_action": "HOLD",
        "reason": "보도자료 단순 재인용 표현 감지 — 독립 제3자 출처 확인 전 예외 게이트에서 HOLD",
    },
]


def evaluate_article_workers(
    thesis: str,
    ledger: Dict[str, Any],
    primary_articles: Sequence[Dict[str, Any]],
) -> Dict[str, Dict[str, Any]]:
    """News Harness의 ledger와 1차 문건으로부터 article 도메인 5개 워커(fact/number/quote/logic/language)를 평가한다."""
    claims = ledger.get("claims") or []
    summary_3tier = ledger.get("summary_3tier") or {}

    # 1) fact 워커
    hold_facts = [c for c in claims if c.get("status_3tier") == "hold" and c.get("claim_type") in ("사실", "인과", "수치")]
    fact_pass = len(hold_facts) == 0 and summary_3tier.get("hold", 0) == 0
    fact_reason = "모든 핵심 주장이 독립 외부 출처로 확인됨" if fact_pass else f"미확인/충돌 보류 주장 {len(hold_facts) or summary_3tier.get('hold', 0)}건 존재"

    # 2) number 워커
    num_issues = []
    for c in claims:
        for rc in c.get("regex_comparisons") or []:
            if rc.get("status") in ("CONFLICT", "NOT_FOUND"):
                num_issues.append(f"{c.get('claim_id')}:{rc.get('raw_token')}({rc.get('status')})")
    num_pass = len(num_issues) == 0
    num_reason = "숫자·날짜 정규식 대조 이상 없음" if num_pass else f"원문 미일치/충돌 수치: {', '.join(num_issues[:4])}"

    # 3) quote 워커
    quote_claims = [c for c in claims if c.get("claim_type") == "인용"]
    unverified_quotes = [c for c in quote_claims if c.get("status_3tier") != "approved"]
    quote_pass = len(unverified_quotes) == 0
    quote_reason = "인용 주장 원문 검증 이상 없음" if quote_pass else f"원문 맥락 미확인 인용 {len(unverified_quotes)}건"

    # 4) logic 워커
    gap_count = sum(1 for a in primary_articles if a.get("title_body_gap"))
    unverified_causal = [c for c in claims if c.get("claim_type") == "인과" and c.get("status_3tier") != "approved"]
    logic_pass = len(unverified_causal) == 0 and gap_count < max(1, len(primary_articles))
    logic_parts = []
    if unverified_causal:
        logic_parts.append(f"미검증 인과 주장 {len(unverified_causal)}건")
    if gap_count:
        logic_parts.append(f"제목-본문 괴리 문건 {gap_count}/{len(primary_articles)}건")
    logic_reason = "논리·인과 구조 이상 없음" if logic_pass else ", ".join(logic_parts)

    # 5) language 워커
    joined_text = " ".join([thesis] + [str(c.get("claim") or "") for c in claims])
    ambiguous_hits = re.findall(r"(무조건|100% 확실|절대적|반드시|알려졌다|전해진다)", joined_text)
    lang_pass = len(ambiguous_hits) == 0
    lang_reason = "모호·과장 표현 미검출" if lang_pass else f"과장/피동 표현 감지: {', '.join(sorted(set(ambiguous_hits)))}"

    return {
        "fact": {"pass": fact_pass, "reason": fact_reason},
        "number": {"pass": num_pass, "reason": num_reason},
        "quote": {"pass": quote_pass, "reason": quote_reason},
        "logic": {"pass": logic_pass, "reason": logic_reason},
        "language": {"pass": lang_pass, "reason": lang_reason},
    }


def review_with_dual_gates(
    thesis: str,
    domain: str,
    workers_output: Dict[str, Dict[str, Any]],
    rules: Sequence[Dict[str, Any]],
    exceptions: Sequence[Dict[str, Any]],
    context_text: str = "",
    claim_types: Sequence[str] = (),
    model_tier: str = "MID",
) -> Dict[str, Any]:
    """
    도메인 독립 이중 게이트 검수:
      - Gate 1 (규칙 게이트): 체크리스트 워커 결과 + DuckDB review_rules 평가
      - Gate 2 (예외 게이트): DuckDB review_exceptions 평가 (규칙이 못 잡는 함정 차단 또는 명시적 예외 완화)
    두 게이트를 모두 통과해야 PASS, 하나라도 막히면 HOLD.
    """
    checklist = DOMAIN_CHECKLISTS.get(domain, DOMAIN_CHECKLISTS["article"])
    worker_q_map = dict(checklist["workers"])

    # Gate 1: 규칙 게이트 (Rule Gate)
    triggered_rules: List[Dict[str, Any]] = []
    rule_holds: Dict[str, str] = {}

    for r in rules:
        if not r.get("enabled", True):
            continue
        rid = str(r.get("rule_id") or "")
        ctype = str(r.get("condition_type") or "")
        pattern = str(r.get("pattern") or "")
        wname = str(r.get("worker_name") or "")

        matched = False
        reason = ""
        if ctype == "worker_fail":
            wres = workers_output.get(pattern or wname, {})
            if wres.get("pass") is False:
                matched = True
                reason = wres.get("reason") or r.get("description") or "워커 검수 실패"
        elif ctype == "regex_text" and pattern:
            m = re.search(pattern, context_text or "")
            if m:
                matched = True
                reason = f"규칙 패턴 매칭: '{m.group(0)}' ({r.get('description', '')})"

        if matched:
            triggered_rules.append({
                "rule_id": rid,
                "worker_name": wname,
                "rule_name": r.get("rule_name", rid),
                "action": r.get("action", "HOLD"),
                "reason": reason,
            })
            if str(r.get("action", "HOLD")).upper() == "HOLD":
                q = worker_q_map.get(wname, "")
                rule_holds[rid] = f"RULE_GATE[{wname}/{rid}]: {reason}" + (f" — {q}" if q else "")

    # 규칙 목록에 없더라도 체크리스트 워커가 False이면 기본 HOLD 반영
    for wname, question in checklist["workers"]:
        wres = workers_output.get(wname, {})
        if wres.get("pass") is False and not any(tr["worker_name"] == wname for tr in triggered_rules):
            fallback_id = f"CHECKLIST_{wname.upper()}"
            rule_holds[fallback_id] = f"RULE_GATE[{wname}]: {wres.get('reason', '')} — {question}"

    rule_gate_passed = len(rule_holds) == 0

    # Gate 2: 예외 게이트 (Exception Gate)
    applied_exceptions: List[Dict[str, Any]] = []
    exception_holds: List[str] = []
    remaining_holds = dict(rule_holds)

    for ex in exceptions:
        if not ex.get("enabled", True):
            continue
        ex_id = str(ex.get("exception_id") or "")
        target_rule = str(ex.get("rule_id") or "")
        ctype = str(ex.get("condition_type") or "")
        pattern = str(ex.get("pattern") or "")
        override = str(ex.get("override_action") or "HOLD").upper()
        ex_reason = str(ex.get("reason") or "")

        ex_matched = False
        if ctype == "regex_hold" and pattern:
            if re.search(pattern, context_text or ""):
                ex_matched = True
        elif ctype == "claim_type_override" and pattern:
            if claim_types and all(ct == pattern for ct in claim_types) and target_rule in remaining_holds:
                ex_matched = True

        if ex_matched:
            applied_exceptions.append({
                "exception_id": ex_id,
                "rule_id": target_rule,
                "exception_name": ex.get("exception_name", ex_id),
                "override_action": override,
                "reason": ex_reason,
            })
            if override == "HOLD":
                exception_holds.append(f"EXCEPTION_GATE[{ex_id}]: {ex_reason}")
            elif override in ("WARN_PASS", "PASS") and target_rule in remaining_holds:
                del remaining_holds[target_rule]

    all_holds = list(remaining_holds.values()) + exception_holds
    exception_gate_passed = len(exception_holds) == 0
    final_verdict = "PASS" if (len(all_holds) == 0 and exception_gate_passed) else "HOLD"

    return {
        "thesis": thesis,
        "domain": domain,
        "workers": workers_output,
        "rule_gate_passed": rule_gate_passed,
        "exception_gate_passed": exception_gate_passed,
        "triggered_rules": triggered_rules,
        "applied_exceptions": applied_exceptions,
        "holds": all_holds,
        "verdict": final_verdict,
        "correction_budget": CORRECTION_BUDGET.get(model_tier.upper(), 3),
        "human_gate": "최종 판단은 사람이 한다. 이 결과는 규칙·예외 이중 게이트를 거친 초안이다.",
        "reviewed_at": datetime.datetime.now().isoformat(),
    }
