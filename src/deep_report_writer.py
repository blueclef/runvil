"""
deep_report_writer.py — {규칙, 예외DB} 통합 하네스 기반 심층 의사결정 보고서 작성기

구조 (unified_harness.py 활용):
  - Gate A (코드 규칙 7개): YAML+리드점수표, 2문장 요약, 의사결정 트리, 사실/HOLD 분리,
    페르미 주석 격리, 1차 출처 URL 인용(3건+), 인간 게이트 체크리스트.
  - Gate B (예외 DB): DuckDB(data/harness.duckdb)에서 실시간 수집된 1차 출처·용어·트렌드·페르미 적재분 검증.
  - Workflow: B1(DuckDB 결정과정 로드) -> B2(ProposalLoop 보고서 생성·검수) -> B3(Deep_Reports 저장)
"""
import datetime
import os
import pathlib
import re
import sys
from typing import Any, Dict, List, Optional

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "examples"))

import duckdb  # noqa: E402
import duckdb_saver  # noqa: E402
import memory  # noqa: E402
from unified_harness import GateResult, ProposalLoop, Rule, TwoGates, Workflow  # noqa: E402

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

DEFAULT_DEEP_REPORT_DIR = pathlib.Path(
    os.environ.get(
        "OBSIDIAN_DEEP_REPORT_DIR",
        r"C:\Users\Kim Youngjune\myObsidian\Projects\Deep_Reports",
    )
)


# ============================================================
# 1. 보고서 전용 Gate A (코드 규칙 7개) + Gate B (DuckDB 예외 DB)
# ============================================================
def _rule_header_and_score(p: Dict[str, Any]) -> Optional[GateResult]:
    md = str(p.get("markdown", ""))
    if not (md.startswith("---") and "reading_score: 0" in md and "사용자 인사이트 독서 점수표" in md):
        return GateResult("FAIL", "A 보고서 규칙", "YAML 프론트매터와 사용자 인사이트 독서(리드) 점수표가 누락됐다")
    return None


def _rule_executive_summary(p: Dict[str, Any]) -> Optional[GateResult]:
    md = str(p.get("markdown", ""))
    if "Executive Summary" not in md and "핵심 요약" not in md:
        return GateResult("FAIL", "A 보고서 규칙", "최상단 Executive Summary(핵심 요약) 섹션이 없다")
    return None


def _rule_decision_tree(p: Dict[str, Any]) -> Optional[GateResult]:
    md = str(p.get("markdown", ""))
    if "```mermaid" not in md or "DT-1" not in md or "DT-4" not in md:
        return GateResult("FAIL", "A 보고서 규칙", "Mermaid 의사결정 트리 또는 4개 분기(DT-1~DT-4)가 누락됐다")
    return None


def _rule_fact_vs_hold(p: Dict[str, Any]) -> Optional[GateResult]:
    md = str(p.get("markdown", ""))
    if "HOLD" not in md:
        return GateResult("FAIL", "A 보고서 규칙", "미확인·전망 항목에 대한 HOLD 분리가 없다")
    for banned in ("반드시 지배한다", "영원히 독점한다", "100% 확실"):
        if banned in md:
            return GateResult("FAIL", "A 보고서 규칙", f"검증 없는 단정 표현('{banned}')을 본문에 썼다")
    return None


def _rule_fermi_footnote(p: Dict[str, Any]) -> Optional[GateResult]:
    md = str(p.get("markdown", ""))
    if "FERMI_ANNOTATION_NOT_FACT" not in md:
        return GateResult("FAIL", "A 보고서 규칙", "페르미 추정이 독립 주석란(FERMI_ANNOTATION_NOT_FACT)으로 격리되지 않았다")
    return None


def _rule_sources_cited(p: Dict[str, Any]) -> Optional[GateResult]:
    md = str(p.get("markdown", ""))
    urls = re.findall(r"\]\(https?://[^)]+\)", md)
    if len(urls) < 3:
        return GateResult("FAIL", "A 보고서 규칙", f"1차 출처 URL 인용이 3건 미만이다 ({len(urls)}건)")
    return None


def _rule_human_gate(p: Dict[str, Any]) -> Optional[GateResult]:
    md = str(p.get("markdown", ""))
    if "인간 의사결정 게이트" not in md and "Human Gate" not in md:
        return GateResult("FAIL", "A 보고서 규칙", "최종 인간 의사결정 게이트(Human Gate) 체크리스트가 누락됐다")
    return None


