"""Ações manuais do admin depois da publicação: anular pergunta, corrigir o
gabarito, corrigir o resultado de um jogo. Tudo com recálculo automático e log."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.timeutil import now
from app.db.models import (
    Match, MatchStatus, Question, QuestionMatch, QuestionStatus, Round, RoundMatch, RoundStatus, User,
)
from app.domain.templates import get_template
from app.services import postponed, scoring
from app.services.audit import audit

SCORED = (RoundStatus.closed, RoundStatus.results_sent)
GRADABLE = (QuestionStatus.graded, QuestionStatus.void, QuestionStatus.deferred)


def _rescore(db: Session, rounds: set[int]) -> None:
    for rid in rounds:
        rnd = db.get(Round, rid)
        if rnd and rnd.status in SCORED:
            scoring.recompute_round_scores(db, rnd)
            scoring.recompute_season_ranking(db, rnd.season, snapshot_round=rnd)


def void(db: Session, admin: User, q: Question, reason: str) -> Question:
    if q.status in (QuestionStatus.draft, QuestionStatus.approved, QuestionStatus.rejected):
        raise AppError("Só perguntas publicadas podem ser anuladas.")
    if not reason.strip():
        raise AppError("Informe o motivo da anulação.")
    postponed.void_question(db, q, admin, reason.strip())
    _rescore(db, {q.credited_round_id or q.round_id})
    return q


def override_answer(db: Session, admin: User, q: Question, correct: dict, display: str) -> Question:
    """Define manualmente a resposta certa (ex.: súmula errada no Flashscore)."""
    if q.status not in (QuestionStatus.published, *GRADABLE):
        raise AppError("A pergunta precisa estar publicada.")
    if q.lock_at and now() < q.lock_at:
        raise AppError("A pergunta ainda está aberta para respostas.")
    tpl = get_template(q.template_key)
    if "choices" in correct:
        for c in correct["choices"]:
            tpl.validate_answer(q, {"choice": c})
    elif "player_ids" in correct:
        if not correct["player_ids"]:
            raise AppError("Informe ao menos um jogador.")
    else:
        correct = tpl.validate_answer(q, correct)
    before = {"correct": q.correct_answer, "display": q.correct_display, "status": q.status.value}
    q.manual_override, q.correct_answer = True, correct
    q.correct_display = display.strip() or tpl.format_answer(q, correct, {})
    q.void_reason = None
    q.status = QuestionStatus.graded
    scoring.grade_question(db, q)
    audit(db, actor=admin, action="question.answer_overridden", entity="question", entity_id=q.id,
          before=before, after={"correct": correct, "display": q.correct_display})
    _rescore(db, {q.credited_round_id or q.round_id})
    return q


def correct_match_result(db: Session, admin: User, m: Match, home: int, away: int) -> list[int]:
    """Corrige o placar oficial de um jogo e recorrige o que depende dele."""
    if not (0 <= home <= 30 and 0 <= away <= 30):
        raise AppError("Placar inválido.")
    before = {"home": m.home_score, "away": m.away_score, "status": m.status.value}
    m.home_score, m.away_score = home, away
    m.status, m.manual_override = MatchStatus.finished, True
    m.finished_at = m.finished_at or now()
    m.stable_at = m.stable_at or now()
    audit(db, actor=admin, action="match.result_corrected", entity="match", entity_id=m.id,
          before=before, after={"home": home, "away": away},
          note="Eventos (autores de gol, cartões) continuam os do Flashscore; use 'corrigir gabarito' se preciso.")
    db.flush()
    affected: set[int] = set()
    # perguntas de jogo específico
    qs = set(db.scalars(select(Question).join(QuestionMatch).where(QuestionMatch.match_id == m.id)))
    # perguntas de rodada das rodadas cujo conjunto inclui o jogo
    round_ids = set(db.scalars(select(RoundMatch.round_id).where(RoundMatch.match_id == m.id,
                                                                 RoundMatch.excluded_at.is_(None))))
    qs |= set(db.scalars(select(Question).where(Question.round_id.in_(round_ids or [0]))))
    for q in qs:
        rnd = db.get(Round, q.credited_round_id or q.round_id)
        if q.status in (QuestionStatus.graded, QuestionStatus.void) and not q.manual_override \
                and rnd.status in SCORED:
            scoring.grade_question(db, q)
            affected.add(rnd.id)
    _rescore(db, affected)
    return sorted(affected)
