"""
harness_config.py - v6. 전처리기 + REVERSED 상태 머신 설정.
순서: PREPROCESS(제목/구조) -> SUMMARIZE -> MEANING -> PLAN -> WORKERS -> CORRECT -> HUMAN
"""

HARNESS = {
    "preprocess": {
        "model": "gemma4-8k",
        "job": "본문을 읽기 전에, 제목과 글 구조를 먼저 분류한다. 이걸 건너뛰면 Stage0 요약이 제목에 끌려간다.",
        "outputs": ["title_role", "genre", "structure", "branch"],
        "title_roles": {
            "CLAIM_TITLE": "제목 자체가 주장이다. 제목을 테제로 착각 금지. 제목은 가설로 취급, 본문에서 받쳐주나 확인해야 함.",
            "FACT_TITLE": "제목 자체가 사실 보도다. 제목이 사실이면 출처/수치 검증 대상.",
            "QUESTION_TITLE": "제목이 질문이다. 답이 본문에 있나 확인. 답이 없으면 HOLD_INSUFFICIENT.",
            "HOOK_TITLE": "제목이 낚시/과장이다. 본문과 제목의 간격이 리스크. 제목을 그대로 쓰면 안 됨.",
        },
        "genres": {
            "FACT_REPORT": "사실 보도. 검증 대상 = 사실/수치/인용. 통과 기준 = 출처 있음 + 수치 원문 일치.",
            "CLAIM": "주장 글. 검증 대상 = 주장의 근거. 통과 기준 = 근거 1개 이상 + 반대 가설 검토됨.",
            "ARGUMENT": "논증. 테제 1개 + 논거 2-3개 + 반박 대응. 통과 기준 = 테제 유지 + 예시 2개 이상 + 반박 대응 1개.",
            "ESSAY": "에세이/칼럼. 경험 + 해석. 통과 기준 = '필자의 경험/해석임'이 명시됨. 사실 검증으로 바꾸면 안 됨.",
            "MIXED": "혼합. 사실 부분과 해석 부분을 분리해서 각각 다른 분기로 보낸다.",
        },
        "branches": {
            "AUTO_PASS": "사실 보도인데 출처+수치 일치, 또는 에세이인데 '해석임' 명시됨.",
            "HOLD_INSUFFICIENT": "확인할 근거가 부족하다. 출처 없음, 수치 없음, 답 없음.",
            "HOLD_UNDECIDED": "사실인지 해석인지 안 갈린다. 또는 제목이 주장인데 본문이 받쳐주지 않는다.",
            "HUMAN_GATE": "논증/주장 글. 테제 1개 + 예시 3개로 인간 게이트로 보낸다.",
        },
        "note": "전처리기는 검증하지 않는다. 분류만 한다. 분류가 틀리면 뒤의 모든 검증이 틀어진다.",
    },
    "stage0_summarize": {
        "model": "gemma4-8k",
        "job": "전처리 결과를 받아서 전체를 요약한다. 제목을 테제로 착각하지 않는다. 장르에 맞게 요약한다.",
        "output": ["thesis", "meaning", "why_it_matters"],
        "note": "사실 보도는 '핵심 사실 1줄'. 논증은 thesis 1줄. 에세이는 '필자의 관점 1줄'.",
    },
    "stage_memory": {
        "module": "memory",
        "db": "data/harness.duckdb",
        "tables": ["reference_sources", "number_defs", "number_cards", "glossary", "article_runs"],
        "job": "하네스 기억. 출처 검증과 숫자 정의를 DuckDB에서 읽는다. dict 파일이 아니라 DB가 진실이다.",
        "rule": "DB에 없는 출처는 UNVERIFIED. 없는 출처를 있는 것처럼 말하지 않는다.",
    },
    "stage_number_interpreter": {
        "module": "number_interpreter",
        "position": "JOINT 다음, PLAN 전. JOINT -> NUMBER -> PLAN -> WORKERS -> CORRECT -> HUMAN",
        "job": "숫자 의미 확보. 도메인별로 정의/단위/분모/시간기준을 결정적으로 제공한다.",
        "input": "본문 전문. 도메인 AUTO 판정. 도메인 확신 없으면 도메인을 인간에게 묻는다.",
        "output": ["number_cards", "domain", "gate"],
        "gate": "카드에 미분류가 하나라도 있으면 BLOCKED_NO_CONTEXT. PLAN으로 못 간다.",
        "domain_rule": "도메인 1위와 2위 점수가 동점이면 도메인 불명.",
    },
    "stage1_plan": {
        "job": "전처리 분기 + 테제에 따라 워커 배치를 바꾼다.",
        "max_tasks": 4,
        "workers": ["factcheck", "argument", "example", "redteam"],
        "method_by_branch": {
            "FACT_REPORT": "factcheck만 100% 투입.",
            "CLAIM": "factcheck + redteam 투입. argument는 근거 1개만.",
            "ARGUMENT": "factcheck + argument + example + redteam 전부 투입.",
            "ESSAY": "factcheck 투입 금지. argument는 '해석임' 명시 확인만.",
            "HOLD_INSUFFICIENT": "factcheck에 검색 캡 2배. 없는 근거를 만들어내지 않는다.",
            "HOLD_UNDECIDED": "factcheck 투입 금지. argument에게 '사실과 해석을 분리해'만 시킨다.",
        },
    },
    "stage2_workers": {
        "factcheck": {"job": "예시 숫자가 원문에 있나만 확인.", "max_search_per_worker": 2, "max_search_per_article": 8},
        "argument": {"job": "논거 추출, 근거/해석 분리.", "max_search_per_worker": 0},
        "example": {"job": "테제 체감용 예시 3개 선정.", "max_search_per_worker": 1},
        "redteam": {"job": "반대 가설 1개.", "max_search_per_worker": 1},
    },
    "stage3_correct": {
        "note": "보정은 테제를 고치는 게 아니라 예시/표현을 고친다. 모델 성능에 따라 예산을 차등한다.",
        "budget_by_performance": {
            "LOW": {"corrections": 8, "red_team_at": 8, "token_cap": "한도 내", "rule": "최대 8회 반복. 한도 다 쓰면 현재 best를 인간 게이트로."},
            "MID": {"corrections": 3, "red_team_at": 3, "token_cap": "한도 내", "rule": "최대 3회. 3회째는 반드시 redteam으로 사용."},
            "HIGH": {"corrections": 1, "red_team_at": 1, "token_cap": "1회분", "rule": "1회 고정. redteam 겸 보정."},
        },
        "default": "MID",
        "examples": {"LOW": "Gemma 4 8k 로컬, Qwen 27B 로컬", "MID": "Sonnet급", "HIGH": "최첨단 모델"},
    },
    "stage4_human": {
        "default": "REJECT",
        "unit": "thesis + examples",
        "batch": "article",
        "question": "이 테제를 이 예시들로 쓸 것인가?",
        "context_required": ["thesis", "meaning", "examples", "role", "if_removed", "risk"],
        "auto_reject_hours": 24,
        "requeue_limit": 1,
        "note": "인간은 숫자를 판단하지 않는다. 테제를 판단한다.",
    },
}

TRANSITIONS = {
    "NEW": ["PREPROCESSED"],
    "PREPROCESSED": ["SUMMARIZED", "HOLD_INSUFFICIENT", "HOLD_UNDECIDED"],
    "SUMMARIZED": ["PLANNED", "BLOCKED_NO_THESIS"],
    "PLANNED": ["WORKERS_DONE"],
    "WORKERS_DONE": ["CORRECTED"],
    "CORRECTED": ["HUMAN_QUEUED", "AUTO_PASS", "AUTO_REJECT", "BLOCKED_NO_CONTEXT"],
    "BLOCKED_NO_THESIS": ["PREPROCESSED"],
    "BLOCKED_NO_CONTEXT": ["PLANNED"],
    "HUMAN_QUEUED": ["PUBLISH", "REJECT", "REQUEUE"],
    "REQUEUE": ["PLANNED"],
}
