"""
domain_checker.py - 도메인별 두 게이트 (송고 파이프라인 검사기)

도메인:
  - korean_grammar: 조사, 띄어쓰기, 추진/받았다, 거론/확정, MAU, 순위
  - python_code: ast 파싱 + 흔한 실수 패턴 (가변 기본값, is/==, bare except)
  - english_grammar: 주어-동사 일치, a/an, its/it's, their/there, 이중 부정
  - rust_grammar: let mut, unwrap, clone, match, Vec::new
  - numbers / terms: number_interpreter / term_grammar 래퍼
"""
import ast
import re

EXCEPTIONS = {
    "korean_grammar": {
        "피클": "AI 비서 회사. 음식이 아니다.",
        "클로드": "AI 모델. 사람이 아니다.",
        "그린라이트": "AWS 기능명. 신호등이 아니다.",
        "트랜스폼": "AWS 서비스명. 일반 명사가 아니다.",
        "에이닷": "SKT AI 서비스. 사람이 아니다.",
        "그록": "xAI 모델. 사람이 아니다.",
        "퍼플렉시티": "AI 검색 회사. 형용사가 아니다.",
    },
    "python_code": {
        'if __name__ == "__main__":': "스크립트 진입점 관용구. == 을 is 로 바꾸면 안 된다.",
        "list comprehension": "for보다 짧지만, 같은 일이다. 가독성이 떨어지면 for로 풀어 쓴다.",
        "dataclass": "클래스 보일러플레이트를 줄이는 관용구. 직접 __init__을 쓸 수도 있다.",
        "pytest.fixture": "테스트용 설정 관용구. 함수가 아니라 픽스처다.",
    },
    "english_grammar": {
        "go went gone": "불규칙 동사. 규칙 -ed를 붙이면 안 된다. went/gone으로 외운다.",
        "their there they're": "발음이 같지만 뜻이 다르다. 규칙으로 못 구분한다. 외운다.",
        "its it's": "its = 소유, it's = it is. 아포스트로피가 뜻을 바꾼다.",
        "data is/are": "data는 복수 취급이 관용이다. 문맥에 따라 갈린다. DB에서 확인해야 한다.",
    },
    "rust_grammar": {
        "String vs &str": "String = 소유권 있음, &str = 빌림. API가 뭘 받는지 보고 정한다.",
        "Result<T, E>": "성공/실패를 값으로 다루는 관용구. 예외를 던지는 게 아니다.",
        "Option<T>": "없을 수 있는 값. None 체크를 강제한다.",
        "unwrap()": "실패하면 패닉. 운영 코드에서는 ? 로 넘겨야 한다.",
    },
}


def _korean_rules(text):
    rules = [
        ("조사_을를_주어오용", re.compile(r"(피클|클로드|AWS|BC카드)(을|를)\s+(추진한다|발표했다|밝혔다|나섰다)"), "주어 자리에 을/를을 쓰면 틀리다."),
        ("추진_받았다_구분", re.compile(r"(1000억|시리즈A).*(받았다|받았고|유치했다)"), "추진 중인데 받았다고 쓰면 틀리다."),
        ("거론_확정_구분", re.compile(r"(프리밸류|2200억).*(확정|결정됐다|확정됐다)"), "거론된다를 확정됐다로 바꾸면 틀리다."),
        ("MAU_매일_오해", re.compile(r"MAU.*(매일|매일 쓰는)"), "MAU를 매일 쓰는 사람으로 쓰면 틀리다."),
        ("순위_양_혼동", re.compile(r"(4위|1위).*(개|명|건)"), "순위를 양으로 쓰면 틀리다. 4위 != 4개."),
        ("띄어쓰기_에이전틱페이", re.compile(r"에이전틱페이"), "에이전틱페이는 틀리다. 에이전틱 페이로 띄어 쓴다."),
        ("띄어쓰기_토큰비용", re.compile(r"토큰비용"), "토큰비용은 틀리다. 토큰 비용으로 띄어 쓴다."),
        ("띄어쓰기_데이터인프라", re.compile(r"데이터인프라"), "데이터인프라는 틀리다. 데이터 인프라로 띄어 쓴다."),
    ]
    return [{"rule": n, "explanation": e, "matched": p.search(text).group(0)} for n, p, e in rules if p.search(text)]


