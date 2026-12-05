"""
obsidian_saver.py - News Harness 파이프라인 결과물을 로컬 옵시디언(Projects/뉴스 하네스)에 저장한다.
형식: 날짜_제목.md + 옵시디언 YAML 프론트매터(event_id/status/valid_until) + 리드 점수표 + 내용구조 판정·방법론 + 검증 결과
"""
import datetime
import os
import pathlib
import re
from typing import Any, Dict, List, Optional

DEFAULT_OBSIDIAN_DIR = pathlib.Path(
    os.environ.get(
        "OBSIDIAN_NEWS_HARNESS_DIR",
        r"C:\Users\Kim Youngjune\myObsidian\Projects\뉴스 하네스",
    )
)


def _yaml_escape(value: Any) -> str:
    s = str(value or "").replace("\\", "\\\\").replace('"', '\\"').replace("\n", " ").strip()
    return f'"{s}"'


def _sanitize_filename(name: str, max_len: int = 80) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*\r\n]+', " ", (name or "").strip())
    cleaned = re.sub(r"\s+", "_", cleaned).strip("._ ")
    if not cleaned:
        cleaned = "untitled"
    return cleaned[:max_len].rstrip("._ ")


def _md_cell(value: Any) -> str:
    return str(value or "").replace("|", "\\|").replace("\r", " ").replace("\n", " ").strip()


