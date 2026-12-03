"""
obsidian_saver.py - News Harness 파이프라인 결과물을 로컬 옵시디언(Projects/뉴스 하네스)에 저장한다.
형식: 날짜_제목.md + 옵시디언 YAML 프론트매터 + 사용자 인사이트 독서(리드) 점수표 + 결과물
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
    primary = pipeline_out.get("primary_article") or {}
    primary_articles: List[Dict[str, Any]] = pipeline_out.get("primary_articles") or []
    routed_queries: List[Dict[str, Any]] = pipeline_out.get("routed_queries") or []
    overall_synthesis = str(pipeline_out.get("overall_synthesis") or "").strip()
    top_3_claims: List[Dict[str, Any]] = pipeline_out.get("top_3_claims") or []
    title = topic if len(primary_articles) > 1 else str(primary.get("title") or topic).strip()
    primary_url = str(primary.get("url") or "")
    primary_domain = str(primary.get("domain") or "")
    term_refs: List[Dict[str, Any]] = pipeline_out.get("term_references") or []
    ledger = pipeline_out.get("ledger") or {}
    overall_decision = str(ledger.get("overall_decision") or "HUMAN_REVIEW_REQUIRED")
    summary = ledger.get("summary") or {}
    claims = ledger.get("claims") or []
    evidences = ledger.get("evidences") or []

    lines = [
        "---",
        f"title: {_yaml_escape(f'{date_str} {title}')}",
        f"date: {_yaml_escape(date_str)}",
        f"topic: {_yaml_escape(topic)}",
        f"run_id: {_yaml_escape(run_id)}",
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
        f"- **주제어**: {topic}",
        f"- **수집된 1차 출처**: {len(primary_articles) or 1}건 (대표: [{primary_domain or primary_url}]({primary_url}))" if primary_url else f"- **수집된 1차 출처**: {len(primary_articles) or 1}건",
        f"- **최종 판정**: `{overall_decision}` (Run ID: `{run_id}`)",
        "",
        "---",
        "",
        "## 1. 상관검색어 라우팅 및 코사인 유사도 1차 출처 요약",
        "",
    ]

    if routed_queries:
        lines.extend([
            "### 검색어 라우팅 전략",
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
            f"### 코사인 유사도 기반 1차 문건 ({len(primary_articles)}건) 개별 요약",
            "| # | 출처 | 제목 | 유사도 | 매칭 검색어 | 개별 요약 |",
            "| :---: | :--- | :--- | :---: | :--- | :--- |",
        ])
        for idx, pa in enumerate(primary_articles, 1):
            pa_title = _md_cell(pa.get("title"))
            pa_url = pa.get("url") or ""
            title_link = f"[{pa_title}]({pa_url})" if pa_url else pa_title
            sim = float(pa.get("cosine_similarity") or 0.0)
            lines.append(
                f"| P{idx} | {_md_cell(pa.get('domain'))} | {title_link} | {sim:.4f} "
                f"| {_md_cell(pa.get('matched_query'))} | {_md_cell(pa.get('summary'))} |"
            )
        lines.append("")

    lines.extend([
        "---",
        "",
        "## 2. 선별된 핵심 주장 3가지 요약",
        "",
    ])
    if overall_synthesis:
        lines.append(f"> **종합 요약:** {overall_synthesis}\n")
    if top_3_claims:
        for idx, item in enumerate(top_3_claims, 1):
            domains = ", ".join(item.get("source_domains") or []) or "-"
            lines.append(f"### 핵심 주장 {idx}: {item.get('claim')}")
            if item.get("summary"):
                lines.append(f"- **요약**: {item.get('summary')}")
            lines.append(f"- **관련 1차 출처**: {domains}\n")
    else:
        lines.append("- 선별된 핵심 주장 없음\n")

    lines.extend([
        "---",
        "",
        "## 3. 결정론적 검증 원장 (Verification Ledger)",
        "",
        (
            f"- **Supported**: {summary.get('Supported', 0)} | "
            f"**Partially Supported**: {summary.get('Partially Supported', 0)} | "
            f"**Conflicting Evidence**: {summary.get('Conflicting Evidence', 0)} | "
            f"**Unverifiable**: {summary.get('Unverifiable', 0)}"
        ),
        "",
        "| ID | 주장 (Claim) | 판정 (Verdict) | 신뢰도 | 교차 출처 | 사유 | 사람 검토 |",
        "| :--- | :--- | :--- | :---: | :--- | :--- | :--- |",
    ])

    for row in claims:
        domains = ", ".join(row.get("matched_domains") or []) or "없음"
        conf = row.get("confidence", 0.0)
        lines.append(
            f"| {_md_cell(row.get('claim_id'))} "
            f"| {_md_cell(row.get('claim'))} "
            f"| {_md_cell(row.get('verdict'))} "
            f"| {conf:.2f} "
            f"| {_md_cell(domains)} "
            f"| {_md_cell(row.get('reason'))} "
            f"| {_md_cell(row.get('human_decision'))} |"
        )

    lines.extend([
        "",
        "---",
        "",
        "## 4. 숫자·날짜 정규식 원문 대조표",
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
        "## 5. 용어 백과사전 참조",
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
        "## 6. 2차 독립 외부 증거 목록 (1차 출처·백과사전 제외)",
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
