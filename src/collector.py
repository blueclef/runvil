"""
collector.py - 1차 주제어 뉴스 수집기, 용어 백과사전 참조기 & 2차 독립 외부 증거 수집기
MIT License - Zero Circular Grounding (2차 증거 수집 시 1차 출처 도메인 및 일반 백과사전 도메인 엄격 제외)
"""
import html as html_lib
import json
import math
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple, Union
from urllib.parse import urlparse

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)


@dataclass
class Article:
    title: str
    url: str
    domain: str
    text: str
    cosine_similarity: float = 0.0
    matched_query: str = ""
    route_channel: str = ""
    summary: str = ""


@dataclass
class EvidenceItem:
    id: str
    claim_index: int
    title: str
    url: str
    domain: str
    text: str
    match_score: float = 0.0


@dataclass
class TermReference:
    term: str
    summary: str
    source: str
    url: str


ENCYCLOPEDIA_DOMAINS: Set[str] = {
    "wikipedia.org",
    "ko.wikipedia.org",
    "en.wikipedia.org",
    "namu.wiki",
    "terms.naver.com",
    "dict.naver.com",
    "britannica.com",
}


def _is_domain_in_set(domain: str, domain_set: Set[str]) -> bool:
    d = (domain or "").lower().removeprefix("www.")
    if not d:
        return False
    return any(d == target or d.endswith("." + target) for target in domain_set)


def extract_domain(url: str) -> str:
    try:
        netloc = urlparse(url or "").netloc.lower()
        return netloc[4:] if netloc.startswith("www.") else netloc
    except Exception:
        return ""


def decode_google_news_url(url: str) -> str:
    if not url or "news.google.com" not in url:
        return url
    try:
        from googlenewsdecoder import gnewsdecoder

        res = gnewsdecoder(url)
        if isinstance(res, dict) and res.get("decoded_url"):
            return res["decoded_url"]
    except Exception:
        pass
    return url


def fetch_clean_text(url: str, timeout: int = 8) -> str:
    """Fetches URL with strict timeout and extracts clean main body text via trafilatura / bs4 / regex fallback."""
    if not url or not url.startswith(("http://", "https://")):
        return ""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("content-type") or "").lower()
            if "html" not in ctype and "text/plain" not in ctype:
                return ""
            raw_html = resp.read(600_000).decode("utf-8", errors="ignore")
    except Exception:
        return ""

    try:
        import trafilatura

        txt = trafilatura.extract(raw_html, include_comments=False, include_tables=True) or ""
        if len(txt.strip()) >= 120:
            return re.sub(r"\s+", " ", txt).strip()
    except Exception:
        pass

    try:
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(raw_html, "html.parser")
        for tag in soup(["script", "style", "nav", "header", "footer", "aside", "form"]):
            tag.decompose()
        paras = [
            p.get_text(" ", strip=True)
            for p in soup.find_all(["h1", "h2", "p", "li"])
            if len(p.get_text(strip=True)) > 20
        ]
        txt = " ".join(paras)
        if txt.strip():
            return re.sub(r"\s+", " ", txt).strip()
    except Exception:
        pass

    stripped = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html, flags=re.DOTALL | re.IGNORECASE)
    stripped = re.sub(r"<[^>]+>", " ", stripped)
    return re.sub(r"\s+", " ", html_lib.unescape(stripped)).strip()[:3000]


def _search_google_news_rss(
    query: str,
    limit: int = 8,
    hl: str = "ko",
    gl: str = "KR",
    ceid: str = "KR:ko",
) -> List[Dict[str, str]]:
    encoded = urllib.parse.quote(query)
    rss_url = f"https://news.google.com/rss/search?q={encoded}&hl={hl}&gl={gl}&ceid={ceid}"
    results: List[Dict[str, str]] = []
    try:
        req = urllib.request.Request(rss_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=10) as resp:
            xml_bytes = resp.read()
        root = ET.fromstring(xml_bytes)
        for item in root.findall(".//item")[:limit]:
            title = (item.findtext("title") or "").strip()
            link = decode_google_news_url((item.findtext("link") or "").strip())
            desc = re.sub(r"<[^>]+>", " ", html_lib.unescape(item.findtext("description") or "")).strip()
            if title and link:
                results.append({"title": title, "url": link, "snippet": desc})
    except Exception:
        pass
    return results


