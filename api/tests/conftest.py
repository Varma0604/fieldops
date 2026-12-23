import os
import tempfile

import pytest

tmp = tempfile.TemporaryDirectory()
# Tests never touch an operator database.
os.environ["DATABASE_URL"] = os.getenv(
    "TEST_DATABASE_URL", f"sqlite:///{tmp.name}/test.db"
)
for key in ["VIEWER_TOKEN", "OPERATOR_TOKEN", "FIELDOPS_MODE"]:
    os.environ.pop(key, None)
from app.core import initialize


@pytest.fixture(scope="session", autouse=True)
def bootstrap():
    initialize()
