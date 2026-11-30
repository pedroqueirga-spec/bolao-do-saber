"""Regra de jogos adiados (decidida pelo dono do bolão):

- A rodada A fecha SEM o jogo não disputado: ele sai dos fatos de A
  (round_match_set.excluded_at) e as perguntas gerais de A são corrigidas sem ele.
- Perguntas que dependem especificamente do jogo ficam `deferred` com as respostas
  TRAVADAS no prazo original (nunca reabrem).
- Quando a nova data é conhecida, o jogo vai para a rodada B mais próxima da
  data em que for disputado (matches.effective_round_id, ver domain/rounds.py):
  as pendentes passam a creditar seus pontos em B; se o rascunho de B ainda não
  foi gerado, o jogo entra também nas perguntas gerais de B.
- Cancelado de vez, ou sem data até o fim do campeonato: a pergunta é anulada.
- O admin é avisado por e-mail e pode anular ou redirecionar manualmente.
"""
from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timeutil import now
from app.db.models import (
    Match, MatchStatus, Question, QuestionMatch, QuestionStatus, Round, RoundMatch, User,
)
from app.domain.templates import get_template
from app.services.audit import audit
from app.services.emails import queue_admin

log = logging.getLogger("postponed")


def related_questions(db: Session, match: Match, statuses=None) -> list[Question]:
    stmt = select(Question).join(QuestionMatch, QuestionMatch.question_id == Question.id) \
        .where(QuestionMatch.match_id == match.id)
    if statuses:
        stmt = stmt.where(Question.status.in_(statuses))
    return list(db.scalars(stmt))


def target_round(db: Session, match: Match) -> Round | None:
    return db.get(Round, match.effective_round_id) if match.effective_round_id else None


def exclude_from_round(db: Session, rnd: Round, match: Match, reason: str) -> list[Question]:
    """Fechamento de A sem o jogo. Devolve as perguntas que ficaram pendentes."""
    s = get_settings()
    rm = db.get(RoundMatch, (rnd.id, match.id))
    if rm is not None and rm.excluded_at is None:
        rm.excluded_at, rm.excluded_reason = now(), reason
    pending = []
    target = target_round(db, match)
    for q in related_questions(db, match, [QuestionStatus.published, QuestionStatus.deferred]):
        if q.round_id != rnd.id or get_template(q.template_key).scope != "match":
            continue
        q.status = QuestionStatus.deferred
        q.credited_round_id = target.id if target and target.id != rnd.id else None
        pending.append(q)
    if match.status == MatchStatus.cancelled:
        for q in pending:
            void_question(db, q, None, "Jogo cancelado.")
    audit(db, actor=None, action="round.match_excluded", entity="round", entity_id=rnd.id,
          after={"match": match.label, "reason": reason, "deferred": [q.id for q in pending]})
    if target and target.id != rnd.id:
        decision = (f"As perguntas ficam pendentes e os pontos entrarão na Rodada {target.number}, "
                    "a mais próxima da nova data do jogo.")
    elif match.status == MatchStatus.cancelled:
        decision = "O jogo foi cancelado: as perguntas foram anuladas (ninguém pontua)."
    else:
        decision = ("Ainda não há nova data. As perguntas ficam pendentes; quando a data for definida, "
                    "os pontos entrarão na rodada mais próxima dela.")
    queue_admin(db, template="postponed_notice", dedupe_key=f"postponed:{rnd.id}:{match.id}", context={
        "round_number": rnd.number, "match_label": match.label, "decision": decision,
        "questions": [q.statement for q in pending] or ["Nenhuma pergunta específica deste jogo."],
        "link": f"{s.public_base_url}/admin/rodadas/{rnd.id}"})
    return pending


def on_match_moved(db: Session, match: Match) -> None:
    """Chamado pelo sync quando a rodada efetiva de um jogo muda."""
    target = target_round(db, match)
    for q in related_questions(db, match, [QuestionStatus.deferred]):
        if match.status == MatchStatus.cancelled:
            void_question(db, q, None, "Jogo cancelado.")
            continue
        new = target.id if target and target.id != q.round_id else None
        if q.credited_round_id != new:
            audit(db, actor=None, action="question.credit_moved", entity="question", entity_id=q.id,
                  before={"credited_round_id": q.credited_round_id}, after={"credited_round_id": new},
                  note=f"Jogo {match.label} remarcado")
            q.credited_round_id = new
    db.flush()


def void_question(db: Session, q: Question, admin: User | None, reason: str) -> None:
    from app.services.scoring import apply_solution
    from app.domain.templates.base import Solution
    before = q.status.value
    # anulação definitiva: nenhuma recorreção automática a desfaz
    q.manual_override, q.correct_answer, q.void_reason = True, None, reason
    apply_solution(db, q, Solution("void", reason=reason))
    audit(db, actor=admin, action="question.voided", entity="question", entity_id=q.id,
          before={"status": before}, after={"status": "void", "reason": reason})


def redirect_credit(db: Session, admin: User, q: Question, rnd: Round) -> None:
    if q.status != QuestionStatus.deferred:
        from app.core.errors import AppError
        raise AppError("Só perguntas pendentes podem ser redirecionadas.")
    audit(db, actor=admin, action="question.credit_redirected", entity="question", entity_id=q.id,
          before={"credited_round_id": q.credited_round_id}, after={"credited_round_id": rnd.id})
    q.credited_round_id = rnd.id
    db.flush()


def void_orphans_at_season_end(db: Session, last_round: Round) -> list[Question]:
    """Fim do campeonato: pendentes sem rodada de crédito são anuladas."""
    out = []
    for q in db.scalars(select(Question).where(Question.status == QuestionStatus.deferred,
                                               Question.credited_round_id.is_(None))):
        void_question(db, q, None, "Jogo sem nova data até o fim do campeonato.")
        out.append(q)
    if out:
        log.info("anuladas %s perguntas pendentes sem data no fim da temporada %s", len(out), last_round.number)
    return out