def _search_ddgs(query: str, limit: int = 8) -> List[Dict[str, str]]:
    results: List[Dict[str, str]] = []
    try:
        from duckduckgo_search import DDGS

        with DDGS() as ddgs:
            for r in ddgs.text(query, max_results=limit):
                href = (r.get("href") or "").strip()
                title = (r.get("title") or "").strip()
                snippet = (r.get("body") or "").strip()
                if href and title:
                    results.append({"title": title, "url": href, "snippet": snippet})
    except Exception:
        pass
    return results


def collect_by_topic(topic: str, limit: int = 3) -> List[Article]:
    """
    [1차 수집기] 주제어(topic)로 최신 기사를 검색하고 본문을 추출한다.
    topic이 http(s):// URL이면 해당 URL을 직접 1차 기사로 수집한다.
    """
    clean_topic = (topic or "").strip()
    if clean_topic.startswith(("http://", "https://")):
        text = fetch_clean_text(clean_topic)
        return [
            Article(
                title=text[:80] if text else clean_topic,
                url=clean_topic,
                domain=extract_domain(clean_topic),
                text=text,
            )
        ]

    candidates = _search_google_news_rss(clean_topic, limit=max(limit * 3, 6))
    if len(candidates) < limit:
        candidates.extend(_search_ddgs(f"{clean_topic} 뉴스", limit=max(limit * 2, 5)))

    articles: List[Article] = []
    seen_domains = set()
    for c in candidates:
        url = c["url"]
        dom = extract_domain(url)
        if not dom or "news.google.com" in dom or dom in seen_domains:
            continue
        body = fetch_clean_text(url)
        if len(body) < 120:
            body = c.get("snippet", "")
        if len(body) < 40:
            continue
        seen_domains.add(dom)
        articles.append(Article(title=c["title"], url=url, domain=dom, text=body))
        if len(articles) >= limit:
            break
    return articles


_EMBED_CACHE: Dict[str, List[float]] = {}
_OLLAMA_EMBED_URL = "http://127.0.0.1:11434/api/embeddings"


def _get_ollama_embedding(text: str, model: str = "nomic-embed-text") -> Optional[List[float]]:
    key = f"{model}:{text[:600]}"
    if key in _EMBED_CACHE:
        return _EMBED_CACHE[key]
    try:
        payload = json.dumps({"model": model, "prompt": text[:1000]}, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            _OLLAMA_EMBED_URL,
            data=payload,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        emb = data.get("embedding")
        if isinstance(emb, list) and emb:
            _EMBED_CACHE[key] = emb
            return emb
    except Exception:
        pass
    return None


def _vector_cosine(v1: Sequence[float], v2: Sequence[float]) -> float:
    dot = sum(a * b for a, b in zip(v1, v2))
    n1 = math.sqrt(sum(a * a for a in v1))
    n2 = math.sqrt(sum(b * b for b in v2))
    if n1 == 0.0 or n2 == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (n1 * n2)))


def _lexical_features(text: str) -> Counter:
    s = re.sub(r"\s+", " ", (text or "").lower()).strip()
    tokens = re.findall(r"[a-z0-9]{2,}|[가-힣]{2,}", s)
    feats: Counter = Counter(tokens)
    compact = re.sub(r"\s+", "", s)
    for i in range(max(0, len(compact) - 1)):
        feats[f"bg:{compact[i:i+2]}"] += 0.5
    return feats


