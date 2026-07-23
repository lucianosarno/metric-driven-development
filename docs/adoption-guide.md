# Adopting MDD in a project

Step-by-step for bringing a repository (e.g. `ggteq-data-ingestion`) into the
Metric-Driven Development workflow.

## Step 1 — Install the tooling

Until the package is published, the simplest options are:

```bash
# Option A: install straight from the repo folder
pip install <path-to>/metric-driven-development

# Option B: install in editable mode (best while MDD itself is evolving)
pip install -e <path-to>/metric-driven-development
```

This gives you both the `mdd` command and `python -m mdd`.

## Step 2 — Initialize the metrics folder

From the adopting repo's root:

```bash
mdd init --project ggteq-data-ingestion
```

Creates `metrics/` with the SQLite database, `mdd.config.json` (readable settings)
and `tags_registry.json` (tag vocabulary). All three are meant to be **committed**.

Add to the adopting repo's `.gitignore`:

```
metrics/logs/
```

## Step 3 — Seed the metric definitions

Use the ready-made bundle for your project (or copy `seeds/_starter.seed.json`
and adapt):

```bash
mdd seed <path-to>/metric-driven-development/seeds/ggteq-data-ingestion.seed.json
```

Seeding is idempotent: re-running it never duplicates entities, and changing a
target's bounds automatically closes the previous target (preserving gate history).

**Review the seed before loading.** Scope keys like `pipeline_step:fetch_sources`
are proposals — rename them to match your actual pipeline steps. The seed file is
the contract; the database follows it.

## Step 4 — Take the first measurements (baseline)

```bash
mdd measure --metric line_coverage --scope-type repository --scope-key ggteq-data-ingestion
mdd record --metric source_fetch_success_rate --scope-type pipeline_step --scope-key fetch_sources --value 98.3 --relevance "baseline"
mdd report
mdd export
```

- `measure` runs the scoped metric's stored `measure_command` and records the output.
- `record` is for values produced elsewhere (your pipeline's own telemetry, manual counts).
- The first record of each series is the **baseline** — later results are judged against it.

## Step 5 — Wire it into the routine

Minimum viable cadence:

- **Pre-merge / end of task:** re-measure the metrics affected by the change, with
  `--relevance` explaining why the commit matters to that metric.
- **After merge to develop:** `mdd export` so the CSVs stay in sync.
- **Optionally in CI:** a job that runs `mdd measure` for every scoped metric that has a
  `measure_command` and fails the build when `report` shows `FAIL` against a target.

## Step 6 — Teach the AI agents

Paste this rule into the adopting repo (e.g. `.cursor/rules/` or `AGENTS.md`), adjusting the project name:

```markdown
# Metric-driven development (MDD)

This repo keeps verifiable quality metrics in `metrics/metrics_db.sqlite` (tool: `mdd`).

On every task:
1. BEFORE working, run `python -m mdd report` and note the metrics relevant to what
   you will touch and their current values.
2. AFTER working, re-measure those metrics (`mdd measure` or `mdd record`), passing
   `--relevance` with a one-line explanation of why your change matters to the metric.
3. If your work exposes something measurable that has no metric yet, add it via a
   seed bundle and record a baseline.
4. Finish with `python -m mdd export` and commit `metrics/` together with your work.
5. Use the before/after comparison to decide whether the task needs more polish
   before being called done.
```

## Troubleshooting

| Symptom | Likely cause / fix |
|---|---|
| `No metrics database at .../metrics` | Run `mdd init` first (or pass `--metrics-dir`). |
| `No scoped metric for metric=... scope=...` | The seed wasn't loaded, or scope key differs. Check `mdd report` for existing series. |
| `Unknown tag: ...` | Add the tag to `metrics/tags_registry.json`, re-run `mdd init`, then seed again. |
| `measure_command failed` | Run that scoped metric's command manually from the repo root; the last stdout line must be the value. |
