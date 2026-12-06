"""
Abstract Verification Harness v2 - Fine-tuned from 4 revisions
==============================================================
What 4 revisions taught us (common patterns):

  P1. Whack-a-mole: fixing one gate breaks another.
      e.g. S2 numbers fixed -> C5 broken. C4 fixed -> C5 dropped.
  P2. Claim identity drift: C1..C5 IDs stay same, content changes.
      Gate history then lies - "C4 was N/A" refers to old C4.
  P3. Cross-table mismatch: S2 counts != Table 4 counts,
      S6 PASS vs S4 "single source", S8 True vs S4 HOLD.
  P4. Verifier literalism: "10건 중 3건" != "30%" -> false CONFLICT.
  P5. Source churn: 5 URLs change every revision, hash changes,
      but no diff - reader cannot tell what changed.
  P6. Copy-paste contamination: C5 becomes 4 claims mashed.
      S4 generic copy-paste.
  P7. Whole-doc rewrite in one pass exceeds small context window.

Estimated cause:
  The loop rewrote the WHOLE document in ONE pass.
  Small context window -> the model forgets Table 4 while writing S2,
  forgets C4 while writing C5, forgets S4 while writing S8.
  No per-claim freeze -> passed claims get re-edited and break.

Fix (v2):
  1. Per-claim split: verify ONE claim at a time.
  2. Freeze passed claims: if claim text hash unchanged + gate PASS/WARN,
     COPY-PASTE verbatim is ALLOWED and REQUIRED. Do not rephrase.
  3. Split unverified claims finely: one claim = one statement,
     one denominator, one S4, one S8. Mashed claims -> HOLD.
  4. Cross-table consistency checker: S2 == Table 4, S6 vs S4, S8 vs S4.
  5. Diff report: what changed vs previous revision.
  6. Self-improvement loop: log failure pattern -> add rule -> re-verify.
  7. Gemma 4:8k hard-limit profile: 1 claim/turn, <=300 chars/claim,
     <=2 evidence sources/turn, <=2000 input chars, <=1500 output chars.
"""

import datetime
import hashlib
import json
import pathlib
import re
import sys
from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Tuple

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_FREEZE_STATE_PATH = ROOT / "data" / "claim_freeze_state.json"


class Verdict(Enum):
    PASS = "PASS"
    WARN = "WARN"
    HOLD = "HOLD"
    NA = "N/A"


def h(text: str) -> str:
    return hashlib.sha256((text or "").strip().encode("utf-8")).hexdigest()[:12]


def normalize_number(text: str) -> List[float]:
    """'10건 중 3건' -> 30.0, '87%' -> 87.0, '7건 중 1건' -> 14.3, '3 in 10' -> 30.0"""
    out: List[float] = []
    s = text or ""
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*(?:건|개|명|곳)\s*중\s*(\d+(?:\.\d+)?)\s*(?:건|개|명|곳)?", s):
        total, part = float(m.group(1)), float(m.group(2))
        if total:
            out.append(round(part / total * 100.0, 1))
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s+in\s+(\d+(?:\.\d+)?)", s, re.IGNORECASE):
        part, total = float(m.group(1)), float(m.group(2))
        if total:
            out.append(round(part / total * 100.0, 1))
    for m in re.finditer(r"(\d+(?:\.\d+)?)\s*%", s):
        out.append(float(m.group(1)))
    return out


# ============================================================
# GEMMA 4:8k PROFILE - 4 revisions were done by this model
# ============================================================
# Why 4 revisions failed the same way:
#   8k tokens = ~6,000 Korean chars of working memory, roughly.
#   Full NightFalcon report = ~12,000+ chars + 5 sources + tables.
#   -> Whole doc NEVER fits in one pass. Model forgets Table 4
#      while writing S2, forgets C4 while writing C5.
#   -> That is NOT stupidity. It is context overflow.
#   -> Fix is NOT "try harder". Fix is "smaller chunk".
#
# Gemma 4:8k operating rules (hard limits):
#   - 1 turn = 1 claim ONLY. Never 5 claims.
#   - 1 turn budget: claim (<=300 chars) + evidence (<=2 sources, <=800 chars)
#     + gates (<=800 chars) = <=2,000 chars total in, <=1,500 out.
#   - Frozen claims: COPY-PASTE ONLY. Do NOT re-read, re-phrase, re-verify.
#     Copy-paste does NOT count as reasoning - it is just echo.
#   - If output >1,500 chars, STOP. Split. Do not continue.
#   - If you feel "I need to see whole doc" -> you are overflowing. Split.

