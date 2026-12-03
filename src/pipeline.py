"""
pipeline.py - News-Pink Markdown Pipeline Orchestrator
prompts/news/news-pink.pipeline.md 명세에 따라 실행:
  Stage 1: 1차 주제어 뉴스 수집 (collector.collect_by_topic)
  Stage 2: LLM 주장 분리 (prompts/news/collect-verify.prompt.md)
  Stage 3: 2차 독립 외부 증거 수집 (collector.collect_independent_evidence, 1차 도메인 제외)
  Stage 4: Python 결정론적 판정 (verifier.verify_claims, Zero LLM)
  Stage 5: 핑크 리듬 챗 출력 (prompts/pink/rhythm.prompt.md)
"""
import argparse
import datetime
import hashlib
import json
import pathlib
import re
import sys
from typing import List

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import collector  # noqa: E402
import runtime  # noqa: E402
import verifier  # noqa: E402


def parse_claims_json(raw_response: str, fallback_text: str) -> List[str]:
    m = re.search(r"\[.*\]", raw_response or "", re.DOTALL)
    if m:
        try:
            arr = json.loads(m.group(0))
            if isinstance(arr, list):
                cleaned = [str(x).strip() for x in arr if len(str(x).strip()) >= 10]
                if cleaned:
                    return cleaned[:5]
        except Exception:
            pass
    # 결정론적 문장 분리 폴백
    sents = [s.strip() for s in re.split(r"(?<=[.!?다])\s+", fallback_text or "") if len(s.strip()) >= 15]
    return sents[:5]


def run_pipeline(topic: str, user_mood: str = "호기심", dry_run: bool = False):
    print(f"=== [News-Pink Pipeline] Topic: {topic} ===")

    # Stage 1: Primary Collection
    articles = collector.collect_by_topic(topic, limit=1)
    if not articles:
        raise RuntimeError(f"1차 기사를 수집하지 못했습니다: {topic}")
    art = articles[0]
    print(f"[Stage 1] 1차 기사 확보: {art.title} ({art.domain})")

    # Stage 2: Claim Extraction via collect-verify.prompt.md
    claim_prompt = ROOT / "prompts" / "news" / "collect-verify.prompt.md"
    if dry_run:
        claims = parse_claims_json("", art.text)
    else:
        ext_res = runtime.run(
            claim_prompt,
            {"source_url": art.url, "raw_text": art.text[:3500]},
            dry_run=False,
        )
        claims = parse_claims_json(ext_res.get("response", ""), art.text)
    print(f"[Stage 2] 추출된 주장 ({len(claims)}건):")
    for i, c in enumerate(claims, 1):
        print(f"   C{i}: {c}")

    # Stage 3: Secondary Independent Evidence Collection (exclude primary domain)
    evidences = collector.collect_independent_evidence(
        claims=claims,
        exclude_domain=art.domain,
        max_per_claim=2,
    )
    ext_domains = sorted({ev.domain for ev in evidences})
    print(f"[Stage 3] 2차 독립 증거 수집: {len(evidences)}건 (고유 외부 도메인 {len(ext_domains)}곳: {ext_domains})")

    # Stage 4: Deterministic Verification (Zero LLM)
    ledger = verifier.verify_claims(
        claims=claims,
        evidences=evidences,
        primary_url=art.url,
        primary_domain=art.domain,
    )
    print(f"[Stage 4] 결정론적 판정: {ledger['overall_decision']} | 요약: {ledger['summary']}")
    for row in ledger["claims"]:
        print(f"   - {row['claim_id']} [{row['verdict']}] ({row['reason']}) -> {row['human_decision']}")

    # Stage 5: Pink Rhythm Synthesis via prompts/pink/rhythm.prompt.md
    verified_lines = [
        f"- [{r['verdict']}] {r['claim']} (근거 도메인: {', '.join(r['matched_domains']) or '없음'})"
        for r in ledger["claims"]
    ]
    news_insight = (
        f"주제: {topic}\n"
        f"1차 출처: {art.title} ({art.domain})\n"
        f"결정론적 검증 결과 ({ledger['overall_decision']}):\n"
        + "\n".join(verified_lines)
    )
    pink_prompt = ROOT / "prompts" / "pink" / "rhythm.prompt.md"
    pink_res = runtime.run(
        pink_prompt,
        {"news_insight": news_insight, "user_mood": user_mood},
        dry_run=dry_run,
    )

    run_id = hashlib.sha256(f"{topic}|{art.url}|{ledger['timestamp']}".encode("utf-8")).hexdigest()[:12]
    pipeline_out = {
        "run_id": run_id,
        "topic": topic,
        "user_mood": user_mood,
        "primary_article": {"title": art.title, "url": art.url, "domain": art.domain},
        "claims": claims,
        "ledger": ledger,
        "pink_response": pink_res.get("response", ""),
        "at": datetime.datetime.now().isoformat(),
    }
    (ROOT / "runs").mkdir(exist_ok=True)
    out_file = ROOT / "runs" / f"pipeline_{run_id}.json"
    out_file.write_text(json.dumps(pipeline_out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[Stage 5] 핑크 리듬 응답:\n{pink_res.get('response', '(dry-run)')}")
    print(f"\n[+] 파이프라인 로그 저장: {out_file}")
    return pipeline_out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Runvil News-Pink Markdown Pipeline")
    parser.add_argument("--topic", required=True, help="주제어 또는 1차 기사 URL")
    parser.add_argument("--mood", default="호기심", help="사용자 무드")
    parser.add_argument("--dry-run", action="store_true", help="LLM 호출 생략")
    args = parser.parse_args()
    run_pipeline(topic=args.topic, user_mood=args.mood, dry_run=args.dry_run)
