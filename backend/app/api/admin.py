"""Painel admin (somente o usuário com papel `admin`)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import admin_user
from app.core.errors import NotFound
from app.db.models import (
    Answer, AuditLog, Match, Question, QuestionStatus, QuestionTemplate, Round, RoundMatch, Season, User,
)
from app.db.session import get_db
from app.services import players as players_svc
from app.services import presenters, review
from app.services.audit import audit
from app.services.generation import generate_draft

router = APIRouter(prefix="/api/admin", tags=["admin"], dependencies=[Depends(admin_user)])


def _commit_and_kick(db: Session) -> None:
    db.commit()
    from app.tasks.jobs import kick_email_queue
    kick_email_queue()


def question_admin(q: Question, answers: int = 0) -> dict:
    return {**presenters.question_public(q, reveal=True), "status": q.status.value,
            "template_key": q.template_key, "params": q.params, "is_manual": q.is_manual,
            "manual_override": q.manual_override, "correct_answer": q.correct_answer,
            "credited_round_id": q.credited_round_id, "answers": answers}


@router.get("/rounds")
def list_rounds(db: Session = Depends(get_db)):
    season = db.scalar(select(Season).where(Season.active.is_(True)))
    if season is None:
        return {"rounds": []}
    counts = dict(db.execute(select(Question.round_id, func.count()).where(
        Question.status.in_([QuestionStatus.approved, QuestionStatus.published, QuestionStatus.graded,
                             QuestionStatus.deferred, QuestionStatus.void])).group_by(Question.round_id)).all())
    rounds = db.scalars(select(Round).where(Round.season_id == season.id).order_by(Round.number)).all()
    return {"rounds": [{**presenters.round_out(r), "questions_ok": counts.get(r.id, 0),
                        "is_simulation": r.is_simulation} for r in rounds]}


@router.get("/rounds/{round_id}")
def round_detail(round_id: int, db: Session = Depends(get_db)):
    rnd = review.get_round(db, round_id)
    qs = db.scalars(select(Question).where(Question.round_id == rnd.id)
                    .order_by(Question.position.nulls_last(), Question.id)).all()
    n_answers = dict(db.execute(select(Answer.question_id, func.count()).join(Question)
                                .where(Question.round_id == rnd.id).group_by(Answer.question_id)).all())
    matches = db.scalars(select(Match).join(RoundMatch, RoundMatch.match_id == Match.id)
                         .where(RoundMatch.round_id == rnd.id).order_by(Match.kickoff_at)).all()
    excluded = set(db.scalars(select(RoundMatch.match_id).where(RoundMatch.round_id == rnd.id,
                                                                 RoundMatch.excluded_at.is_not(None))))
    return {
        "round": presenters.round_out(rnd),
        "publish": review.publish_state(db, rnd),
        "matches": [{**presenters.match_out(m), "excluded": m.id in excluded,
                     "moved_from_round": m.original_round_id != rnd.id} for m in matches],
        "questions": [question_admin(q, n_answers.get(q.id, 0)) for q in qs if q.status != QuestionStatus.rejected],
        "rejected": [{"id": q.id, "statement": q.statement} for q in qs if q.status == QuestionStatus.rejected],
    }


class GenerateIn(BaseModel):
    force: bool = False


@router.post("/rounds/{round_id}/generate")
def generate(round_id: int, body: GenerateIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    from app.integrations.flashscore.client import FlashscoreClient
    rnd = review.get_round(db, round_id)
    generate_draft(db, rnd, fs=FlashscoreClient(db), actor=admin, force=body.force)
    _commit_and_kick(db)
    return round_detail(round_id, db)


@router.post("/questions/{qid}/approve")
def approve(qid: int, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    q = review.approve(db, admin, review.get_question(db, qid))
    db.commit()
    return question_admin(q)


@router.post("/questions/{qid}/unapprove")
def unapprove(qid: int, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    q = review.unapprove(db, admin, review.get_question(db, qid))
    db.commit()
    return question_admin(q)


class EditIn(BaseModel):
    statement: str | None = Field(default=None, max_length=300)
    option_labels: dict[str, str] | None = None
    points: int | None = None
    rule_text: str | None = Field(default=None, max_length=1000)


@router.patch("/questions/{qid}")
def edit_question(qid: int, body: EditIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    q = review.edit(db, admin, review.get_question(db, qid), statement=body.statement,
                    option_labels=body.option_labels, points=body.points, rule_text=body.rule_text)
    db.commit()
    return question_admin(q)


class RejectIn(BaseModel):
    replace: bool = True


@router.post("/questions/{qid}/reject")
def reject_question(qid: int, body: RejectIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    new = review.reject(db, admin, review.get_question(db, qid), replace=body.replace)
    db.commit()
    return {"replacement": question_admin(new) if new else None}


@router.get("/rounds/{round_id}/manual-options")
def manual_options(round_id: int, db: Session = Depends(get_db)):
    return {"templates": review.manual_options(db, review.get_round(db, round_id))}


class ManualIn(BaseModel):
    template_key: str
    variant: str


@router.post("/rounds/{round_id}/questions", status_code=201)
def create_manual(round_id: int, body: ManualIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    q = review.create_manual(db, admin, review.get_round(db, round_id), body.template_key, body.variant)
    db.commit()
    return question_admin(q)


@router.get("/rounds/{round_id}/preview")
def preview(round_id: int, db: Session = Depends(get_db)):
    """Como o participante verá a rodada (somente as aprovadas, na ordem)."""
    rnd = review.get_round(db, round_id)
    qs = [q for q in review.active_questions(db, rnd) if q.status == QuestionStatus.approved] \
        or db.scalars(select(Question).where(Question.round_id == rnd.id,
                                             Question.status == QuestionStatus.published)
                      .order_by(Question.position)).all()
    return {"round": presenters.round_out(rnd),
            "questions": [presenters.question_public(q, reveal=False) | {"position": i}
                          for i, q in enumerate(qs, 1)]}


@router.post("/rounds/{round_id}/publish")
def publish(round_id: int, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    rnd = review.get_round(db, round_id)
    review.publish(db, admin, rnd)
    _commit_and_kick(db)
    return {"message": f"Rodada {rnd.number} publicada. Os participantes estão sendo avisados por e-mail."}


# ------------------------------------------------------------------ auditoria


@router.get("/audit")
def audit_log(entity: str | None = None, entity_id: str | None = None, limit: int = Query(100, le=500),
              db: Session = Depends(get_db)):
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(limit)
    if entity:
        stmt = stmt.where(AuditLog.entity == entity)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    names = {u.id: u.display_name for u in db.scalars(select(User).where(User.role == "admin"))}
    return {"items": [{"id": a.id, "when": a.created_at.isoformat(), "actor": names.get(a.actor_id, "sistema"),
                       "action": a.action, "entity": a.entity, "entity_id": a.entity_id,
                       "before": a.before, "after": a.after, "note": a.note}
                      for a in db.scalars(stmt)]}


# ------------------------------------------------------------------ modelos


class TemplateIn(BaseModel):
    enabled: bool | None = None
    default_points: int | None = Field(default=None, ge=1, le=100)


@router.get("/templates")
def list_templates(db: Session = Depends(get_db)):
    return {"templates": [{"key": t.key, "name": t.name, "answer_type": t.answer_type,
                           "default_points": t.default_points, "enabled": t.enabled}
                          for t in db.scalars(select(QuestionTemplate).order_by(QuestionTemplate.key))]}


@router.patch("/templates/{key}")
def update_template(key: str, body: TemplateIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    t = db.get(QuestionTemplate, key)
    if t is None:
        raise NotFound("Modelo não encontrado.")
    before = {"enabled": t.enabled, "default_points": t.default_points}
    if body.enabled is not None:
        t.enabled = body.enabled
    if body.default_points is not None:
        t.default_points = body.default_points
    audit(db, actor=admin, action="template.updated", entity="template", entity_id=key, before=before,
          after={"enabled": t.enabled, "default_points": t.default_points})
    db.commit()
    return {"key": t.key, "enabled": t.enabled, "default_points": t.default_points}


# ------------------------------------------------------------------ apelidos de jogadores


class AliasIn(BaseModel):
    alias: str = Field(min_length=2, max_length=120)


@router.get("/players")
def search_players(q: str = Query(min_length=2), db: Session = Depends(get_db)):
    from app.db.models import Player
    out = []
    for c in players_svc.autocomplete(db, q) or [x for x in players_svc.resolve(db, q).suggestions]:
        p = db.get(Player, c.id)
        out.append({**players_svc.candidate_out(c),
                    "aliases": [{"id": a.id, "alias": a.alias} for a in p.aliases]})
    return {"results": out}


@router.post("/players/{player_id}/aliases", status_code=201)
def add_alias(player_id: int, body: AliasIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    a = players_svc.add_alias(db, admin, player_id, body.alias)
    db.commit()
    return {"id": a.id, "alias": a.alias}


@router.delete("/aliases/{alias_id}")
def remove_alias(alias_id: int, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    players_svc.remove_alias(db, admin, alias_id)
    db.commit()
    return {"message": "Apelido removido."}


# ------------------------------------------------------------------ pós-publicação (etapa 6)


class VoidIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


@router.post("/questions/{qid}/void")
def void_question(qid: int, body: VoidIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    from app.services import corrections
    q = corrections.void(db, admin, review.get_question(db, qid), body.reason)
    db.commit()
    return question_admin(q)


class OverrideIn(BaseModel):
    correct: dict
    display: str = Field(default="", max_length=300)


@router.post("/questions/{qid}/override")
def override(qid: int, body: OverrideIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    from app.services import corrections
    q = corrections.override_answer(db, admin, review.get_question(db, qid), body.correct, body.display)
    db.commit()
    return question_admin(q)


class RedirectIn(BaseModel):
    round_id: int


@router.post("/questions/{qid}/redirect")
def redirect(qid: int, body: RedirectIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    from app.services import postponed
    q = review.get_question(db, qid)
    postponed.redirect_credit(db, admin, q, review.get_round(db, body.round_id))
    db.commit()
    return question_admin(q)


class ResultIn(BaseModel):
    home_score: int = Field(ge=0, le=30)
    away_score: int = Field(ge=0, le=30)


@router.post("/matches/{match_id}/result")
def correct_result(match_id: int, body: ResultIn, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    from app.services import corrections
    m = db.get(Match, match_id)
    if m is None:
        raise NotFound("Jogo não encontrado.")
    rounds = corrections.correct_match_result(db, admin, m, body.home_score, body.away_score)
    db.commit()
    return {"message": "Resultado corrigido e pontuação recalculada.", "rounds_recalculated": rounds}


@router.get("/rounds/{round_id}/review")
def review_summary(round_id: int, db: Session = Depends(get_db)):
    from app.services import closing
    rnd = review.get_round(db, round_id)
    st = closing.closing_state(db, rnd)
    return {"round": presenters.round_out(rnd), **closing.review_summary(db, rnd),
            "waiting": [m.label for m in st["waiting"]], "excluded_now": [m.label for m in st["gone"]],
            "can_send": rnd.status.value == "closed", "results_version": rnd.results_version}


@router.post("/rounds/{round_id}/send-results")
def send_results(round_id: int, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    from app.services import closing
    rnd = review.get_round(db, round_id)
    n = closing.send_results(db, admin, rnd)
    _commit_and_kick(db)
    return {"message": f"Resultados da Rodada {rnd.number} enfileirados para {n} participante(s)."}


@router.post("/rounds/{round_id}/resend-results")
def resend_results(round_id: int, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Após uma correção: nova versão dos resultados, de novo com conferência."""
    from app.core.errors import AppError
    from app.db.models import RoundStatus
    from app.services import closing
    rnd = review.get_round(db, round_id)
    if rnd.status != RoundStatus.results_sent:
        raise AppError("Os resultados desta rodada ainda não foram enviados.")
    rnd.status = RoundStatus.closed
    rnd.results_version += 1
    audit(db, actor=admin, action="round.results_reopened", entity="round", entity_id=rnd.id,
          after={"version": rnd.results_version})
    closing.send_review_summary(db, rnd, note="Resultados reabertos após correção.")
    _commit_and_kick(db)
    return {"message": "Conferência reaberta. Revise e confirme o novo envio."}


@router.post("/rounds/{round_id}/close")
def close_now(round_id: int, admin: User = Depends(admin_user), db: Session = Depends(get_db)):
    """Força a verificação de fechamento (normalmente feita pelo job a cada 5 min)."""
    from app.services import closing
    rnd = review.get_round(db, round_id)
    closing.close_round(db, rnd)
    audit(db, actor=admin, action="round.closed_manually", entity="round", entity_id=rnd.id)
    _commit_and_kick(db)
    return {"message": f"Rodada {rnd.number} corrigida. Confira o gabarito e confirme o envio."}
