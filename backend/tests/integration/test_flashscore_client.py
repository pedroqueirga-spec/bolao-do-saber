"""FlashscoreClient: cache em banco, retry com backoff, timeout, fallback."""

import httpx
import pytest
from freezegun import freeze_time

from app.core.config import get_settings
from app.db.models import ApiCache
from app.integrations.flashscore.client import FlashscoreClient
from app.integrations.flashscore.errors import FlashscoreError
from app.integrations.flashscore.replay import ReplayTransport


class FlakyTransport(httpx.BaseTransport):
    """Falha `fail_times` vezes (exceção ou status) e depois delega ao replay."""

    def __init__(self, fail_times: int, failure="timeout"):
        self.fail_times = fail_times
        self.failure = failure
        self.calls = 0
        self.replay = ReplayTransport()

    def handle_request(self, request):
        self.calls += 1
        if self.calls <= self.fail_times:
            if self.failure == "timeout":
                raise httpx.ReadTimeout("timeout", request=request)
            if self.failure == "500":
                return httpx.Response(500, text="erro")
            if self.failure == "upstream":
                return httpx.Response(200, json={"error": "flashscore search failed: ConnectionError"})
        return self.replay.handle_request(request)


def make_client(db, transport, sleeps):
    http = httpx.Client(base_url="http://flashscore.test", transport=transport)
    return FlashscoreClient(db=db, settings=get_settings(), http=http, sleep=sleeps.append)


@pytest.mark.parametrize("failure", ["timeout", "500", "upstream"])
def test_retry_with_exponential_backoff(db, failure):
    sleeps = []
    t = FlakyTransport(fail_times=3, failure=failure)
    client = make_client(db, t, sleeps)
    s = client.summary("0ID26d8N")
    assert t.calls == 4
    assert sleeps == [1.0, 2.0, 4.0]  # base 1s, exponencial
    assert s.home_score == 2


def test_gives_up_after_max_retries_and_logs(db, caplog):
    sleeps = []
    t = FlakyTransport(fail_times=99, failure="500")
    client = make_client(db, t, sleeps)
    with pytest.raises(FlashscoreError):
        client.summary("0ID26d8N")
    assert t.calls == get_settings().flashscore_max_retries
    assert "desistindo" in caplog.text


def test_invalid_parameters_are_not_retried(db):
    sleeps = []
    t = FlakyTransport(fail_times=0)
    t.replay.overrides["standings.json"] = httpx.Response(
        400, json={"error": "Invalid parameters: tournament", "errors": {}})
    client = make_client(db, t, sleeps)
    with pytest.raises(FlashscoreError):
        client.get("/tournaments/standings", {"tournament": "x"})
    assert t.calls == 1 and sleeps == []


def test_cache_hit_avoids_second_call(db, fs, replay):
    fs.summary("0ID26d8N")
    fs.summary("0ID26d8N")
    assert len(replay.calls) == 1
    row = db.get(ApiCache, '/matches/summary?{"match": "0ID26d8N"}')
    assert row is not None and row.payload["id"] == "0ID26d8N"


def test_cache_expires_and_force_refresh(db, fs, replay):
    with freeze_time("2026-11-30 12:00:00"):
        fs.summary("0ID26d8N")
    with freeze_time("2026-11-30 12:00:30"):
        fs.summary("0ID26d8N")
        assert len(replay.calls) == 1
        fs.summary("0ID26d8N", force=True)
        assert len(replay.calls) == 2
    with freeze_time("2026-11-30 12:05:00"):
        fs.summary("0ID26d8N")
        assert len(replay.calls) == 3


def test_stale_cache_used_when_scraper_down(db):
    sleeps = []
    ok = make_client(db, ReplayTransport(), sleeps)
    with freeze_time("2026-11-30 12:00:00"):
        ok.summary("0ID26d8N")
    down = make_client(db, FlakyTransport(fail_times=99, failure="timeout"), sleeps)
    with freeze_time("2026-11-30 13:00:00"):
        s = down.summary("0ID26d8N")
    assert s.home_score == 2


def test_season_matches_reads_all_pages(fs, replay):
    ms = fs.season_matches()
    assert len(ms) == 380  # 370 resultados + 10 da rodada 38
    assert sum("/tournaments/results" in c for c in replay.calls) == 4


def test_timeout_is_configured():
    c = FlashscoreClient(db=None)
    assert c.http.timeout.read == get_settings().flashscore_timeout_seconds


def test_standings_uses_tournament_stage_pair(fs, replay):
    rows = fs.standings()
    assert len(rows) == 20
    assert any("pv7V3RRE%3AhdLUdQGi" in c or "pv7V3RRE:hdLUdQGi" in c for c in replay.calls)


