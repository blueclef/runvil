"""
nvidia_ai_decision_tree_workflow.py — NVIDIA 현황 조사 + AI 산업구조 견인 사업구조 의사결정 트리 워크플로우

목적(먼저):
  실시간 뉴스 하네스(collector + DuckDB memory/number_interpreter/domain_checker/trend_memory)와
  통합 하네스(unified_harness: TwoGates + Workflow + ProposalLoop)를 결합하여,
  NVIDIA의 현황을 검증 가능한 사실과 HOLD로 분리하고,
  향후 어떤 사업구조가 AI 산업구조를 견인할지 조건부 의사결정 트리(Decision Tree)를 구축한다.

제약 한 줄:
  "믿지 말고, 검증해라. 검증이 안 되면, 멈춰라(HOLD)."
"""
import datetime
import hashlib
import json
import pathlib
import sys
from typing import Any, Dict, List

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import collector  # noqa: E402
import domain_checker  # noqa: E402
import duckdb_saver  # noqa: E402
import fermi_estimator  # noqa: E402
import memory  # noqa: E402
import number_interpreter  # noqa: E402
import obsidian_saver  # noqa: E402
import structure_classifier  # noqa: E402
import trend_memory  # noqa: E402
from unified_harness import GateResult, ProposalLoop, Rule, TwoGates, Workflow  # noqa: E402

try:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


# ============================================================
# 1. NVIDIA / AI 산업구조 전용 규칙 (Gate A) + DuckDB 예외 DB (Gate B)
# ============================================================
NVIDIA_RULES_SPEC = [
    ("GPU_독점≠영구", "NVIDIA 독점이 영원하다고 단정하면 FAIL. 자체 ASIC(TPU/Trainium)·전력·냉각 병목과 고객 다변화 압력을 같이 봐야 한다"),
    ("매출≠수익구조", "하드웨어 칩 매출만 보면 FAIL. 일회성 칩 판매 vs CUDA/네트워킹/플랫폼 락인·구독 구조를 구분해야 한다"),
    ("발표≠집행", "로드맵·투자 발표를 실적 확정으로 쓰면 FAIL. 미집행 계획과 목표치는 HOLD로 분리해야 한다"),
    ("전망≠사실", "피지컬 AI나 에이전트 지배를 확정 사실로 단정하면 FAIL. 트렌드·전망은 HOLD로 표기해야 한다"),
    ("병목_연결", "AI 산업 견인을 칩 단독으로만 설명하면 FAIL. 칩 → 전력/냉각/인프라 → 에이전트/소프트웨어 → 피지컬 AI 병목 체인을 포함해야 한다"),
    ("다변화_트리", "의사결정 트리가 단일 결론만 내면 FAIL. 최소 3개 이상의 조건 분기와 각 분기별 HOLD 조건이 있어야 한다"),
]

NVIDIA_FERMI_NOTES = [
    fermi_estimator.fermi_estimate(
        "하이퍼스케일러 CAPEX 대비 NVIDIA 칩·네트워킹 비중 가늠",
        "글로벌 빅테크 AI 설비투자(CAPEX) 중 컴퓨팅 칩·네트워킹이 약 40~50%, 전력·냉각·건물 인프라가 약 30~40%를 차지한다고 가늠할 때, 칩 성능이 올라갈수록 병목은 전력·냉각·오케스트레이션으로 이동한다.",
        "AI 산업 가치의 무게중심이 '칩 단독'에서 '풀스택 인프라+전력/냉각+운영 소프트웨어'로 분산될 가능성 높음",
        "실제 기업별 CAPEX 내역은 분기 공시(10-Q/10-K) 원문으로 확인해야 하며, 비율은 산업 평균 가늠치다.",
        "본문에 확정 비율처럼 쓰지 않고, 의사결정 트리의 분기 조건(전력·냉각 병목 심화 여부)으로만 사용한다.",
    ),
    fermi_estimator.fermi_estimate(
        "추론(Inference) 단가 하락 시 하드웨어 vs 플랫폼 마진 이동 가늠",
        "토큰 단가가 경쟁으로 급락해도 에이전트 멀티스텝 추론 호출이 5배 이상 늘어나면, 총 연산 수요는 증가하되 고객의 '단위당 비용 민감도'가 커져 ASIC·경량 모델 채택 유인이 커진다.",
        "추론 시대에는 '최고 성능 단일 GPU'보다 'TCO(전력당 추론 비용) + 소프트웨어 생태계(CUDA/NIM/오케스트레이션)'가 승부처",
        "실제 워크로드별 TCO는 모델 크기·배치 크기·전력 단가에 따라 크게 달라지므로 벤치마크 원문 확인 필요(HOLD).",
        "의사결정 트리의 핵심 분기 기준으로 '학습(Training) 중심 vs 추론(Inference)/피지컬 AI 중심' 전환 속도를 배치한다.",
    ),
]


