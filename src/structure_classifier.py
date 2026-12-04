"""
structure_classifier.py - 출처 기사의 내용구조 판정기 (주제 + 논거1, 논거2...) 및 방법론 라우터
MIT License - Zero LLM Deterministic Pre-Processor

전처리 판정 결과에 따라 하네스의 검증 방법론을 분기한다:
  1. ARGUMENTATIVE (주제 + 논거1, 논거2...) -> 논거 분해·반론 대조 방법론
  2. PRESS_RELEASE (보도자료/발표형)         -> 수치·기준 감사 방법론
  3. EXPLAINER (해설/개념/가이드형)          -> 용어·정의 교차검증 방법론
  4. INTERVIEW (인용/인터뷰형)               -> 발언 원문·맥락 대조 방법론
  5. NEWS_BRIEF (단신/속보형)                -> 시점·출처 계보 검증 방법론
"""
import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Sequence


@dataclass
class ArticleStructure:
    structure_type: str
    structure_label: str
    thesis: str
    arguments: List[str]
    title_body_gap: bool
    methodology_id: str
    methodology_name: str
    methodology_focus: str
    planner_checklist: List[str] = field(default_factory=list)


_SENT_SPLIT_RE = re.compile(r"(?<=[.!?다])\s+")
_ARG_MARKERS = (
    "첫째", "둘째", "셋째", "첫 번째", "두 번째", "세 번째",
    "때문", "이유는", "근거", "반면", "그러나", "하지만", "따라서", "결국",
    "문제는", "핵심은", "원인은", "영향", "사례", "비교하면",
    "first", "second", "third", "because", "however", "therefore", "reason",
)
_PRESS_MARKERS = (
    "발표했다", "출시했다", "공개했다", "도입을 확정", "보도자료", "선보였다",
    "상용화", "업데이트", "배 향상", "announced", "launched", "released", "press release",
)
_EXPLAINER_MARKERS = (
    "이란", "무엇인가", "정의", "개념", "원리", "가이드", "방법", "종류", "특징",
    "what is", "guide", "overview", "explained", "definition", "how to",
)
_INTERVIEW_MARKERS = (
    "인터뷰", "말했다", "강조했다", "밝혔다", "설명했다", "전했다", "대담",
    "said", "told", "interview", "according to",
)

METHODOLOGY_PROFILES: Dict[str, Dict[str, Any]] = {
    "ARGUMENTATIVE": {
        "label": "주제+논거형 (Argumentative)",
        "methodology_id": "ARG_COUNTER_CHECK",
        "methodology_name": "논거 분해·반론 대조 방법론",
        "focus": "주제 문장과 개별 논거(논거1, 논거2...)를 사실/인과/전망으로 분해하고, 지지 근거뿐 아니라 반론·반대 사례를 능동 검색해 편향을 차단한다.",
        "checklist": [
            "주제 문장과 제목 사이에 과장·괴리가 없는가?",
            "각 논거의 사실 전제와 인과 관계가 독립 출처로 입증되는가?",
            "해당 논거에 대한 반대 사례나 반론 자료가 존재하는가?",
            "전망/평가 문장이 사실처럼 포장되지 않았는가?",
        ],
    },
    "PRESS_RELEASE": {
        "label": "보도자료/발표형 (Press Release)",
        "methodology_id": "NUMERIC_BENCHMARK_AUDIT",
        "methodology_name": "수치·기준 감사 방법론",
        "focus": "'발표했다'는 사실과 '성능/효과 수치' 주장을 분리하고, 분모·벤치마크·측정 조건·적용일(발표일 vs 적용일)을 1차 원문과 제3자 테스트로 대조한다.",
        "checklist": [
            "보도자료 받아쓰기가 아닌 제3자 독립 검증 자료가 있는가?",
            "수치/배수의 기준(분모), 벤치마크명, 측정 조건이 명시됐는가?",
            "발표일, 보도일, 실제 적용일이 혼동되지 않았는가?",
            "공식 발표 원문과 기사 표현이 일치하는가?",
        ],
    },
    "EXPLAINER": {
        "label": "해설/개념형 (Explainer)",
        "methodology_id": "TERM_DEFINITION_CROSSCHECK",
        "methodology_name": "용어·정의 교차검증 방법론",
        "focus": "핵심 용어와 개념 정의를 백과사전·공식 표준 문서와 대조하고, 예시로 인용된 통계·사례의 출처 정확성을 확인한다.",
        "checklist": [
            "핵심 개념·용어 정의가 백과사전·공식 문서와 일치하는가?",
            "설명에 사용된 예시·수치에 1차 출처가 존재하는가?",
            "단순화 과정에서 기술적 맥락이 왜곡되지 않았는가?",
        ],
    },
    "INTERVIEW": {
        "label": "인용/인터뷰형 (Interview)",
        "methodology_id": "QUOTE_CONTEXT_CHECK",
        "methodology_name": "발언 원문·맥락 대조 방법론",
        "focus": "인용 발언의 원문 전후 맥락(3문장)을 확인하여 '검토 중'이 '확정'으로 왜곡되는 인용 자르기를 차단한다.",
        "checklist": [
            "인용된 발언의 원본 인터뷰·발표 원문이 존재하는가?",
            "발언 전후 맥락이 잘려 의미가 과장·왜곡되지 않았는가?",
            "기자의 해석과 취재원의 직접 발언이 분리되어 있는가?",
        ],
    },
    "NEWS_BRIEF": {
        "label": "단신/속보형 (News Brief)",
        "methodology_id": "TIMELINE_LINEAGE_CHECK",
        "methodology_name": "시점·출처 계보 검증 방법론",
        "focus": "복수 매체의 동일 보도자료 복사 여부를 가려내고, 발표일·보도일·적용일 3분리 및 속보 유효기간을 명시한다.",
        "checklist": [
            "독립적인 1차 출처(공시·공식 발표)가 확인되는가?",
            "발표일·보도일·적용일이 정확히 분리되었는가?",
            "24시간 내 변동 가능한 속보성 내용인지 유효기간을 표시했는가?",
        ],
    },
}


