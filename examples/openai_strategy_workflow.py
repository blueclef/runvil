"""
openai_strategy_workflow.py — 오픈AI 경영 전략이 유효한가, 더 나은 의사결정은 무엇인가 (응용 케이스 스터디)

목적(먼저): "사용자 수 → 매출" 전환이 유효한가 판별하고,
            유효하지 않은 부분을 고친 더 나은 의사결정을 만든다.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from unified_harness import GateResult, ProposalLoop, Rule, TwoGates  # noqa: E402

DOMAIN_DB = {
    "rules": [
        ("이중고", "더 운영할수록 적자가 커지는 구조를 '매출만 늘리면 된다'로 쓰면 FAIL. 적자 구조를 같이 봐야 한다"),
        ("토큰값_역설", "토큰값이 싸져서 매출이 늘어난다고 쓰면 FAIL. 토큰값이 싸지면 단가가 떨어져 더 많이 팔아야 같은 매출이 된다"),
        ("사용자≠매출", "사용자 12억명을 매출로 바로 바꾸면 FAIL. 유료 전환율이 필요하다"),
        ("시간할인_함정", "시간 할인 매출을 '빨리 팔면 된다'로만 쓰면 FAIL. 빨리 파는 게 싸게 파는 거면 가치가 깎인다"),
        ("6개월_함정", "6개월 프로젝트만 남기면 FAIL. 장기 투자(신약, 범용 추론)를 자르면 2년 뒤 매출 기반이 사라진다"),
        ("IPO_압박≠전략", "IPO 때문에 매출을 쫓는 걸 전략이라고 쓰면 FAIL. IPO는 수단이지 목적이 아니다"),
        ("다변화", "수익원이 하나의 사이클에만 걸려 있으면 FAIL. 서로 다른 방향 3개 이상이면 PASS"),
    ],
    "exceptions": {
        "앤트로픽_IPO": "2026-11-18 가격 $83, $81.3B 조달, 시총 ~$1.5T, Nasdaq ANT. 역사상 최대 IPO.",
        "오픈AI_IPO": "2026 IPO 연기, 2027 IPO 전망. 앤트로픽 상장 한 달 뒤 오픈AI가 매출 전환 메모를 냈다",
        "브록먼_메모": "2026-12-03/04 Bloomberg 보도. 그렉 브록먼 사장 메모: 사용자 수 대신 매출 최우선, 시간 할인 매출, 6개월 집중",
        "사용자": "주간 활성 사용자 12억명, 유료 구독자 1억명 (기사)",
        "매출_정체": "WSJ 12/03: 11월 말 연환산 매출 $50B(정체). 4분기 내부 목표 대비 약 20% 미달.",
        "매출_목표": "2026 매출 ~$35B, 2027 목표 ~$105B (3배). 연환산 $50B와 연간 $35B는 다른 지표 — 혼동 금지",
        "현금소진": "2026 현금 소진 ~$45B 전망(당초 $25B에서 80% 상향). 2027 소진 ~$40B 전망.",
        "컴퓨팅_약정": "2030년까지 컴퓨팅 약정 ~$750B. 매출이 정체해도 약정은 그대로 — 고정비 함정",
        "기업가치_하향": "기업가치 $1.4T → $1.25T, 투자 유치 목표 $30B+ → $20B로 축소",
        "경쟁": "10월 미국 기업 도입 점유율 오픈AI 전월과 비슷, 앤트로픽 +1.1%p. 구글 제미나이 4 라이브는 음성 모델 가격의 1/5",
        "가격인하": "오픈AI, 경쟁 대응으로 일부 모델 가격 대폭 인하 + 소라 서비스 종료 + 사업 재편",
        "오픈AI_반박": "오픈AI 성명: 3분기 기업 고객 매출 2배, 광고 빠르게 성장, 사이버보안 등 신규 기회",
        "장기투자_유지": "AI 신약 장기 투자 유지, 최첨단 범용 추론 모델은 향후 2년간 매출의 가장 중요한 기반",
    },
    "fermi_notes": [
        "각주: 2027 매출 $105B가 맞으려면 2026 $35B에서 3배가 돼야 한다. 단, 연환산과 연간은 다른 지표라 단순 비교는 HOLD.",
        "각주: 현금 소진 $45B를 매출 $35B로 빼면 -$10B다. 소진 전망은 보도 기준.",
        "각주: 토큰값이 95% 떨어져도 에이전트 추론 비용이 5배 오른다는 Gartner 전망이 맞다면 마진 가정이 깨진다. 전망치 확인 필요.",
    ],
}


def _make_rule(name, desc):
    def _check(proposal):
        txt = str(proposal.get("text", ""))
        cycles = proposal.get("cycles") or []
        if name == "이중고":
            if "매출만 늘리면" in txt and "적자" not in txt and "소진" not in txt:
                return GateResult("FAIL", "A", "적자 구조를 빼고 매출만 봤다. 이중고를 봐야 한다")
        if name == "토큰값_역설":
            if "토큰이 싸져서 매출이 늘어난다" in txt or "토큰값 하락이 매출 증가" in txt:
                return GateResult("FAIL", "A", "토큰값 하락은 단가 하락이다. 더 많이 팔아야 같은 매출이다")
        if name == "사용자≠매출":
            if "12억명" in txt and "유료" not in txt and "전환" not in txt:
                return GateResult("FAIL", "A", "사용자를 매출로 바로 바꿨다. 유료 전환율이 필요하다")
        if name == "시간할인_함정":
            if "빨리 팔면 된다" in txt and "싸게" not in txt and "할인" not in txt:
                return GateResult("FAIL", "A", "빨리 파는 게 싸게 파는 거면 시간 할인 가치가 깎인다")
        if name == "6개월_함정":
            if "6개월만" in txt and "장기" not in txt:
                return GateResult("FAIL", "A", "6개월만 남기면 2년 뒤 매출 기반(범용 추론·신약)이 사라진다")
        if name == "IPO_압박≠전략":
            if "IPO를 위해" in txt and "전략" in txt and "수단" not in txt:
                return GateResult("FAIL", "A", "IPO를 목적으로 썼다. IPO는 수단이다")
        if name == "다변화":
            if cycles and len(cycles) == 1:
                return GateResult("FAIL", "A", "수익원이 하나의 사이클에만 걸려 있다")
            if cycles and len(cycles) == 2 and proposal.get("동일방향") is True:
                return GateResult("FAIL", "A", "2개 사이클이 동일 방향이다. 실질 1개와 같다")
            if cycles and len(cycles) >= 3:
                return None
            if not cycles and "다변화" not in txt and "여러" not in txt:
                return GateResult("FAIL", "A", "다변화 언급이 없다")
        return None

    return Rule(name, _check)


def build_gates():
    return TwoGates(
        rules=[_make_rule(n, d) for n, d in DOMAIN_DB["rules"]],
        exception_db=dict(DOMAIN_DB["exceptions"]),
    )


VERDICT = {
    "유효한_부분": [
        "1) '사용자 → 매출' 전환 자체는 유효하다.",
        "2) '시간 할인 매출'은 유효하다.",
        "3) '컴퓨팅 효율 → 매출'은 유효하다 ($750B 고정비 대응).",
    ],
    "유효하지_않은_부분": [
        "1) '매출만 늘리면 된다'는 유효하지 않다 (2026 매출 $35B < 소진 $45B).",
        "2) '토큰값이 싸져서 좋다'는 유효하지 않다 (단가 하락).",
        "3) '6개월 프로젝트만 남기자'는 유효하지 않다 (2년 기반 훼손).",
        "4) 'IPO를 위해 매출을 쫓자'는 전략이 아니다 (IPO는 수단).",
    ],
    "종합판정": [
        "부분 유효, 전체로는 HOLD. 이중고는 매출 문제가 아니라 '소진 > 매출' 구조 문제다."
    ],
}

BETTER_DECISION = {
    "원칙": "매출을 쫓지 말고 '소진 > 매출' 구조를 끊는 의사결정을 먼저 한다.",
    "결정1_약정_재협상": "컴퓨팅 약정 $750B를 매출 연동·단계별 구조로 재협상한다.",
    "결정2_단가_방어": "토큰 단가가 아니라 작업 완결 단가로 전환한다.",
    "결정3_6개월+2년_이원화": "6개월 매출 프로젝트와 2년 기반(범용 추론·신약)의 평가 잣대를 분리한다.",
    "결정4_유료전환_집중": "12억명 중 1억명(8.3%) 전환율을 12%로 올리는 기존 무료 사용자 전환에 집중한다.",
    "결정5_IPO_연기_옵션": "매출 구조가 IPO를 감당할 수 있을 때 상장하는 연기 옵션을 열어둔다.",
    "결정6_다변화": "데이터센터·광고·코딩 외 사이버보안·신약·기업 고객 등 비상관 사이클로 수익원을 다변화한다.",
}


def show():
    print("\n=== 오픈AI 전략 판별 ===\n")
    for k, lines in VERDICT.items():
        print(f"## {k}")
        for ln in lines:
            print(f"  {ln}")
        print()
    print("=== 더 나은 의사결정 ===\n")
    for k, v in BETTER_DECISION.items():
        print(f"## {k}\n  {v}\n")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    show()
    gates = build_gates()
    bad = {"text": "매출만 늘리면 된다. 토큰이 싸져서 매출이 늘어난다. 12억명을 매출로 바꾼다. 6개월만 남긴다. IPO를 위해 전략을 바꾼다."}
    print("검증(나쁜 전략):", gates.check(bad).result, "|", gates.check(bad).reason)
    good = {
        "text": "매출만 늘리면 안 된다. 적자 구조 소진 매출을 같이 봐야 한다. 토큰값 하락은 단가 하락이다. 12억명 중 유료 전환을 올려야 한다. 빨리 팔되 싸게 팔면 안 된다. 장기 투자를 유지한다. IPO는 수단이다. 다변화 여러 사이클",
        "cycles": ["기업", "광고", "사이버보안", "신약"],
    }
    print("검증(좋은 전략):", gates.check(good).result, "|", gates.check(good).reason)
    loop = ProposalLoop(gates, max_attempts=5)
    bank = {
        1: {"text": "매출만 늘리면 된다."},
        2: {"text": "매출만 늘리면 된다. 토큰이 싸져서 매출이 늘어난다."},
        3: good,
    }
    res = loop.run("오픈AI 전략", lambda i, a, p: bank.get(a, bank[3]))
    print(f"ProposalLoop: {res['status']} {res['attempts']}번 만에 통과")
    print("\nFermi 각주:")
    for n in DOMAIN_DB["fermi_notes"]:
        print(f"  - {n}")
