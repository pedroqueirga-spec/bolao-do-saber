"""Busca de jogadores no banco (pg_trgm) + resolução (rapidfuzz)."""
from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AppError, NotFound
from app.db.models import Player, PlayerAlias, User
from app.domain import player_match
from app.domain.names import normalize
from app.domain.player_match import Candidate
from app.services.audit import audit
from app.services.catalog import refresh_player_search


def to_candidate(p: Player) -> Candidate:
    variants = tuple(v for v in (p.search_text or "").split(" | ") if v)
    display = p.full_name or p.name
    return Candidate(id=p.id, display=display, variants=variants, team=p.team.name if p.team else None,
                     position=p.position, photo_url=p.photo_url, active=p.active)


def candidates_for(db: Session, text: str, limit: int = 60) -> list[Candidate]:
    """Pré-filtro no Postgres: trigram (word_similarity) ou trecho; depois o
    rapidfuzz ordena. Inclui sempre os exatos."""
    q = normalize(text)
    if not q:
        return []
    stmt = (select(Player).options(selectinload(Player.aliases))
            .where(or_(func.word_similarity(q, Player.search_text) > 0.35,
                       Player.search_text.contains(q)))
            .order_by(func.word_similarity(q, Player.search_text).desc())
            .limit(limit))
    return [to_candidate(p) for p in db.scalars(stmt)]


def resolve(db: Session, text: str) -> player_match.MatchResult:
    return player_match.resolve(text, candidates_for(db, text))


def autocomplete(db: Session, text: str) -> list[Candidate]:
    return player_match.autocomplete(text, candidates_for(db, text))


def candidate_out(c: Candidate) -> dict:
    return {"id": c.id, "name": c.display, "team": c.team, "position": c.position,
            "photo_url": c.photo_url, "active": c.active}


def get_player(db: Session, player_id: int) -> Player:
    p = db.get(Player, player_id)
    if p is None:
        raise NotFound("Jogador não encontrado.")
    return p


def add_alias(db: Session, admin: User, player_id: int, alias: str) -> PlayerAlias:
    p = get_player(db, player_id)
    norm = normalize(alias)
    if len(norm) < 2:
        raise AppError("Apelido muito curto.")
    if any(a.alias_norm == norm for a in p.aliases):
        raise AppError("Esse apelido já está cadastrado para o jogador.")
    a = PlayerAlias(alias=alias.strip(), alias_norm=norm, created_by=admin.id)
    p.aliases.append(a)
    db.flush()
    refresh_player_search(p)
    audit(db, actor=admin, action="player.alias_added", entity="player", entity_id=p.id,
          after={"alias": alias})
    return a


def remove_alias(db: Session, admin: User, alias_id: int) -> None:
    a = db.get(PlayerAlias, alias_id)
    if a is None:
        raise NotFound("Apelido não encontrado.")
    p = a.player
    p.aliases.remove(a)
    db.flush()
    refresh_player_search(p)
    audit(db, actor=admin, action="player.alias_removed", entity="player", entity_id=p.id,
          before={"alias": a.alias})
