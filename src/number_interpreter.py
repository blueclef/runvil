"""
숫자 해석기 — 문법 우선 (Grammar-first), DB는 사실만.

순서:
1. 문법 (number_grammar) — N만M, N억M만, N년 반, 고유어, 분수, 순위. 추론 가능.
2. DB (memory) — 프리밸류, 협상 상태, 출처 판정 같은 추론 불가능한 사실만.
3. 둘 다 없으면 HOLD.

빌린 아이디어 (코드를 복사한 게 아니라, 문법 구조를 참고함):
- Apache Lucene Nori KoreanNumberFilter (Apache-2.0)
- Microsoft Recognizers-Text (MIT)
- toss/es-hangul (MIT)
"""
import re


def _load_defs_from_db(domain):
    try:
        import memory as _mem
        rows = _mem.load_number_defs(None)
        if rows:
            return {
                pat: (definition, unit, denom, timebase, pitfall)
                for pat, definition, unit, denom, timebase, pitfall in rows
            }
    except Exception:
        pass
    return None


DOMAIN_DEFS = {
    "ECON": {
        r"연환산 매출|ARR": ("연환산 매출", "달러/년 환산", "해당 시점 월 매출 x 12", "시점 기준, 실제 1년 매출 아님", "실제 1년 매출로 읽지 말 것"),
        r"연환산.*광고|광고.*연환산": ("광고 연환산 매출", "달러/년 환산", "해당 시점 월 광고 매출 x 12", "시점 기준", "실제 광고 매출로 읽지 말 것"),
        r"보유 자산|보유.*자산": ("보유 자산", "달러", "자산 전체", "3분기 말 기준", "현금과 같지 않음. 현금 != 자산"),
        r"전체 토큰.*처리량|모델.*전체.*토큰": ("모델별 점유율", "%", "해당 모델 전체 토큰", "동일 기간", "전체 오픈라우터 중 %가 아님. 해당 모델 내 %임"),
        r"호출": ("호출 요청 수", "건", "해당 기간 누적", "입점 후 1개월", "호출 1건에 토큰 여러 개. 6000만건 != 6000만명"),
        r"지출.*약정|약정.*지출|컴퓨팅.*지출": ("컴퓨팅 지출 약정", "달러", "2030년까지 약정 총액", "약정 기간 전체", "약정 = 약속. 실제 지출과 다름"),
        r"자금 조달 목표|투자 유치.*목표": ("자금 조달 목표", "달러", "신규 조달 목표액", "발표 시점", "확정 조달액 아님"),
        r"기업가치|목표 기업가치": ("목표 기업가치", "달러", "조달 시 평가액", "조달 시점", "시가총액과 다름"),
        r"전망치.*하회|내부 전망치": ("내부 전망치 대비 차이", "%", "내부 전망치 분모", "4분기 내부 전망", "외부 전망치로 읽지 말 것. '20% 가까이'는 근사치"),
        r"배치하겠다고|배치.*전문가|FDE.*명|현장.*배치": ("FDE 배치 인원", "명", "해당 기업 발표 배치 인원", "발표 시점", "실제 배치 완료 아님. 발표 = 계획"),
        r"FDE.*투자|투자.*FDE|Frontier.*투자": ("FDE 투자 발표액", "달러", "해당 기업 발표 투자 총액", "발표 시점", "실제 집행액 아님. 발표 = 계획"),
        r"자체 개발|외부 구매.*대체|대체하기로|코딩 에이전트.*자체 개발|응답자 중.*코딩": ("자체 개발 전환 응답률", "%", "AI 활용 기업 응답자 분모", "McKinsey 2026 조사", "전체 기업 %가 아님. AI 활용 기업 중 %임"),
        r"매출.*감소|감소할 위험|서비스 부문": ("매출 감소 위험 전망", "%", "해당 서비스 부문 매출 분모", "단기~중기 전망", "확정 감소가 아님. 전망임. AlixPartners 분석"),
        r"선제적 할인|할인.*요구": ("고객 할인 요구 수준", "%", "사업 대가 분모", "사례 기준", "모든 고객이 요구한 게 아님. 사례임"),
        r"EBIT.*기여|기여했다고": ("AI의 EBIT 기여 응답률", "%", "AI 활용 기업 응답자 분모", "McKinsey 2026 조사", "EBIT이 37% 늘었다는 뜻이 아님. 기여했다고 답한 비율임"),
        r"EBIT.*5%|5%.*귀속|고성과": ("고성과 기업 비율", "%", "전체 응답자 분모", "McKinsey 2026 조사", "6%는 고성과 기업 비율. EBIT 5% 자체가 아님"),
        r"취소될|프로젝트.*취소|에이전틱": ("에이전틱 AI 프로젝트 취소 전망", "%", "에이전틱 AI 프로젝트 분모", "2027년 말까지 전망", "확정 취소가 아님. Gartner 전망"),
        r"GPU 가동률|가동률.*높였": ("GPU 가동률", "%", "GPU 용량 분모", "SCP 도입 전후", "한 고객사(VESSL AI) 사례. 전체 고객 평균이 아님"),
        r"아웃바운드.*처리|아웃바운드 업무": ("아웃바운드 자동 처리 건수", "건/일", "하루 평균", "2026년 2월 이후", "DB손해보험 사례. 삼성SDS 전체 평균이 아님"),
        r"보상 직원|집중할 수": ("보상 직원 수", "명", "DB손해보험 보상 직원", "사례 시점", "감원이 아님. 업무 집중 환경 마련이라는 회사 설명"),
        r"개선 사항.*발굴|개선 사항": ("개선 사항 발굴 건수", "건", "45일간 메신저 실무 적용", "Vision X 활동", "기획예산처 사례. 전체 AX 성과가 아님"),
        r"손실": ("손실 규모", "달러/기간", "해당 기간", "기사 기준 기간", "손실 != 부채. 손실은 흐름, 부채는 잔액"),
        r"PSR|주가매출비율": ("주가매출비율", "배", "직전 12개월 매출 분모", "상장 첫날 종가 또는 공모가 기준 — 기준을 밝혀야 함", "PSR 109배(종가)와 91배(공모가)는 같은 회사의 다른 기준이다. 섞지 말 것"),
        r"공모가.*상승률|첫날.*상승률": ("공모가 대비 첫날 종가 상승률", "%", "공모가 분모", "상장 첫날", "상승률 != 수익률. 첫날 종가 기준이다"),
        r"최고가.*최저가|최고가와 최저가": ("첫날 최고-최저가 차이", "%", "최저가 또는 공모가 분모 — 기사를 확인해야 함", "상장 첫날", "%의 분모가 무엇인지 밝혀야 한다. 그냥 20%가 아니다"),
        r"순매수|순매수했다": ("순매수액", "달러", "해당 기간 매수-매도", "기사 기준 기간", "순매수 = 총 매수가 아니다. 매도 뺀 값이다"),
        r"자사주.*사들|자사주 매입": ("자사주 매입액", "달러/년", "해당 연도", "최근 몇 년", "매입 중단 ≠ 매도. 매입을 안 한 거다"),
        r"순주식발행|순주식.*발행": ("순주식발행액", "달러", "신규 발행 - 자사주 매입", "해당 기간", "발행액 ≠ 순발행액. 자사주 매입을 뺀 값이다"),
        r"매출.*배|시총.*배|시가총액.*배": ("시가총액 / 매출 배율", "배", "직전 12개월 매출 분모", "공모가 또는 첫날 종가 기준", "기준(공모가/종가)을 밝혀야 한다"),
        r"손실을 봤다|손실.*%": ("평균 손실률", "%", "첫날 종가 매입가 분모", "3년 뒤", "평균 손실률 ≠ 모든 투자자가 손실을 봤다는 뜻. 평균이다"),
        r"직전 12개월|12개월 매출": ("직전 12개월 매출", "달러", "상장 직전 12개월", "상장 시점", "12개월 = 기간이지, 매출액이 아니다. 단위를 섞지 말 것"),
    },
    "TECH": {
        r"토큰.*처리|누적.*토큰|AI 토큰": ("누적 토큰 처리량", "개", "해당 기간 누적", "입점 후 1개월", "토큰 수 != 호출 수. 토큰과 호출을 섞지 말 것"),
        r"호출": ("호출 요청 수", "건", "해당 기간 누적", "입점 후 1개월", "호출 1건에 토큰 여러 개. 6000만건 != 6000만명"),
        r"전체 토큰.*처리량": ("모델별 점유율", "%", "해당 모델 전체 토큰 분모", "동일 기간", "전체 오픈라우터 중 %가 아님. 해당 모델 내 %임"),
        r"컨텍스트.*예산|컨텍스트.*창": ("컨텍스트 예산", "토큰", "세션당 상한", "실행 시점", "창 크기 != 사용량"),
        r"성공률|정답.*성공률": ("성공률", "%", "실행 횟수 분모", "설정별 실행", "성공률 != 정확도. 정답 성공과 부분 정확을 섞지 말 것"),
    },
    "SPACE": {
        r"3톤|추력.*톤|톤.*추력|톤.*메탄엔진|메탄엔진": ("추력 등급", "톤 (추력)", "엔진 1기 기준", "시험 시점", "톤은 무게가 아니다. 추력 등급이다. 3톤 엔진 != 3톤짜리 물건"),
        r"엔진.*기|메인 엔진|상단 엔진": ("엔진 대수", "기", "해당 발사체 기준", "계획 시점", "기 = 엔진 개수. 발사 횟수가 아니다"),
    },
    "AI_POLICY": {
        r"신원 확인|책임 소재": ("운영 기준", "없음", "공통 기준 논의 중", "간담회 시점", "기준 확정 아님. 논의 중임"),
    },
}

