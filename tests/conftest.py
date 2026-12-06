import pytest

from app import db as dbm
from app.config import Settings
from app.providers.mock import ScriptedMockProvider
from app.tools import Ctx


@pytest.fixture
def settings():
    return Settings(db_path=":memory:", llm_provider="mock")


@pytest.fixture
def db():
    conn = dbm.connect(":memory:")
    dbm.init_schema(conn)
    dbm.seed_reference_data(conn)
    return conn


@pytest.fixture
def provider():
    return ScriptedMockProvider()


@pytest.fixture
def ctx(db, settings):
    from app import store
    cid = store.create_conversation(db, "email", "maya.chen@example.com", "t", "hello there")
    return Ctx(db=db, settings=settings, conv_id=cid, customer_email="maya.chen@example.com")
