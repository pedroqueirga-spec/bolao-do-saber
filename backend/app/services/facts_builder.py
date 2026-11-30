"""Monta RoundFacts a partir do banco."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.db.models import Match, MatchStatus, Player, Question, Round, RoundMatch
from app.domain.facts import EventFact, MatchFact, RoundFacts
from app.domain.templates import get_template
from app.domain.templates.base import Solution

FINAL = (MatchStatus.finished, MatchStatus.awarded)


def _fact(m: Match) -> MatchFact:
    played = m.status in FINAL and m.home_score is not None and m.away_score is not None
    return MatchFact(
        id=m.id, home_team_id=m.home_team_id, away_team_id=m.away_team_id,
        home_name=m.home_team.name, away_name=m.away_team.name, played=played,
        home_score=m.home_score, away_score=m.away_score,
        events=tuple(EventFact(kind=e.kind.value, side=e.side, player_id=e.player_id, minute=e.minute)
                     for e in m.events),
    )


def _names(db: Session, matches: list[Match]) -> dict[int, str]:
    ids = {e.player_id for m in matches for e in m.events if e.player_id}
    if not ids:
        return {}
    return {p.id: (p.full_name or p.name) + (f" ({p.team.name})" if p.team else "")
            for p in db.scalars(select(Player).where(Player.id.in_(ids)))}


def round_match_ids(db: Session, rnd: Round, include_excluded: bool = False) -> list[int]:
    stmt = select(RoundMatch.match_id).where(RoundMatch.round_id == rnd.id)
    if not include_excluded:
        stmt = stmt.where(RoundMatch.excluded_at.is_(None))
    return list(db.scalars(stmt))


def facts_for_matches(db: Session, match_ids: list[int]) -> RoundFacts:
    matches = db.scalars(select(Match).options(selectinload(Match.events))
                         .where(Match.id.in_(match_ids)).order_by(Match.kickoff_at)).unique().all()
    return RoundFacts(matches=tuple(_fact(m) for m in matches), player_names=_names(db, matches))


def facts_for_round(db: Session, rnd: Round) -> RoundFacts:
    return facts_for_matches(db, round_match_ids(db, rnd))


def solve_question(db: Session, q: Question, round_facts: RoundFacts | None = None) -> Solution:
    """Corrige uma pergunta. Perguntas de jogo específico usam os fatos desses
    jogos (onde quer que tenham sido disputados); as de rodada usam o conjunto
    da rodada (sem os jogos excluídos no fechamento)."""
    tpl = get_template(q.template_key)
    if tpl.scope == "match":
        facts = facts_for_matches(db, [m.id for m in q.matches])
    else:
        facts = round_facts if round_facts is not None else facts_for_round(db, q.round)
    return tpl.solve(q, facts, {})