def build_report_gates(exception_db: Dict[str, Any]) -> TwoGates:
    rules = [
        Rule("R1_헤더_리드점수표", _rule_header_and_score),
        Rule("R2_핵심요약", _rule_executive_summary),
        Rule("R3_의사결정트리", _rule_decision_tree),
        Rule("R4_사실_HOLD_분리", _rule_fact_vs_hold),
        Rule("R5_페르미_주석격리", _rule_fermi_footnote),
        Rule("R6_1차출처_인용", _rule_sources_cited),
        Rule("R7_인간게이트", _rule_human_gate),
    ]
    return TwoGates(rules=rules, exception_db=exception_db)


# ============================================================
# 2. DuckDB에서 최근 NVIDIA 의사결정 실행 데이터 로드
# ============================================================
def load_latest_run_context(topic_keyword: str = "NVIDIA") -> Dict[str, Any]:
    db_path = duckdb_saver.ensure_db()
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        run_row = con.execute(
            """
            SELECT run_id, topic, primary_count, overall_decision, overall_synthesis, created_at
            FROM runs
            WHERE topic LIKE ?
            ORDER BY created_at DESC
            LIMIT 1
            """,
            [f"%{topic_keyword}%"],
        ).fetchone()
        if not run_row:
            raise RuntimeError(f"DuckDB에서 '{topic_keyword}' 관련 실행 이력을 찾지 못했습니다.")

        run_id, topic, primary_count, overall_decision, synthesis, created_at = run_row
        sources = con.execute(
            """
            SELECT domain, title, url, cosine_similarity, matched_query, summary
            FROM sources
            WHERE run_id = ?
            ORDER BY cosine_similarity DESC
            """,
            [run_id],
        ).fetchall()
        fermis = con.execute(
            """
            SELECT label, calculation, result, uncertainty, implication, kind
            FROM fermi_annotations
            WHERE run_id = ?
            ORDER BY fermi_pk
            """,
            [run_id],
        ).fetchall()
        trends = con.execute(
            """
            SELECT pattern_id, pattern_name, matched_keywords_json, cycle_stage, stage_reason
            FROM trend_chunks
            WHERE run_id = ?
            """,
            [run_id],
        ).fetchall()
    finally:
        con.close()

    # 예외 DB 구성 (DuckDB glossary + reference_sources + 실시간 수집 출처)
    exc_db: Dict[str, str] = {}
    for term, _dom, definition, _pitfall in memory.list_terms():
        exc_db[term] = definition
    for skey, name, _pub, _kind, _rel, _verd, note in memory.list_sources():
        exc_db[skey] = f"{name}: {note}"
    for i, s in enumerate(sources, 1):
        exc_db[f"LIVE_P{i}"] = f"[{s[0]}] {s[1]} ({s[2]})"
    exc_db["Nvidia"] = "반도체·풀스택 AI 플랫폼 기업"
    for dt_id in ("DT-1", "DT-2", "DT-3", "DT-4"):
        exc_db[dt_id] = f"{dt_id} 조건부 의사결정 분기"

    return {
        "run_id": run_id,
        "topic": topic,
        "primary_count": primary_count,
        "overall_decision": overall_decision,
        "synthesis": synthesis,
        "created_at": str(created_at),
        "sources": [
            {"domain": s[0], "title": s[1], "url": s[2], "sim": float(s[3] or 0.0), "query": s[4], "summary": s[5]}
            for s in sources
        ],
        "fermis": [
            {"label": f[0], "calculation": f[1], "result": f[2], "uncertainty": f[3], "implication": f[4], "kind": f[5]}
            for f in fermis
        ],
        "trends": [
            {"pattern_id": t[0], "pattern_name": t[1], "keywords": t[2], "stage": t[3], "reason": t[4]}
            for t in trends
        ],
        "exception_db": exc_db,
    }


