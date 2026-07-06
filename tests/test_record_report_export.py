import copy
import csv

from conftest import SAMPLE_BUNDLE

from mdd import db, exporting, recording, reporting, seeding
from mdd.cli import main


def seeded_conn(metrics_path):
    conn = db.connect(metrics_path / "metrics_db.sqlite")
    seeding.load_seed_bundle(conn, copy.deepcopy(SAMPLE_BUNDLE))
    return conn


def test_record_derives_status_from_target(metrics_path):
    conn = seeded_conn(metrics_path)
    below = recording.record_result(
        conn, "line_coverage", "repository", "sample-repo", 55.0)
    above = recording.record_result(
        conn, "line_coverage", "repository", "sample-repo", 91.5)
    conn.close()
    assert below["status"] == "fail"
    assert above["status"] == "ok"


def test_record_unknown_scoped_metric_raises(metrics_path):
    conn = seeded_conn(metrics_path)
    try:
        recording.record_result(conn, "line_coverage", "repository", "nope", 10)
        raised = False
    except recording.RecordError:
        raised = True
    conn.close()
    assert raised


def test_report_shows_trend(metrics_path):
    conn = seeded_conn(metrics_path)
    recording.record_result(
        conn, "line_coverage", "repository", "sample-repo", 71,
        measured_at="2026-07-01T00:00:00Z")
    recording.record_result(
        conn, "line_coverage", "repository", "sample-repo", 74,
        measured_at="2026-07-02T00:00:00Z")
    rows = reporting.build_report(conn)
    conn.close()

    assert len(rows) == 1
    assert rows[0]["latest_value"] == 74
    assert rows[0]["previous_value"] == 71
    assert rows[0]["trend"] == "improving"
    text = reporting.format_report(rows)
    assert "line_coverage" in text and "improving" in text


def test_export_writes_all_csvs(metrics_path):
    conn = seeded_conn(metrics_path)
    recording.record_result(conn, "line_coverage", "repository", "sample-repo", 80)
    out_dir = exporting.export_all(conn, metrics_path / "exports")
    conn.close()

    names = sorted(f.name for f in out_dir.glob("*.csv"))
    assert names == sorted(f"{n}.csv" for n in exporting.EXPORT_QUERIES)

    with (out_dir / "results.csv").open(encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == 1
    assert rows[0]["metric_name"] == "line_coverage"
    assert rows[0]["scope_key"] == "sample-repo"


def test_cli_record_and_report_roundtrip(metrics_path, capsys):
    conn = seeded_conn(metrics_path)
    conn.close()
    assert main([
        "--metrics-dir", str(metrics_path), "record",
        "--metric", "line_coverage",
        "--scope-type", "repository", "--scope-key", "sample-repo",
        "--value", "88", "--relevance", "test roundtrip",
    ]) == 0
    assert main(["--metrics-dir", str(metrics_path), "report"]) == 0
    output = capsys.readouterr().out
    assert "88" in output and "OK" in output


def test_cli_default_run_initializes_and_reports(tmp_path, capsys):
    path = tmp_path / "metrics"
    assert main(["--metrics-dir", str(path)]) == 0
    assert (path / "metrics_db.sqlite").exists()
    assert "No scoped metrics" in capsys.readouterr().out


def test_measure_command_runs_and_records(metrics_path):
    conn = seeded_conn(metrics_path)
    conn.execute(
        "UPDATE metrics SET measure_command = ? WHERE name = 'line_coverage'",
        ('python -c "print(76.5)"',),
    )
    conn.commit()
    value = recording.run_measure_command(conn, "line_coverage", metrics_path.parent)
    outcome = recording.record_result(
        conn, "line_coverage", "repository", "sample-repo", value)
    conn.close()
    assert value == "76.5"
    assert outcome["status"] == "ok"