def build_obsidian_markdown(pipeline_out: Dict[str, Any]) -> str:
    at_raw = str(pipeline_out.get("at") or datetime.datetime.now().isoformat())
    try:
        dt = datetime.datetime.fromisoformat(at_raw)
    except ValueError:
        dt = datetime.datetime.now()
    date_str = dt.strftime("%Y-%m-%d")
    created_str = dt.strftime("%Y-%m-%d %H:%M:%S")

    topic = str(pipeline_out.get("topic") or "뉴스 하네스")
    run_id = str(pipeline_out.get("run_id") or "")
    event_id = str(pipeline_out.get("event_id") or f"{dt.strftime('%Y%m%d')}-{run_id[:6]}")
    primary = pipeline_out.get("primary_article") or {}
    primary_articles: List[Dict[str, Any]] = pipeline_out.get("primary_articles") or []
    routed_queries: List[Dict[str, Any]] = pipeline_out.get("routed_queries") or []
    dominant_methodology: Dict[str, Any] = pipeline_out.get("dominant_methodology") or {}
    overall_synthesis = str(pipeline_out.get("overall_synthesis") or "").strip()
    top_3_claims: List[Dict[str, Any]] = pipeline_out.get("top_3_claims") or []
    insight = str(pipeline_out.get("insight") or "").strip()
    title = topic if len(primary_articles) > 1 else str(primary.get("title") or topic).strip()
    primary_url = str(primary.get("url") or "")
    primary_domain = str(primary.get("domain") or "")
    term_refs: List[Dict[str, Any]] = pipeline_out.get("term_references") or []
    ledger = pipeline_out.get("ledger") or {}
    overall_decision = str(ledger.get("overall_decision") or "HUMAN_REVIEW_REQUIRED")
    status_3tier = str(ledger.get("overall_status_3tier") or "hold")
    valid_until = str(ledger.get("valid_until") or "")
    summary = ledger.get("summary") or {}
    summary_3tier = ledger.get("summary_3tier") or {}
    claims = ledger.get("claims") or []
    evidences = ledger.get("evidences") or []

    lines = [
        "---",
        f"title: {_yaml_escape(f'{date_str} {title}')}",
        f"date: {_yaml_escape(date_str)}",
        f"event_id: {_yaml_escape(event_id)}",
        f"topic: {_yaml_escape(topic)}",
        f"run_id: {_yaml_escape(run_id)}",
        f"status: {_yaml_escape(status_3tier)}",
        f"methodology_id: {_yaml_escape(dominant_methodology.get('methodology_id', ''))}",
        f"methodology_name: {_yaml_escape(dominant_methodology.get('methodology_name', ''))}",
        f"verified_at: {_yaml_escape(created_str)}",
        f"valid_until: {_yaml_escape(valid_until)}",
        'category: "Projects/뉴스 하네스"',
        "tags:",
        "  - News_Harness",
        "  - MIT_Verified",
        "reading_score: 0",
        'reading_score_label: "0점 (미평가)"',
        f"primary_count: {len(primary_articles) or 1}",
        f"primary_url: {_yaml_escape(primary_url)}",
        f"primary_domain: {_yaml_escape(primary_domain)}",
        f"overall_decision: {_yaml_escape(overall_decision)}",
        f"created: {_yaml_escape(created_str)}",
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
        f"# {date_str} {title}",
        "",
        f"- **Event ID**: `{event_id}` | **Run ID**: `{run_id}`",
        f"- **주제어**: {topic} (1차 출처 {len(primary_articles) or 1}건)",
        f"- **3단계 최종 상태**: `{status_3tier.upper()}` (승인 {summary_3tier.get('approved', 0)} / 불충분 {summary_3tier.get('insufficient', 0)} / 보류 {summary_3tier.get('hold', 0)}) | **유효기간**: `{valid_until}`",
        "",
        "---",
        "",
        "## 1. 앞 전처리: 기사 내용구조 판정기 (주제 + 논거) & 방법론 라우팅",
        "",
    ]

    if dominant_methodology:
        lines.extend([
            f"- **판정된 주 구조**: **{dominant_methodology.get('structure_label', '')}** (분포: `{dominant_methodology.get('distribution', {})}`)",
            f"- **선택된 검증 방법론**: **{dominant_methodology.get('methodology_name', '')}** (`{dominant_methodology.get('methodology_id', '')}`)",
            f"- **방법론 적용 차이**: {dominant_methodology.get('methodology_focus', '')}",
            "",
            "### 검증 기획 (Planner 체크리스트)",
        ])
        for chk in dominant_methodology.get("planner_checklist") or []:
            lines.append(f"- [ ] {chk}")
        lines.append("")

    if primary_articles:
        lines.extend([
            "### 1차 출처별 내용구조 (주제 + 논거1, 논거2...) 판정표",
            "| # | 출처 | 유사도 | 내용구조 | 제목-본문 괴리 | 주제 문장 (Thesis) | 추출 논거 (논거1, 논거2...) |",
            "| :---: | :--- | :---: | :--- | :---: | :--- | :--- |",
        ])
        for idx, pa in enumerate(primary_articles, 1):
            sim = float(pa.get("cosine_similarity") or 0.0)
            args_list = pa.get("arguments") or []
            args_str = " / ".join(f"논거{j}: {a[:70]}" for j, a in enumerate(args_list[:2], 1)) or "-"
            gap_str = "주의" if pa.get("title_body_gap") else "정상"
            lines.append(
                f"| P{idx} | {_md_cell(pa.get('domain'))} | {sim:.4f} "
                f"| {_md_cell(pa.get('structure_label') or '-')} | {gap_str} "
                f"| {_md_cell((pa.get('thesis') or pa.get('title') or '')[:90])} | {_md_cell(args_str)} |"
            )
        lines.append("")

    if routed_queries:
        lines.extend([
            "### 상관검색어 라우팅 및 문건 개별 요약",
            "| 검색어 | 라우팅 채널 | 의도 |",
            "| :--- | :---: | :--- |",
        ])
        for rq in routed_queries:
            lines.append(
                f"| {_md_cell(rq.get('query'))} | `{_md_cell(rq.get('channel'))}` | {_md_cell(rq.get('rationale'))} |"
            )
        lines.append("")

    if primary_articles:
        lines.extend([
            "| # | 출처 | 제목 | 개별 요약 |",
            "| :---: | :--- | :--- | :--- |",
        ])
        for idx, pa in enumerate(primary_articles, 1):
            pa_title = _md_cell(pa.get("title"))
            pa_url = pa.get("url") or ""
            title_link = f"[{pa_title}]({pa_url})" if pa_url else pa_title
            lines.append(
                f"| P{idx} | {_md_cell(pa.get('domain'))} | {title_link} | {_md_cell(pa.get('summary'))} |"
            )
        lines.append("")

    lines.extend([
        "---",
        "",
        "## 2. 전체 요약 및 주장 분해 (핵심 주장 3가지)",
        "",
    ])
    if overall_synthesis:
        lines.append(f"> **전체 요약:** {overall_synthesis}\n")
    if top_3_claims:
        for idx, item in enumerate(top_3_claims, 1):
            domains = ", ".join(item.get("source_domains") or []) or "-"
            ctype = item.get("claim_type") or "사실"
            lines.append(f"### C{idx} [{ctype}]: {item.get('claim')}")
            if item.get("summary"):
                lines.append(f"- **요약**: {item.get('summary')}")
            if item.get("sub_check"):
                lines.append(f"- **하위 검증 질문**: {item.get('sub_check')}")
            lines.append(f"- **관련 1차 출처**: {domains}\n")
    else:
        lines.append("- 선별된 핵심 주장 없음\n")

    lines.extend([
        "---",
        "",
        "## 3. 결정론적 판정 원장 (3단계: 승인 / 불충분 / 보류)",
        "",
        (
            f"- **3단계 요약**: 승인 `{summary_3tier.get('approved', 0)}` | "
            f"불충분 `{summary_3tier.get('insufficient', 0)}` | "
            f"보류 `{summary_3tier.get('hold', 0)}` "
            f"*(세부: Supported {summary.get('Supported', 0)}, Partially {summary.get('Partially Supported', 0)}, "
            f"Conflicting {summary.get('Conflicting Evidence', 0)}, Unverifiable {summary.get('Unverifiable', 0)})*"
        ),
        "",
        "| ID | 유형 | 주장 (Claim) | 3단계 판정 | 신뢰도 | 교차 출처 | 판정 이유 및 확인 범위 |",
        "| :---: | :---: | :--- | :---: | :---: | :--- | :--- |",
    ])

    for row in claims:
        domains = ", ".join(row.get("matched_domains") or []) or "없음"
        checked = ", ".join(row.get("checked_domains") or []) or "없음"
        conf = row.get("confidence", 0.0)
        reason_full = f"{row.get('reason', '')} (탐색 도메인: {checked})"
        lines.append(
            f"| {_md_cell(row.get('claim_id'))} "
            f"| `[{_md_cell(row.get('claim_type') or '사실')}]` "
            f"| {_md_cell(row.get('claim'))} "
            f"| **{_md_cell(row.get('verdict_3tier') or row.get('verdict'))}** "
            f"| {conf:.2f} "
            f"| {_md_cell(domains)} "
            f"| {_md_cell(reason_full)} |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 4. 이중 게이트 검수 결과 (DuckDB 규칙 게이트 + 예외 게이트)",
        "",
    ])

    review_res = pipeline_out.get("review_result") or {}
    if review_res:
        rg_str = "PASS" if review_res.get("rule_gate_passed") else "HOLD"
        eg_str = "PASS" if review_res.get("exception_gate_passed") else "HOLD"
        lines.extend([
            f"- **최종 게이트 판정**: `{review_res.get('verdict', 'HOLD')}` (규칙 게이트: `{rg_str}` | 예외 게이트: `{eg_str}` | 교정 한도: `{review_res.get('correction_budget', 3)}회`)",
            f"- **인간 게이트**: {review_res.get('human_gate', '')}",
            "",
            "| 워커 (Worker) | 통과 여부 | 판정 사유 |",
            "| :--- | :---: | :--- |",
        ])
        for wname, winfo in (review_res.get("workers") or {}).items():
            w_ok = "PASS" if winfo.get("pass") else "HOLD"
            lines.append(f"| `{_md_cell(wname)}` | `{w_ok}` | {_md_cell(winfo.get('reason'))} |")
        holds = review_res.get("holds") or []
        if holds:
            lines.append("")
            lines.append("**차단 사유 (HOLDs):**")
            for h in holds:
                lines.append(f"- {h}")
        applied_ex = review_res.get("applied_exceptions") or []
        if applied_ex:
            lines.append("")
            lines.append("**적용된 예외 규칙:**")
            for ex in applied_ex:
                lines.append(f"- `{ex.get('exception_id')}` ({ex.get('override_action')}): {ex.get('reason')}")
    else:
        lines.append("- 이중 게이트 검수 정보 없음")

    lines.extend([
        "",
        "---",
        "",
        "## 5. 트렌드 청크 메모리 (동역학 패턴 추정 · HOLD)",
        "",
    ])

    trend_mem = pipeline_out.get("trend_memory") or {}
    if trend_mem:
        cs = trend_mem.get("cycle_stage") or {}
        lines.extend([
            f"- **사이클 단계 추정 (`HOLD`)**: {cs.get('stage', '불명')} — {cs.get('reason', '')}",
            f"- **확실성**: {cs.get('certainty', '추정 (사실 확정 금지)')}",
            "",
        ])
        hits = trend_mem.get("hits") or []
        if hits:
            lines.extend([
                "| 패턴 ID | 패턴명 | 감지 신호 |",
                "| :--- | :--- | :--- |",
            ])
            for h in hits:
                lines.append(
                    f"| `{_md_cell(h.get('pattern'))}` | {_md_cell(h.get('name'))} | {_md_cell(', '.join(h.get('found') or []))} |"
                )
        else:
            lines.append("- 이번 청크에서 감지된 트렌드 패턴 없음")
    else:
        lines.append("- 트렌드 메모리 분석 정보 없음")

    lines.extend([
        "",
        "---",
        "",
        "## 6. 페르미 추정 주석란 (본문 아님 · FERMI_ANNOTATION_NOT_FACT)",
        "",
    ])

    fermi_notes = pipeline_out.get("fermi_annotations") or []
    if fermi_notes:
        lines.append("> [!WARNING] 아래 내용은 본문이 아닌 페르미 가늠 주석입니다. 확정 수치가 아니며 본문 숫자를 덮어쓰지 않습니다.\n")
        for idx, fn in enumerate(fermi_notes, 1):
            lines.append(f"### 주석 {idx}: {fn.get('label')}")
            lines.append(f"- **계산 과정**: {fn.get('calculation')}")
            lines.append(f"- **가늠 결과**: {fn.get('result')}")
            lines.append(f"- **불확실성**: {fn.get('uncertainty')}")
            lines.append(f"- **해석 주의**: {fn.get('implication')}\n")
    else:
        lines.append("- 이번 실행에서 생성된 페르미 주석 없음")

    lines.extend([
        "",
        "---",
        "",
        "## 7. 인사이트 (Insight — 승인·불충분 근거 기반, 보류 제외)",
        "",
        insight or "- 인사이트 없음",
        "",
        "---",
        "",
        "## 8. 숫자·날짜 정규식 원문 대조표",
        "",
    ])

    regex_rows = []
    for row in claims:
        cid = row.get("claim_id", "")
        for rc in row.get("regex_comparisons") or []:
            ev_matches = rc.get("evidence_matches") or []
            if ev_matches:
                src_desc = "; ".join(
                    f"[{m.get('evidence_id')}]({m.get('url')}) ({m.get('domain')}): "
                    f"`{m.get('matched_token')}` — {m.get('source_snippet')}"
                    for m in ev_matches
                )
            else:
                src_desc = "2차 소스 원문에서 미발견"
            regex_rows.append((cid, rc.get("kind"), rc.get("raw_token"), rc.get("claim_context"), rc.get("status"), src_desc))

    if regex_rows:
        lines.extend([
            "| Claim | 구분 | 토큰 | 주장 원문 표현 | 대조 결과 | 2차 소스 원문 발췌 |",
            "| :---: | :---: | :--- | :--- | :---: | :--- |",
        ])
        for cid, kind, tok, ctx, status, src_desc in regex_rows:
            lines.append(
                f"| {_md_cell(cid)} | {_md_cell(kind)} | `{_md_cell(tok)}` "
                f"| {_md_cell(ctx)} | `{_md_cell(status)}` | {_md_cell(src_desc)} |"
            )
    else:
        lines.append("- 추출된 주장 내 날짜·숫자 정규식 대상 없음")

    lines.extend([
        "",
        "---",
        "",
        "## 9. 용어 백과사전 참조",
        "",
    ])

    if term_refs:
        for tr in term_refs:
            t_name = tr.get("term") or ""
            t_src = tr.get("source") or ""
            t_url = tr.get("url") or ""
            t_sum = tr.get("summary") or ""
            link = f"[{t_src}]({t_url})" if t_url else t_src
            lines.append(f"- **{t_name}** ({link}): {t_sum}")
    else:
        lines.append("- 참조된 백과사전 용어 없음")

    lines.extend([
        "",
        "---",
        "",
        "## 10. 2차 독립 외부 증거 목록 (1차 출처·백과사전 제외)",
        "",
    ])

    if evidences:
        for ev in evidences:
            ev_id = ev.get("id") or "EV"
            ev_dom = ev.get("domain") or ""
            ev_title = ev.get("title") or ev.get("url") or "제목 없음"
            ev_url = ev.get("url") or ""
            if ev_url:
                lines.append(f"- `{ev_id}` ({ev_dom}) [{ev_title}]({ev_url})")
            else:
                lines.append(f"- `{ev_id}` ({ev_dom}) {ev_title}")
    else:
        lines.append("- 수집된 외부 독립 증거 없음")

    lines.append("")
    return "\n".join(lines)


