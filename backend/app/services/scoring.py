"""Correção das respostas, pontuação por rodada e ranking geral (seção 8).

Desempate (rodada e geral): 1) mais acertos; 2) mais acertos de placar exato;
3) data de cadastro mais antiga.
"""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.timeutil import now
from app.db.models import (
    Answer, Question, QuestionStatus, Round, RoundScore, RoundStatus, Season, SeasonScore, User,
)
from app.domain.templates.base import Solution
from app.services.facts_builder import solve_question

EXACT_KEY = "placar_exato"
SCORED_ROUND_STATUSES = (RoundStatus.closed, RoundStatus.results_sent)


def accept_from_correct(correct: dict):
    """Regra de aceitação genérica a partir da resposta certa (usada nas correções manuais)."""
    def accept(a: dict) -> bool:
        if "choices" in correct:
            return a.get("choice") in correct["choices"]
        if "player_ids" in correct:
            return a.get("player_id") in correct["player_ids"]
        return all(a.get(k) == v for k, v in correct.items())
    return accept


def solution_for(db: Session, q: Question, round_facts=None) -> Solution:
    """Decisão manual do admin (gabarito corrigido ou anulação) prevalece sobre a correção automática."""
    if q.manual_override:
        if q.correct_answer is None:
            return Solution("void", reason=q.void_reason or "Anulada")
        return Solution("ok", q.correct_answer, q.correct_display or "", accept=accept_from_correct(q.correct_answer))
    return solve_question(db, q, round_facts)


def apply_solution(db: Session, q: Question, sol: Solution) -> str:
    """Grava o gabarito e corrige as respostas. Devolve o novo status."""
    answers = db.scalars(select(Answer).where(Answer.question_id == q.id)).all()
    if sol.status == "deferred":
        q.status = QuestionStatus.deferred
        for a in answers:
            a.is_correct, a.points_awarded = None, 0
        return "deferred"
    if sol.status == "void":
        q.status, q.void_reason = QuestionStatus.void, sol.reason or q.void_reason
        q.correct_answer, q.correct_display, q.graded_at = None, None, now()
        for a in answers:
            a.is_correct, a.points_awarded = None, 0
        return "void"
    q.status = QuestionStatus.graded
    q.correct_answer, q.correct_display, q.graded_at = sol.correct, sol.display, now()
    for a in answers:
        ok = sol.is_correct(a.value)
        a.is_correct, a.points_awarded = ok, q.points if ok else 0
    db.flush()
    return "graded"


def grade_question(db: Session, q: Question, round_facts=None) -> str:
    return apply_solution(db, q, solution_for(db, q, round_facts))


# ------------------------------------------------------------------ rodada


def _sort_key(points, correct, exact, created_at, user_id):
    return (-points, -correct, -exact, created_at, user_id)


def recompute_round_scores(db: Session, rnd: Round) -> list[RoundScore]:
    """Pontos da rodada = perguntas corrigidas cujo crédito é desta rodada
    (inclui pendentes de rodadas anteriores corrigidas agora)."""
    rows = db.execute(
        select(Answer.user_id, Answer.points_awarded, Answer.is_correct, Question.template_key)
        .join(Question, Question.id == Answer.question_id)
        .where(Question.credited_round_id == rnd.id, Question.status.in_(
            [QuestionStatus.graded, QuestionStatus.void, QuestionStatus.deferred, QuestionStatus.published]))
    ).all()
    agg: dict[int, list[int]] = defaultdict(lambda: [0, 0, 0])
    for uid, pts, ok, key in rows:
        a = agg[uid]
        a[0] += pts or 0
        a[1] += 1 if ok else 0
        a[2] += 1 if (ok and key == EXACT_KEY) else 0
    db.execute(delete(RoundScore).where(RoundScore.round_id == rnd.id, RoundScore.user_id.not_in(list(agg) or [0])))
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(list(agg) or [0])))}
    ordered = sorted(agg, key=lambda u: _sort_key(*agg[u], users[u].created_at, u))
    out = []
    for rank, uid in enumerate(ordered, 1):
        rs = db.scalar(select(RoundScore).where(RoundScore.round_id == rnd.id, RoundScore.user_id == uid))
        if rs is None:
            rs = RoundScore(round_id=rnd.id, user_id=uid)
            db.add(rs)
        rs.points, rs.correct_count, rs.exact_score_hits = agg[uid]
        rs.rank = rank
        out.append(rs)
    db.flush()
    return out


# ------------------------------------------------------------------ geral


def recompute_season_ranking(db: Session, season: Season | None = None, *, snapshot_round: Round | None = None):
    """Recalcula o ranking geral (rodadas fechadas). Com `snapshot_round`, grava
    nessa rodada a posição geral resultante e a variação em relação à anterior."""
    season = season or db.scalar(select(Season).where(Season.active.is_(True)))
    if season is None:
        return []
    round_ids = list(db.scalars(select(Round.id).where(Round.season_id == season.id,
                                                       Round.status.in_(SCORED_ROUND_STATUSES))))
    if snapshot_round is not None and snapshot_round.id not in round_ids:
        round_ids.append(snapshot_round.id)
    agg: dict[int, list[int]] = defaultdict(lambda: [0, 0, 0])
    for rs in db.scalars(select(RoundScore).where(RoundScore.round_id.in_(round_ids or [0]))):
        a = agg[rs.user_id]
        a[0] += rs.points
        a[1] += rs.correct_count
        a[2] += rs.exact_score_hits
    # participantes que já responderam algo, mesmo sem rodada fechada, entram com 0
    for uid in db.scalars(select(Answer.user_id).distinct()):
        agg[uid]
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(list(agg) or [0]),
                                                            User.deleted_at.is_(None)))}
    agg = {u: v for u, v in agg.items() if u in users}
    ordered = sorted(agg, key=lambda u: _sort_key(*agg[u], users[u].created_at, u))
    existing = {s.user_id: s for s in db.scalars(select(SeasonScore).where(SeasonScore.season_id == season.id))}
    for uid, s in existing.items():
        if uid not in agg:
            db.delete(s)
    out = []
    for rank, uid in enumerate(ordered, 1):
        s = existing.get(uid)
        if s is None:
            s = SeasonScore(user_id=uid, season_id=season.id)
            db.add(s)
        prev = s.rank
        s.total_points, s.total_correct, s.total_exact = agg[uid]
        if snapshot_round is not None:
            rs = db.scalar(select(RoundScore).where(RoundScore.round_id == snapshot_round.id,
                                                    RoundScore.user_id == uid))
            if rs is not None:
                if rs.season_rank is not None:  # recálculo: posição de antes da rodada já conhecida
                    before = rs.season_rank + rs.season_rank_delta if rs.season_rank_delta is not None else None
                else:
                    before = prev
                    s.prev_rank = prev
                rs.season_rank, rs.season_points = rank, agg[uid][0]
                rs.season_rank_delta = (before - rank) if before else None
        s.rank = rank
        out.append(s)
    db.flush()
    return out


def season_top(db: Session, limit: int = 10) -> list[dict]:
    season = db.scalar(select(Season).where(Season.active.is_(True)))
    if season is None:
        return []
    rows = db.execute(select(SeasonScore, User.display_name).join(User, User.id == SeasonScore.user_id)
                      .where(SeasonScore.season_id == season.id).order_by(SeasonScore.rank).limit(limit)).all()
    return [{"rank": s.rank, "display_name": name, "points": s.total_points, "correct": s.total_correct,
             "exact": s.total_exact} for s, name in rows]
