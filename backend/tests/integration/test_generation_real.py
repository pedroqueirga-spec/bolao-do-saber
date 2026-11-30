"""Rodada 37 real do Brasileirão 2026: gerar rascunho e corrigir com dados reais."""
import pytest
from sqlalchemy import select

from app.db.models import Match, Question, QuestionStatus, Round, RoundMatch, RoundStatus
from app.domain.templates import REGISTRY
from app.integrations.flashscore.replay import load_fixture
from app.services import catalog, generation, sync
from app.services.facts_builder import facts_for_round, solve_question
from app.services.templates_seed import seed_templates


@pytest.fixture
def season(db, fs):
    catalog.seed_teams(db)
    catalog.import_squads(db, fs)
    seed_templates(db)
    sync.sync_calendar(db, fs)
    for m in db.scalars(select(Match).join(Round, Round.id == Match.original_round_id)
                        .where(Round.number.in_([34, 35, 37]))):
        sync.sync_match_events(db, fs, m)
    return db


def r(db, n):
    return db.scalar(select(Round).where(Round.number == n))


def raw_round(n):
    seen = {}
    for p in range(1, 5):
        for m in load_fixture(f"results_p{p}.json")["matches"]:
            seen[m["id"]] = m
    return [m for m in seen.values() if m["round"] == f"Round {n}"]


def test_round_37_draft(season, db):
    rnd = r(db, 37)
    qs = generation.generate_draft(db, rnd)
    assert len(qs) == 10 and len({q.statement for q in qs}) == 10
    assert rnd.status == RoundStatus.in_review
    assert all(q.status == QuestionStatus.draft and q.lock_at is not None for q in qs)
    # Chapecoense x Palmeiras (R37) foi antecipado para 24/11 -> conta na R36, não na R37
    in_set = db.scalars(select(RoundMatch.match_id).where(RoundMatch.round_id == rnd.id)).all()
    assert len(in_set) == 9
    # perguntas de rodada travam no 1º jogo; de jogo, no início daquele jogo
    for q in qs:
        if REGISTRY[q.template_key].scope == "round":
            assert q.lock_at == rnd.first_kickoff
        else:
            assert q.lock_at == min(m.kickoff_at for m in q.matches)


def test_round_37_grading_matches_raw_data(season, db):
    rnd = r(db, 37)
    generation.generate_draft(db, rnd)
    facts = facts_for_round(db, rnd)
    raw = [m for m in raw_round(37) if m["id"] != "OzJP5JI5"]  # Chape x Palmeiras foi para a R36
    assert len(raw) == 9
    assert facts.total_goals() == sum(m["home_score"] + m["away_score"] for m in raw)
    assert facts.results()["home"] == sum(1 for m in raw if m["home_score"] > m["away_score"])
    reds = sum(1 for m in raw for p in load_fixture(f"summary/{m['id']}.json")["periods"]
               for i in p["incidents"] if i["type"] == "Red Card")
    assert facts.red_cards() == reds
    for q in db.scalars(select(Question).where(Question.round_id == rnd.id)):
        sol = solve_question(db, q, facts)
        assert sol.status in ("ok", "void"), (q.statement, sol)
        if sol.status == "ok":
            assert sol.display


def test_every_template_solvable_on_real_round(season, db):
    """Força todos os modelos/variantes na R37 e corrige: nenhum pode quebrar."""
    rnd = r(db, 37)
    matches = generation.round_candidate_matches(db, rnd)
    generation.snapshot_round_matches(db, rnd, matches)
    ctx = generation.build_context(db, rnd, matches)
    facts = facts_for_round(db, rnd)
    n = 0
    for key, tpl in REGISTRY.items():
        for d in tpl.variants(ctx, None):
            q = generation.save_draft(db, rnd, d, None)
            sol = solve_question(db, q, facts)
            assert sol.status in ("ok", "void"), (d.statement, sol.reason)
            n += 1
    assert n >= 25


def test_round_38_scheduled_questions_lock_and_are_deferred_until_played(season, db):
    rnd = r(db, 38)
    qs = generation.generate_draft(db, rnd)
    assert len(qs) == 10
    for q in qs:
        if REGISTRY[q.template_key].scope == "match":
            assert solve_question(db, q).status == "deferred"


def test_cannot_regenerate_after_publish(season, db):
    from app.core.errors import AppError
    rnd = r(db, 37)
    generation.generate_draft(db, rnd)
    with pytest.raises(AppError, match="já existe"):
        generation.generate_draft(db, rnd)
    generation.generate_draft(db, rnd, force=True)
    rnd.status = RoundStatus.published
    with pytest.raises(AppError, match="já foi publicada"):
        generation.generate_draft(db, rnd, force=True)


def test_no_repeat_consecutive_real_rounds(season, db):
    a = {q.statement for q in generation.generate_draft(db, r(db, 37))}
    b = {q.statement for q in generation.generate_draft(db, r(db, 38))}
    assert not (a & b)
