"""init_schema is idempotent and creates every table in docs/DATA_MODEL.md."""
from tests.conftest import ALL_TABLES
from worker.db import init_schema


def test_init_schema_idempotent_and_complete(db):
    init_schema(db)  # the fixture already ran it once; a second run must not fail
    init_schema(db)
    with db.cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
        present = {r[0] for r in cur.fetchall()}
    assert set(ALL_TABLES) <= present, sorted(set(ALL_TABLES) - present)
