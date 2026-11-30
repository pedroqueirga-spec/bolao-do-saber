"""Testes de contrato do adapter com respostas REAIS gravadas do scraper
(Brasileirão 2026). Se o formato do scraper mudar, estes testes quebram."""
import copy

import pytest

from app.integrations.flashscore import adapter
from app.integrations.flashscore.errors import FlashscoreFormatError
from app.integrations.flashscore.replay import load_fixture


def kinds(summary, kind):
    return [e for e in summary.events if e.kind == kind]


class TestMatchList:
    def test_results_pages_are_deduplicated(self):
        pages = [load_fixture(f"results_p{p}.json") for p in range(1, 5)]
        raw = sum(len(p["matches"]) for p in pages)
        matches = adapter.parse_match_list(pages)
        assert raw == 379  # a paginação do scraper repete jogos
        assert len(matches) == 370 == pages[0]["count"]

    def test_round_number_status_and_teams(self):
        m = next(x for x in adapter.parse_match_list([load_fixture("results_p1.json")])
                 if x.flashscore_id == "UDcjiK3C")
        assert m.round_number == 37
        assert m.status == "finished"
        assert (m.home.name, m.away.name) == ("Atletico-MG", "Vasco")
        assert (m.home_score, m.away_score) == (0, 2)
        assert m.kickoff_at.isoformat() == "2026-11-29T22:30:00+00:00"
        assert m.finished_at is not None

    def test_fixtures_are_scheduled_round_38(self):
        ms = adapter.parse_match_list([load_fixture("fixtures_p1.json")])
        assert len(ms) == 10
        assert {m.round_number for m in ms} == {38}
        assert {m.status for m in ms} == {"scheduled"}
        assert all(m.home_score is None for m in ms)

    @pytest.mark.parametrize("stage_id,stage,expected", [
        (4, "Postponed", "postponed"), (5, "Cancelled", "cancelled"),
        (36, "Interrupted", "interrupted"), (37, "Abandoned", "abandoned"),
        (54, "Awarded", "awarded"), (12, "1st Half", "live"), (42, "Awaiting updates", "live"),
        (None, "Postponed", "postponed"), (999, "Postponed", "postponed"),
    ])
    def test_status_mapping(self, stage_id, stage, expected):
        assert adapter.map_status({"stage_id": stage_id, "stage": stage, "status": "scheduled"}) == expected

    def test_unknown_status_raises_format_error(self):
        with pytest.raises(FlashscoreFormatError):
            adapter.map_status({"stage_id": 999, "stage": "???", "status": "???"})

    def test_missing_required_field_breaks_only_adapter(self):
        page = copy.deepcopy(load_fixture("fixtures_p1.json"))
        del page["matches"][0]["home"]
        with pytest.raises(FlashscoreFormatError, match="home"):
            adapter.parse_match_list([page])

    def test_scraper_error_payload(self):
        with pytest.raises(FlashscoreFormatError, match="scraper respondeu erro"):
            adapter.parse_match_list([{"error": "boom"}])

    def test_matches_by_day_filters_competition(self):
        ms = adapter.parse_matches_by_day(load_fixture("matches_by_day_2026-12-02.json"), "/football/brazil/serie-a/")
        assert len(ms) == 10
        assert all(m.round_number is None for m in ms)


