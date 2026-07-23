-- metrics_db.sqlite — schema v1
-- Canonical DDL for the MDD (Metric-Driven Development) measurement database.
-- This is an implementation of an ISO/IEC 15939 "Measurement Information Model"
-- kept locally in each adopting repository.

PRAGMA foreign_keys = ON;
PRAGMA user_version = 2;

-- ---------------------------------------------------------------------------
-- Tags (canonical vocabulary)
-- ---------------------------------------------------------------------------
CREATE TABLE tags (
  tag_id      INTEGER PRIMARY KEY,
  tag_name    TEXT    NOT NULL UNIQUE CHECK (tag_name GLOB '[a-z0-9_]*'),
  tag_category TEXT   NOT NULL CHECK (tag_category IN ('domain', 'lifecycle', 'audience')),
  description TEXT,
  status      TEXT    NOT NULL DEFAULT 'canonical'
                      CHECK (status IN ('canonical', 'proposed', 'deprecated'))
);

-- ---------------------------------------------------------------------------
-- Metrics (reusable definition — no scope or execution recipe)
-- ---------------------------------------------------------------------------
CREATE TABLE metrics (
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

CREATE TABLE metric_tags (
  metric_id INTEGER NOT NULL REFERENCES metrics(metric_id) ON DELETE CASCADE,
  tag_id    INTEGER NOT NULL REFERENCES tags(tag_id) ON DELETE RESTRICT,
  PRIMARY KEY (metric_id, tag_id)
);

-- ---------------------------------------------------------------------------
-- Scopes (measurement target identity)
-- ---------------------------------------------------------------------------
CREATE TABLE scopes (
  scope_id     INTEGER PRIMARY KEY,
  scope_type   TEXT    NOT NULL
                       CHECK (scope_type IN (
                         'repository', 'module', 'file', 'pipeline_step', 'test_suite', 'other'
                       )),
  scope_key    TEXT    NOT NULL,
  display_name TEXT,
  UNIQUE (scope_type, scope_key)
);

-- ---------------------------------------------------------------------------
-- Scoped metrics (metric applied to a scope — comparable time series)
-- ---------------------------------------------------------------------------
CREATE TABLE scoped_metrics (
  scoped_metric_id INTEGER PRIMARY KEY,
  metric_id        INTEGER NOT NULL REFERENCES metrics(metric_id) ON DELETE RESTRICT,
  scope_id         INTEGER NOT NULL REFERENCES scopes(scope_id) ON DELETE RESTRICT,
  display_name     TEXT,
  measure_command  TEXT,
  UNIQUE (metric_id, scope_id)
);

CREATE TABLE scoped_metric_tags (
  scoped_metric_id INTEGER NOT NULL REFERENCES scoped_metrics(scoped_metric_id) ON DELETE CASCADE,
  tag_id           INTEGER NOT NULL REFERENCES tags(tag_id) ON DELETE RESTRICT,
  PRIMARY KEY (scoped_metric_id, tag_id)
);

-- ---------------------------------------------------------------------------
-- Targets (thresholds per scoped metric; may change over time)
-- ---------------------------------------------------------------------------
CREATE TABLE targets (
  target_id          INTEGER PRIMARY KEY,
  scoped_metric_id   INTEGER NOT NULL REFERENCES scoped_metrics(scoped_metric_id) ON DELETE CASCADE,
  minimum            REAL,
  maximum            REAL,
  expected_direction TEXT
                     CHECK (expected_direction IS NULL OR expected_direction IN (
                       'higher_is_better', 'lower_is_better', 'in_range', 'neutral'
                     )),
  explanation        TEXT,
  target_source_url  TEXT,
  effective_from     TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now')),
  effective_to       TEXT,
  CHECK (
    minimum IS NOT NULL OR maximum IS NOT NULL
  )
);

CREATE UNIQUE INDEX idx_targets_active
  ON targets(scoped_metric_id)
  WHERE effective_to IS NULL;

-- ---------------------------------------------------------------------------
-- Results (measurements)
-- ---------------------------------------------------------------------------
CREATE TABLE results (
  result_id        INTEGER PRIMARY KEY,
  scoped_metric_id INTEGER NOT NULL REFERENCES scoped_metrics(scoped_metric_id) ON DELETE RESTRICT,
  measured_at      TEXT    NOT NULL,
  commit_sha       TEXT,
  commit_relevance TEXT,
  value_numeric    REAL,
  value_text       TEXT,
  status           TEXT    CHECK (status IS NULL OR status IN ('ok', 'warn', 'fail')),
  CHECK (value_numeric IS NOT NULL OR value_text IS NOT NULL)
);

CREATE INDEX idx_results_scoped_metric_time
  ON results(scoped_metric_id, measured_at DESC);
