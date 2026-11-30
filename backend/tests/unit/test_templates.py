"""Uma bateria de testes de correção por modelo (seção 4)."""
import pytest

from app.core.errors import AppError
from app.domain.facts import EventFact, MatchFact, RoundFacts
from app.domain.templates import REGISTRY
from app.domain.templates.base import YES_NO, Q
from app.domain.templates.catalog import RESULT_OPTS, parse_bands

# times: 1 FLA, 2 PAL, 3 COR, 4 SAO, 5 GRE, 6 INT
NAMES = {1: "Flamengo", 2: "Palmeiras", 3: "Corinthians", 4: "São Paulo", 5: "Grêmio", 6: "Internacional"}


def G(pid, side="home", kind="goal"):
    return EventFact(kind, side, pid)


def M(id, h, a, hs, as_, events=(), played=True):
    return MatchFact(id, h, a, NAMES[h], NAMES[a], played, hs if played else None, as_ if played else None,
                     tuple(events))


def facts(*ms):
    return RoundFacts(tuple(ms), player_names={10: "Pedro", 11: "Vitor Roque", 12: "Yuri Alberto", 13: "Calleri",
                                               14: "Braithwaite", 15: "Alan Patrick"})


def solve(key, facts_, params=None, options=None, answer_type=None):
    tpl = REGISTRY[key]
    q = Q(answer_type or tpl.answer_type, options, params or {})
    return tpl.solve(q, facts_, {})


def yes(sol):
    return sol.is_correct({"choice": "sim"}) and not sol.is_correct({"choice": "nao"})


def no(sol):
    return sol.is_correct({"choice": "nao"}) and not sol.is_correct({"choice": "sim"})


class TestArtilheiro:
    def test_top_scorer_and_tie(self):
        f = facts(M(1, 1, 2, 2, 2, [G(10), G(10), G(11, "away"), G(11, "away")]), M(2, 3, 4, 1, 0, [G(12)]))
        s = solve("artilheiro_rodada", f, {"single_goal_rule": "any_scorer"})
        assert s.status == "ok" and s.correct == {"player_ids": [10, 11]}
        assert s.is_correct({"player_id": 10}) and s.is_correct({"player_id": 11})
        assert not s.is_correct({"player_id": 12})

    def test_own_goal_does_not_count_penalty_does(self):
        f = facts(M(1, 1, 2, 3, 0, [G(10), G(10, kind="penalty_goal"), G(13, "home", "own_goal")]),
                  M(2, 3, 4, 0, 0))
        s = solve("artilheiro_rodada", f, {"single_goal_rule": "any_scorer"})
        assert s.correct == {"player_ids": [10]} and "2 gols" in s.display

    def test_single_goal_any_scorer(self):
        f = facts(M(1, 1, 2, 1, 1, [G(10), G(11, "away")]))
        s = solve("artilheiro_rodada", f, {"single_goal_rule": "any_scorer"})
        assert s.is_correct({"player_id": 10}) and s.is_correct({"player_id": 11})

    def test_many_tied_scorers_summarized(self):
        f = facts(*[M(i, 1, 2, 1, 0, [G(100 + i)]) for i in range(8)])
        s = solve("artilheiro_rodada", f, {"single_goal_rule": "any_scorer"})
        assert s.display.startswith("Qualquer jogador que marcou: 8 jogadores") and s.is_correct({"player_id": 103})

    def test_single_goal_void_rule(self):
        f = facts(M(1, 1, 2, 1, 0, [G(10)]))
        assert solve("artilheiro_rodada", f, {"single_goal_rule": "void"}).status == "void"

    def test_no_goals_void(self):
        assert solve("artilheiro_rodada", facts(M(1, 1, 2, 0, 0))).status == "void"

    def test_unplayed_match_ignored(self):
        f = facts(M(1, 1, 2, 0, 0, played=False), M(2, 3, 4, 2, 0, [G(12), G(12)]))
        assert solve("artilheiro_rodada", f, {"single_goal_rule": "any_scorer"}).correct == {"player_ids": [12]}


class TestExpulsoes:
    def reds(self):
        return facts(M(1, 1, 2, 0, 0, [G(10, kind="red_card"), G(11, "away", "yellow_card"),
                                       G(11, "away", "second_yellow")]),
                     M(2, 3, 4, 0, 0, [G(12, kind="red_card")]))

    def test_more_than_two_counts_second_yellow(self):
        assert yes(solve("expulsoes", self.reds(), {"min_reds": 3}))
        assert no(solve("expulsoes", self.reds(), {"min_reds": 4}))

    def test_exactly_two_is_not_more_than_two(self):
        f = facts(M(1, 1, 2, 0, 0, [G(10, kind="red_card"), G(11, "away", "red_card")]))
        assert no(solve("expulsoes", f, {"min_reds": 3}))
        assert yes(solve("expulsoes", f, {"min_reds": 1}))


