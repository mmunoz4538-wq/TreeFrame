import pytest

from treeframe.config import Config
from treeframe.data.base import to_bars
from treeframe.data.synthetic import make


@pytest.fixture
def cfg():
    return Config()


@pytest.fixture(scope="session")
def fake_bars():
    return to_bars(make(sessions=12, seed=3))
