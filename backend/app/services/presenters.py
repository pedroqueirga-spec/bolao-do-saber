"""Serialização para as telas (pública e admin)."""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.timeutil import fmt_local, now
from app.db.models import Match, Player, Question, QuestionStatus, Round, RoundStatus
from app.domain.templates import get_template

ROUND_STATUS_PT = {
    RoundStatus.scheduled: "Em breve", RoundStatus.in_review: "Em preparação",
    RoundStatus.published: "Aberta", RoundStatus.locked: "Em andamento",
    RoundStatus.closing: "Em correção", RoundStatus.closed: "Corrigida",
    RoundStatus.results_sent: "Encerrada",
}


def question_state(q: Question) -> tuple[str, str]:
    """(código, rótulo pt-BR): aberta | travada | corrigida | pendente | anulada."""
    if q.status == QuestionStatus.void:
        return "anulada", "Anulada"
    if q.status == QuestionStatus.graded:
        return "corrigida", "Corrigida"
    if q.status == QuestionStatus.deferred:
        return "pendente", "Pendente (jogo adiado)"
    if q.lock_at and now() >= q.lock_at:
        return "travada", "Travada"
    return "aberta", "Aberta"


def match_out(m: Match) -> dict:
    return {"id": m.id, "home": m.home_team.name, "away": m.away_team.name, "label": m.label,
            "home_logo": m.home_team.logo_url, "away_logo": m.away_team.logo_url,
            "kickoff_at": m.kickoff_at.isoformat() if m.kickoff_at else None,
            "kickoff_local": fmt_local(m.kickoff_at), "status": m.status.value,
            "home_score": m.home_score, "away_score": m.away_score}


def question_public(q: Question, answer: dict | None = None, *, reveal: bool | None = None,
                    player_names: dict[int, str] | None = None) -> dict:
    code, label = question_state(q)
    tpl = get_template(q.template_key)
    seconds_left = max(0, int((q.lock_at - now()).total_seconds())) if q.lock_at else None
    out = {
        "id": q.id, "position": q.position, "statement": q.statement, "answer_type": q.answer_type,
        "options": q.options, "points": q.points, "rule_text": q.rule_text,
        "lock_at": q.lock_at.isoformat() if q.lock_at else None,
        "lock_local": fmt_local(q.lock_at), "seconds_to_lock": seconds_left,
        "state": code, "state_label": label,
        "matches": [match_out(m) for m in q.matches],
        "min": q.params.get("min"), "max": q.params.get("max"),
        "home": q.params.get("home"), "away": q.params.get("away"),
    }
    if answer is not None:
        out["my_answer"] = answer.get("value")
        out["my_answer_display"] = tpl.format_answer(q, answer.get("value"), player_names or {})
        out["my_points"] = answer.get("points") if code == "corrigida" else None
        out["my_correct"] = answer.get("is_correct") if code == "corrigida" else None
    if reveal or (reveal is None and code in ("corrigida",)):
        out["correct_display"] = q.correct_display
    if code == "anulada":
        out["void_reason"] = q.void_reason
    return out


def round_out(rnd: Round) -> dict:
    return {"id": rnd.id, "number": rnd.number, "status": rnd.status.value,
            "status_label": ROUND_STATUS_PT[rnd.status],
            "first_kickoff": rnd.first_kickoff.isoformat() if rnd.first_kickoff else None,
            "first_kickoff_local": fmt_local(rnd.first_kickoff),
            "seconds_to_first_kickoff": max(0, int((rnd.first_kickoff - now()).total_seconds()))
            if rnd.first_kickoff else None,
            "published_at": rnd.published_at.isoformat() if rnd.published_at else None}


def player_names(db: Session, ids) -> dict[int, str]:
    ids = {i for i in ids if i}
    if not ids:
        return {}
    from sqlalchemy import select
    return {p.id: (p.full_name or p.name) + (f" ({p.team.name})" if p.team else "")
            for p in db.scalars(select(Player).where(Player.id.in_(ids)))}


