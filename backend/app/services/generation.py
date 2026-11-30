"""Geração do rascunho de perguntas de uma rodada."""
from __future__ import annotations

import logging
from collections import Counter

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.cli.seed_data import CLASSICOS
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.timeutil import fmt_local, now
from app.db.models import (
    EventKind, Match, MatchEvent, MatchStatus, Player, Question, QuestionMatch, QuestionStatus,
    QuestionTemplate, Round, RoundMatch, RoundStatus, Team, User,
)
from app.domain import generator
from app.domain.templates.base import Draft, GenerationContext, MatchInfo, ScorerInfo
from app.services.audit import audit
from app.services.emails import queue_admin

log = logging.getLogger("generation")
FINAL = (MatchStatus.finished, MatchStatus.awarded)


# ------------------------------------------------------------------ contexto


def round_candidate_matches(db: Session, rnd: Round) -> list[Match]:
    """Jogos que compõem a rodada no momento da geração: os que contam nela
    (rodada efetiva), incluindo jogos remarcados de outras rodadas."""
    return list(db.scalars(select(Match).where(
        Match.effective_round_id == rnd.id,
        Match.status.not_in([MatchStatus.cancelled, MatchStatus.postponed]),
    ).order_by(Match.kickoff_at, Match.id)))


def standings_before(db: Session, season_id: int, before) -> list[int]:
    """Classificação calculada pelos resultados anteriores (critérios: pontos,
    vitórias, saldo, gols pró)."""
    pts, wins, gd, gf = Counter(), Counter(), Counter(), Counter()
    teams = set(db.scalars(select(Team.id)))
    for m in db.scalars(select(Match).where(Match.season_id == season_id, Match.status.in_(FINAL),
                                            Match.kickoff_at < before)):
        h, a = m.home_score or 0, m.away_score or 0
        for t, f, c in ((m.home_team_id, h, a), (m.away_team_id, a, h)):
            gf[t] += f
            gd[t] += f - c
            if f > c:
                pts[t] += 3
                wins[t] += 1
            elif f == c:
                pts[t] += 1
    return sorted(teams, key=lambda t: (-pts[t], -wins[t], -gd[t], -gf[t], t))


def top_scorers_before(db: Session, season_id: int, before, limit: int = 15) -> list[ScorerInfo]:
    rows = db.execute(
        select(MatchEvent.player_id).join(Match, Match.id == MatchEvent.match_id)
        .where(Match.season_id == season_id, Match.kickoff_at < before,
               MatchEvent.kind.in_([EventKind.goal, EventKind.penalty_goal]),
               MatchEvent.player_id.is_not(None))
    ).scalars().all()
    counts = Counter(rows)
    out = []
    for pid, goals in counts.most_common():
        p = db.get(Player, pid)
        if p and p.team and p.active:
            out.append(ScorerInfo(pid, p.full_name or p.name, p.team_id, p.team.name, goals))
        if len(out) >= limit:
            break
    return out


def events_coverage(db: Session, season_id: int, before) -> float:
    """Fração dos jogos encerrados antes da data que têm eventos gravados."""
    from sqlalchemy import func
    base = select(func.count()).select_from(Match).where(
        Match.season_id == season_id, Match.status.in_(FINAL), Match.kickoff_at < before)
    total = db.scalar(base) or 0
    with_events = db.scalar(base.where(Match.events_synced_at.is_not(None))) or 0
    return with_events / total if total else 1.0


def top_scorers_from_flashscore(db: Session, fs, limit: int = 15) -> list[ScorerInfo]:
    out = []
    for s in fs.top_scorers():
        p = db.scalar(select(Player).where(Player.flashscore_id == s.player.flashscore_id))
        if p and p.team and p.active:
            out.append(ScorerInfo(p.id, p.full_name or p.name, p.team_id, p.team.name, s.goals))
        if len(out) >= limit:
            break
    return out


def recent_statements(db: Session, rnd: Round, k: int) -> list[set[str]]:
    out = []
    for n in range(rnd.number - 1, max(rnd.number - 1 - k, 0), -1):
        prev = db.scalar(select(Round).where(Round.season_id == rnd.season_id, Round.number == n))
        if prev is None:
            out.append(set())
            continue
        out.append(set(db.scalars(select(Question.statement).where(
            Question.round_id == prev.id, Question.status != QuestionStatus.rejected))))
    return out


def build_context(db: Session, rnd: Round, matches: list[Match] | None = None, fs=None) -> GenerationContext:
    s = get_settings()
    matches = matches if matches is not None else round_candidate_matches(db, rnd)
    if not matches:
        raise AppError(f"A Rodada {rnd.number} não tem jogos confirmados.")
    first = min(m.kickoff_at for m in matches if m.kickoff_at)
    infos = [MatchInfo(m.id, m.home_team_id, m.away_team_id, m.home_team.name, m.away_team.name, m.kickoff_at,
                       frozenset({m.home_team.name, m.away_team.name}) in CLASSICOS) for m in matches]
    scorers = top_scorers_before(db, rnd.season_id, first)
    if (len(scorers) < 5 or events_coverage(db, rnd.season_id, first) < 0.9) and fs is not None:
        try:
            scorers = top_scorers_from_flashscore(db, fs)
        except Exception as exc:  # noqa: BLE001
            log.warning("artilharia do Flashscore indisponível: %s", exc)
    points = {t.key: t.default_points for t in db.scalars(select(QuestionTemplate))}
    return GenerationContext(
        round_number=rnd.number, matches=infos, standings=standings_before(db, rnd.season_id, first),
        top_scorers=scorers, team_names={t.id: t.name for t in db.scalars(select(Team))},
        recent_statements=recent_statements(db, rnd, max(1, s.history_rounds_no_repeat)),
        config={"top_scorer_single_goal_rule": s.top_scorer_single_goal_rule,
                "total_goals_bands": s.total_goals_bands, "exact_score_points": s.exact_score_points},
        points=points,
    )