DOMAIN_HINTS = {
    "ECON": ["매출", "전망치", "기업가치", "자금 조달", "IPO", "손실", "자산", "지출", "달러"],
    "TECH": ["토큰", "호출", "컨텍스트", "성공률", "젬마", "오픈라우터", "모델 호출"],
    "AI_POLICY": ["신원 확인", "책임 소재", "간담회"],
    "SPACE": ["발사체", "터보펌프", "메탄엔진", "궤도", "연소시험", "연소기"],
}


def detect_domain(text: str) -> str:
    scores = {d: sum(1 for h in hints if h in text) for d, hints in DOMAIN_HINTS.items()}
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else "ECON"


def interpret(text: str, domain: str = "AUTO") -> dict:
    """입력 문장 -> 숫자 의미 카드 목록. 요약이 아니라 결정적 정의다."""
    dom = detect_domain(text) if domain == "AUTO" else domain
    _db = _load_defs_from_db(dom)
    if _db:
        defs = _db
    else:
        defs = {}
        for _d in ["ECON", "TECH", "SPACE", "AI_POLICY"]:
            if _d != dom:
                defs.update(DOMAIN_DEFS.get(_d, {}))
        defs.update(DOMAIN_DEFS.get(dom, {}))

    cards = []
    sentences = re.split(r"(?<=[.!?다요])\s+|\n+", text)
    for sent in sentences:
        try:
            from number_grammar import parse_korean_number as _gk, parse_native as _gn, parse_fraction as _gf, is_rank as _gr
        except Exception:
            _gk = _gn = _gf = _gr = None

        if _gn and _gf:
            for _m in re.finditer(
                r"\d+분의\s*\d+|(?<![가-힣])한\s+[가-힣]+|(?<![가-힣])두\s+[가-힣]+|(?<![가-힣])세\s+[가-힣]+|"
                r"(?<![가-힣])네\s+[가-힣]+|(?<![가-힣])다섯\s+[가-힣]+|(?<![가-힣])여섯\s+[가-힣]+|"
                r"(?<![가-힣])열\s+[가-힣]+|(?<![가-힣])스무\s+[가-힣]+",
                sent,
            ):
                _tok = _m.group(0).strip()
                _fr = _gf(_tok)
                if _fr:
                    cards.append({
                        "number": _tok, "definition": "분수 (문법)", "unit": "분수",
                        "denominator": _fr[2], "timebase": "문장 기준",
                        "pitfall": "분수는 비율이지, 개수가 아니다.", "domain": dom,
                        "window": sent.strip(), "grammar_value": _fr[0],
                    })
                    continue
                _nv, _nu = _gn(_tok)
                if _nv is not None:
                    cards.append({
                        "number": _tok, "definition": "고유어 수사 (문법)", "unit": _nu,
                        "denominator": "문장 기준", "timebase": "문장 기준",
                        "pitfall": "고유어 수사는 개수다.", "domain": dom,
                        "window": sent.strip(), "grammar_value": _nv,
                    })

        for m in re.finditer(
            r"\d+억\d+만\d*\s*(?:달러|원|개월|테라바이트|기가바이트|종|개|건|%|회|톤|기|월|명|PM|도|TB|배|년|주|일|위)|"
            r"\d+만\d+\s*(?:달러|원|개월|테라바이트|기가바이트|종|개|건|%|회|톤|기|월|명|PM|도|TB|배|년|주|일|위)|"
            r"\d{1,3}(?:,\d{3})+(?:\.\d+)?\s*(?:억|만)?\s*(?:달러|원|개월|테라바이트|기가바이트|종|개|건|%|회|톤|기|월|명|PM|도|TB|배|년|주|일|위)|"
            r"\d+(?:\.\d+)?(?:~\d+(?:\.\d+)?)?\s*(?:억|만)?\s*(?:달러|원|개월|테라바이트|기가바이트|종|개|건|%|회|톤|기|월|명|PM|도|TB|배|년|주|일|위)",
            sent,
        ):
            num = m.group(0).strip()
            _ctx = sent[max(0, m.start() - 20):m.start()]
            if re.match(r"^\d+(?:\.\d+)?$", num.strip()) and re.search(r"Blue Whale|블루웨일|버전", _ctx):
                continue
            if re.search(r"\d+\s*월$", num):
                continue
            if re.search(r"(지난달|다음달|지난|다음)\s*" + re.escape(num), sent):
                continue
            if re.search(r"\d{4}\s*년$", num):
                continue
            if "월" in num and re.search(r"지난\s*$", _ctx):
                continue

            if re.match(r"^\d+\s*종$", num.strip()):
                cards.append({
                    "number": num, "definition": "종류 수 (문법)", "unit": "종",
                    "denominator": "문장 기준", "timebase": "문장 기준",
                    "pitfall": "종은 종류 수다. 12종 = 12개의 종류. 12개와 같은 뜻이다.",
                    "domain": dom, "window": sent.strip(),
                })
                continue
            if re.match(r"^\d+(?:\.\d+)?\s*(개월|년|일)$", num.strip()):
                _unit = re.match(r"^\d+(?:\.\d+)?\s*(개월|년|일)$", num.strip()).group(1)
                cards.append({
                    "number": num, "definition": "기간/날짜 (문법)", "unit": _unit,
                    "denominator": "문장 기준", "timebase": "문장 기준",
                    "pitfall": "기간/날짜는 양이 아니다. 12개월 != 12개, 3년 != 3개.",
                    "domain": dom, "window": sent.strip(),
                })
                continue

            before_near = sent[max(0, m.start() - 20):m.start()]
            after_near = sent[m.end():m.end() + 20]
            matched = None
            for pat, (name, unit, denom, timebase, pitfall) in sorted(defs.items(), key=lambda kv: -len(kv[0])):
                if not (re.search(pat, before_near) or re.search(pat, after_near)):
                    continue
                _pat_digits = re.findall(r"\d+", pat)
                if _pat_digits and not any(d in num for d in _pat_digits):
                    continue
                if re.search(r"\d+\s*(개월|년|일)$", num) and unit not in ("개월", "년", "일", "달러/기간", "기간"):
                    if unit in ("배", "%", "달러"):
                        continue
                if re.search(r"\d+(?:\.\d+)?배$", num) and unit == "%":
                    continue
                if re.search(r"\d+(?:\.\d+)?%$", num) and unit == "배":
                    continue
                if "%" in num and unit != "%":
                    continue
                if "건" in num and "건" not in unit:
                    continue
                if "개" in num and unit == "건":
                    continue
                if "달러" in num and "달러" not in unit:
                    continue
                if ("테라바이트" in num or num.strip().endswith("TB")) and "TB" not in unit:
                    continue
                if "톤" in num and "톤" not in unit:
                    continue
                if num.strip().endswith("기") and unit != "기":
                    continue
                matched = {
                    "number": num, "definition": name, "unit": unit,
                    "denominator": denom, "timebase": timebase,
                    "pitfall": pitfall, "domain": dom, "window": sent.strip(),
                }
                break

            if matched:
                cards.append(matched)
            else:
                _g = None
                try:
                    from number_grammar import parse_native as _gn2, parse_fraction as _gf2, is_rank as _gr2, parse_korean_number as _gk2
                    _fr = _gf2(num)
                    if _fr:
                        _g = {"number": num, "definition": "분수 (문법)", "unit": "분수", "denominator": _fr[2], "timebase": "문장 기준", "pitfall": "분수는 비율이지, 개수가 아니다. 분모를 밝혀야 한다.", "domain": dom, "window": sent.strip(), "grammar_value": _fr[0]}
                    elif _gr2(num):
                        _g = {"number": num, "definition": "순위 (문법)", "unit": "위", "denominator": "순위 기준 전체", "timebase": "문장 기준", "pitfall": "순위는 순서이지, 양이 아니다. 4위 != 4개.", "domain": dom, "window": sent.strip(), "grammar_value": num}
                    else:
                        _nv, _nu = _gn2(num) if _gn2 else (None, None)
                        if _nv is not None:
                            _g = {"number": num, "definition": "고유어 수사 (문법)", "unit": _nu, "denominator": "문장 기준", "timebase": "문장 기준", "pitfall": "고유어 수사는 개수다. 한/두/세 규칙으로 푼다.", "domain": dom, "window": sent.strip(), "grammar_value": _nv}
                        else:
                            _gv, _gu = _gk2(num) if _gk2 else (None, None)
                            if _gv is not None:
                                _g = {"number": num, "definition": "한국어 수 결합 (문법)", "unit": _gu, "denominator": "문장 기준", "timebase": "문장 기준", "pitfall": "N만M, N억M만 규칙으로 푼 값이다. DB 케이스가 아니다.", "domain": dom, "window": sent.strip(), "grammar_value": _gv}
                except Exception:
                    _g = None
                if _g:
                    cards.append(_g)
                    continue
                cards.append({
                    "number": num, "definition": "미분류", "unit": "확인 필요",
                    "denominator": "분모 불명", "timebase": "기준 불명",
                    "pitfall": "정의 없이 송고 금지. HOLD_INSUFFICIENT로 보낼 것",
                    "domain": dom, "window": sent.strip(),
                })

    seen = set()
    uniq = []
    for c in cards:
        k = (c["number"], c["definition"])
        if k not in seen:
            seen.add(k)
            uniq.append(c)

    try:
        import memory as _mem
        _gate = "BLOCKED_NO_CONTEXT" if any(c["definition"] == "미분류" for c in uniq) else "OK"
        for c in uniq:
            _mem.save_number_card("", c["number"], None, dom, _gate, c.get("window", "")[:500])
    except Exception:
        pass
    return {
        "domain": dom,
        "cards": uniq,
        "gate": "BLOCKED_NO_CONTEXT" if any(c["definition"] == "미분류" for c in uniq) else "OK",
    }


