"""Built-in, cross-platform measure producers.

Usage (as a scoped metric's measure_command):
    python -m mdd.measures line_coverage
    python -m mdd.measures branch_coverage
    python -m mdd.measures test_count
    python -m mdd.measures avg_cyclomatic_complexity

Each producer prints ONE value on the last stdout line, which is exactly
what `mdd measure` consumes. They wrap common tools (pytest-cov, radon)
so seeds don't need OS-specific shell pipelines.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path


def line_coverage() -> str:
    return _coverage_percent(branch=False)


def branch_coverage() -> str:
    return _coverage_percent(branch=True)


def _coverage_percent(branch: bool) -> str:
    args = [sys.executable, "-m", "pytest", "--cov", "--cov-report=json", "-q"]
    if branch:
        args.insert(4, "--cov-branch")
    subprocess.run(args, capture_output=True, text=True)
    report_path = Path("coverage.json")
    if not report_path.exists():
        raise RuntimeError("coverage.json not produced; is pytest-cov installed?")
    data = json.loads(report_path.read_text(encoding="utf-8"))
    return f"{data['totals']['percent_covered']:.2f}"


def test_count() -> str:
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "--collect-only", "-q"],
        capture_output=True, text=True,
    )
    match = re.search(r"(\d+) tests? collected", completed.stdout)
    if not match:
        raise RuntimeError(f"Could not parse pytest collect output:\n{completed.stdout}")
    return match.group(1)


def avg_cyclomatic_complexity() -> str:
    completed = subprocess.run(
        [sys.executable, "-m", "radon", "cc", ".", "-s", "-a"],
        capture_output=True, text=True,
    )
    match = re.search(r"Average complexity: [A-F] \((\d+(?:\.\d+)?)\)", completed.stdout)
    if not match:
        raise RuntimeError(
            f"Could not parse radon output (is radon installed?):\n{completed.stdout}"
        )
    return match.group(1)


PRODUCERS = {
    "line_coverage": line_coverage,
    "branch_coverage": branch_coverage,
    "test_count": test_count,
    "avg_cyclomatic_complexity": avg_cyclomatic_complexity,
}


def main(argv: list[str] | None = None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if len(argv) != 1 or argv[0] not in PRODUCERS:
        print(f"Usage: python -m mdd.measures <{'|'.join(PRODUCERS)}>", file=sys.stderr)
        return 2
    try:
        print(PRODUCERS[argv[0]]())
    except RuntimeError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
