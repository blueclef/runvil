"""
term_grammar.py - 용어/고유명사 규칙·예외 이중 게이트

- 게이트 1 (규칙): 모양으로 종류를 추론한다. DB 없이 된다.
- 게이트 2 (예외): DuckDB glossary(memory.get_term) + 내장 예외 예시로 특정 의미를 확인한다.
- 별칭 게이트: memory.resolve_alias()로 고유명사 원본을 먼저 찾는다.
"""
import re
import sys

RULE_GRAMMAR = [
    (re.compile(r".+페이$"), "결제 서비스", "끝이 '페이'면 결제 서비스로 읽는다. '페이 = 결제' 규칙이다."),
    (re.compile(r".+카드$"), "카드사/결제", "끝이 '카드'면 카드사나 결제 관련으로 읽는다."),
    (re.compile(r"시리즈[ABC]$|시리즈A|시리즈B|시리즈C"), "투자 단계", "'시리즈 + 알파벳'이면 투자 단계다. A가 B보다 먼저다."),
    (re.compile(r".*AI$|AI.*"), "AI 관련", "'AI'가 들어가면 AI 관련으로 읽는다. 단, 'AI'가 회사명 일부일 수 있다."),
    (re.compile(r"[A-Z]{2,}"), "약어/영문명", "대문자만으로 된 단어는 약어일 가능성이 높다. MAU, PoC, ARR처럼 풀어서 써야 한다."),
    (re.compile(r".+로보틱스$|.+테크$|.+랩스$"), "회사명 패턴", "끝이 '로보틱스/테크/랩스'면 회사명일 가능성이 높다."),
    (re.compile(r".+앱$|.+서비스$"), "제품/서비스", "끝이 '앱/서비스'면 제품이나 서비스다."),
]

EXCEPTION_EXAMPLES = {
    "피클": "AI 비서 회사. 절인 오이가 아니다. 이 기사에서는 실행형 AI 비서 서비스를 만드는 회사다.",
    "클로드": "AI 모델 이름. 사람 이름이 아니다. Anthropic의 모델이다.",
    "에이닷": "SKT AI 서비스. 사람 이름이 아니다.",
    "그록": "xAI의 AI 모델. 사람 이름이 아니다.",
    "퍼플렉시티": "AI 검색 서비스 회사. 형용사가 아니다.",
    "트랜스폼": "AWS의 시스템 현대화 서비스. 변신이라는 일반 명사가 아니다.",
    "그린라이트": "AWS의 에이전트 돌발 행동 방지 기능. 신호등이 아니다.",
    "컨티뉴엄": "AWS의 자율 보안 서비스. 일반 명사가 아니다.",
}


def _default_db_lookup(word: str):
    try:
        import memory as _mem
        hit = _mem.get_term(word)
        if hit:
            return hit.get("definition")
    except Exception:
        pass
    return None


def gate1_rule(word: str):
    """규칙 게이트: 모양으로 종류를 추론한다. DB 없이 된다."""
    for pat, kind, rule in RULE_GRAMMAR:
        if pat.search(word):
            return {"pass": True, "kind": kind, "rule": rule}
    return {"pass": False, "kind": None, "rule": "규칙에 안 맞는다. 모양만으로 종류를 알 수 없다."}


def gate2_exception(word: str, db_lookup=None):
    """예외 게이트: DB(DuckDB glossary) 또는 내장 예외 예시에서 특정 의미를 확인한다."""
    lookup = db_lookup or _default_db_lookup
    if lookup:
        hit = lookup(word)
        if hit:
            return {"pass": True, "meaning": hit, "source": "DB"}
    if word in EXCEPTION_EXAMPLES:
        return {"pass": True, "meaning": EXCEPTION_EXAMPLES[word], "source": "예외 예시"}
    return {"pass": False, "meaning": None, "source": None}


def verify_term(word: str, db_lookup=None):
    """두 게이트를 둘 다 본다. 고유명사는 별칭(memory.CANONICAL_ALIASES)을 먼저 본다."""
    try:
        import memory as _mem
        _alias = _mem.resolve_alias(word)
    except Exception:
        _alias = None
    if _alias:
        return {
            "verdict": "PASS_ALIAS" if not _alias["is_canonical"] else "PASS",
            "canonical": _alias["canonical"],
            "is_canonical": _alias["is_canonical"],
            "aliases": _alias["aliases"],
            "gate1": {"pass": True, "kind": "고유명사 원본", "rule": "고유명사의 정답은 원본이다."},
            "gate2": {"pass": True, "meaning": _alias["meaning"], "source": "별칭 메모리"},
            "note": f"별칭이다. 원본은 {_alias['canonical']}다. 송고할 때는 원본 또는 통일된 표기 하나로 써야 한다. 착각 방지: {_alias['pitfall']}",
        }

    g1 = gate1_rule(word)
    g2 = gate2_exception(word, db_lookup)

    if g1["pass"] and g2["pass"]:
        return {"verdict": "PASS", "gate1": g1, "gate2": g2, "note": "규칙 종류 + 예외 의미가 둘 다 있다. 송고 가능."}
    if g1["pass"] and not g2["pass"]:
        return {"verdict": "HOLD_INSUFFICIENT", "gate1": g1, "gate2": g2, "note": "모양은 맞는데, 이 단어가 뭔지 모른다. DB에 예외로 넣어야 한다."}
    if not g1["pass"] and g2["pass"]:
        return {"verdict": "PASS_EXCEPTION", "gate1": g1, "gate2": g2, "note": "규칙에는 안 맞지만, 예외 고유명사로 판정된다. 모양이 아니라 특정 의미로 읽는다."}
    return {"verdict": "HOLD_UNKNOWN", "gate1": g1, "gate2": g2, "note": "규칙에도 없고, 예외에도 없다. 모르는 단어다."}


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for w in ["에이전틱 페이", "시리즈A", "MAU", "피클", "클로드", "그린라이트", "BC카드", "홀리데이로보틱스"]:
        r = verify_term(w)
        print(f"{w} => {r['verdict']} ({r['gate2'].get('source')}): {r['note']}")
