"""Regras puras sobre rodadas: janela central e rodada efetiva de cada jogo.

O Flashscore mantém o rótulo da rodada original mesmo quando o jogo é
remarcado (ex.: Chapecoense x Vasco, Rodada 21, disputado em 14/11). Pela
regra do bolão, um jogo conta na rodada mais próxima da data em que foi
disputado (vale para adiados e antecipados).
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta


@dataclass(frozen=True)
class Window:
    start: datetime
    end: datetime
    median: datetime

    def distance(self, t: datetime) -> timedelta:
        if t < self.start:
            return self.start - t
        if t > self.end:
            return t - self.end
        return timedelta(0)


def _median(ts: list[datetime]) -> datetime:
    base = min(ts)
    secs = statistics.median((t - base).total_seconds() for t in ts)
    return base + timedelta(seconds=secs)


def core_windows(kickoffs_by_round: dict[int, list[datetime]], outlier_days: float) -> dict[int, Window]:
    """Para cada rodada, a janela [primeiro, último] dos jogos próximos da mediana
    (descarta os remarcados para longe)."""
    tol = timedelta(days=outlier_days)
    out = {}
    for rnd, ts in kickoffs_by_round.items():
        ts = [t for t in ts if t is not None]
        if not ts:
            continue
        med = _median(ts)
        core = [t for t in ts if abs(t - med) <= tol] or ts
        out[rnd] = Window(min(core), max(core), med)
    return out


def effective_round(kickoff: datetime | None, original: int, windows: dict[int, Window],
                    outlier_days: float) -> int | None:
    """Rodada onde o jogo conta. None = sem data (adiado sem remarcação)."""
    if kickoff is None:
        return None
    own = windows.get(original)
    if own is not None and abs(kickoff - own.median) <= timedelta(days=outlier_days):
        return original
    if not windows:
        return original
    # mais próxima; empate de distância -> a rodada posterior
    return min(windows, key=lambda r: (windows[r].distance(kickoff), -r))
