# Metric-Driven Development (MDD)

A minimal, local-first way to keep **verifiable quality metrics** inside each repository:
every measurement is stored in a SQLite database committed to the repo, tied to a commit,
comparable over time, and exportable to CSV for BigQuery / Zoho / spreadsheets.

## What this is (and is not)

**Technical view.** MDD is a lightweight implementation of a *Measurement Information
Model* — the ISO/IEC 15939 term for "a structured database of metric definitions +
measurements". The methodology is not invented here: metric selection follows
**GQM** (Goal → Question → Metric) and quality domains align with **ISO/IEC 25010**
(the standard quality model: reliability, maintainability, performance...).
What IS ours is the thin tooling layer: scoped metrics as comparable time series,
commit relevance, versioned targets, and a reproducible `measure_command` per scoped
metric.

**Practical view.** Instead of "tests pass / tests fail", every project gets a small
ledger answering: *what do we measure, why, what was the number last week, what is it
now, and did this commit make it better or worse?* No server, no SaaS — just a SQLite
file and CSVs in the repo.

This is **not** a replacement for SonarQube/Codecov (those are metric *producers*;
MDD stores what they output — plus domain metrics they can't measure, like
"idempotency of the FTP ingestion step").

## Quickstart

```bash
# From the adopting repo's root, with this package installed or on PYTHONPATH:
python -m mdd init --project my-project      # creates metrics/ with db + config + tags
python -m mdd seed path/to/my.seed.json      # loads metric definitions, scopes, targets
python -m mdd measure --metric line_coverage --scope-type repository --scope-key my-project
python -m mdd record --metric p95_response_time --scope-type repository --scope-key my-project --value 320
python -m mdd report                          # latest vs previous vs target
python -m mdd export                          # timestamped CSVs under metrics/exports/
```

Running `python -m mdd` with no arguments initializes (if needed) and prints the report.

## Repository layout

```
mdd/                    Python package (CLI + library)
  resources/            canonical SQL schema, JSON Schemas, default tags
  measures.py           built-in cross-platform metric producers (coverage, radon...)
seeds/                  ready-to-use seed bundles (one per adopting project)
tests/                  automated tests for the package
docs/
  methodology.md        the conceptual model (GQM / ISO 15939 / entity rules)
  adoption-guide.md     step-by-step to adopt MDD in a project (incl. AI-agent rules)
  history/              original drafts that started this repo
metrics/                dogfooding: this repo measures itself with MDD
```

In each **adopting** repo, MDD creates and maintains:

```
<repo-root>/metrics/
├── metrics_db.sqlite       source of truth (committed)
├── mdd.config.json         readable settings (committed)
├── tags_registry.json      canonical tag vocabulary (committed)
├── logs/                   rotating CLI logs (gitignored)
└── exports/{timestamp}/    CSVs: tags, metrics, scopes, scopedMetrics, targets, results
```

## CLI reference

| Command | What it does |
|---|---|
| `mdd init [--project NAME]` | Create `metrics/` with the SQLite db, config and default tags. Idempotent. |
| `mdd seed BUNDLE.json` | Load metrics/scopes/targets from a seed bundle. Idempotent (natural keys). |
| `mdd record --metric M --scope-type T --scope-key K --value V [--commit SHA] [--relevance TEXT]` | Store one measurement. Status (ok/fail) is derived from the active target. Commit defaults to git HEAD. |
| `mdd measure --metric M --scope-type T --scope-key K` | Run that scoped metric's `measure_command`, take the last stdout line as the value, and record it. |
| `mdd report` | Per scoped metric: latest value, previous value, trend, target. |
| `mdd export` | Dump all tables to `metrics/exports/{timestamp}/*.csv`. |

All commands accept `--metrics-dir PATH` to override the default `<repo-root>/metrics`.

## Adopting in the GGTEQ projects

Ready-made seed bundles exist for the first three adopters:

- `seeds/ggteq-data-ingestion.seed.json` — coverage + idempotency + fetch reliability + rejected-rows rate
- `seeds/ggteq-data-pipeline.seed.json` — coverage + run success rate + step idempotency + data freshness
- `seeds/ggteq-quoter-app.seed.json` — coverage + quote-engine correctness/complexity + p95 response time

See [docs/adoption-guide.md](docs/adoption-guide.md) for the full walkthrough,
including the rule block to paste into each repo so AI agents keep the metrics alive.

## Development

```bash
pip install -e .[dev]
pytest             # run the test suite
```
