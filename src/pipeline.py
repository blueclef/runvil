"""
pipeline.py - News Harness Markdown Pipeline Orchestrator
prompts/news/news-pink.pipeline.md 명세에 따라 실행:
  Stage 1: 상관검색어 확장·출처 라우팅 & 코사인 유사도 기반 5건+ 1차 문건 수집 (collector.collect_correlated_primary_sources)
  Stage 2A: 수집 문건별 개별 요약 (prompts/news/summarize-article.prompt.md)
  Stage 2B: 핵심 주장 3가지 선별 및 요약 (prompts/news/summarize-top3.prompt.md)
  Stage 3: 용어 백과사전 참조 + 2차 독립 외부 증거 매칭 (collector.lookup_encyclopedia_terms, collector.collect_independent_evidence)
  Stage 4: Python 결정론적 정규식 원문 대조 및 판정 (verifier.verify_claims, Zero LLM)
  Stage 5: DuckDB(data/harness.duckdb) 저장 + 로컬 옵시디언 아카이브 (duckdb_saver, obsidian_saver)
"""
import argparse
import datetime
import hashlib
import json
import pathlib
import re
import sys
from typing import Any, Dict, List, Tuple

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import collector  # noqa: E402
import duckdb_saver  # noqa: E402
import obsidian_saver  # noqa: E402
import runtime  # noqa: E402
import verifier  # noqa: E402


def _extractive_summary(text: str, max_sents: int = 2) -> str:
    sents = [s.strip() for s in re.split(r"(?<=[.!?다])\s+", text or "") if len(s.strip()) >= 15]
    return " ".join(sents[:max_sents])[:320] or (text or "")[:240]


def _parse_top3_json(raw_response: str, articles: List[collector.Article]) -> Tuple[str, List[Dict[str, Any]]]:
    m = re.search(r"\{.*\}", raw_response or "", re.DOTALL)
    if m:
        try:
            obj = json.loads(m.group(0))
            items = obj.get("top_3_claims") or []
            cleaned: List[Dict[str, Any]] = []
            for it in items:
                if isinstance(it, dict) and str(it.get("claim") or "").strip():
                    cleaned.append({
                        "claim": str(it["claim"]).strip(),
                        "summary": str(it.get("summary") or "").strip(),
                        "source_domains": [str(d) for d in (it.get("source_domains") or [])],
                    })
            if cleaned:
                synth = str(obj.get("overall_synthesis") or "").strip()
                return synth, cleaned[:3]
        except Exception:
            pass

    # 결정론적 폴백: 상위 3개 문건의 핵심 문장 추출
    fallback_items: List[Dict[str, Any]] = []
    for art in articles[:3]:
        claim_sent = _extractive_summary(art.text, max_sents=1) or art.title
        fallback_items.append({
            "claim": claim_sent,
            "summary": art.summary or _extractive_summary(art.text, max_sents=2),
            "source_domains": [art.domain],
        })
    synth = " / ".join(art.summary or art.title for art in articles[:3])[:400]
    return synth, fallback_items


