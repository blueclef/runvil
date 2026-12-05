"""
registry.py - 모듈 등록부. 새 모듈을 추가하려면 여기에 한 줄만 추가하면 된다.
"""
from modules import preprocess, summarizer, planner, workers, corrector, human_gate, budget, joint

try:
    import number_interpreter as _number_interpreter
except ImportError:
    _number_interpreter = None

try:
    import memory as _memory
except ImportError:
    _memory = None

try:
    import domain_checker as _domain_checker
except ImportError:
    _domain_checker = None

MODULES = {
    "preprocess": preprocess,
    "summarizer": summarizer,
    "planner": planner,
    "workers": workers,
    "corrector": corrector,
    "human_gate": human_gate,
    "budget": budget,
    "joint": joint,
    "number_interpreter": _number_interpreter,
    "memory": _memory,
    "domain_checker": _domain_checker,
}

# 검증기 프리셋: 장르/분기마다 어떤 모듈 조합으로 돌릴지. 여기에만 적는다. 모듈 내부는 건드리지 않는다.
PRESETS = {
    "FACT_REPORT": ["preprocess", "summarizer", "planner", "workers", "corrector", "human_gate"],
    "CLAIM": ["preprocess", "summarizer", "planner", "workers", "corrector", "human_gate"],
    "ARGUMENT": ["preprocess", "summarizer", "planner", "workers", "corrector", "human_gate"],
    "ESSAY": ["preprocess", "summarizer", "planner", "workers", "human_gate"],
    "MIXED": ["preprocess", "summarizer", "planner", "workers", "corrector", "human_gate"],
    "HOLD_INSUFFICIENT": ["preprocess", "planner", "workers", "human_gate"],
    "HOLD_UNDECIDED": ["preprocess", "planner", "workers", "human_gate"],
    "FAST": ["preprocess", "summarizer", "human_gate"],
    "DEEP": ["preprocess", "summarizer", "planner", "workers", "corrector", "corrector", "human_gate"],
    "JOINT": ["joint", "number_interpreter", "domain_checker", "planner", "workers", "corrector", "human_gate"],
}
