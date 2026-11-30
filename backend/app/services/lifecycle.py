"""Ciclo de vida das rodadas, executado pelo job `round_lifecycle` (a cada 5 min).

1. Rascunho: quando o calendário da próxima rodada está confirmado e faltam
   DRAFT_DAYS_BEFORE_FIRST_MATCH dias para o 1º jogo, gera e avisa o admin.
2. Lembrete: se não publicada a APPROVAL_REMINDER_HOURS_BEFORE horas do 1º jogo,
   e-mail ao admin. O sistema NUNCA publica sozinho.
3. Travamento: rodada publicada passa a `locked` quando todas as perguntas travam.
4. Fechamento/correção/envio: ver app.services.closing (etapa 6).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timeutil import fmt_local, now
from app.db.models import Match, MatchStatus, Question, QuestionStatus, Round, RoundStatus, Season
from app.services import generation
from app.services.emails import queue_admin
from app.services.review import publish_state

log = logging.getLogger("lifecycle")


def calendar_confirmed(db: Session, rnd: Round) -> bool:
    """Todos os jogos que contam na rodada têm data/hora definida."""
    ms = generation.round_candidate_matches(db, rnd)
    pending = db.scalar(select(Match).where(Match.original_round_id == rnd.id,
                                            Match.status == MatchStatus.scheduled, Match.kickoff_at.is_(None)))
    return len(ms) > 0 and all(m.kickoff_at for m in ms) and pending is None


def next_round_to_draft(db: Session, season: Season) -> Round | None:
    return db.scalar(select(Round).where(Round.season_id == season.id, Round.status == RoundStatus.scheduled,
                                         Round.first_kickoff > now(), Round.is_simulation.is_(False))
                     .order_by(Round.first_kickoff))


def maybe_generate_draft(db: Session, fs=None) -> Round | None:
    s = get_settings()
    season = db.scalar(select(Season).where(Season.active.is_(True)))
    if season is None:
        return None
    rnd = next_round_to_draft(db, season)
    if rnd is None or rnd.first_kickoff - now() > timedelta(days=s.draft_days_before_first_match):
        return None
    if not calendar_confirmed(db, rnd):
        log.info("Rodada %s: calendário ainda não confirmado", rnd.number)
        return None
    generation.generate_draft(db, rnd, fs=fs)
    return rnd


def maybe_remind(db: Session) -> list[Round]:
    s = get_settings()
    sent = []
    t = now()
    for rnd in db.scalars(select(Round).where(Round.status.in_([RoundStatus.in_review]),
                                              Round.reminder_sent_at.is_(None), Round.first_kickoff > t)):
        if rnd.first_kickoff - t <= timedelta(hours=s.approval_reminder_hours_before):
            st = publish_state(db, rnd)
            queue_admin(db, template="approval_reminder", dedupe_key=f"reminder:{rnd.id}", context={
                "round_number": rnd.number, "first_kickoff": fmt_local(rnd.first_kickoff),
                "approved": st["approved"], "needed": st["needed"],
                "link": f"{s.public_base_url}/admin/rodadas/{rnd.id}"})
            rnd.reminder_sent_at = t
            sent.append(rnd)
    return sent


def mark_locked(db: Session) -> int:
    n = 0
    for rnd in db.scalars(select(Round).where(Round.status == RoundStatus.published)):
        open_q = db.scalar(select(Question).where(Question.round_id == rnd.id,
                                                  Question.status == QuestionStatus.published,
                                                  Question.lock_at > now()))
        if open_q is None:
            rnd.status = RoundStatus.locked
            n += 1
    return n


def run_lifecycle(db: Session, fs=None) -> dict:
    if fs is None:
        from app.integrations.flashscore.client import FlashscoreClient
        fs = FlashscoreClient(db)
    out = {"draft": None, "reminders": 0, "locked": 0}
    drafted = maybe_generate_draft(db, fs)
    out["draft"] = drafted.number if drafted else None
    out["reminders"] = len(maybe_remind(db))
    out["locked"] = mark_locked(db)
    try:
        from app.services.closing import run_closing
    except ImportError:
        return out
    out.update(run_closing(db))
    return out
