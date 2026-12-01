import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="session")
def golden():
    path = ROOT / "backend/tests/fixtures/contracts-v1.json"
    return json.loads(path.read_text(encoding="utf-8"))
