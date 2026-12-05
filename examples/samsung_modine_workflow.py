"""
samsung_modine_workflow.py — 삼성 x 모덱서스(Modexus, 구 모딘) 해석 하네스 (응용 케이스 스터디)

목적(먼저): 왜 이 시점에 합병을 추진하는가, 어떤 그림을 그리는가,
            경영 방향은 무엇이고, 향후 어떤 가치를 창출하는가 — 를
            "기사 요약"이 아니라 "검증 가능한 해석"으로 만드는 것.

구조: 목적 → 입력(어댑터) → 게이트 A/B → 결과(해석 / HOLD)
      + ProposalLoop: LLM이 해석을 제안하고, 게이트를 통과할 때까지 다시 쓴다.

주의: 이 파일의 사실은 2026-12-05 기사 + 공개 검색 확인분이다.
      Bloomberg 보도 자체는 "협상 중, 무산 가능"이므로, 거래 성사는 HOLD다.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from unified_harness import GateResult, ProposalLoop, Rule, TwoGates  # noqa: E402

# ============ 1. 도메인 DB — M&A / 냉각 / 데이터센터 ============
DOMAIN_DB = {
    "rules": [
        ("협상≠성사", "협상 중을 성사로 쓰면 틀렸다. '이르면 내주 발표' '무산될 수도'는 HOLD다"),
        ("주가≠가치", "시간외 60% 폭등을 '시장이 가치를 인정했다'로 쓰면 틀렸다. 단기 반응은 가치 판단이 아니다"),
        ("냉각=병목", "AI 칩 열을 식히는 냉각을 부수적 설비로 쓰면 틀렸다. 냉각이 없으면 증설이 멈추는 병목이다"),
        ("두 번 사면 그림이다", "플랙트 + 모덱서스를 따로따로 쓰면 틀렸다. 두 번 사면, 그림(전략)이 있다"),
        ("독립 유지 = 전문성 유지", "인수 후 통합을 당연시하면 틀렸다. 플랙트 사례는 브랜드·경영진·독립 자회사 유지였다"),
    ],
    "exceptions": {
        "Bloomberg_2026-12-04": "Bloomberg 12/4 보도: 삼성전자가 모덱서스 전액 현금 인수 막바지 협상 중, 이르면 내주 발표, 최종 결정 없음, 무산 가능",
        "가격_150억달러": "Bloomberg 보도 기준 약 150억달러 전액 현금. 삼성·모덱서스 공식 확인 없음 → HOLD. 기사에는 가격 없음",
        "모덱서스_시가총액": "기사: 정규장 142.59달러, 시총 약 76억달러. 시간외 232달러대, 60%대 폭등",
        "모덱서스_사명": "2026-11-16 주주 투표로 모딘 매뉴팩처링 → 모덱서스 솔루션스(Modexus Solutions)로 사명 변경. NYSE 티커 MOD 유지.",
        "모덱서스_역사": "1916년 아서 B. 모딘 설립, 위스콘신주 러신. 110년 열관리 기업",
        "모덱서스_분사": "2026-10-01 Performance Technologies 사업을 분사해 Gentherm과 결합. 남은 회사가 데이터센터 + 상업 HVAC에 집중",
        "모덱서스_사업": "데이터센터 냉각(공랭+수랭), 산업 공정 냉각, 상업 공기질, 냉동·냉장, 난방·환기.",
        "모덱서스_성장": "Bloomberg: 하이퍼스케일러 대상 대형 냉각 시스템이 가장 빠르게 성장. 2005년 영국 에어데일 인수로 데이터센터 냉각 진입, 2018년 매출 20억달러 돌파",
        "모덱서스_데이터센터_전망": "검색 확인: FY2029 데이터센터 매출 목표 45~65억달러, FY2026 11억달러에서. (회사 목표치 — 달성 여부 HOLD)",
        "플랙트_인수": "2025-05 계약, 2025-11-06 완료. 독일 플랙트그룹 지분 100%, 15억유로(약 2조1425억~2조4835억원). 유럽 최대 HVAC",
        "플랙트_운영": "기사: 브랜드 유지, 기존 경영진·임직원, 독립 자회사로 운영한다는 구상",
        "삼성_최대인수": "종전 최대는 2017년 하만 80억달러. 모덱서스 성사 시 한국 기업 해외 M&A 사상 최대 규모 전망",
        "삼성_주가_시총": "기사: 삼성전자 주가 올해 56%+ 상승, 시총 1116조원",
        "경쟁사": "기사: 다이킨, LG전자, 버티브 등도 데이터센터 냉각에 대규모 투자 중",
        "AI_열": "AI 칩은 막대한 열을 낸다. 데이터센터가 늘수록 냉각 설비 중요성이 커진다 (기사)",
        "AI_M&A_물결": "Bloomberg 해석: 기술·에너지 기업들이 데이터센터·전력 인프라 투자 잡으려 경쟁하면서 일어난 AI발 M&A 물결의 하나",
    },
    "fermi_notes": [
        "각주: 모덱서스 150억달러가 76억달러 시총의 약 2배 프리미엄이면, 삼성은 '현재 가치'가 아니라 '증설 병목 해소 + 미주 거점 + 하이퍼스케일러 고객'이라는 미래 가치를 사는 셈이다. 단, 가격은 Bloomberg 보도 기준이며 공식 확인 없음.",
        "각주: 플랙트(유럽) + 모덱서스(미주)면, 삼성은 유럽·미주·아시아를 잇는 냉각 삼각을 갖는다. 단, '아시아'는 기사에 명시 없음. 삼성 본사가 아시아에 있다는 사실에서 나온 해석이다.",
        "각주: 데이터센터 매출이 FY2026 11억 → FY2029 45~65억달러 목표가 맞다면, 연평균 40%+ 성장이다. 단, 회사 목표치이며, 달성 여부는 HOLD다.",
    ],
}


def _make_rule(name: str, desc: str) -> Rule:
    def _check(proposal):
        txt = str(proposal.get("text", "")) + " " + str(proposal.get("해석", ""))
        if name == "협상≠성사":
            if "인수했다" in txt and "협상" not in txt and "HOLD" not in txt:
                return GateResult("FAIL", "A", "협상 중을 성사로 썼다. HOLD가 필요하다")
        if name == "주가≠가치":
            if "시장이 가치를 인정" in txt or "가치가 입증" in txt:
                return GateResult("FAIL", "A", "시간외 폭등을 가치 인정으로 썼다")
        if name == "냉각=병목":
            if "부수적" in txt and "냉각" in txt:
                return GateResult("FAIL", "A", "냉각을 부수적 설비로 썼다. 병목이다")
        if name == "두 번 사면 그림이다":
            if "플랙트" in txt and "모덱서스" in txt and "그림" not in txt and "전략" not in txt and "삼각" not in txt:
                return GateResult("FAIL", "A", "두 인수를 따로 썼다. 그림을 그려야 한다")
        if name == "독립 유지 = 전문성 유지":
            if "통합" in txt and "독립" not in txt and "HOLD" not in txt:
                return GateResult("FAIL", "A", "인수 후 통합을 당연시했다. 플랙트 사례는 독립 유지였다")
        return None

    return Rule(name, _check)


def build_gates() -> TwoGates:
    rules = [_make_rule(n, d) for n, d in DOMAIN_DB["rules"]]
    return TwoGates(rules=rules, exception_db=dict(DOMAIN_DB["exceptions"]))


# ============ 2. 해석 — 4개 질문에 답한다 ============
INTERPRETATION = {
    "왜_이_시점인가": [
        "1) AI 데이터센터 증설이 냉각을 병목으로 만들었다. 칩이 더 뜨거워지고 랙 밀도가 올라가면 공랭만으로 안 되고 수랭·CDU·침지까지 가야 한다.",
        "2) 모덱서스가 막 '팔 수 있는 형태'가 됐다. 2026-10-01 Performance Technologies 분사 + 2026-11-16 사명 변경으로 순수 열관리 회사가 됐다.",
        "3) 삼성에 돈이 있다. 주가 올해 56%+ 상승, 시총 1116조원. 단, 가격 150억달러는 Bloomberg 보도 기준, 공식 확인 없음 → HOLD.",
        "4) 플랙트 인수(2025-11 완료) 후 1년 만에 두 번째 빅딜이다.",
    ],
    "어떤_그림인가": [
        "그림은 '칩 → 냉각 → 전력'으로 이어지는 AI 인프라 전체를 잡는 것이다.",
        "지도로 보면: 플랙트(유럽) + 모덱서스(미주) + 삼성 본사(아시아) = 냉각 삼각 거점.",
        "제품으로 보면: 공랭(플랙트 강점) + 수랭·CDU·침지(모덱서스 강점) = 전 구간 커버.",
        "고객으로 보면: 칩 고객과 냉각 고객이 같은 하이퍼스케일러.",
    ],
    "경영방향": [
        "방향 1 — '인수하고, 건드리지 않는다' (플랙트 독립 자회사 사례; 모덱서스 운영 방식은 미정 → HOLD).",
        "방향 2 — '반도체와 냉각을 묶는다' (데이터센터 설계 단계부터 냉각 통합).",
        "방향 3 — '유럽·미주·아시아를 잇는다'.",
        "방향 4 — '경쟁사와 다르게 간다' (칩 발열 데이터 활용 가능성은 해석이며 확인 필요 → HOLD).",
    ],
    "향후_가치": [
        "가치 1 — '병목을 파는 가치'.",
        "가치 2 — '칩이 팔리는 가치'.",
        "가치 3 — '하이퍼스케일러 관계 가치'.",
        "가치 4 — '프리미엄 가치' (150억달러 보도 기준 → HOLD).",
    ],
    "HOLD_목록": [
        "HOLD 1 — 거래 성사 여부. Bloomberg 보도 + '무산될 수도'. 삼성·모덱서스 공식 확인 없음.",
        "HOLD 2 — 가격 150억달러. 기사에 가격 없음. Bloomberg 보도 기준이며 공식 확인 없음.",
        "HOLD 3 — 모덱서스 운영 방식. 플랙트 방식과 같을지 확인 필요.",
        "HOLD 4 — 모덱서스 FY2029 목표 45~65억달러. 회사 목표치이며 달성 여부 확인 필요.",
        "HOLD 5 — 칩 발열 데이터가 냉각 설계에 실제로 쓰이는지. 해석이며 확인 필요.",
    ],
}


def show_interpretation():
    print("\n=== 삼성 x 모덱서스 — 검증 가능한 해석 ===\n")
    for k, lines in INTERPRETATION.items():
        print(f"## {k}")
        for ln in lines:
            print(f"  {ln}")
        print()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    show_interpretation()
    gates = build_gates()
    bad = {"text": "삼성이 모덱서스를 인수했다. 시장이 가치를 인정했다. 냉각은 부수적 설비다."}
    print("검증 시험(나쁜 해석):", gates.check(bad).result, "|", gates.check(bad).reason)
    good = {"text": "삼성이 모덱서스와 협상 중이다. HOLD. 플랙트(유럽) + 모덱서스(미주) 그림으로, 전략은 냉각 병목 해소다. 통합이 아니라 독립 유지가 플랙트 사례였다. HOLD."}
    print("검증 시험(좋은 해석):", gates.check(good).result, "|", gates.check(good).reason)

    loop = ProposalLoop(gates, max_attempts=5)
    bank = {
        1: {"text": "삼성이 모덱서스를 인수했다. 시장이 가치를 인정했다."},
        2: {"text": "삼성이 모덱서스와 협상 중이다. 냉각은 부수적 설비다."},
        3: {"text": "삼성이 모덱서스와 협상 중이다. HOLD. 플랙트(유럽) + 모덱서스(미주) 그림으로, 전략은 냉각 병목 해소다. 통합이 아니라 독립 유지가 플랙트 사례였다. HOLD."},
    }
    res = loop.run("삼성 x 모덱서스 해석", lambda issue, attempt, prev: bank.get(attempt, bank[3]))
    print(f"\nProposalLoop: {res['status']} {res['attempts']}번 만에 통과")
    print(f"Fermi 각주 ({len(DOMAIN_DB['fermi_notes'])}개): 본문에 사실처럼 쓰지 않는다")
    for n in DOMAIN_DB["fermi_notes"]:
        print(f"  - {n}")
