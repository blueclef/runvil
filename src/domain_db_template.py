"""
domain_db_template.py — 도메인별 {규칙, 예외} DB를 만드는 템플릿

원리: unified_harness.py는 "어떻게 검증할지"만 합친 구조다.
      "무엇으로 검증할지"는 도메인마다 따로 구축해야 한다.
      이 파일이 그 구축 양식이다.
"""
from dataclasses import dataclass, field
import sys
from typing import Callable, Dict, Optional

from unified_harness import GateResult, Rule, TwoGates


@dataclass
class DomainDB:
    name: str
    rules: list = field(default_factory=list)
    exceptions: dict = field(default_factory=dict)
    fermi_notes: list = field(default_factory=list)

    def add_rule(self, name: str, desc: str, fn: Callable):
        self.rules.append((name, desc, fn))
        return self

    def add_exception(self, key: str, fact: str):
        self.exceptions[key] = fact
        return self

    def add_fermi(self, note: str):
        self.fermi_notes.append(note)
        return self

    def build(self) -> TwoGates:
        rs = []
        for name, desc, fn in self.rules:
            def make(fn_inner, name_inner, desc_inner):
                def _check(proposal):
                    r = fn_inner(proposal)
                    if r is True:
                        return None
                    if r is False:
                        return GateResult("FAIL", "A 코드 규칙", desc_inner)
                    return r
                return _check

            rs.append(Rule(name, make(fn, name, desc)))
        return TwoGates(rules=rs, exception_db=dict(self.exceptions))

    def show(self):
        print(f"\n=== 도메인: {self.name} ===")
        print(f"  규칙 ({len(self.rules)}개):")
        for n, d, _ in self.rules:
            print(f"    - {n}: {d}")
        print(f"  예외 DB ({len(self.exceptions)}개):")
        for k, v in self.exceptions.items():
            print(f"    - {k}: {v}")
        if self.fermi_notes:
            print("  Fermi (각주에만):")
            for n in self.fermi_notes:
                print(f"    - {n}")


def dbgos_db() -> DomainDB:
    d = DomainDB("DbgOS / 액터 OS")
    d.add_rule("블로킹 금지", "핸들러가 블로킹하면 틀렸다", lambda p: False if "블로킹" in str(p.get("code", "")) else True)
    d.add_rule("암묵적 유실 금지", "유실을 암묵적으로 버리면 틀렸다", lambda p: False if "그냥 버린다" in str(p.get("code", "")) else True)
    d.add_rule("역압은 메시지로", "역압을 블로킹으로 처리하면 원래 규칙과 충돌한다", lambda p: False if "생산자를 블로킹" in str(p.get("code", "")) else True)
    d.add_exception("Hewitt1973", "액터 모델은 1973년 Hewitt 논문에서 출발")
    d.add_exception("BEAM", "BEAM은 선점형 VM이다. DbgOS가 선점 없음을 내세우는 게 맞는지 코드로 확인해야 한다")
    d.add_exception("QNX", "QNX 비교에는 버전·하드웨어·벤치마크 조건이 필요하다. 조건 없으면 HOLD")
    d.add_exception("스레드30-70KB", "유휴 스레드 30~70KB는 저자 환경 측정값이다. 내 환경에서 다시 재야 한다")
    return d


def opensource_db() -> DomainDB:
    d = DomainDB("오픈소스")
    d.add_rule("5분 실행", "영업 담당자와 대화 없이 5분 안에 로컬에서 실행이 안 되면 틀렸다", lambda p: False if p.get("실행5분") is False else True)
    d.add_rule("세 가지 구분", "무료 체험형 / 소스 공개형 / 커뮤니티형을 구분하지 않으면 틀렸다", lambda p: False if not p.get("구분") else True)
    d.add_rule("이슈·패치 참여", "이슈 등록·패치 제출·로드맵 참여가 안 되면 커뮤니티형이 아니다", lambda p: False if p.get("참여") is False else True)
    d.add_exception("KubeCon", "Rust Gateway API 컨트롤러가 1개에서 수십 개로 늘었다. 깃허브로 확인 가능")
    d.add_exception("RedHat", "RedHat·Canonical 매출은 재무제표로 확인. '지원·SLA에 돈을 낸다'는 해석은 따로 확인")
    d.add_exception("CNCF", "Kubernetes·Gateway API는 CNCF 거버넌스 기록으로 확인")
    d.add_exception("저작권", "AI 생성 코드 저작권은 판례가 없어 불명확하다. '기업이 다 잠글 것이다'는 예측이다")
    return d


