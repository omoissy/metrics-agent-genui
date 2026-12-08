"""Open the SLayer engine over the dbt marts."""

from __future__ import annotations

import shutil
import warnings
from pathlib import Path

from slayer.async_utils import run_sync
from slayer.core.models import DatasourceConfig
from slayer.core.warnings import SlayerStoredUpgradeNeededWarning
from slayer.engine.query_engine import SlayerQueryEngine
from slayer.storage.yaml_storage import YAMLStorage

from metrics_agent.paths import duckdb_path, repo_root, semantic_dir


def storage_dir() -> Path:
    return repo_root() / "var" / "slayer"


def prepare_storage() -> Path:
    """Copy the committed dataset YAML and point the datasource at this checkout's DuckDB file."""
    dest = storage_dir()
    if dest.exists():
        shutil.rmtree(dest)
    models = dest / "models" / "warehouse"
    models.mkdir(parents=True)
    for src in sorted(semantic_dir().glob("*.yaml")):
        shutil.copy(src, models / src.name)
    return dest


def connection_string() -> str:
    """DuckDB URL for the marts, opened read-only so no query can write to the warehouse."""
    return f"duckdb:///{duckdb_path()}?access_mode=read_only"


def open_engine() -> SlayerQueryEngine:
    warnings.filterwarnings("ignore", category=SlayerStoredUpgradeNeededWarning)
    dest = prepare_storage()
    storage = YAMLStorage(base_dir=str(dest))
    run_sync(
        storage.save_datasource(
            DatasourceConfig(
                name="warehouse",
                type="duckdb",
                connection_string=connection_string(),
                description="dbt marts for the metrics agent",
            )
        )
    )
    return SlayerQueryEngine(storage=storage)
