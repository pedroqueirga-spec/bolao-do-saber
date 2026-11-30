from sqlalchemy import func, select

from app.db.models import Player, Team
from app.integrations.flashscore.dto import SquadDTO, SquadPlayerDTO, TeamRef
from app.services import catalog


def test_seed_teams_idempotent(db):
    assert catalog.seed_teams(db) == 20
    assert catalog.seed_teams(db) == 0
    assert db.scalar(select(func.count()).select_from(Team)) == 20
    sp = db.scalar(select(Team).where(Team.flashscore_id == "QgP0oAUH"))
    assert sp.name == "São Paulo" and sp.flashscore_name == "Sao Paulo"


def test_seed_matches_standings(db, fs):
    catalog.seed_teams(db)
    assert catalog.check_teams_against_standings(db, fs) == []


def test_import_squads_and_aliases(db, fs):
    catalog.seed_teams(db)
    result = catalog.import_squads(db, fs)
    assert len(result) == 20
    n = db.scalar(select(func.count()).select_from(Player))
    assert 400 < n < 800  # 20 elencos reais (476 jogadores na gravação)
    hulk = db.scalar(select(Player).where(Player.flashscore_id == "lKBIrwVE"))
    assert hulk.team.name == "Fluminense" and hulk.short_name == "Hulk"
    assert "givanildo vieira de sousa" in hulk.search_text
    arr = db.scalar(select(Player).where(Player.flashscore_id == "foizdExt"))
    assert "arrascaeta" in arr.search_text


def test_player_leaving_squad_is_deactivated(db):
    catalog.seed_teams(db)
    team = db.scalar(select(Team).where(Team.flashscore_id == "2RABlYFn"))
    ref = TeamRef("2RABlYFn", "Vasco")
    a = SquadPlayerDTO("p-a", "Jogador A", None, "Atacante", 9, None)
    b = SquadPlayerDTO("p-b", "Jogador B", None, "Goleiro", 1, None)
    catalog.apply_squad(db, team, SquadDTO(ref, (a, b)))
    created, deactivated = catalog.apply_squad(db, team, SquadDTO(ref, (a,)))
    assert (created, deactivated) == (0, 1)
    assert db.scalar(select(Player).where(Player.flashscore_id == "p-b")).active is False
