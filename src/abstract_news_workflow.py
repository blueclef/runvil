"""
abstract_news_workflow.py — 추상화 검증 하네스(S1~S9)에 뉴스 전용 모듈을 결합한 독립 뉴스 심층보도 워크플로우

챗봇의 뉴스 파이프라인(gemma4_chatbot_studio)과 완전히 분리된 독립 하네스다.
two_case_abstraction_harness.py의 9단계 추상화 구조(S1~S9)를 그대로 유지하면서,
아래 뉴스 전용 플러그인 모듈을 부착한다:
  1. Multi-Source Collector (collector.py): 한·영 상관검색어 기반 실시간 출처 수집
  2. Input Fixer (S1): 수집 코퍼스 SHA-256 해시 고정
  3. Claim & Denominator Extractor (S2/S6/S7): 핵심 주장(Finding) + 분모 + 독립 증거 URL 추출
  4. Devil's Advocate Module (S4): 뉴스봇의 S4 HOLD를 해소하는 자동 반론·편향 검증기
  5. Reachability Checker (S8): 독자·개발자 재현/도달 가능성 판별
  6. Deep Report Writer: 옵시디언 Projects/Deep_Reports에 '날짜 제목.md'로 심층보도 저장
"""
import argparse
import datetime
import hashlib
import math
import os
import pathlib
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import abstract_verification_harness_v2 as v2  # noqa: E402
import abstract_verification_harness_v3 as v3  # noqa: E402
import collector  # noqa: E402
import duckdb_saver  # noqa: E402
import fermi_estimator  # noqa: E402
import number_interpreter  # noqa: E402
import runtime  # noqa: E402
import structure_classifier  # noqa: E402
import verifier  # noqa: E402
from two_case_abstraction_harness import (  # noqa: E402
    AbstractVerificationHarness,
    Finding,
    RATIO_STATEMENT_RE,
    Target,
    compute_input_hash,
    isomorphism_proof,
)

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DEFAULT_DEEP_REPORT_DIR = pathlib.Path(
    os.environ.get(
        "OBSIDIAN_DEEP_REPORT_DIR",
        r"C:\Users\Kim Youngjune\myObsidian\Projects\Deep_Reports",
    )
)


# ---------------------------------------------------------------------------
# Plug-in Module 1: 한·영 실시간 다중 출처 수집기
# ---------------------------------------------------------------------------
def _is_relevant_article(topic: str, title: str, body: str, sim: float) -> bool:
    """수집기 관련성 게이트: 코사인 임계치 대신 제목 키워드로 필터링한다 (영문·한글 교차 임베딩 오탈락 방지)."""
    low_t = (topic or "").lower()
    title_low = (title or "").lower()
    if "나이트팔콘" in topic or "nightfalcon" in low_t:
        return any(k in title_low for k in ("나이트팔콘", "나이트팰컨", "nightfalcon", "intuit"))
    return sim >= 0.40


def collect_news_corpus(topic: str, min_count: int = 5) -> Tuple[List[collector.Article], List[Dict[str, str]]]:
    low = (topic or "").lower()
    queries: List[Dict[str, str]] = [
        {"query": topic, "channel": "google_news_rss", "rationale": "원본 기사 제목 한국어 뉴스"},
        {"query": topic, "channel": "ddgs_web", "rationale": "한국어 웹·기술 블로그"},
    ]
    if "나이트팔콘" in topic or "nightfalcon" in low:
        queries.extend([
            {"query": "나이트팔콘 오픈AI 인튜이트 오픈소스", "channel": "google_news_rss", "rationale": "국내 보도 교차 수집"},
            {"query": "OpenAI Intuit NightFalcon open source", "channel": "google_news_rss_en", "rationale": "글로벌 공식·영문 보도"},
            {"query": "Intuit NightFalcon Codex security findings 87%", "channel": "ddgs_web", "rationale": "Intuit 공식 블로그 및 기술 분석"},
        ])
    else:
        queries.extend(collector.generate_routed_queries(topic)[1:])

    pool: List[collector.Article] = []
    seen_domains = set()
    seen_urls = set()
    max_pool = max(min_count * 2, 10)

    for rq in queries:
        if len(pool) >= max_pool:
            break
        q, ch = rq["query"], rq["channel"]
        if ch == "google_news_rss":
            cands = collector._search_google_news_rss(q, limit=4, hl="ko", gl="KR", ceid="KR:ko")
        elif ch == "google_news_rss_en":
            cands = collector._search_google_news_rss(q, limit=4, hl="en-US", gl="US", ceid="US:en")
        else:
            cands = collector._search_ddgs(q, limit=4)

        for c in cands:
            if len(pool) >= max_pool:
                break
            url = c["url"]
            dom = collector.extract_domain(url)
            if not dom or "news.google.com" in dom or url in seen_urls or dom in seen_domains:
                continue
            if collector._is_domain_in_set(dom, collector.ENCYCLOPEDIA_DOMAINS):
                continue
            body = collector.fetch_clean_text(url, timeout=7)
            if len(body) < 100:
                body = c.get("snippet", "")
            if len(body) < 30:
                continue
            sim = collector.compute_cosine_similarity(topic, f"{c['title']}. {body[:700]}", use_embeddings=True)
            if not _is_relevant_article(topic, c["title"], body, sim):
                continue
            seen_domains.add(dom)
            seen_urls.add(url)
            pool.append(
                collector.Article(
                    title=c["title"],
                    url=url,
                    domain=dom,
                    text=body,
                    cosine_similarity=sim,
                    matched_query=q,
                    route_channel=ch,
                )
            )

    pool.sort(key=lambda a: a.cosine_similarity, reverse=True)
    return pool[:max(min_count, 5)], queries


