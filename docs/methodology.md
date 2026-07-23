# MDD methodology

This document explains the conceptual model. For the "how do I install it" part,
see [adoption-guide.md](adoption-guide.md).

## 1. Standing on existing standards

**Technical view.** We deliberately reuse three established bodies of work instead of
inventing a methodology:

| Standard | What it gives us | Where it shows up in MDD |
|---|---|---|
| **GQM** (Goal–Question–Metric) | A discipline for *choosing* metrics: start from a goal, derive questions, only then define metrics | The checklist below; `description` and `explanation` fields |
| **ISO/IEC 15939** (measurement process) | The *Measurement Information Model*: definitions separated from measurements, comparability, link to decisions | The whole SQLite schema (`metrics` vs `results`) |
| **ISO/IEC 25010** (quality model) | A vocabulary of quality characteristics | The `quality_domain` enum (`reliability`, `maintainability`, `performance`...) |

**Practical view.** When someone asks "why these tables, why these fields?" the answer
is: this is the standard way measurement programs have been structured since the 90s.
We only wrote the thin tooling, not the philosophy.

## 2. Choosing a metric (GQM checklist)

Before adding a metric, answer:

1. **Goal** — what outcome do we care about? (e.g. "ingestion reruns must be safe")
2. **Question** — what would tell us if we're achieving it? ("does rerunning change the final state?")
3. **Metric** — what number answers the question? (`ingestion_idempotency_rate`, % of rerun scenarios passing)

If you can't fill the three lines, the metric is probably noise. If nobody would change
a decision based on the number, don't add it.

## 3. The entity model

```
tags ──────────┐
metrics ───────┤            (definition: WHAT the number means — no scope)
scopes ────────┤            (identity: WHERE it is measured)
scoped_metrics ┤            (metric × scope + HOW to measure = ONE comparable time series)
targets ───────┤            (thresholds per scoped metric, versioned over time)
results ───────┘            (measurements: value + timestamp + commit)
```

**Technical rules:**

- `metrics` = reusable measurement definition (unit, direction, quality domain). Never
  contains a scope or command.
- `scopes` = stable target identity (`scope_type` + `scope_key`): a repository, module,
  file, pipeline step or test suite.
- `scoped_metrics` = the ONLY entity that accumulates `results`. Two results are
  comparable if and only if they belong to the same scoped metric. The scoped metric
  owns the `measure_command`, because the command must match that exact scope.
- `targets` are versioned: closing a target (`effective_to`) and opening a new one
  preserves the history of *what the quality gate was at each point in time*.
- `results.status` (ok/warn/fail) is derived from the target active at `measured_at`.
- `commit_relevance` records *why this commit matters to this metric* — the link
  between a change and a measurement.

**Practical rule ("bananas vs bananas"):** "line coverage of file A" and "line coverage
of file B" are DIFFERENT series. You never average them accidentally, and you can always
answer "did file A get better?" with a direct query.

## 4. Tag taxonomy

- Tags are a canonical vocabulary stored in `tags_registry.json` (snake_case), not free-form hashtags.
- Categories: `lifecycle` (when it's measured: `pre_merge`, `nightly`, `release`...) and
  `audience` (who consumes it: `developers`, `maintainers`, `stakeholders`).
- The quality *domain* lives in the `quality_domain` column of `metrics`, NOT in tags.
- Scope never goes in tags; scope lives in `scopes.scope_key`.
- New tags require editing `metrics/tags_registry.json` and re-running `mdd init`
  (which loads the registry idempotently).

## 5. Keeping metrics alive (new vs existing)

Whenever a change may affect a metric:

1. **Re-measure existing series.** If cyclomatic complexity of module X was tracked and
   you touched module X, record a new result (`mdd measure` or `mdd record`) with the
   commit SHA and a short `--relevance` note.
2. **Introduce missing series.** If you notice something worth measuring that has no
   metric yet (e.g. branch coverage of a critical file), add it via a seed bundle,
   and — when cheap — backfill a few past commits so the series starts with history.
3. **Export after updating.** `mdd export` at the end of a working session, so the CSVs
   in `metrics/exports/` always mirror the SQLite state.

## 6. What stays out of scope (on purpose)

- **Static analysis engines** — use pytest-cov, radon, SonarQube etc. as *producers*;
  MDD only stores their outputs with the metadata they don't keep.
- **Dashboards** — the CSV exports feed BigQuery/Zoho/Grafana; MDD only ships a
  plain-text `report`.
- **Cross-repo aggregation** — each repo owns its `metrics/`; aggregate downstream
  in the analytics tool.
