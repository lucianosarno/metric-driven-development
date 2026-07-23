import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent))

from mdd import cli  # noqa: E402


@pytest.fixture
def metrics_path(tmp_path):
    """Fresh initialized metrics dir in a temp folder."""
    path = tmp_path / "metrics"
    assert cli.main(["--metrics-dir", str(path), "init", "--project", "test-project"]) == 0
    return path


SAMPLE_BUNDLE = {
    "schema_version": 1,
    "metrics": [
        {
            "name": "line_coverage",
            "measure_unit": "%",
            "description": "Line coverage",
            "value_type": "numeric",
            "default_direction": "higher_is_better",
            "aggregation": "percentage",
            "quality_domain": "tests_coverage",
            "tag_names": ["pre_merge", "developers"],
        }
    ],
    "scopes": [
        {"scope_type": "repository", "scope_key": "sample-repo"}
    ],
    "scoped_metrics": [
        {
            "metric_name": "line_coverage",
            "scope_ref": {"scope_type": "repository", "scope_key": "sample-repo"},
            "measure_command": 'python -c "print(76.5)"',
        }
    ],
    "targets": [
        {
            "scoped_metric_ref": {
                "metric_name": "line_coverage",
                "scope_ref": {"scope_type": "repository", "scope_key": "sample-repo"},
            },
            "minimum": 70,
            "expected_direction": "higher_is_better",
            "explanation": "Baseline gate",
        }
    ],
}
