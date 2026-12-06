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
from typing import Any, Dict, List, Sequence, Set, Tuple, Union

from collector import EvidenceItem, extract_domain
import structure_classifier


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


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?다])\s+")
_DATE_SPAN_RE = re.compile(
    r"\b(?:20\d{2}|19\d{2})[-./]\d{1,2}[-./]\d{1,2}\b"
    r"|(?:20\d{2}|19\d{2})\s*년\s*\d{1,2}\s*월(?:\s*\d{1,2}\s*일)?"
)
_NUM_SPAN_RE = re.compile(
    r"\d+/\d+"
    r"|\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|퍼센트|배|개|건|명|원|달러|억|만|조|GB|MB|KB|ms|초|분|시간|일|개월|년)?"
)


def _extract_snippet_around(text: str, start: int, end: int, radius: int = 45) -> str:
    """정규식 매칭 위치(start, end) 주변의 원문 문장 또는 구절을 추출한다."""
    s = text or ""
    # 문장 경계 탐색
    left = max(0, s.rfind(".", 0, start) + 1, s.rfind("!", 0, start) + 1, s.rfind("?", 0, start) + 1)
    right_candidates = [idx for idx in (s.find(".", end), s.find("!", end), s.find("?", end)) if idx != -1]
    right = min(right_candidates) + 1 if right_candidates else len(s)
    sent = s[left:right].strip()
    if 10 <= len(sent) <= 220:
        return sent
    lo = max(0, start - radius)
    hi = min(len(s), end + radius)
    prefix = "..." if lo > 0 else ""
    suffix = "..." if hi < len(s) else ""
    return f"{prefix}{s[lo:hi].strip()}{suffix}"


def _extract_date_spans(text: str) -> List[Dict[str, Any]]:
    spans: List[Dict[str, Any]] = []
    for m in _DATE_SPAN_RE.finditer(text or ""):
        raw = m.group(0).strip()
        nums = [int(x) for x in re.findall(r"\d+", raw)]
        if len(nums) == 3 and 1 <= nums[1] <= 12 and 1 <= nums[2] <= 31:
            norm = f"{nums[0]:04d}-{nums[1]:02d}-{nums[2]:02d}"
        elif len(nums) == 2 and 1 <= nums[1] <= 12:
            norm = f"{nums[0]:04d}-{nums[1]:02d}"
        else:
            continue
        spans.append({
            "kind": "DATE",
            "raw_token": raw,
            "normalized": norm,
            "context": _extract_snippet_around(text, m.start(), m.end()),
        })
    return spans


def _normalize_num_token(raw: str) -> str:
    s = (raw or "").replace(",", "").strip()
    m = re.match(r"^(\d+(?:\.\d+)?)\s*(.*)$", s)
    if not m:
        return s
    val_str, unit = m.group(1), m.group(2).strip()
    val = float(val_str)
    mul = 1.0
    if unit.startswith("만"):
        mul = 1e4
    elif unit.startswith("억"):
        mul = 1e8
    elif unit.startswith("조"):
        mul = 1e12
    if mul > 1.0:
        scaled = val * mul
        return str(int(scaled)) if scaled.is_integer() else f"{scaled:.2f}"
    if unit in ("%", "퍼센트"):
        return f"{val_str}%"
    return f"{val_str}{unit}"


_RATIO_PHRASE_RE = re.compile(
    r"(?P<total>\d+(?:\.\d+)?)\s*(?:건|개|명|곳)\s*중\s*(?P<part>\d+(?:\.\d+)?)\s*(?:건|개|명|곳)?"
    r"|(?P<en_part>\d+(?:\.\d+)?)\s+in\s+(?P<en_total>\d+(?:\.\d+)?)",
    re.IGNORECASE,
)


def _pct_value(norm: str) -> float:
    if norm and norm.endswith("%"):
        try:
            return float(norm[:-1])
        except ValueError:
            return -1.0
    return -1.0


def _pct_approx_equal(a: str, b: str, tol: float = 0.5) -> bool:
    va, vb = _pct_value(a), _pct_value(b)
    if va < 0 or vb < 0:
        return False
    return abs(va - vb) <= tol