def _python_rules(code):
    violations = []
    try:
        ast.parse(code)
    except SyntaxError as e:
        return [{"rule": "SyntaxError", "explanation": f"파싱이 안 된다. {e.msg} (line {e.lineno})", "matched": e.text.strip() if e.text else ""}]
    if re.search(r"def \w+\([^)]*=\[\]|=\{\}|=set\(\)", code):
        violations.append({"rule": "mutable_default_arg", "explanation": "가변 기본값([]/{})은 호출마다 공유된다. None으로 받고 안에서 만들어야 한다.", "matched": "def ... = []"})
    if re.search(r"==\s*(None|True|False)\b|\b(None|True|False)\s*==", code):
        violations.append({"rule": "eq_vs_is", "explanation": "None/True/False 비교는 == 가 아니라 is 다.", "matched": "== None / == True"})
    if re.search(r"except\s*:", code):
        violations.append({"rule": "bare_except", "explanation": "bare except는 모든 예외를 삼킨다. except Exception: 이라도 적어야 한다.", "matched": "except:"})
    return violations


def _english_rules(text):
    rules = [
        ("a_an", re.compile(r"\ba\s+[aeiouAEIOU]\w+"), "a 뒤에 모음으로 시작하는 단어가 오면 an이다."),
        ("its_it_is", re.compile(r"\bits\s+(is|was|a|an|the)\b"), "its 뒤에 is/a가 오면 it's일 가능성이 높다."),
        ("their_there", re.compile(r"\bthere\s+(car|book|house|company|team)\b"), "there + 명사는 장소다. 소유면 their다."),
        ("subject_verb", re.compile(r"\b(He|She|It)\s+(go|have|do|make)\b"), "He/She/It 뒤에는 3인칭 단수다."),
        ("double_negative", re.compile(r"\b(don't|doesn't|didn't|never)\b[^.]{0,40}\b(no|nothing|nobody)\b"), "이중 부정은 문법 규칙상 틀리다."),
    ]
    return [{"rule": n, "explanation": e, "matched": p.search(text).group(0)} for n, p, e in rules if p.search(text)]


def _rust_rules(code):
    rules = [
        ("let_mut", re.compile(r"let\s+\w+\s*=.*?\n.*\w+\s*=\s*[^=]"), "값을 나중에 바꾸면 let mut이어야 한다."),
        ("unwrap_in_prod", re.compile(r"\.unwrap\(\)"), "unwrap()은 실패하면 패닉이다. 운영 코드에서는 ? 로 넘겨야 한다."),
        ("clone_vs_borrow", re.compile(r"\.clone\(\)"), "clone()은 복사를 만든다. 빌림(&)으로 될 일인지 확인이 필요하다."),
        ("match_wildcard", re.compile(r"match\s+.*?\{[^}]*_\s*=>"), "match에 _ 가 있으면 빠진 경우가 있는지 확인한다."),
        ("vec_push_type", re.compile(r"let\s+mut\s+\w+\s*=\s*Vec::new\(\)"), "Vec::new()는 타입 추론이 안 되면 타입 명시가 필요할 수 있다."),
    ]
    out = []
    for n, p, e in rules:
        m = p.search(code)
        if m:
            out.append({
                "rule": n,
                "explanation": e,
                "matched": m.group(0)[:40],
                "severity": "WARN" if n in ("unwrap_in_prod", "clone_vs_borrow") else "HOLD",
            })
    return out