def _lexical_cosine(text_a: str, text_b: str) -> float:
    fa = _lexical_features(text_a)
    fb = _lexical_features(text_b)
    if not fa or not fb:
        return 0.0
    common = set(fa) & set(fb)
    dot = sum(fa[k] * fb[k] for k in common)
    na = math.sqrt(sum(v * v for v in fa.values()))
    nb = math.sqrt(sum(v * v for v in fb.values()))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return max(0.0, min(1.0, dot / (na * nb)))


def compute_cosine_similarity(text_a: str, text_b: str, use_embeddings: bool = True) -> float:
    """Ollama nomic-embed-text 임베딩 코사인 유사도를 우선 계산하고, 실패 시 어휘/바이그램 코사인 유사도로 폴백한다."""
    if use_embeddings:
        va = _get_ollama_embedding(text_a)
        vb = _get_ollama_embedding(text_b)
        if va and vb and len(va) == len(vb):
            return round(_vector_cosine(va, vb), 4)
    return round(_lexical_cosine(text_a, text_b), 4)


def generate_routed_queries(topic: str) -> List[Dict[str, str]]:
    """
    주제어를 분석해 상관검색어 목록을 생성하고, 검색어 성격에 따라 출처 채널을 라우팅한다.
    """
    t = (topic or "").strip()
    lower_t = t.lower()

    # 한영 혼합/도메인 특화 토큰 정규화
    normalized_ko = re.sub(r"\bAIart\b", "AI 아트", t, flags=re.IGNORECASE)
    normalized_ko = re.sub(r"(?:에\s*대하여|에\s*대해|에서)\b", " ", normalized_ko).strip()
    normalized_ko = re.sub(r"\s+", " ", normalized_ko)

    routed: List[Dict[str, str]] = [
        {"query": normalized_ko or t, "channel": "google_news_rss", "rationale": "핵심 주제어 한국어 최신 뉴스"},
        {"query": f"{normalized_ko or t} 분석", "channel": "ddgs_web", "rationale": "주제어 심층 웹·기술 블로그"},
    ]

    # 소셜 네트워크 / SNS + AI art 특화 상관검색어 확장
    if any(k in lower_t for k in ("소셜", "sns", "social", "네트워크")) and any(
        k in lower_t for k in ("aiart", "ai art", "ai 아트", "ai그림", "생성")
    ):
        routed.extend([
            {"query": "SNS AI 생성 이미지 아트 저작권 논란", "channel": "google_news_rss", "rationale": "국내 SNS AI 아트 저작권·플랫폼 정책 보도"},
            {"query": "인스타그램 X AI 아트 알고리즘 창작자", "channel": "ddgs_web", "rationale": "주요 소셜 플랫폼별 AI 아트 확산·알고리즘 분석"},
            {"query": "AI art social media copyright algorithm", "channel": "google_news_rss_en", "rationale": "글로벌 소셜 미디어 AI 아트 정책·보도"},
            {"query": "AI generated art social network trend backlash", "channel": "ddgs_web", "rationale": "글로벌 커뮤니티·산업계 AI 아트 반발 및 트렌드"},
        ])
    # 기술 부채 (Technical Debt) 특화 상관검색어 확장
    elif any(k in lower_t for k in ("기술 부채", "기술부채", "technical debt", "tech debt")):
        routed.extend([
            {"query": "기술 부채 소프트웨어 개발 생산성 리팩토링", "channel": "google_news_rss", "rationale": "국내 개발 조직 기술 부채·리팩토링 보도"},
            {"query": "AI 코딩 기술 부채 코드 품질 유지보수 비용", "channel": "google_news_rss", "rationale": "AI 코드 생성 시대의 기술 부채 증가 쟁점"},
            {"query": "기술 부채 해결 사례 아키텍처 전략", "channel": "ddgs_web", "rationale": "실무 엔지니어링 블로그·아키텍처 해결 사례"},
            {"query": "technical debt software engineering productivity study", "channel": "google_news_rss_en", "rationale": "글로벌 소프트웨어 공학 기술 부채 연구·보도"},
            {"query": "AI coding technical debt maintainability", "channel": "ddgs_web", "rationale": "글로벌 AI 코딩과 기술 부채 상관관계 분석"},
        ])
    else:
        # 범용 주제어 상관검색어 확장
        base_tokens = re.findall(r"[A-Za-z0-9]{2,}|[가-힣]{2,}", normalized_ko)
        core = " ".join(base_tokens[:4]) or t
        routed.extend([
            {"query": f"{core} 동향 발표", "channel": "google_news_rss", "rationale": "최신 보도 및 공식 발표"},
            {"query": f"{core} 기술 분석 사례", "channel": "ddgs_web", "rationale": "기술 아키텍처·실전 사례"},
            {"query": f"{core} 연구 논문 리포트", "channel": "ddgs_web", "rationale": "학술·리서치 보고서"},
            {"query": f"{core} news analysis", "channel": "google_news_rss_en", "rationale": "글로벌 영문 보도"},
        ])

    # 중복 검색어 제거
    deduped: List[Dict[str, str]] = []
    seen_q: Set[str] = set()
    for item in routed:
        qk = item["query"].lower().strip()
        if qk and qk not in seen_q:
            seen_q.add(qk)
            deduped.append(item)
    return deduped