def _extract_nouns(text: str) -> set:
    return set(re.findall(r"[가-힣]{2,}|[A-Za-z]{3,}", (text or "").lower()))


def classify_article_structure(title: str, text: str, domain: str = "") -> ArticleStructure:
    """기사 본문의 내용구조(주제 + 논거1, 논거2...)를 판정하고 검증 방법론을 라우팅한다."""
    clean_text = re.sub(r"\s+", " ", (text or "").strip())
    sents = [s.strip() for s in _SENT_SPLIT_RE.split(clean_text) if len(s.strip()) >= 15]
    low = f"{title} {clean_text[:2000]}".lower()

    arg_hits = sum(1 for m in _ARG_MARKERS if m in low)
    press_hits = sum(1 for m in _PRESS_MARKERS if m in low)
    explainer_hits = sum(1 for m in _EXPLAINER_MARKERS if m in low)
    interview_hits = sum(1 for m in _INTERVIEW_MARKERS if m in low)
    quote_marks = len(re.findall(r'["“”‘’]', clean_text[:1800]))

    # 논거 문장 추출 (주제 문장 이후 논거 마커 포함 문장 우선)
    thesis = sents[0] if sents else (title or "").strip()
    arguments: List[str] = []
    for s in sents[1:18]:
        s_low = s.lower()
        if any(m in s_low for m in _ARG_MARKERS) or re.match(r"^(?:\d+[.)]|[-•*])\s*", s):
            arguments.append(s[:220])
        if len(arguments) >= 4:
            break
    if not arguments and len(sents) >= 3:
        arguments = [s[:220] for s in sents[1:4]]

    # 내용구조 타입 결정
    if len(clean_text) < 260:
        stype = "NEWS_BRIEF"
    elif explainer_hits >= 2 and explainer_hits >= press_hits and arg_hits < 4:
        stype = "EXPLAINER"
    elif press_hits >= 2 and press_hits > arg_hits:
        stype = "PRESS_RELEASE"
    elif (interview_hits >= 2 or quote_marks >= 6) and interview_hits >= arg_hits:
        stype = "INTERVIEW"
    elif arg_hits >= 2 or len(arguments) >= 2:
        stype = "ARGUMENTATIVE"
    else:
        stype = "NEWS_BRIEF"

    # 제목-본문 괴리 감지 (제목 핵심 명사 중 본문 첫 3문장 겹침 비율)
    t_nouns = _extract_nouns(title)
    b_nouns = _extract_nouns(" ".join(sents[:3]))
    overlap_ratio = (len(t_nouns & b_nouns) / len(t_nouns)) if t_nouns else 1.0
    title_body_gap = len(t_nouns) >= 3 and overlap_ratio < 0.25

    prof = METHODOLOGY_PROFILES[stype]
    return ArticleStructure(
        structure_type=stype,
        structure_label=prof["label"],
        thesis=thesis[:240],
        arguments=arguments,
        title_body_gap=title_body_gap,
        methodology_id=prof["methodology_id"],
        methodology_name=prof["methodology_name"],
        methodology_focus=prof["focus"],
        planner_checklist=list(prof["checklist"]),
    )


