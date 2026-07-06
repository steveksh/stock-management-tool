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


from fastapi.testclient import TestClient


@pytest.fixture
def client(tmp_path):
    import main

    db_file = tmp_path / "api.db"

    def override_get_db():
        c = dbmod.get_conn(db_file)
        dbmod.init_db(c)
        try:
            yield c
        finally:
            c.close()

    main.app.dependency_overrides[main.get_db] = override_get_db
    with TestClient(main.app) as tc:
        yield tc
    main.app.dependency_overrides.clear()
