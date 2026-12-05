"""
number_grammar.py - 숫자 문법 (DB 케이스 축적이 아니라 연역식 규칙)

문법 1: 한국어 수 + 단위 결합 (N만M명, N억M만달러, N년 반, N~M배)
문법 2: 분모 추론 규칙 (전월 대비, A에서 B로, 전체 중 B%)
문법 3: 고유어 수사 (한/두/세/네/... + 단위)
문법 4: 분수 (20분의 1)
문법 5: 순위/서수 (1위, 4위, 첫 번째 — 순서이지 양이 아니다)
"""
import re
import sys


def parse_korean_number(s: str):
    """'57만6559명' -> (576559, '명'), '1억6000만달러' -> (160000000, '달러'), '1년 반' -> (1.5, '년')"""
    s = s.strip()
    m = re.match(r"^(\d+)년\s*반$", s)
    if m:
        return (float(m.group(1)) + 0.5, "년")
    m = re.match(r"^(\d+)억(\d+)만\s*(.+)$", s)
    if m:
        return (int(m.group(1)) * 100_000_000 + int(m.group(2)) * 10_000, m.group(3))
    m = re.match(r"^(\d+)만(\d+)\s*(.+)$", s)
    if m:
        return (int(m.group(1)) * 10_000 + int(m.group(2)), m.group(3))
    m = re.match(r"^(\d+)억\s*(.+)$", s)
    if m:
        return (int(m.group(1)) * 100_000_000, m.group(2))
    m = re.match(r"^(\d+)만\s*(.+)$", s)
    if m:
        return (int(m.group(1)) * 10_000, m.group(2))
    m = re.match(r"^(\d+(?:\.\d+)?)~(\d+(?:\.\d+)?)배$", s)
    if m:
        return ((float(m.group(1)), float(m.group(2))), "배")
    m = re.match(r"^(\d+(?:\.\d+)?)배$", s)
    if m:
        return (float(m.group(1)), "배")
    return (None, None)


DENOM_GRAMMAR = [
    (re.compile(r"(전월|작년|전분기|전년).*?대비\s*(\d+(?:\.\d+)?)배"), "분모 = 전월/작년 값. 배율은 전월 대비다. 전월 값이 없으면 배율은 의미 없다."),
    (re.compile(r"(\d+[만억]?\d*\s*\w+)에서\s*(\d+[만억]?\d*\s*\w+)로"), "분모 = '에서' 앞 값. '로' 뒤 값은 결과다."),
    (re.compile(r"(전체|해당.*전체).*?(\d+(?:\.\d+)?)%"), "분모 = 전체. %는 전체 중 비율이다. 부분만 보고 전체로 착각하지 말 것."),
    (re.compile(r"(\d+(?:\.\d+)?)%.*?(하회|상회|넘|못 미쳐)"), "%는 차이이지, 절대값이 아니다. 기준점이 뭔지 밝혀야 한다."),
]


def infer_denominator(sentence: str):
    for pat, rule in DENOM_GRAMMAR:
        if pat.search(sentence):
            return rule
    return None


NATIVE_NUM = {
    "한": 1, "하나": 1, "두": 2, "둘": 2, "세": 3, "셋": 3,
    "네": 4, "넷": 4, "다섯": 5, "여섯": 6, "일곱": 7, "여덟": 8,
    "아홉": 9, "열": 10, "열한": 11, "열두": 12, "스무": 20, "스물": 20,
    "서른": 30, "마흔": 40, "쉰": 50, "예순": 60, "일흔": 70, "여든": 80, "아흔": 90,
    "백": 100, "천": 1000,
}


def parse_fraction(s: str):
    m = re.match(r"^(\d+)분의\s*(\d+)$", s.strip())
    if m:
        den, num = int(m.group(1)), int(m.group(2))
        return (num / den, "분수", f"1/{den} 단위 {num}개")
    return None


def parse_native(s: str):
    """'세 가지' -> (3, '가지'), '두 배' -> (2, '배'), '스무 개' -> (20, '개')"""
    m = re.match(r"^([가-힣]+)\s+([가-힣]+)$", s.strip())
    if not m:
        return (None, None)
    word, unit = m.group(1), m.group(2)
    if word in NATIVE_NUM:
        return (NATIVE_NUM[word], unit)
    return (None, None)


def is_rank(s: str):
    if re.match(r"^\d+위$", s.strip()):
        return True
    if s.strip() in ("첫 번째", "두 번째", "세 번째"):
        return True
    return False


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for s in ["57만6559명", "1억6000만달러", "1년 반", "3~4배", "16.8배", "1550억원", "20분의 1", "세 가지", "두 배", "1위", "4위"]:
        print(s, "-> kor:", parse_korean_number(s), "| frac:", parse_fraction(s), "| nat:", parse_native(s), "| rank:", is_rank(s))
    for sent in [
        "피클의 11월 MAU는 57만6559명으로 전월(3만4226명) 대비 16.8배 늘었다.",
        "시장 점유율이 20%에서 30%로 올랐다.",
        "전체 토큰 중 40%가 이 모델이다.",
    ]:
        print(sent, "=>", infer_denominator(sent))
