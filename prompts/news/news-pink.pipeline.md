# News Harness Markdown Pipeline Spec (No Pink Step)
# 실행기: src/pipeline.py --topic "<주제어 또는 기사 URL>" [--min-primary 5]
---
pipeline: news-harness
version: "0.5.0"
---

## Stage 1: Collect & Normalize (`src/collector.py:collect_correlated_primary_sources`)
- Input: `{topic}`, `min_count=5`
- Action: 상관검색어 확장·채널 라우팅 후 코사인 유사도 기반으로 5건 이상의 1차 문건을 수집하고 `event_id`를 부여한다.

## Stage 1.5: Content Structure Classifier & Methodology Routing (`src/structure_classifier.py`)
- Input: 수집된 1차 문건들의 제목·본문
- Action: 각 문건의 내용구조(`주제 + 논거1, 논거2...`, `보도자료/발표형`, `해설/개념형`, `인용/인터뷰형`, `단신/속보형`)와 제목-본문 괴리 여부를 판정하고, 전처리 결과에 따라 후속 검증 방법론을 분기한다:
  - `ARG_COUNTER_CHECK` (논거 분해·반론 대조)
  - `NUMERIC_BENCHMARK_AUDIT` (수치·기준 감사)
  - `TERM_DEFINITION_CROSSCHECK` (용어·정의 교차검증)
  - `QUOTE_CONTEXT_CHECK` (발언 원문·맥락 대조)
  - `TIMELINE_LINEAGE_CHECK` (시점·출처 계보 검증)

## Stage 2: Whole Summary & Claim Split (`prompts/news/summarize-article.prompt.md`, `prompts/news/summarize-top3.prompt.md`)
- Stage 2A: 5건 이상 1차 문건 개별 요약.
- Stage 2B: 전체 요약 및 검증 대상 핵심 주장 3가지 선별 + `[사실]/[수치]/[인과]/[전망/평가]/[인용]` 유형 태깅 및 하위 검증 질문 생성.

## Stage 3: Verify Plan (Planner) & Execute (`src/collector.py`)
- 전처리 방법론 체크리스트에 맞춰 용어 백과사전 참조(`lookup_encyclopedia_terms`)와 방법론별 2차 독립 외부 증거(`collect_independent_evidence`, 1차 출처·백과사전 도메인 제외)를 수집한다.

## Stage 4: Deterministic 3-Tier Verdict & Insight (`src/verifier.py`)
- 3단계 판정(`승인 Approved` / `불충분 Insufficient` / `보류 Hold`), 숫자·날짜 정규식 원문 대조, 탐색 도메인 기록, 유효기간(`valid_until`)을 산출하고, 보류 주장을 제외한 인사이트를 생성한다.

## Stage 5: Obsidian & DuckDB Archive (`src/obsidian_saver.py`, `src/duckdb_saver.py`)
- 로컬 옵시디언(`Projects/뉴스 하네스`) 및 `data/harness.duckdb`에 저장한다. (핑크 변환 단계 없음)
