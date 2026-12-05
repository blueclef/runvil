"""
duckdb_saver.py - News Harness 파이프라인 결과 및 이중 게이트(규칙/예외)·브랜치 DB를 DuckDB(data/harness.duckdb)에 저장·조회한다.
테이블: runs, sources, claims, evidence, review_rules, review_exceptions, workflow_branches, review_results
"""
import datetime
import json
import os
import pathlib
import sqlite3
from typing import Any, Dict, List, Optional

import duckdb

import fermi_estimator
import gate_handler
import review_gate
import trend_memory

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = pathlib.Path(
    os.environ.get("HARNESS_DUCKDB_PATH", str(ROOT / "data" / "harness.duckdb"))
)


def _init_schema(con: duckdb.DuckDBPyConnection) -> None:
    con.execute("""
        CREATE TABLE IF NOT EXISTS runs (
            run_id VARCHAR PRIMARY KEY,
            topic VARCHAR,
            primary_count INTEGER,
            overall_decision VARCHAR,
            overall_synthesis VARCHAR,
            supported_count INTEGER,
            partially_supported_count INTEGER,
            conflicting_count INTEGER,
            unverifiable_count INTEGER,
            routed_queries_json VARCHAR,
            term_references_json VARCHAR,
            obsidian_path VARCHAR,
            created_at TIMESTAMP
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS sources (
            source_key VARCHAR PRIMARY KEY,
            run_id VARCHAR,
            source_role VARCHAR,
            domain VARCHAR,
            title VARCHAR,
            url VARCHAR,
            cosine_similarity DOUBLE,
            matched_query VARCHAR,
            route_channel VARCHAR,
            summary VARCHAR
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS claims (
            claim_pk VARCHAR PRIMARY KEY,
            run_id VARCHAR,
            claim_id VARCHAR,
            claim VARCHAR,
            claim_summary VARCHAR,
            verdict VARCHAR,
            confidence DOUBLE,
            reason VARCHAR,
            human_decision VARCHAR,
            matched_domains_json VARCHAR,
            evidence_ids_json VARCHAR,
            regex_comparisons_json VARCHAR,
            adversarial_flags_json VARCHAR,
            claim_hash VARCHAR
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS evidence (
            evidence_pk VARCHAR PRIMARY KEY,
            run_id VARCHAR,
            evidence_id VARCHAR,
            domain VARCHAR,
            title VARCHAR,
            url VARCHAR
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS review_rules (
            rule_id VARCHAR PRIMARY KEY,
            domain VARCHAR,
            worker_name VARCHAR,
            rule_name VARCHAR,
            condition_type VARCHAR,
            pattern VARCHAR,
            action VARCHAR,
            description VARCHAR,
            enabled BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMP
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS review_exceptions (
            exception_id VARCHAR PRIMARY KEY,
            rule_id VARCHAR,
            domain VARCHAR,
            exception_name VARCHAR,
            condition_type VARCHAR,
            pattern VARCHAR,
            override_action VARCHAR,
            reason VARCHAR,
            enabled BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMP
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS workflow_branches (
            branch_id VARCHAR PRIMARY KEY,
            workflow_name VARCHAR,
            seq INTEGER,
            name VARCHAR,
            purpose VARCHAR,
            input_desc VARCHAR,
            output_desc VARCHAR,
            model_type VARCHAR,
            domain VARCHAR,
            enabled BOOLEAN DEFAULT TRUE
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS review_results (
            review_pk VARCHAR PRIMARY KEY,
            run_id VARCHAR,
            domain VARCHAR,
            thesis VARCHAR,
            workers_json VARCHAR,
            rule_gate_passed BOOLEAN,
            exception_gate_passed BOOLEAN,
            triggered_rules_json VARCHAR,
            applied_exceptions_json VARCHAR,
            holds_json VARCHAR,
            verdict VARCHAR,
            correction_budget INTEGER,
            human_gate_note VARCHAR,
            created_at TIMESTAMP
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS trend_patterns (
            pattern_id VARCHAR PRIMARY KEY,
            name VARCHAR,
            stages_json VARCHAR,
            note VARCHAR,
            keywords_json VARCHAR,
            enabled BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMP
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS trend_chunks (
            chunk_pk VARCHAR PRIMARY KEY,
            run_id VARCHAR,
            topic VARCHAR,
            pattern_id VARCHAR,
            pattern_name VARCHAR,
            matched_keywords_json VARCHAR,
            cycle_stage VARCHAR,
            stage_reason VARCHAR,
            certainty_status VARCHAR,
            chunk_preview VARCHAR,
            created_at TIMESTAMP
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS fermi_annotations (
            fermi_pk VARCHAR PRIMARY KEY,
            run_id VARCHAR,
            label VARCHAR,
            calculation VARCHAR,
            result VARCHAR,
            uncertainty VARCHAR,
            implication VARCHAR,
            kind VARCHAR,
            is_seed BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS term_aliases (
            alias VARCHAR PRIMARY KEY,
            canonical VARCHAR,
            domain VARCHAR DEFAULT 'article',
            enabled BOOLEAN DEFAULT TRUE
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS number_defs (
            def_key VARCHAR PRIMARY KEY,
            domain VARCHAR,
            pattern VARCHAR,
            definition VARCHAR,
            unit VARCHAR,
            denominator VARCHAR,
            timebase VARCHAR,
            pitfall VARCHAR,
            source_key VARCHAR,
            updated_by VARCHAR,
            updated_at VARCHAR
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS number_cards (
            card_id INTEGER PRIMARY KEY,
            article_key VARCHAR,
            number_text VARCHAR,
            def_key VARCHAR,
            domain VARCHAR,
            gate VARCHAR,
            "window" VARCHAR,
            created_at VARCHAR
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS reference_sources (
            source_key VARCHAR PRIMARY KEY,
            name VARCHAR,
            publisher VARCHAR,
            url VARCHAR,
            published_date VARCHAR,
            kind VARCHAR,
            reliability VARCHAR,
            last_checked VARCHAR,
            last_verdict VARCHAR,
            last_note VARCHAR,
            used_in VARCHAR
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS article_runs (
            run_id INTEGER PRIMARY KEY,
            article_key VARCHAR,
            title VARCHAR,
            joint_matched INTEGER,
            number_gate VARCHAR,
            planner_branch VARCHAR,
            human_decision VARCHAR,
            created_at VARCHAR,
            note VARCHAR
        )
    """)