GEMMA_8K: Dict[str, Any] = {
    "model": "Gemma 4:8k",
    "context_tokens": 8000,
    "per_turn_claims": 1,
    "per_turn_input_chars": 2000,
    "per_turn_output_chars": 1500,
    "claim_max_chars": 300,  # C5 rev4 was 600+ chars -> overflow -> mash
    "evidence_max_sources": 2,  # 5 sources at once -> overflow
    "frozen_mode": "COPY-PASTE ONLY - do not re-verify",
}

_CONCRETE_S4_KEYWORDS = (
    "분모", "N", "기준", "라이선스", "결합", "중복", "재현",
    "도입", "HOLD", "증명", "전제", "미공개", "오탐", "FN",
)


# --- 1. Per-claim unit -------------------------------------------------
@dataclass
class Claim:
    id: str
    statement: str
    evidence_sources: List[str] = field(default_factory=list)
    denominator: Optional[str] = None
    s4_note: str = ""
    s8: Optional[bool] = None  # True=confirmed, False=refuted, None=unknown
    prev_hash: Optional[str] = None  # hash from previous revision
    prev_verdict: Optional[str] = None

    @property
    def text_hash(self) -> str:
        return h(self.statement)

    def is_frozen(self) -> bool:
        """Copy-paste allowed: text unchanged AND previously PASS/WARN."""
        return (
            self.prev_hash is not None
            and self.prev_hash == self.text_hash
            and self.prev_verdict in ("PASS", "WARN")
        )

    def mash_check(self) -> Verdict:
        """One claim = one statement. Mashed claims -> HOLD."""
        # 3+ bullet dashes + long text = mashed (C5 failure in rev 4)
        if self.statement.count("-") >= 3 and len(self.statement) > 200:
            return Verdict.HOLD
        # duplicate 87% inside one claim = double count
        if self.statement.count("87%") >= 2:
            return Verdict.HOLD
        # Gemma 4:8k hard limit: claim > 300 chars -> HOLD, split
        if len(self.statement) > GEMMA_8K["claim_max_chars"]:
            return Verdict.HOLD
        return Verdict.PASS

    def denominator_gate(self) -> Tuple[Verdict, str]:
        nums = normalize_number(self.statement)
        if not nums:
            return (Verdict.NA, "N/A - % 주장 아님 -> S6으로")
        if self.denominator:
            return (Verdict.WARN, f"{nums} (N 미공개, {self.denominator} 기준)")
        return (Verdict.HOLD, "분모 없음")

    def verify_one(self) -> Dict[str, Any]:
        """Verify ONE claim. Small-context safe: only this claim in window."""
        mash = self.mash_check()
        if mash == Verdict.HOLD:
            return {
                "id": self.id,
                "verdict": "HOLD",
                "reason": "MASHED - 1개로 쪼개. 87% 중복 / 4개 주장 뭉개짐 / 300자 초과",
                "frozen": False,
            }
        if self.is_frozen():
            # DO NOT rephrase. Copy-paste verbatim.
            return {
                "id": self.id,
                "verdict": self.prev_verdict,
                "reason": f"FROZEN - copy-paste 허용 (hash {self.text_hash} unchanged)",
                "frozen": True,
            }
        denom, _ = self.denominator_gate()
        # S4 must name a concrete risk (분모/N/기준/라이선스/결합/중복/재현 등)
        s4_ok = any(k in (self.s4_note or "") for k in _CONCRETE_S4_KEYWORDS)
        if not s4_ok:
            return {
                "id": self.id,
                "verdict": "WARN",
                "reason": "S4 generic - '확인해 봐' 말고, 구체적 위험을 적어",
                "frozen": False,
            }
        if denom == Verdict.HOLD:
            return {
                "id": self.id,
                "verdict": "HOLD",
                "reason": "분모 없음",
                "frozen": False,
            }
        # % 주장이 아닌 경우(N/A)는 분모 게이트 통과 -> PASS
        final_verdict = "PASS" if denom == Verdict.NA else denom.value
        return {
            "id": self.id,
            "verdict": final_verdict,
            "reason": f"per-claim PASS/WARN, denom={denom.value}",
            "frozen": False,
        }


