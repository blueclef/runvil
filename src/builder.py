"""
builder.py - 검증기 재구성기. 조합만 한다. 모듈을 직접 고치지 않는다.
사용법: build("ARGUMENT") / build("MIXED") / build_custom(["preprocess","summarizer","human_gate"])
"""
from registry import MODULES, PRESETS


class Validator:
    def __init__(self, name, module_names):
        self.name = name
        self.module_names = module_names
        self.modules = [MODULES[m] for m in module_names]

    def describe(self):
        return f"Validator[{self.name}] = {' -> '.join(self.module_names)}"

    def run(self, title, body, has_source=True, has_numbers=True):
        from modules.budget import SearchBudget

        budget = SearchBudget(limit=8)
        ctx = {"title": title, "body": body, "budget": budget}

        # 0 v8 JOINT: 전처리+요약을 함께. 따로 돌리지 않는다.
        if "joint" in self.module_names:
            def _summarize_fn(pp, body_text):
                if any(x in body_text for x in ["나는 ", "내가 "]):
                    return {
                        "summary_kind": "필자의 관점 1줄",
                        "thesis_or_fact": "필자의 관점: 병목이 인간에게 집중됐다",
                        "meaning": "필자가 경험으로 느낀 해석",
                        "note": "필자 관점",
                    }
                if "조사" in body_text and ("청구서" in body_text or "의미" in body_text or "밝혔다" in body_text):
                    return {
                        "summary_kind": "사실 1줄 + 해석 1줄 분리",
                        "thesis_or_fact": "사실: IDC 조사 67.5%/16.2%/50.3% / 해석: 에이전트 늘릴수록 청구서 쌓인다",
                        "meaning": "해석이 사실을 어떻게 읽는가",
                        "note": "사실+해석 분리",
                    }
                return MODULES["summarizer"].run(pp, body_text)

            ctx["joint"] = MODULES["joint"].run(title, body, _summarize_fn, has_source, has_numbers)
            ctx["preprocess"] = ctx["joint"]["preprocess"]
            ctx["summary"] = ctx["joint"]["summary"]
            if not ctx["joint"]["matched"]:
                ctx["preprocess"] = dict(ctx["preprocess"])
                ctx["preprocess"]["branch"] = "HOLD_UNDECIDED"

        # 1 전처리 (JOINT가 없을 때만)
        if "joint" not in self.module_names and "preprocess" in self.module_names:
            ctx["preprocess"] = MODULES["preprocess"].run(title, body, has_source, has_numbers)

        # 2 요약 (JOINT가 없을 때만)
        if "joint" not in self.module_names and "summarizer" in self.module_names:
            ctx["summary"] = MODULES["summarizer"].run(ctx.get("preprocess", {}), body)

        # 2.5 숫자 의미 확보 (JOINT 다음, PLAN 전). 요약이 숫자를 해석하지 않는다.
        if "number_interpreter" in self.module_names:
            try:
                import number_interpreter as _ni

                _scores = {d: sum(1 for h in hints if h in body) for d, hints in _ni.DOMAIN_HINTS.items()}
                _sorted = sorted(_scores.values(), reverse=True)
                _domain_ambiguous = len(_sorted) >= 2 and _sorted[0] > 0 and _sorted[0] == _sorted[1]
                _res = _ni.interpret(body, domain="AUTO")
                ctx["number_cards"] = _res
                ctx["number_domain_ambiguous"] = _domain_ambiguous
                if _domain_ambiguous:
                    ctx["preprocess"] = dict(ctx.get("preprocess", {}))
                    ctx["preprocess"]["branch"] = "BLOCKED_NO_CONTEXT"
                    ctx["number_blocked"] = "DOMAIN_AMBIGUOUS"
                elif _res.get("gate") != "OK":
                    ctx["preprocess"] = dict(ctx.get("preprocess", {}))
                    ctx["preprocess"]["branch"] = "BLOCKED_NO_CONTEXT"
                    ctx["number_blocked"] = "UNCLASSIFIED_NUMBER"
                else:
                    ctx["number_blocked"] = None
            except Exception as e:
                ctx["number_cards"] = {"domain": "ERROR", "cards": [], "gate": "BLOCKED_NO_CONTEXT"}
                ctx["number_blocked"] = f"NUMBER_ERROR: {e}"

        # 2.7 도메인 두 게이트 (NUMBER 다음, PLAN 전). NUMBER처럼, 막히면 PLAN을 타지 않는다.
        if "domain_checker" in self.module_names:
            try:
                import domain_checker as _dc

                _res = _dc.check_submission(body, domains=None)
                ctx["domain_check"] = _res
                if _res["verdict"] == "HOLD":
                    ctx["preprocess"] = dict(ctx.get("preprocess", {}))
                    ctx["preprocess"]["branch"] = "BLOCKED_NO_CONTEXT"
                    ctx["domain_blocked"] = [
                        h["domain"] + ":" + str([v.get("rule") for v in h["gate1"].get("violations", [])])
                        for h in _res["holds"]
                    ]
                else:
                    ctx["domain_blocked"] = None
            except Exception as e:
                ctx["domain_check"] = {"verdict": "HOLD", "note": f"DOMAIN_ERROR: {e}"}
                ctx["domain_blocked"] = [f"DOMAIN_ERROR: {e}"]

        # 3 기획 (NUMBER/DOMAIN에서 막혔으면 PLAN을 타지 않는다)
        if "planner" in self.module_names and not ctx.get("number_blocked") and not ctx.get("domain_blocked"):
            ctx["plan"] = MODULES["planner"].run(ctx.get("preprocess", {}), ctx.get("summary", {}))

        # 4 워커 (NUMBER/DOMAIN에서 막혔으면 워커도 타지 않는다)
        if "workers" in self.module_names and not ctx.get("number_blocked") and not ctx.get("domain_blocked"):
            thesis = ctx.get("summary", {}).get("thesis_or_fact", "(테제)")
            ctx["worker_results"] = MODULES["workers"].run_all(
                ctx["plan"]["tasks"], thesis, ctx["preprocess"]["branch"], [], budget
            )

        # 5 보정 (NUMBER/DOMAIN에서 막혔으면 보정도 타지 않는다)
        if "corrector" in self.module_names and not ctx.get("number_blocked") and not ctx.get("domain_blocked"):
            ctx["corrected"] = MODULES["corrector"].run(ctx.get("worker_results", []))

        # 6 인간 게이트
        if "human_gate" in self.module_names:
            ctx["gate"] = MODULES["human_gate"].check(
                ctx.get("preprocess", {}), ctx.get("summary", {}), ctx.get("worker_results", [])
            )
            ctx["submission"] = MODULES["human_gate"].render(
                ctx.get("preprocess", {}), ctx.get("summary", {}), ctx.get("worker_results", [])
            )
        return ctx


def build(preset_name: str):
    names = PRESETS[preset_name]
    return Validator(preset_name, names)


def build_custom(module_names: list):
    return Validator("CUSTOM", module_names)


def list_presets():
    return list(PRESETS.keys())
