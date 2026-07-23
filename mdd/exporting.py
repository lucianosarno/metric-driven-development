"""CSV export of every table, ready for BigQuery / Zoho / spreadsheets."""

from __future__ import annotations

import csv
import logging
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

logger = logging.getLogger("mdd.exporting")

EXPORT_QUERIES = {
    "tags": "SELECT * FROM tags ORDER BY tag_id",
    "metrics": "SELECT * FROM metrics ORDER BY metric_id",
    "metricTags": """
        SELECT mt.metric_id, m.name AS metric_name, mt.tag_id, t.tag_name
        FROM metric_tags mt
        JOIN metrics m ON m.metric_id = mt.metric_id
        JOIN tags t ON t.tag_id = mt.tag_id
        ORDER BY mt.metric_id, mt.tag_id
    """,
    "scopes": "SELECT * FROM scopes ORDER BY scope_id",
    "scopedMetrics": """
        SELECT sm.scoped_metric_id, sm.metric_id, m.name AS metric_name,
               sm.scope_id, s.scope_type, s.scope_key, sm.display_name,
               sm.measure_command
        FROM scoped_metrics sm
        JOIN metrics m ON m.metric_id = sm.metric_id
        JOIN scopes s ON s.scope_id = sm.scope_id
        ORDER BY sm.scoped_metric_id
    """,
    "scopedMetricTags": """
        SELECT smt.scoped_metric_id, smt.tag_id, t.tag_name
        FROM scoped_metric_tags smt
        JOIN tags t ON t.tag_id = smt.tag_id
        ORDER BY smt.scoped_metric_id, smt.tag_id
    """,
    "targets": "SELECT * FROM targets ORDER BY target_id",
    "results": """
        SELECT r.result_id, r.scoped_metric_id, m.name AS metric_name,
               s.scope_type, s.scope_key,
               r.measured_at, r.commit_sha, r.commit_relevance,
               r.value_numeric, r.value_text, r.status
        FROM results r
        JOIN scoped_metrics sm ON sm.scoped_metric_id = r.scoped_metric_id
        JOIN metrics m ON m.metric_id = sm.metric_id
        JOIN scopes s ON s.scope_id = sm.scope_id
        ORDER BY r.result_id
    """,
}


def export_all(
    conn: sqlite3.Connection,
    exports_dir: Path,
    timestamp_format: str = "%Y%m%dT%H%M%SZ",
) -> Path:
    """Write one CSV per table into exports/<timestamp>/; returns that folder."""
    stamp = datetime.now(timezone.utc).strftime(timestamp_format)
    out_dir = exports_dir / stamp
    out_dir.mkdir(parents=True, exist_ok=True)

    for name, query in EXPORT_QUERIES.items():
        rows = conn.execute(query).fetchall()
        out_file = out_dir / f"{name}.csv"
        with out_file.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            if rows:
                writer.writerow(rows[0].keys())
                writer.writerows([tuple(row) for row in rows])
            else:
                columns = [col[0] for col in conn.execute(query).description]
                writer.writerow(columns)
    logger.info("Exported %d CSV files to %s", len(EXPORT_QUERIES), out_dir)
    return out_dir