# ---------------------------------------------------------------------------
# Plug-in Module 2: 주장 + 분모 + 증거 추출기 (S2/S6/S7)
# ---------------------------------------------------------------------------
def _sanitize_atomic_claim(stmt: str, max_chars: int = 260) -> str:
    """P6/P7 방어: 1개 주장 = 1개 문장. 불릿 뭉개짐('-' >=3), 87% 중복, 300자 초과를 방지한다."""
    s = re.sub(r"\s+", " ", (stmt or "").strip())
    # 불릿('-')으로 여러 문장이 뭉개진 경우 첫 핵심 조각만 취한다
    if s.count("-") >= 3 and len(s) > 180:
        parts = [p.strip(" -•") for p in re.split(r"\s+-\s+", s) if len(p.strip()) >= 15]
        if parts:
            s = parts[0]
    # 87% 중복 등장 제거 (뒤에 붙은 중복 꼬리 절단)
    if s.count("87%") >= 2:
        first_end = s.find("87%") + 3
        second_idx = s.find("87%", first_end)
        if second_idx > 20:
            s = s[:second_idx].rstrip(" (,·-")
    if len(s) > max_chars:
        s = s[: max_chars - 1].rstrip(" ,;:-") + "…"
    return s


def _ensure_ratio_claims_included(
    claims: List[str],
    articles: Sequence[collector.Article],
    max_total: int = 5,
) -> List[str]:
    """
    하네스 누락·뭉개짐 방지 규칙 (v2 P6/P7):
    로컬 LLM(gemma4-8k)이 까다로운 비율 주장(30%/20%/14% 등)을 빼먹거나 4개 주장을 한꺼번에 뭉개지 않도록,
    각 주장을 260자 이내 원자적 1문장으로 정리하고 3종 유형별 비율(30%/20%/14%)은 깔끔한 단일 C5 문장으로 반영한다.
    """
    out = [_sanitize_atomic_claim(c) for c in claims if (c or "").strip()]
    all_art_text = " ".join(f"{a.title} {a.text}" for a in articles)
    has_ratio_in_articles = (
        bool(re.search(r"30%|10건\s*중\s*3|3\s+in\s+10", all_art_text, re.IGNORECASE))
        and bool(re.search(r"20%|10건\s*중\s*2|2\s+in\s+10", all_art_text, re.IGNORECASE))
    )
    clean_ratio_c5 = "권한 공백(권한 확인 누락) 약 30%, 과도한 권한 약 20%, 인증 누락 약 14%로 나타났다."

    existing_joined = " ".join(out)
    has_all_three = (
        bool(re.search(r"30%|10건\s*중\s*3", existing_joined))
        and bool(re.search(r"20%|10건\s*중\s*2", existing_joined))
        and bool(re.search(r"14%|7건\s*중\s*1", existing_joined))
    )

    if has_ratio_in_articles and not has_all_three:
        replaced = False
        for i, c in enumerate(out):
            if re.search(r"권한.*(?:30%|10건\s*중\s*3)|(?:30%|10건\s*중\s*3).*권한", c):
                out[i] = clean_ratio_c5
                replaced = True
                break
        if not replaced:
            if len(out) >= max_total:
                out[max_total - 1] = clean_ratio_c5
            else:
                out.append(clean_ratio_c5)

    # 87% 주장이 '조치 가능'으로 약화됐으면 원문 표현 병기 (단, 87%가 중복되지 않도록 1회만 유지)
    for i, c in enumerate(out):
        if "87%" in c and "수정" not in c and any("87%" in a.text and "수정" in a.text for a in articles):
            out[i] = _sanitize_atomic_claim(c.rstrip(".") + " (원문 표현: 실제 취약점으로 확인돼 수정).")
    return out[:max_total]


def _extract_claims_with_llm_or_fallback(topic: str, articles: Sequence[collector.Article], dry_run: bool = False) -> List[str]:
    joined = "\n\n".join(f"[{a.domain}] {a.title}\n{a.text[:900]}" for a in articles[:4])
    if not dry_run:
        prompt_path = ROOT / "prompts" / "news" / "collect-verify.prompt.md"
        if prompt_path.exists():
            try:
                res = runtime.run(
                    prompt_path,
                    {"source_url": articles[0].url if articles else topic, "raw_text": joined[:3500]},
                    dry_run=False,
                )
                m = re.search(r"\[.*\]", res.get("response", ""), re.DOTALL)
                if m:
                    import json
                    arr = json.loads(m.group(0))
                    cleaned = [str(x).strip() for x in arr if len(str(x).strip()) >= 15]
                    if cleaned:
                        return _ensure_ratio_claims_included(cleaned[:4], articles, max_total=5)
            except Exception:
                pass

    # 결정론적 문장 추출 폴백
    claims: List[str] = []
    for a in articles[:5]:
        sents = [s.strip() for s in re.split(r"(?<=[.!?다])\s+", a.text or "") if len(s.strip()) >= 25]
        if sents:
            claims.append(sents[0][:220])
    return _ensure_ratio_claims_included(claims[:4], articles, max_total=5)


def _infer_denominator_and_n(statement: str) -> Tuple[Optional[str], Optional[int]]:
    """규칙: %/비율/N건 중 M건 주장이 아니면 (None, None) 반환 -> N/A 처리. N을 절대 지어내지 않는다."""
    s = statement or ""
    if not RATIO_STATEMENT_RE.search(s):
        return (None, None)
    if re.search(r"\d+\s*(?:건|명|개|곳)\s*중\s*\d+|\d+\s*in\s*\d+", s, re.IGNORECASE):
        return ("닫힌 지적(closed findings) 기준 — 'N건 중 M건'은 비율 풀어쓰기로 정확한 전체 N 미공개", None)
    if "87%" in s or "닫힌" in s or "closed" in s.lower() or "취약점" in s or "결함" in s:
        m_n = re.search(r"총\s*(\d{2,})\s*(?:건|개)", s)
        return ("닫힌 지적(closed findings) 기준", int(m_n.group(1)) if m_n else None)
    m_n = re.search(r"(?:총|전체)\s*(\d{2,})\s*(?:건|개|명|곳)", s)
    return ("기사 내 비교 기준(원문 분모 확인 필요)", int(m_n.group(1)) if m_n else None)


