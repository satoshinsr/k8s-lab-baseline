import copy
from pathlib import Path

import pytest

from lab_baseline.manifests import load_dir

MANIFESTS = Path(__file__).resolve().parent.parent / "manifests"


@pytest.fixture(scope="session")
def shipped():
    return load_dir(MANIFESTS)


@pytest.fixture
def objects(shipped):
    return copy.deepcopy(shipped)


@pytest.fixture
def find(objects):
    def _find(kind, name, namespace=None):
        for obj in objects:
            meta = obj["metadata"]
            if (obj["kind"], meta["name"], meta.get("namespace")) == (kind, name, namespace):
                return obj
        raise LookupError(f"{kind}/{namespace}/{name}")
    return _find