# --- 2. Cross-table consistency (P3 fix) -------------------------------
def cross_table_check(
    claims: Sequence[Claim],
    s2_claims: Dict[str, int],
    s6_claim: str,
    s8_map: Dict[str, Optional[bool]],
) -> List[str]:
    errors: List[str] = []
    for c in claims:
        # S2 == Table 4
        if c.id in s2_claims and s2_claims[c.id] != len(c.evidence_sources):
            errors.append(
                f"{c.id}: S2 evidence({s2_claims[c.id]}) != Table4 ({len(c.evidence_sources)}) - 숫자 맞춰"
            )
        # S8 vs S4: S4 says HOLD (LICENSE not opened) but S8 True -> contradiction
        if "HOLD" in (c.s4_note or "") and s8_map.get(c.id) is True:
            errors.append(f"{c.id}: S4 HOLD인데 S8 True - 모순. S8을 WARN으로")
        # S6 vs evidence: single source but S6 PASS
        if len(set(c.evidence_sources)) <= 1 and "PASS" in (s6_claim or ""):
            errors.append(f"{c.id}: 단일 출처인데 S6 PASS - S6을 WARN으로")
    return errors


# --- 3. Diff report (P5 fix) -------------------------------------------
def diff_report(prev: Sequence[Claim], curr: Sequence[Claim]) -> List[str]:
    pm = {c.id: c for c in prev}
    lines: List[str] = []
    for c in curr:
        p = pm.get(c.id)
        if not p:
            lines.append(f"{c.id}: NEW - 새로 추가됨")
        elif p.text_hash != c.text_hash:
            lines.append(
                f"{c.id}: CHANGED - 내용 바뀜, 게이트 다시 봐야 함 (이전 hash {p.text_hash} -> {c.text_hash})"
            )
        else:
            lines.append(f"{c.id}: UNCHANGED - copy-paste, 재검증 불필요")
    curr_ids = {c.id for c in curr}
    for pid in pm:
        if pid not in curr_ids:
            lines.append(f"{pid}: DELETED - 왜 지웠어? 지운 이유를 적어")
    return lines


# --- 4. Self-improvement loop ------------------------------------------
# Failure pattern -> rule. This is the loop that learns from 4 revisions.
FAILURE_RULES: List[Tuple[str, str]] = [
    ("P1 whack-a-mole", "전체 문서를 한 번에 고치지 마. 1개 주장씩 고쳐."),
    ("P2 claim drift", "ID는 그대로, 내용이 바뀌면, hash가 바뀜. hash 바뀌면, 게이트 다시 봐."),
    ("P3 cross-table", "S2/S6/S8 숫자는, 표에서 세. 손으로 쓰지 마."),
    ("P4 literalism", "'10건 중 3건'은 30%야. 정규화해서 비교해."),
    ("P5 source churn", "출처가 바뀌면, diff를 적어. 왜 바꿨는지."),
    ("P6 mash", "Finding은 1개 주장. 200자 넘고 '-' 3개면 쪼개."),
    ("P7 small context", "한 번에 1개 주장만 검증해. 통과한 건, copy-paste로 얼려."),
]


def self_improvement_loop(revision_results: Sequence[Dict[str, Any]]) -> List[str]:
    """Log what failed -> add rule -> re-verify only failed claims."""
    new_rules: List[str] = []
    for r in revision_results:
        if r["verdict"] == "HOLD" and "MASHED" in r["reason"]:
            new_rules.append("RULE: mashed claim -> split before next revision")
        if r["verdict"] == "WARN" and "S4" in r["reason"]:
            new_rules.append("RULE: S4 must name concrete risk, not '확인해 봐'")
    return new_rules


# --- 5. Gemma 4:8k Chunking, Prompting & Turn Budget -------------------
def gemma_8k_chunk(claims: Sequence[Claim]) -> List[List[Claim]]:
    """Split claims into 1-claim chunks for Gemma 8k. Never batch."""
    return [[c] for c in claims]


