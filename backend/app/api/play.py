"""Telas do participante: rodada, respostas e histórico."""
from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import current_user, optional_user, verified_user
from app.db.models import Answer, Question, QuestionStatus, Round, RoundScore, RoundStatus, Season, User
from app.core.timeutil import now
from app.db.session import get_db
from app.services import answers, presenters

router = APIRouter(prefix="/api", tags=["jogo"])

VISIBLE = (QuestionStatus.published, QuestionStatus.graded, QuestionStatus.deferred, QuestionStatus.void)
PUBLIC_ROUNDS = (RoundStatus.published, RoundStatus.locked, RoundStatus.closing, RoundStatus.closed,
                 RoundStatus.results_sent)


def _round_payload(db: Session, rnd: Round, user: User | None) -> dict:
    qs = db.scalars(select(Question).where(Question.round_id == rnd.id, Question.status.in_(VISIBLE))
                    .order_by(Question.position)).all() if rnd.status in PUBLIC_ROUNDS else []
    mine = answers.my_answers(db, user, [q.id for q in qs]) if user else {}
    names = presenters.player_names(db, [a.value.get("player_id") for a in mine.values()])
    out = []
    for q in qs:
        a = mine.get(q.id)
        ans = {"value": a.value, "points": a.points_awarded, "is_correct": a.is_correct} if a else ({} if user else None)
        out.append(presenters.question_public(q, ans, player_names=names))
    score = db.scalar(select(RoundScore).where(RoundScore.round_id == rnd.id, RoundScore.user_id == user.id)) \
        if user else None
    return {"round": presenters.round_out(rnd), "questions": out,
            "answered": len(mine), "my_points": score.points if score else None,
            "my_rank": score.rank if score else None}


def current_round(db: Session) -> Round | None:
    season = db.scalar(select(Season).where(Season.active.is_(True)))
    if season is None:
        return None
    base = select(Round).where(Round.season_id == season.id, Round.is_simulation.is_(False))
    # 1) rodada aberta ou em andamento; 2) a próxima ainda não publicada, se a última
    # corrigida já ficou para trás; 3) a última corrigida; 4) a última do calendário
    active = db.scalar(base.where(Round.status.in_([RoundStatus.published, RoundStatus.locked,
                                                    RoundStatus.closing])).order_by(Round.number))
    if active:
        return active
    last_done = db.scalar(base.where(Round.status.in_([RoundStatus.closed, RoundStatus.results_sent]))
                          .order_by(Round.number.desc()))
    upcoming = db.scalar(base.where(Round.first_kickoff > now(),
                                    Round.status.in_([RoundStatus.scheduled, RoundStatus.in_review]))
                         .order_by(Round.first_kickoff))
    if last_done and (upcoming is None or (last_done.results_sent_at or last_done.closed_at or now())
                      > now() - timedelta(days=2)):
        return last_done  # resultados recentes ficam em destaque por 2 dias
    return upcoming or last_done or db.scalar(base.order_by(Round.number.desc()))


@router.get("/rounds/current")
def get_current(db: Session = Depends(get_db), user: User | None = Depends(optional_user)):
    rnd = current_round(db)
    if rnd is None:
        return {"round": None, "questions": []}
    return _round_payload(db, rnd, user)


@router.get("/rounds/{number}")
def get_round(number: int, db: Session = Depends(get_db), user: User | None = Depends(optional_user)):
    return _round_payload(db, answers.get_round_by_number(db, number), user)


class AnswerItem(BaseModel):
    question_id: int
    value: dict[str, Any]


class AnswersIn(BaseModel):
    answers: list[AnswerItem] = Field(min_length=1, max_length=20)


@router.post("/answers")
def save_answers(body: AnswersIn, user: User = Depends(verified_user), db: Session = Depends(get_db)):
    results = answers.submit_many(db, user, [(a.question_id, a.value) for a in body.answers])
    db.commit()
    saved = sum(1 for r in results if r["ok"])
    return {"results": results, "message": f"{saved} resposta(s) salva(s)." if saved else "Nenhuma resposta salva."}


@router.get("/me/history")
def history(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Todas as rodadas, respostas e pontos do participante."""
    rows = db.execute(select(Answer, Question).join(Question, Question.id == Answer.question_id)
                      .where(Answer.user_id == user.id).order_by(Question.round_id, Question.position)).all()
    names = presenters.player_names(db, [a.value.get("player_id") for a, _ in rows])
    by_round: dict[int, dict] = {}
    for a, q in rows:
        rnd = q.round
        entry = by_round.setdefault(rnd.id, {"round": presenters.round_out(rnd), "questions": []})
        entry["questions"].append(presenters.question_public(
            q, {"value": a.value, "points": a.points_awarded, "is_correct": a.is_correct}, player_names=names))
    scores = {s.round_id: s for s in db.scalars(select(RoundScore).where(RoundScore.user_id == user.id))}
    out = []
    for rid, entry in sorted(by_round.items(), key=lambda x: -x[1]["round"]["number"]):
        s = scores.get(rid)
        entry.update(points=s.points if s else 0, rank=s.rank if s else None,
                     season_rank=s.season_rank if s else None)
        out.append(entry)
    return {"rounds": out, "total_points": sum(s.points for s in scores.values())}
