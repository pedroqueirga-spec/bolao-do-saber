"""DTOs internos. O resto do sistema só conhece estes tipos, nunca o JSON do scraper."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class TeamRef:
    flashscore_id: str
    name: str
    short_name: str | None = None
    link: str | None = None
    logo_url: str | None = None


@dataclass(frozen=True)
class MatchDTO:
    flashscore_id: str
    round_number: int | None
    kickoff_at: datetime | None
    status: str  # valores de app.db.models.MatchStatus
    home: TeamRef
    away: TeamRef
    home_score: int | None
    away_score: int | None
    finished_at: datetime | None = None


@dataclass(frozen=True)
class PlayerRef:
    flashscore_id: str
    name: str


@dataclass(frozen=True)
class EventDTO:
    seq: int
    kind: str  # valores de app.db.models.EventKind
    minute: str | None
    side: str | None  # home | away
    player: PlayerRef | None
    assist: PlayerRef | None
    raw: dict = field(default_factory=dict, compare=False, hash=False)


@dataclass(frozen=True)
class MatchSummaryDTO:
    match: MatchDTO
    events: tuple[EventDTO, ...]


@dataclass(frozen=True)
class StandingRow:
    rank: int
    team: TeamRef
    points: int
    played: int


@dataclass(frozen=True)
class SquadPlayerDTO:
    flashscore_id: str
    name: str
    known_name: str | None  # derivado do slug do link (nome popular, ex.: "hulk")
    position: str | None
    shirt_number: int | None
    photo_url: str | None


@dataclass(frozen=True)
class SquadDTO:
    team: TeamRef
    players: tuple[SquadPlayerDTO, ...]


@dataclass(frozen=True)
class PlayerDetailsDTO:
    flashscore_id: str
    full_name: str | None
    position: str | None
    team_flashscore_id: str | None
    photo_url: str | None


@dataclass(frozen=True)
class TopScorerDTO:
    player: PlayerRef
    team_flashscore_id: str | None
    goals: int


@dataclass(frozen=True)
class TournamentDTO:
    tournament_id: str
    stage_id: str
    season_year: int | None
    name: str | None
