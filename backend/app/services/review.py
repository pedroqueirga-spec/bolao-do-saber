"""Fluxo de aprovação do admin (seção 5). NENHUMA pergunta vai ao público sem
aprovação explícita, e o sistema nunca publica sozinho."""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import AppError, NotFound
from app.core.timeutil import fmt_local, now
from app.db.models import (
    Match, Question, QuestionStatus, Round, RoundMatch, RoundStatus, User,
)
from app.domain.templates import REGISTRY, get_template
from app.services import generation
from app.services.audit import audit, diff
from app.services.emails import queue_email

EDITABLE_ROUND = (RoundStatus.scheduled, RoundStatus.in_review)
ACTIVE = (QuestionStatus.draft, QuestionStatus.approved)


def get_round(db: Session, round_id: int) -> Round:
    rnd = db.get(Round, round_id)
    if rnd is None:
        raise NotFound("Rodada não encontrada.")
    return rnd


def get_question(db: Session, qid: int) -> Question:
    q = db.get(Question, qid)
    if q is None:
        raise NotFound("Pergunta não encontrada.")
    return q


def _editable(q: Question) -> None:
    if q.round.status not in EDITABLE_ROUND:
        raise AppError("A rodada já foi publicada: use Anular ou Corrigir resultado.")
    if q.status not in ACTIVE:
        raise AppError("Esta pergunta foi rejeitada.")


def snapshot(q: Question) -> dict:
    return {"statement": q.statement, "options": q.options, "points": q.points, "rule_text": q.rule_text,
            "status": q.status.value, "position": q.position}


def active_questions(db: Session, rnd: Round) -> list[Question]:
    return list(db.scalars(select(Question).where(Question.round_id == rnd.id, Question.status.in_(ACTIVE))
                           .order_by(Question.position.nulls_last(), Question.id)))


def approve(db: Session, admin: User, q: Question) -> Question:
    _editable(q)
    q.status = QuestionStatus.approved
    audit(db, actor=admin, action="question.approved", entity="question", entity_id=q.id,
          after={"statement": q.statement})
    return q


def unapprove(db: Session, admin: User, q: Question) -> Question:
    _editable(q)
    q.status = QuestionStatus.draft
    audit(db, actor=admin, action="question.unapproved", entity="question", entity_id=q.id)
    return q


def edit(db: Session, admin: User, q: Question, *, statement: str | None = None, option_labels: dict | None = None,
         points: int | None = None, rule_text: str | None = None) -> Question:
    """Edita enunciado, rótulos das opções, pontos e regra. Os VALORES das opções
    não mudam (a correção automática depende deles). Editar volta para rascunho."""
    _editable(q)
    before = snapshot(q)
    if statement is not None:
        statement = statement.strip()
        if not 5 <= len(statement) <= 300:
            raise AppError("O enunciado deve ter entre 5 e 300 caracteres.")
        q.statement = statement
    if option_labels:
        if not q.options:
            raise AppError("Esta pergunta não tem opções.")
        values = {o["value"] for o in q.options}
        unknown = set(option_labels) - values
        if unknown:
            raise AppError("Só é possível renomear as opções existentes (a correção depende delas).")
        opts = []
        for o in q.options:
            label = str(option_labels.get(o["value"], o["label"])).strip()
            if not label:
                raise AppError("O rótulo da opção não pode ficar vazio.")
            opts.append({**o, "label": label[:80]})
        q.options = opts
    if points is not None:
        if not 1 <= points <= 100:
            raise AppError("A pontuação deve ficar entre 1 e 100.")
        q.points = points
    if rule_text is not None:
        q.rule_text = rule_text.strip()[:1000]
    q.status = QuestionStatus.draft
    b, a = diff(before, snapshot(q))
    audit(db, actor=admin, action="question.edited", entity="question", entity_id=q.id, before=b, after=a)
    return q


def reject(db: Session, admin: User, q: Question, *, replace: bool = True, fs=None) -> Question | None:
    _editable(q)
    rnd = q.round
    position = q.position
    q.status = QuestionStatus.rejected
    q.position = None
    audit(db, actor=admin, action="question.rejected", entity="question", entity_id=q.id,
          before={"statement": q.statement})
    if not replace:
        return None
    current = active_questions(db, rnd)
    rejected = set(db.scalars(select(Question.statement).where(Question.round_id == rnd.id,
                                                               Question.status == QuestionStatus.rejected)))
    d = generation.replacement_draft(db, rnd, current, rejected, fs=fs)
    if d is None:
        raise AppError("Não há outra pergunta disponível para trocar. Crie uma manual.")
    new = generation.save_draft(db, rnd, d, position)
    audit(db, actor=admin, action="question.replaced", entity="question", entity_id=new.id,
          after={"statement": new.statement, "replaces": q.id})
    return new


