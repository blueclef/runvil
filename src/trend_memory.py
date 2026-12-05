"""
trend_memory.py - 트렌드 메모리 (청크 메모리 기반 동역학 패턴 매칭 및 DuckDB 누적)

사실은 한 문장으로 판정한다. 트렌드는 한 문장으로 판정하지 못한다.
여러 기사와 실행에서 같은 패턴이 반복되어 청크(덩어리)로 쌓일 때 트렌드가 된다.
단계 추정(stage_of)은 사실이 아니라 추정치이므로 항상 HOLD로 다룬다.
"""
from typing import Any, Dict, List, Optional, Sequence

TREND_PATTERNS: Dict[str, Dict[str, Any]] = {
    "PLATFORM_CYCLE": {
        "name": "플랫폼 사이클 — 트랜지스터 → 인터넷 → 에이전트",
        "keywords": ["마켓플레이스", "인프라", "생태계", "MCP", "스킬", "API"],
        "stages": [
            "1. 기술 등장: 새 기술이 나온다. 트랜지스터, 인터넷, 에이전트.",
            "2. 장치 확산: 기술이 장치로 퍼진다. 트랜지스터→라디오/TV, 인터넷→PC/스마트폰, 에이전트→마켓플레이스/앱.",
            "3. 인프라 투자: 장치가 퍼지려면 인프라가 필요하다. 통신망, 데이터센터, MCP/스킬.",
            "4. 가입자 회수: 인프라에 투자한 돈을 가입자/이용자로 회수한다. 통신요금, 구독, API 키.",
            "5. 마찰: 새 기술이 기존 시스템과 부딪힌다. 기존 법, 기존 사업, 기존 권한과 충돌한다.",
            "6. 조정: 마찰을 조정한다. 법을 바꾸거나, 협약을 맺거나, 플랫폼이 중재한다.",
            "7. 성장: 조정되고 나면, 그 다음 단계로 큰다. 인터넷이 커진 것처럼, 에이전트가 큰다.",
        ],
        "note": "이 사이클은 한 번만 일어나는 게 아니다. 트랜지스터 때도, 인터넷 때도, 에이전트 때도 같은 순서로 간다. 그래서 과거를 보면, 지금이 어디 단계인지 알 수 있다.",
    },
    "AGENT_AS_PROXY": {
        "name": "대리자 메커니즘 — 에이전트가 사람을 대신한다",
        "keywords": ["대신", "자연어 대화", "예약", "결제", "대화만으로", "위임"],
        "mechanism": [
            "에이전트는 사람이 하던 일을 대신한다. 여행 계획, 예약, 결제.",
            "대신한다는 건, 사람의 권한을 위임받는다는 뜻이다. 계정, 결제, 개인정보.",
            "권한을 위임받으면, 기존 시스템과 마찰이 생긴다. 플랫폼이 '네가 대신해도 되냐'고 묻는다.",
            "마찰을 조정하는 방법은 세 가지다: 제휴(공식 협약), 차단(막는다), 중재(마켓플레이스처럼 중간에서 관리한다).",
            "이 기사는 세 번째다. 정부가 마켓플레이스라는 중재자를 만든 거다.",
        ],
        "note": "피클은 제휴 없이 위임받아서 마찰이 생겼다. 이 기사는 정부가 중재자를 만들어서 마찰을 줄이려는 거다. 같은 메커니즘, 다른 조정 방식이다.",
    },
    "MARKETPLACE_AS_MEDIATOR": {
        "name": "마켓플레이스 = 중재자",
        "keywords": ["마켓플레이스", "등록", "검수", "유통", "API 키", "연계"],
        "mechanism": [
            "마켓플레이스는 파는 사람과 사는 사람을 직접 연결하지 않는다. 중간에서 규칙을 정한다.",
            "규칙이 있어야, 마찰이 줄어든다. 검수, 안전 검증, API 키 발급이 다 규칙이다.",
            "카카오 컨소시엄이 만든 마켓플레이스는, 정부가 규칙을 정하고, 카카오가 운영을 맡은 형태다.",
            "이건 인터넷 초기에 통신사가 했던 일과 같다. 통신망을 깔고, 가입자를 받고, 규칙을 정했다.",
        ],
        "note": "마켓플레이스가 성공하려면, 규칙이 믿을 만해야 한다. 검수가 약하면, 나쁜 에이전트가 들어온다. 검수가 너무 강하면, 좋은 에이전트가 안 들어온다. 이 균형이 마찰 조정이다.",
    },
    "GOV_AS_CATALYST": {
        "name": "정부 = 촉매, 운영자가 아니다",
        "keywords": ["과기정통부", "NIA", "얼라이언스", "이니셔티브", "생태계 조성", "지원"],
        "mechanism": [
            "정부가 직접 에이전트를 만들지 않는다. 인프라와 생태계를 만든다. 얼라이언스, 이니셔티브, 마켓플레이스.",
            "정부가 촉매면, 성장은 민간이 한다. 카카오, 놀유니버스, 대학들이 만든다.",
            "촉매가 너무 세면, 시장이 정부에 의존한다. 촉매가 너무 약하면, 마찰이 안 줄어든다.",
        ],
        "note": "이 기사에서 정부는 '생태계 조성 사업'이라고 했다. 직접 운영이 아니라, 생태계 조성이다. 이 구분이 중요하다.",
    },
}


