# News Collect & Verify
# 입력: {source_url, raw_text}
# 출력: {fact, evidence, confidence}
# 규칙: 근거 없으면 '확인 안 됨', 출처 2개 이상 안 맞으면 넘어가지 마
---
model: gateway/default
temperature: 0.2
---
## 검증
원문에서 팩트만 뽑고, 근거를 같이 적을 것.

Source: {source_url}
Text: {raw_text}