def _round_matches(db: Session, rnd: Round) -> list[Match]:
    return list(db.scalars(select(Match).join(RoundMatch, RoundMatch.match_id == Match.id)
                           .where(RoundMatch.round_id == rnd.id).order_by(Match.kickoff_at, Match.id)))


def manual_options(db: Session, rnd: Round) -> list[dict]:
    """Modelos e variantes disponíveis para criar uma pergunta manual."""
    ctx = generation.build_context(db, rnd, _round_matches(db, rnd))
    used = {q.statement for q in active_questions(db, rnd)}
    out = []
    for key, tpl in REGISTRY.items():
        variants = [{"variant": d.variant, "statement": d.statement, "points": d.points,
                     "rule_text": d.rule_text, "used": d.statement in used}
                    for d in tpl.variants(ctx, None)]
        out.append({"template_key": key, "name": tpl.name, "answer_type": tpl.answer_type, "variants": variants})
    return out


def create_manual(db: Session, admin: User, rnd: Round, template_key: str, variant: str) -> Question:
    if rnd.status not in EDITABLE_ROUND:
        raise AppError("A rodada já foi publicada.")
    if not db.scalar(select(RoundMatch).where(RoundMatch.round_id == rnd.id)):
        raise AppError("Gere o rascunho da rodada antes de criar perguntas manuais.")
    tpl = get_template(template_key)
    ctx = generation.build_context(db, rnd, _round_matches(db, rnd))
    d = next((d for d in tpl.variants(ctx, None) if d.variant == variant), None)
    if d is None:
        raise AppError("Variante não encontrada para esta rodada.")
    if d.statement in {q.statement for q in active_questions(db, rnd)}:
        raise AppError("Essa pergunta já está na rodada.")
    taken = {q.position for q in active_questions(db, rnd) if q.position}
    position = next(i for i in range(1, 100) if i not in taken)
    q = generation.save_draft(db, rnd, d, position, manual=True)
    audit(db, actor=admin, action="question.created_manual", entity="question", entity_id=q.id,
          after={"statement": q.statement, "template": template_key})
    return q


def publish_state(db: Session, rnd: Round) -> dict:
    s = get_settings()
    qs = active_questions(db, rnd)
    approved = [q for q in qs if q.status == QuestionStatus.approved]
    reasons = []
    if rnd.status not in EDITABLE_ROUND:
        reasons.append("A rodada já foi publicada.")
    if len(approved) != s.questions_per_round:
        reasons.append(f"É preciso ter exatamente {s.questions_per_round} perguntas aprovadas "
                       f"(agora: {len(approved)}).")
    if rnd.first_kickoff and now() >= rnd.first_kickoff:
        reasons.append("A rodada já começou.")
    expired = [q for q in approved if q.lock_at and q.lock_at <= now()]
    if expired:
        reasons.append("Há perguntas aprovadas cujo prazo já passou.")
    return {"approved": len(approved), "needed": s.questions_per_round, "can_publish": not reasons,
            "reasons": reasons}


def publish(db: Session, admin: User, rnd: Round) -> None:
    s = get_settings()
    state = publish_state(db, rnd)
    if not state["can_publish"]:
        raise AppError(" ".join(state["reasons"]))
    approved = [q for q in active_questions(db, rnd) if q.status == QuestionStatus.approved]
    for q in active_questions(db, rnd):
        if q.status == QuestionStatus.draft:  # sobras não aprovadas saem do rascunho
            q.status, q.position = QuestionStatus.rejected, None
    for i, q in enumerate(approved, 1):
        q.status, q.position = QuestionStatus.published, i
    rnd.status = RoundStatus.published
    rnd.published_at, rnd.published_by = now(), admin.id
    audit(db, actor=admin, action="round.published", entity="round", entity_id=rnd.id,
          after={"questions": [q.statement for q in approved]})
    for u in db.scalars(select(User).where(User.email_verified_at.is_not(None), User.deleted_at.is_(None))):
        queue_email(db, template="round_published", to=u.email, user=u,
                    dedupe_key=f"published:{rnd.id}:{u.id}",
                    context={"display_name": u.display_name, "round_number": rnd.number,
                             "first_kickoff": fmt_local(rnd.first_kickoff),
                             "link": f"{s.public_base_url}/rodada/{rnd.number}"})