def match_trend(text: str, patterns: Optional[Sequence[Dict[str, Any]]] = None) -> List[Dict[str, Any]]:
    """기사 청크에서 어떤 트렌드 패턴이 보이는지 찾는다. 사실 판정이 아니라 패턴 매칭이다."""
    hits: List[Dict[str, Any]] = []
    if patterns:
        for p in patterns:
            if not p.get("enabled", True):
                continue
            kws = p.get("keywords") or []
            found = list(dict.fromkeys(k for k in kws if k and k in (text or "")))
            if found:
                hits.append({
                    "pattern": p["pattern_id"],
                    "name": p["name"],
                    "found": found,
                    "stages": p.get("stages") or [],
                    "note": p.get("note") or "",
                })
        return hits

    for name, cfg in TREND_PATTERNS.items():
        kws = cfg.get("keywords") or []
        found = list(dict.fromkeys(k for k in kws if k and k in (text or "")))
        if found:
            hits.append({
                "pattern": name,
                "name": cfg["name"],
                "found": found,
                "stages": cfg.get("stages") or cfg.get("mechanism") or [],
                "note": cfg.get("note") or "",
            })
    return hits


def stage_of(text: str) -> Dict[str, str]:
    """지금이 플랫폼 사이클의 어디 단계인지 추정한다. 사실이 아니라 추정치이므로 HOLD로 다룬다."""
    t = text or ""
    if "마켓플레이스" in t and "생태계" in t:
        return {
            "stage": "3~4단계: 인프라 투자 + 가입자 회수 시작",
            "reason": "마켓플레이스가 나왔고, 생태계라는 말이 나온다. 인프라를 깔고, 이용자를 모으는 단계다.",
            "certainty": "추정. 사실이 아니라 패턴으로 본 거다. 확정하면 안 된다.",
            "gate_status": "HOLD",
        }
    if any(k in t for k in ("마찰", "논란", "저작권", "규제", "충돌", "기술 부채", "부채")):
        return {
            "stage": "5~6단계: 마찰 → 조정 국면",
            "reason": "새 기술이 기존 법·인프라·권한과 충돌하며 규칙·조정 논의가 진행되는 신호가 감지된다.",
            "certainty": "추정. 사실이 아니라 패턴으로 본 거다. 확정하면 안 된다.",
            "gate_status": "HOLD",
        }
    return {
        "stage": "불명",
        "reason": "패턴이 안 보인다.",
        "certainty": "불명",
        "gate_status": "HOLD",
    }


def analyze_trend_chunk(
    text: str,
    patterns: Optional[Sequence[Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """문장 묶음(청크)에서 트렌드 패턴과 사이클 단계를 추정한다. 항상 HOLD(추정)로 표시한다."""
    hits = match_trend(text, patterns=patterns)
    st = stage_of(text)
    return {
        "hits": hits,
        "cycle_stage": st,
        "certainty_status": "HOLD",
        "chunk_preview": (text or "").strip()[:300],
    }