def run_pipeline(topic: str, min_primary: int = 5, dry_run: bool = False, save_obsidian: bool = True):
    print(f"=== [News Harness Pipeline] Topic: {topic} ===")

    # Stage 1: Correlated Query Routing + Cosine Similarity Primary Collection (5+)
    articles, routed_queries = collector.collect_correlated_primary_sources(
        topic=topic,
        min_count=min_primary,
        use_embeddings=not dry_run,
    )
    if not articles:
        raise RuntimeError(f"1차 기사를 수집하지 못했습니다: {topic}")

    print(f"[Stage 1] 검색어 라우팅 ({len(routed_queries)}개) -> 1차 출처 {len(articles)}건 확보:")
    for rq in routed_queries:
        print(f"   * [{rq['channel']}] '{rq['query']}' ({rq['rationale']})")
    for i, a in enumerate(articles, 1):
        print(f"   P{i} [sim={a.cosine_similarity:.4f}] ({a.domain} | {a.route_channel}) {a.title}")

    # Stage 2A: Individual Summary for each collected primary article
    sum_prompt = ROOT / "prompts" / "news" / "summarize-article.prompt.md"
    for i, art in enumerate(articles, 1):
        if dry_run:
            art.summary = _extractive_summary(art.text, max_sents=2)
        else:
            res = runtime.run(
                sum_prompt,
                {
                    "topic": topic,
                    "title": art.title,
                    "domain": art.domain,
                    "raw_text": art.text[:2200],
                },
                dry_run=False,
            )
            art.summary = (res.get("response") or "").strip() or _extractive_summary(art.text, max_sents=2)
        print(f"[Stage 2A] P{i} 요약: {art.summary[:90]}...")

    # Stage 2B: Select & Summarize Top 3 Core Claims across all primary sources
    articles_digest = "\n\n".join(
        f"[P{i}] ({a.domain}, sim={a.cosine_similarity:.4f}, 검색어='{a.matched_query}') {a.title}\n요약: {a.summary}"
        for i, a in enumerate(articles, 1)
    )
    top3_prompt = ROOT / "prompts" / "news" / "summarize-top3.prompt.md"
    if dry_run:
        overall_synthesis, top3_items = _parse_top3_json("", articles)
    else:
        top3_res = runtime.run(
            top3_prompt,
            {"topic": topic, "articles_digest": articles_digest},
            dry_run=False,
        )
        overall_synthesis, top3_items = _parse_top3_json(top3_res.get("response", ""), articles)

    claims = [it["claim"] for it in top3_items[:3]]
    print(f"[Stage 2B] 선별된 핵심 주장 3가지 (종합: {overall_synthesis[:80]}...):")
    for i, it in enumerate(top3_items[:3], 1):
        print(f"   C{i}: {it['claim']}")
        if it.get("summary"):
            print(f"       요약: {it['summary']}")

    # Stage 3A: Encyclopedia Term Reference
    terms = collector.extract_unfamiliar_terms(topic, claims, max_terms=5)
    term_refs = collector.lookup_encyclopedia_terms(terms)
    print(f"[Stage 3A] 용어 백과사전 참조: {len(term_refs)}건 (대상 용어: {terms})")
    for tr in term_refs:
        print(f"   - {tr.term} ({tr.source}): {tr.summary[:70]}...")

    # Stage 3B: Secondary Independent Evidence Matching (exclude ALL primary domains + encyclopedia domains)
    primary_domains = sorted({a.domain for a in articles if a.domain})
    evidences = collector.collect_independent_evidence(
        claims=claims,
        exclude_domain=primary_domains,
        max_per_claim=2,
    )
    ext_domains = sorted({ev.domain for ev in evidences})
    print(f"[Stage 3B] 2차 독립 증거 매칭: {len(evidences)}건 (고유 외부 도메인 {len(ext_domains)}곳: {ext_domains})")

    # Stage 4: Deterministic Regex & Claim Verification (Zero LLM)
    ledger = verifier.verify_claims(
        claims=claims,
        evidences=evidences,
        primary_url=articles[0].url,
        primary_domain=primary_domains,
    )
    print(f"[Stage 4] 결정론적 판정: {ledger['overall_decision']} | 요약: {ledger['summary']}")
    for row in ledger["claims"]:
        print(f"   - {row['claim_id']} [{row['verdict']}] ({row['reason']}) -> {row['human_decision']}")
        for rc in row.get("regex_comparisons") or []:
            print(f"      * [{rc['kind']}] '{rc['raw_token']}' -> {rc['status']} (매칭 소스 {len(rc['evidence_matches'])}건)")

    run_id = hashlib.sha256(f"{topic}|{articles[0].url}|{ledger['timestamp']}".encode("utf-8")).hexdigest()[:12]
    pipeline_out = {
        "run_id": run_id,
        "topic": topic,
        "routed_queries": routed_queries,
        "primary_article": {
            "title": articles[0].title,
            "url": articles[0].url,
            "domain": articles[0].domain,
        },
        "primary_articles": [
            {
                "title": a.title,
                "url": a.url,
                "domain": a.domain,
                "cosine_similarity": a.cosine_similarity,
                "matched_query": a.matched_query,
                "route_channel": a.route_channel,
                "summary": a.summary,
            }
            for a in articles
        ],
        "overall_synthesis": overall_synthesis,
        "top_3_claims": top3_items[:3],
        "claims": claims,
        "term_references": [
            {"term": t.term, "summary": t.summary, "source": t.source, "url": t.url}
            for t in term_refs
        ],
        "ledger": ledger,
        "at": datetime.datetime.now().isoformat(),
    }
    # Stage 5: Obsidian Archive + DuckDB Persistence (replaces runs/*.json)
    if save_obsidian:
        obs_path = obsidian_saver.save_pipeline_to_obsidian(pipeline_out)
        pipeline_out["obsidian_path"] = str(obs_path)
        print(f"[Stage 5] 옵시디언 저장 완료: {obs_path}")

    db_path = duckdb_saver.save_pipeline_to_duckdb(pipeline_out)
    pipeline_out["duckdb_path"] = str(db_path)
    print(f"[Stage 5] DuckDB 저장 완료: {db_path}")
    return pipeline_out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Runvil News Harness Markdown Pipeline")
    parser.add_argument("--topic", required=True, help="주제어 또는 1차 기사 URL")
    parser.add_argument("--min-primary", type=int, default=5, help="최소 1차 출처 수집 건수 (기본 5)")
    parser.add_argument("--dry-run", action="store_true", help="LLM/임베딩 호출 생략")
    parser.add_argument("--no-obsidian", action="store_true", help="로컬 옵시디언 자동 저장 생략")
    args = parser.parse_args()
    run_pipeline(
        topic=args.topic,
        min_primary=args.min_primary,
        dry_run=args.dry_run,
        save_obsidian=not args.no_obsidian,
    )
