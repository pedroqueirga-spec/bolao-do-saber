import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://postgres@localhost:5432/bolao_test")
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("EMAIL_PROVIDER", "memory")
os.environ.setdefault("TURNSTILE_SECRET_KEY", "")
os.environ.setdefault("SECRET_KEY", "test-secret-key-0123456789-abcdefghijklmnop")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.integrations.flashscore.client import FlashscoreClient  # noqa: E402
from app.integrations.flashscore.replay import ReplayTransport  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="session")
def engine():
    url = os.environ["DATABASE_URL"]
    eng = create_engine(url)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "alembic"))
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def db(engine):
    """Sessão dentro de uma transação desfeita ao final do teste (commits viram savepoints)."""
    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False)
    yield session
    session.close()
    trans.rollback()
    conn.close()


@pytest.fixture
def replay():
    return ReplayTransport()


@pytest.fixture
def fs(db, replay):
    import httpx
    http = httpx.Client(base_url="http://flashscore.test", transport=replay)
    return FlashscoreClient(db=db, settings=get_settings(), http=http, sleep=lambda s: None)




@pytest.fixture(autouse=True)
def _clean_side_effects():
    from app.core import ratelimit
    from app.email.providers import MemoryProvider
    try:
        ratelimit.reset()
    except Exception:
        pass
    MemoryProvider.outbox.clear()
    yield


@pytest.fixture
def client(db):
    from fastapi.testclient import TestClient

    from app.db.session import get_db
    from app.main import app

    app.dependency_overrides[get_db] = lambda: db
    with TestClient(app, base_url="http://localhost:8080") as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def outbox(db):
    """Processa a fila de e-mails e devolve as mensagens 'enviadas'."""
    from app.email.providers import MemoryProvider
    from app.services.emails import flush_queue

    def _flush():
        flush_queue(db, sleep=lambda s: None)
        return MemoryProvider.outbox
    return _flush
