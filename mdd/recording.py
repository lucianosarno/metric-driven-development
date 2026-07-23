"""Recording results and running measure commands."""

from __future__ import annotations

import logging
import sqlite3
import subprocess
from datetime import datetime, timezone

from . import db

logger = logging.getLogger("mdd.recording")


class RecordError(ValueError):
    pass


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def current_commit_sha(repo_root) -> str | None:
    try:
        output = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=repo_root, capture_output=True, text=True, timeout=30,
        )
        return output.stdout.strip() if output.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def record_result(
    conn: sqlite3.Connection,
    metric_name: str,
    scope_type: str,
    scope_key: str,
    value: float | str,
    commit_sha: str | None = None,
    commit_relevance: str | None = None,
    measured_at: str | None = None,
) -> dict:
    """Insert one result row; status is derived from the active target."""
    scoped_metric_id = db.get_scoped_metric_id(conn, metric_name, scope_type, scope_key)
    if scoped_metric_id is None:
        raise RecordError(
            f"No scoped metric for metric='{metric_name}' scope={scope_type}:{scope_key}. "
            "Seed it first (mdd seed) or check the names."
        )
    value_numeric: float | None = None
    value_text: str | None = None
    try:
        value_numeric = float(value)
    except (TypeError, ValueError):
        value_text = str(value)

    target = db.active_target(conn, scoped_metric_id)
    status = db.derive_status(value_numeric, target)
    measured_at = measured_at or utc_now()

    conn.execute(
        """
        INSERT INTO results (scoped_metric_id, measured_at, commit_sha, commit_relevance,
                             value_numeric, value_text, status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (scoped_metric_id, measured_at, commit_sha, commit_relevance,
         value_numeric, value_text, status),
    )
    conn.commit()
    logger.info(
        "Recorded %s @ %s:%s = %s (status=%s, commit=%s)",
        metric_name, scope_type, scope_key,
        value_numeric if value_numeric is not None else value_text, status, commit_sha,
    )
    return {
        "scoped_metric_id": scoped_metric_id,
        "measured_at": measured_at,
        "value_numeric": value_numeric,
        "value_text": value_text,
        "status": status,
    }


def run_measure_command(
    conn: sqlite3.Connection,
    metric_name: str,
    scope_type: str,
    scope_key: str,
    repo_root,
    timeout_seconds: int = 600,
) -> str:
    """Run the scoped metric's measure_command; last non-empty stdout line is the value."""
    row = conn.execute(
        """
        SELECT sm.measure_command
        FROM scoped_metrics sm
        JOIN metrics m ON m.metric_id = sm.metric_id
        JOIN scopes s ON s.scope_id = sm.scope_id
        WHERE m.name = ? AND s.scope_type = ? AND s.scope_key = ?
        """,
        (metric_name, scope_type, scope_key),
    ).fetchone()
    if row is None:
        raise RecordError(
            f"No scoped metric for metric='{metric_name}' scope={scope_type}:{scope_key}. "
            "Seed it first (mdd seed) or check the names."
        )
    command = row["measure_command"]
    if not command:
        raise RecordError(
            f"Scoped metric '{metric_name}' @ {scope_type}:{scope_key} "
            "has no measure_command defined"
        )

    completed = subprocess.run(
        command, shell=True, cwd=repo_root,
        capture_output=True, text=True, timeout=timeout_seconds,
    )
    if completed.returncode != 0:
        raise RecordError(
            f"measure_command failed (exit {completed.returncode}): {completed.stderr.strip()}"
        )
    lines = [line.strip() for line in completed.stdout.splitlines() if line.strip()]
    if not lines:
        raise RecordError("measure_command produced no output")
    return lines[-1]
