# Context
The general idea is having the next level of tests. Instead of only pass/fail, now we also have quality indexes demonstrating  how overall project quality is being affected by each change.
Whenever is possible/applicable we should try using metrics to demonstrate work effectiveness. This is particularly (but not only) applicable for automation runs or actions aiming continuous improvement.

For exemple:
- If we're talking about tests coverage, we can talk about line coverage, statements coverage, branch coverage... and so on
- If we're talking about test quality, stuff like ciclomatic complexity, test effort, maintainability index, defect density...
- And so on

# 'Verifiability' database
More than only using metrics, we should use them in a verifiable way. It means that we won't only throw numbers. We'll rather keep/create on each project a small database containing the tables:
```
-- metrics_db.sqlite — schema v1

PRAGMA foreign_keys = ON;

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
-- Metrics (definition / recipe — no scope)
-- ---------------------------------------------------------------------------
CREATE TABLE metrics (
  metric_id          INTEGER PRIMARY KEY,
  name               TEXT    NOT NULL,
  measure_unit       TEXT    NOT NULL,
  description        TEXT,
  measure_command    TEXT,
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
```
# Metrics specificity
Two results of a given same metric should be undoubtedly comparable. Example:
- Line coverage of file_a (or files a/b/c if it makes sense to measure them together) is ONE metric.
- Line coverage of file_b (or files b/d/f if it makes sense to measure them together) is ANOTHER metric
And so on, in such a way we can always/easily compare 'bananas against bananas' (rather than 'bananas against oranges').

# New vs existing metrics
When doing your work (like improving tests quality, for example) you should both use existing metrics in the database AND/OR introduce new ones.
Example (keeping alive the existing metrics):
- Last check resulted in cyclomatic complexity for file_a 15
- You changed anything in the project
- So cyclomatic complexity for file_a should be checked again
- So a new record created is in our .sqlite for direct comparison

Another example (introducing new metrics):
- Line coverage for file_a is already being covered for a while
- Now you've detected that we're not properly measuring branch coverage for file_b
- So you create new tests in the project for that
- So the database now contains a new metric to be measured
- So, if possible/reasonable, we should pick some previous commits (when branch coverage for file_b was potentially affected) 

# How to store
## Files format
The source of truth should be a .sqlite file. However, at the end of each update, you should also export it to CSV files in such a way they can be easily imported into big query, zoho analytics or any similar tool that we can use to analyze the information.

## File structure to save:
```
<repo-root>/metrics/
├── metrics_db.sqlite
└── exports/
    └── {timestamp}
        ├── metrics.csv
        ├── scopedMetrics.csv
        ├── scopedMetricsVsTags.csv
        ├── targets.csv
        ├── tags.csv
        └── results.csv
```

# Tag taxonomy
- Tags are CANONICAL enums stored in the Tags table (not free-form hashtags).
- Use snake_case. One tag = one quality domain or lifecycle context.
- Scope (file, module, pipeline step) belongs in the Metric name/ID, NOT in tags.
- Each metric may have 1–3 tags: typically 1 domain + 0–1 lifecycle + 0–1 audience.
- New tags require registry update (tags_registry.json) and must not duplicate an existing domain.
