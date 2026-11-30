"""Respostas dos participantes (seção 7). O prazo é validado SEMPRE no servidor,
com o relógio do servidor (nunca o do navegador)."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError, NotFound
from app.core.timeutil import fmt_local, now
from app.db.models import Answer, Player, Question, QuestionStatus, Round, RoundStatus, User
from app.domain.templates import get_template

OPEN_ROUNDS = (RoundStatus.published, RoundStatus.locked)


def submit(db: Session, user: User, question_id: int, value: dict) -> Answer:
    q = db.get(Question, question_id)
    if q is None or q.status != QuestionStatus.published or q.round.status not in OPEN_ROUNDS:
        raise NotFound("Pergunta não disponível.")
    if user.email_verified_at is None:
        raise AppError("Confirme seu e-mail antes de jogar.", 403, "email_nao_confirmado")
    if q.lock_at is None or now() >= q.lock_at:
        raise AppError(f"Prazo encerrado: esta pergunta travou em {fmt_local(q.lock_at)}.", 409, "prazo_encerrado")
    clean = get_template(q.template_key).validate_answer(q, value)
    if q.answer_type == "player":
        p = db.get(Player, clean["player_id"])
        if p is None:
            raise AppError("Jogador não encontrado. Escolha um jogador da lista.")
    a = db.scalar(select(Answer).where(Answer.user_id == user.id, Answer.question_id == q.id))
    if a is None:
        a = Answer(user_id=user.id, question_id=q.id, value=clean)
        db.add(a)
    else:
        a.value = clean
    db.flush()
    return a


def submit_many(db: Session, user: User, items: list[tuple[int, dict]]) -> list[dict]:
    """Salva várias respostas; cada uma tem seu próprio resultado (uma travada não impede as outras)."""
    out = []
    for qid, value in items:
        try:
            with db.begin_nested():
                submit(db, user, qid, value)
            out.append({"question_id": qid, "ok": True, "message": "Resposta salva."})
        except AppError as exc:
            out.append({"question_id": qid, "ok": False, "message": exc.message, "code": exc.code})
    return out


def my_answers(db: Session, user: User, question_ids: list[int]) -> dict[int, Answer]:
    if not question_ids:
        return {}
    return {a.question_id: a for a in db.scalars(select(Answer).where(Answer.user_id == user.id,
                                                                      Answer.question_id.in_(question_ids)))}


def get_round_by_number(db: Session, number: int) -> Round:
    from app.db.models import Season
    season = db.scalar(select(Season).where(Season.active.is_(True)))
    rnd = db.scalar(select(Round).where(Round.season_id == (season.id if season else 0), Round.number == number,
                                        Round.is_simulation.is_(False)))
    if rnd is None:
        raise NotFound("Rodada não encontrada.")
    return rnd
