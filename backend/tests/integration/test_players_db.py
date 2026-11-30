"""Matching com os elencos REAIS importados (pg_trgm + rapidfuzz)."""
import pytest
from sqlalchemy import select

from app.db.models import Player, User
from app.services import catalog, players


@pytest.fixture
def squads(db, fs):
    catalog.seed_teams(db)
    catalog.import_squads(db, fs)
    return db


def ids(result):
    return [db_fs for db_fs in (c.id for c in result.suggestions)]


def fsid(db, pid):
    return db.get(Player, pid).flashscore_id


def test_typo_arrascaeta(squads):
    r = players.resolve(squads, "Arrascaetaa")
    assert r.status == "suggestions"
    assert fsid(squads, r.suggestions[0].id) == "foizdExt"
    assert r.suggestions[0].team == "Flamengo"


def test_hulk_and_full_name(squads):
    for text in ("Hulk", "hulk", "Givanildo Vieira de Sousa"):
        r = players.resolve(squads, text)
        assert r.status == "ok" and fsid(squads, r.player.id) == "lKBIrwVE", text


def test_pedro_is_incomplete(squads):
    r = players.resolve(squads, "Pedro")
    assert r.status == "suggestions"
    assert fsid(squads, r.suggestions[0].id) == "OnKwxa8P"  # Pedro (Flamengo) exato vem primeiro
    assert len({c.team for c in r.suggestions}) > 1


def test_gabriel_homonyms_real(squads):
    r = players.resolve(squads, "Gabriel")
    assert r.status == "suggestions" and len(r.suggestions) == 5
    assert all(c.team for c in r.suggestions)


def test_neymar_exact(squads):
    r = players.resolve(squads, "neymar")
    assert r.status == "ok" and r.player.team == "Santos"


def test_admin_alias_makes_match(squads):
    admin = User(display_name="Admin", email="adm@ex.com", password_hash="x", role="admin",
                 terms_accepted_at=players.func.now(), privacy_version="x")
    squads.add(admin)
    squads.flush()
    gabigol = squads.scalar(select(Player).where(Player.flashscore_id == "08kDzY6h"))
    assert players.resolve(squads, "Gabigol").player.id == gabigol.id  # apelido inicial do seed
    pedro = squads.scalar(select(Player).where(Player.flashscore_id == "OnKwxa8P"))
    players.add_alias(squads, admin, pedro.id, "Pedro do Flamengo")
    assert players.resolve(squads, "pedro do flamengo").player.id == pedro.id


def test_api_resolve_and_autocomplete(client, squads):
    r = client.post("/api/players/resolve", json={"text": "Arrascaetaa"}).json()
    assert r["status"] == "suggestions" and r["message"] == "Você quis dizer…?"
    assert r["suggestions"][0]["team"] == "Flamengo" and "position" in r["suggestions"][0]
    r = client.get("/api/players/autocomplete", params={"q": "arr"}).json()
    assert any(x["team"] == "Flamengo" for x in r["results"])
    assert client.get("/api/players/autocomplete", params={"q": "ar"}).json()["results"] == []
