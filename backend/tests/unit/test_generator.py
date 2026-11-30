from datetime import datetime, timedelta, timezone

from app.domain import generator
from app.domain.templates import REGISTRY
from app.domain.templates.base import GenerationContext, MatchInfo, ScorerInfo

TEAMS = {i: f"Time {i}" for i in range(1, 25)}
KEYS = list(REGISTRY)


def ctx(recent=None, n_matches=10):
    t0 = datetime(2026, 11, 1, 19, tzinfo=timezone.utc)
    ms = [MatchInfo(100 + i, 2 * i + 1, 2 * i + 2, TEAMS[2 * i + 1], TEAMS[2 * i + 2], t0 + timedelta(hours=i),
                    is_classic=(i == 3)) for i in range(n_matches)]
    scorers = [ScorerInfo(500 + i, f"Artilheiro {i}", 2 * i + 1, TEAMS[2 * i + 1], 10 - i) for i in range(6)]
    return GenerationContext(round_number=10, matches=ms, standings=list(range(1, 21)), top_scorers=scorers,
                             team_names=TEAMS, recent_statements=recent or [], config={}, points={})


def test_ten_distinct_and_varied():
    qs = generator.select(ctx(), KEYS, seed=1)
    assert len(qs) == 10
    assert len({q.statement for q in qs}) == 10
    assert len({q.template_key for q in qs}) == 10           # 10 modelos diferentes
    cats = [q.category for q in qs]
    assert cats.count("gols") <= 6 and cats.count("cartoes") >= 1 and cats.count("resultado") >= 2
    assert len({q.answer_type for q in qs}) >= 4


def test_classic_is_highlight():
    qs = generator.select(ctx(), KEYS, seed=1)
    pe = [q for q in qs if q.template_key == "placar_exato"]
    assert not pe or pe[0].params["match_id"] == 103


def test_deterministic():
    a = [q.statement for q in generator.select(ctx(), KEYS, seed=42)]
    b = [q.statement for q in generator.select(ctx(), KEYS, seed=42)]
    assert a == b


def test_no_repeat_from_previous_round_over_a_season():
    history: list[set[str]] = []
    for rnd in range(38):
        qs = generator.select(ctx(recent=history[:3]), KEYS, seed=rnd)
        stmts = {q.statement for q in qs}
        assert len(qs) == 10, f"rodada {rnd}"
        if history:
            assert not (stmts & history[0]), f"repetiu enunciado da rodada anterior na rodada {rnd}"
        history.insert(0, stmts)


def test_replacement_avoids_rejected_and_current():
    c = ctx()
    qs = generator.select(c, KEYS, seed=3)
    rejected = {qs[0].statement}
    current = qs[1:]
    r = generator.replacement(c, KEYS, current, rejected, seed=9)
    assert r is not None
    assert r.statement not in rejected and r.statement not in {q.statement for q in current}


def test_disabled_templates_respected():
    keys = [k for k in KEYS if k != "placar_exato"]
    assert all(q.template_key != "placar_exato" for q in generator.select(ctx(), keys, seed=1))


def test_number_question_max_follows_match_count():
    qs = generator.select(ctx(n_matches=11), ["mandantes_vencem"], seed=1,
                          rules=generator.MixRules(n=1, min_cartoes=0, min_resultado=0))
    assert qs[0].params["max"] == 11
