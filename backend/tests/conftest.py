import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest

import db as dbmod


@pytest.fixture
def conn(tmp_path):
    c = dbmod.get_conn(tmp_path / "test.db")
    dbmod.init_db(c)
    yield c
    c.close()