def gemma_8k_check_turn(text_in: str, text_out: str) -> List[str]:
    errs: List[str] = []
    if len(text_in) > GEMMA_8K["per_turn_input_chars"]:
        errs.append(
            f"INPUT OVERFLOW: {len(text_in)} > {GEMMA_8K['per_turn_input_chars']} chars - split, drop sources to 2"
        )
    if len(text_out) > GEMMA_8K["per_turn_output_chars"]:
        errs.append(
            f"OUTPUT OVERFLOW: {len(text_out)} > {GEMMA_8K['per_turn_output_chars']} chars - split claim"
        )
    return errs


def gemma_8k_prompt_for_claim(claim: Claim, frozen_claims: Sequence[Claim]) -> str:
    """Prompt template for ONE Gemma 8k turn. Enforces <=2000 input chars."""
    # Frozen claims are listed concisely so input stays within 2000-char hard limit
    frozen_lines = [
        f"[FROZEN - COPY-PASTE, DO NOT EDIT] {c.id}: {c.statement[:120]}"
        for c in frozen_claims
    ]
    frozen_text = "\n".join(frozen_lines) if frozen_lines else "(없음)"
    ev_two = [str(e)[:120] for e in claim.evidence_sources[: GEMMA_8K["evidence_max_sources"]]]
    prompt = f"""너는 Gemma 4:8k야. 컨텍스트가 작아. 한 번에 1개 주장만 검증해.
[FROZEN - 건드리지 마, 그대로 복사]
{frozen_text}

[이번 턴 - 이것만 검증해]
{claim.id}: {claim.statement}
증거: {ev_two} (2개만 봐)
분모: {claim.denominator}
S4: 구체적 위험 1개만 적어. '확인해 봐' 금지.
S8: True/WARN 중 1개만.

규칙:
- FROZEN은 다시 쓰지 마. 그대로 복사해.
- 이 주장만 검증해. 다른 주장은 보지 마.
- 출력은 1500자 이내. 넘으면 쪼개.
- 주장이 300자 넘으면 HOLD, 쪼개라고 해.
"""
    return prompt


# --- 6. Freeze State Persistence (Cross-revision Copy-Paste) -----------
def load_frozen_claims(
    topic: str,
    state_path: pathlib.Path = DEFAULT_FREEZE_STATE_PATH,
) -> List[Claim]:
    """Load previous revision's claims for `topic` so unchanged PASS/WARN claims freeze."""
    if not state_path.exists():
        return []
    try:
        data = json.loads(state_path.read_text(encoding="utf-8"))
        rows = data.get(topic, {}).get("claims", [])
        out: List[Claim] = []
        for r in rows:
            out.append(
                Claim(
                    id=r["id"],
                    statement=r["statement"],
                    evidence_sources=list(r.get("evidence_sources", [])),
                    denominator=r.get("denominator"),
                    s4_note=r.get("s4_note", ""),
                    s8=r.get("s8"),
                    prev_hash=r.get("text_hash"),
                    prev_verdict=r.get("verdict"),
                )
            )
        return out
    except Exception:
        return []


