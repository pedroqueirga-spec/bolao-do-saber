"""Adapter: único módulo que conhece o formato JSON do flashscore-scraper.

Converte respostas em DTOs internos. Se o formato mudar, as funções daqui
levantam FlashscoreFormatError e os testes de contrato (fixtures gravadas)
apontam exatamente o que quebrou.

Regras observadas nos dados reais do Brasileirão 2026 (ver fixtures/):
- Gol de pênalti chega como incidente "Penalty Awarded" COM placar parcial
  (home_score/away_score); sem placar parcial = pênalti perdido/defendido.
- Gol contra ("Own goal"): `team` é o lado BENEFICIADO; confirmamos pelo placar.
- Segundo amarelo: um "Red Card" para um jogador que já tinha amarelo no jogo
  (ou um tipo explícito "Yellow/Red card", se o Flashscore usar).
- Vermelho para jogador no banco também é registrado como "Red Card".
- A paginação de /tournaments/results repete jogos entre páginas: deduplicamos.
"""
from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.core.timeutil import parse_iso
from app.integrations.flashscore.dto import (
    EventDTO, MatchDTO, PlayerDetailsDTO, PlayerRef, SquadDTO, SquadPlayerDTO,
    StandingRow, TeamRef, TopScorerDTO, TournamentDTO,
)
from app.integrations.flashscore.errors import FlashscoreFormatError

log = logging.getLogger(__name__)

# stage_id do Flashscore -> nosso MatchStatus (refs.STAGES do scraper)
_STAGE_STATUS = {
    1: "scheduled", 43: "scheduled",  # Scheduled, Delayed
    2: "live", 6: "live", 7: "live", 12: "live", 13: "live", 38: "live", 46: "live",
    42: "live",  # Awaiting updates: ainda não é resultado oficial
    45: "live",  # To finish
    3: "finished", 10: "finished", 11: "finished", 8: "finished",
    4: "postponed",
    5: "cancelled",
    36: "interrupted",
    37: "abandoned",
    54: "awarded", 9: "awarded",  # Awarded / Walkover
}
_STAGE_TEXT_STATUS = {
    "postponed": "postponed", "cancelled": "cancelled", "canceled": "cancelled",
    "interrupted": "interrupted", "abandoned": "abandoned", "awarded": "awarded",
    "walkover": "awarded", "finished": "finished", "scheduled": "scheduled",
}
_BUCKET_STATUS = {"scheduled": "scheduled", "live": "live", "finished": "finished"}

# Somente tempo regulamentar + acréscimos: ignora prorrogação e disputa de pênaltis.
_IGNORED_PERIODS = {"extra time", "penalties", "penalty shootout"}

_POSITION_PT = {
    "goalkeepers": "Goleiro", "goalkeeper": "Goleiro",
    "defenders": "Defensor", "defender": "Defensor",
    "midfielders": "Meio-campista", "midfielder": "Meio-campista",
    "forwards": "Atacante", "forward": "Atacante",
}
_NON_PLAYER_GROUPS = {"coach", "coaches", "staff", "manager"}


def _req(d: Any, key: str, ctx: str):
    if not isinstance(d, dict) or key not in d:
        raise FlashscoreFormatError(f"{ctx}: campo obrigatório ausente '{key}'")
    return d[key]


def _check_error(payload: Any, ctx: str) -> None:
    if not isinstance(payload, dict):
        raise FlashscoreFormatError(f"{ctx}: resposta não é um objeto JSON")
    if "error" in payload and len(payload) <= 2:
        raise FlashscoreFormatError(f"{ctx}: scraper respondeu erro: {payload['error']}")


def _int(v: Any) -> int | None:
    try:
        return int(v) if v is not None and v != "" else None
    except (TypeError, ValueError):
        return None


def parse_round_number(value: Any) -> int | None:
    if value is None:
        return None
    m = re.search(r"(\d+)", str(value))
    return int(m.group(1)) if m else None


def _team(d: dict, ctx: str) -> TeamRef:
    return TeamRef(
        flashscore_id=str(_req(d, "id", ctx)),
        name=str(_req(d, "name", ctx)),
        short_name=d.get("short_name"),
        link=d.get("link"),
        logo_url=d.get("logo"),
    )


def map_status(m: dict) -> str:
    stage_id = _int(m.get("stage_id"))
    if stage_id in _STAGE_STATUS:
        return _STAGE_STATUS[stage_id]
    stage = str(m.get("stage") or "").strip().lower()
    if stage in _STAGE_TEXT_STATUS:
        return _STAGE_TEXT_STATUS[stage]
    bucket = str(m.get("status") or "").lower()
    if bucket in _BUCKET_STATUS:
        return _BUCKET_STATUS[bucket]
    raise FlashscoreFormatError(f"status desconhecido: stage_id={stage_id} stage={stage!r} status={bucket!r}")


