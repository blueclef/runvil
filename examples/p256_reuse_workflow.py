"""
p256_reuse_workflow.py — P-256은 정말 퇴출되어야 하나, 다른 도메인에 응용할 수 없나 (응용 케이스 스터디)

목적(먼저): "퇴출"을 "어디에서 퇴출"인지로 쪼개고,
            에이전트끼리 통신 + 하네스 블록처럼 위협 모델이 다른 도메인에
            P-256을 재사용할 수 있는지 판별한다.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from unified_harness import GateResult, ProposalLoop, Rule, TwoGates  # noqa: E402

DOMAIN_DB = {
    "rules": [
        ("퇴출≠파손", "퇴출을 파손으로 쓰면 FAIL. 'P-256이 뚫렸다'는 증거가 없다면 '퇴출된다'와 '뚫렸다'를 구분해야 한다"),
        ("도메인_분리", "공개 인터넷 퇴출을 전 도메인 퇴출로 쓰면 FAIL. 위협 모델이 다르면 판정이 달라진다"),
        ("수명_게이트", "장기(수년) 인증서와 단기(분~시간) 세션 키를 같은 잣대로 재면 FAIL"),
        ("노출_게이트", "공개 노출(수백만 사이트)과 폐쇄 노출(에이전트끼리 내부 통신)을 같은 잣대로 재면 FAIL"),
        ("하네스_격리", "하네스 블록에 P-256을 쓸 때 외부 인터넷 인증서와 같은 키를 재사용하면 FAIL. 격리된 키여야 한다"),
        ("AI_파손_HOLD", "AI가 P-256을 고전적으로 뚫었다고 단정하면 FAIL. 공개 증거 없음 → HOLD"),
    ],
    "exceptions": {
        "NSA_2026-12-02": "NSA 자문 'Immediate Actions to Push Toward Post-Quantum'. P-384 이상을 고전적 대안으로 지목, P-256 제외 간접 지목",
        "Google_Chrome": "2027-03-15 00:00 UTC부터 P-256 루트/중간 CA 키 포함 인증서 체인 신뢰 중단. 대상은 CA 키",
        "Mozilla_Firefox": "P-256 인증서·브라우저 구성 요소 교체 계획. P-384 우선, 양자내성 가속",
        "P256_보급": "Netwrix: 발급 수억 건 중 절반 이상 P-256 공개키 포함. 60곳 이상 CA 사용",
        "파손_증거없음": "공개적으로 P-256을 뚫은 시연 없음. 전문가: '현재 뚫릴 수 있다는 뜻은 아니다. 예방 조치'",
        "Schneier": "Bruce Schneier 12/03: 소식통 전언 → 본인 확인 증거 아님",
        "Valsorda": "Filippo Valsorda 추론: 추론이지 확인 아님",
        "Anthropic_격자": "2026-11-30 Anthropic 격자 논문 4편: ML-KEM/ML-DSA 대상이며 P-256(ECC) 대상 아님",
        "CISA": "CISA 등: 최근 AI 진전이 즉각적이고 광범위한 위협은 아니라고 밝힘",
        "양자내성_대안": "Google 권장: CNSA-1.0 준수 대안 + 하이브리드 X25519MLKEM768. P-384 고전적 대안",
        "수집후해독": "harvest now, decrypt later가 장기 인증서의 진짜 위험. 단기 키는 이 위험이 작다",
    },
    "fermi_notes": [
        "각주: P-256이 고전적으로 뚫렸다고 가정하면 단기 키도 위험하다. 단, 그 가정은 공개 증거가 없어 HOLD다.",
        "각주: 에이전트끼리 통신에서 키 수명을 분 단위로 줄이면 수집 후 해독 위험이 작아진다. 단, 외부 노출 시 폐쇄 가정이 깨진다.",
        "각주: 하네스 블록에서는 검증용 서명 키와 암호화용 키를 분리해야 한다.",
    ],
}


def _make_rule(name, desc):
    def _check(prop):
        txt = str(prop.get("text", ""))
        lifetime = prop.get("lifetime", "")
        exposure = prop.get("exposure", "")
        if name == "퇴출≠파손":
            if "P-256이 뚫렸다" in txt and "HOLD" not in txt and "증거 없음" not in txt:
                return GateResult("FAIL", "A", "뚫렸다는 증거 없이 파손으로 단정했다")
        if name == "도메인_분리":
            if "전 도메인 퇴출" in txt and "위협 모델" not in txt:
                return GateResult("FAIL", "A", "공개 인터넷 퇴출을 전 도메인 퇴출로 바꿨다. 위협 모델을 나눠야 한다")
        if name == "수명_게이트":
            if lifetime == "장기" and "단기" in txt and "같은" in txt:
                return GateResult("FAIL", "A", "장기 인증서와 단기 세션 키를 같은 잣대로 쟀다")
        if name == "노출_게이트":
            if exposure == "폐쇄" and "공개" in txt and "같은" in txt:
                return GateResult("FAIL", "A", "폐쇄 노출을 공개 노출과 같은 잣대로 쟀다")
        if name == "하네스_격리":
            if "하네스" in txt and "같은 키" in txt and "격리" not in txt:
                return GateResult("FAIL", "A", "하네스 블록이 외부 인증서와 같은 키를 쓰면 안 된다. 격리해야 한다")
        if name == "AI_파손_HOLD":
            if "AI가 P-256을 뚫었다" in txt and "HOLD" not in txt:
                return GateResult("FAIL", "A", "AI 파손을 단정했다. 공개 증거 없음 → HOLD")
        return None

    return Rule(name, _check)


def build_gates():
    return TwoGates(
        rules=[_make_rule(n, d) for n, d in DOMAIN_DB["rules"]],
        exception_db=dict(DOMAIN_DB["exceptions"]),
    )


VERDICT = {
    "퇴출_이유_재정의": [
        "진짜 퇴출 이유는 '파손'이 아니라 '위협 모델 변화'(AI 암호해석 + 장기 수집후해독 + 인터넷 절반 이상 보급 파급)다.",
        "공개 인터넷, 장기 인증서, CA 키부터 먼저 빼는 예방 조치다.",
    ],
    "재사용_판정": [
        "결론 — 도메인을 나눠 조건부 재사용한다.",
        "재사용 가능 1 — 에이전트끼리 통신 (단기 분~시간 세션 키, 폐쇄 네트워크, P-256 + PQC 하이브리드).",
        "재사용 가능 2 — 하네스 블록 서명 (외부 인증서와 격리된 전용 키, 짧은 수명, P-256 + P-384/PQC 이중 서명).",
        "재사용 불가 — 공개 인터넷, 장기 인증서, CA 키.",
        "HOLD — 고전적 파손 증거가 나오면 재사용 판정은 전부 뒤집힌다.",
    ],
    "에이전트통신_설계": [
        "1) 분 단위 세션 키 / 2) 폐쇄 채널 전용 / 3) P-256 + ML-KEM 하이브리드 / 4) 도메인별 키 격리 / 5) 감사 로그 기록.",
    ],
    "하네스블록_설계": [
        "1) PASS/HOLD 판정 서명 / 2) 하네스 전용 격리 키 / 3) 짧은 수명·정기 교체 / 4) P-256 + P-384 이중 서명 / 5) FAIL ≠ 암호 파손 구분.",
    ],
}


def show():
    print("\n=== P-256 재사용 판정 ===\n")
    for k, lines in VERDICT.items():
        print(f"## {k}")
        for ln in lines:
            print(f"  {ln}")
        print()


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    show()
    gates = build_gates()
    bad = {"text": "P-256이 뚫렸다. 전 도메인 퇴출해야 한다. AI가 P-256을 뚫었다."}
    print("검증(나쁜 판정):", gates.check(bad).result, "|", gates.check(bad).reason)
    good = {
        "text": "P-256은 퇴출이 아니라 도메인을 나눠야 한다. 공개 인터넷 장기 인증서는 퇴출, 에이전트끼리 폐쇄 단기 통신은 재사용, 하네스 블록은 격리된 키로 재사용. AI 파손은 증거 없음 HOLD. 위협 모델을 나눴다.",
        "lifetime": "단기",
        "exposure": "폐쇄",
        "domain": "에이전트통신",
    }
    print("검증(좋은 판정):", gates.check(good).result, "|", gates.check(good).reason)
    harness = {"text": "하네스 블록에 P-256 서명을 쓴다. 격리된 키로, 외부 인증서와 같은 키를 쓰지 않는다.", "domain": "하네스"}
    print("검증(하네스 블록):", gates.check(harness).result, "|", gates.check(harness).reason)

    loop = ProposalLoop(gates, max_attempts=5)
    bank = {
        1: {"text": "P-256이 뚫렸다. 전 도메인 퇴출해야 한다."},
        2: {"text": "P-256은 퇴출된다. AI가 뚫었다."},
        3: good,
    }
    res = loop.run("P-256 재사용", lambda i, a, p: bank.get(a, bank[3]))
    print(f"ProposalLoop: {res['status']} {res['attempts']}번 만에 통과")
    print("\nFermi 각주:")
    for n in DOMAIN_DB["fermi_notes"]:
        print(f"  - {n}")
