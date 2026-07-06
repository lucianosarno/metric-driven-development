<repo-root>/metrics/
├── schema/
│   ├── metrics_db.v1.sql          ← DDL canônico
│   ├── tags_registry.schema.json
│   └── seed_bundle.schema.json
├── registry/
│   └── tags_registry.json         ← dados canônicos de tags
├── metrics_db.sqlite
└── exports/
    └── {timestamp}/
        ├── tags.csv
        ├── metrics.csv
        ├── metricTags.csv
        ├── scopes.csv
        ├── scopedMetrics.csv
        ├── scopedMetricTags.csv
        ├── targets.csv
        └── results.csv