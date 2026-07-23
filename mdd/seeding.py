"""Idempotent loading of seed bundles (JSON) into the SQLite database.

Entities are matched by natural keys:
- tags: tag_name
- metrics: name
- scopes: (scope_type, scope_key)
- scoped_metrics: (metric name, scope)
- targets: only inserted if there is no active target with the same bounds
- results: (scoped_metric, measured_at, commit_sha) — duplicates are skipped
"""

from __future__ import annotations

import json
import logging
import sqlite3
from pathlib import Path

from . import db

logger = logging.getLogger("mdd.seeding")


class SeedError(ValueError):
    pass


def load_seed_file(conn: sqlite3.Connection, seed_path: Path) -> dict:
    bundle = json.loads(seed_path.read_text(encoding="utf-8"))
    return load_seed_bundle(conn, bundle)


def load_seed_bundle(conn: sqlite3.Connection, bundle: dict) -> dict:
    if bundle.get("schema_version") != 1:
        raise SeedError("Unsupported or missing schema_version (expected 1)")

    stats = {key: {"inserted": 0, "skipped": 0} for key in
             ("tags", "metrics", "scopes", "scoped_metrics", "targets", "results")}

    for tag in bundle.get("tags", []):
        _upsert_tag(conn, tag, stats["tags"])
    for metric in bundle.get("metrics", []):
        _upsert_metric(conn, metric, stats["metrics"])
    for scope in bundle.get("scopes", []):
        _upsert_scope(conn, scope, stats["scopes"])
    for scoped in bundle.get("scoped_metrics", []):
        _upsert_scoped_metric(conn, scoped, stats["scoped_metrics"])
    for target in bundle.get("targets", []):
        _insert_target(conn, target, stats["targets"])
    for result in bundle.get("results", []):
        _insert_result(conn, result, stats["results"])

    conn.commit()
    logger.info("Seed loaded: %s", stats)
    return stats


def _upsert_tag(conn, tag: dict, stat: dict) -> None:
    if db.get_tag_id(conn, tag["tag_name"]) is not None:
        stat["skipped"] += 1
        return
    conn.execute(
        "INSERT INTO tags (tag_name, tag_category, description, status) VALUES (?, ?, ?, ?)",
        (tag["tag_name"], tag["tag_category"], tag.get("description"),
         tag.get("status", "canonical")),
    )
    stat["inserted"] += 1