def enabled_templates(db: Session) -> list[str]:
    rows = db.scalars(select(QuestionTemplate).where(QuestionTemplate.enabled.is_(True))).all()
    return [r.key for r in rows] if rows else []


# ------------------------------------------------------------------ gravação


def lock_time(db: Session, rnd: Round, d: Draft):
    if d.match_ids:
        kicks = [db.get(Match, i).kickoff_at for i in d.match_ids]
        return min(k for k in kicks if k)
    return rnd.first_kickoff


def save_draft(db: Session, rnd: Round, d: Draft, position: int | None, *, manual: bool = False,
               status: QuestionStatus = QuestionStatus.draft) -> Question:
    q = Question(round_id=rnd.id, credited_round_id=rnd.id, template_key=d.template_key, position=position,
                 statement=d.statement, answer_type=d.answer_type, options=d.options, params=d.params,
                 rule_text=d.rule_text, points=d.points, lock_at=lock_time(db, rnd, d), status=status,
                 is_manual=manual)
    db.add(q)
    db.flush()
    for mid in d.match_ids:
        db.add(QuestionMatch(question_id=q.id, match_id=mid))
    db.flush()
    db.refresh(q)
    return q


def snapshot_round_matches(db: Session, rnd: Round, matches: list[Match]) -> None:
    db.execute(delete(RoundMatch).where(RoundMatch.round_id == rnd.id))
    for m in matches:
        db.add(RoundMatch(round_id=rnd.id, match_id=m.id))
    kicks = [m.kickoff_at for m in matches if m.kickoff_at]
    rnd.first_kickoff, rnd.last_kickoff = min(kicks), max(kicks)
    db.flush()


def generate_draft(db: Session, rnd: Round, *, fs=None, actor: User | None = None, force: bool = False,
                   seed: int | None = None) -> list[Question]:
    s = get_settings()
    if rnd.status not in (RoundStatus.scheduled, RoundStatus.in_review):
        raise AppError("Esta rodada já foi publicada; o rascunho não pode ser refeito.")
    existing = db.scalars(select(Question).where(Question.round_id == rnd.id)).all()
    if existing and not force:
        raise AppError("O rascunho desta rodada já existe.")
    for q in existing:
        db.delete(q)
    db.flush()
    matches = round_candidate_matches(db, rnd)
    ctx = build_context(db, rnd, matches, fs=fs)
    snapshot_round_matches(db, rnd, matches)
    drafts = generator.select(ctx, enabled_templates(db), seed=seed if seed is not None else rnd.id * 7919,
                              rules=generator.MixRules(n=s.questions_per_round))
    if len(drafts) < s.questions_per_round:
        log.warning("Rodada %s: só %s perguntas geradas", rnd.number, len(drafts))
    questions = [save_draft(db, rnd, d, i + 1) for i, d in enumerate(drafts)]
    rnd.status = RoundStatus.in_review
    rnd.draft_generated_at = now()
    audit(db, actor=actor, action="round.draft_generated", entity="round", entity_id=rnd.id,
          after={"questions": [q.statement for q in questions], "matches": [m.id for m in matches]})
    queue_admin(db, template="draft_ready", dedupe_key=f"draft_ready:{rnd.id}:{rnd.draft_generated_at.isoformat()}",
                context={"round_number": rnd.number, "first_kickoff": fmt_local(rnd.first_kickoff),
                         "questions": [q.statement for q in questions],
                         "link": f"{s.public_base_url}/admin/rodadas/{rnd.id}"})
    return questions


def replacement_draft(db: Session, rnd: Round, current: list[Question], rejected: set[str],
                      fs=None) -> Draft | None:
    matches = list(db.scalars(select(Match).join(RoundMatch, RoundMatch.match_id == Match.id)
                              .where(RoundMatch.round_id == rnd.id).order_by(Match.kickoff_at)))
    ctx = build_context(db, rnd, matches, fs=fs)
    cur = [Draft(q.template_key, q.statement, q.answer_type, q.options, q.params, q.points, q.rule_text,
                 [m.id for m in q.matches], "", _category(q.template_key, q.params)) for q in current]
    return generator.replacement(ctx, enabled_templates(db), cur, rejected,
                                 seed=rnd.id * 31 + len(rejected) + len(current))


def _category(key: str, params: dict) -> str:
    from app.domain.templates import REGISTRY
    if key == "jogo_mais_amarelos" and params.get("metric") == "goals":
        return "gols"
    return REGISTRY[key].category


