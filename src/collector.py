"""
collector.py - 1차 주제어 뉴스 수집기 & 2차 독립 외부 증거 수집기
MIT License - Zero Circular Grounding (2차 증거 수집 시 1차 출처 도메인 엄격 제외)
"""
import html as html_lib
import re
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence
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


@dataclass
class EvidenceItem:
    id: str
    claim_index: int
    title: str
    url: str
    domain: str
    text: str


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


def fetch_clean_text(url: str, timeout: int = 12) -> str:
    """Fetches URL and extracts clean main body text via trafilatura / bs4 / regex fallback."""
    if not url or not url.startswith(("http://", "https://")):
        return ""
    try:
        import trafilatura

        downloaded = trafilatura.fetch_url(url)
        if downloaded:
            txt = trafilatura.extract(downloaded, include_comments=False, include_tables=True) or ""
            if len(txt.strip()) >= 120:
                return re.sub(r"\s+", " ", txt).strip()
    except Exception:
        pass

    try:
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            ctype = (resp.headers.get("content-type") or "").lower()
            if "html" not in ctype and "text/plain" not in ctype:
                return ""
            raw_html = resp.read().decode("utf-8", errors="ignore")
    except Exception:
        return ""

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


def _search_google_news_rss(query: str, limit: int = 8) -> List[Dict[str, str]]:
    encoded = urllib.parse.quote(query)
    rss_url = f"https://news.google.com/rss/search?q={encoded}&hl=ko&gl=KR&ceid=KR:ko"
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


def _build_claim_query(claim_text: str) -> str:
    """주장 문장에서 검색용 핵심 키워드(영문·한글 명사·수치) 최대 6개 추출."""
    tokens = re.findall(r"[A-Za-z0-9.%-]{2,}|[가-힣]{2,}", claim_text)
    stop = {"있다", "했다", "한다", "이다", "것이다", "통해", "대한", "위해", "있는", "최근", "업계", "학계", "발표"}
    picked = [t for t in tokens if t not in stop]
    return " ".join(picked[:6])


def collect_independent_evidence(
    claims: Sequence[str],
    exclude_domain: str,
    max_per_claim: int = 2,
) -> List[EvidenceItem]:
    """
    [2차 독립 증거 수집기]
    1차 출처 도메인(exclude_domain)을 엄격히 제외하고, 각 주장에 대한 외부 독립 출처를 수집한다.
    """
    excl = (exclude_domain or "").lower().removeprefix("www.")
    evidences: List[EvidenceItem] = []
    ev_seq = 1

    for idx, claim in enumerate(claims, 1):
        query = _build_claim_query(claim)
        if not query:
            continue

        candidates = _search_ddgs(query, limit=6)
        if len(candidates) < max_per_claim:
            candidates.extend(_search_google_news_rss(query, limit=5))

        found_for_claim = 0
        seen_domains = set()
        for c in candidates:
            url = c["url"]
            dom = extract_domain(url)
            if not dom or "news.google.com" in dom:
                continue
            # 핵심 가드: 1차 출처 도메인은 2차 증거에서 절대 제외
            if excl and (dom == excl or dom.endswith("." + excl) or excl.endswith("." + dom)):
                continue
            if dom in seen_domains:
                continue

            body = fetch_clean_text(url, timeout=8)
            snippet = (c.get("snippet") or "").strip()
            ev_text = body[:1200] if len(body) >= 100 else snippet
            if len(ev_text) < 30:
                continue

            seen_domains.add(dom)
            evidences.append(
                EvidenceItem(
                    id=f"EV-EXT-{ev_seq}",
                    claim_index=idx,
                    title=c["title"],
                    url=url,
                    domain=dom,
                    text=f"{c['title']}. {ev_text}".strip(),
                )
            )
            ev_seq += 1
            found_for_claim += 1
            if found_for_claim >= max_per_claim:
                break

    return evidences