def parse_match(m: dict) -> MatchDTO:
    ctx = f"match {m.get('id')}"
    status = map_status(m)
    return MatchDTO(
        flashscore_id=str(_req(m, "id", ctx)),
        round_number=parse_round_number(m.get("round")),
        kickoff_at=parse_iso(m.get("start_time")),
        status=status,
        home=_team(_req(m, "home", ctx), ctx),
        away=_team(_req(m, "away", ctx), ctx),
        home_score=_int(m.get("home_score")),
        away_score=_int(m.get("away_score")),
        finished_at=parse_iso(m.get("end_time")) if status == "finished" else None,
    )


def parse_match_list(payloads: Iterable[dict]) -> list[MatchDTO]:
    """Aceita várias páginas de /tournaments/results|fixtures e deduplica por id
    (a paginação do scraper repete jogos entre páginas)."""
    seen: dict[str, MatchDTO] = {}
    for payload in payloads:
        _check_error(payload, "lista de jogos")
        matches = _req(payload, "matches", "lista de jogos")
        if not isinstance(matches, list):
            raise FlashscoreFormatError("lista de jogos: 'matches' não é lista")
        for m in matches:
            dto = parse_match(m)
            seen[dto.flashscore_id] = dto
    return list(seen.values())


def parse_matches_by_day(payload: dict, competition_link: str) -> list[MatchDTO]:
    """/matches?date=...: filtra só a competição desejada (o campo round vem nulo)."""
    _check_error(payload, "jogos do dia")
    out = []
    for comp in _req(payload, "competitions", "jogos do dia"):
        link = (comp.get("competition") or {}).get("link") or ""
        if link.rstrip("/").endswith(competition_link.rstrip("/")):
            out.extend(parse_match(m) for m in comp.get("matches", []))
    return out


# ------------------------------------------------------------------ eventos


@dataclass(frozen=True)
class SummaryDTO:
    match_flashscore_id: str
    status: str
    home_score: int | None
    away_score: int | None
    events: tuple[EventDTO, ...]
    updated_at: datetime | None

    @property
    def goals_by_side(self) -> dict[str, int]:
        c = {"home": 0, "away": 0}
        for e in self.events:
            if e.kind in ("goal", "penalty_goal", "own_goal") and e.side in c:
                c[e.side] += 1
        return c

    @property
    def consistent(self) -> bool:
        """Os gols reconstruídos a partir dos eventos batem com o placar oficial?"""
        if self.home_score is None or self.away_score is None:
            return True
        g = self.goals_by_side
        return g["home"] == self.home_score and g["away"] == self.away_score


def _player(p: Any) -> PlayerRef | None:
    if not isinstance(p, dict) or not p.get("id"):
        return None
    return PlayerRef(flashscore_id=str(p["id"]), name=str(p.get("name") or ""))


def _scoring_side(inc: dict, prev: tuple[int, int]) -> str | None:
    hs, as_ = _int(inc.get("home_score")), _int(inc.get("away_score"))
    if hs is None or as_ is None:
        return inc.get("team")
    if hs > prev[0]:
        return "home"
    if as_ > prev[1]:
        return "away"
    return inc.get("team")