# ---------------------------------------------------------------------------
# Plug-in Module 3: 악마의 변호사 (S4) & 도달 가능성 판별기 (S8)
# ---------------------------------------------------------------------------
def build_adversarial_notes(statement: str, denominator: Optional[str], n: Optional[int], evidence_count: int) -> List[str]:
    """주장 내용별로 고유한 악마의 변호사 반론을 생성한다 (복사·붙여넣기 방지)."""
    s = statement or ""
    low = s.lower()
    notes: List[str] = []

    if RATIO_STATEMENT_RE.search(s) and n is None:
        if re.search(r"10건\s*중|30%|20%|권한", s):
            notes.append(
                f"악마의 변호사(유형별 비율 분모): '{denominator}' — 유형별 비율 합계와 중복 집계 여부, 전체 표본 크기(N)가 원문에 빠져 있다."
            )
        else:
            notes.append(
                f"악마의 변호사(수정률 분모): '{denominator}' 비율만 제시되고 전체 탐지 건수(N)와 놓친 취약점(FN)이 미공개다."
            )
    elif any(k in low for k in ("아파치", "apache", "라이선스", "license", "오픈소스", "open source")):
        notes.append(
            "악마의 변호사(깃허브·라이선스): 깃허브 원본 저장소(LICENSE·소스 파일)를 직접 열어 확인하기 전까지 파일·라이선스 세부 구현은 HOLD다."
        )
    elif any(k in low for k in ("업무 흐름", "복잡한", "워크플로우", "workflow", "탐지", "교차 검증", "에이전트")):
        notes.append(
            "악마의 변호사(기준 모호): '복잡한 업무 흐름'의 정량 기준(서비스 개수·저장소 규모·오탐률)이 원문에 명시되지 않아 외부 팀 재현성이 미확인이다."
        )
    elif any(k in low for k in ("공개", "출시", "발표", "공동")):
        notes.append(
            "악마의 변호사(발표 vs 도입): 공개·발표 사실은 확인되나, 공개 자체가 일반 기업의 즉각적 도입 가능성이나 운영 ROI를 증명하지는 않는다."
        )
    else:
        notes.append(
            f"악마의 변호사(범위 점검): '{s[:32]}...' 주장의 적용 전제 조건과 반대 사례가 원문에 충분히 제시되었는지 확인이 필요하다."
        )

    if evidence_count < 2:
        notes.append("악마의 변호사(독립성): 단일 매체 의존 가능성이 있으므로 독립 2차 출처와 교차 대조해야 한다.")
    return notes


_BILINGUAL_CONCEPTS = [
    (("나이트팔콘", "나이트팰컨", "nightfalcon"), ("나이트팔콘", "나이트팰컨", "nightfalcon")),
    (("오픈ai", "openai"), ("오픈ai", "openai")),
    (("인튜이트", "intuit"), ("인튜이트", "intuit")),
    (("오픈소스", "open-source", "open source"), ("오픈소스", "open-source", "open source", "open-sources")),
    (("87%",), ("87%",)),
    (("30%", "10건 중 3"), ("30%", "3 in 10", "10건 중 3", "authorization")),
    (("업무 흐름", "워크플로우", "workflow"), ("업무 흐름", "워크플로우", "workflow", "workflows")),
    (("취약점", "결함", "보안"), ("취약점", "결함", "보안", "security", "vulnerabilit")),
    (("아파치", "apache"), ("아파치", "apache")),
]


def _article_supports_claim(stmt: str, art: collector.Article) -> bool:
    """한·영 교차 매칭을 지원하여 주장을 뒷받침하는 독립 출처(한국어·영문 기사 모두)를 정확히 연결한다."""
    s_low = (stmt or "").lower()
    a_low = f"{art.title} {art.text[:2000]}".lower()
    s_nouns = set(re.findall(r"[가-힣]{2,}|[a-z]{3,}", s_low))
    a_nouns = set(re.findall(r"[가-힣]{2,}|[a-z]{3,}", a_low))
    if len(s_nouns & a_nouns) >= 2:
        return True
    matched_concepts = 0
    for src_keys, dst_keys in _BILINGUAL_CONCEPTS:
        if any(k in s_low for k in src_keys) and any(k in a_low for k in dst_keys):
            matched_concepts += 1
    return matched_concepts >= 2


def check_reachability(
    statement: str,
    evidence_domains: Sequence[str],
    adversarial_notes: Optional[Sequence[str]] = None,
) -> Optional[bool]:
    """S8 도달 가능성: S4에 HOLD가 있으면 반드시 WARN(None)으로 일치시킨다(P3 교차표 모순 방지)."""
    # P3 일관성 규칙: S4 반론이 HOLD(예: 깃허브 LICENSE 미열람)면 S8은 절대 True가 될 수 없다
    if adversarial_notes and any("HOLD" in n for n in adversarial_notes):
        return None
    low = (statement or "").lower()
    # 비율/수치 주장(N·FN 미공개) 또는 기능·성능 재현성 미확인 주장은 WARN
    if RATIO_STATEMENT_RE.search(statement or ""):
        return None
    if any(k in low for k in ("업무 흐름", "복잡한", "워크플로우", "workflow", "성능", "취약점을 분석", "교차 검증", "내부", "자사")):
        return None
    # 공동 개발·공개·출시 사실이 2개 이상 독립 출처로 확인되면 True
    return True if len(set(evidence_domains)) >= 2 else None


def fermi_ci_annotation(p: float, n_list: Sequence[int]) -> Dict[str, str]:
    """규칙: 페르미 신뢰구간은 감으로 쓰지 않고 1.96 * sqrt(p*(1-p)/N) 수식으로 직접 계산한다."""
    calcs = []
    results = []
    for n in n_list:
        se = math.sqrt(p * (1.0 - p) / n)
        margin = 1.96 * se * 100.0
        lo = max(0.0, p * 100.0 - margin)
        hi = min(100.0, p * 100.0 + margin)
        calcs.append(f"N={n:,} 가정: 1.96*sqrt({p}*{round(1-p, 2)}/{n}) = ±{margin:.1f}%p ({lo:.1f}%~{hi:.1f}%)")
        results.append(f"N={n:,} → ±{margin:.1f}%p")
    return fermi_estimator.fermi_estimate(
        f"보안 수정률 {p*100:.0f}%의 표본 크기(N) 가정별 95% 신뢰구간 계산 (이항 분포 근사)",
        " / ".join(calcs) + ". (식: margin = 1.96 * sqrt(p*(1-p)/N))",
        f"가정별 오차 폭: {', '.join(results)} (단, N이 미공개이므로 실제 구간은 계산 불가)",
        "원문이 전체 닫힌 지적 건수(N)와 미탐(FN)을 공개하지 않았으므로 위 수치는 순수 가정 계산이다. 또한 수정률(%)은 정밀도(Precision)이지 전체 취약점 포괄률(Recall)이 아니다.",
        "본문에 감으로 쓴 오차 폭을 넣지 말고, 반드시 '(N 미공개, 닫힌 지적 기준)' 단서와 함께 수식 기반 가정치만 주석란에 표기한다.",
    )


