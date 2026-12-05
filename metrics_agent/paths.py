"""Repository paths. The package is installed editable from this checkout."""

from pathlib import Path


def repo_root() -> Path:
    return Path(__file__).resolve().parents[1]


def warehouse_dir() -> Path:
    return repo_root() / "warehouse"


def duckdb_path() -> Path:
    return warehouse_dir() / "warehouse.duckdb"


def semantic_dir() -> Path:
    return repo_root() / "semantic" / "models" / "warehouse"


def eval_questions_path() -> Path:
    return repo_root() / "evals" / "questions.yaml"


def eval_results_path() -> Path:
    return repo_root() / "evals" / "results.json"


def web_dist() -> Path:
    return repo_root() / "web" / "dist"


def openui_prompt_path() -> Path:
    return repo_root() / "metrics_agent" / "openui_system_prompt.txt"