class TestTotalGols:
    bands = parse_bands("0-15,16-20,21-25,26+")
    opts = [{"value": v, "label": v} for v in ("0-15", "16-20", "21-25", "26-")]

    def total(self, n_goals):
        per = [M(i, 1, 2, 3, 0) for i in range(n_goals // 3)]
        rest = n_goals % 3
        if rest:
            per.append(M(99, 3, 4, rest, 0))
        return facts(*per)

    @pytest.mark.parametrize("n,band", [(0, "0-15"), (15, "0-15"), (16, "16-20"), (25, "21-25"), (26, "26-"),
                                        (40, "26-")])
    def test_bands_boundaries(self, n, band):
        s = solve("total_gols", self.total(n), {"bands": self.bands}, self.opts)
        assert s.correct == {"choice": band}

    def test_own_goals_count_unplayed_ignored(self):
        f = facts(M(1, 1, 2, 1, 0, [G(13, "home", "own_goal")]), M(2, 3, 4, 9, 9, played=False))
        assert "1 gol" in solve("total_gols", f, {"bands": self.bands}, self.opts).display


class TestPlacarExato:
    def test_exact(self):
        s = solve("placar_exato", facts(M(7, 1, 3, 2, 1)), {"match_id": 7})
        assert s.is_correct({"home": 2, "away": 1}) and not s.is_correct({"home": 1, "away": 2})
        assert s.display == "Flamengo 2 x 1 Corinthians"

    def test_postponed_is_deferred(self):
        assert solve("placar_exato", facts(M(7, 1, 3, 0, 0, played=False)), {"match_id": 7}).status == "deferred"
        assert solve("placar_exato", facts(), {"match_id": 7}).status == "deferred"


class TestZeroAZero:
    def test_scoreless(self):
        f = facts(M(1, 1, 2, 0, 0), M(2, 3, 4, 1, 0))
        assert yes(solve("zero_a_zero", f, {"metric": "scoreless", "min": 1}))
        assert no(solve("zero_a_zero", f, {"metric": "scoreless", "min": 2}))

    def test_postponed_scoreless_not_counted(self):
        f = facts(M(1, 1, 2, 0, 0, played=False), M(2, 3, 4, 1, 0))
        assert no(solve("zero_a_zero", f, {"metric": "scoreless", "min": 1}))

    def test_margin(self):
        assert yes(solve("zero_a_zero", facts(M(1, 1, 2, 0, 3)), {"metric": "margin", "min": 3}))
        assert no(solve("zero_a_zero", facts(M(1, 1, 2, 4, 2)), {"metric": "margin", "min": 3}))


class TestTimeMaisGols:
    opts = [{"value": str(t), "label": n} for t, n in NAMES.items()]

    def test_scored_with_tie(self):
        f = facts(M(1, 1, 2, 3, 3), M(2, 3, 4, 1, 0))
        s = solve("time_mais_gols", f, {"metric": "scored"}, self.opts)
        assert s.is_correct({"choice": "1"}) and s.is_correct({"choice": "2"}) and not s.is_correct({"choice": "3"})

    def test_conceded(self):
        f = facts(M(1, 1, 2, 4, 0), M(2, 3, 4, 2, 1))
        assert solve("time_mais_gols", f, {"metric": "conceded"}, self.opts).correct == {"choices": ["2"]}


class TestPenalti:
    def test_scored_and_missed(self):
        f = facts(M(1, 1, 2, 1, 0, [G(10, kind="penalty_goal"), G(11, "away", "penalty_missed")]))
        assert yes(solve("gol_penalti", f, {"metric": "scored", "min": 1}))
        assert no(solve("gol_penalti", f, {"metric": "scored", "min": 2}))
        assert yes(solve("gol_penalti", f, {"metric": "missed", "min": 1}))

    def test_missed_penalty_is_not_penalty_goal(self):
        f = facts(M(1, 1, 2, 0, 0, [G(10, kind="penalty_missed")]))
        assert no(solve("gol_penalti", f, {"metric": "scored", "min": 1}))


class TestMandantes:
    def test_counts(self):
        f = facts(M(1, 1, 2, 2, 0), M(2, 3, 4, 0, 1), M(3, 5, 6, 1, 1), M(4, 2, 1, 3, 1))
        assert solve("mandantes_vencem", f, {"metric": "home"}).correct == {"number": 2}
        assert solve("mandantes_vencem", f, {"metric": "away"}).correct == {"number": 1}
        assert solve("mandantes_vencem", f, {"metric": "draw"}).correct == {"number": 1}

    def test_answer_range_validated(self):
        tpl = REGISTRY["mandantes_vencem"]
        q = Q("number", None, {"metric": "home", "min": 0, "max": 10})
        assert tpl.validate_answer(q, {"number": "7"}) == {"number": 7}
        with pytest.raises(AppError, match="entre 0 e 10"):
            tpl.validate_answer(q, {"number": 11})


class TestJogadorMarca:
    def test_scores(self):
        f = facts(M(5, 1, 2, 1, 0, [G(10)]))
        assert yes(solve("jogador_marca", f, {"player_id": 10, "match_id": 5}))
        assert no(solve("jogador_marca", f, {"player_id": 11, "match_id": 5}))

    def test_own_goal_does_not_count(self):
        f = facts(M(5, 1, 2, 0, 1, [G(10, "away", "own_goal")]))
        assert no(solve("jogador_marca", f, {"player_id": 10, "match_id": 5}))

    def test_deferred_when_team_match_postponed(self):
        f = facts(M(5, 1, 2, 0, 0, played=False))
        assert solve("jogador_marca", f, {"player_id": 10, "match_id": 5}).status == "deferred"


class TestHatTrick:
    def test_hat_trick_same_match_only(self):
        spread = facts(M(1, 1, 2, 2, 0, [G(10), G(10)]), M(2, 3, 4, 1, 0, [G(10)]))
        assert no(solve("hat_trick", spread, {"min": 3}))
        assert yes(solve("hat_trick", spread, {"min": 2}))
        ht = facts(M(1, 1, 2, 3, 0, [G(10), G(10, kind="penalty_goal"), G(10)]))
        assert yes(solve("hat_trick", ht, {"min": 3}))

    def test_own_goals_not_hat_trick(self):
        f = facts(M(1, 1, 2, 0, 3, [G(10, "away", "own_goal")] * 3))
        assert no(solve("hat_trick", f, {"min": 3}))


class TestJogoMaisAmarelos:
    opts = [{"value": "1", "label": "a"}, {"value": "2", "label": "b"}, {"value": "3", "label": "c"}]

    def test_second_yellow_counts_and_tie(self):
        f = facts(M(1, 1, 2, 0, 0, [G(10, kind="yellow_card"), G(10, kind="second_yellow")]),
                  M(2, 3, 4, 0, 0, [G(11, kind="yellow_card"), G(12, kind="yellow_card")]),
                  M(3, 5, 6, 0, 0, [G(13, kind="yellow_card")]))
        s = solve("jogo_mais_amarelos", f, {"metric": "yellow"}, self.opts)
        assert s.is_correct({"choice": "1"}) and s.is_correct({"choice": "2"}) and not s.is_correct({"choice": "3"})

    def test_goals_metric_and_void(self):
        f = facts(M(1, 1, 2, 2, 2), M(2, 3, 4, 1, 0), M(3, 5, 6, 0, 0))
        assert solve("jogo_mais_amarelos", f, {"metric": "goals"}, self.opts).correct == {"choices": ["1"]}
        assert solve("jogo_mais_amarelos", f, {"metric": "yellow"}, self.opts).status == "void"


class TestLider:
    @pytest.mark.parametrize("side,hs,as_,expected", [("home", 2, 0, "vitoria"), ("home", 0, 1, "derrota"),
                                                      ("away", 0, 1, "vitoria"), ("away", 1, 1, "empate")])
    def test_outcomes(self, side, hs, as_, expected):
        s = solve("lider_vence", facts(M(9, 1, 2, hs, as_)), {"match_id": 9, "side": side}, RESULT_OPTS)
        assert s.correct == {"choice": expected}

    def test_deferred(self):
        s = solve("lider_vence", facts(M(9, 1, 2, 0, 0, played=False)), {"match_id": 9, "side": "home"}, RESULT_OPTS)
        assert s.status == "deferred"


def test_validate_answer_messages_in_portuguese():
    tpl = REGISTRY["expulsoes"]
    q = Q("yes_no", YES_NO, {})
    assert tpl.validate_answer(q, {"choice": "sim"}) == {"choice": "sim"}
    with pytest.raises(AppError, match="Escolha uma das opções"):
        tpl.validate_answer(q, {"choice": "talvez"})
    with pytest.raises(AppError, match="dois placares"):
        REGISTRY["placar_exato"].validate_answer(Q("score", None, {}), {"home": "x"})


def test_every_template_has_tests_here():
    import inspect
    import sys
    src = inspect.getsource(sys.modules[__name__])
    for key in REGISTRY:
        assert f'"{key}"' in src, f"modelo sem teste de correção: {key}"
