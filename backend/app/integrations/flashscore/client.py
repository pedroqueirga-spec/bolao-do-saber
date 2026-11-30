"""FlashscoreClient: acesso ao scraper local com cache em banco, retry com
backoff exponencial, timeout e logs. Devolve somente DTOs (via adapter)."""
from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy.orm import Session
from tenacity import (
    RetryError, Retrying, retry_if_exception, stop_after_attempt, wait_exponential,
)

from app.core.config import Settings, get_settings
from app.core.timeutil import now
from app.db.models import ApiCache
from app.integrations.flashscore import adapter
from app.integrations.flashscore.dto import (
    MatchDTO, PlayerDetailsDTO, SquadDTO, StandingRow, TopScorerDTO, TournamentDTO,
)
from app.integrations.flashscore.errors import FlashscoreError

log = logging.getLogger("flashscore")

# TTL padrão do cache por endpoint (segundos)
TTL = {
    "/tournaments/details": 24 * 3600,
    "/tournaments/results": 15 * 60,
    "/tournaments/fixtures": 15 * 60,
    "/tournaments/standings": 30 * 60,
    "/tournaments/top-scorers": 6 * 3600,
    "/matches": 60,
    "/matches/details": 60,
    "/matches/summary": 60,
    "/teams/squad": 24 * 3600,
    "/players/details": 7 * 24 * 3600,
    "/search": 7 * 24 * 3600,
}


class _Retryable(Exception):
    pass


def _cache_key(path: str, params: dict) -> str:
    raw = path + "?" + json.dumps(params, sort_keys=True, ensure_ascii=False)
    if len(raw) <= 300:
        return raw
    return path + "#" + hashlib.sha256(raw.encode()).hexdigest()


class FlashscoreClient:
    def __init__(
        self,
        db: Session | None = None,
        settings: Settings | None = None,
        http: httpx.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.s = settings or get_settings()
        self.db = db
        self.http = http or httpx.Client(base_url=self.s.flashscore_base_url,
                                         timeout=self.s.flashscore_timeout_seconds)
        self._sleep = sleep

    # ------------------------------------------------------------ baixo nível

    def _fetch(self, path: str, params: dict) -> Any:
        def attempt() -> Any:
            try:
                resp = self.http.get(path, params=params)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                log.warning("flashscore: falha de rede em %s %s: %s", path, params, exc)
                raise _Retryable(str(exc)) from exc
            if resp.status_code >= 500 or resp.status_code == 429:
                log.warning("flashscore: HTTP %s em %s %s", resp.status_code, path, params)
                raise _Retryable(f"HTTP {resp.status_code}")
            try:
                data = resp.json()
            except ValueError as exc:
                raise _Retryable("resposta não é JSON") from exc
            if resp.status_code >= 400:
                # parâmetro inválido etc.: não adianta repetir
                raise FlashscoreError(f"HTTP {resp.status_code} em {path}: {data}")
            if isinstance(data, dict) and "error" in data and len(data) <= 2:
                msg = str(data["error"])
                if "Invalid parameters" in msg or "needs a competition" in msg:
                    raise FlashscoreError(f"{path}: {msg}")
                log.warning("flashscore: erro upstream em %s: %s", path, msg)
                raise _Retryable(msg)
            return data

        retrying = Retrying(
            stop=stop_after_attempt(self.s.flashscore_max_retries),
            wait=wait_exponential(multiplier=self.s.flashscore_backoff_base_seconds, min=0, max=60),
            retry=retry_if_exception(lambda e: isinstance(e, _Retryable)),
            sleep=self._sleep,
            reraise=False,
        )
        try:
            return retrying(attempt)
        except RetryError as exc:
            last = exc.last_attempt.exception()
            log.error("flashscore: desistindo após %s tentativas em %s %s: %s",
                      self.s.flashscore_max_retries, path, params, last)
            raise FlashscoreError(f"falha ao consultar {path}: {last}") from last

    def get(self, path: str, params: dict | None = None, *, ttl: int | None = None,
            force: bool = False) -> Any:
        """GET com cache em banco. `force=True` ignora o cache fresco.
        Se o scraper falhar e houver cache vencido, devolve o cache (com aviso)."""
        params = {k: v for k, v in (params or {}).items() if v is not None}
        key = _cache_key(path, params)
        ttl = TTL.get(path, 300) if ttl is None else ttl
        cached = self.db.get(ApiCache, key) if self.db is not None else None
        if cached and not force and cached.expires_at > now():
            return cached.payload
        try:
            data = self._fetch(path, params)
        except FlashscoreError:
            if cached is not None:
                log.warning("flashscore: usando cache vencido para %s", key)
                return cached.payload
            raise
        if self.db is not None:
            ts = now()
            if cached is None:
                cached = ApiCache(key=key, endpoint=path)
                self.db.add(cached)
            cached.payload = data
            cached.fetched_at = ts
            cached.expires_at = ts + timedelta(seconds=ttl)
            self.db.flush()
        return data

    # ------------------------------------------------------------ alto nível

    @property
    def tournament_link(self) -> str:
        return self.s.flashscore_tournament_link

    def tournament(self) -> TournamentDTO:
        return adapter.parse_tournament(self.get("/tournaments/details", {"tournament": self.tournament_link}))

    def _paged(self, path: str, force: bool) -> list[dict]:
        first = self.get(path, {"tournament": self.tournament_link}, force=force)
        pages = [first]
        total = int(first.get("total_pages") or 1) if isinstance(first, dict) else 1
        for p in range(2, total + 1):
            pages.append(self.get(path, {"tournament": self.tournament_link, "page": p}, force=force))
        return pages

    def season_matches(self, force: bool = False) -> list[MatchDTO]:
        """Todos os jogos da temporada (resultados + próximos), deduplicados.
        Um jogo que aparece nas duas listas fica com a versão de `results`."""
        fixtures = self._paged("/tournaments/fixtures", force)
        results = self._paged("/tournaments/results", force)
        return adapter.parse_match_list(fixtures + results)

    def matches_on(self, day: date, force: bool = False) -> list[MatchDTO]:
        payload = self.get("/matches", {"sport": "football", "date": day.isoformat(),
                                         "timezone": self.s.timezone}, force=force)
        return adapter.parse_matches_by_day(payload, self.tournament_link)

    def summary(self, match_id: str, force: bool = False) -> adapter.SummaryDTO:
        return adapter.parse_summary(self.get("/matches/summary", {"match": match_id}, force=force))

    def standings(self, force: bool = False) -> list[StandingRow]:
        t = self.tournament()
        ref = f"{t.tournament_id}:{t.stage_id}"
        return adapter.parse_standings(self.get("/tournaments/standings", {"tournament": ref}, force=force))

    def top_scorers(self) -> list[TopScorerDTO]:
        t = self.tournament()
        ref = f"{t.tournament_id}:{t.stage_id}"
        return adapter.parse_top_scorers(self.get("/tournaments/top-scorers", {"tournament": ref}))

    def squad(self, team_link: str, force: bool = False) -> SquadDTO:
        return adapter.parse_squad(self.get("/teams/squad", {"team": team_link}, force=force))

    def player_details(self, player_link: str) -> PlayerDetailsDTO:
        return adapter.parse_player_details(self.get("/players/details", {"player": player_link}))
