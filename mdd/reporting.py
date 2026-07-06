"""Human-readable status report: latest result vs previous vs target."""

from __future__ import annotations

import sqlite3


def build_report(conn: sqlite3.Connection) -> list[dict]:
    """One row per scoped metric with the last two results and the active target."""
    scoped = conn.execute(
        """
        SELECT sm.scoped_metric_id, m.name AS metric_name, m.measure_unit,
               m.default_direction, s.scope_type, s.scope_key
        FROM scoped_metrics sm
        JOIN metrics m ON m.metric_id = sm.metric_id
        JOIN scopes s ON s.scope_id = sm.scope_id
        ORDER BY m.name, s.scope_type, s.scope_key
        """
    ).fetchall()

    report = []
    for row in scoped:
        results = conn.execute(
            """
            SELECT measured_at, value_numeric, value_text, status, commit_sha
            FROM results WHERE scoped_metric_id = ?
            ORDER BY measured_at DESC LIMIT 2
            """,
            (row["scoped_metric_id"],),
        ).fetchall()
        target = conn.execute(
            """
            SELECT minimum, maximum FROM targets
            WHERE scoped_metric_id = ? AND effective_to IS NULL
            """,
            (row["scoped_metric_id"],),
        ).fetchone()

        latest = results[0] if results else None
        previous = results[1] if len(results) > 1 else None
        trend = None
        if (latest and previous
                and latest["value_numeric"] is not None
                and previous["value_numeric"] is not None):
            delta = latest["value_numeric"] - previous["value_numeric"]
            if delta == 0:
                trend = "stable"
            elif row["default_direction"] == "lower_is_better":
                trend = "improving" if delta < 0 else "worsening"
            else:
                trend = "improving" if delta > 0 else "worsening"

        report.append({
            "metric": row["metric_name"],
            "scope": f"{row['scope_type']}:{row['scope_key']}",
            "unit": row["measure_unit"],
            "latest_value": _value_of(latest),
            "latest_at": latest["measured_at"] if latest else None,
            "latest_status": latest["status"] if latest else None,
            "previous_value": _value_of(previous),
            "trend": trend,
            "target_min": target["minimum"] if target else None,
            "target_max": target["maximum"] if target else None,
        })
    return report


def format_report(rows: list[dict]) -> str:
    if not rows:
        return "No scoped metrics defined yet. Run `mdd seed <bundle.json>` first."
    lines = []
    for row in rows:
        target = ""
        if row["target_min"] is not None or row["target_max"] is not None:
            target = f" | target [{_fmt(row['target_min'])}..{_fmt(row['target_max'])}]"
        status = f" [{row['latest_status'].upper()}]" if row["latest_status"] else ""
        trend = f" ({row['trend']})" if row["trend"] else ""
        if row["latest_value"] is None:
            value_part = "no results yet"
        else:
            value_part = f"{row['latest_value']} {row['unit']} @ {row['latest_at']}"
        lines.append(
            f"- {row['metric']} @ {row['scope']}: {value_part}{status}{trend}{target}"
        )
    return "\n".join(lines)


def _value_of(result) -> float | str | None:
    if result is None:
        return None
    return result["value_numeric"] if result["value_numeric"] is not None else result["value_text"]


def _fmt(value) -> str:
    return "" if value is None else f"{value:g}"