def instagram_db(user_data: Optional[Dict] = None) -> DomainDB:
    d = DomainDB("인스타 월간 맵")
    d.add_rule("훅 30개", "훅이 30개가 아니면 틀렸다", lambda p: False if p.get("hooks") is not None and len(p["hooks"]) != 30 else True)
    d.add_rule("훅 12단어", "훅이 12단어를 넘으면 틀렸다", lambda p: False if p.get("hooks") and any(len(h.split()) > 12 for h in p["hooks"]) else True)
    d.add_rule("캡션 해시태그 5개", "캡션 해시태그가 5개가 아니면 틀렸다", lambda p: False if p.get("해시태그") is not None and len(p["해시태그"]) != 5 else True)
    d.add_rule("캐러셀 10장", "캐러셀이 10장이 아니면 틀렸다", lambda p: False if p.get("장수") is not None and p["장수"] != 10 else True)
    d.add_rule("릴스 8개", "릴스 컨셉이 8개가 아니면 틀렸다", lambda p: False if p.get("컨셉수") is not None and p["컨셉수"] != 8 else True)
    ud = user_data or {}
    d.add_exception("my_niche", ud.get("niche", "(비어 있음 — 네 니치를 넣어라)"))
    d.add_exception("my_best_posts", str(ud.get("best_posts", "(비어 있음 — 네 베스트포스트를 넣어라)")))
    d.add_exception("my_comments", str(ud.get("comments", "(비어 있음 — 네 댓글을 넣어라)")))
    return d


def drawsole_db() -> DomainDB:
    d = DomainDB("DrawSolve / AI 코딩")
    d.add_rule("복잡성 더해서 고치지 마라", "버그를 고치려 복잡성을 더하면 틀렸다. 근본 원인으로 되돌려라", lambda p: False if "복잡성을 더" in str(p.get("code", "")) else True)
    d.add_rule("무인 루프 금지", "제한도 감시도 없는 루프를 두면 틀렸다. 5번 실패하면 멈춰라", lambda p: False if p.get("무인루프") is True else True)
    d.add_rule("제약을 DB에", "설계 결정·제약을 문서(DB)에 안 남기면 틀렸다", lambda p: False if p.get("제약문서") is False else True)
    d.add_exception("89->15", "89단계 파이프라인이 15단계로 재구축됐다. 5개월 작업이 2주 만에 낡았다")
    d.add_exception("Fable/Carbon", "Fable 5.2·Carbon 4가 파이프라인 구간을 하나의 에이전트 단계로 해결했다")
    d.add_exception("핵심vs우회책", "검증된 솔버·명확한 가정·실시간 상호작용은 핵심으로 남았다. 파이프라인 단계 수는 우회책이었다")
    return d


def korean_db() -> DomainDB:
    d = DomainDB("한국어 문법")
    d.add_rule("한국어 문법 규칙", "한국어 문법 규칙에 어긋나면 틀렸다", lambda p: True)
    d.add_exception("검수지", "검수지는 장소가 아니라 '검수가 맞다'는 선언형 종결. 검수 + 지")
    d.add_exception("기사", "기사(記事/技師/騎士) — 동음이의어. 문맥으로 구분")
    d.add_exception("의사", "의사(意思/醫師/議事) — 동음이의어")
    d.add_exception("수도", "수도(首都/水道/修道) — 동음이의어")
    d.add_exception("배", "배(船/梨/腹) — 동음이의어")
    return d


REGISTRY = {
    "DbgOS": dbgos_db,
    "오픈소스": opensource_db,
    "인스타": instagram_db,
    "DrawSolve": drawsole_db,
    "한국어": korean_db,
}

if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    for name, fn in REGISTRY.items():
        if name == "인스타":
            fn({"niche": "검증", "best_posts": ["두 게이트"], "comments": ["검증이 어렵다"]}).show()
        else:
            fn().show()