def _upsert_metric(conn, metric: dict, stat: dict) -> None:
    metric_id = db.get_metric_id(conn, metric["name"])
    if metric_id is None:
        cursor = conn.execute(
            """
            INSERT INTO metrics
              (name, measure_unit, description, metric_source_url,
               value_type, default_direction, aggregation, quality_domain)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (metric["name"], metric["measure_unit"], metric.get("description"),
             metric.get("metric_source_url"), metric["value_type"], metric["default_direction"],
             metric["aggregation"], metric["quality_domain"]),
        )
        metric_id = cursor.lastrowid
        stat["inserted"] += 1
    else:
        stat["skipped"] += 1
    for tag_name in metric.get("tag_names", []):
        _link_tag(conn, "metric_tags", "metric_id", metric_id, tag_name)


def _upsert_scope(conn, scope: dict, stat: dict) -> None:
    if db.get_scope_id(conn, scope["scope_type"], scope["scope_key"]) is not None:
        stat["skipped"] += 1
        return
    conn.execute(
        "INSERT INTO scopes (scope_type, scope_key, display_name) VALUES (?, ?, ?)",
        (scope["scope_type"], scope["scope_key"], scope.get("display_name")),
    )
    stat["inserted"] += 1


def _upsert_scoped_metric(conn, scoped: dict, stat: dict) -> None:
    metric_name = scoped["metric_name"]
    scope_ref = scoped["scope_ref"]
    metric_id = db.get_metric_id(conn, metric_name)
    if metric_id is None:
        raise SeedError(f"scoped_metric references unknown metric: {metric_name}")
    scope_id = db.get_scope_id(conn, scope_ref["scope_type"], scope_ref["scope_key"])
    if scope_id is None:
        raise SeedError(f"scoped_metric references unknown scope: {scope_ref}")

    existing = db.get_scoped_metric_id(
        conn, metric_name, scope_ref["scope_type"], scope_ref["scope_key"])
    if existing is not None:
        stat["skipped"] += 1
        scoped_metric_id = existing
        conn.execute(
            """
            UPDATE scoped_metrics
            SET display_name = COALESCE(?, display_name),
                measure_command = COALESCE(?, measure_command)
            WHERE scoped_metric_id = ?
            """,
            (scoped.get("display_name"), scoped.get("measure_command"), scoped_metric_id),
        )
    else:
        cursor = conn.execute(
            """
            INSERT INTO scoped_metrics (metric_id, scope_id, display_name, measure_command)
            VALUES (?, ?, ?, ?)
            """,
            (metric_id, scope_id, scoped.get("display_name"), scoped.get("measure_command")),
        )
        scoped_metric_id = cursor.lastrowid
        stat["inserted"] += 1
    for tag_name in scoped.get("tag_names", []):
        _link_tag(conn, "scoped_metric_tags", "scoped_metric_id", scoped_metric_id, tag_name)


def _resolve_scoped_metric(conn, ref: dict) -> int:
    scope_ref = ref["scope_ref"]
    scoped_metric_id = db.get_scoped_metric_id(
        conn, ref["metric_name"], scope_ref["scope_type"], scope_ref["scope_key"])
    if scoped_metric_id is None:
        raise SeedError(f"Unknown scoped_metric reference: {ref}")
    return scoped_metric_id


def _insert_target(conn, target: dict, stat: dict) -> None:
    scoped_metric_id = _resolve_scoped_metric(conn, target["scoped_metric_ref"])
    active = db.active_target(conn, scoped_metric_id)
    if active is not None:
        same_bounds = (active["minimum"] == target.get("minimum")
                       and active["maximum"] == target.get("maximum"))
        if same_bounds:
            stat["skipped"] += 1
            return
        # Close the previous target so the new one becomes the active gate.
        conn.execute(
            "UPDATE targets SET effective_to = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') "
            "WHERE target_id = ?",
            (active["target_id"],),
        )
    params = {
        "scoped_metric_id": scoped_metric_id,
        "minimum": target.get("minimum"),
        "maximum": target.get("maximum"),
        "expected_direction": target.get("expected_direction"),
        "explanation": target.get("explanation"),
        "target_source_url": target.get("target_source_url"),
    }
    if target.get("effective_from"):
        conn.execute(
            """
            INSERT INTO targets (scoped_metric_id, minimum, maximum, expected_direction,
                                 explanation, target_source_url, effective_from)
            VALUES (:scoped_metric_id, :minimum, :maximum, :expected_direction,
                    :explanation, :target_source_url, :effective_from)
            """,
            {**params, "effective_from": target["effective_from"]},
        )
    else:
        conn.execute(
            """
            INSERT INTO targets (scoped_metric_id, minimum, maximum, expected_direction,
                                 explanation, target_source_url)
            VALUES (:scoped_metric_id, :minimum, :maximum, :expected_direction,
                    :explanation, :target_source_url)
            """,
            params,
        )
    stat["inserted"] += 1


def _insert_result(conn, result: dict, stat: dict) -> None:
    scoped_metric_id = _resolve_scoped_metric(conn, result["scoped_metric_ref"])
    duplicate = conn.execute(
        """
        SELECT 1 FROM results
        WHERE scoped_metric_id = ? AND measured_at = ?
          AND (commit_sha IS ? OR commit_sha = ?)
        """,
        (scoped_metric_id, result["measured_at"],
         result.get("commit_sha"), result.get("commit_sha")),
    ).fetchone()
    if duplicate:
        stat["skipped"] += 1
        return
    status = result.get("status")
    if status is None:
        status = db.derive_status(
            result.get("value_numeric"), db.active_target(conn, scoped_metric_id))
    conn.execute(
        """
        INSERT INTO results (scoped_metric_id, measured_at, commit_sha, commit_relevance,
                             value_numeric, value_text, status)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (scoped_metric_id, result["measured_at"], result.get("commit_sha"),
         result.get("commit_relevance"), result.get("value_numeric"),
         result.get("value_text"), status),
    )
    stat["inserted"] += 1


def _link_tag(conn, table: str, fk_column: str, fk_value: int, tag_name: str) -> None:
    tag_id = db.get_tag_id(conn, tag_name)
    if tag_id is None:
        raise SeedError(f"Unknown tag: {tag_name} (add it to the tags registry first)")
    conn.execute(
        f"INSERT OR IGNORE INTO {table} ({fk_column}, tag_id) VALUES (?, ?)",
        (fk_value, tag_id),
    )
