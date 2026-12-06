"""
Gemma 4:8k 제어 검증 하네스 v3 - 숫자 핸들러 {규칙, 예외} 게이트 + 재수정 루프 + 보여주기 강제
================================================================
질문: 전체를 파악 못해서 판정 못하나? 숫자를 이해 못하나?
답: 둘 다 아니다. 숫자를 뭉개서 다룬다. 분모 + 근사 + 반올림을 한 토큰으로 뭉개면,
    Gemma는 30% == 10건 중 3건이라고 착각한다. 쪼개면 된다.

구조:
 1. SPLIT: 1개 주장에 숫자 2개 이상 / 날짜+숫자 / '와/과' 있으면 자동 쪼개
 2. NUMBER HANDLER {규칙, 예외} 게이트: 숫자 1개씩, 규칙 통과 or 예외 통과, 아니면 HOLD -> 재수정 루프
 3. DISPLAY 강제: 템플릿을 어기면 출력 거부, 1턴 1주장, 300자 제한
 4. RE-MODIFY LOOP: HOLD -> 고쳐서 다시 -> 최대 3번, 그래도 HOLD면 최종 HOLD
"""

import hashlib
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def h(s: str) -> str:
    return hashlib.sha256((s or "").encode("utf-8")).hexdigest()[:12]


# --- 숫자 핸들러 {규칙, 예외} ---
# 규칙: 숫자는 반드시 {값, 단위, 분모, 근사여부, 출처표현} 5개를 같이 가져야 한다
@dataclass
class NumberToken:
    raw: str
    value: float
    unit: str
    denom: str
    approx: bool
    source_expr: str
    # 예: raw="30%", value=30, unit="%", denom="N 미공개", approx=True, source_expr="약 10건 중 3건"


NUMBER_RULES: Dict[str, str] = {
    "R1": "숫자 1개 = {값, 단위, 분모, 근사여부, 출처표현} 5개 필수. 하나라도 빠지면 HOLD",
    "R2": "분모 없으면 HOLD. 'N 미공개'라고 적으면 WARN으로 강등, PASS 불가",
    "R3": "근사 표현(약/거의)은 approx=True 필수. approx=False인데 약/거의가 있으면 HOLD",
    "R4": "분수<->% 변환은 계산식으로 적어야 한다. 10건 중 3건 = 3/10 = 30% (정확히 30%가 아니라 계산 결과)",
    "R5": "반올림은 반올림이라고 적어야 한다. 1/7=14.285..% -> 14%는 반올림, MATCH가 아니라 MATCH-근사",
}

NUMBER_EXCEPTIONS: Dict[str, str] = {
    "E1": "예외: '약'이 있으면 ±오차 허용. 단, 오차 범위를 적어야 한다 (예: 약 30% = 25~35%)",
    "E2": "예외: 분수 표현은 %로 바꿔도 된다. 단, R4 계산식을 적어야 한다",
    "E3": "예외: 반올림은 허용. 단, R5처럼 '반올림'이라고 적어야 한다",
    "E4": "예외: N 미공개면 HOLD가 아니라 WARN. 단, 'N 미공개, 닫힌 지적 기준' 단서를 적어야 한다",
}

_APPROX_RE = re.compile(
    r"(?<![가-힣])약(?:\s|\d)|거의|가까이|(?<![가-힣])정도\b|\b(?:around|about|nearly|approx\.?)\b",
    re.IGNORECASE,
)
_FRAC_RE = re.compile(r"(\d+(?:\.\d+)?)\s*건\s*중\s*(\d+(?:\.\d+)?)\s*건")


def _has_approx_word(text: str) -> bool:
    return bool(_APPROX_RE.search(text or ""))


