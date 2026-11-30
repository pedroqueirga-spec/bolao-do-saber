"""Fechamento da rodada, correção, pontuação e envio dos resultados (seção 9).

Uma rodada fecha quando cada jogo do seu conjunto está:
- encerrado E estável (reconferido 2h após o apito final, ou corrigido pelo admin), ou
- fora da rodada (adiado/cancelado/abandonado, ou remarcado para outra rodada).
Os jogos fora da rodada são excluídos dos fatos e suas perguntas específicas
ficam pendentes (ver postponed.py).
"""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.timeutil import now
from app.db.models import (
    Answer, Match, MatchStatus, Question, QuestionStatus, Round, RoundMatch, RoundScore, RoundStatus,
    Season, User,
)
from app.domain.templates import get_template
from app.services import postponed, scoring
from app.services.audit import audit
from app.services.emails import queue_admin, queue_email
from app.services.facts_builder import facts_for_round
from app.services.presenters import player_names

log = logging.getLogger("closing")
FINAL = (MatchStatus.finished, MatchStatus.awarded)
UNPLAYED = (MatchStatus.postponed, MatchStatus.cancelled, MatchStatus.abandoned, MatchStatus.interrupted)
OPEN_ROUND = (RoundStatus.published, RoundStatus.locked, RoundStatus.closing)


def _done(m: Match) -> bool:
    return m.status in FINAL and (m.stable_at is not None or m.manual_override)


def _gone(m: Match, rnd: Round) -> bool:
    return m.status not in FINAL and (m.status in UNPLAYED or m.effective_round_id != rnd.id)


def set_matches(db: Session, rnd: Round) -> list[Match]:
    return list(db.scalars(select(Match).join(RoundMatch, RoundMatch.match_id == Match.id)
                           .where(RoundMatch.round_id == rnd.id, RoundMatch.excluded_at.is_(None))))


def closing_state(db: Session, rnd: Round) -> dict:
    ms = set_matches(db, rnd)
    done = [m for m in ms if _done(m)]
    gone = [m for m in ms if _gone(m, rnd)]
    waiting = [m for m in ms if m not in done and m not in gone]
    return {"matches": ms, "done": done, "gone": gone, "waiting": waiting,
            "ready": bool(ms) and not waiting and bool(done)}


def close_round(db: Session, rnd: Round) -> None:
    st = closing_state(db, rnd)
    if not st["ready"]:
        raise AppError("A rodada ainda tem jogos em andamento ou aguardando a reconferência.")
    for m in st["gone"]:
        reason = {MatchStatus.postponed: "adiado", MatchStatus.cancelled: "cancelado",
                  MatchStatus.abandoned: "abandonado", MatchStatus.interrupted: "interrompido"}.get(
            m.status, "remarcado para outra rodada")
        postponed.exclude_from_round(db, rnd, m, f"Jogo {reason}")
    facts = facts_for_round(db, rnd)
    for q in db.scalars(select(Question).where(Question.round_id == rnd.id,
                                               Question.status == QuestionStatus.published)):
        scoring.grade_question(db, q, facts)
    rnd.status, rnd.closed_at = RoundStatus.closed, now()
    db.flush()
    _rescore(db, rnd)
    last = db.scalar(select(func.max(Round.number)).where(Round.season_id == rnd.season_id))
    if rnd.number == last:
        postponed.void_orphans_at_season_end(db, rnd)
        _rescore(db, rnd)
    audit(db, actor=None, action="round.closed", entity="round", entity_id=rnd.id,
          after={"excluded": [m.label for m in st["gone"]]})
    send_review_summary(db, rnd)


def _rescore(db: Session, rnd: Round) -> None:
    scoring.recompute_round_scores(db, rnd)
    scoring.recompute_season_ranking(db, rnd.season, snapshot_round=rnd)


def grade_ready_deferred(db: Session) -> list[Question]:
    """Pendentes cujo jogo já foi disputado e está estável: corrige e credita na rodada B."""
    graded = []
    touched: dict[int, Round] = {}
    for q in db.scalars(select(Question).where(Question.status == QuestionStatus.deferred,
                                               Question.credited_round_id.is_not(None))):
        if not q.matches or not all(_done(m) for m in q.matches):
            continue
        if scoring.grade_question(db, q) == "graded":
            graded.append(q)
            target = db.get(Round, q.credited_round_id)
            touched[target.id] = target
    for target in touched.values():
        if target.status in (RoundStatus.closed, RoundStatus.results_sent):
            # rodada B já corrigida: recalcula e pede nova confirmação de envio (complemento)
            _rescore(db, target)
            if target.status == RoundStatus.results_sent:
                target.status = RoundStatus.closed
                target.results_version += 1
            send_review_summary(db, target, note="Perguntas pendentes de rodadas anteriores foram corrigidas.")
        elif target.status in (RoundStatus.scheduled, RoundStatus.in_review) and target.first_kickoff \
                and target.first_kickoff < now():
            # rodada B não teve perguntas publicadas: os pontos entram mesmo assim
            target.status, target.closed_at = RoundStatus.closed, now()
            _rescore(db, target)
            send_review_summary(db, target, note="Rodada sem perguntas próprias publicadas; "
                                                 "contém apenas pendentes de rodadas anteriores.")
    return graded