class TestSummary:
    def test_penalty_goal_has_running_score(self):
        # Flamengo 2 x 1 Athletico-PR (R35): Jorginho converte pênalti aos 27'
        s = adapter.parse_summary(load_fixture("summary/0ID26d8N.json"))
        pens = kinds(s, "penalty_goal")
        assert [(e.player.name, e.minute, e.side) for e in pens] == [("Jorginho", "27'", "home")]
        assert s.consistent

    def test_missed_and_scored_penalty_and_own_goal(self):
        # Chapecoense 1 x 2 Mirassol (R34): pênalti perdido 20', convertido 45+4', gol contra 57'
        s = adapter.parse_summary(load_fixture("summary/hhAf8IwB.json"))
        assert [e.minute for e in kinds(s, "penalty_missed")] == ["20'"]
        assert [e.minute for e in kinds(s, "penalty_goal")] == ["45+4'"]
        og = kinds(s, "own_goal")
        assert len(og) == 1 and og[0].side == "away"
        assert s.goals_by_side == {"home": 1, "away": 2}
        assert s.consistent

    def test_missed_penalty_not_counted_as_goal(self):
        # Cruzeiro 3 x 2 Bahia (R34): pênalti sem placar parcial = perdido
        s = adapter.parse_summary(load_fixture("summary/vVoR6526.json"))
        assert len(kinds(s, "penalty_missed")) == 1
        assert kinds(s, "penalty_goal") == []
        assert s.goals_by_side == {"home": 3, "away": 2}

    def test_own_goal_side_is_beneficiary(self):
        # Vitória 0 x 4 Palmeiras (R21): Fabiano (Vitória) faz contra -> gol do visitante
        s = adapter.parse_summary(load_fixture("summary/lCVf7Sam.json"))
        og = kinds(s, "own_goal")
        assert [(e.player.name, e.side) for e in og] == [("Fabiano", "away")]
        assert len(kinds(s, "red_card")) + len(kinds(s, "second_yellow")) == 2
        assert s.consistent

    def test_red_card_for_bench_player_counts(self):
        # São Paulo 0 x 0 Corinthians: Matheus Pereira expulso no banco + Yuri Alberto
        s = adapter.parse_summary(load_fixture("summary/6NbvG9uK.json"))
        names = sorted(e.player.name for e in s.events if e.kind in ("red_card", "second_yellow"))
        assert names == ["Pereira M.", "Yuri Alberto"]

    def test_substitutions_are_ignored(self):
        s = adapter.parse_summary(load_fixture("summary/0ID26d8N.json"))
        assert all(e.raw["type"] != "Substitution - Out" for e in s.events)

    def test_all_recorded_summaries_reconcile_with_score(self):
        import glob
        import os
        from app.integrations.flashscore.replay import FIXTURES_DIR
        files = glob.glob(os.path.join(FIXTURES_DIR, "summary", "*.json"))
        assert len(files) == 40
        for f in files:
            s = adapter.parse_summary(load_fixture("summary/" + os.path.basename(f)))
            assert s.consistent, f

    def _synthetic(self, incidents, period="2nd Half", home=0, away=0):
        return {"id": "X", "status": "finished", "stage": "Finished", "stage_id": 3,
                "home_score": home, "away_score": away,
                "periods": [{"period": period, "incidents": incidents}]}

    def test_second_yellow_detected(self):
        p = {"id": "p1", "name": "Fulano"}
        s = adapter.parse_summary(self._synthetic([
            {"type": "Yellow Card", "team": "home", "minute": "10'", "player": p},
            {"type": "Red Card", "team": "home", "minute": "70'", "player": p},
            {"type": "Red Card", "team": "away", "minute": "80'", "player": {"id": "p2", "name": "Beltrano"}},
        ]))
        assert [e.kind for e in s.events] == ["yellow_card", "second_yellow", "red_card"]

    def test_extra_time_and_shootout_ignored(self):
        payload = self._synthetic([])
        payload["periods"] = [
            {"period": "2nd Half", "incidents": [
                {"type": "Goal", "team": "home", "minute": "50'", "player": {"id": "a", "name": "A"},
                 "home_score": 1, "away_score": 0}]},
            {"period": "Extra Time", "incidents": [
                {"type": "Goal", "team": "away", "minute": "100'", "player": {"id": "b", "name": "B"},
                 "home_score": 1, "away_score": 1}]},
            {"period": "Penalties", "incidents": [
                {"type": "Penalty Awarded", "team": "home", "player": {"id": "c", "name": "C"},
                 "home_score": 2, "away_score": 1}]},
        ]
        s = adapter.parse_summary(payload)
        assert [e.kind for e in s.events] == ["goal"]

    def test_unknown_incident_is_logged_not_fatal(self, caplog):
        s = adapter.parse_summary(self._synthetic([{"type": "Something New", "team": "home"}]))
        assert s.events == ()
        assert "desconhecido" in caplog.text

    def test_periods_missing_raises(self):
        with pytest.raises(FlashscoreFormatError):
            adapter.parse_summary({"id": "X", "status": "finished", "stage_id": 3})


class TestCatalogPayloads:
    def test_squad_excludes_coach_and_maps_positions(self):
        sq = adapter.parse_squad(load_fixture("squads/2RABlYFn.json"))  # Vasco
        assert sq.team.name == "Vasco"
        assert all(p.name != "Emanuel Pedro" for p in sq.players)  # técnico
        assert {p.position for p in sq.players} <= {"Goleiro", "Defensor", "Meio-campista", "Atacante"}

    def test_squad_known_name_from_slug(self):
        sq = adapter.parse_squad(load_fixture("squads/EV9L3kU4.json"))  # Fluminense
        hulk = next(p for p in sq.players if p.flashscore_id == "lKBIrwVE")
        assert hulk.known_name == "hulk"

    def test_standings_20_teams_sorted(self):
        rows = adapter.parse_standings(load_fixture("standings.json"))
        assert len(rows) == 20
        assert rows[0].rank == 1 and rows[0].team.name == "Flamengo RJ"

    def test_player_details(self):
        d = adapter.parse_player_details(load_fixture("details/player_foizdExt.json"))
        assert d.full_name == "Giorgian de Arrascaeta"
        assert d.position == "Meio-campista"
        assert d.team_flashscore_id == "WjxY29qB"

    def test_tournament(self):
        t = adapter.parse_tournament(load_fixture("tournament_details.json"))
        assert (t.tournament_id, t.stage_id, t.season_year) == ("pv7V3RRE", "hdLUdQGi", 2026)

    def test_top_scorers_sorted_by_goals(self):
        ts = adapter.parse_top_scorers(load_fixture("top_scorers.json"))
        assert ts and all(a.goals >= b.goals for a, b in zip(ts, ts[1:]))