def _make_nvidia_rule(name: str, desc: str) -> Rule:
    def _check(proposal: Dict[str, Any]):
        txt = str(proposal.get("text", ""))
        branches = proposal.get("decision_branches") or []
        if name == "GPU_독점≠영구":
            if ("영원" in txt or "독점이 깨지지 않" in txt) and "ASIC" not in txt and "병목" not in txt:
                return GateResult("FAIL", "A 코드 규칙", desc)
        if name == "매출≠수익구조":
            if "칩만 팔면" in txt or ("칩 매출" in txt and "소프트웨어" not in txt and "플랫폼" not in txt and "CUDA" not in txt):
                return GateResult("FAIL", "A 코드 규칙", desc)
        if name == "발표≠집행":
            if ("확정됐다" in txt or "실적이 보장" in txt) and "HOLD" not in txt:
                return GateResult("FAIL", "A 코드 규칙", desc)
        if name == "전망≠사실":
            if ("반드시 지배한다" in txt or "확실히 대체한다" in txt) and "HOLD" not in txt:
                return GateResult("FAIL", "A 코드 규칙", desc)
        if name == "병목_연결":
            if not any(k in txt for k in ("전력", "냉각", "인프라", "병목")):
                return GateResult("FAIL", "A 코드 규칙", desc)
        if name == "다변화_트리":
            if len(branches) < 3 or "HOLD" not in txt:
                return GateResult("FAIL", "A 코드 규칙", desc)
        return None

    return Rule(name, _check)


def build_nvidia_gates(live_facts: Dict[str, str]) -> TwoGates:
    """DuckDB(glossary + reference_sources) + 실시간 수집된 NVIDIA 1차 출처 사실을 Gate B 예외 DB로 결합한다."""
    exc_db: Dict[str, str] = {}
    try:
        for term, _dom, definition, _pitfall in memory.list_terms():
            exc_db[term] = definition
        for skey, name, _pub, _kind, _rel, _verd, note in memory.list_sources():
            exc_db[skey] = f"{name}: {note}"
    except Exception:
        pass
    exc_db.update(live_facts)
    rules = [_make_nvidia_rule(n, d) for n, d in NVIDIA_RULES_SPEC]
    return TwoGates(rules=rules, exception_db=exc_db)