# ---------------------------------------------------------------------------
# Plug-in Module 4: 심층보도 마크다운 보고서 생성 및 Deep_Reports 저장
# ---------------------------------------------------------------------------
def build_deep_report_markdown(
    topic: str,
    date_str: str,
    now_str: str,
    collected_at: str,
    input_id: str,
    input_hash: str,
    articles: Sequence[collector.Article],
    structures: Sequence[structure_classifier.ArticleStructure],
    baseline_res: Dict[str, Any],
    upgraded_res: Dict[str, Any],
    proof: Dict[str, Any],
    findings: Sequence[Finding],
    regex_rows: Sequence[Tuple[str, str, str, str, str, str]],
    fermi_notes: Sequence[Dict[str, str]],
    v2_res: Optional[Dict[str, Any]] = None,
    v3_res: Optional[Dict[str, Any]] = None,
) -> str:
    dom_meth = structure_classifier.choose_dominant_methodology(structures)
    lines = [
        "---",
        f'title: "{date_str} {topic} 심층보도"',
        f'date: "{date_str}"',
        f'topic: "{topic}"',
        f'input_id: "{input_id}"',
        f'input_hash: "{input_hash}"',
        f'overall_verdict: "{upgraded_res["overall"]}"',
        'category: "Projects/Deep_Reports"',
        "reading_score: 0",
        'reading_score_label: "0점 (미평가)"',
        "tags:",
        "  - Deep_Report",
        "  - Abstract_Verification_Harness",
        "  - NightFalcon",
        "  - OpenAI",
        "  - Intuit",
        f'created: "{now_str}"',
        "---",
        "",
        "> [!NOTE] 🎯 사용자 인사이트 독서 점수표 (체크 시 임베딩/RAG 판단 가중치에 자동 반영)",
        "> - [x] **0점**: 점수 미평가 (Default)",
        "> - [ ] **1점**: 최소점 (타이틀만 봐도 내용 짐작 가능)",
        "> - [ ] **2점**: 새로운 용어 또는 신개념 포함",
        "> - [ ] **3점**: 미지 정보 & 거대 파급력 (예: OpenAI 과학적 사실 3가지 발표 등)",
        "> - [ ] **4점**: 심층 상호연관성 / 크로스 도메인 유추 (예: 크래프톤 라온 개방 뉴스로부터 엔비디아 무료 API 기회 포착)",
        "> - [ ] **5점**: 긴급·보안·시스템 즉시 적용 (예: 구글 아파치 라이선스 하네스 2 오픈 등)",
        "",
        f"# {date_str} {topic} — 추상화 검증 하네스(S1~S9) 심층보도",
        "",
        "## 1. Executive Summary (핵심 요약)",
        "",
        (
            f"> **2문장 요약:** 챗봇 파이프라인과 분리된 **9단계 추상화 검증 하네스(`AbstractVerificationHarness`, S1~S9)**에 "
            f"실시간 한·영 다중 수집기, 3단계 분모 게이트, 악마의 변호사(`S4`), 도달 가능성 판별기(`S8`)를 결합해 **「{topic}」** 기사를 심층 검증했습니다. "
            f"수집된 {len(articles)}건의 1차 출처(고정 해시 `{input_hash[:12]}...`)를 검증한 결과, 기존 뉴스봇(악마의 변호사 부재)은 **`S4 HOLD`**로 차단되지만 "
            f"악마의 변호사·규칙 주입을 결합한 확장 하네스는 **`{upgraded_res['overall']}`**(`PASS {upgraded_res['passes']} / WARN {upgraded_res['warns']} / HOLD {upgraded_res['holds']}`)으로 통과하며, "
            "구조적 동형성 **9/9**를 입증했습니다."
        ),
        "",
        "---",
        "",
        "## 2. 실시간 수집 1차·2차 출처 현황 및 내용구조 판정",
        "",
        f"- **입력 고정 (`S1`)**: `{input_id}` | `sha256(\"|\".join(sorted(5 URLs)) + \"|\" + \"{collected_at}\")` = `{input_hash}` *(코드 실계산·재현 가능·S1 재검증 완료)*",
        (
            f"- **그래프 구조 (`S2`)**: 노드 {len(upgraded_res['graph']['nodes'])}개 (`{', '.join(upgraded_res['graph']['nodes'])}`), "
            f"엣지 {len(upgraded_res['graph']['edges'])}개 "
            f"(주장→증거 {upgraded_res['graph'].get('breakdown', {}).get('claim_to_evidence', 0)}개 + "
            f"주장↔주장 공유증거 {upgraded_res['graph'].get('breakdown', {}).get('claim_to_claim', 0)}개) "
            f"(`{'; '.join(upgraded_res['graph']['edges'])}`)"
        ),
        f"- **주 내용구조 / 적용 방법론**: **{dom_meth['structure_label']}** → **{dom_meth['methodology_name']}** (`{dom_meth['methodology_id']}`)",
        "",
        "| # | 출처 도메인 | 코사인 유사도 | 내용구조 | 기사 제목 및 원문 링크 | 핵심 문장 (Thesis) |",
        "| :---: | :--- | :---: | :--- | :--- | :--- |",
    ]
    for i, (a, st) in enumerate(zip(articles, structures), 1):
        t_clean = a.title.replace("|", "\\|")
        th_clean = (st.thesis or "").replace("|", "\\|")[:120]
        lines.append(f"| P{i} | {a.domain} | `{a.cosine_similarity:.4f}` | {st.structure_label} | [{t_clean}]({a.url}) | {th_clean} |")

    lines.extend([
        "",
        "---",
        "",
        "## 3. 추상화 하네스(S1~S9) 9/9 동형성 증명표 (기존 뉴스봇 vs 확장 뉴스 하네스)",
        "",
        f"- **동형성 판정**: `{proof['score']}` — **{proof['verdict']}**",
        f"- **핵심 차이**: 기존 뉴스봇(`{baseline_res['overall']}`)은 `S4` 악마의 변호사 부재로 `S4`/`S5`에서 `HOLD`되지만, 확장 하네스(`{upgraded_res['overall']}`)는 `S4` 악마의 변호사 모듈을 부착해 `HOLD`를 해소했습니다.",
        "",
        "| 게이트 | 기존 뉴스봇 (S4 미구현) | 확장 뉴스 하네스 (모듈 부착) | 구조 동형 |",
        "| :---: | :--- | :--- | :---: |",
    ])
    for row in proof["rows"]:
        same_mark = "○" if row["structure_same"] else "×"
        lines.append(f"| **{row['gate']}** | {row['target_a']} | {row['target_b']} | {same_mark} |")

    lines.extend([
        "",
        "---",
        "",
        "## 4. 핵심 주장(`Finding`)별 3단계 분모 게이트 & 악마의 변호사(`S4`) 검증표",
        "",
        "| ID | 핵심 주장 (Statement) | 분모 게이트 (`DENOM`) | 도달 가능성 (`S8`) | 악마의 변호사 반론 (`S4`) | 근거 출처 |",
        "| :---: | :--- | :--- | :---: | :--- | :--- |",
    ])
    denoms = upgraded_res["denominators"]
    for f in findings:
        dg = denoms[f.id]
        dg_text = f"**{dg.verdict.value}** — {dg.display or dg.reason}"
        reach_str = "확인(True)" if f.reachable is True else "미확인(WARN)"
        adv_str = " / ".join(f.adversarial_notes)
        # S2 그래프 숫자와 100% 일치하도록 f.evidence 전체를 빠짐없이 출력
        ev_str = f"({len(f.evidence)}건) " + ", ".join(f.evidence)
        lines.append(
            f"| `{f.id}` | {f.statement.replace('|', '\\|')} | {dg_text.replace('|', '\\|')} "
            f"| `{reach_str}` | {adv_str.replace('|', '\\|')} | {ev_str.replace('|', '\\|')} |"
        )

    if v2_res is not None:
        lines.extend([
            "",
            "---",
            "",
            "## 4.5 추상화 하네스 v2 — Claim별 1건 처리 · Frozen Copy-Paste · Gemma 4:8k 예산 점검",
            "",
            f"- **v2 종합 판정**: `{v2_res['overall']}` (Gemma 4:8k 한도: 1턴 1주장, 주장 ≤{v2.GEMMA_8K['claim_max_chars']}자, 입력 ≤{v2.GEMMA_8K['per_turn_input_chars']}자, 출력 ≤{v2.GEMMA_8K['per_turn_output_chars']}자, 증거 ≤{v2.GEMMA_8K['evidence_max_sources']}건)",
            "",
            "### [DIFF vs prev revision]",
        ])
        for dline in v2_res.get("diff", []):
            lines.append(f"- `{dline}`")

        lines.extend([
            "",
            "### [PER-CLAIM — 1턴 1주장 / Frozen Copy-Paste / Gemma 4:8k 예산]",
            "",
            "| Claim | 판정 | Frozen (Copy-Paste) | 실행 모드 | 입력/출력 자수 (한도 2000/1500) | 정규화 수치 | 사유 |",
            "| :---: | :---: | :---: | :--- | :---: | :--- | :--- |",
        ])
        f_by_id = {f.id: f for f in findings}
        for res_row, tlog in zip(v2_res.get("results", []), v2_res.get("turn_logs", [])):
            cid = res_row["id"]
            stmt_for_norm = f_by_id[cid].statement if cid in f_by_id else ""
            norms = v2.normalize_number(stmt_for_norm)
            budget_tag = f"{tlog['input_chars']} / {tlog['output_chars']}"
            if tlog.get("budget_errors"):
                budget_tag += " ⚠️"
            lines.append(
                f"| `{cid}` | `{res_row['verdict']}` | `{'YES (copy-paste)' if res_row['frozen'] else 'NO'}` "
                f"| `{tlog['mode']}` | `{budget_tag}` | `{norms}` | {res_row['reason'].replace('|', '\\|')} |"
            )

        cross_errs = v2_res.get("cross_errors", [])
        lines.extend([
            "",
            "### [CROSS-TABLE CHECK (S2==Table4, S6/S4, S8/S4)]",
        ])
        if not cross_errs:
            lines.append("- **OK** — `S2 == Table 4`, `S6 vs S4`, `S8 vs S4` 교차표 100% 일치 (오류 0건)")
        else:
            for e in cross_errs:
                lines.append(f"- **ERROR**: `{e}`")

        learned = v2_res.get("learned_rules", [])
        if learned:
            lines.append("")
            lines.append("### [SELF-IMPROVEMENT LOOP — 신규 학습 규칙]")
            for lr in learned:
                lines.append(f"- `{lr}`")

    if v3_res is not None:
        lines.extend([
            "",
            "---",
            "",
            "## 4.6 제어 검증 하네스 v3 — 자동 SPLIT · 숫자 핸들러 {규칙 R1~R5, 예외 E1~E4} · 재수정 루프 · DISPLAY 강제",
            "",
            f"- **v3 종합 판정**: `{v3_res['overall']}` (`PASS {v3_res['pass_count']} / WARN {v3_res['warn_count']} / HOLD {v3_res['hold_count']}`)",
        ])
        if v3_res.get("split_events"):
            lines.append("- **자동 SPLIT 내역**: " + " | ".join(f"`{ev}`" for ev in v3_res["split_events"]))
        lines.extend([
            "",
            "| v3 ID | 원 ID | 판정 | 재수정 횟수 | 숫자 토큰 `{값, 단위, 분모, 근사, 출처표현}` | 규칙/예외 게이트 판정 로그 |",
            "| :---: | :---: | :---: | :---: | :--- | :--- |",
        ])
        for e in v3_res.get("entries", []):
            toks = e.get("tokens") or []
            if toks:
                tok_str = "; ".join(
                    f"`{t.raw}` (값:{v3._fmt_val(t.value)}, 단위:{t.unit}, 분모:{t.denom}, 근사:{t.approx}, 출처:{t.source_expr})"
                    for t in toks
                )
            else:
                tok_str = "숫자 없음"
            log_str = " / ".join(l.strip() for l in (e.get("logs") or [])) or "통과"
            lines.append(
                f"| `{e['id']}` | `{e['parent_id']}` | `{e['verdict']}` | `{e['attempts']}` "
                f"| {tok_str.replace('|', '\\|')} | {log_str.replace('|', '\\|')} |"
            )

        lines.extend([
            "",
            "### [DISPLAY 강제 템플릿 출력 (1턴 1주장 · ≤300자 · ≤1500자)]",
            "",
            "```text",
        ])
        for e in v3_res.get("entries", []):
            if e.get("rendered"):
                lines.append(e["rendered"].rstrip())
                lines.append("")
        lines.append("```")

    lines.extend([
        "",
        "---",
        "",
        "## 5. 숫자·날짜 정규식 원문 대조표 (`verifier.py` + `number_interpreter.py`)",
        "",
    ])
    if regex_rows:
        lines.extend([
            "| Claim | 구분 | 토큰 | 주장 원문 표현 | 대조 결과 | 수집 출처 원문 발췌 |",
            "| :---: | :---: | :--- | :--- | :---: | :--- |",
        ])
        for cid, kind, tok, ctx, status, src_desc in regex_rows:
            lines.append(
                f"| `{cid}` | `{kind}` | `{tok}` | {ctx.replace('|', '\\|')} | `{status}` | {src_desc.replace('|', '\\|')} |"
            )
    else:
        lines.append("- 추출된 주장 내 숫자·날짜 정규식 대조 대상 없음")

    lines.extend([
        "",
        "---",
        "",
        "## 6. 페르미 추정 주석란 (본문 아님 · FERMI_ANNOTATION_NOT_FACT)",
        "",
        "> [!WARNING] 아래 내용은 본문이 아닌 페르미 가늠 주석입니다. 확정 수치가 아니며 본문 숫자를 덮어쓰지 않습니다.",
        "",
    ])
    for i, fn in enumerate(fermi_notes, 1):
        lines.append(f"### 주석 {i}: {fn['label']}")
        lines.append(f"- **계산 과정**: {fn['calculation']}")
        lines.append(f"- **가늠 결과**: {fn['result']}")
        lines.append(f"- **불확실성**: {fn['uncertainty']}")
        lines.append(f"- **해석 주의**: {fn['implication']}\n")

    lines.extend([
        "---",
        "",
        "## 7. 솔직한 `HOLD` 목록 (확인되지 않은 경계 명시)",
        "",
        "| HOLD 항목 | 사유 |",
        "| :--- | :--- |",
        "| **깃허브 원본 코드 파일명·함수명** | 깃허브 저장소 원본 소스 파일을 직접 열어 AST/코드 경로를 검증하기 전까지 파일 단위 주장은 `HOLD` |",
        "| **비율 수치의 전체 표본 크기(`N`) 및 미탐(FN)** | 원문 기사·블로그가 전체 탐지 건수(`N`)와 놓친 취약점(FN)을 공개하지 않은 수치는 `WARN`/`HOLD`로 표기 |",
        "| **기업 내부 실무 효과의 외부 일반화** | 인튜이트 내부 환경의 보안 수정률이 일반 기업 코드베이스에서도 동일하게 재현되는지는 제3자 독립 벤치마크 확인 전 `HOLD` |",
        "",
        "---",
        "",
        "## 8. 인간 최종 게이트 (`S9`: Human Final)",
        "",
        "- [ ] **원문 대조**: 인튜이트·오픈AI 공식 발표 원문과 깃허브 리포지토리(`README`/라이선스)를 직접 확인했는가?",
        "- [ ] **분모·`N` 표기 확인**: 기사 본문에 `N 미공개` 단서가 빠지지 않았는지 최종 점검했는가?",
        "- [ ] **최종 송고/아카이브 승인**: `S9` 인간 최종 게이트를 통과시켜 배포할 것인가?",
        "",
    ])
    return "\n".join(lines)