def render(cards_result: dict) -> str:
    lines = [f"[숫자 의미 카드 - 도메인: {cards_result['domain']} - 게이트: {cards_result['gate']}]"]
    for c in cards_result["cards"]:
        lines.append(
            f"- {c['number']} | 정의: {c['definition']} | 단위: {c['unit']} | "
            f"분모: {c['denominator']} | 시간기준: {c['timebase']} | 착각 방지: {c['pitfall']}"
        )
    return "\n".join(lines)


if __name__ == "__main__":
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    tests = [
        ("오픈AI의 11월 말 기준 연환산 매출이 500억달러로 두달 전과 거의 같은 수준이라고 보도했다. 이는 4분기 내부 전망치를 20% 가까이 밑도는 수치다.", "ECON"),
        ("KT가 오픈라우터에서 구글 젬마 4 31B 전체 토큰 처리량의 16~20%를 담당했다. 누적 토큰 5000억개, 호출 6000만건이다.", "TECH"),
        ("오픈AI는 2030년까지 약 7500억달러에 달하는 컴퓨팅 관련 지출을 약정한 상태다. 3분기 말 기준 보유 자산이 1300억달러를 넘었다.", "ECON"),
    ]
    for t, d in tests:
        r = interpret(t, domain=d)
        print(render(r))
        print()
