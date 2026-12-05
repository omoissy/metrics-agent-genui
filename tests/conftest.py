import pytest

from metrics_agent.semantic import open_engine
from metrics_agent.warehouse import build_warehouse


@pytest.fixture(scope="session")
def warehouse():
    build_warehouse()


@pytest.fixture()
def engine(warehouse):
    opened = open_engine()
    yield opened
    opened.close()