def _seed_default_gate_data(con: duckdb.DuckDBPyConnection) -> None:
    now = datetime.datetime.now()
    for r in review_gate.DEFAULT_REVIEW_RULES:
        con.execute(
            """
            INSERT OR IGNORE INTO review_rules (
                rule_id, domain, worker_name, rule_name, condition_type,
                pattern, action, description, enabled, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, TRUE, ?)
            """,
            [
                r["rule_id"], r["domain"], r["worker_name"], r["rule_name"],
                r["condition_type"], r["pattern"], r["action"], r["description"], now,
            ],
        )
    for ex in review_gate.DEFAULT_REVIEW_EXCEPTIONS:
        con.execute(
            """
            INSERT OR IGNORE INTO review_exceptions (
                exception_id, rule_id, domain, exception_name, condition_type,
                pattern, override_action, reason, enabled, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, TRUE, ?)
            """,
            [
                ex["exception_id"], ex["rule_id"], ex["domain"], ex["exception_name"],
                ex["condition_type"], ex["pattern"], ex["override_action"], ex["reason"], now,
            ],
        )
    for br in review_gate.DEFAULT_NEWS_BRANCHES:
        con.execute(
            """
            INSERT OR IGNORE INTO workflow_branches (
                branch_id, workflow_name, seq, name, purpose,
                input_desc, output_desc, model_type, domain, enabled
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, TRUE)
            """,
            [
                br.branch_id, br.workflow_name, br.seq, br.name, br.purpose,
                br.input_desc, br.output_desc, br.model_type, br.domain,
            ],
        )
    for pid, cfg in trend_memory.TREND_PATTERNS.items():
        con.execute(
            """
            INSERT OR IGNORE INTO trend_patterns (
                pattern_id, name, stages_json, note, keywords_json, enabled, created_at
            ) VALUES (?, ?, ?, ?, ?, TRUE, ?)
            """,
            [
                pid,
                cfg["name"],
                json.dumps(cfg.get("stages") or cfg.get("mechanism") or [], ensure_ascii=False),
                cfg.get("note") or "",
                json.dumps(cfg.get("keywords") or [], ensure_ascii=False),
                now,
            ],
        )
    for idx, fn in enumerate(fermi_estimator.FERMI_NOTES, 1):
        con.execute(
            """
            INSERT OR IGNORE INTO fermi_annotations (
                fermi_pk, run_id, label, calculation, result,
                uncertainty, implication, kind, is_seed, created_at
            ) VALUES (?, 'SEED_WEF_REF', ?, ?, ?, ?, ?, ?, TRUE, ?)
            """,
            [
                f"SEED_WEF_REF:F{idx}",
                fn["label"], fn["calculation"], fn["result"],
                fn["uncertainty"], fn["implication"], fn["kind"], now,
            ],
        )
    for alias, canonical in gate_handler.DEFAULT_TERM_ALIASES.items():
        con.execute(
            """
            INSERT OR IGNORE INTO term_aliases (alias, canonical, domain, enabled)
            VALUES (?, ?, 'article', TRUE)
            """,
            [alias, canonical],
        )


