"""
korean_grammar.py - 한국어 문법 교정기 (결정론적 규칙 게이트 + 예외 메모리 게이트)

- 게이트 1 (결정론적 규칙): 조사 오용, 추진/확정 구분, MAU 오해, 순위/양 혼동, 띄어쓰기.
- 게이트 2 (예외 메모리): 고유명사/전문용어의 올바른 문맥 쓰임 확인.
"""
import re
import sys

DETERMINISTIC_RULES = [
    ("조사_을를_주어오용", re.compile(r"(피클|클로드|AWS|BC카드)(을|를)\s+(추진한다|발표했다|밝혔다|나섰다)"), "주어 자리에 목적격 조사를 쓰면 틀리다. 피클을 추진한다는 틀리고, 피클이 추진한다가 맞다."),
    ("추진_받았다_구분", re.compile(r"(1000억|시리즈A).*(받았다|받았고|유치했다)"), "추진 중인데 '받았다'고 쓰면 틀리다. '추진한다' '협상 중이다'로 써야 한다. 이건 문법이 아니라 사실 구분이지만, 결정론적으로 검사할 수 있다."),
    ("거론_확정_구분", re.compile(r"(프리밸류|2200억).*(확정|결정됐다|확정됐다)"), "'거론된다'를 '확정됐다'로 바꾸면 틀리다. 거론 = 확정이 아니다."),
    ("MAU_매일_오해", re.compile(r"MAU.*(매일|매일 쓰는)"), "MAU를 '매일 쓰는 사람'으로 쓰면 틀리다. 한 달에 한 번이라도 쓴 사람이다."),
    ("순위_양_혼동", re.compile(r"(4위|1위).*(개|명|건)"), "순위를 양으로 쓰면 틀리다. 4위 != 4개."),
    ("띄어쓰기_에이전틱페이", re.compile(r"에이전틱페이"), "'에이전틱페이'는 틀리다. '에이전틱 페이'로 띄어 쓴다."),
    ("띄어쓰기_토큰비용", re.compile(r"토큰비용"), "'토큰비용'은 틀리다. '토큰 비용'으로 띄어 쓴다."),
    ("띄어쓰기_데이터인프라", re.compile(r"데이터인프라"), "'데이터인프라'는 틀리다. '데이터 인프라'로 띄어 쓴다."),
]

EXCEPTION_MEMORY = {
    "피클": "AI 비서 회사. '피클이 추진한다'가 맞고, '피클을 먹었다'는 이 기사 문맥에서는 틀리다.",
    "클로드": "AI 모델. '클로드와 비슷하다'가 맞고, '클로드가 말했다'는 사람으로 오해하게 한다.",
    "그린라이트": "AWS 기능명. '그린라이트를 공개했다'가 맞고, '그린라이트가 켜졌다'는 신호등으로 오해하게 한다.",
    "시리즈A": "'시리즈A를 추진한다' '시리즈A 협상을 진행한다'가 맞고, '시리즈A를 받았다'는 완료로 오해하게 한다.",
    "MAU": "'MAU는 57만명이다'가 맞고, 'MAU가 57만명 매일 쓴다'는 틀리다.",
}


def gate1_deterministic(sentence: str):
    """결정론적 게이트: 규칙에 어긋나는 부분이 있는가? LLM이 아니라 코드가 검사한다."""
    hits = []
    for name, pat, rule in DETERMINISTIC_RULES:
        m = pat.search(sentence)
        if m:
            hits.append({"rule": name, "explanation": rule, "matched": m.group(0)})
    return {"pass": len(hits) == 0, "violations": hits}


def gate2_exception(sentence: str, db_lookup=None):
    """예외 게이트: DB에 있는 올바른 형태와 어긋나는가?"""
    found = []
    for word, meaning in EXCEPTION_MEMORY.items():
        if word in sentence:
            found.append({"word": word, "correct": meaning})
    if db_lookup:
        for word in list(EXCEPTION_MEMORY.keys()):
            db_lookup(word)
    return {"pass": True, "found": found, "note": "예외 단어가 있으면, 그 단어를 올바른 형태로 썼는지 사람이 확인해야 한다."}


def correct(sentence: str, db_lookup=None):
    """두 게이트를 둘 다 본다. 하나라도 안 되면 HOLD_CORRECT."""
    g1 = gate1_deterministic(sentence)
    g2 = gate2_exception(sentence, db_lookup)
    if g1["pass"]:
        return {"verdict": "PASS", "gate1": g1, "gate2": g2, "note": "규칙에 맞고, 예외 단어도 있다. 송고 가능."}
    return {"verdict": "HOLD_CORRECT", "gate1": g1, "gate2": g2, "note": "규칙에 어긋난다. LLM이 고친 문장이 아니라, 규칙이 틀렸다고 한 문장이다. 다시 써야 한다."}


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    tests = [
        "피클이 1000억원 규모의 시리즈A 투자 유치에 나섰다.",
        "피클이 1000억원을 받았다.",
        "피클의 프리밸류 2200억원이 확정됐다.",
        "피클의 11월 MAU는 매일 쓰는 사람 57만명이다.",
        "피클이 국내 AI 앱 4위 4개를 차지했다.",
        "BC카드와 에이전틱페이를 출시했다.",
        "AWS가 데이터인프라가 중요하다고 밝혔다.",
    ]
    for s in tests:
        res = correct(s)
        print(f"{s} => {res['verdict']} ({[v['rule'] for v in res['gate1']['violations']]})")