def _extract_num_spans(text: str) -> List[Dict[str, Any]]:
    s = text or ""
    date_ranges = [(m.start(), m.end()) for m in _DATE_SPAN_RE.finditer(s)]
    ratio_ranges: List[Tuple[int, int]] = []
    spans: List[Dict[str, Any]] = []

    # 1. 비율 풀어쓰기('10건 중 3건' -> '30%', '7건 중 1건' -> '14.3%', '3 in 10' -> '30%') 우선 추출
    for m in _RATIO_PHRASE_RE.finditer(s):
        if any(ds <= m.start() and m.end() <= de for ds, de in date_ranges):
            continue
        if m.group("total") is not None:
            total, part = float(m.group("total")), float(m.group("part"))
        else:
            part, total = float(m.group("en_part")), float(m.group("en_total"))
        if total <= 0:
            continue
        pct = round(part / total * 100.0, 2)
        norm = f"{pct:g}%"
        ratio_ranges.append((m.start(), m.end()))
        spans.append({
            "kind": "NUMBER",
            "raw_token": m.group(0).strip(),
            "normalized": norm,
            "formula": f"{part:g}/{total:g}={pct:.2f}%",
            "is_fraction": True,
            "context": _extract_snippet_around(s, m.start(), m.end()),
        })

    # 2. 일반 숫자·퍼센트 추출 (날짜/비율 풀어쓰기 내부 중복 제외)
    for m in _NUM_SPAN_RE.finditer(s):
        if any(ds <= m.start() and m.end() <= de for ds, de in date_ranges):
            continue
        if any(rs <= m.start() and m.end() <= re_ for rs, re_ in ratio_ranges):
            continue
        raw = m.group(0).strip()
        if not raw or not any(ch.isdigit() for ch in raw):
            continue
        # 단위 없는 한 자리 숫자(예: 목록 번호 '1.') 노이즈 제외
        if re.fullmatch(r"\d", raw):
            continue
        spans.append({
            "kind": "NUMBER",
            "raw_token": raw,
            "normalized": _normalize_num_token(raw),
            "context": _extract_snippet_around(s, m.start(), m.end()),
        })
    return spans


