"""
M03 — Claim Extraction and Normalization
========================================
Splits article text into atomic, source-span-traceable claims without mutating original text.
Classifies claims into ClaimType (EVENT, QUANTITATIVE, ACTOR_ACTION, TECHNOLOGY, POLICY,
CAUSAL, FORECAST, OPINION, STRATEGIC_INTENTION) and distinguishes reported facts from forecasts/intentions.
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional

from backend.app.contracts import Article, Claim, ClaimType, EpistemicLabel

_DATE_RE = re.compile(
    r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}\b"
    r"|\b20\d{2}[-./]\d{1,2}[-./]\d{1,2}\b"
    r"|20\d{2}\s*년\s*\d{1,2}\s*월(?:\s*\d{1,2}\s*일)?"
)
_NUM_RE = re.compile(r"\d+(?:\.\d+)?%|\d+\s*건\s*중\s*\d+\s*건|\$\d+(?:\.\d+)?[BMK]?")
_ENTITY_RE = re.compile(
    r"\b(?:Anthropic|OpenAI|Google|Intuit|China|United States|U\.S\.|Dario Amodei|NightFalcon"
    r"|Nvidia|NVIDIA|AMD|Intel|TSMC|Samsung|SK Hynix|Apple|Microsoft|Meta|Amazon|Tesla|Oracle|Palantir|xAI|DeepSeek)\b"
    r"|(?:오픈AI|인튜이트|앤트로픽|구글|미국|중국|나이트팔콘|나이트팰컨|삼성전자|삼성|SK하이닉스|엔비디아|애플|마이크로소프트|메타|아마존|테슬라|현대차|네이버|카카오|한국은행|연준|백악관|정부|국회|금융위|공정위)"
)
_EN_PROPER_RE = re.compile(r"\b([A-Z][a-zA-Z0-9&.-]{2,}(?:\s+[A-Z][a-zA-Z0-9&.-]{2,}){0,2})\b")
_EN_STOP = {
    "The", "This", "That", "These", "Those", "Meanwhile", "However", "Critics", "Industry",
    "Analysts", "Proponents", "Regulators", "Governments", "Monday", "Tuesday", "Wednesday",
    "Thursday", "Friday", "Saturday", "Sunday", "January", "February", "March", "April",
    "May", "June", "July", "August", "September", "October", "November", "December",
}


def _extract_entities(text: str) -> List[str]:
    found = set(_ENTITY_RE.findall(text or ""))
    for m in _EN_PROPER_RE.finditer(text or ""):
        cand = m.group(1).strip()
        if cand not in _EN_STOP and not any(cand.startswith(sw + " ") for sw in _EN_STOP):
            found.add(cand)
    return sorted(found)


def classify_claim_type(text: str) -> ClaimType:
    low = (text or "").lower()
    if any(k in low for k in ("only if", "would support", "willing to", "intends to", "조건부", "의사", "참여할 경우")):
        return ClaimType.STRATEGIC_INTENTION
    if any(k in low for k in ("could cost", "might raise", "may lead", "will likely", "전망", "예상", "가능성")):
        return ClaimType.FORECAST
    if any(k in low for k in ("critics warned", "proponents argued", "analysts noted", "주장", "비판", "평가")):
        return ClaimType.OPINION
    if any(k in low for k in ("because", "caused by", "leads to", "due to", "때문", "원인", "초래")):
        return ClaimType.CAUSAL
    if any(k in low for k in ("regulat", "licens", "mandatory", "export control", "규제", "정책", "법안", "라이선스")):
        return ClaimType.POLICY
    if _NUM_RE.search(text or ""):
        return ClaimType.QUANTITATIVE
    if any(k in low for k in ("ai", "compute", "model", "open-source", "오픈소스", "모델", "컴퓨트")):
        return ClaimType.TECHNOLOGY
    if any(k in low for k in ("stated", "announced", "launched", "발표", "공개", "출시")):
        return ClaimType.EVENT
    return ClaimType.ACTOR_ACTION


def _split_clauses_with_spans(raw: str) -> List[tuple[str, int, int]]:
    """Splits text into sentences/clauses while recording exact character offsets into raw_content."""
    results: List[tuple[str, int, int]] = []
    # Split on sentence punctuation followed by whitespace or end-of-string
    for m in re.finditer(r"[^.!?]+[.!?]?", raw):
        seg = m.group(0)
        stripped = seg.strip()
        if len(stripped) < 12:
            continue
        lead = seg.find(stripped)
        start = m.start() + lead
        end = start + len(stripped)
        # Split compound clauses joined by "; " or ", while "
        sub_m = re.search(r";\s+|,\s+while\s+", stripped)
        if sub_m and sub_m.start() >= 20 and (len(stripped) - sub_m.end()) >= 20:
            left = stripped[: sub_m.start()].strip()
            right = stripped[sub_m.end() :].strip()
            l_start = start
            l_end = l_start + len(left)
            r_offset = stripped.find(right, sub_m.end())
            r_start = start + r_offset
            r_end = r_start + len(right)
            results.append((left, l_start, l_end))
            results.append((right, r_start, r_end))
        else:
            results.append((stripped, start, end))
    return results


def extract_claims(article: Article) -> List[Claim]:
    """Deterministically extracts atomic, span-traceable claims from an immutable Article."""
    raw = article.raw_content
    clauses = _split_clauses_with_spans(raw)
    claims: List[Claim] = []
    for idx, (seg, start, end) in enumerate(clauses, 1):
        ctype = classify_claim_type(seg)
        entities = _extract_entities(seg)
        dates = _DATE_RE.findall(seg)
        nums = _NUM_RE.findall(seg)
        temporal: Optional[Dict[str, object]] = {"dates": dates} if dates else None
        epistemic = (
            EpistemicLabel.HYPOTHESIS
            if ctype in (ClaimType.FORECAST, ClaimType.CAUSAL)
            else EpistemicLabel.VERIFIED_BY_SOURCE
        )
        claims.append(
            Claim(
                id=f"C{idx}",
                article_id=article.id,
                raw_claim=seg,
                normalized_claim=re.sub(r"\s+", " ", seg).strip(),
                claim_type=ctype,
                source_spans=[{"start": start, "end": end}],
                entities=entities,
                temporal_context=temporal,
                confidence=0.8 if ctype in (ClaimType.EVENT, ClaimType.QUANTITATIVE) else 0.55,
                uncertainty={"numbers": nums, "requires_corroboration": True},
                usable_for_analysis=True,
                epistemic_label=epistemic,
                provenance={"module": "m03_claims", "article_hash": article.content_hash},
            )
        )
    return claims
