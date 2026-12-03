"""
verifier.py - 결정론적 뉴스 검증 엔진 (MIT License, Zero LLM Verdict)
핵심 규칙:
  1. 1차 출처(primary_domain)와 동일한 도메인의 증거는 교차 검증 근거로 인정하지 않는다.
  2. 외부 독립 출처 2개 이상이 일치해야 'Supported'로 판정한다.
  3. 외부 독립 출처 1개만 일치하면 'Partially Supported'로 보류한다.
  4. 외부 독립 출처 2개 이상이 서로 다른 %/수치를 제시하면 'Conflicting Evidence'로 판정한다.
  5. 외부 독립 근거가 없으면 'Unverifiable'로 판정한다.
"""
import datetime
import hashlib
import re
from typing import Any, Dict, List, Sequence, Set, Tuple

from collector import EvidenceItem, extract_domain


def sha256(s: str) -> str:
    return hashlib.sha256((s or "").encode("utf-8")).hexdigest()[:16]


def _extract_nouns(text: str) -> Set[str]:
    return set(re.findall(r"[가-힣]{2,}|[A-Za-z]{3,}", (text or "").lower()))


def _extract_dates(text: str) -> Set[Tuple[int, int, int]]:
    dates: Set[Tuple[int, int, int]] = set()
    for m in re.finditer(r"\b(20\d{2}|19\d{2})[-./](\d{1,2})[-./](\d{1,2})\b", text or ""):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            dates.add((y, mo, d))
    for m in re.finditer(r"(20\d{2}|19\d{2})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일", text or ""):
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if 1 <= mo <= 12 and 1 <= d <= 31:
            dates.add((y, mo, d))
    return dates


def _extract_pct_tokens(text: str) -> Set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?%", text or ""))


def _extract_nums(text: str) -> List[str]:
    scrubbed = re.sub(r"\b(?:20\d{2}|19\d{2})[-./]\d{1,2}[-./]\d{1,2}\b", " ", text or "")
    scrubbed = re.sub(r"(?:20\d{2}|19\d{2})\s*년\s*\d{1,2}\s*월\s*\d{1,2}\s*일", " ", scrubbed)
    return re.findall(r"\d+(?:\.\d+)?%?", scrubbed)


def _is_same_domain(ev_domain: str, primary_domain: str) -> bool:
    ed = (ev_domain or "").lower().removeprefix("www.")
    pd = (primary_domain or "").lower().removeprefix("www.")
    if not ed or not pd:
        return False
    return ed == pd or ed.endswith("." + pd) or pd.endswith("." + ed)


