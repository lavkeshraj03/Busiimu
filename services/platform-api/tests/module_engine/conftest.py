import copy

import pytest

from .helpers import document


@pytest.fixture
def example():
    return copy.deepcopy(document())
