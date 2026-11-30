from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from pantry_pit.api import app
from pantry_pit.documents import read_scenario


@pytest.fixture
def client():
    with TestClient(app) as session:
        yield session


@pytest.fixture
def case():
    return deepcopy(read_scenario("regular"))


@pytest.fixture
def exception_case():
    return deepcopy(read_scenario("exception"))


def value_at(document, path):
    for component in path.split("."):
        position = int(component) if isinstance(document, list) else component
        document = document[position]
    return document
