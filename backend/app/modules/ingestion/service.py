"""
M01 — Article Ingestion and Provenance Service
==============================================
Accepts URLs, manually pasted text, or structured fixtures.
Guarantees:
  - Immutable raw_content preservation
  - Reproducible SHA-256 content_hash and exact duplicate detection
  - SSRF protection blocking non-HTTP(S) schemes, localhost, loopback, link-local, and RFC1918 private IPs
  - Explicit distinction between LIVE_HTTP, MANUAL_TEXT, and FIXTURE acquisition modes
  - Preserves retrieval failures cleanly without crashing downstream analysis records
"""
from __future__ import annotations

import datetime
import html as html_lib
import ipaddress
import json
import pathlib
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, Optional, Tuple

from backend.app.contracts import Article, compute_content_hash

ADAPTER_VERSION = "m01-ingestion-1.0.0"
MAX_CONTENT_BYTES = 2 * 1024 * 1024  # 2 MiB hard cap
DEFAULT_TIMEOUT_SEC = 10.0

_BLOCKED_HOSTNAMES = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}


def _is_blocked_ip(ip_str: str) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return True
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_safe_url(url: str, resolve_dns: bool = False) -> str:
    """
    Validates that a URL is HTTP(S) and does not target loopback, link-local,
    or private-network addresses (SSRF defense). Raises ValueError('SSRF_BLOCKED: ...').
    """
    raw = (url or "").strip()
    if not raw:
        raise ValueError("SSRF_BLOCKED: empty URL")
    parsed = urllib.parse.urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"SSRF_BLOCKED: unsupported scheme '{parsed.scheme}'")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("SSRF_BLOCKED: missing hostname")
    if host in _BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
        raise ValueError(f"SSRF_BLOCKED: blocked hostname '{host}'")

    # Direct IP literal check
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None

    if ip is not None:
        if _is_blocked_ip(host):
            raise ValueError(f"SSRF_BLOCKED: private/loopback/link-local IP '{host}'")
    elif resolve_dns:
        try:
            infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
            for info in infos:
                ip_addr = info[4][0]
                if _is_blocked_ip(ip_addr):
                    raise ValueError(f"SSRF_BLOCKED: '{host}' resolved to blocked IP '{ip_addr}'")
        except socket.gaierror as ge:
            raise ValueError(f"SSRF_BLOCKED: DNS resolution failed for '{host}': {ge}") from ge
    return raw


def ingest_text(
    raw_content: str,
    title: Optional[str] = None,
    requested_url: Optional[str] = None,
    final_url: Optional[str] = None,
    published_at: Optional[datetime.datetime] = None,
    source_metadata: Optional[Dict[str, Any]] = None,
    acquisition_mode: str = "MANUAL_TEXT",
    article_id: Optional[str] = None,
) -> Article:
    """Creates an immutable M01 Article from manually supplied text without modifying raw_content."""
    content_hash = compute_content_hash(raw_content)
    aid = article_id or f"ART-{content_hash[:12]}"
    return Article(
        id=aid,
        requested_url=requested_url,
        final_url=final_url or requested_url,
        title=title,
        raw_content=raw_content,
        published_at=published_at,
        collected_at=datetime.datetime.now(datetime.timezone.utc),
        content_hash=content_hash,
        source_metadata=dict(source_metadata or {}),
        provenance={
            "adapter": "m01_ingestion",
            "adapter_version": ADAPTER_VERSION,
            "acquisition_mode": acquisition_mode,
            "retrieval_status": "OK",
        },
    )


def ingest_fixture(path: pathlib.Path) -> Article:
    """Loads a structured fixture JSON article and labels acquisition_mode='FIXTURE'."""
    payload = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
    pub_raw = payload.get("published_at")
    pub_dt = datetime.datetime.fromisoformat(pub_raw) if isinstance(pub_raw, str) and pub_raw else None
    return ingest_text(
        raw_content=payload["raw_content"],
        title=payload.get("title"),
        requested_url=payload.get("requested_url"),
        final_url=payload.get("final_url"),
        published_at=pub_dt,
        source_metadata={**(payload.get("source_metadata") or {}), "fixture_file": pathlib.Path(path).name},
        acquisition_mode="FIXTURE",
        article_id=payload.get("id"),
    )