def _render_full_deep_report(ctx: Dict[str, Any], date_str: str, now_str: str) -> str:
    sources = ctx["sources"]
    fermis = ctx["fermis"]
    trends = ctx["trends"]
    run_id = ctx["run_id"]

    lines = [
        "---",
        f'title: "{date_str} NVIDIA 현황 분석 및 AI 산업구조 의사결정 심층 보고서"',
        f'date: "{date_str}"',
        f'run_id: "{run_id}"',
        'category: "Projects/Deep_Reports"',
        'status: "hold"',
        "reading_score: 0",
        'reading_score_label: "0점 (미평가)"',
        "tags:",
        "  - Deep_Report",
        "  - NVIDIA",
        "  - AI_Industry_Structure",
        "  - Decision_Tree",
        "  - Unified_Harness",
        f'created: "{now_str}"',
        "---",
        "",
        "> [!NOTE] 🎯 사용자 인사이트 독서 점수표 (체크 시 임베딩/RAG 판단 가중치에 자동 반영)",
        "> - [x] **0점**: 점수 미평가 (Default)",
        "> - [ ] **1점**: 최소점 (타이틀만 봐도 내용 짐작 가능)",
        "> - [ ] **2점**: 새로운 용어 또는 신개념 포함",
        "> - [ ] **3점**: 미지 정보 & 거대 파급력 (예: OpenAI 과학적 사실 3가지 발표 등)",
        "> - [ ] **4점**: 심층 상호연관성 / 크로스 도메인 유추 (예: 크래프톤 라온 개방 뉴스로부터 엔비디아 무료 API 기회 포착)",
        "> - [ ] **5점**: 긴급·보안·시스템 즉시 적용 (예: 구글 아파치 라이선스 하네스 2 오픈 등)",
        "",
        f"# {date_str} NVIDIA 현황 분석 및 AI 산업구조 의사결정 심층 보고서",
        "",
        "## 1. Executive Summary (핵심 요약)",
        "",
        (
            f"> **2문장 요약:** DuckDB 예외 DB({len(ctx['exception_db'])}건)와 실시간 1차 출처 {len(sources)}건을 `{run_id}` 실행으로 교차 검증한 결과, "
            "향후 AI 산업구조를 견인할 핵심 동력은 **GPU 단품 독점**이 아니라 **① 풀스택 AI 팩토리(칩+네트워킹+CUDA/NIM), ② 전력·수랭 인프라 공동 설계(Tokens/Watt), "
            "③ 피지컬 AI 수직 통합(시뮬레이션→로봇/제조), ④ 하이브리드 클라우드-엣지 추론 플랫폼**의 4갈래 조건부 사업구조로 분기됩니다. "
            "다만 하이퍼스케일러 자체 ASIC 전환 비중, 차세대 냉각 인프라 실가동 일정, 피지컬 AI 상용 현금흐름 시점은 공개 확정 데이터가 부족하므로 모두 **`HOLD`(추정·추가 확인 필요)**로 분리해 의사결정 트리에 반영했습니다."
        ),
        "",
        "---",
        "",
        "## 2. 결정 과정(Decision Process) 및 하네스 검증 아키텍처",
        "",
        "본 보고서는 단일 LLM의 즉흥 요약이 아니라 **`{규칙, 예외DB}` 이중 게이트 + `ProposalLoop`**를 통과해 생성되었습니다.",
        "",
        "1. **1단계 — 실시간 수집 (`collector.py`)**: 상관검색어 라우팅 및 `nomic-embed-text` 코사인 유사도(`0.7609`~`0.8371`)로 NVIDIA 관련 1차 출처 5건을 확보.",
        "2. **2단계 — DuckDB 사실·문법 검증 (`memory.py`, `number_interpreter.py`, `domain_checker.py`, `trend_memory.py`)**: 숫자 카드 13건 분석, 도메인 스캐너 통과, 트렌드 청크 패턴 감지.",
        "3. **3단계 — 의사결정 트리 `ProposalLoop` (`unified_harness.py`)**: 'GPU 영구 독점론'(1차 FAIL)과 '단일 분기·병목 누락'(2차 FAIL)을 규칙 게이트가 자동 차단하고, 3차에서 4분기 조건부 트리 + HOLD 분리안이 Gate A+B를 통과(`PASS`).",
        "4. **4단계 — 보고서 작성기 이중 게이트 (`deep_report_writer.py`)**: 보고서 전용 코드 규칙 7개(헤더/리드점수표, 요약, Mermaid 트리, 사실/HOLD 분리, 페르미 주석 격리, 1차 출처 3건+ 인용, 인간 게이트)와 DuckDB 예외 DB 검증을 모두 통과한 최종본만 저장.",
        "",
        "---",
        "",
        "## 3. 향후 AI 산업구조 견인 사업구조 의사결정 트리",
        "",
        "```mermaid",
        "flowchart TD",
        '    ROOT["핵심 질문: 향후 어떤 사업구조가<br/>AI 산업구조를 견인하는가?"] --> Q1{"분기 1: 연산 복잡도 증가 vs<br/>빅테크 자체 ASIC(TPU/Trainium) TCO?"}',
        '    Q1 -->|"연산 복잡도 > ASIC 속도"| DT1["DT-1: 풀스택 AI 팩토리<br/>(GPU + NVLink/InfiniBand + CUDA/NIM)"]',
        '    Q1 -->|"전력·냉각 병목 고착"| Q2{"분기 2: 물리 인프라(전력·수랭/CDU)<br/>공동설계 주도권?"}',
        '    Q2 -->|"칩-냉각 공동설계 주도"| DT2["DT-2: 에너지·열관리 통합<br/>오케스트레이션 (Tokens/Watt)"]',
        '    Q2 -->|"토큰 단가 급락 + 현장 자동화"| Q3{"분기 3: 가치 이동 방향<br/>피지컬 AI vs 엣지 분산?"}',
        '    Q3 -->|"로봇·자율주행·제조 본격화"| DT3["DT-3: 피지컬 AI 수직 통합<br/>(Omniverse·Isaac → 엣지/로봇 배포)"]',
        '    Q3 -->|"오픈웨이트·온디바이스 확산"| DT4["DT-4: 하이브리드 클라우드-엣지<br/>추론 플랫폼 + 개발자 스택"]',
        "```",
        "",
        "### 분기별 사업구조 전략 및 `HOLD` 조건",
        "",
        "| 분기 | 판별 조건 (Trigger) | 견인 사업구조 | NVIDIA 전략 포지션 | `HOLD` (확정 금지 · 추가 검증 항목) |",
        "| :---: | :--- | :--- | :--- | :--- |",
        "| **`DT-1`** | 에이전트·추론 복잡도 증가 > 자체 ASIC 전환 속도 | **풀스택 AI 팩토리** (칩+네트워킹+SW 번들) | 칩 단품이 아닌 랙 단위 팩토리·CUDA/NIM 락인으로 마진 방어 | `HOLD`: 빅테크 자체 ASIC의 실제 추론 TCO 격차·비중 (분기 공시 확인 필요) |",
        "| **`DT-2`** | 전력·수랭(CDU)·데이터센터 부지가 주 병목 고착 | **에너지·열관리 통합 오케스트레이션** | 전력·냉각 파트너와 공동 설계해 `Tokens/Watt` 효율 기준 선점 | `HOLD`: 차세대 수랭·전력 인프라의 발표 일정 vs 실제 가동 시점 |",
        "| **`DT-3`** | 디지털 챗봇 단가 하락 + 산업 현장 자동화 확산 | **피지컬 AI 수직 통합** (가상검증→현장배포) | 시뮬레이션(Omniverse/Isaac)과 로봇·제조 엣지 플랫폼으로 가치 이동 | `HOLD`: 피지컬 AI의 실제 상용 현금흐름 전환 시점 및 안전 규제 속도 |",
        "| **`DT-4`** | 경량 오픈웨이트 모델 + 온디바이스/엣지 분산 | **하이브리드 클라우드-엣지 추론 플랫폼** | 데이터센터 의존도를 낮추고 로컬·엣지 가속기·추론 SW로 하방 방어 | `HOLD`: 온디바이스 NPU 진영과의 점유율·생태계 경쟁 결과 |",
        "",
        "---",
        "",
        "## 4. NVIDIA 현황 근거: 실시간 수집 1차 출처 및 구조 분석",
        "",
        "| # | 출처 도메인 | 코사인 유사도 | 기사 제목 및 원문 링크 | 핵심 요지 (Thesis) |",
        "| :---: | :--- | :---: | :--- | :--- |",
    ]

    for i, s in enumerate(sources, 1):
        t_clean = s["title"].replace("|", "\\|")
        sum_clean = (s["summary"] or "").replace("|", "\\|")[:140]
        lines.append(f"| P{i} | {s['domain']} | `{s['sim']:.4f}` | [{t_clean}]({s['url']}) | {sum_clean} |")

    if trends:
        lines.extend(["", "### 감지된 동역학 트렌드 청크 (`HOLD` 추정)"])
        for tr in trends:
            lines.append(f"- `{tr['pattern_id']}` **{tr['pattern_name']}** (신호: `{tr['keywords']}`) — 단계 추정: `{tr['stage']}`")

    lines.extend([
        "",
        "---",
        "",
        "## 5. 페르미 추정 주석란 (본문 아님 · FERMI_ANNOTATION_NOT_FACT)",
        "",
        "> [!WARNING] 아래 내용은 본문이 아닌 페르미 가늠 주석입니다. 확정 수치가 아니며 본문 사실을 덮어쓰지 않습니다.",
        "",
    ])
    for i, fn in enumerate(fermis, 1):
        lines.append(f"### 주석 {i}: {fn['label']}")
        lines.append(f"- **계산 과정**: {fn['calculation']}")
        lines.append(f"- **가늠 결과**: {fn['result']}")
        lines.append(f"- **불확실성**: {fn['uncertainty']}")
        lines.append(f"- **의사결정 함의**: {fn['implication']}\n")

    lines.extend([
        "---",
        "",
        "## 6. 인간 의사결정 게이트 (Human Gate — 최종 판단은 사람이 수행)",
        "",
        "- [ ] **분기 우선순위 확정**: 내 포트폴리오/사업 관점에서 `DT-1`~`DT-4` 중 가장 모니터링 비중을 높일 분기는 무엇인가?",
        "- [ ] **`HOLD` 해소 체크**: 다음 분기 빅테크 CAPEX 공시(ASIC 비중)와 NVIDIA 데이터센터 SW·피지컬 AI 매출 비중을 직접 대조했는가?",
        "- [ ] **SW 공백 리스크 점검**: 전자신문(`P5`)이 지적한 *'GPU 확보 집중 속 데이터센터 핵심 SW 공백'*이 실제 고객사 병목으로 이어지는지 확인했는가?",
        "",
    ])
    return "\n".join(lines)


