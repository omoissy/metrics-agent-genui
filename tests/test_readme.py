"""The README names the versions the project pins, so it cannot drift from pyproject.toml."""

import re
import tomllib

from metrics_agent.paths import repo_root

PINNED = ("motley-slayer", "dbt-duckdb")


def _pins() -> dict[str, str]:
    project = tomllib.loads((repo_root() / "pyproject.toml").read_text())["project"]
    pins = {}
    for requirement in project["dependencies"]:
        name, sep, version = requirement.partition("==")
        if sep:
            pins[name.strip()] = version.strip()
    return pins


def test_readme_names_the_pinned_versions() -> None:
    readme = (repo_root() / "README.md").read_text()
    pins = _pins()
    for name in PINNED:
        assert name in pins, f"{name} is no longer pinned in pyproject.toml"
        named = re.findall(rf"\b{re.escape(name)} (\d+(?:\.\d+)+)", readme)
        assert named, f"README.md does not name a {name} version"
        assert set(named) == {pins[name]}, f"README.md names {name} {named}, pin is {pins[name]}"
