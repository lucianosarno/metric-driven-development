import copy
import json
import sqlite3

from conftest import SAMPLE_BUNDLE

from mdd import db, seeding
from mdd.cli import main


def test_init_creates_db_config_and_tags(metrics_path):
    assert (metrics_path / "metrics_db.sqlite").exists()
    assert (metrics_path / "mdd.config.json").exists()
    assert (metrics_path / "tags_registry.json").exists()

    config = json.loads((metrics_path / "mdd.config.json").read_text(encoding="utf-8"))
    assert config["project"] == "test-project"

    conn = db.connect(metrics_path / "metrics_db.sqlite")
    tags = conn.execute("SELECT COUNT(*) FROM tags").fetchone()[0]
    conn.close()
    assert tags >= 5, "default tags registry should be loaded on init"


def test_init_is_idempotent(metrics_path):
    assert main(["--metrics-dir", str(metrics_path), "init"]) == 0
    conn = db.connect(metrics_path / "metrics_db.sqlite")
    tags_first = conn.execute("SELECT COUNT(*) FROM tags").fetchone()[0]
    conn.close()

    assert main(["--metrics-dir", str(metrics_path), "init"]) == 0
    conn = db.connect(metrics_path / "metrics_db.sqlite")
    tags_second = conn.execute("SELECT COUNT(*) FROM tags").fetchone()[0]
    conn.close()
    assert tags_first == tags_second


def test_seed_bundle_and_idempotency(metrics_path):
    conn = db.connect(metrics_path / "metrics_db.sqlite")
    stats1 = seeding.load_seed_bundle(conn, copy.deepcopy(SAMPLE_BUNDLE))
    assert stats1["metrics"]["inserted"] == 1
    assert stats1["scoped_metrics"]["inserted"] == 1
    assert stats1["targets"]["inserted"] == 1

    stats2 = seeding.load_seed_bundle(conn, copy.deepcopy(SAMPLE_BUNDLE))
    assert stats2["metrics"]["inserted"] == 0
    assert stats2["metrics"]["skipped"] == 1
    assert stats2["targets"]["inserted"] == 0, "same target bounds must not duplicate"
    conn.close()


def test_seed_new_target_closes_previous(metrics_path):
    conn = db.connect(metrics_path / "metrics_db.sqlite")
    seeding.load_seed_bundle(conn, copy.deepcopy(SAMPLE_BUNDLE))

    tightened = copy.deepcopy(SAMPLE_BUNDLE)
    tightened["targets"][0]["minimum"] = 80
    seeding.load_seed_bundle(conn, tightened)

    active = conn.execute(
        "SELECT minimum FROM targets WHERE effective_to IS NULL").fetchall()
    closed = conn.execute(
        "SELECT minimum FROM targets WHERE effective_to IS NOT NULL").fetchall()
    conn.close()
    assert len(active) == 1 and active[0][0] == 80
    assert len(closed) == 1 and closed[0][0] == 70


def test_seed_unknown_tag_fails(metrics_path):
    conn = db.connect(metrics_path / "metrics_db.sqlite")
    bad = copy.deepcopy(SAMPLE_BUNDLE)
    bad["metrics"][0]["tag_names"] = ["not_a_registered_tag"]
    try:
        seeding.load_seed_bundle(conn, bad)
        raised = False
    except seeding.SeedError:
        raised = True
    conn.close()
    assert raised


def test_seed_bundles_load(metrics_path, request):
    seeds_dir = request.config.rootpath / "seeds"
    conn = db.connect(metrics_path / "metrics_db.sqlite")
    for seed_file in sorted(seeds_dir.glob("*.seed.json")):
        stats = seeding.load_seed_file(conn, seed_file)
        assert stats["scoped_metrics"]["inserted"] > 0, seed_file.name
    conn.close()


def test_migration_moves_measure_command_to_scoped_metrics(tmp_path):
    db_path = tmp_path / "metrics_db.sqlite"
    raw = sqlite3.connect(db_path)
    raw.executescript(
        """
        PRAGMA user_version = 1;
        CREATE TABLE metrics (
          metric_id INTEGER PRIMARY KEY,
          name TEXT NOT NULL UNIQUE,
          measure_unit TEXT NOT NULL,
          description TEXT,
          measure_command TEXT,
          metric_source_url TEXT,
          value_type TEXT NOT NULL,
          default_direction TEXT NOT NULL,
          aggregation TEXT NOT NULL,
          quality_domain TEXT NOT NULL
        );
        CREATE TABLE scopes (
          scope_id INTEGER PRIMARY KEY,
          scope_type TEXT NOT NULL,
          scope_key TEXT NOT NULL,
          display_name TEXT,
          UNIQUE (scope_type, scope_key)
        );
        CREATE TABLE scoped_metrics (
          scoped_metric_id INTEGER PRIMARY KEY,
          metric_id INTEGER NOT NULL,
          scope_id INTEGER NOT NULL,
          display_name TEXT,
          UNIQUE (metric_id, scope_id)
        );
        INSERT INTO metrics
          (metric_id, name, measure_unit, measure_command, value_type,
           default_direction, aggregation, quality_domain)
        VALUES
          (1, 'line_coverage', '%', 'python -m mdd.measures line_coverage',
           'numeric', 'higher_is_better', 'percentage', 'tests_coverage');
        INSERT INTO scopes (scope_id, scope_type, scope_key)
        VALUES (1, 'module', 'mdd');
        INSERT INTO scoped_metrics (scoped_metric_id, metric_id, scope_id)
        VALUES (1, 1, 1);
        """
    )
    raw.close()

    conn = db.connect(db_path)
    db.migrate(conn)
    metric_columns = {
        row["name"] for row in conn.execute("PRAGMA table_info(metrics)")
    }
    scoped = conn.execute(
        "SELECT measure_command FROM scoped_metrics WHERE scoped_metric_id = 1"
    ).fetchone()
    version = db.schema_version(conn)
    conn.close()

    assert "measure_command" not in metric_columns
    assert scoped["measure_command"] == "python -m mdd.measures line_coverage"
    assert version == db.SCHEMA_VERSION
