import pytest

from sxbench.adapters.mock import MockModel
from sxbench.generator import generate


@pytest.fixture(scope="session")
def docs():
    return generate(200, 7)


@pytest.fixture(scope="session")
def mock(docs):
    return MockModel.for_documents(docs)