def verify_single_claim(
    claim_id: str,
    claim_text: str,
    evidences: Sequence[EvidenceItem],
    primary_domain: str,
) -> Dict[str, Any]:
    """단일 주장을 외부 독립 출처들과 결정론적으로 대조·판정한다."""
    claim_nouns = _extract_nouns(claim_text)
    claim_dates = _extract_dates(claim_text)
    claim_nums = _extract_nums(claim_text)

    # 1차 출처 도메인 배제
    ext_evidences = [
        ev for ev in evidences
        if not _is_same_domain(ev.domain or extract_domain(ev.url), primary_domain)
    ]

    matched_evs: List[Tuple[EvidenceItem, str]] = []
    for ev in ext_evidences:
        ev_text = ev.text or ""
        ev_nouns = _extract_nouns(ev_text)
        ev_dates = _extract_dates(ev_text)
        overlap = len(claim_nouns & ev_nouns)

        # 날짜 주장은 연-월-일 완전 일치 필수
        if claim_dates:
            if (claim_dates & ev_dates) and overlap >= 2:
                matched_evs.append((ev, "date+topic match"))
                continue
        # 수치 포함 주장은 숫자 + 핵심 명사 겹침 확인
        elif claim_nums:
            if any(n in ev_text for n in claim_nums) and overlap >= 2:
                matched_evs.append((ev, "numeric+topic match"))
                continue
            if overlap >= 4:
                matched_evs.append((ev, f"noun overlap({overlap}) without numeric"))
                continue
        # 일반 서술 주장은 핵심 명사 3개 이상 겹침 확인
        else:
            if overlap >= 3:
                matched_evs.append((ev, f"noun overlap({overlap})"))
                continue

    # 고유 외부 도메인 집계
    matched_domains = sorted({ev.domain for ev, _ in matched_evs if ev.domain})
    matched_ids = [ev.id for ev, _ in matched_evs]

    # 적대적 충돌 검사 (서로 다른 2개 이상 외부 출처가 다른 % 제시)
    flags: List[str] = []
    pct_sets = [_extract_pct_tokens(ev.text) for ev, _ in matched_evs if _extract_pct_tokens(ev.text)]
    if len(pct_sets) >= 2 and any(s != pct_sets[0] for s in pct_sets[1:]):
        flags.append("CONFLICTING_EVIDENCE")
    if any(m in claim_text.lower() for m in ("모든", "항상", "반드시", "절대", "always", "never")):
        flags.append("ABSOLUTE_QUANTIFIER")
    if claim_nums and not matched_ids:
        flags.append("NUMERIC_MISSING_IN_EVIDENCE")

    # 결정론적 최종 판정 (외부 출처 2개 이상 규칙 적용)
    if "CONFLICTING_EVIDENCE" in flags:
        verdict = "Conflicting Evidence"
        conf = 0.25
        reason = "서로 다른 외부 출처 간 수치 충돌"
        human_decision = "HUMAN_REVIEW_REQUIRED"
    elif len(matched_domains) >= 2:
        verdict = "Supported"
        conf = 0.85
        reason = f"독립 외부 출처 {len(matched_domains)}곳({', '.join(matched_domains[:3])}) 교차 확인"
        human_decision = "AUTO_OK" if not flags else "HUMAN_REVIEW_RECOMMENDED"
    elif len(matched_domains) == 1:
        verdict = "Partially Supported"
        conf = 0.55
        reason = f"독립 외부 출처 1곳({matched_domains[0]})만 확인 — 2개 이상 교차 근거 부족"
        human_decision = "HUMAN_REVIEW_RECOMMENDED"
    else:
        verdict = "Unverifiable"
        conf = 0.0
        reason = f"1차 출처({primary_domain}) 외 독립 외부 증거 없음"
        human_decision = "HUMAN_REVIEW_REQUIRED"

    return {
        "claim_id": claim_id,
        "claim": claim_text,
        "verdict": verdict,
        "confidence": conf,
        "reason": reason,
        "matched_domains": matched_domains,
        "evidence_ids": matched_ids,
        "adversarial_flags": flags,
        "human_decision": human_decision,
        "hash": sha256(claim_text + "|".join(matched_ids)),
    }


def verify_claims(
    claims: Sequence[str],
    evidences: Sequence[EvidenceItem],
    primary_url: str,
    primary_domain: str = "",
) -> Dict[str, Any]:
    """전체 주장 목록에 대해 결정론적 검증 원장(Ledger)을 생성한다."""
    dom = primary_domain or extract_domain(primary_url)
    rows = [
        verify_single_claim(f"C{i}", c, evidences, dom)
        for i, c in enumerate(claims, 1)
    ]

    summary_keys = ["Supported", "Partially Supported", "Conflicting Evidence", "Unverifiable"]
    summary = {k: sum(1 for r in rows if r["verdict"] == k) for k in summary_keys}

    decisions = {r["human_decision"] for r in rows}
    if "HUMAN_REVIEW_REQUIRED" in decisions or not rows:
        overall_decision = "HUMAN_REVIEW_REQUIRED"
    elif "HUMAN_REVIEW_RECOMMENDED" in decisions:
        overall_decision = "HUMAN_REVIEW_RECOMMENDED"
    else:
        overall_decision = "AUTO_OK"

    return {
        "primary_url": primary_url,
        "primary_domain": dom,
        "timestamp": datetime.datetime.now(datetime.timezone.utc).isoformat().replace("+00:00", "Z"),
        "overall_decision": overall_decision,
        "summary": summary,
        "claims": rows,
        "evidences": [
            {"id": ev.id, "domain": ev.domain, "url": ev.url, "title": ev.title}
            for ev in evidences
        ],
    }
