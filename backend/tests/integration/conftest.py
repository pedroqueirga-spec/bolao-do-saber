import pytest
from sqlalchemy import select

from app.db.models import Round, User
from app.services import catalog, sync, users
from app.services.templates_seed import seed_templates

ADMIN_PWD = "AdminForte#2026"


@pytest.fixture
def season_db(db, fs):
    """Temporada real (calendário + modelos), sem elencos (mais rápido)."""
    catalog.seed_teams(db)
    seed_templates(db)
    sync.sync_calendar(db, fs)
    return db


@pytest.fixture
def admin(db):
    return users.create_admin(db, email="admin@bolao.com", display_name="Dono do Bolão", password=ADMIN_PWD)


@pytest.fixture
def admin_client(client, admin):
    r = client.post("/api/auth/login", json={"email": admin.email, "password": ADMIN_PWD})
    assert r.status_code == 200
    return client


def make_player_user(db, name, email=None, verified=True):
    u = User(display_name=name, email=email or f"{name.lower().replace(' ', '')}@ex.com",
             password_hash=users.hash_password("Senha#Forte1"), terms_accepted_at=users.now(),
             privacy_version="x", email_verified_at=users.now() if verified else None)
    db.add(u)
    db.flush()
    return u


def round_n(db, n):
    return db.scalar(select(Round).where(Round.number == n))
