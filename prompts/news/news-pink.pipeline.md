# News-Pink Markdown Pipeline Spec
# 실행기: src/pipeline.py --topic "<주제어>" [--mood "<사용자 무드>"]
---
pipeline: news-pink
version: "0.2.0"
---

## Stage 1: Primary Topic Collection (`src/collector.py:collect_by_topic`)
- Input: `{topic}` (또는 단일 `{source_url}`)
- Action: 주제어에 해당하는 최신 1차 기사(제목, URL, 도메인, 본문)를 수집한다.

## Stage 2: Claim Extraction (`prompts/news/collect-verify.prompt.md` + `src/runtime.py`)
- Input: `{source_url}`, `{raw_text}`
- Action: 1차 기사에서 **검증 전 주장(Claim)**만 최대 5개 분리한다. (자가 판정/신뢰도 부여 금지)

## Stage 3: Secondary Independent Evidence Collection (`src/collector.py:collect_independent_evidence`)
- Input: `{claims}`, `exclude_domain={primary_domain}`
- Action: **1차 출처 도메인을 반드시 제외**하고, 각 주장을 뒷받침하거나 반박할 독립 외부 출처(2개 이상 목표)에서 증거(`Evidence`)를 수집한다.

## Stage 4: Deterministic Verdict (`src/verifier.py:verify_claims`)
- Input: `{claims}`, `{evidences}`, `primary_domain={primary_domain}`
- Action: LLM을 사용하지 않고 Python 결정론적 규칙으로 판정한다.
  - 외부 독립 출처 0개 또는 근거 미발견 → `Unverifiable`
  - 외부 독립 출처 1개만 일치 → `Partially Supported`
  - 외부 독립 출처 2개 이상 수치 충돌 → `Conflicting Evidence`
  - 외부 독립 출처 2개 이상 일치 → `Supported`

## Stage 5: Pink Rhythm Synthesis (`prompts/pink/rhythm.prompt.md` + `src/runtime.py`)
- Input: `{news_insight}` (Stage 4 판정 결과 요약), `{user_mood}`
- Action: 검증된 팩트와 미확인/해석을 분리하여 핑크 리듬 톤으로 한 번만 건네고 질문 하나로 끝낸다.