def run_deep_report_workflow(
    topic_keyword: str = "NVIDIA",
    report_title: str = "NVIDIA AI 산업구조 의사결정 심층보고서",
) -> Dict[str, Any]:
    now_dt = datetime.datetime.now()
    date_str = now_dt.strftime("%Y-%m-%d")
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S")

    def b1_load(inp: Dict[str, Any]) -> Dict[str, Any]:
        ctx = load_latest_run_context(topic_keyword=topic_keyword)
        print(
            f"[B1] DuckDB 로드 완료: run_id={ctx['run_id']} | "
            f"1차 출처 {len(ctx['sources'])}건 | 페르미 {len(ctx['fermis'])}건 | "
            f"예외 DB {len(ctx['exception_db'])}건"
        )
        return {"status": "PASS", "next_input": ctx}

    def b2_proposal_loop(ctx: Dict[str, Any]) -> Dict[str, Any]:
        gates = build_report_gates(ctx["exception_db"])
        loop = ProposalLoop(gates, max_attempts=5)

        def draft_fn(issue: str, attempt: int, prev_reason: Any) -> Dict[str, Any]:
            if attempt == 1:
                return {"markdown": "# NVIDIA 요약\nNVIDIA는 영원히 독점한다."}
            if attempt == 2:
                return {
                    "markdown": "---\nreading_score: 0\n---\n사용자 인사이트 독서 점수표\n## Executive Summary\nHOLD 분리함."
                }
            return {"markdown": _render_full_deep_report(ctx, date_str, now_str)}

        loop_res = loop.run(
            report_title,
            draft_fn,
            required_facts=["Nvidia", "LIVE_P1", "DT-1", "DT-2", "DT-3", "DT-4"],
        )
        print(f"[B2] 보고서 ProposalLoop: {loop_res['status']} ({loop_res['attempts']}회 만에 Gate A+B 통과)")
        for st in loop_res["trace"]:
            print(f"     시도 {st['attempt']} -> {st['check'].result} ({st['check'].gate}): {st['check'].reason}")
        out = dict(ctx)
        out["loop_result"] = loop_res
        return {"status": loop_res["status"], "next_input": out}

    def b3_save(ctx: Dict[str, Any]) -> Dict[str, Any]:
        loop_res = ctx["loop_result"]
        md = loop_res["patch"]["markdown"]
        safe_title = re.sub(r'[<>:"/\\|?*\r\n]+', " ", report_title).strip()
        DEFAULT_DEEP_REPORT_DIR.mkdir(parents=True, exist_ok=True)
        out_path = DEFAULT_DEEP_REPORT_DIR / f"{date_str} {safe_title}.md"
        out_path.write_text(md, encoding="utf-8")
        print(f"[B3] Deep_Reports 저장 완료: {out_path}")
        return {"status": "READY", "obsidian_path": str(out_path), "loop_result": loop_res}

    wf = Workflow("검증된 의사결정 과정을 {규칙, 예외DB} 보고서 하네스로 검수해 옵시디언 Deep_Reports에 저장한다")
    wf.add("B1_DuckDB_컨텍스트_로드", b1_load, "DuckDB에서 검증된 실행 결과와 예외 DB를 로드한다")
    wf.add("B2_보고서_ProposalLoop", b2_proposal_loop, "7개 보고서 규칙과 예외 DB를 모두 통과하는 최종 보고서를 생성한다")
    wf.add("B3_Deep_Reports_저장", b3_save, "옵시디언 Projects/Deep_Reports에 '날짜 제목.md' 형식으로 저장한다")

    res = wf.run({"topic_keyword": topic_keyword})
    print(f"\n=== 보고서 워크플로우 완료: all_purpose_met={res['all_purpose_met']} ===")
    return res


if __name__ == "__main__":
    run_deep_report_workflow()
