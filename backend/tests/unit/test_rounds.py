from collections import defaultdict
from datetime import datetime, timedelta, timezone

from app.domain.rounds import Window, core_windows, effective_round
from app.integrations.flashscore import adapter
from app.integrations.flashscore.replay import load_fixture

UTC = timezone.utc


def real_season():
    ms = adapter.parse_match_list([load_fixture(f"results_p{p}.json") for p in range(1, 5)]
                                  + [load_fixture("fixtures_p1.json")])
    k = defaultdict(list)
    for m in ms:
        k[m.round_number].append(m.kickoff_at)
    return ms, core_windows(k, 4)


def test_real_rescheduled_matches_go_to_nearest_round():
    ms, w = real_season()
    eff = {(m.home.name, m.away.name): effective_round(m.kickoff_at, m.round_number, w, 4) for m in ms}
    assert eff[("Chapecoense-SC", "Vasco")] == 35        # R21 disputado em 14/11
    assert eff[("Flamengo RJ", "Mirassol")] == 25         # R4 disputado em 02/09
    assert eff[("Chapecoense-SC", "Palmeiras")] == 36     # R37 antecipado para 24/11
    # antecipados da R19 (16-17/07): a R19 continua sendo a mais próxima
    assert eff[("Botafogo RJ", "Santos")] == 19
    assert sum(1 for m in ms if eff[(m.home.name, m.away.name)] != m.round_number) == 10


def test_window_ignores_outliers():
    _, w = real_season()
    assert w[21].end < datetime(2026, 8, 10, tzinfo=UTC)  # 14/11 não estica a janela da R21


def test_tie_goes_to_later_round():
    d = lambda day: datetime(2026, 5, day, 20, tzinfo=UTC)  # noqa: E731
    w = {10: Window(d(1), d(2), d(1)), 11: Window(d(10), d(11), d(10))}
    assert effective_round(d(6) + timedelta(hours=12), 10, w, 1) == 11  # 4,5 dias de cada lado
    assert effective_round(d(5), 10, w, 1) == 10


def test_no_date_means_pending():
    assert effective_round(None, 5, {}, 4) is None


def test_nearest_round_even_when_rounds_are_close_together():
    """Rodadas de meio de semana: 3 dias da mediana da original, mas 2h da janela da seguinte."""
    d = lambda day, h=20: datetime(2026, 11, day, h, tzinfo=UTC)  # noqa: E731
    w = {37: Window(d(26), d(29, 22), d(29)), 38: Window(datetime(2026, 12, 3, 0, 30, tzinfo=UTC),
                                                          datetime(2026, 12, 3, 0, 30, tzinfo=UTC),
                                                          datetime(2026, 12, 3, 0, 30, tzinfo=UTC))}
    assert effective_round(datetime(2026, 12, 3, 2, 30, tzinfo=UTC), 37, w, 4) == 38
    assert effective_round(d(28), 37, w, 4) == 37
