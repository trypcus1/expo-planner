import os
import tempfile
from pathlib import Path

import pytest

_TMP_DIR = tempfile.mkdtemp(prefix="expo_tests_")
_DB_FILE = Path(_TMP_DIR) / "test_expo.db"
os.environ["EXPO_DB_PATH"] = str(_DB_FILE)


@pytest.fixture(autouse=True)
def fresh_db():
    try:
        if _DB_FILE.exists():
            _DB_FILE.unlink()
    except OSError:
        pass
    yield
    try:
        if _DB_FILE.exists():
            _DB_FILE.unlink()
    except OSError:
        pass