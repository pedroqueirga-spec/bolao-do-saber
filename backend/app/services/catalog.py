"""Clubes, temporada e elencos: carga a partir do Flashscore."""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cli.seed_data import INITIAL_ALIASES, PT_BR_NAMES, TEAMS_2026
from app.core.config import get_settings
from app.db.models import Player, PlayerAlias, Season, Team
from app.domain.names import normalize, player_search_text
from app.integrations.flashscore.client import FlashscoreClient
from app.integrations.flashscore.dto import SquadDTO

log = logging.getLogger(__name__)


def seed_teams(db: Session) -> int:
    n = 0
    for fs_id, name, fs_name, short, slug in TEAMS_2026:
        team = db.scalar(select(Team).where(Team.flashscore_id == fs_id))
        if team is None:
            team = Team(flashscore_id=fs_id)
            db.add(team)
            n += 1
        team.name, team.flashscore_name, team.short_name, team.slug = name, fs_name, short, slug
        team.flashscore_link = f"https://www.flashscore.com/team/{slug}/{fs_id}/"
    db.flush()
    return n


def ensure_season(db: Session, fs: FlashscoreClient | None = None, year: int | None = None) -> Season:
    s = get_settings()
    season = db.scalar(select(Season).where(Season.active.is_(True)))
    if season is None:
        t = fs.tournament() if fs else None
        season = Season(year=year or (t.season_year if t else 2026), name="Campeonato Brasileiro Série A",
                        flashscore_link=s.flashscore_tournament_link,
                        flashscore_tournament_id=t.tournament_id if t else None,
                        flashscore_stage_id=t.stage_id if t else None, active=True)
        db.add(season)
        db.flush()
    return season


def upsert_team_from_ref(db: Session, ref) -> Team:
    team = db.scalar(select(Team).where(Team.flashscore_id == ref.flashscore_id))
    if team is None:
        slug = (ref.link or "").rstrip("/").split("/")[-2] if ref.link else ref.name.lower()
        team = Team(flashscore_id=ref.flashscore_id, name=PT_BR_NAMES.get(ref.name, ref.name),
                    flashscore_name=ref.name, short_name=ref.short_name, slug=slug,
                    flashscore_link=ref.link)
        db.add(team)
        log.warning("clube novo criado a partir do Flashscore: %s", ref.name)
    if ref.logo_url and not team.logo_url:
        team.logo_url = ref.logo_url
    if ref.short_name and not team.short_name:
        team.short_name = ref.short_name
    db.flush()
    return team


def check_teams_against_standings(db: Session, fs: FlashscoreClient) -> list[str]:
    """Devolve avisos se a lista de clubes do seed diverge da classificação."""
    rows = fs.standings()
    ids = {r.team.flashscore_id for r in rows}
    known = {t.flashscore_id for t in db.scalars(select(Team))}
    warnings = []
    for r in rows:
        if r.team.flashscore_id not in known:
            warnings.append(f"Clube na classificação e fora do seed: {r.team.name}")
            upsert_team_from_ref(db, r.team)
    for fs_id, name, *_ in TEAMS_2026:
        if fs_id not in ids:
            warnings.append(f"Clube do seed fora da classificação: {name}")
    return warnings


def refresh_player_search(player: Player) -> None:
    player.search_text = player_search_text(
        [player.name, player.full_name, player.short_name] + [a.alias for a in player.aliases]
    )


def apply_squad(db: Session, team: Team, squad: SquadDTO) -> tuple[int, int]:
    """Atualiza o elenco de um clube. Jogadores que saíram ficam inativos
    (as respostas antigas continuam apontando para o mesmo ID)."""
    created = 0
    seen = set()
    for p in squad.players:
        seen.add(p.flashscore_id)
        player = db.scalar(select(Player).where(Player.flashscore_id == p.flashscore_id))
        if player is None:
            player = Player(flashscore_id=p.flashscore_id, name=p.name)
            db.add(player)
            created += 1
        player.name = p.name
        if p.known_name:
            player.short_name = p.known_name.title()
        player.team_id = team.id
        player.position = p.position or player.position
        player.shirt_number = p.shirt_number
        player.photo_url = p.photo_url or player.photo_url
        player.active = True
        db.flush()
        refresh_player_search(player)
    deactivated = 0
    for player in db.scalars(select(Player).where(Player.team_id == team.id, Player.active.is_(True))):
        if player.flashscore_id not in seen:
            player.active = False
            deactivated += 1
    db.flush()
    return created, deactivated


def seed_initial_aliases(db: Session) -> None:
    for fs_id, aliases in INITIAL_ALIASES.items():
        player = db.scalar(select(Player).where(Player.flashscore_id == fs_id))
        if not player:
            continue
        existing = {a.alias_norm for a in player.aliases}
        for a in aliases:
            if normalize(a) not in existing:
                player.aliases.append(PlayerAlias(alias=a, alias_norm=normalize(a)))
        db.flush()
        refresh_player_search(player)
    db.flush()


def import_squads(db: Session, fs: FlashscoreClient, force: bool = False) -> dict[str, tuple[int, int]]:
    out = {}
    for team in db.scalars(select(Team).order_by(Team.name)):
        if not team.flashscore_link:
            continue
        try:
            squad = fs.squad(team.flashscore_link, force=force)
        except Exception as exc:  # um clube com falha não interrompe os demais
            log.error("falha ao importar elenco de %s: %s", team.name, exc)
            continue
        if squad.team.logo_url and not team.logo_url:
            team.logo_url = squad.team.logo_url
        out[team.name] = apply_squad(db, team, squad)
    seed_initial_aliases(db)
    return out