def _extract_html_title_and_text(raw_html: str, url: str) -> Tuple[Optional[str], str]:
    """Extracts clean article title and body from raw HTML using trafilatura with regex fallback."""
    title: Optional[str] = None
    m_title = re.search(r"<title[^>]*>(.*?)</title>", raw_html, re.IGNORECASE | re.DOTALL)
    if m_title:
        title = html_lib.unescape(re.sub(r"\s+", " ", m_title.group(1)).strip())

    clean_text = ""
    try:
        import trafilatura
        extracted = trafilatura.extract(raw_html, url=url, include_comments=False, include_tables=False)
        if extracted and len(extracted.strip()) >= 40:
            clean_text = extracted.strip()
    except Exception:
        clean_text = ""

    if not clean_text:
        no_script = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", raw_html, flags=re.IGNORECASE | re.DOTALL)
        stripped = html_lib.unescape(re.sub(r"<[^>]+>", " ", no_script))
        clean_text = re.sub(r"\s+", " ", stripped).strip()
    return title, clean_text


def _default_http_fetcher(url: str, timeout: float = DEFAULT_TIMEOUT_SEC) -> Tuple[str, str, Dict[str, Any]]:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
            "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        final_url = resp.geturl()
        raw_bytes = resp.read(MAX_CONTENT_BYTES + 1)
        if len(raw_bytes) > MAX_CONTENT_BYTES:
            raise ValueError(f"Content exceeds {MAX_CONTENT_BYTES} byte limit")
        charset = resp.headers.get_content_charset() or "utf-8"
        raw_html = raw_bytes.decode(charset, errors="replace")
        content_type = resp.headers.get("Content-Type", "")
        parsed_title: Optional[str] = None
        if "html" in content_type.lower() or "<html" in raw_html[:500].lower() or "<body" in raw_html[:2000].lower():
            parsed_title, text = _extract_html_title_and_text(raw_html, final_url)
        else:
            text = raw_html.strip()
        meta = {
            "status_code": getattr(resp, "status", 200),
            "content_type": content_type,
            "title": parsed_title,
            "domain": urllib.parse.urlparse(final_url).hostname or "",
        }
        return text, final_url, meta


def ingest_url(
    url: str,
    title: Optional[str] = None,
    fetcher: Optional[Callable[[str], Tuple[str, str, Dict[str, Any]]]] = None,
    resolve_dns: bool = False,
) -> Tuple[Optional[Article], Dict[str, Any]]:
    """
    Retrieves an article URL through an isolated fetch adapter with SSRF checks.
    Returns (Article | None, status_record) so retrieval failures are stored cleanly without crashing.
    """
    safe_url = validate_safe_url(url, resolve_dns=resolve_dns)
    fetch_fn = fetcher or _default_http_fetcher
    try:
        raw_text, final_url, http_meta = fetch_fn(safe_url)
        if not (raw_text or "").strip():
            return None, {
                "requested_url": safe_url,
                "retrieval_status": "EMPTY_CONTENT",
                "acquisition_mode": "LIVE_HTTP",
                "error": "Retrieved body was empty",
            }
        art = ingest_text(
            raw_content=raw_text,
            title=title or http_meta.get("title"),
            requested_url=safe_url,
            final_url=final_url,
            source_metadata=http_meta,
            acquisition_mode="LIVE_HTTP",
        )
        return art, {
            "requested_url": safe_url,
            "final_url": final_url,
            "retrieval_status": "OK",
            "acquisition_mode": "LIVE_HTTP",
            "article_id": art.id,
        }
    except Exception as exc:
        return None, {
            "requested_url": safe_url,
            "retrieval_status": "FETCH_FAILED",
            "acquisition_mode": "LIVE_HTTP",
            "error": f"{type(exc).__name__}: {exc}",
        }


def detect_duplicate(article: Article, existing_hash_to_id: Dict[str, str]) -> Optional[str]:
    """Returns the existing article_id if exact content_hash already exists, else None."""
    return existing_hash_to_id.get(article.content_hash)
