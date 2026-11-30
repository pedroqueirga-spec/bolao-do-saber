"""Fatos normalizados e imutáveis de um conjunto de jogos (rodada ou jogos
específicos). Toda correção é uma função pura sobre RoundFacts.

Definições oficiais do bolão (exibidas no regulamento):
- Vale só o tempo regulamentar + acréscimos (prorrogação e pênaltis não existem
  no Brasileirão; se existirem, são ignorados pelo adapter).
- Gol contra NÃO conta para o jogador; conta no placar do time beneficiado.
- Gol de pênalti conta para o jogador.
- Expulsão = vermelho direto ou segundo amarelo (inclui jogador no banco).
- Cartões amarelos = amarelos simples + segundo amarelo.
- O resultado é o oficial registrado no Flashscore.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field

GOAL_KINDS = ("goal", "penalty_goal")          # contam para o jogador
SCORE_KINDS = ("goal", "penalty_goal", "own_goal")
RED_KINDS = ("red_card", "second_yellow")
YELLOW_KINDS = ("yellow_card", "second_yellow")


@dataclass(frozen=True)
class EventFact:
    kind: str
    side: str | None
    player_id: int | None
    minute: str | None = None


@dataclass(frozen=True)
class MatchFact:
    id: int
    home_team_id: int
    away_team_id: int
    home_name: str
    away_name: str
    played: bool                 # encerrado (resultado oficial) e válido para esta correção
    home_score: int | None = None
    away_score: int | None = None
    events: tuple[EventFact, ...] = ()

    @property
    def label(self) -> str:
        return f"{self.home_name} x {self.away_name}"

    @property
    def total_goals(self) -> int:
        return (self.home_score or 0) + (self.away_score or 0)

    @property
    def result(self) -> str:  # home | away | draw
        if self.home_score > self.away_score:
            return "home"
        if self.home_score < self.away_score:
            return "away"
        return "draw"

    def count(self, kinds: tuple[str, ...]) -> int:
        return sum(1 for e in self.events if e.kind in kinds)

    def player_goals(self) -> Counter:
        return Counter(e.player_id for e in self.events if e.kind in GOAL_KINDS and e.player_id)


@dataclass(frozen=True)
class RoundFacts:
    matches: tuple[MatchFact, ...]
    player_names: dict[int, str] = field(default_factory=dict, compare=False, hash=False)
    team_names: dict[int, str] = field(default_factory=dict, compare=False, hash=False)

    @property
    def played(self) -> list[MatchFact]:
        return [m for m in self.matches if m.played]

    def match(self, match_id: int) -> MatchFact | None:
        return next((m for m in self.matches if m.id == match_id), None)

    def goals_by_player(self) -> Counter:
        c: Counter = Counter()
        for m in self.played:
            c.update(m.player_goals())
        return c

    def total_goals(self) -> int:
        return sum(m.total_goals for m in self.played)

    def red_cards(self) -> int:
        return sum(m.count(RED_KINDS) for m in self.played)

    def penalty_goals(self) -> int:
        return sum(m.count(("penalty_goal",)) for m in self.played)

    def penalties_missed(self) -> int:
        return sum(m.count(("penalty_missed",)) for m in self.played)

    def results(self) -> Counter:
        return Counter(m.result for m in self.played)

    def goals_scored_by_team(self) -> Counter:
        c: Counter = Counter()
        for m in self.played:
            c[m.home_team_id] += m.home_score or 0
            c[m.away_team_id] += m.away_score or 0
        return c

    def goals_conceded_by_team(self) -> Counter:
        c: Counter = Counter()
        for m in self.played:
            c[m.home_team_id] += m.away_score or 0
            c[m.away_team_id] += m.home_score or 0
        return c

    def max_player_goals_in_a_match(self) -> int:
        return max((max(m.player_goals().values(), default=0) for m in self.played), default=0)

    def scoreless_draws(self) -> int:
        return sum(1 for m in self.played if m.total_goals == 0)