RULES = {
    "korean_grammar": _korean_rules,
    "python_code": _python_rules,
    "english_grammar": _english_rules,
    "rust_grammar": _rust_rules,
}


def _extract_code_blocks(text, lang):
    return re.findall(r"```" + lang + r"\s*(.*?)```", text, re.S)


def check_one(text, domain, db_lookup=None):
    """한 도메인에 대해 두 게이트를 돌린다. 반환은 PASS / PASS_WARN / SKIP / HOLD."""
    if domain in ("numbers", "terms"):
        try:
            if domain == "numbers":
                import number_interpreter as ni
                res = ni.interpret(text, domain="AUTO")
                return {
                    "domain": domain,
                    "verdict": "PASS" if res.get("gate") == "OK" else "HOLD",
                    "gate1": {"pass": res.get("gate") == "OK"},
                    "gate2": {"pass": res.get("gate") == "OK"},
                    "note": "number_interpreter 결과 그대로.",
                }
            else:
                import term_grammar as tg
                verdicts = []
                for w in EXCEPTIONS["korean_grammar"]:
                    if w in text:
                        r = tg.verify_term(w, db_lookup=db_lookup)
                        verdicts.append((w, r["verdict"]))
                bad = [v for v in verdicts if v[1].startswith("HOLD")]
                return {
                    "domain": domain,
                    "verdict": "HOLD" if bad else "PASS",
                    "gate1": {},
                    "gate2": {"terms": verdicts},
                    "note": "term_grammar 결과 그대로.",
                }
        except Exception as e:
            return {"domain": domain, "verdict": "HOLD", "gate1": {}, "gate2": {}, "note": f"검사기 오류: {e}"}

    fn = RULES[domain]
    if domain in ("python_code", "rust_grammar"):
        lang = "python" if domain == "python_code" else "rust"
        blocks = _extract_code_blocks(text, lang)
        if not blocks:
            return {
                "domain": domain,
                "verdict": "SKIP",
                "gate1": {"pass": True, "violations": []},
                "gate2": {"pass": True},
                "note": f"```{lang} 블록이 없어서 검사하지 않았다.",
            }
        target = "\n".join(blocks)
    else:
        target = text

    violations = fn(target)
    holds = [v for v in violations if v.get("severity", "HOLD") == "HOLD"]
    warns = [v for v in violations if v.get("severity") == "WARN"]
    exc_found = [{"word": w, "correct": meaning} for w, meaning in EXCEPTIONS[domain].items() if w in target]

    if holds:
        return {
            "domain": domain,
            "verdict": "HOLD",
            "gate1": {"pass": False, "violations": holds, "warnings": warns},
            "gate2": {"pass": True, "found": exc_found},
            "note": "규칙에 어긋난다. 다시 써야 한다.",
        }
    if warns:
        return {
            "domain": domain,
            "verdict": "PASS_WARN",
            "gate1": {"pass": True, "violations": [], "warnings": warns},
            "gate2": {"pass": True, "found": exc_found},
            "note": "규칙은 맞지만, 관용상 확인이 필요하다.",
        }
    return {
        "domain": domain,
        "verdict": "PASS",
        "gate1": {"pass": True, "violations": []},
        "gate2": {"pass": True, "found": exc_found},
        "note": "규칙에 맞고, 예외도 확인했다. 송고 가능.",
    }


def check_submission(text, domains=None, db_lookup=None):
    """송고 파이프라인이 부르는 진입점."""
    if domains is None:
        domains = ["korean_grammar", "python_code", "english_grammar", "rust_grammar", "numbers", "terms"]
    results = [check_one(text, d, db_lookup=db_lookup) for d in domains]
    holds = [r for r in results if r["verdict"] == "HOLD"]
    return {
        "verdict": "HOLD" if holds else "PASS",
        "results": results,
        "holds": holds,
        "note": "HOLD가 하나라도 있으면 송고하지 않는다." if holds else "모든 도메인 게이트 통과. 송고 가능.",
    }