def save_frozen_claims(
    topic: str,
    claims: Sequence[Claim],
    results: Sequence[Dict[str, Any]],
    state_path: pathlib.Path = DEFAULT_FREEZE_STATE_PATH,
) -> pathlib.Path:
    """Persist per-claim hashes & verdicts so the next revision freezes passed claims verbatim."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    data: Dict[str, Any] = {}
    if state_path.exists():
        try:
            data = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    verdict_by_id = {r["id"]: r["verdict"] for r in results}
    saved_rows = []
    for c in claims:
        row = asdict(c)
        row["text_hash"] = c.text_hash
        row["verdict"] = verdict_by_id.get(c.id, c.prev_verdict or "WARN")
        saved_rows.append(row)
    data[topic] = {
        "updated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "claims": saved_rows,
    }
    state_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return state_path


def apply_freeze_from_prev(claims: Sequence[Claim], prev_claims: Sequence[Claim]) -> List[Claim]:
    """
    Attach prev_hash/prev_verdict to current claims.
    Match by claim ID first, or by identical text_hash if IDs shifted (P2 drift defense).
    If frozen, copy-paste previous verbatim s4_note/denominator/s8 without rephrasing!
    """
    prev_by_id = {p.id: p for p in prev_claims}
    prev_by_hash = {p.text_hash: p for p in prev_claims}
    out: List[Claim] = []
    for c in claims:
        matched = prev_by_id.get(c.id)
        if matched is None or matched.text_hash != c.text_hash:
            matched = prev_by_hash.get(c.text_hash)
        if matched is not None and matched.text_hash == c.text_hash and matched.prev_verdict in ("PASS", "WARN"):
            out.append(
                Claim(
                    id=c.id,
                    statement=matched.statement,  # verbatim copy-paste
                    evidence_sources=list(c.evidence_sources),
                    denominator=matched.denominator,
                    s4_note=matched.s4_note,
                    s8=matched.s8,
                    prev_hash=matched.text_hash,
                    prev_verdict=matched.prev_verdict,
                )
            )
        else:
            prev_for_id = prev_by_id.get(c.id)
            out.append(
                Claim(
                    id=c.id,
                    statement=c.statement,
                    evidence_sources=list(c.evidence_sources),
                    denominator=c.denominator,
                    s4_note=c.s4_note,
                    s8=c.s8,
                    prev_hash=prev_for_id.text_hash if prev_for_id else None,
                    prev_verdict=prev_for_id.prev_verdict if prev_for_id else None,
                )
            )
    return out


# --- 7. Per-claim Gemma 4:8k Runner ------------------------------------
def run_gemma_8k_per_claim(
    claims: Sequence[Claim],
    s2: Dict[str, int],
    s6: str,
    s8: Dict[str, Optional[bool]],
    prev: Sequence[Claim] = (),
    use_llm: bool = False,
) -> Dict[str, Any]:
    """
    Run Gemma 4:8k per-claim verification:
      - Chunks claims strictly 1-by-1 via `gemma_8k_chunk`.
      - Frozen claims: COPY-PASTE verbatim, 0 LLM calls.
      - Unfrozen claims: verify 1 claim in <=2000 input / <=1500 output budget.
      - Cross-table consistency + Diff report + Self-improvement loop.
    """
    diff_lines = diff_report(prev, claims)
    chunks = gemma_8k_chunk(claims)
    frozen_so_far: List[Claim] = [c for c in claims if c.is_frozen()]
    results: List[Dict[str, Any]] = []
    turn_logs: List[Dict[str, Any]] = []

    provider = None
    if use_llm:
        try:
            import runtime
            provider = runtime.load_provider()
        except Exception:
            provider = None

    for idx, chunk in enumerate(chunks, 1):
        assert len(chunk) == GEMMA_8K["per_turn_claims"], "Gemma 4:8k hard limit: 1 claim per turn"
        c = chunk[0]
        r = c.verify_one()
        results.append(r)

        if r["frozen"]:
            turn_logs.append({
                "turn": idx,
                "claim_id": c.id,
                "mode": "FROZEN_COPY_PASTE",
                "llm_called": False,
                "input_chars": 0,
                "output_chars": len(c.statement),
                "budget_errors": [],
            })
            continue

        prompt = gemma_8k_prompt_for_claim(c, frozen_so_far)
        llm_out = ""
        llm_called = False
        if use_llm and provider is not None and r["verdict"] != "HOLD":
            try:
                import runtime
                llm_out, _ = runtime.call_gateway(provider, prompt, temperature=0.1, timeout=60)
                llm_called = True
            except Exception as e:
                llm_out = f"[LLM fallback: {e}]"
        else:
            llm_out = (
                f"{c.id} | verdict={r['verdict']} | denom={c.denominator} | "
                f"S4={c.s4_note} | S8={'True' if c.s8 is True else 'WARN'}"
            )

        budget_errs = gemma_8k_check_turn(prompt, llm_out)
        turn_logs.append({
            "turn": idx,
            "claim_id": c.id,
            "mode": "GEMMA_8K_SINGLE_TURN" if llm_called else "DETERMINISTIC_SINGLE_TURN",
            "llm_called": llm_called,
            "input_chars": len(prompt),
            "output_chars": len(llm_out),
            "budget_errors": budget_errs,
            "llm_excerpt": llm_out[:240],
        })

    cross_errs = cross_table_check(claims, s2, s6, s8)
    learned_rules = self_improvement_loop(results)
    budget_overflows = [e for t in turn_logs for e in t["budget_errors"]]
    holds = [r for r in results if r["verdict"] == "HOLD"]
    overall = "HOLD" if (holds or cross_errs or budget_overflows) else "WARN"
    return {
        "diff": diff_lines,
        "results": results,
        "turn_logs": turn_logs,
        "cross_errors": cross_errs,
        "budget_overflows": budget_overflows,
        "learned_rules": learned_rules,
        "overall": overall,
    }


# --- 8. Small-context runner (exact user spec CLI) ---------------------
def run_small_context(
    claims: List[Claim],
    s2: Dict[str, int],
    s6: str,
    s8: Dict[str, Optional[bool]],
    prev: Optional[List[Claim]] = None,
) -> Dict[str, Any]:
    prev = prev or []
    print("=" * 70)
    print("HARNESS v2 - SMALL-CONTEXT, PER-CLAIM MODE (Gemma 4:8k)")
    print("=" * 70)
    print("\n[DIFF vs prev revision]")
    for line in diff_report(prev, claims):
        print(" ", line)
    print("\n[PER-CLAIM - one at a time, frozen claims copy-pasted]")
    results = []
    for c in claims:
        r = c.verify_one()
        results.append(r)
        print(f"  {c.id} {r['verdict']:4} frozen={r['frozen']} - {r['reason']}")
        print(f"       numbers(normalized)={normalize_number(c.statement)} denom={c.denominator}")
    print("\n[CROSS-TABLE CHECK]")
    errs = cross_table_check(claims, s2, s6, s8)
    if not errs:
        print("  OK - S2/Table4, S6/S4, S8/S4 일치")
    else:
        for e in errs:
            print("  X", e)
    print("\n[SELF-IMPROVEMENT LOOP]")
    for rule in self_improvement_loop(results):
        print(" ", rule)
    for pat, rule in FAILURE_RULES:
        print(f"  {pat}: {rule}")
    holds = [r for r in results if r["verdict"] == "HOLD"]
    overall = "HOLD" if holds or errs else "WARN"
    print(f"\n[OVERALL] {overall} - failed claims only need rework, frozen claims stay copy-pasted")
    return {"results": results, "cross_errors": errs, "overall": overall}


def demo() -> None:
    # Rev 4 C5 (mash) vs Rev 5 fixed C5, plus frozen C1
    prev = [
        Claim(
            id="C1",
            statement="인튜이트와 오픈AI는 2026년 12월 3일 나이트팔콘을 공동 공개했다.",
            evidence_sources=["a", "b", "c", "d", "e"],
        )
    ]
    prev[0].prev_hash = None
    # Simulate: C1 passed last time, text unchanged -> frozen
    c1 = Claim(
        id="C1",
        statement="인튜이트와 오픈AI는 2026년 12월 3일 나이트팔콘을 공동 공개했다.",
        evidence_sources=["a", "b", "c", "d", "e"],
        s4_note="발표 vs 도입: 공개가 도입을 증명하지 않음",
        s8=True,
        prev_hash=h("인튜이트와 오픈AI는 2026년 12월 3일 나이트팔콘을 공동 공개했다."),
        prev_verdict="PASS",
    )
    c5_bad = Claim(
        id="C5",
        statement="- 발견 사항 87%가 실제 결함 - 권한 공백 30% - 보안 팀 여지 확대 인튜이트는 오픈소스로 공개해 87% 실제 취약점",
        evidence_sources=["a", "b", "c"],
        denominator="닫힌 지적",
        s4_note="분모: N 미공개",
        s8=None,
    )
    c5_good = Claim(
        id="C5",
        statement="권한 공백 약 30%, 과도한 권한 약 20%, 인증 누락 약 14%로 나타났다.",
        evidence_sources=["a", "b", "c", "d", "e"],
        denominator="닫힌 지적",
        s4_note="분모: 유형별 비율 합계와 중복 집계 여부, N 미공개",
        s8=None,
    )
    print("\n--- Demo A: Rev4 C5 (mashed) ---")
    run_small_context([c1, c5_bad], s2={"C1": 5, "C5": 3}, s6="PASS", s8={"C1": True, "C5": None}, prev=prev)
    print("\n--- Demo B: Rev5 C5 (split, C1 frozen copy-paste) ---")
    run_small_context([c1, c5_good], s2={"C1": 5, "C5": 5}, s6="PASS", s8={"C1": True, "C5": None}, prev=prev)


if __name__ == "__main__":
    demo()
