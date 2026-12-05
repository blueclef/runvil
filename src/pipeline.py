"""
pipeline.py - News Harness Markdown Pipeline Orchestrator (No Pink Step)
  Stage 1  : 수집 + 정규화 (상관검색어 라우팅 + 코사인 유사도 5건+ 1차 문건, event_id 부여)
  Stage 1.5: 내용구조 판정기 (주제 + 논거1, 논거2...) 및 전처리 방법론 라우팅 (structure_classifier)
  Stage 2  : 전체 요약 + 주장 분해 (문건별 개별 요약 -> 핵심 주장 3가지 + [사실]/[수치]/[인과]/[전망/평가]/[인용] 태깅)
  Stage 3  : 검증 기획(Planner) + 실행(백과사전 참조 + 방법론별 2차 독립 증거 매칭)
  Stage 4  : 결정론적 판정(승인/불충분/보류 + 숫자·날짜 정규식 원문 대조 + 유효기간) + 인사이트
  Stage 5  : 로컬 옵시디언 아카이브 + DuckDB(data/harness.duckdb) 저장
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
import fermi_estimator  # noqa: E402
import gate_handler  # noqa: E402
import obsidian_saver  # noqa: E402
import review_gate  # noqa: E402
import runtime  # noqa: E402
import structure_classifier  # noqa: E402
import trend_memory  # noqa: E402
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


def _build_insight(topic: str, methodology: Dict[str, Any], ledger: Dict[str, Any]) -> str:
    """보류(Hold) 주장은 제외하고 승인·불충분 판정 결과만을 근거로 안전한 인사이트를 생성한다."""
    approved = [r for r in ledger.get("claims", []) if r.get("status_3tier") == "approved"]
    insufficient = [r for r in ledger.get("claims", []) if r.get("status_3tier") == "insufficient"]
    held = [r for r in ledger.get("claims", []) if r.get("status_3tier") == "hold"]

    parts: List[str] = [
        f"'{topic}' 관련 1차 문건은 **{methodology['structure_label']}** 비중이 가장 높아 **{methodology['methodology_name']}**으로 검증했습니다."
    ]
    if approved:
        parts.append(
            f"독립 외부 출처로 교차 승인된 핵심 논점은 {len(approved)}건입니다: "
            + " / ".join(r["claim"] for r in approved)
        )
    if insufficient:
        parts.append(
            f"근거 보강이 필요한 불충분(Insufficient) 논점은 {len(insufficient)}건이며, 기준·조건·반론 추가 확인이 필요합니다."
        )
    if held:
        parts.append(
            f"보류(Hold) {len(held)}건은 출처 충돌 또는 외부 원문 부재로 사실 인용에서 제외했습니다."
        )
    return " ".join(parts)


def run_pipeline(topic: str, min_primary: int = 5, dry_run: bool = False, save_obsidian: bool = True):
    print(f"=== [News Harness Pipeline] Topic: {topic} ===")
    now_dt = datetime.datetime.now()

    # Stage 1: Collect + Normalize (Correlated Query Routing + Cosine Similarity 5+)
    articles, routed_queries = collector.collect_correlated_primary_sources(
        topic=topic,
        min_count=min_primary,
        use_embeddings=not dry_run,
    )
    if not articles:
        raise RuntimeError(f"1차 기사를 수집하지 못했습니다: {topic}")

    event_hash = hashlib.sha256(f"{topic}|{now_dt.strftime('%Y-%m-%d')}".encode("utf-8")).hexdigest()[:6].upper()
    event_id = f"{now_dt.strftime('%Y%m%d')}-{event_hash}"
    print(f"[Stage 1] Event {event_id} | 검색어 라우팅 ({len(routed_queries)}개) -> 1차 출처 {len(articles)}건 확보:")
    for i, a in enumerate(articles, 1):
        print(f"   P{i} [sim={a.cosine_similarity:.4f}] ({a.domain} | {a.route_channel}) {a.title}")

    # Stage 1.5: Content Structure Classifier (주제 + 논거1, 논거2...) & Methodology Routing
    structures = [
        structure_classifier.classify_article_structure(a.title, a.text, a.domain)
        for a in articles
    ]
    dominant_methodology = structure_classifier.choose_dominant_methodology(structures)
    print(
        f"[Stage 1.5] 내용구조 판정 -> 주 구조: {dominant_methodology['structure_label']} "
        f"| 적용 방법론: {dominant_methodology['methodology_name']} ({dominant_methodology['methodology_id']})"
    )
    for i, (a, st) in enumerate(zip(articles, structures), 1):
        gap_tag = " [제목-본문 괴리 주의]" if st.title_body_gap else ""
        print(f"   P{i} ({a.domain}): {st.structure_label} | 논거 {len(st.arguments)}개{gap_tag}")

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

    # Stage 2B: Whole Summary + Claim Split (Top 3 Core Claims with structure context)
    articles_digest = "\n\n".join(
        f"[P{i}] ({a.domain}, sim={a.cosine_similarity:.4f}, 구조={st.structure_label})\n"
        f"제목: {a.title}\n주제문: {st.thesis}\n"
        f"논거: {' | '.join(st.arguments[:2]) or '없음'}\n요약: {a.summary}"
        for i, (a, st) in enumerate(zip(articles, structures), 1)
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
    for it in top3_items[:3]:
        ctype = structure_classifier.classify_claim_type(it["claim"])
        it["claim_type"] = ctype["claim_type"]
        it["sub_check"] = ctype["sub_check"]

    print(f"[Stage 2B] 선별·분해된 핵심 주장 3가지:")
    for i, it in enumerate(top3_items[:3], 1):
        print(f"   C{i} [{it['claim_type']}]: {it['claim']}")
        print(f"       검증 질문: {it['sub_check']}")

    # Stage 3: Verify Plan (Planner) + Execute (Encyclopedia + Methodology-Routed 2nd Sources)
    terms = collector.extract_unfamiliar_terms(topic, claims, max_terms=5)
    term_refs = collector.lookup_encyclopedia_terms(terms)
    print(f"[Stage 3A] 용어 백과사전 참조: {len(term_refs)}건 (대상 용어: {terms})")

    primary_domains = sorted({a.domain for a in articles if a.domain})
    evidences = collector.collect_independent_evidence(
        claims=claims,
        exclude_domain=primary_domains,
        max_per_claim=2,
        methodology_id=dominant_methodology["methodology_id"],
    )
    ext_domains = sorted({ev.domain for ev in evidences})
    print(
        f"[Stage 3B] 방법론({dominant_methodology['methodology_id']}) 기반 2차 독립 증거 매칭: "
        f"{len(evidences)}건 (고유 외부 도메인 {len(ext_domains)}곳: {ext_domains})"
    )

    # Stage 4: Deterministic 3-Tier Verdict (승인/불충분/보류) + Regex Alignment + Insight
    ledger = verifier.verify_claims(
        claims=claims,
        evidences=evidences,
        primary_url=articles[0].url,
        primary_domain=primary_domains,
        methodology_id=dominant_methodology["methodology_id"],
    )
    insight = _build_insight(topic, dominant_methodology, ledger)
    print(
        f"[Stage 4] 3단계 판정: {ledger['overall_status_3tier'].upper()} "
        f"(요약: {ledger['summary_3tier']} | 유효기간: {ledger['valid_until']})"
    )
    for row in ledger["claims"]:
        print(
            f"   - {row['claim_id']} [{row['claim_type']}] -> {row['verdict_3tier']} "
            f"({row['reason']})"
        )
        for rc in row.get("regex_comparisons") or []:
            print(f"      * [{rc['kind']}] '{rc['raw_token']}' -> {rc['status']} (매칭 {len(rc['evidence_matches'])}건)")

    run_id = hashlib.sha256(f"{topic}|{articles[0].url}|{ledger['timestamp']}".encode("utf-8")).hexdigest()[:12]
    primary_articles_dicts = [
        {
            "title": a.title,
            "url": a.url,
            "domain": a.domain,
            "cosine_similarity": a.cosine_similarity,
            "matched_query": a.matched_query,
            "route_channel": a.route_channel,
            "summary": a.summary,
            "structure_type": st.structure_type,
            "structure_label": st.structure_label,
            "thesis": st.thesis,
            "arguments": st.arguments,
            "title_body_gap": st.title_body_gap,
            "methodology_name": st.methodology_name,
        }
        for a, st in zip(articles, structures)
    ]

    # Stage 4.5: DuckDB-connected Dual-Gate Review (Rule Gate + Exception Gate)
    thesis_line = overall_synthesis or (structures[0].thesis if structures else topic)
    workers_out = review_gate.evaluate_article_workers(
        thesis=thesis_line,
        ledger=ledger,
        primary_articles=primary_articles_dicts,
    )
    db_rules = duckdb_saver.load_review_rules(domain="article")
    db_exceptions = duckdb_saver.load_review_exceptions(domain="article")
    context_text = " ".join([thesis_line] + claims + [a.title for a in articles])
    claim_types = [str(r.get("claim_type") or "") for r in ledger.get("claims") or []]
    review_result = review_gate.review_with_dual_gates(
        thesis=thesis_line,
        domain="article",
        workers_output=workers_out,
        rules=db_rules,
        exceptions=db_exceptions,
        context_text=context_text,
        claim_types=claim_types,
        model_tier="MID",
    )
    handler_res = gate_handler.run_gate_pipeline(thesis_line, domain="ECON", max_fix=3)
    review_result["gate_handler"] = handler_res
    print(
        f"[Stage 4.5] 이중 게이트 검수 (DuckDB 규칙 {len(db_rules)}건 / 예외 {len(db_exceptions)}건): "
        f"RuleGate={'PASS' if review_result['rule_gate_passed'] else 'HOLD'} | "
        f"ExceptionGate={'PASS' if review_result['exception_gate_passed'] else 'HOLD'} | "
        f"Handler={handler_res['verdict']}(교정 {len(handler_res['fixes'])}건) "
        f"-> 최종 {review_result['verdict']} (Holds: {len(review_result['holds'])}건)"
    )

    # Stage 4.6: Trend Chunk Memory (패턴 매칭 및 사이클 단계 추정 — 사실 아닌 추정, 항상 HOLD)
    db_trend_patterns = duckdb_saver.load_trend_patterns()
    trend_chunk_text = " ".join([topic, thesis_line] + claims + [a.summary or a.title for a in articles])
    trend_res = trend_memory.analyze_trend_chunk(trend_chunk_text, patterns=db_trend_patterns)
    print(
        f"[Stage 4.6] 트렌드 청크 메모리 (추정·HOLD): 매칭 패턴 {len(trend_res['hits'])}건 "
        f"| 단계 추정: {trend_res['cycle_stage']['stage']}"
    )

    # Stage 4.7: Fermi Annotations (본문 아님 — 근거 불충분/보류 수치에 대한 주석란 가늠)
    fermi_notes = fermi_estimator.auto_fermi_annotations(ledger)
    print(f"[Stage 4.7] 페르미 추정 주석란 (본문 아님): {len(fermi_notes)}건 생성")

    pipeline_out = {
        "run_id": run_id,
        "event_id": event_id,
        "topic": topic,
        "routed_queries": routed_queries,
        "dominant_methodology": dominant_methodology,
        "primary_article": {
            "title": articles[0].title,
            "url": articles[0].url,
            "domain": articles[0].domain,
        },
        "primary_articles": primary_articles_dicts,
        "overall_synthesis": overall_synthesis,
        "top_3_claims": top3_items[:3],
        "claims": claims,
        "term_references": [
            {"term": t.term, "summary": t.summary, "source": t.source, "url": t.url}
            for t in term_refs
        ],
        "ledger": ledger,
        "review_result": review_result,
        "trend_memory": trend_res,
        "fermi_annotations": fermi_notes,
        "insight": insight,
        "at": now_dt.isoformat(),
    }

    # Stage 5: Obsidian Archive + DuckDB Persistence (No Pink Step)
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
