"""SQLite access layer: creation, connection and small query helpers."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from .config import RESOURCES_DIR

SCHEMA_FILE = RESOURCES_DIR / "metrics_db.v1.sql"
SCHEMA_VERSION = 1


def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Path) -> None:
    """Create the database from the canonical DDL. No-op if it already exists."""
    if db_path.exists():
        return
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(db_path)
    try:
        conn.executescript(SCHEMA_FILE.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()


def schema_version(conn: sqlite3.Connection) -> int:
    return conn.execute("PRAGMA user_version").fetchone()[0]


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
