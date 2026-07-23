"""mdd — command line interface.

Running `python -m mdd` with no arguments defaults to `mdd report`
(and initializes the database first if needed).

Commands:
  init     Create <repo>/metrics/ with metrics_db.sqlite, config and default tags
  seed     Load a seed bundle JSON (metrics, scopes, targets...) idempotently
  record   Record one result for a scoped metric
  measure  Run a scoped metric's measure_command and record its output as a result
  report   Show latest value vs previous vs target for every scoped metric
  export   Dump all tables to timestamped CSVs under metrics/exports/
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__, db, exporting, recording, reporting, seeding
from .config import (
    RESOURCES_DIR,
    find_repo_root,
    load_config,
    metrics_dir,
    setup_logging,
    write_default_config,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mdd",
        description="Metric-Driven Development: local, verifiable quality metrics per repo.",
    )
    parser.add_argument("--version", action="version", version=f"mdd {__version__}")
    parser.add_argument(
        "--metrics-dir", type=Path, default=None,
        help="Path to the metrics folder (default: <repo-root>/metrics)",
    )
    sub = parser.add_subparsers(dest="command")

    p_init = sub.add_parser("init", help="Initialize metrics/ in the current repo")
    p_init.add_argument("--project", help="Project name stored in mdd.config.json")

    p_seed = sub.add_parser("seed", help="Load a seed bundle JSON (idempotent)")
    p_seed.add_argument("bundle", type=Path, help="Path to seed bundle .json")

    p_record = sub.add_parser("record", help="Record one measurement result")
    p_record.add_argument("--metric", required=True, help="Metric name")
    p_record.add_argument("--scope-type", required=True,
                          choices=["repository", "module", "file",
                                   "pipeline_step", "test_suite", "other"])
    p_record.add_argument("--scope-key", required=True)
    p_record.add_argument("--value", required=True,
                          help="Measured value (numeric or text)")
    p_record.add_argument("--commit", default=None,
                          help="Commit SHA (default: current git HEAD)")
    p_record.add_argument("--relevance", default=None,
                          help="Why this commit matters to this metric")

    p_measure = sub.add_parser(
        "measure", help="Run a scoped metric's measure_command and record the result")
    p_measure.add_argument("--metric", required=True)
    p_measure.add_argument("--scope-type", required=True,
                           choices=["repository", "module", "file",
                                    "pipeline_step", "test_suite", "other"])
    p_measure.add_argument("--scope-key", required=True)
    p_measure.add_argument("--commit", default=None)
    p_measure.add_argument("--relevance", default=None)

    sub.add_parser("report", help="Latest value vs previous vs target, per scoped metric")

    sub.add_parser("export", help="Export all tables to timestamped CSVs")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    metrics_path = args.metrics_dir or metrics_dir()

    if args.command is None:
        # Sensible default: make sure everything exists, then show the report.
        _cmd_init(metrics_path, project=None, quiet=True)
        return _cmd_report(metrics_path)

    if args.command == "init":
        return _cmd_init(metrics_path, project=args.project)

    if not (metrics_path / "metrics_db.sqlite").exists():
        print(f"No metrics database at {metrics_path}. Run `mdd init` first.",
              file=sys.stderr)
        return 2

    if args.command == "seed":
        return _cmd_seed(metrics_path, args.bundle)
    if args.command == "record":
        return _cmd_record(metrics_path, args)
    if args.command == "measure":
        return _cmd_measure(metrics_path, args)
    if args.command == "report":
        return _cmd_report(metrics_path)
    if args.command == "export":
        return _cmd_export(metrics_path)
    return 2


def _open(metrics_path: Path):
    config = load_config(metrics_path)
    setup_logging(config)
    conn = db.connect(config.db_path)
    db.migrate(conn)
    return config, conn


def _cmd_init(metrics_path: Path, project: str | None, quiet: bool = False) -> int:
    metrics_path.mkdir(parents=True, exist_ok=True)
    created_db = not (metrics_path / "metrics_db.sqlite").exists()
    db.init_db(metrics_path / "metrics_db.sqlite")

    if not (metrics_path / "mdd.config.json").exists():
        write_default_config(metrics_path, project)

    registry_path = metrics_path / "tags_registry.json"
    if not registry_path.exists():
        registry_path.write_text(
            (RESOURCES_DIR / "tags_registry.default.json").read_text(encoding="utf-8"),
            encoding="utf-8",
        )

    config, conn = _open(metrics_path)
    try:
        registry = json.loads(registry_path.read_text(encoding="utf-8"))
        seeding.load_seed_bundle(conn, {
            "schema_version": 1,
            "tags": registry["tags"],
            "metrics": [], "scopes": [], "scoped_metrics": [],
        })
    finally:
        conn.close()

    if not quiet:
        action = "created" if created_db else "already initialized"
        print(f"metrics/ {action} at {metrics_path}")
    return 0


def _cmd_seed(metrics_path: Path, bundle_path: Path) -> int:
    _, conn = _open(metrics_path)
    try:
        stats = seeding.load_seed_file(conn, bundle_path)
    except seeding.SeedError as exc:
        print(f"Seed error: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    for entity, stat in stats.items():
        if stat["inserted"] or stat["skipped"]:
            print(f"{entity}: {stat['inserted']} inserted, {stat['skipped']} already present")
    return 0


def _cmd_record(metrics_path: Path, args) -> int:
    config, conn = _open(metrics_path)
    try:
        commit = args.commit or recording.current_commit_sha(config.repo_root)
        outcome = recording.record_result(
            conn, args.metric, args.scope_type, args.scope_key,
            args.value, commit_sha=commit, commit_relevance=args.relevance,
        )
    except recording.RecordError as exc:
        print(f"Record error: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    status = f" status={outcome['status']}" if outcome["status"] else ""
    print(f"Recorded {args.metric} @ {args.scope_type}:{args.scope_key} "
          f"= {args.value}{status}")
    return 0


def _cmd_measure(metrics_path: Path, args) -> int:
    config, conn = _open(metrics_path)
    try:
        value = recording.run_measure_command(
            conn, args.metric, args.scope_type, args.scope_key, config.repo_root,
            timeout_seconds=config.measure_timeout_seconds,
        )
        commit = args.commit or recording.current_commit_sha(config.repo_root)
        outcome = recording.record_result(
            conn, args.metric, args.scope_type, args.scope_key,
            value, commit_sha=commit, commit_relevance=args.relevance,
        )
    except recording.RecordError as exc:
        print(f"Measure error: {exc}", file=sys.stderr)
        return 1
    finally:
        conn.close()
    status = f" status={outcome['status']}" if outcome["status"] else ""
    print(f"Measured {args.metric} @ {args.scope_type}:{args.scope_key} = {value}{status}")
    return 0


def _cmd_report(metrics_path: Path) -> int:
    _, conn = _open(metrics_path)
    try:
        rows = reporting.build_report(conn)
    finally:
        conn.close()
    print(reporting.format_report(rows))
    return 0


def _cmd_export(metrics_path: Path) -> int:
    config, conn = _open(metrics_path)
    try:
        out_dir = exporting.export_all(
            conn, config.exports_dir, config.export_timestamp_format)
    finally:
        conn.close()
    print(f"Exported CSVs to {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