def parse_summary(payload: dict) -> SummaryDTO:
    _check_error(payload, "súmula")
    ctx = f"súmula {payload.get('id')}"
    periods = _req(payload, "periods", ctx)
    if not isinstance(periods, list):
        raise FlashscoreFormatError(f"{ctx}: 'periods' não é lista")

    events: list[EventDTO] = []
    yellow_players: set[str] = set()
    score = (0, 0)
    seq = 0
    for period in periods:
        pname = str(period.get("period") or "").strip().lower()
        if pname in _IGNORED_PERIODS:
            continue
        for inc in _req(period, "incidents", ctx):
            itype = str(inc.get("type") or "").strip()
            low = itype.lower()
            player = _player(inc.get("player"))
            side = inc.get("team")
            kind: str | None = None

            if low == "goal":
                kind = "goal"
                side = _scoring_side(inc, score)
            elif low == "own goal":
                kind = "own_goal"
                side = _scoring_side(inc, score)  # lado beneficiado
            elif low in ("penalty awarded", "penalty", "penalty goal"):
                has_score = _int(inc.get("home_score")) is not None and _int(inc.get("away_score")) is not None
                kind = "penalty_goal" if has_score else "penalty_missed"
                if has_score:
                    side = _scoring_side(inc, score)
            elif low in ("penalty missed", "missed penalty"):
                kind = "penalty_missed"
            elif low in ("yellow/red card", "second yellow card", "yellow red card"):
                kind = "second_yellow"
            elif low == "red card":
                kind = "second_yellow" if player and player.flashscore_id in yellow_players else "red_card"
            elif low == "yellow card":
                kind = "yellow_card"
                if player:
                    yellow_players.add(player.flashscore_id)
            elif "var" in low.split() or low.startswith("var"):
                kind = "var"
            elif low.startswith("substitution"):
                kind = None
            else:
                log.warning("flashscore: tipo de incidente desconhecido %r em %s", itype, ctx)

            if kind in ("goal", "penalty_goal", "own_goal"):
                hs, as_ = _int(inc.get("home_score")), _int(inc.get("away_score"))
                if hs is not None and as_ is not None:
                    score = (hs, as_)
            if kind is None:
                continue
            seq += 1
            events.append(EventDTO(
                seq=seq, kind=kind, minute=inc.get("minute"), side=side, player=player,
                assist=_player(inc.get("assist_player")) if kind in ("goal", "penalty_goal") else None,
                raw={"type": itype, "reason": inc.get("reason"), "id": inc.get("id"),
                     "home_score": inc.get("home_score"), "away_score": inc.get("away_score"),
                     "period": period.get("period")},
            ))

    return SummaryDTO(
        match_flashscore_id=str(_req(payload, "id", ctx)),
        status=map_status(payload),
        home_score=_int(payload.get("home_score")),
        away_score=_int(payload.get("away_score")),
        events=tuple(events),
        updated_at=parse_iso(payload.get("updated_at")),
    )


# ------------------------------------------------------------- classificação


def parse_standings(payload: dict) -> list[StandingRow]:
    _check_error(payload, "classificação")
    rows = []
    for r in _req(payload, "standings", "classificação"):
        rows.append(StandingRow(
            rank=int(_req(r, "rank", "classificação")),
            team=_team(_req(r, "team", "classificação"), "classificação"),
            points=int(r.get("points") or 0),
            played=int(r.get("matches_played") or 0),
        ))
    return sorted(rows, key=lambda x: x.rank)


def parse_top_scorers(payload: dict) -> list[TopScorerDTO]:
    _check_error(payload, "artilharia")
    out = []
    for r in _req(payload, "top_scorers", "artilharia"):
        p = _player(r.get("player"))
        if not p:
            continue
        out.append(TopScorerDTO(player=p, team_flashscore_id=(r.get("team") or {}).get("id"),
                                goals=int(r.get("goals") or 0)))
    return sorted(out, key=lambda x: -x.goals)


def parse_tournament(payload: dict) -> TournamentDTO:
    _check_error(payload, "competição")
    return TournamentDTO(
        tournament_id=str(_req(payload, "id", "competição")),
        stage_id=str(_req(payload, "stage_id", "competição")),
        season_year=_int(payload.get("season_start_year")),
        name=payload.get("name"),
    )


# ------------------------------------------------------------------ elencos


def _known_name_from_link(link: str | None) -> str | None:
    if not link:
        return None
    m = re.search(r"/player/([^/]+)/", link)
    if not m:
        return None
    return m.group(1).replace("-", " ").strip() or None


def parse_squad(payload: dict) -> SquadDTO:
    _check_error(payload, "elenco")
    ctx = f"elenco {payload.get('id')}"
    team = TeamRef(flashscore_id=str(_req(payload, "id", ctx)), name=str(payload.get("name") or ""),
                   link=payload.get("link"), logo_url=payload.get("logo"))
    players: dict[str, SquadPlayerDTO] = {}
    for g in _req(payload, "groups", ctx):
        gname = str(g.get("name") or "").strip().lower()
        if gname in _NON_PLAYER_GROUPS:
            continue
        for p in g.get("players", []):
            ref = p.get("player") or {}
            if not ref.get("id"):
                continue
            players[str(ref["id"])] = SquadPlayerDTO(
                flashscore_id=str(ref["id"]),
                name=str(ref.get("name") or ""),
                known_name=_known_name_from_link(ref.get("link")),
                position=_POSITION_PT.get(gname),
                shirt_number=_int(p.get("shirt_number")),
                photo_url=ref.get("image"),
            )
    return SquadDTO(team=team, players=tuple(players.values()))


def parse_player_details(payload: dict) -> PlayerDetailsDTO:
    _check_error(payload, "jogador")
    pos = str(payload.get("position") or "").strip().lower()
    return PlayerDetailsDTO(
        flashscore_id=str(_req(payload, "id", "jogador")),
        full_name=payload.get("name"),
        position=_POSITION_PT.get(pos, payload.get("position")),
        team_flashscore_id=(payload.get("team") or {}).get("id"),
        photo_url=payload.get("image") or payload.get("photo"),
    )
