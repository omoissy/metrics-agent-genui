"""Build the dbt project into the local DuckDB file."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

from metrics_agent.paths import duckdb_path, warehouse_dir
from metrics_agent.seeds import write_seeds


def dbt_executable() -> str:
    candidate = Path(sys.executable).with_name("dbt")
    if candidate.exists():
        return str(candidate)
    found = shutil.which("dbt")
    if found:
        return found
    raise RuntimeError("dbt is not installed")


def build_warehouse() -> None:
    root = warehouse_dir()
    write_seeds(root / "seeds")
    env = _dbt_env()
    flags = ["--project-dir", str(root), "--profiles-dir", str(root)]
    subprocess.check_call([dbt_executable(), "seed", *flags, "--full-refresh"], env=env)
    subprocess.check_call([dbt_executable(), "run", *flags], env=env)


def run_dbt_tests() -> None:
    root = warehouse_dir()
    subprocess.check_call(
        [
            dbt_executable(),
            "test",
            "--project-dir",
            str(root),
            "--profiles-dir",
            str(root),
        ],
        env=_dbt_env(),
    )


def _dbt_env() -> dict[str, str]:
    env = os.environ.copy()
    env["WAREHOUSE_DUCKDB"] = str(duckdb_path())
    env["DBT_PROFILES_DIR"] = str(warehouse_dir())
    env.setdefault("DO_NOT_TRACK", "1")
    return env
