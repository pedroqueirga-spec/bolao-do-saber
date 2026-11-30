from datetime import timedelta

from freezegun import freeze_time
from sqlalchemy import func, select

from app.db.models import EventKind, Match, MatchStatus, Round, Team
from app.integrations.flashscore.replay import load_fixture
from app.services import catalog, sync


def setup_season(db, fs):
    catalog.seed_teams(db)
    return sync.sync_calendar(db, fs)


def match(db, fs_id):
    return db.scalar(select(Match).where(Match.flashscore_id == fs_id))


def test_calendar_creates_38_rounds_380_matches(db, fs):
    res = setup_season(db, fs)
    assert res["matches"] == 380
    assert db.scalar(select(func.count()).select_from(Round)) == 38
    assert db.scalar(select(func.count()).select_from(Team)) == 20  # nenhum clube estranho criado
    r38 = db.scalar(select(Round).where(Round.number == 38))
    assert r38.first_kickoff.isoformat() == "2026-12-03T00:30:00+00:00"


def test_effective_round_assigned_for_rescheduled(db, fs):
    setup_season(db, fs)
    chape_vasco = db.scalar(select(Match).join(Match.home_team).where(Team.flashscore_id == "jcQV3XP6")
                            .where(Match.away_team.has(Team.flashscore_id == "2RABlYFn")))
    orig = db.get(Round, chape_vasco.original_round_id)
    eff = db.get(Round, chape_vasco.effective_round_id)
    assert (orig.number, eff.number) == (21, 35)


def test_postponed_without_date_has_no_effective_round(db, fs, replay):
    setup_season(db, fs)
    page = load_fixture("fixtures_p1.json")
    page["matches"][0].update(stage_id=4, stage="Postponed")
    replay.overrides["fixtures_p1.json"] = page
    sync.sync_calendar(db, fs, force=True)
    m = match(db, page["matches"][0]["id"])
    assert m.status == MatchStatus.postponed and m.effective_round_id is None


def test_store_summary_events_and_players(db, fs):
    setup_season(db, fs)
    catalog.import_squads(db, fs)
    m = match(db, "hhAf8IwB")  # Chapecoense 1 x 2 Mirassol
    assert sync.sync_match_events(db, fs, m) is True
    kinds = [e.kind for e in m.events]
    assert kinds.count(EventKind.penalty_goal) == 1 and kinds.count(EventKind.penalty_missed) == 1
    og = next(e for e in m.events if e.kind == EventKind.own_goal)
    assert og.side == "away" and og.player_id is not None
    assert sync.sync_match_events(db, fs, m) is False  # sem mudança


def test_stability_recheck_two_hours_after_final_whistle(db, fs, replay):
    setup_season(db, fs)
    m = match(db, "0ID26d8N")
    m.finished_at = m.kickoff_at + timedelta(hours=2)
    with freeze_time(m.finished_at + timedelta(minutes=5)):
        sync.sync_match_events(db, fs, m)
        assert sync.recheck_finished(db, fs) == {"stable": 0, "changed": 0}  # ainda não deu 2h
    # súmula corrigida depois do jogo: muda o autor de um gol
    corrected = load_fixture("summary/0ID26d8N.json")
    inc = next(i for p in corrected["periods"] for i in p["incidents"] if i["type"] == "Goal")
    inc["player"] = {"id": "novoID", "name": "Autor Corrigido"}
    replay.overrides["summary/0ID26d8N.json"] = corrected
    with freeze_time(m.finished_at + timedelta(hours=2, minutes=10)):
        assert sync.recheck_finished(db, fs) == {"stable": 0, "changed": 1}
        assert m.stable_at is None
    with freeze_time(m.finished_at + timedelta(hours=4, minutes=20)):
        assert sync.recheck_finished(db, fs) == {"stable": 1, "changed": 0}
        assert m.stable_at is not None
        assert any(e.player_name == "Autor Corrigido" for e in m.events)


def test_poll_live_updates_status(db, fs, replay):
    setup_season(db, fs)
    day = load_fixture("matches_by_day_2026-12-02.json")
    comp = next(c for c in day["competitions"] if c["competition"].get("link", "").endswith("/brazil/serie-a/"))
    comp["matches"][0].update(status="live", stage="1st Half", stage_id=12, home_score=1, away_score=0)
    replay.overrides["matches_by_day_2026-12-02.json"] = day
    replay.overrides[f"summary/{comp['matches'][0]['id']}.json"] = {
        "id": comp["matches"][0]["id"], "status": "live", "stage": "1st Half", "stage_id": 12,
        "home_score": 1, "away_score": 0, "periods": [{"period": "1st Half", "incidents": [
            {"type": "Goal", "team": "home", "minute": "10'", "player": {"id": "x1", "name": "Fulano"},
             "home_score": 1, "away_score": 0}]}]}
    with freeze_time("2026-12-03 00:45:00"):
        res = sync.poll_live(db, fs)
    assert res["active"] == 10 and res["updated"] == 1
    m = match(db, comp["matches"][0]["id"])
    assert m.status == MatchStatus.live and m.home_score == 1 and len(m.events) == 1


def test_poll_live_idle_outside_match_window(db, fs, replay):
    setup_season(db, fs)
    n = len(replay.calls)
    with freeze_time("2026-12-01 10:00:00"):
        assert sync.poll_live(db, fs) == {"active": 0}
    assert len(replay.calls) == n  # não consulta o scraper sem necessidade


def test_first_sync_only_reports_real_moves(db, fs):
    res = setup_season(db, fs)
    assert res["moved"] == 10  # só os 10 jogos remarcados da temporada real
    assert sync.sync_calendar(db, fs)["moved"] == 0  # idempotente
