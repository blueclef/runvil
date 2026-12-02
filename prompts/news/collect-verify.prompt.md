News Collect -> Verify
입력: {source_url, raw_text}
출력: JSON {claim, evidence, verdict, confidence, sources}
규칙: 근거 없는 단정은 금지, 출처 없는 문장은 verdict=unverified
model: gateway/default
temperature: 0.2
1. 수집 요약
2. 검증 (출처 대조)
3. 인사이트 (왜 중요한지 한 문장)
