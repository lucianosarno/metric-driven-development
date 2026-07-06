# Entity rules
- `metrics` = reusable measurement definition (no scope).
- `scopes` = stable target identity (`scope_type` + `scope_key`).
- `scoped_metrics` = the only entity that receives `results` over time.
- `quality_domain` lives on `metrics` (required). Tags with `tag_category=domain` are optional/deprecated if duplicated.
- `default_direction` on `metrics`; `expected_direction` on `targets` overrides when set.
- `status` on `results` is derived from active target at `measured_at`.

# Tag taxonomy
- Tags are canonical enums in `tags` (snake_case).
- Categories: `lifecycle`, `audience` (and optionally `domain` only if not using `quality_domain` column).
- Scope never goes in tags; scope lives in `scopes.scope_key`.
- New tags require update to `metrics/registry/tags_registry.json` and must pass JSON Schema validation.