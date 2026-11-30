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
    clean = {r: [t for t in ts if t is not None] for r, ts in kickoffs_by_round.items()}
    medians = {r: _median(ts) for r, ts in clean.items() if ts}
    out = {}
    for rnd, med in medians.items():
        others = [m for r, m in medians.items() if r != rnd]

        def is_core(t, med=med, others=others):
            # perto da própria mediana E mais perto dela do que da mediana de outra rodada
            # (rodadas de meio de semana ficam a 3 dias uma da outra)
            return abs(t - med) <= tol and all(abs(t - med) <= abs(t - o) for o in others)

        core = [t for t in clean[rnd] if is_core(t)] or clean[rnd]
        out[rnd] = Window(min(core), max(core), med)
    return out


def effective_round(kickoff: datetime | None, original: int, windows: dict[int, Window],
                    outlier_days: float) -> int | None:
    """Rodada onde o jogo conta. None = sem data (adiado sem remarcação)."""
    if kickoff is None:
        return None
    if not windows:
        return original
    # a tolerância (outlier_days) só serve para calcular as janelas centrais; a atribuição
    # é sempre a rodada mais próxima (dentro da própria janela, distância 0 = original).
    # Empate de distância -> a rodada posterior.
    return min(windows, key=lambda r: (windows[r].distance(kickoff), -r))