def ensure_db(db_path: Optional[pathlib.Path] = None) -> pathlib.Path:
    target = pathlib.Path(db_path) if db_path else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(target))
    try:
        _init_schema(con)
        _seed_default_gate_data(con)
    finally:
        con.close()
    return target


def load_review_rules(domain: str = "article", db_path: Optional[pathlib.Path] = None) -> List[Dict[str, Any]]:
    target = ensure_db(db_path)
    con = duckdb.connect(str(target), read_only=True)
    try:
        rows = con.execute(
            """
            SELECT rule_id, domain, worker_name, rule_name, condition_type, pattern, action, description, enabled
            FROM review_rules
            WHERE domain = ? AND enabled = TRUE
            ORDER BY rule_id
            """,
            [domain],
        ).fetchall()
    finally:
        con.close()
    keys = ["rule_id", "domain", "worker_name", "rule_name", "condition_type", "pattern", "action", "description", "enabled"]
    return [dict(zip(keys, row)) for row in rows]


def load_review_exceptions(domain: str = "article", db_path: Optional[pathlib.Path] = None) -> List[Dict[str, Any]]:
    target = ensure_db(db_path)
    con = duckdb.connect(str(target), read_only=True)
    try:
        rows = con.execute(
            """
            SELECT exception_id, rule_id, domain, exception_name, condition_type, pattern, override_action, reason, enabled
            FROM review_exceptions
            WHERE domain = ? AND enabled = TRUE
            ORDER BY exception_id
            """,
            [domain],
        ).fetchall()
    finally:
        con.close()
    keys = ["exception_id", "rule_id", "domain", "exception_name", "condition_type", "pattern", "override_action", "reason", "enabled"]
    return [dict(zip(keys, row)) for row in rows]


def load_workflow_branches(workflow_name: str = "news-harness", db_path: Optional[pathlib.Path] = None) -> List[Dict[str, Any]]:
    target = ensure_db(db_path)
    con = duckdb.connect(str(target), read_only=True)
    try:
        rows = con.execute(
            """
            SELECT branch_id, workflow_name, seq, name, purpose, input_desc, output_desc, model_type, domain, enabled
            FROM workflow_branches
            WHERE workflow_name = ? AND enabled = TRUE
            ORDER BY seq
            """,
            [workflow_name],
        ).fetchall()
    finally:
        con.close()
    keys = ["branch_id", "workflow_name", "seq", "name", "purpose", "input_desc", "output_desc", "model_type", "domain", "enabled"]
    return [dict(zip(keys, row)) for row in rows]


def load_trend_patterns(db_path: Optional[pathlib.Path] = None) -> List[Dict[str, Any]]:
    target = ensure_db(db_path)
    con = duckdb.connect(str(target), read_only=True)
    try:
        rows = con.execute(
            """
            SELECT pattern_id, name, stages_json, note, keywords_json, enabled
            FROM trend_patterns
            WHERE enabled = TRUE
            ORDER BY pattern_id
            """
        ).fetchall()
    finally:
        con.close()
    out: List[Dict[str, Any]] = []
    for pid, name, stages_j, note, kws_j, enabled in rows:
        out.append({
            "pattern_id": pid,
            "name": name,
            "stages": json.loads(stages_j or "[]"),
            "note": note or "",
            "keywords": json.loads(kws_j or "[]"),
            "enabled": bool(enabled),
        })
    return out


