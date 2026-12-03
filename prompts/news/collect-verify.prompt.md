# News Claim Extractor (1차 원문 → 검증 전 주장 분리)
# 입력: {source_url, raw_text}
# 출력: JSON 배열 ["주장 1", "주장 2", ...]
# 규칙:
#   1. 원문을 그대로 '팩트'로 확정하거나 신뢰도(Confidence)를 스스로 매기지 말 것.
#   2. 외부 교차 검증이 필요한 핵심 사실 주장(수치, 날짜, 출시/발표, 인과)만 3~5개의 짧은 문장으로 뽑을 것.
#   3. 반드시 JSON 문자열 배열만 출력할 것.
---
model: gateway/default
temperature: 0.1
---
## 주장 추출 지시
아래 1차 출처 기사에서 외부 교차 검증이 필요한 핵심 주장(Claim)만 최대 5개 추출해 JSON 배열로 출력하라.
자기 출처를 근거로 삼거나 판정하지 마라.

Source: {source_url}
Text: {raw_text}
