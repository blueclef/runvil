# News Harness Markdown Pipeline Spec
# 실행기: src/pipeline.py --topic "<주제어 또는 기사 URL>" [--min-primary 5]
---
pipeline: news-harness
version: "0.4.0"
---

## Stage 1: Correlated Query Routing & Cosine Similarity Collection (`src/collector.py:collect_correlated_primary_sources`)
- Input: `{topic}`, `min_count=5`
- Action: 주제어로부터 상관검색어를 생성하고 채널(`google_news_rss`, `google_news_rss_en`, `ddgs_web`)로 라우팅한 뒤, 코사인 유사도(`nomic-embed-text` / 어휘 코사인) 기반으로 5건 이상의 1차 문건을 수집·정렬한다.

## Stage 2: Per-Article Summary & Top-3 Core Claim Selection (`prompts/news/summarize-article.prompt.md`, `prompts/news/summarize-top3.prompt.md`)
- Stage 2A: 수집된 5건 이상의 1차 문건을 각각 2문장으로 개별 요약한다.
- Stage 2B: 전체 요약을 바탕으로 사실 검증 대상이 될 **핵심 주장 3가지**를 선별하고 요약한다.

## Stage 3: Encyclopedia Reference & Secondary Source Matching (`src/collector.py`)
- Stage 3A (`lookup_encyclopedia_terms`): 주제어·선별된 핵심 주장 속 전문 용어를 위키백과 REST API 및 백과사전에서 조회한다.
- Stage 3B (`collect_independent_evidence`): **모든 1차 출처 도메인 및 백과사전 도메인을 제외**하고, 핵심 주장 3가지가 맞는지 교차 검증할 2차 소스를 관련도 점수로 매칭한다.

## Stage 4: Deterministic Regex & Claim Verification (`src/verifier.py:verify_claims`)
- Input: `{claims}`, `{evidences}`, `primary_domain={primary_domains}`
- Action: LLM을 사용하지 않고 Python 결정론적 규칙과 **날짜·숫자 정규식 원문 대조(`compare_regex_against_sources`)**로 판정한다.

## Stage 5: DuckDB & Obsidian Archive (`src/duckdb_saver.py`, `src/obsidian_saver.py`)
- Input: `pipeline_out` (라우팅·유사도 1차 출처 요약, 핵심 주장 3가지 요약, 검증 원장, 정규식 원문 대조표, 용어 참조, 2차 증거 목록)
- Action:
  1. `runs/*.json` 대신 `data/harness.duckdb`의 `runs`, `sources`, `claims`, `evidence` 테이블에 저장한다.
  2. `C:\Users\Kim Youngjune\myObsidian\Projects\뉴스 하네스` 폴더에 `YYYY-MM-DD_<제목>.md` 형식으로 저장한다.