def get_trend_accumulation(db_path: Optional[pathlib.Path] = None) -> List[Dict[str, Any]]:
    """여러 실행/기사에서 반복 누적된 트렌드 패턴 카운트를 반환한다."""
    target = ensure_db(db_path)
    con = duckdb.connect(str(target), read_only=True)
    try:
        rows = con.execute(
            """
            SELECT pattern_id, pattern_name, COUNT(DISTINCT run_id) AS run_count, COUNT(*) AS chunk_count
            FROM trend_chunks
            GROUP BY pattern_id, pattern_name
            ORDER BY run_count DESC, pattern_id
            """
        ).fetchall()
    finally:
        con.close()
    return [
        {"pattern_id": r[0], "pattern_name": r[1], "run_count": r[2], "chunk_count": r[3]}
        for r in rows
    ]


def load_term_aliases(db_path: Optional[pathlib.Path] = None) -> Dict[str, str]:
    target = ensure_db(db_path)
    con = duckdb.connect(str(target), read_only=True)
    try:
        rows = con.execute(
            "SELECT alias, canonical FROM term_aliases WHERE enabled = TRUE ORDER BY LENGTH(alias) DESC"
        ).fetchall()
    finally:
        con.close()
    return {str(r[0]): str(r[1]) for r in rows}


def canonical_of(word: str, db_path: Optional[pathlib.Path] = None) -> str:
    aliases = load_term_aliases(db_path)
    return aliases.get(word, word)


def load_number_defs(domain: Optional[str] = None, db_path: Optional[pathlib.Path] = None) -> List[Dict[str, Any]]:
    target = ensure_db(db_path)
    con = duckdb.connect(str(target), read_only=True)
    try:
        if domain:
            rows = con.execute(
                """
                SELECT def_key, domain, pattern, definition, unit, denominator, timebase, pitfall, source_key
                FROM number_defs
                WHERE domain = ?
                ORDER BY def_key
                """,
                [domain],
            ).fetchall()
        else:
            rows = con.execute(
                """
                SELECT def_key, domain, pattern, definition, unit, denominator, timebase, pitfall, source_key
                FROM number_defs
                ORDER BY def_key
                """
            ).fetchall()
    finally:
        con.close()
    keys = ["def_key", "domain", "pattern", "definition", "unit", "denominator", "timebase", "pitfall", "source_key"]
    return [dict(zip(keys, row)) for row in rows]


