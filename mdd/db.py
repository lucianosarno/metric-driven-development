"""SQLite access layer: creation, connection and small query helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .config import RESOURCES_DIR

SCHEMA_FILE = RESOURCES_DIR / "metrics_db.v1.sql"
SCHEMA_VERSION = 2


def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Path) -> None:
    """Create or migrate the database to the current schema."""
    if db_path.exists():
        conn = connect(db_path)
        try:
            migrate(conn)
        finally:
            conn.close()
        return
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        migrate(conn)
        conn.commit()
    finally:
        conn.close()


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


def migrate(conn: sqlite3.Connection) -> None:
    """Apply small in-place migrations for committed metrics databases."""
    if schema_version(conn) >= SCHEMA_VERSION:
        return
    _migrate_v1_to_v2(conn)
    conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    conn.commit()


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}


def _migrate_v1_to_v2(conn: sqlite3.Connection) -> None:
    """Move measure_command from metrics to scoped_metrics."""
    metrics_columns = _columns(conn, "metrics")
    scoped_columns = _columns(conn, "scoped_metrics")

    if "measure_command" not in scoped_columns:
        conn.execute("ALTER TABLE scoped_metrics ADD COLUMN measure_command TEXT")

    if "measure_command" in metrics_columns:
        conn.execute(
            """
            UPDATE scoped_metrics
            SET measure_command = (
                SELECT metrics.measure_command
                FROM metrics
                WHERE metrics.metric_id = scoped_metrics.metric_id
            )
            WHERE measure_command IS NULL
            """
        )
        _rebuild_metrics_without_measure_command(conn)


def _rebuild_metrics_without_measure_command(conn: sqlite3.Connection) -> None:
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executescript(
        """
        DROP TABLE IF EXISTS metrics_new;

        CREATE TABLE metrics_new (
          metric_id          INTEGER PRIMARY KEY,
          name               TEXT    NOT NULL UNIQUE,
          measure_unit       TEXT    NOT NULL,
          description        TEXT,
          metric_source_url  TEXT,
          value_type         TEXT    NOT NULL
                                 CHECK (value_type IN ('numeric', 'boolean', 'ordinal', 'categorical')),
          default_direction  TEXT    NOT NULL
                                 CHECK (default_direction IN (
                                   'higher_is_better', 'lower_is_better', 'in_range', 'neutral'
                                 )),
          aggregation        TEXT    NOT NULL
                                 CHECK (aggregation IN (
                                   'absolute', 'ratio', 'percentage', 'count', 'average'
                                 )),
          quality_domain     TEXT    NOT NULL
                                 CHECK (quality_domain IN (
                                   'tests_coverage',
                                   'test_quality',
                                   'code_complexity',
                                   'maintainability',
                                   'reliability',
                                   'security',
                                   'performance',
                                   'idempotency',
                                   'data_quality',
                                   'documentation',
                                   'ci_health'
                                 ))
        );

        INSERT INTO metrics_new
          (metric_id, name, measure_unit, description, metric_source_url,
           value_type, default_direction, aggregation, quality_domain)
        SELECT metric_id, name, measure_unit, description, metric_source_url,
               value_type, default_direction, aggregation, quality_domain
        FROM metrics;

        DROP TABLE metrics;
        ALTER TABLE metrics_new RENAME TO metrics;
        """
    )
    conn.commit()
    conn.execute("PRAGMA foreign_keys = ON")


# --- lookup helpers (natural keys) -----------------------------------------

def get_metric_id(conn: sqlite3.Connection, name: str) -> int | None:
    row = conn.execute("SELECT metric_id FROM metrics WHERE name = ?", (name,)).fetchone()
    return row["metric_id"] if row else None


def get_scope_id(conn: sqlite3.Connection, scope_type: str, scope_key: str) -> int | None:
    row = conn.execute(
        "SELECT scope_id FROM scopes WHERE scope_type = ? AND scope_key = ?",
        (scope_type, scope_key),
    ).fetchone()
    return row["scope_id"] if row else None


def get_scoped_metric_id(
    conn: sqlite3.Connection, metric_name: str, scope_type: str, scope_key: str
) -> int | None:
    row = conn.execute(
        """
        SELECT sm.scoped_metric_id
        FROM scoped_metrics sm
        JOIN metrics m ON m.metric_id = sm.metric_id
        JOIN scopes s ON s.scope_id = sm.scope_id
        WHERE m.name = ? AND s.scope_type = ? AND s.scope_key = ?
        """,
        (metric_name, scope_type, scope_key),
    ).fetchone()
    return row["scoped_metric_id"] if row else None


def get_tag_id(conn: sqlite3.Connection, tag_name: str) -> int | None:
    row = conn.execute("SELECT tag_id FROM tags WHERE tag_name = ?", (tag_name,)).fetchone()
    return row["tag_id"] if row else None


def active_target(conn: sqlite3.Connection, scoped_metric_id: int) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT * FROM targets
        WHERE scoped_metric_id = ? AND effective_to IS NULL
        """,
        (scoped_metric_id,),
    ).fetchone()


def derive_status(value_numeric: float | None, target: sqlite3.Row | None) -> str | None:
    """ok/fail against the active target; None when not derivable."""
    if value_numeric is None or target is None:
        return None
    minimum = target["minimum"]
    maximum = target["maximum"]
    if minimum is not None and value_numeric < minimum:
        return "fail"
    if maximum is not None and value_numeric > maximum:
        return "fail"
    return "ok"