def save_pipeline_to_obsidian(
    pipeline_out: Dict[str, Any],
    obsidian_dir: Optional[pathlib.Path] = None,
) -> pathlib.Path:
    target_dir = pathlib.Path(obsidian_dir) if obsidian_dir else DEFAULT_OBSIDIAN_DIR
    target_dir.mkdir(parents=True, exist_ok=True)

    at_raw = str(pipeline_out.get("at") or datetime.datetime.now().isoformat())
    try:
        date_str = datetime.datetime.fromisoformat(at_raw).strftime("%Y-%m-%d")
    except ValueError:
        date_str = datetime.datetime.now().strftime("%Y-%m-%d")

    primary = pipeline_out.get("primary_article") or {}
    primary_articles = pipeline_out.get("primary_articles") or []
    title = str(pipeline_out.get("topic") or "뉴스_하네스") if len(primary_articles) > 1 else str(primary.get("title") or pipeline_out.get("topic") or "뉴스_하네스")
    run_id = str(pipeline_out.get("run_id") or "")
    safe_title = _sanitize_filename(title)
    out_path = target_dir / f"{date_str}_{safe_title}.md"

    if out_path.exists() and run_id:
        existing = out_path.read_text(encoding="utf-8", errors="ignore")
        if f'run_id: "{run_id}"' not in existing:
            out_path = target_dir / f"{date_str}_{safe_title}_{run_id[:6]}.md"

    content = build_obsidian_markdown(pipeline_out)
    out_path.write_text(content, encoding="utf-8")
    return out_path
