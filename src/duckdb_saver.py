"""
duckdb_saver.py - News Harness 파이프라인 결과를 DuckDB(data/harness.duckdb)에 저장한다.
테이블: runs, sources, claims, evidence
"""
import datetime
import json
import os
import pathlib
from typing import Any, Dict, List, Optional

import duckdb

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
        con.execute("BEGIN TRANSACTION")
        for tbl in ("evidence", "claims", "sources", "runs"):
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