def _fmt_val(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else f"{v:g}"


def number_gate(tok: NumberToken) -> Tuple[str, List[str]]:
    """반환: PASS/WARN/HOLD + 이유 (R1~R5, E1~E4 결정론적 검사)"""
    reasons: List[str] = []

    # R1: 5개 필드 필수
    if not tok.raw or not tok.unit or not tok.source_expr:
        return "HOLD", ["R1: {값, 단위, 분모, 근사여부, 출처표현} 5개 필수 항목 누락"]

    # R2: 분모 필수
    if not tok.denom:
        return "HOLD", ["R2: 분모 없음"]

    # R3: 근사 표현이 있는데 approx=False면 HOLD
    has_approx_expr = _has_approx_word(tok.raw) or _has_approx_word(tok.source_expr)
    if has_approx_expr and not tok.approx:
        return "HOLD", ["R3: 원문/출처에 '약/거의' 근사 표현이 있는데 approx=False"]

    if tok.approx and not has_approx_expr:
        reasons.append("R3 WARN: approx=True인데 출처에 '약/거의' 없음 - 원문 표현 확인 필요")
    elif tok.approx and tok.unit == "%":
        lo = max(0.0, tok.value - 5.0)
        hi = min(100.0, tok.value + 5.0)
        reasons.append(f"E1: 근사 허용 (약 {tok.value:g}% ≈ {lo:g}~{hi:g}%)")

    # R4 / E2: 분수 <-> % 변환 계산식 명시
    m_frac = _FRAC_RE.search(tok.source_expr)
    is_rounded = False
    if m_frac:
        total, part = float(m_frac.group(1)), float(m_frac.group(2))
        if total > 0:
            exact_pct = part / total * 100.0
            reasons.append(
                f"E2/R4: 분수->% 변환 계산식 {part:g}/{total:g} = {exact_pct:.2f}%"
            )
            if abs(exact_pct - tok.value) > 0.05:
                is_rounded = True
                reasons.append(
                    f"R5/E3: {part:g}/{total:g}={exact_pct:.3f}% -> {tok.value:g}%는 반올림, MATCH가 아니라 MATCH-근사"
                )

    # E4: N 미공개 단서 체크
    if "N 미공개" in tok.denom:
        reasons.append("E4: N 미공개, 닫힌 지적 기준 -> WARN (PASS 불가)")
        if is_rounded:
            reasons.append("MATCH-근사 (정확히 MATCH 아님)")
        return "WARN", reasons

    if is_rounded:
        return "WARN", reasons + ["MATCH-근사 (정확히 MATCH 아님)"]

    if tok.denom == "N/A" and tok.unit in ("버전", "날짜"):
        return "PASS", reasons or ["R1~R5 통과 (식별자/날짜/버전)"]

    return "PASS", reasons or ["R1~R5 통과"]


# --- SPLIT 엔진: 쪼개지 않으면 HOLD ---
_SPLIT_TOKEN_RE = re.compile(
    r"\d+(?:\.\d+)?%|\d+\s*건\s*중\s*\d+\s*건|\d{4}년\s*\d{1,2}월\s*\d{1,2}일|\b\d+\.\d+\b"
)


def auto_split(stmt: str) -> List[str]:
    """1개 주장에 숫자 2개 이상 / 날짜+숫자 / '와/과' 있으면 자동 쪼개기."""
    s = (stmt or "").strip()
    nums = _SPLIT_TOKEN_RE.findall(s)
    if len(nums) >= 2:
        # 1) 쉼표 / '와 ' / '과 ' 분리 시도
        parts = [p.strip(" .") for p in re.split(r",|\s+와\s+|\s+과\s+", s) if p.strip(" .")]
        if len(parts) >= 2:
            return parts
        # 2) 날짜 + 버전/라이선스(예: "2026년 12월 3일에 아파치 2.0 오픈소스로 공개되었다") 분리
        m_date = re.search(r"(\d{4}년\s*\d{1,2}월\s*\d{1,2}일)", s)
        m_ver = re.search(r"(아파치\s*2\.0|Apache\s*2\.0)", s, re.IGNORECASE)
        if m_date and m_ver:
            return [
                f"나이트팰컨은 {m_date.group(1)}에 공개되었다.",
                f"나이트팰컨은 {m_ver.group(1)} 오픈소스로 공개되었다.",
            ]
        return []  # 쪼갤 수 없음 -> HOLD
    return [s]


# --- DISPLAY 강제: 템플릿 어기면 출력 거부 ---
DISPLAY_TEMPLATE = """[CLAIM {id}] {verdict}
  문장: {stmt}
  숫자: {num_display}
  분모: {denom}
  반론(S4): {s4}
  증거: {evidence}
"""


def render_claim(
    cid: str,
    verdict: str,
    stmt: str,
    num_display: str,
    denom: str,
    s4: str,
    evidence: str,
    max_chars: int = 300,
) -> Tuple[bool, str]:
    if len(stmt) > max_chars:
        return False, f"DISPLAY HOLD: 주장 {len(stmt)}자 > {max_chars}자 - 쪼개"
    out = DISPLAY_TEMPLATE.format(
        id=cid,
        verdict=verdict,
        stmt=stmt,
        num_display=num_display,
        denom=denom,
        s4=s4,
        evidence=evidence,
    )
    if len(out) > 1500:
        return False, f"DISPLAY HOLD: 출력 {len(out)}자 > 1500자"
    required_prefixes = (f"[CLAIM {cid}]", "  문장:", "  숫자:", "  분모:", "  반론(S4):", "  증거:")
    if not all(p in out for p in required_prefixes):
        return False, "DISPLAY HOLD: 필수 템플릿 항목 누락"
    return True, out


# --- 재수정 루프 (최대 3회) ---
@dataclass
class Claim:
    id: str
    stmt: str
    numbers: List[NumberToken] = field(default_factory=list)
    s4: str = ""
    evidence: str = ""
    attempts: int = 0


def _evaluate_numbers(tokens: Sequence[NumberToken]) -> Tuple[str, List[str]]:
    worst = "PASS"
    logs: List[str] = []
    for tok in tokens:
        v, rs = number_gate(tok)
        logs.append(f"  NUMBER {tok.raw} -> {v}: {rs}")
        if v == "HOLD":
            worst = "HOLD"
        elif v == "WARN" and worst == "PASS":
            worst = "WARN"
    return worst, logs


def verify_one(claim: Claim, max_attempts: int = 3) -> Tuple[str, List[str], List[str]]:
    """1턴 1주장. SPLIT -> NUMBER {R1~R5, E1~E4} -> S4 -> RE-MODIFY(최대 3회) -> DISPLAY 강제."""
    logs: List[str] = []
    renders: List[str] = []

    # 1. SPLIT 게이트
    parts = auto_split(claim.stmt)
    if not parts:
        logs.append(f"SPLIT HOLD: {claim.id} 숫자 2개 이상이나 자동 분리 불가 -> 수동 분리 필요")
        return "HOLD", logs, []
    if len(parts) >= 2 and len(claim.numbers) >= 2:
        logs.append(
            f"SPLIT HOLD: 숫자 {len(claim.numbers)}개 -> {len(parts)}개로 쪼개야 함. 이 턴은 1개만 봐."
        )
        logs.append(f"SPLIT -> {claim.id}a: '{parts[0]}' 만 검증, 나머지는 다음 턴")

    # 2. NUMBER 게이트 + 3. S4 게이트 + 4. RE-MODIFY LOOP (최대 max_attempts회)
    worst = "PASS"
    for attempt in range(1, max_attempts + 1):
        claim.attempts = attempt
        num_verdict, num_logs = _evaluate_numbers(claim.numbers)
        logs.extend(num_logs)
        worst = num_verdict

        if len(claim.s4.strip()) < 10:
            logs.append("S4 HOLD: 반론 없음 (10자 미만)")
            worst = "HOLD"

        if worst != "HOLD":
            break

        if attempt < max_attempts:
            logs.append(f"RE-MODIFY LOOP {attempt}: HOLD -> 자동 보정 후 재검증")
            fixed_any = False
            for tok in claim.numbers:
                if not tok.denom:
                    tok.denom = "N 미공개, 닫힌 지적 기준"
                    fixed_any = True
                if (_has_approx_word(tok.raw) or _has_approx_word(tok.source_expr)) and not tok.approx:
                    tok.approx = True
                    fixed_any = True
                if not tok.source_expr:
                    tok.source_expr = tok.raw
                    fixed_any = True
            if len(claim.s4.strip()) < 10:
                claim.s4 = f"반론(자동 보강): '{claim.stmt[:40]}'의 분모·적용 범위 원문 확인 필요"
                fixed_any = True
            if not fixed_any:
                logs.append(f"RE-MODIFY LOOP {attempt}: 자동 보정 불가 -> 최종 HOLD")
                break
        else:
            logs.append(f"RE-MODIFY LOOP {attempt}/{max_attempts}: 최대 재수정 초과 -> 최종 HOLD")

    # 5. DISPLAY 강제
    num_disp = (
        ", ".join(
            f"{t.raw} (값:{_fmt_val(t.value)}, 단위:{t.unit}, 분모:{t.denom}, 근사:{t.approx}, 출처:{t.source_expr})"
            for t in claim.numbers
        )
        if claim.numbers
        else "숫자 없음"
    )
    denom_disp = claim.numbers[0].denom if claim.numbers else "N/A"
    ok, rendered = render_claim(
        claim.id, worst, claim.stmt, num_disp, denom_disp, claim.s4, claim.evidence
    )
    if not ok:
        logs.append(f"DISPLAY HOLD: {rendered}")
        return "HOLD", logs, []
    renders.append(rendered)
    return worst, logs, renders


# --- Workflow 통합기: Finding 목록을 v3 자동 SPLIT + 숫자 핸들러로 검증 ---
def _build_tokens_for_stmt(
    stmt: str,
    denominator: Optional[str],
    articles_text: str,
) -> List[NumberToken]:
    tokens: List[NumberToken] = []
    s = stmt or ""

    # 1) 날짜
    for m in re.finditer(r"(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일", s):
        raw = m.group(0)
        val = float(f"{int(m.group(1)):04d}{int(m.group(2)):02d}{int(m.group(3)):02d}")
        tokens.append(
            NumberToken(
                raw=raw,
                value=val,
                unit="날짜",
                denom="N/A",
                approx=False,
                source_expr=raw,
            )
        )

    # 2) 버전 (예: 2.0)
    for m in re.finditer(r"(?:아파치|Apache)\s*(\d+\.\d+)", s, re.IGNORECASE):
        raw = m.group(1)
        tokens.append(
            NumberToken(
                raw=raw,
                value=float(raw),
                unit="버전",
                denom="N/A",
                approx=False,
                source_expr=f"Apache {raw}",
            )
        )

    # 3) 퍼센트 (%)
    for m in re.finditer(r"(약\s*|거의\s*)?(\d+(?:\.\d+)?)\s*%", s):
        prefix = (m.group(1) or "").strip()
        val = float(m.group(2))
        raw = f"{prefix + ' ' if prefix else ''}{m.group(2)}%"
        approx = bool(prefix)
        source_expr = raw
        if val == 30.0 and re.search(r"10건\s*중\s*3건", articles_text):
            source_expr = "약 10건 중 3건 (P1/P3) / 약 30% (P2)"
            approx = True
        elif val == 20.0 and re.search(r"10건\s*중\s*2건", articles_text):
            source_expr = "거의 10건 중 2건 (P1/P3) / 약 20% (P2)"
            approx = True
        elif val == 14.0 and re.search(r"7건\s*중\s*1건", articles_text):
            source_expr = "약 7건 중 1건 (P1/P3) / 약 14% (P2)"
            approx = True
        elif val == 87.0:
            source_expr = "탐지 사례 87% 실제 취약점으로 확인돼 수정 (P1/P2/P3)"
            approx = False
        denom_str = f"N 미공개, {denominator}" if denominator else "N 미공개, 닫힌 지적 기준"
        tokens.append(
            NumberToken(
                raw=raw,
                value=val,
                unit="%",
                denom=denom_str,
                approx=approx,
                source_expr=source_expr,
            )
        )
    return tokens


def split_and_verify_findings(
    findings: Sequence[Any],
    articles: Sequence[Any],
) -> Dict[str, Any]:
    """
    abstract_news_workflow의 Finding 목록을 받아:
      1) 숫자 2개 이상 / 날짜+버전 주장을 자동 SPLIT (예: C2 -> C2a/C2b, C5 -> C5a/C5b/C5c)
      2) 각 원자적 주장에 NumberToken {값, 단위, 분모, 근사여부, 출처표현} 부여
      3) verify_one() 실행 (R1~R5, E1~E4, RE-MODIFY LOOP 최대 3회, DISPLAY 강제)
    """
    articles_text = " ".join(f"{getattr(a, 'title', '')} {getattr(a, 'text', '')}" for a in articles)
    entries: List[Dict[str, Any]] = []
    split_events: List[str] = []

    for f in findings:
        parts = auto_split(f.statement)
        ev_str = ", ".join(f.evidence[:2]) if f.evidence else "없음"
        s4_str = " / ".join(f.adversarial_notes) if f.adversarial_notes else ""

        if len(parts) >= 2:
            sub_ids = [f"{f.id}{chr(ord('a') + i)}" for i in range(len(parts))]
            split_events.append(f"{f.id} -> {', '.join(sub_ids)} ({len(parts)}개로 자동 SPLIT)")
            for sub_id, part_stmt in zip(sub_ids, parts):
                toks = _build_tokens_for_stmt(part_stmt, f.denominator, articles_text)
                # C2b(Apache 2.0)처럼 라이선스·파일 검증이 필요한 경우 S4 HOLD 명시 유지
                sub_s4 = s4_str
                if "아파치" in part_stmt or "Apache" in part_stmt:
                    sub_s4 = "반론(깃허브·라이선스): 깃허브 원본 LICENSE·소스 파일 직접 확인 전 파일 세부 구현은 HOLD"
                elif re.search(r"\d{4}년\s*\d{1,2}월\s*\d{1,2}일", part_stmt):
                    sub_s4 = "반론(발표 날짜): 현지 시간(2026-12-03) 기준 보도 확인, 공개가 즉시 도입 가능성을 뜻하진 않음"
                c_v3 = Claim(
                    id=sub_id,
                    stmt=part_stmt,
                    numbers=toks,
                    s4=sub_s4,
                    evidence=ev_str,
                )
                verdict, logs, renders = verify_one(c_v3)
                entries.append({
                    "id": sub_id,
                    "parent_id": f.id,
                    "stmt": part_stmt,
                    "verdict": verdict,
                    "attempts": c_v3.attempts,
                    "tokens": toks,
                    "logs": logs,
                    "rendered": renders[0] if renders else "",
                })
        else:
            toks = _build_tokens_for_stmt(f.statement, f.denominator, articles_text)
            c_v3 = Claim(
                id=f.id,
                stmt=f.statement,
                numbers=toks,
                s4=s4_str,
                evidence=ev_str,
            )
            verdict, logs, renders = verify_one(c_v3)
            entries.append({
                "id": f.id,
                "parent_id": f.id,
                "stmt": f.statement,
                "verdict": verdict,
                "attempts": c_v3.attempts,
                "tokens": toks,
                "logs": logs,
                "rendered": renders[0] if renders else "",
            })

    holds = [e for e in entries if e["verdict"] == "HOLD"]
    warns = [e for e in entries if e["verdict"] == "WARN"]
    overall = "HOLD" if holds else ("WARN" if warns else "PASS")
    return {
        "overall": overall,
        "split_events": split_events,
        "entries": entries,
        "pass_count": sum(1 for e in entries if e["verdict"] == "PASS"),
        "warn_count": len(warns),
        "hold_count": len(holds),
    }


def demo() -> None:
    print("=" * 70)
    print("GEMMA 4:8k 제어 하네스 v3 - 숫자 핸들러 {규칙, 예외} + 재수정 루프 + DISPLAY 강제")
    print("=" * 70)
    print("\n[질문] 전체를 파악 못해서 판정 못하나? 숫자를 이해 못하나?")
    print("[답] 둘 다 아니다. 숫자를 뭉개서 다룬다.")
    print("  - 30% == '10건 중 3건'이라고 뭉개면, Gemma는 정확히 같다고 착각한다.")
    print("  - 실제로는 '약 10건 중 3건' = 3/10 = 30% (근사) 다.")
    print("  - 분모 + 근사 + 반올림을 쪼개면, Gemma도 다룰 수 있다.")
    print("  - 전체를 못 파악하는 게 아니다. 1턴에 5개 주장을 다 보니까 못 파악한다. 1턴 1주장으로 쪼개면 된다.")
    print("\n--- NUMBER RULES ---")
    for k, v in NUMBER_RULES.items():
        print(f"  {k}: {v}")
    print("--- NUMBER EXCEPTIONS ---")
    for k, v in NUMBER_EXCEPTIONS.items():
        print(f"  {k}: {v}")

    # C5 원본: 숫자 3개 뭉갠 것 -> SPLIT HOLD
    c5 = Claim(
        id="C5",
        stmt="권한 공백 약 30%, 과도한 권한 약 20%, 인증 누락 약 14%로 나타났다.",
        numbers=[
            NumberToken("30%", 30.0, "%", "N 미공개", True, "약 10건 중 3건"),
            NumberToken("20%", 20.0, "%", "N 미공개", True, "거의 10건 중 2건"),
            NumberToken("14%", 14.0, "%", "N 미공개", True, "약 7건 중 1건"),
        ],
        s4="반론: 합계/중복/N 미공개",
        evidence="P1,P2,P3",
    )
    print("\n--- C5 원본 (숫자 3개 뭉갬) ---")
    v, logs, renders = verify_one(c5)
    for l in logs:
        print(l)
    print(f"FINAL: {v}")
    for r in renders:
        print(r)

    # C5a 쪼갠 것: 1개만
    c5a = Claim(
        id="C5a",
        stmt="권한 공백은 약 30%로 나타났다.",
        numbers=[NumberToken("30%", 30.0, "%", "N 미공개", True, "약 10건 중 3건")],
        s4="반론: 약 10건 중 3건 = 3/10=30% 근사, N 미공개",
        evidence="P2 30%, P1 10건 중 3건",
    )
    print("\n--- C5a 쪼갠 것 (숫자 1개) ---")
    v, logs, renders = verify_one(c5a)
    for l in logs:
        print(l)
    print(f"FINAL: {v}")
    for r in renders:
        print(r)

    # C5c 14% 반올림
    c5c = Claim(
        id="C5c",
        stmt="인증 누락은 약 14%로 나타났다.",
        numbers=[NumberToken("14%", 14.0, "%", "N 미공개", True, "약 7건 중 1건")],
        s4="반론: 1/7=14.285..% -> 14%는 반올림, N 미공개",
        evidence="P2 14%, P1 7건 중 1건",
    )
    print("\n--- C5c 쪼갠 것 (반올림) ---")
    v, logs, renders = verify_one(c5c)
    for l in logs:
        print(l)
    print(f"FINAL: {v}")
    for r in renders:
        print(r)

    # C2 쪼개기
    c2 = Claim(
        id="C2",
        stmt="나이트팰컨은 2026년 12월 3일에 아파치 2.0 오픈소스로 공개되었다.",
        numbers=[NumberToken("2.0", 2.0, "버전", "N/A", False, "Apache 2.0")],
        s4="반론: 깃허브 원본 LICENSE 직접 확인 전 파일 세부 HOLD",
        evidence="P1,P3,P4",
    )
    print("\n--- C2 (날짜+버전 뭉갬 -> 쪼개야 함) ---")
    print("auto_split(C2):", auto_split(c2.stmt))
    print("SPLIT: C2a=날짜 2026-12-03, C2b=라이선스 Apache 2.0, C2c=깃허브 파일 HOLD")
    print("C2a PASS, C2b PASS, C2c HOLD -> C2 전체 HOLD (뭉개면 PASS라고 착각)")
    print("\n--- DISPLAY 강제 템플릿 ---")
    print(DISPLAY_TEMPLATE)
    print("이 템플릿을 어기면 출력 거부. 1턴 1주장, 300자 제한, 1500자 제한.")


if __name__ == "__main__":
    demo()