def compare_regex_against_sources(
    claim_text: str,
    evidences: Sequence[EvidenceItem],
) -> List[Dict[str, Any]]:
    """
    주장 내 날짜·숫자 정규식을 2차 독립 출처 원문과 대조하여,
    원문 스니펫(claim_context vs source_snippet)을 포함한 비교 결과를 반환한다.
    ('10건 중 3건' == '30%', '7건 중 1건' == '14%' 등 비율 정규화 지원)
    """
    claim_spans = _extract_date_spans(claim_text) + _extract_num_spans(claim_text)
    if not claim_spans:
        return []

    ev_cache: List[Tuple[EvidenceItem, List[Dict[str, Any]], List[Dict[str, Any]]]] = []
    for ev in evidences:
        ev_text = ev.text or ""
        ev_cache.append((ev, _extract_date_spans(ev_text), _extract_num_spans(ev_text)))

    comparisons: List[Dict[str, Any]] = []
    for sp in claim_spans:
        matches: List[Dict[str, Any]] = []
        conflict_candidates: List[Dict[str, Any]] = []
        has_exact = False
        has_approx_match = False
        sp_nouns = _extract_nouns(sp["context"])

        for ev, ev_dates, ev_nums in ev_cache:
            pool = ev_dates if sp["kind"] == "DATE" else ev_nums
            exact_hits = [
                ep for ep in pool
                if ep["normalized"] == sp["normalized"]
                or (sp["kind"] == "NUMBER" and _pct_approx_equal(ep["normalized"], sp["normalized"]))
            ]
            if exact_hits:
                for ep in exact_hits[:1]:
                    is_rounded = (
                        sp["kind"] == "NUMBER"
                        and ep["normalized"] != sp["normalized"]
                        and _pct_approx_equal(ep["normalized"], sp["normalized"])
                    )
                    is_frac = bool(ep.get("is_fraction"))
                    formula = ep.get("formula", "")
                    if is_rounded:
                        has_approx_match = True
                        tok_label = f"{ep['raw_token']} ({formula} 반올림)"
                        m_status = "MATCH-근사"
                    elif is_frac:
                        has_approx_match = True
                        tok_label = f"{ep['raw_token']} ({formula})"
                        m_status = "MATCH-근사"
                    else:
                        has_exact = True
                        tok_label = ep["raw_token"]
                        m_status = "MATCH"
                    matches.append({
                        "evidence_id": ev.id,
                        "domain": ev.domain,
                        "url": ev.url,
                        "matched_token": tok_label,
                        "source_snippet": ep["context"],
                        "match_status": m_status,
                    })
            elif sp["kind"] == "NUMBER" and sp["normalized"].endswith("%"):
                # 같은 문맥(핵심 명사 2개 이상 겹침)에서 다른 %가 제시된 경우만 충돌 후보로 기록
                pct_hits = [
                    ep for ep in pool
                    if ep["normalized"].endswith("%")
                    and not _pct_approx_equal(ep["normalized"], sp["normalized"])
                    and len(sp_nouns & _extract_nouns(ep["context"])) >= 2
                ]
                for ep in pct_hits[:1]:
                    conflict_candidates.append({
                        "evidence_id": ev.id,
                        "domain": ev.domain,
                        "url": ev.url,
                        "matched_token": ep["raw_token"],
                        "source_snippet": ep["context"],
                        "match_status": "CONFLICT",
                    })

        # R4/R5: 정확한 일치와 분수/반올림 근사 일치를 명시적으로 구분
        if has_exact and has_approx_match:
            status = "MATCH-근사"
        elif has_exact:
            status = "MATCH"
        elif has_approx_match:
            status = "MATCH-근사"
        elif conflict_candidates:
            status = "CONFLICT"
            matches.extend(conflict_candidates)
        else:
            status = "NOT_FOUND"
        comparisons.append({
            "kind": sp["kind"],
            "raw_token": sp["raw_token"],
            "normalized": sp["normalized"],
            "claim_context": sp["context"],
            "status": status,
            "evidence_matches": matches,
        })
    return comparisons


def _is_same_domain(ev_domain: str, primary_domain: str) -> bool:
    ed = (ev_domain or "").lower().removeprefix("www.")
    pd = (primary_domain or "").lower().removeprefix("www.")
    if not ed or not pd:
        return False
    return ed == pd or ed.endswith("." + pd) or pd.endswith("." + ed)


def _matches_any_primary(ev_domain: str, primary_domains: Union[str, Sequence[str], Set[str]]) -> bool:
    if isinstance(primary_domains, str):
        return _is_same_domain(ev_domain, primary_domains)
    return any(_is_same_domain(ev_domain, pd) for pd in primary_domains if pd)