def import_harness_memory_sqlite(
    sqlite_path: str,
    db_path: Optional[pathlib.Path] = None,
) -> Dict[str, int]:
    """SQLite 형식의 harness_memory.duckdb를 네이티브 DuckDB(data/harness.duckdb)로 이관한다."""
    target = ensure_db(db_path)
    scon = sqlite3.connect(sqlite_path)
    scur = scon.cursor()
    dcon = duckdb.connect(str(target))
    counts: Dict[str, int] = {}
    try:
        dcon.execute("BEGIN TRANSACTION")

        # 1. number_defs
        rows = scur.execute(
            "SELECT def_key, domain, pattern, definition, unit, denominator, timebase, pitfall, source_key, updated_by, updated_at FROM number_defs"
        ).fetchall()
        for r in rows:
            dcon.execute(
                """
                INSERT OR REPLACE INTO number_defs
                (def_key, domain, pattern, definition, unit, denominator, timebase, pitfall, source_key, updated_by, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                list(r),
            )
        counts["number_defs"] = len(rows)

        # 2. number_cards
        rows = scur.execute(
            "SELECT card_id, article_key, number_text, def_key, domain, gate, window, created_at FROM number_cards"
        ).fetchall()
        for r in rows:
            dcon.execute(
                """
                INSERT OR REPLACE INTO number_cards
                (card_id, article_key, number_text, def_key, domain, gate, "window", created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                list(r),
            )
        counts["number_cards"] = len(rows)

        # 3. sources -> reference_sources
        rows = scur.execute(
            "SELECT source_key, name, publisher, url, published_date, kind, reliability, last_checked, last_verdict, last_note, used_in FROM sources"
        ).fetchall()
        for r in rows:
            dcon.execute(
                """
                INSERT OR REPLACE INTO reference_sources
                (source_key, name, publisher, url, published_date, kind, reliability, last_checked, last_verdict, last_note, used_in)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                list(r),
            )
        counts["reference_sources"] = len(rows)

        # 4. article_runs
        rows = scur.execute(
            "SELECT run_id, article_key, title, joint_matched, number_gate, planner_branch, human_decision, created_at, note FROM article_runs"
        ).fetchall()
        for r in rows:
            dcon.execute(
                """
                INSERT OR REPLACE INTO article_runs
                (run_id, article_key, title, joint_matched, number_gate, planner_branch, human_decision, created_at, note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                list(r),
            )
        counts["article_runs"] = len(rows)

        dcon.execute("COMMIT")
    except Exception:
        try:
            dcon.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        scon.close()
        dcon.close()
    return counts


def save_pipeline_to_duckdb(
    pipeline_out: Dict[str, Any],
    db_path: Optional[pathlib.Path] = None,
) -> pathlib.Path:
    """파이프라인 실행 결과를 DuckDB(runs, sources, claims, evidence)에 적재한다."""
    target = pathlib.Path(db_path) if db_path else DEFAULT_DB_PATH
    target.parent.mkdir(parents=True, exist_ok=True)

    run_id = str(pipeline_out.get("run_id") or "")
    topic = str(pipeline_out.get("topic") or "")
    ledger = pipeline_out.get("ledger") or {}
    summary = ledger.get("summary") or {}
    primary_articles: List[Dict[str, Any]] = pipeline_out.get("primary_articles") or []
    if not primary_articles and pipeline_out.get("primary_article"):
        pa = pipeline_out["primary_article"]
        primary_articles = [{
            "title": pa.get("title", ""),
            "url": pa.get("url", ""),
            "domain": pa.get("domain", ""),
            "cosine_similarity": 1.0,
            "matched_query": topic,
            "route_channel": "direct",
            "summary": "",
        }]

    top3_map = {
        str(it.get("claim") or "").strip(): str(it.get("summary") or "").strip()
        for it in (pipeline_out.get("top_3_claims") or [])
    }
    at_raw = str(pipeline_out.get("at") or datetime.datetime.now().isoformat())
    try:
        created_at = datetime.datetime.fromisoformat(at_raw)
    except ValueError:
        created_at = datetime.datetime.now()

    con = duckdb.connect(str(target))
    try:
        _init_schema(con)
        _seed_default_gate_data(con)
        con.execute("BEGIN TRANSACTION")
        for tbl in ("fermi_annotations", "trend_chunks", "review_results", "evidence", "claims", "sources", "runs"):
            con.execute(f"DELETE FROM {tbl} WHERE run_id = ?", [run_id])

        con.execute(
            """
            INSERT INTO runs (
                run_id, topic, primary_count, overall_decision, overall_synthesis,
                supported_count, partially_supported_count, conflicting_count, unverifiable_count,
                routed_queries_json, term_references_json, obsidian_path, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                run_id,
                topic,
                len(primary_articles),
                str(ledger.get("overall_decision") or ""),
                str(pipeline_out.get("overall_synthesis") or ""),
                int(summary.get("Supported", 0)),
                int(summary.get("Partially Supported", 0)),
                int(summary.get("Conflicting Evidence", 0)),
                int(summary.get("Unverifiable", 0)),
                json.dumps(pipeline_out.get("routed_queries") or [], ensure_ascii=False),
                json.dumps(pipeline_out.get("term_references") or [], ensure_ascii=False),
                str(pipeline_out.get("obsidian_path") or ""),
                created_at,
            ],
        )

        for idx, src in enumerate(primary_articles, 1):
            con.execute(
                """
                INSERT INTO sources (
                    source_key, run_id, source_role, domain, title, url,
                    cosine_similarity, matched_query, route_channel, summary
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    f"{run_id}:primary:{idx}",
                    run_id,
                    "primary",
                    str(src.get("domain") or ""),
                    str(src.get("title") or ""),
                    str(src.get("url") or ""),
                    float(src.get("cosine_similarity") or 0.0),
                    str(src.get("matched_query") or ""),
                    str(src.get("route_channel") or ""),
                    str(src.get("summary") or ""),
                ],
            )

        for row in (ledger.get("claims") or []):
            cid = str(row.get("claim_id") or "")
            ctext = str(row.get("claim") or "")
            con.execute(
                """
                INSERT INTO claims (
                    claim_pk, run_id, claim_id, claim, claim_summary, verdict, confidence,
                    reason, human_decision, matched_domains_json, evidence_ids_json,
                    regex_comparisons_json, adversarial_flags_json, claim_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    f"{run_id}:{cid}",
                    run_id,
                    cid,
                    ctext,
                    top3_map.get(ctext.strip(), ""),
                    str(row.get("verdict") or ""),
                    float(row.get("confidence") or 0.0),
                    str(row.get("reason") or ""),
                    str(row.get("human_decision") or ""),
                    json.dumps(row.get("matched_domains") or [], ensure_ascii=False),
                    json.dumps(row.get("evidence_ids") or [], ensure_ascii=False),
                    json.dumps(row.get("regex_comparisons") or [], ensure_ascii=False),
                    json.dumps(row.get("adversarial_flags") or [], ensure_ascii=False),
                    str(row.get("hash") or ""),
                ],
            )

        for ev in (ledger.get("evidences") or []):
            ev_id = str(ev.get("id") or "")
            con.execute(
                """
                INSERT INTO evidence (
                    evidence_pk, run_id, evidence_id, domain, title, url
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    f"{run_id}:{ev_id}",
                    run_id,
                    ev_id,
                    str(ev.get("domain") or ""),
                    str(ev.get("title") or ""),
                    str(ev.get("url") or ""),
                ],
            )

        review_res = pipeline_out.get("review_result")
        if isinstance(review_res, dict) and review_res:
            dom = str(review_res.get("domain") or "article")
            con.execute(
                """
                INSERT INTO review_results (
                    review_pk, run_id, domain, thesis, workers_json,
                    rule_gate_passed, exception_gate_passed, triggered_rules_json,
                    applied_exceptions_json, holds_json, verdict,
                    correction_budget, human_gate_note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    f"{run_id}:{dom}",
                    run_id,
                    dom,
                    str(review_res.get("thesis") or ""),
                    json.dumps(review_res.get("workers") or {}, ensure_ascii=False),
                    bool(review_res.get("rule_gate_passed", False)),
                    bool(review_res.get("exception_gate_passed", False)),
                    json.dumps(review_res.get("triggered_rules") or [], ensure_ascii=False),
                    json.dumps(review_res.get("applied_exceptions") or [], ensure_ascii=False),
                    json.dumps(review_res.get("holds") or [], ensure_ascii=False),
                    str(review_res.get("verdict") or "HOLD"),
                    int(review_res.get("correction_budget") or 3),
                    str(review_res.get("human_gate") or ""),
                    created_at,
                ],
            )

        trend_res = pipeline_out.get("trend_memory")
        if isinstance(trend_res, dict) and trend_res.get("hits"):
            cs = trend_res.get("cycle_stage") or {}
            for hit in trend_res["hits"]:
                pid = str(hit.get("pattern") or "")
                con.execute(
                    """
                    INSERT INTO trend_chunks (
                        chunk_pk, run_id, topic, pattern_id, pattern_name,
                        matched_keywords_json, cycle_stage, stage_reason,
                        certainty_status, chunk_preview, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [
                        f"{run_id}:{pid}",
                        run_id,
                        topic,
                        pid,
                        str(hit.get("name") or ""),
                        json.dumps(hit.get("found") or [], ensure_ascii=False),
                        str(cs.get("stage") or "불명"),
                        str(cs.get("reason") or ""),
                        str(trend_res.get("certainty_status") or "HOLD"),
                        str(trend_res.get("chunk_preview") or ""),
                        created_at,
                    ],
                )

        for idx, fn in enumerate(pipeline_out.get("fermi_annotations") or [], 1):
            con.execute(
                """
                INSERT INTO fermi_annotations (
                    fermi_pk, run_id, label, calculation, result,
                    uncertainty, implication, kind, is_seed, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, FALSE, ?)
                """,
                [
                    f"{run_id}:F{idx}",
                    run_id,
                    str(fn.get("label") or ""),
                    str(fn.get("calculation") or ""),
                    str(fn.get("result") or ""),
                    str(fn.get("uncertainty") or ""),
                    str(fn.get("implication") or ""),
                    str(fn.get("kind") or "FERMI_ANNOTATION_NOT_FACT"),
                    created_at,
                ],
            )

        con.execute("COMMIT")
    except Exception:
        try:
            con.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        con.close()

    return target