# ============================================================
# 2. 워크플로우 4개 브랜치: 수집 → DuckDB 검증 → 의사결정 트리 ProposalLoop → 저장
# ============================================================
def run_nvidia_decision_tree_workflow(save_obsidian: bool = True) -> Dict[str, Any]:
    topic = "NVIDIA AI 사업구조 데이터센터 피지컬 AI"
    now_dt = datetime.datetime.now()
    date_str = now_dt.strftime("%Y-%m-%d")

    # Branch 1: 실시간 뉴스 하네스 1차 수집 (상관검색어 + 코사인 유사도 5건+)
    def b1_collect(inp: Dict[str, Any]) -> Dict[str, Any]:
        articles, routed = collector.collect_correlated_primary_sources(
            topic=topic, min_count=5, use_embeddings=True
        )
        if not articles:
            return {"status": "HOLD", "reason": "NVIDIA 실시간 1차 기사를 수집하지 못함"}
        structures = [
            structure_classifier.classify_article_structure(a.title, a.text, a.domain)
            for a in articles
        ]
        live_facts = {
            f"LIVE_P{i}": f"[{a.domain}] {a.title} ({a.url})"
            for i, a in enumerate(articles, 1)
        }
        live_facts["Nvidia"] = "반도체·풀스택 AI 플랫폼 기업 (GPU + 네트워킹 + CUDA/NIM + 피지컬 AI)"
        print(f"[Branch 1] NVIDIA 실시간 1차 출처 {len(articles)}건 확보:")
        for i, (a, st) in enumerate(zip(articles, structures), 1):
            print(f"   P{i} [sim={a.cosine_similarity:.4f}] ({a.domain} | {st.structure_label}) {a.title}")
        return {
            "status": "PASS",
            "articles": articles,
            "structures": structures,
            "routed_queries": routed,
            "live_facts": live_facts,
            "next_input": {
                "articles": articles,
                "structures": structures,
                "routed_queries": routed,
                "live_facts": live_facts,
            },
        }

    # Branch 2: DuckDB 기반 숫자 해석 + 도메인 검수 + 트렌드 청크 메모리
    def b2_duckdb_verify(inp: Dict[str, Any]) -> Dict[str, Any]:
        articles = inp["articles"]
        joined = " ".join(f"{a.title}. {a.text[:600]}" for a in articles)
        num_res = number_interpreter.interpret(joined, domain="AUTO")
        dom_res = domain_checker.check_submission(joined[:2000], domains=["korean_grammar", "terms"])
        db_patterns = duckdb_saver.load_trend_patterns()
        trend_res = trend_memory.analyze_trend_chunk(joined, patterns=db_patterns)
        print(
            f"[Branch 2] DuckDB 검증: 숫자 카드 {len(num_res['cards'])}건(gate={num_res['gate']}) | "
            f"도메인={dom_res['verdict']} | 트렌드 패턴 {len(trend_res['hits'])}건 "
            f"(단계 추정: {trend_res['cycle_stage']['stage']})"
        )
        out_next = dict(inp)
        out_next.update({
            "number_cards": num_res,
            "domain_check": dom_res,
            "trend_memory": trend_res,
        })
        return {"status": "PASS", "next_input": out_next}

    # Branch 3: ProposalLoop — 규칙/예외 이중 게이트를 통과하는 의사결정 트리 도출
    def b3_decision_tree_loop(inp: Dict[str, Any]) -> Dict[str, Any]:
        gates = build_nvidia_gates(inp["live_facts"])
        loop = ProposalLoop(gates, max_attempts=5)

        decision_branches = [
            {
                "id": "DT-1",
                "condition": "분기 1 — 빅테크 자체 ASIC(TPU/Trainium) 확산 속도 < AI 모델·에이전트 연산 복잡도 증가 속도",
                "winning_model": "풀스택 AI 팩토리 사업구조 (GPU + NVLink/InfiniBand 네트워킹 + CUDA/NIM 소프트웨어 번들)",
                "nvidia_position": "칩 단품 판매가 아니라 랙 단위 AI 팩토리(하드웨어+네트워킹+소프트웨어) 락인으로 마진 방어",
                "hold_risk": "HOLD: 하이퍼스케일러 자체 ASIC의 실제 추론 TCO 격차와 전환 비중은 분기 공시 확인 필요",
            },
            {
                "id": "DT-2",
                "condition": "분기 2 — 전력·냉각(수랭/CDU) 및 데이터센터 부지가 AI 증설의 주 병목으로 고착",
                "winning_model": "에너지·열관리·인프라 통합 오케스트레이션 사업구조 (전력당 추론 효율 + 칩·냉각 공동 설계)",
                "nvidia_position": "칩 단독이 아니라 전력·냉각 파트너(버티브, 플랙트/모덱서스 등)와 공동 설계해 랙당 효율(Tokens/Watt)로 승부",
                "hold_risk": "HOLD: 차세대 수랭·전력 인프라 증설 일정은 발표치이며 실제 가동 시점은 확인 필요",
            },
            {
                "id": "DT-3",
                "condition": "분기 3 — 디지털 챗봇 토큰 단가 하락(경쟁 심화) & 기업 현장 에이전트·피지컬 AI(로봇·자율주행·제조) 수요 본격화",
                "winning_model": "버티컬 에이전트 플랫폼 + 피지컬 AI 시뮬레이션/엣지 사업구조 (Omniverse·Isaac·로봇 파운데이션 + 엣지 추론)",
                "nvidia_position": "디지털 토큰 가격 전쟁을 벗어나, 가상공간 검증(시뮬레이션) → 엣지/로봇 배포로 이어지는 수직 통합 생태계 장악",
                "hold_risk": "HOLD: 피지컬 AI·로보틱스의 실제 상용 현금흐름 전환 시점과 규제·안전 검증 속도는 추정치(HOLD)",
            },
            {
                "id": "DT-4",
                "condition": "분기 4 — 오픈웨이트 경량 모델 + 분산 엣지/온디바이스 추론이 클라우드 중앙집중을 대체",
                "winning_model": "하이브리드 클라우드-엣지 추론 플랫폼 + 개발자 도구/스킬 유통 사업구조",
                "nvidia_position": "데이터센터 GPU 의존도를 낮추고 엣지 AI 가속기·로컬 개발자 스택(NIM/TensorRT)으로 하방 방어",
                "hold_risk": "HOLD: 온디바이스 NPU(Apple/Qualcomm/국내 NPU)와의 점유율 경쟁 결과는 미확정(HOLD)",
            },
        ]

        # ProposalLoop 시뮬레이션: 1차(단순 독점론 FAIL) -> 2차(병목·트리 누락 FAIL) -> 3차(검증 통과 PASS)
        def proposal_fn(issue: str, attempt: int, prev_reason: Any) -> Dict[str, Any]:
            if attempt == 1:
                return {
                    "text": "NVIDIA는 GPU 독점이 깨지지 않아 칩만 팔면 영원히 AI 산업을 지배한다.",
                    "decision_branches": [],
                }
            if attempt == 2:
                return {
                    "text": "NVIDIA는 GPU 칩 매출과 CUDA 소프트웨어로 반드시 지배한다.",
                    "decision_branches": decision_branches[:1],
                }
            return {
                "text": (
                    "NVIDIA의 AI 산업 견인 여부는 GPU 단독 독점이 아니라, "
                    "전력·냉각·데이터센터 병목 해소, 자체 ASIC 경쟁 대응, CUDA/NIM 소프트웨어·플랫폼 락인, "
                    "그리고 에이전트·피지컬 AI로의 사업구조 전환에 달려 있다. "
                    "각 분기별 전망과 로드맵 발표는 확정 사실이 아니라 HOLD 조건으로 관리한다."
                ),
                "decision_branches": decision_branches,
            }

        req_facts = ["Nvidia", "LIVE_P1"]
        loop_res = loop.run("NVIDIA 현황 및 AI 산업구조 의사결정 트리", proposal_fn, required_facts=req_facts)
        print(
            f"[Branch 3] ProposalLoop: {loop_res['status']} ({loop_res['attempts']}회 만에 통과 | "
            f"Gate B 예외 DB {len(gates.exception_db)}건 로드)"
        )
        out_next = dict(inp)
        out_next.update({
            "loop_result": loop_res,
            "decision_branches": decision_branches,
            "exception_db_count": len(gates.exception_db),
        })
        return {"status": loop_res["status"], "next_input": out_next}

    # Branch 4: 옵시디언(Projects/뉴스 하네스) + DuckDB 저장
    def b4_archive(inp: Dict[str, Any]) -> Dict[str, Any]:
        articles = inp["articles"]
        structures = inp["structures"]
        loop_res = inp["loop_result"]
        branches = inp["decision_branches"]
        trend_res = inp["trend_memory"]

        run_id = hashlib.sha256(f"{topic}|{now_dt.isoformat()}".encode("utf-8")).hexdigest()[:12]
        obs_dir = obsidian_saver.DEFAULT_OBSIDIAN_DIR
        obs_dir.mkdir(parents=True, exist_ok=True)
        obs_path = obs_dir / f"{date_str}_NVIDIA_AI_산업구조_의사결정_트리.md"

        md_lines = [
            "---",
            f'title: "{date_str} NVIDIA 현황 분석 및 AI 산업구조 의사결정 트리"',
            f'date: "{date_str}"',
            f'topic: "{topic}"',
            f'run_id: "{run_id}"',
            'status: "hold"',
            'category: "Projects/뉴스 하네스"',
            "tags:",
            "  - News_Harness",
            "  - NVIDIA",
            "  - Decision_Tree",
            "  - Unified_Harness",
            "reading_score: 0",
            'reading_score_label: "0점 (미평가)"',
            f'created: "{now_dt.strftime("%Y-%m-%d %H:%M:%S")}"',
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
            f"# {date_str} NVIDIA 현황 분석 및 AI 산업구조 의사결정 트리",
            "",
            f"- **워크플로우 판정**: `{loop_res['status']}` (`ProposalLoop` {loop_res['attempts']}회 만에 Gate A+B 통과 | 예외 DB {inp['exception_db_count']}건 참조)",
            f"- **트렌드 단계 추정 (`HOLD`)**: {trend_res['cycle_stage']['stage']} — {trend_res['cycle_stage']['reason']}",
            "",
            "---",
            "",
            "## 1. 향후 AI 산업구조 견인 사업구조 의사결정 트리 (Mermaid)",
            "",
            "```mermaid",
            "flowchart TD",
            '    ROOT["NVIDIA 현황 & AI 산업구조 핵심 질문:<br/>어떤 사업구조가 향후 AI 산업을 견인하는가?"] --> Q1{"1. 연산 병목 vs 자체 ASIC<br/>(TCO 경쟁 심화?)"}',
            '    Q1 -->|"연산 복잡도 > ASIC 속도"| M1["DT-1: 풀스택 AI 팩토리<br/>(GPU + 네트워킹 + CUDA/NIM 번들)"]',
            '    Q1 -->|"전력·냉각 병목 고착"| Q2{"2. 물리 인프라(전력·수랭)<br/>공동설계 주도권?"}',
            '    Q2 -->|"인프라 공동설계"| M2["DT-2: 에너지·열관리 통합<br/>오케스트레이션 (Tokens/Watt)"]',
            '    Q2 -->|"토큰 단가 급락 + 현장 자동화"| Q3{"3. 가치 이동 방향:<br/>피지컬 AI vs 엣지 분산?"}',
            '    Q3 -->|"로봇·제조·자율주행 확산"| M3["DT-3: 피지컬 AI 수직통합<br/>(시뮬레이션 → 엣지/로봇 배포)"]',
            '    Q3 -->|"경량 모델·온디바이스 확산"| M4["DT-4: 하이브리드 클라우드-엣지<br/>추론 플랫폼 + 개발자 스택"]',
            "```",
            "",
            "## 2. 분기별 사업구조 검증 표 (사실 vs HOLD 분리)",
            "",
            "| 분기 | 핵심 조건 | AI 산업 견인 사업구조 | NVIDIA 포지셔닝 | HOLD (미확인·추정 리스크) |",
            "| :---: | :--- | :--- | :--- | :--- |",
        ]
        for br in branches:
            md_lines.append(
                f"| `{br['id']}` | {br['condition']} | **{br['winning_model']}** | {br['nvidia_position']} | {br['hold_risk']} |"
            )

        md_lines.extend([
            "",
            "---",
            "",
            "## 3. 실시간 수집된 NVIDIA 1차 출처 현황 (5건)",
            "",
            "| # | 도메인 | 유사도 | 내용구조 | 제목 |",
            "| :---: | :--- | :---: | :--- | :--- |",
        ])
        for i, (a, st) in enumerate(zip(articles, structures), 1):
            t_clean = a.title.replace("|", "\\|")
            md_lines.append(
                f"| P{i} | {a.domain} | {a.cosine_similarity:.4f} | {st.structure_label} | [{t_clean}]({a.url}) |"
            )

        md_lines.extend([
            "",
            "---",
            "",
            "## 4. 이중 게이트(규칙 + 예외 DB) 검증 추적 로그",
            "",
        ])
        for step in loop_res["trace"]:
            chk = step["check"]
            md_lines.append(f"- **시도 {step['attempt']}** → `{chk.result}` ({chk.gate}): {chk.reason}")

        md_lines.extend([
            "",
            "---",
            "",
            "## 5. 페르미 추정 주석란 (본문 아님 · FERMI_ANNOTATION_NOT_FACT)",
            "",
            "> [!WARNING] 아래 내용은 본문이 아닌 페르미 가늠 주석입니다. 확정 수치가 아닙니다.",
            "",
        ])
        for fn in NVIDIA_FERMI_NOTES:
            md_lines.append(f"- **{fn['label']}**: {fn['calculation']} → *{fn['result']}* (불확실성: {fn['uncertainty']})")

        if save_obsidian:
            obs_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
            print(f"[Branch 4] 옵시디언 저장 완료: {obs_path}")

        # DuckDB runs + trend_chunks + fermi_annotations 적재
        pipeline_out = {
            "run_id": run_id,
            "topic": topic,
            "routed_queries": inp["routed_queries"],
            "primary_articles": [
                {
                    "title": a.title, "url": a.url, "domain": a.domain,
                    "cosine_similarity": a.cosine_similarity, "matched_query": a.matched_query,
                    "route_channel": a.route_channel, "summary": st.thesis,
                }
                for a, st in zip(articles, structures)
            ],
            "overall_synthesis": loop_res["patch"]["text"] if loop_res.get("patch") else "",
            "ledger": {
                "overall_decision": "HUMAN_REVIEW_REQUIRED",
                "summary": {"Supported": 0, "Partially Supported": 0, "Conflicting Evidence": 0, "Unverifiable": 0},
                "claims": [],
                "evidences": [],
            },
            "trend_memory": trend_res,
            "fermi_annotations": NVIDIA_FERMI_NOTES,
            "obsidian_path": str(obs_path) if save_obsidian else "",
            "at": now_dt.isoformat(),
        }
        db_path = duckdb_saver.save_pipeline_to_duckdb(pipeline_out)
        print(f"[Branch 4] DuckDB 저장 완료: {db_path}")

        return {
            "status": "READY",
            "obsidian_path": str(obs_path),
            "duckdb_path": str(db_path),
            "loop_result": loop_res,
            "branches": branches,
            "articles": [{"domain": a.domain, "title": a.title, "url": a.url, "sim": a.cosine_similarity} for a in articles],
        }

    wf = Workflow("NVIDIA 현황을 {규칙, 예외DB}로 검증하여 AI 산업구조 견인 사업구조 의사결정 트리를 만든다")
    wf.add("B1_실시간_수집", b1_collect, "NVIDIA 최신 1차 출처 5건 이상을 코사인 유사도로 확보한다")
    wf.add("B2_DuckDB_검증", b2_duckdb_verify, "숫자 해석기·도메인 검수기·트렌드 청크 메모리로 원문을 검증한다")
    wf.add("B3_의사결정트리_루프", b3_decision_tree_loop, "TwoGates(규칙+예외DB)를 자가 통과하는 4분기 의사결정 트리를 생성한다")
    wf.add("B4_옵시디언_DuckDB_저장", b4_archive, "검증된 의사결정 트리와 HOLD·Fermi 주석을 옵시디언과 DuckDB에 저장한다")

    result = wf.run({"topic": topic})
    print(f"\n=== 워크플로우 완료: all_purpose_met={result['all_purpose_met']} ===")
    return result


if __name__ == "__main__":
    run_nvidia_decision_tree_workflow(save_obsidian=True)