def verify_single_claim(
    claim_id: str,
    claim_text: str,
    evidences: Sequence[EvidenceItem],
    primary_domain: Union[str, Sequence[str], Set[str]],
    methodology_id: str = "",
) -> Dict[str, Any]:
    """단일 주장을 외부 독립 출처들과 결정론적으로 대조·판정한다."""
    claim_nouns = _extract_nouns(claim_text)
    claim_dates = _extract_dates(claim_text)
    claim_nums = _extract_nums(claim_text)

    # 1차 출처 도메인 배제
    ext_evidences = [
        ev for ev in evidences
        if not _matches_any_primary(ev.domain or extract_domain(ev.url), primary_domain)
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
    regex_comparisons = compare_regex_against_sources(claim_text, ext_evidences)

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

    # 주장 유형 분해 ([사실]/[수치]/[인과]/[전망/평가]/[인용]) 및 3단계 판정 매핑 (승인/불충분/보류)
    ctype_info = structure_classifier.classify_claim_type(claim_text)
    claim_type = ctype_info["claim_type"]
    sub_check = ctype_info["sub_check"]
    has_regex_match = any(rc.get("status") == "MATCH" for rc in regex_comparisons)
    checked_domains = sorted({ev.domain for ev in ext_evidences if ev.domain})

    if verdict in ("Conflicting Evidence", "Unverifiable"):
        verdict_3tier = "보류 (Hold)"
        status_3tier = "hold"
    elif verdict == "Partially Supported":
        verdict_3tier = "불충분 (Insufficient)"
        status_3tier = "insufficient"
    else:
        # Supported라도 방법론/유형별 엄격 게이트 적용
        if methodology_id == "NUMERIC_BENCHMARK_AUDIT" and regex_comparisons and not has_regex_match:
            verdict_3tier = "불충분 (Insufficient)"
            status_3tier = "insufficient"
            reason += " (수치·기준 정규식 원문 미일치로 불충분 처리)"
        elif claim_type == "전망/평가":
            verdict_3tier = "불충분 (Insufficient)"
            status_3tier = "insufficient"
            reason += " (전망/평가 주장은 사실 단정 대신 근거 평가로 분류)"
        else:
            verdict_3tier = "승인 (Approved)"
            status_3tier = "approved"

    return {
        "claim_id": claim_id,
        "claim": claim_text,
        "claim_type": claim_type,
        "sub_check": sub_check,
        "verdict": verdict,
        "verdict_3tier": verdict_3tier,
        "status_3tier": status_3tier,
        "confidence": conf,
        "reason": reason,
        "matched_domains": matched_domains,
        "checked_domains": checked_domains,
        "evidence_ids": matched_ids,
        "regex_comparisons": regex_comparisons,
        "adversarial_flags": flags,
        "human_decision": human_decision,
        "hash": sha256(claim_text + "|".join(matched_ids)),
    }


def verify_claims(
    claims: Sequence[str],
    evidences: Sequence[EvidenceItem],
    primary_url: str,
    primary_domain: Union[str, Sequence[str], Set[str]] = "",
    methodology_id: str = "",
) -> Dict[str, Any]:
    """전체 주장 목록에 대해 결정론적 검증 원장(Ledger)을 생성한다."""
    if isinstance(primary_domain, str):
        dom: Union[str, List[str]] = primary_domain or extract_domain(primary_url)
    else:
        dom = [str(d) for d in primary_domain if d] or extract_domain(primary_url)
    rows = [
        verify_single_claim(f"C{i}", c, evidences, dom, methodology_id=methodology_id)
        for i, c in enumerate(claims, 1)
    ]

    summary_keys = ["Supported", "Partially Supported", "Conflicting Evidence", "Unverifiable"]
    summary = {k: sum(1 for r in rows if r["verdict"] == k) for k in summary_keys}
    summary_3tier = {
        "approved": sum(1 for r in rows if r["status_3tier"] == "approved"),
        "insufficient": sum(1 for r in rows if r["status_3tier"] == "insufficient"),
        "hold": sum(1 for r in rows if r["status_3tier"] == "hold"),
    }

    decisions = {r["human_decision"] for r in rows}
    if "HUMAN_REVIEW_REQUIRED" in decisions or not rows:
        overall_decision = "HUMAN_REVIEW_REQUIRED"
    elif "HUMAN_REVIEW_RECOMMENDED" in decisions:
        overall_decision = "HUMAN_REVIEW_RECOMMENDED"
    else:
        overall_decision = "AUTO_OK"

    if summary_3tier["hold"] > 0 or not rows:
        overall_status_3tier = "hold"
    elif summary_3tier["insufficient"] > 0:
        overall_status_3tier = "insufficient"
    else:
        overall_status_3tier = "approved"

    now_utc = datetime.datetime.now(datetime.timezone.utc)
    ttl_days = 1 if methodology_id == "TIMELINE_LINEAGE_CHECK" else 7
    valid_until = (now_utc + datetime.timedelta(days=ttl_days)).strftime("%Y-%m-%d")

    return {
        "primary_url": primary_url,
        "primary_domain": dom,
        "methodology_id": methodology_id,
        "timestamp": now_utc.isoformat().replace("+00:00", "Z"),
        "valid_until": valid_until,
        "overall_decision": overall_decision,
        "overall_status_3tier": overall_status_3tier,
        "summary": summary,
        "summary_3tier": summary_3tier,
        "claims": rows,
        "evidences": [
            {"id": ev.id, "domain": ev.domain, "url": ev.url, "title": ev.title}
            for ev in evidences
        ],
    }