def choose_dominant_methodology(structures: Sequence[ArticleStructure]) -> Dict[str, Any]:
    """복수 1차 문건의 구조 판정 결과를 종합해 파이프라인 전체의 주 검증 방법론을 선정한다."""
    if not structures:
        prof = METHODOLOGY_PROFILES["ARGUMENTATIVE"]
        return {
            "structure_type": "ARGUMENTATIVE",
            "structure_label": prof["label"],
            "methodology_id": prof["methodology_id"],
            "methodology_name": prof["methodology_name"],
            "methodology_focus": prof["focus"],
            "planner_checklist": list(prof["checklist"]),
            "distribution": {},
        }

    counts: Dict[str, int] = {}
    for st in structures:
        counts[st.structure_type] = counts.get(st.structure_type, 0) + 1

    # 최빈 구조 선정 (동률 시 ARGUMENTATIVE > PRESS_RELEASE > EXPLAINER > INTERVIEW > NEWS_BRIEF)
    priority = ["ARGUMENTATIVE", "PRESS_RELEASE", "EXPLAINER", "INTERVIEW", "NEWS_BRIEF"]
    dominant = max(counts.keys(), key=lambda k: (counts[k], -priority.index(k) if k in priority else -99))
    prof = METHODOLOGY_PROFILES[dominant]
    return {
        "structure_type": dominant,
        "structure_label": prof["label"],
        "methodology_id": prof["methodology_id"],
        "methodology_name": prof["methodology_name"],
        "methodology_focus": prof["focus"],
        "planner_checklist": list(prof["checklist"]),
        "distribution": counts,
    }


def classify_claim_type(claim_text: str) -> Dict[str, Any]:
    """주장 1건을 [사실], [수치], [인과], [전망/평가], [인용]으로 분해 태깅하고 하위 확인 질문을 붙인다."""
    c = (claim_text or "").strip()
    low = c.lower()

    has_quote = bool(re.search(r'["“”‘’]|말했다|밝혔다|강조했다|전했다|주장했다|said|stated', low))
    has_forecast = bool(re.search(r"할 것이다|전망|예상|기대|혁신적|중요하다|필수적|필요하다|해야 한다|will|expected|crucial", low))
    has_causal = bool(re.search(r"때문에|인해|초래|유발|이어지|결과로|영향을 미|leads to|causes|results in|due to", low))
    has_numeric = bool(re.search(r"\d+(?:,\d{3})*(?:\.\d+)?\s*(?:%|퍼센트|배|개|건|명|원|달러|억|만|조|시간|일|년)", c))

    if has_quote:
        ctype = "인용"
        sub_check = "원본 발언 전후 3문장 맥락 및 왜곡 여부 확인"
    elif has_numeric:
        ctype = "수치"
        sub_check = "수치의 기준(분모), 측정 조건, 벤치마크·조사 주체 확인"
    elif has_causal:
        ctype = "인과"
        sub_check = "원인과 결과를 분리하여 각각 독립 근거 및 반론 여부 확인"
    elif has_forecast:
        ctype = "전망/평가"
        sub_check = "단정 사실이 아닌 근거 평가 대상으로 분류하고 반대 관점 확인"
    else:
        ctype = "사실"
        sub_check = "1차 공식 출처 및 독립 2차 출처 2곳 이상 교차 확인"

    return {
        "claim_type": ctype,
        "sub_check": sub_check,
    }