def collect_correlated_primary_sources(
    topic: str,
    min_count: int = 5,
    use_embeddings: bool = True,
) -> Tuple[List[Article], List[Dict[str, str]]]:
    """
    [확장 1차 수집기]
    주제어로부터 상관검색어를 생성하고 출처 채널로 라우팅한 뒤,
    코사인 유사도 기반으로 최소 min_count(기본 5건) 이상의 1차 문건을 수집·정렬한다.
    """
    clean_topic = (topic or "").strip()
    if clean_topic.startswith(("http://", "https://")):
        text = fetch_clean_text(clean_topic)
        art = Article(
            title=text[:80] if text else clean_topic,
            url=clean_topic,
            domain=extract_domain(clean_topic),
            text=text,
            cosine_similarity=1.0,
            matched_query=clean_topic,
            route_channel="direct_url",
        )
        return [art], [{"query": clean_topic, "channel": "direct_url", "rationale": "직접 URL 입력"}]

    routed_queries = generate_routed_queries(clean_topic)
    pool: List[Article] = []
    seen_domains: Set[str] = set()
    seen_urls: Set[str] = set()

    max_pool = max(min_count * 2, 10)
    for rq in routed_queries:
        if len(pool) >= max_pool:
            break
        q = rq["query"]
        ch = rq["channel"]
        if ch == "google_news_rss":
            candidates = _search_google_news_rss(q, limit=4, hl="ko", gl="KR", ceid="KR:ko")
        elif ch == "google_news_rss_en":
            candidates = _search_google_news_rss(q, limit=4, hl="en-US", gl="US", ceid="US:en")
        else:
            candidates = _search_ddgs(q, limit=4)

        for c in candidates:
            if len(pool) >= max_pool:
                break
            url = c["url"]
            dom = extract_domain(url)
            if not dom or "news.google.com" in dom or url in seen_urls or dom in seen_domains:
                continue
            if _is_domain_in_set(dom, ENCYCLOPEDIA_DOMAINS):
                continue

            body = fetch_clean_text(url, timeout=7)
            if len(body) < 120:
                body = c.get("snippet", "")
            if len(body) < 40:
                continue

            sim = compute_cosine_similarity(
                clean_topic,
                f"{c['title']}. {body[:700]}",
                use_embeddings=use_embeddings,
            )
            seen_domains.add(dom)
            seen_urls.add(url)
            pool.append(
                Article(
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
    selected = pool[:max(min_count, 5)] if len(pool) >= min_count else pool
    return selected, routed_queries


def _build_claim_query(claim_text: str) -> str:
    """주장 문장에서 검색용 핵심 키워드(영문·한글 명사·수치) 최대 6개 추출."""
    tokens = re.findall(r"[A-Za-z0-9.%-]{2,}|[가-힣]{2,}", claim_text)
    stop = {"있다", "했다", "한다", "이다", "것이다", "통해", "대한", "위해", "있는", "최근", "업계", "학계", "발표"}
    picked = [t for t in tokens if t not in stop]
    return " ".join(picked[:6])


def extract_unfamiliar_terms(
    topic: str,
    claims: Sequence[str],
    max_terms: int = 5,
) -> List[str]:
    """주제어와 주장 문장에서 백과사전 참조가 필요한 핵심/전문 용어를 추출한다."""
    candidates: List[str] = []
    seen: Set[str] = set()

    def _add(term: str) -> None:
        t = re.sub(r"\s+", " ", (term or "").strip(" .,;:()[]{}\"'"))
        key = t.lower()
        if len(t) < 2 or key in seen:
            return
        seen.add(key)
        candidates.append(t)

    if topic and not topic.startswith(("http://", "https://")):
        _add(topic)

    joined = " ".join(claims or [])
    # 1) 괄호 안 약어/영문 원어: 예) 에이전틱 하네스 엔지니어링(AHE)
    for m in re.finditer(r"\(([A-Za-z0-9][A-Za-z0-9\s._-]{1,30})\)", joined):
        _add(m.group(1))
    # 2) 영문 대문자 시작 약어 및 고유 기술명 (한국어 조사 결합 허용)
    for m in re.finditer(r"(?<![A-Za-z0-9])[A-Z][A-Za-z0-9-]{1,24}(?![A-Za-z0-9])", joined):
        tok = m.group(0)
        if tok not in {"AI", "IT", "PC", "OS", "US", "KR", "SNS", "PDF", "URL"}:
            _add(tok)

    return candidates[:max_terms]


def _fetch_wikipedia_summary(term: str, lang: str = "ko") -> Optional[TermReference]:
    encoded = urllib.parse.quote(term.replace(" ", "_"))
    api_url = f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{encoded}"
    try:
        req = urllib.request.Request(api_url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
        extract = (data.get("extract") or "").strip()
        if not extract or data.get("type") == "disambiguation":
            return None
        page_url = (
            (data.get("content_urls") or {}).get("desktop", {}).get("page")
            or f"https://{lang}.wikipedia.org/wiki/{encoded}"
        )
        return TermReference(
            term=term,
            summary=extract[:400],
            source=f"{lang}.wikipedia.org",
            url=page_url,
        )
    except Exception:
        return None


def lookup_encyclopedia_terms(terms: Sequence[str]) -> List[TermReference]:
    """모르는 용어/전문 용어를 위키백과 REST API 및 백과사전 검색으로 참조한다."""
    refs: List[TermReference] = []
    for term in terms:
        ref = _fetch_wikipedia_summary(term, "ko") or _fetch_wikipedia_summary(term, "en")
        if ref:
            refs.append(ref)
            continue

        # 폴백: DDGS 백과사전 도메인 검색
        hits = _search_ddgs(f"{term} site:ko.wikipedia.org OR site:en.wikipedia.org OR site:namu.wiki", limit=2)
        for h in hits:
            dom = extract_domain(h.get("url", ""))
            if _is_domain_in_set(dom, ENCYCLOPEDIA_DOMAINS) and (h.get("snippet") or "").strip():
                refs.append(
                    TermReference(
                        term=term,
                        summary=h["snippet"].strip()[:400],
                        source=dom,
                        url=h["url"],
                    )
                )
                break
    return refs


def _score_evidence_relevance(claim_text: str, ev_text: str) -> float:
    """2차 소스 후보가 주장을 얼마나 직접 검증하는지 결정론적 관련도 점수를 계산한다."""
    c_nouns = set(re.findall(r"[가-힣]{2,}|[A-Za-z]{3,}", (claim_text or "").lower()))
    e_nouns = set(re.findall(r"[가-힣]{2,}|[A-Za-z]{3,}", (ev_text or "").lower()))
    c_nums = set(re.findall(r"\d+(?:\.\d+)?%?", claim_text or ""))
    e_nums = set(re.findall(r"\d+(?:\.\d+)?%?", ev_text or ""))
    noun_overlap = len(c_nouns & e_nouns)
    num_overlap = len(c_nums & e_nums)
    return float(noun_overlap * 1.5 + num_overlap * 2.5)


def collect_independent_evidence(
    claims: Sequence[str],
    exclude_domain: Union[str, Sequence[str], Set[str]],
    max_per_claim: int = 2,
    methodology_id: str = "",
) -> List[EvidenceItem]:
    """
    [2차 독립 증거 수집기]
    1차 출처 도메인(단일 또는 복수)과 일반 백과사전 도메인을 제외하고,
    전처리 방법론(methodology_id)에 맞춰 교차 검증 2차 소스를 점수화하여 매칭한다.
    """
    if isinstance(exclude_domain, str):
        excl_list = [exclude_domain.lower().removeprefix("www.")] if exclude_domain else []
    else:
        excl_list = [str(d).lower().removeprefix("www.") for d in exclude_domain if d]
    evidences: List[EvidenceItem] = []
    ev_seq = 1

    methodology_suffix = {
        "ARG_COUNTER_CHECK": "반론 한계 비판",
        "NUMERIC_BENCHMARK_AUDIT": "벤치마크 원문 기준",
        "TERM_DEFINITION_CROSSCHECK": "공식 문서 사례",
        "QUOTE_CONTEXT_CHECK": "인터뷰 원문 발언",
        "TIMELINE_LINEAGE_CHECK": "공식 발표 일정",
    }.get(methodology_id, "")

    for idx, claim in enumerate(claims, 1):
        query = _build_claim_query(claim)
        if not query:
            continue

        candidates = _search_ddgs(query, limit=6)
        candidates.extend(_search_google_news_rss(query, limit=4))
        if methodology_suffix:
            candidates.extend(_search_ddgs(f"{query} {methodology_suffix}", limit=4))

        scored_candidates: List[EvidenceItem] = []
        seen_domains: Set[str] = set()
        for c in candidates:
            url = c["url"]
            dom = extract_domain(url)
            if not dom or "news.google.com" in dom:
                continue
            # 핵심 가드 1: 1차 출처 도메인(전체) 절대 제외
            if any(dom == ex or dom.endswith("." + ex) or ex.endswith("." + dom) for ex in excl_list):
                continue
            # 핵심 가드 2: 백과사전은 용어 참조로 분리하고, 2차 증거에서는 제외
            if _is_domain_in_set(dom, ENCYCLOPEDIA_DOMAINS):
                continue
            if dom in seen_domains:
                continue

            body = fetch_clean_text(url, timeout=8)
            snippet = (c.get("snippet") or "").strip()
            ev_text = body[:3500] if len(body) >= 100 else snippet
            if len(ev_text) < 30:
                continue

            full_text = f"{c['title']}. {ev_text}".strip()
            score = _score_evidence_relevance(claim, full_text)
            if score < 3.0:
                continue

            seen_domains.add(dom)
            scored_candidates.append(
                EvidenceItem(
                    id="",
                    claim_index=idx,
                    title=c["title"],
                    url=url,
                    domain=dom,
                    text=full_text,
                    match_score=score,
                )
            )

        scored_candidates.sort(key=lambda item: item.match_score, reverse=True)
        for item in scored_candidates[:max_per_claim]:
            item.id = f"EV-EXT-{ev_seq}"
            evidences.append(item)
            ev_seq += 1

    return evidences