def run_closing(db: Session) -> dict:
    s = get_settings()
    closed, sent = [], []
    grade_ready_deferred(db)
    for rnd in db.scalars(select(Round).where(Round.status.in_(OPEN_ROUND)).order_by(Round.number)):
        st = closing_state(db, rnd)
        if st["ready"]:
            close_round(db, rnd)
            closed.append(rnd.number)
        elif rnd.status != RoundStatus.closing and st["matches"] and all(
                m.status in FINAL or m in st["gone"] for m in st["matches"]):
            rnd.status = RoundStatus.closing  # só falta a reconferência
    if s.results_auto_send_hours > 0:
        limit = now() - timedelta(hours=s.results_auto_send_hours)
        for rnd in db.scalars(select(Round).where(Round.status == RoundStatus.closed, Round.closed_at <= limit)):
            send_results(db, None, rnd)
            sent.append(rnd.number)
    return {"closed": closed, "auto_sent": sent}


# ------------------------------------------------------------------ conferência e envio


def review_summary(db: Session, rnd: Round) -> dict:
    qs = db.scalars(select(Question).where(Question.round_id == rnd.id, Question.status.in_(
        [QuestionStatus.graded, QuestionStatus.void, QuestionStatus.deferred, QuestionStatus.published]))
        .order_by(Question.position)).all()
    out = []
    for q in qs:
        total = db.scalar(select(func.count()).select_from(Answer).where(Answer.question_id == q.id)) or 0
        hits = db.scalar(select(func.count()).select_from(Answer).where(Answer.question_id == q.id,
                                                                        Answer.is_correct.is_(True))) or 0
        correct = {QuestionStatus.void: f"Anulada ({q.void_reason or ''})".strip(),
                   QuestionStatus.deferred: "Pendente (jogo adiado)"}.get(q.status, q.correct_display or "—")
        out.append({"id": q.id, "position": q.position, "statement": q.statement, "correct": correct,
                    "status": q.status.value, "hits": hits, "answers": total})
    pending = db.scalars(select(Question).where(Question.credited_round_id == rnd.id, Question.round_id != rnd.id,
                                                Question.status == QuestionStatus.graded)).all()
    scores = db.scalars(select(RoundScore).where(RoundScore.round_id == rnd.id)).all()
    return {"round_number": rnd.number, "questions": out,
            "pending_from_other_rounds": [{"statement": q.statement, "origin_round": q.round.number,
                                           "correct": q.correct_display} for q in pending],
            "deferred": [q["statement"] for q in out if q["status"] == "deferred"],
            "participants": len(scores), "best_points": max((x.points for x in scores), default=0)}


def send_review_summary(db: Session, rnd: Round, note: str | None = None) -> None:
    s = get_settings()
    data = review_summary(db, rnd)
    queue_admin(db, template="review_summary",
                dedupe_key=f"review:{rnd.id}:{rnd.results_version}:{rnd.closed_at.isoformat() if rnd.closed_at else ''}"
                           f":{len(data['pending_from_other_rounds'])}",
                context={**data, "auto_send_hours": s.results_auto_send_hours, "note": note or "",
                         "link": f"{s.public_base_url}/admin/rodadas/{rnd.id}/conferencia"})
    rnd.review_sent_at = now()


def results_context(db: Session, rnd: Round, user: User, rs: RoundScore, top10: list[dict]) -> dict:
    s = get_settings()
    own = db.scalars(select(Question).where(Question.round_id == rnd.id, Question.status.in_(
        [QuestionStatus.graded, QuestionStatus.void])).order_by(Question.position)).all()
    pending = db.scalars(select(Question).where(Question.credited_round_id == rnd.id, Question.round_id != rnd.id,
                                                Question.status == QuestionStatus.graded)).all()
    deferred = db.scalars(select(Question).where(Question.round_id == rnd.id,
                                                 Question.status == QuestionStatus.deferred)).all()
    answers = {a.question_id: a for a in db.scalars(select(Answer).where(
        Answer.user_id == user.id, Answer.question_id.in_([q.id for q in own + pending] or [0])))}
    names = player_names(db, [a.value.get("player_id") for a in answers.values()])

    def row(q):
        a = answers.get(q.id)
        tpl = get_template(q.template_key)
        return {"statement": q.statement, "mine": tpl.format_answer(q, a.value if a else None, names),
                "correct": q.correct_display or "—", "points": a.points_awarded if a else 0,
                "correct_flag": bool(a and a.is_correct), "void": q.status == QuestionStatus.void,
                "origin_round": q.round.number}

    return {"display_name": user.display_name, "round_number": rnd.number, "round_points": rs.points,
            "season_points": rs.season_points or 0, "season_rank": rs.season_rank, "rank_delta": rs.season_rank_delta,
            "rows": [row(q) for q in own], "pending": [row(q) for q in pending],
            "deferred": [q.statement for q in deferred], "top10": top10,
            "link": f"{s.public_base_url}/ranking"}


def send_results(db: Session, admin: User | None, rnd: Round) -> int:
    if rnd.status != RoundStatus.closed:
        raise AppError("A rodada precisa estar corrigida (e não enviada) para enviar os resultados.")
    top10 = scoring.season_top(db, 10)
    n = 0
    for rs in db.scalars(select(RoundScore).where(RoundScore.round_id == rnd.id).order_by(RoundScore.rank)):
        user = db.get(User, rs.user_id)
        if user is None or user.deleted_at is not None or user.email_verified_at is None:
            continue
        if queue_email(db, template="round_results", to=user.email, user=user,
                       dedupe_key=f"results:{rnd.id}:{rnd.results_version}:{user.id}",
                       context=results_context(db, rnd, user, rs, top10)):
            n += 1
    rnd.status, rnd.results_sent_at = RoundStatus.results_sent, now()
    audit(db, actor=admin, action="round.results_sent", entity="round", entity_id=rnd.id,
          after={"emails": n, "version": rnd.results_version, "automatic": admin is None})
    return n


def season_of(db: Session, rnd: Round) -> Season:
    return db.get(Season, rnd.season_id)