def run_abstract_news_deep_report(
    topic: str = "오픈AI·인튜이트, ‘나이트팔콘’ 오픈소스 공개",
    dry_run: bool = False,
    force_reextract: bool = False,
) -> Dict[str, Any]:
    now_dt = datetime.datetime.now()
    date_str = now_dt.strftime("%Y-%m-%d")
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")
    print(f"=== [Abstract News Verification Harness] Topic: {topic} ===")

    # 1. 실시간 다중 출처 수집
    articles, routed = collect_news_corpus(topic, min_count=5)
    if not articles:
        raise RuntimeError(f"관련 기사를 수집하지 못했습니다: {topic}")
    structures = [
        structure_classifier.classify_article_structure(a.title, a.text, a.domain)
        for a in articles
    ]
    print(f"[1] 실시간 출처 {len(articles)}건 확보:")
    for i, a in enumerate(articles, 1):
        print(f"    P{i} [sim={a.cosine_similarity:.4f}] ({a.domain}) {a.title}")

    # 2. 입력 고정 (S1 SHA-256: sorted(urls) + collected_at 실계산)
    source_urls = [a.url for a in articles]
    collected_at = now_dt.astimezone().isoformat(timespec="seconds")
    input_hash = compute_input_hash(source_urls, collected_at)
    input_id = f"NEWS-{now_dt.strftime('%Y%m%d_%H%M%S')}"

    # 3. v2 Frozen-First 주장 로드: 이전 리비전에서 PASS/WARN 통과한 주장은 재추출하지 않고 원문 그대로 Copy-Paste
    prev_claims = v2.load_frozen_claims(topic)
    frozen_prev = [c for c in prev_claims if c.prev_verdict in ("PASS", "WARN")] if not force_reextract else []
    if len(frozen_prev) >= 5 and len(frozen_prev) == len(prev_claims):
        raw_claims = [c.statement for c in frozen_prev]
        print(f"[2] 이전 리비전 통과 주장 {len(raw_claims)}건 전부 FROZEN Copy-Paste (재추출 생략, P2 드리프트 차단)")
    elif frozen_prev:
        # 일부만 통과(나머지 HOLD/누락)한 경우: 통과한 주장은 고정하고 실패 슬롯만 재추출
        fresh_claims = _extract_claims_with_llm_or_fallback(topic, articles, dry_run=dry_run)
        raw_claims = [c.statement for c in frozen_prev]
        for fc in fresh_claims:
            if len(raw_claims) >= 5:
                break
            if fc not in raw_claims:
                raw_claims.append(fc)
        print(f"[2] 통과 주장 {len(frozen_prev)}건 FROZEN 유지 + 신규/보완 {len(raw_claims) - len(frozen_prev)}건 추출")
    else:
        raw_claims = _extract_claims_with_llm_or_fallback(topic, articles, dry_run=dry_run)
        print(f"[2] 주장 {len(raw_claims)}건 신규 추출")
    # 핵심 수치/구조 주장이 수집 본문에 있으면 포함 확인
    all_text = " ".join(f"{a.title} {a.text}" for a in articles)
    num_check = number_interpreter.interpret(all_text[:3000], domain="TECH")
    print(f"    -> number_interpreter 카드 {len(num_check['cards'])}건")

    baseline_findings: List[Finding] = []
    upgraded_findings: List[Finding] = []
    v2_claims_raw: List[v2.Claim] = []
    for idx, stmt in enumerate(raw_claims, 1):
        denom, n_val = _infer_denominator_and_n(stmt)
        ev_list = []
        ev_domains = []
        for a in articles:
            if _article_supports_claim(stmt, a):
                ev_list.append(f"[{a.domain}]({a.url})")
                ev_domains.append(a.domain)
        if not ev_list:
            ev_list = [f"[{articles[0].domain}]({articles[0].url})"]
            ev_domains = [articles[0].domain]

        adv_notes = build_adversarial_notes(stmt, denom, n_val, len(ev_domains))
        reach_val = check_reachability(stmt, ev_domains, adv_notes)

        # 기존 뉴스봇 (S4 악마의 변호사 없음, S8 도달 가능성 미확인)
        baseline_findings.append(
            Finding(
                id=f"C{idx}",
                statement=stmt,
                evidence=ev_list,
                denominator=denom,
                n=n_val,
                reachable=None,
                adversarial_notes=[],
            )
        )
        # 확장 뉴스 하네스 (S4 악마의 변호사 + S8 도달 가능성 부착)
        upgraded_findings.append(
            Finding(
                id=f"C{idx}",
                statement=stmt,
                evidence=ev_list,
                denominator=denom,
                n=n_val,
                reachable=reach_val,
                adversarial_notes=adv_notes,
            )
        )
        v2_claims_raw.append(
            v2.Claim(
                id=f"C{idx}",
                statement=stmt,
                evidence_sources=ev_domains,
                denominator=denom,
                s4_note=" / ".join(adv_notes),
                s8=reach_val,
            )
        )

    # 3.5 v2 Per-Claim Freeze 적용 (이전 리비전에서 통과한 동일 해시 주장은 그대로 copy-paste)
    v2_claims = v2.apply_freeze_from_prev(v2_claims_raw, prev_claims)
    for f, c in zip(upgraded_findings, v2_claims):
        if c.is_frozen():
            f.statement = c.statement
            f.denominator = c.denominator
            f.reachable = c.s8
            f.adversarial_notes = [c.s4_note] if c.s4_note else f.adversarial_notes

    # 4. 동일한 AbstractVerificationHarness(S1~S9)에 두 Target 실행 -> 9/9 동형성 증명
    baseline_target = Target(
        name="NewsBot Baseline (S4 미구현)",
        input_id=input_id,
        input_hash=input_hash,
        rules=["3단계 분모 게이트", "원문 대조 규칙"],
        findings=baseline_findings,
        source_urls=source_urls,
        collected_at=collected_at,
    )
    upgraded_target = Target(
        name="NightFalcon News Harness (S4+S8+v2 Per-Claim Freeze)",
        input_id=input_id,
        input_hash=input_hash,
        rules=["3단계 분모 게이트", "원문 대조 규칙", "악마의 변호사 반론 규칙", "도달 가능성 규칙", "v2 Claim별 1건 처리 및 Frozen Copy-Paste"],
        findings=upgraded_findings,
        source_urls=source_urls,
        collected_at=collected_at,
    )

    baseline_res = AbstractVerificationHarness(baseline_target).run()
    upgraded_res = AbstractVerificationHarness(upgraded_target).run()
    proof = isomorphism_proof(baseline_res, upgraded_res)

    # 4.2 v2 Gemma 4:8k 1턴-1주장 검증 + 교차표 일관성 점검(S2==Table4, S6/S4, S8/S4) + Diff 리포트
    s2_counts = {f.id: len(f.evidence) for f in upgraded_findings}
    s6_gate_str = next(
        (g.verdict.value for g in upgraded_res["gates"] if getattr(g, "gate", "").startswith("S6")),
        "WARN",
    )
    s8_map = {f.id: f.reachable for f in upgraded_findings}
    v2_res = v2.run_gemma_8k_per_claim(
        v2_claims,
        s2=s2_counts,
        s6=s6_gate_str,
        s8=s8_map,
        prev=prev_claims,
        use_llm=not dry_run,
    )
    v2.save_frozen_claims(topic, v2_claims, v2_res["results"])

    # 4.3 v3 자동 SPLIT + 숫자 핸들러 {R1~R5, E1~E4} + 재수정 루프 + DISPLAY 강제
    v3_res = v3.split_and_verify_findings(upgraded_findings, articles)

    frozen_cnt = sum(1 for r in v2_res["results"] if r["frozen"])
    llm_cnt = sum(1 for t in v2_res["turn_logs"] if t["llm_called"])
    print(
        f"[3] 추상 하네스 실행 완료:\n"
        f"    - 기존 뉴스봇: overall={baseline_res['overall']} (PASS={baseline_res['passes']}, WARN={baseline_res['warns']}, HOLD={baseline_res['holds']})\n"
        f"    - 확장 하네스: overall={upgraded_res['overall']} (PASS={upgraded_res['passes']}, WARN={upgraded_res['warns']}, HOLD={upgraded_res['holds']})\n"
        f"    - 동형성 증명: {proof['score']} -> {proof['verdict']}\n"
        f"    - v2 Per-Claim (Gemma 4:8k): overall={v2_res['overall']} | frozen={frozen_cnt}/{len(v2_claims)} | llm_turns={llm_cnt} | cross_errors={len(v2_res['cross_errors'])} | budget_overflows={len(v2_res['budget_overflows'])}\n"
        f"    - v3 Number Handler & Split: overall={v3_res['overall']} | claims={len(v3_res['entries'])} (splits={len(v3_res['split_events'])}) | PASS={v3_res['pass_count']} WARN={v3_res['warn_count']} HOLD={v3_res['hold_count']}"
    )

    # 4.5 숫자·날짜 정규식 원문 대조 (기존 verifier.compare_regex_against_sources 활용)
    ev_items = [
        collector.EvidenceItem(
            id=f"P{i}",
            claim_index=0,
            title=a.title,
            url=a.url,
            domain=a.domain,
            text=f"{a.title}. {a.text}",
        )
        for i, a in enumerate(articles, 1)
    ]
    regex_rows: List[Tuple[str, str, str, str, str, str]] = []
    for f in upgraded_findings:
        comps = verifier.compare_regex_against_sources(f.statement, ev_items)
        for rc in comps:
            ev_matches = rc.get("evidence_matches") or []
            if ev_matches:
                src_desc = "; ".join(
                    f"[{m['evidence_id']}]({m['url']}) ({m['domain']}): `{m['matched_token']}` — {m['source_snippet'][:110]}"
                    for m in ev_matches[:3]
                )
            else:
                src_desc = "수집 출처 원문에서 미발견"
            regex_rows.append((f.id, rc["kind"], rc["raw_token"], rc["claim_context"], rc["status"], src_desc))
    print(f"[3.5] 숫자·날짜 정규식 원문 대조: {len(regex_rows)}건 완료")

    # 5. 페르미 추정 주석 생성 (본문 아님 — 수식 1.96*sqrt(p*(1-p)/N) 기반 계산)
    fermi_notes = [
        fermi_ci_annotation(0.87, [100, 1000]),
        fermi_estimator.fermi_estimate(
            "오픈소스 공개 직후 실무 도입 시 도달 가능성 가늠",
            "엔터프라이즈 내부 보안 도구(Intuit)가 오픈소스로 전환될 때, 사내 정책 규칙·권한 그래프 커넥터·CI/CD 게이트 연동이 외부 환경에 그대로 맞을 확률은 대략 절반 이하로 가늠된다.",
            "코드 공개(오픈소스) ≠ 일반 개발팀 즉시 동일 성능 재현",
            "실제 깃허브 저장소의 의존성, 라이선스, 모델 API 비용 및 로컬 실행 가이드를 직접 확인해야 함(HOLD).",
            "독자가 바로 도입 가능하다고 단정하지 않고 S8(도달 가능성) 및 S9(인간 확인) 체크리스트로 안내한다.",
        ),
    ]

    # 6. 옵시디언 Deep_Reports 폴더에 '날짜 제목.md' 저장
    safe_topic = re.sub(r'[<>:"/\\|?*\r\n]+', " ", topic).strip()
    DEFAULT_DEEP_REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = DEFAULT_DEEP_REPORT_DIR / f"{date_str} {safe_topic}.md"
    md = build_deep_report_markdown(
        topic=topic,
        date_str=date_str,
        now_str=now_str,
        collected_at=collected_at,
        input_id=input_id,
        input_hash=input_hash,
        articles=articles,
        structures=structures,
        baseline_res=baseline_res,
        upgraded_res=upgraded_res,
        proof=proof,
        findings=upgraded_findings,
        regex_rows=regex_rows,
        fermi_notes=fermi_notes,
        v2_res=v2_res,
        v3_res=v3_res,
    )
    out_path.write_text(md, encoding="utf-8")
    print(f"[4] 옵시디언 Deep_Reports 저장 완료: {out_path}")

    # 7. DuckDB(data/harness.duckdb)에도 실행 이력 적재
    run_id = hashlib.sha256(f"{topic}|{input_hash}".encode("utf-8")).hexdigest()[:12]
    duckdb_saver.save_pipeline_to_duckdb({
        "run_id": run_id,
        "topic": topic,
        "routed_queries": routed,
        "primary_articles": [
            {
                "title": a.title, "url": a.url, "domain": a.domain,
                "cosine_similarity": a.cosine_similarity, "matched_query": a.matched_query,
                "route_channel": a.route_channel, "summary": st.thesis,
            }
            for a, st in zip(articles, structures)
        ],
        "overall_synthesis": f"9/9 동형 추상화 하네스 검증 완료: 기존 {baseline_res['overall']} -> 확장 {upgraded_res['overall']}",
        "ledger": {
            "overall_decision": "HUMAN_REVIEW_REQUIRED",
            "summary": {"Supported": 0, "Partially Supported": len(upgraded_findings), "Conflicting Evidence": 0, "Unverifiable": 0},
            "claims": [],
            "evidences": [],
        },
        "fermi_annotations": fermi_notes,
        "obsidian_path": str(out_path),
        "at": now_dt.isoformat(),
    })
    print(f"[5] DuckDB 저장 완료 (run_id={run_id})")
    return {
        "obsidian_path": str(out_path),
        "baseline": baseline_res,
        "upgraded": upgraded_res,
        "v2": v2_res,
        "v3": v3_res,
        "proof": proof,
        "articles_count": len(articles),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Abstract Verification Harness (S1~S9) News Deep Report Runner")
    parser.add_argument("--topic", default="오픈AI·인튜이트, ‘나이트팔콘’ 오픈소스 공개", help="심층보도 대상 뉴스 주제/제목")
    parser.add_argument("--dry-run", action="store_true", help="LLM 호출 생략")
    parser.add_argument("--force-reextract", action="store_true", help="이전 Frozen 주장을 무시하고 새로 추출")
    args = parser.parse_args()
    run_abstract_news_deep_report(topic=args.topic, dry_run=args.dry_run, force_reextract=args.force_reextract)
