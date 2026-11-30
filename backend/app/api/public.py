"""Telas públicas: rankings e regulamento."""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.db.models import QuestionTemplate, RoundScore, Season, SeasonScore, User
from app.db.session import get_db
from app.services import answers, presenters

router = APIRouter(prefix="/api", tags=["público"])


def _page(stmt, page: int, size: int):
    return stmt.offset((page - 1) * size).limit(size)


@router.get("/ranking")
def season_ranking(q: str | None = Query(default=None, max_length=30), page: int = Query(1, ge=1),
                   size: int = Query(50, ge=1, le=100), db: Session = Depends(get_db)):
    season = db.scalar(select(Season).where(Season.active.is_(True)))
    if season is None:
        return {"items": [], "total": 0}
    base = select(SeasonScore, User.display_name).join(User, User.id == SeasonScore.user_id) \
        .where(SeasonScore.season_id == season.id)
    if q:
        base = base.where(func.lower(User.display_name).contains(q.strip().lower()))
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(_page(base.order_by(SeasonScore.rank), page, size)).all()
    return {"total": total, "page": page, "items": [
        {"rank": s.rank, "display_name": n, "points": s.total_points, "correct": s.total_correct,
         "exact": s.total_exact, "delta": (s.prev_rank - s.rank) if s.prev_rank else None} for s, n in rows]}


@router.get("/ranking/rodada/{number}")
def round_ranking(number: int, q: str | None = Query(default=None, max_length=30), page: int = Query(1, ge=1),
                  size: int = Query(50, ge=1, le=100), db: Session = Depends(get_db)):
    rnd = answers.get_round_by_number(db, number)
    base = select(RoundScore, User.display_name).join(User, User.id == RoundScore.user_id) \
        .where(RoundScore.round_id == rnd.id)
    if q:
        base = base.where(func.lower(User.display_name).contains(q.strip().lower()))
    total = db.scalar(select(func.count()).select_from(base.subquery()))
    rows = db.execute(_page(base.order_by(RoundScore.rank), page, size)).all()
    return {"round": presenters.round_out(rnd), "total": total, "page": page, "items": [
        {"rank": s.rank, "display_name": n, "points": s.points, "correct": s.correct_count,
         "exact": s.exact_score_hits} for s, n in rows]}


@router.get("/rules")
def rules(db: Session = Depends(get_db)):
    """Dados variáveis do regulamento (o texto fixo está no frontend)."""
    s = get_settings()
    return {
        "app_name": s.app_name,
        "questions_per_round": s.questions_per_round,
        "top_scorer_single_goal_rule": s.top_scorer_single_goal_rule,
        "total_goals_bands": s.total_goals_bands,
        "timezone": s.timezone,
        "points": [{"name": t.name, "points": t.default_points}
                   for t in db.scalars(select(QuestionTemplate).where(QuestionTemplate.enabled.is_(True))
                                       .order_by(QuestionTemplate.default_points.desc(), QuestionTemplate.name))],
    }
