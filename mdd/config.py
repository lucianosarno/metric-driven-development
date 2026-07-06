"""Configuration and path resolution for the mdd CLI.

All user-facing settings live in <metrics_dir>/mdd.config.json so behavior
can be tuned without touching code.
"""

from __future__ import annotations

import json
import logging
import logging.handlers
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_METRICS_DIRNAME = "metrics"
CONFIG_FILENAME = "mdd.config.json"
DB_FILENAME = "metrics_db.sqlite"
RESOURCES_DIR = Path(__file__).parent / "resources"

DEFAULT_CONFIG = {
    "schema_version": 1,
    "project": None,
    "export": {
        "timestamp_format": "%Y%m%dT%H%M%SZ",
    },
    "measure": {
        "timeout_seconds": 600,
    },
    "logging": {
        "level": "INFO",
        "max_bytes": 1_000_000,
        "backup_count": 3,
    },
}


def find_repo_root(start: Path | None = None) -> Path:
    """Walk upwards looking for a .git folder; fall back to cwd."""
    current = (start or Path.cwd()).resolve()
    for candidate in [current, *current.parents]:
        if (candidate / ".git").exists():
            return candidate
    return current


def metrics_dir(repo_root: Path | None = None) -> Path:
    return find_repo_root(repo_root) / DEFAULT_METRICS_DIRNAME


@dataclass
class Config:
    metrics_dir: Path
    project: str | None = None
    export_timestamp_format: str = "%Y%m%dT%H%M%SZ"
    measure_timeout_seconds: int = 600
    logging_level: str = "INFO"
    logging_max_bytes: int = 1_000_000
    logging_backup_count: int = 3
    raw: dict = field(default_factory=dict)

    @property
    def db_path(self) -> Path:
        return self.metrics_dir / DB_FILENAME

    @property
    def config_path(self) -> Path:
        return self.metrics_dir / CONFIG_FILENAME

    @property
    def exports_dir(self) -> Path:
        return self.metrics_dir / "exports"

    @property
    def logs_dir(self) -> Path:
        return self.metrics_dir / "logs"

    @property
    def repo_root(self) -> Path:
        return self.metrics_dir.parent


def load_config(metrics_path: Path) -> Config:
    """Load mdd.config.json from the metrics dir, applying defaults."""
    raw = dict(DEFAULT_CONFIG)
    config_file = metrics_path / CONFIG_FILENAME
    if config_file.exists():
        raw = _deep_merge(raw, json.loads(config_file.read_text(encoding="utf-8")))
    return Config(
        metrics_dir=metrics_path,
        project=raw.get("project"),
        export_timestamp_format=raw["export"]["timestamp_format"],
        measure_timeout_seconds=raw["measure"]["timeout_seconds"],
        logging_level=raw["logging"]["level"],
        logging_max_bytes=raw["logging"]["max_bytes"],
        logging_backup_count=raw["logging"]["backup_count"],
        raw=raw,
    )


def write_default_config(metrics_path: Path, project: str | None) -> Path:
    raw = dict(DEFAULT_CONFIG)
    raw["project"] = project
    config_file = metrics_path / CONFIG_FILENAME
    config_file.write_text(json.dumps(raw, indent=2) + "\n", encoding="utf-8")
    return config_file


def setup_logging(config: Config) -> logging.Logger:
    """Persistent rotating log at <metrics_dir>/logs/mdd.log."""
    config.logs_dir.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("mdd")
    logger.setLevel(config.logging_level)
    if not any(isinstance(h, logging.handlers.RotatingFileHandler) for h in logger.handlers):
        handler = logging.handlers.RotatingFileHandler(
            config.logs_dir / "mdd.log",
            maxBytes=config.logging_max_bytes,
            backupCount=config.logging_backup_count,
            encoding="utf-8",
        )
        handler.setFormatter(
            logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
        )
        logger.addHandler(handler)
    return logger


def _deep_merge(base: dict, override: dict) -> dict:
    merged = dict(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged
