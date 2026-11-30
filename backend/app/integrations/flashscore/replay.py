"""Transporte HTTP que responde com respostas JSON gravadas (fixtures).

Usado nos testes e no modo simulação offline: nenhum acesso ao scraper real.
Mapeamento endpoint -> arquivo em fixtures/:
  /tournaments/details        tournament_details.json
  /tournaments/standings      standings.json
  /tournaments/top-scorers    top_scorers.json
  /tournaments/results?page=N results_pN.json
  /tournaments/fixtures?page=N fixtures_pN.json
  /matches/summary?match=ID   summary/ID.json
  /matches/details?match=ID   details/match_ID.json
  /teams/squad?team=<link>    squads/<team_id>.json
  /players/details?player=<link> details/player_<id>.json
  /matches?date=D             matches_by_day_D.json
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import httpx

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _id_from_link(link: str) -> str:
    parts = [p for p in link.split("/") if p]
    return parts[-1] if parts else link


class ReplayTransport(httpx.BaseTransport):
    def __init__(self, root: Path = FIXTURES_DIR, overrides: dict[str, object] | None = None):
        self.root = root
        self.overrides = overrides or {}  # caminho relativo -> payload (para cenários de teste)
        self.calls: list[str] = []

    def _file_for(self, request: httpx.Request) -> str | None:
        path = request.url.path
        q = dict(request.url.params)
        if path == "/tournaments/details":
            return "tournament_details.json"
        if path == "/tournaments/standings":
            return "standings.json"
        if path == "/tournaments/top-scorers":
            return "top_scorers.json"
        if path in ("/tournaments/results", "/tournaments/fixtures"):
            kind = path.rsplit("/", 1)[-1]
            return f"{kind}_p{q.get('page', '1')}.json"
        if path == "/matches/summary":
            return f"summary/{q.get('match')}.json"
        if path == "/matches/details":
            return f"details/match_{q.get('match')}.json"
        if path == "/teams/squad":
            return f"squads/{_id_from_link(q.get('team', ''))}.json"
        if path == "/players/details":
            return f"details/player_{_id_from_link(q.get('player', ''))}.json"
        if path == "/matches" and q.get("date"):
            return f"matches_by_day_{q['date']}.json"
        return None

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        self.calls.append(str(request.url))
        rel = self._file_for(request)
        if rel is None:
            return httpx.Response(404, json={"error": f"sem fixture para {request.url.path}"})
        if rel in self.overrides:
            payload = self.overrides[rel]
            if isinstance(payload, httpx.Response):
                return payload
            return httpx.Response(200, json=payload)
        f = self.root / rel
        if not f.exists() or not re.fullmatch(r"[\w./-]+", rel):
            return httpx.Response(404, json={"error": f"fixture ausente: {rel}"})
        return httpx.Response(200, content=f.read_bytes(), headers={"content-type": "application/json"})


def load_fixture(rel: str, root: Path = FIXTURES_DIR):
    return json.loads((root / rel).read_text())


def replay_http(overrides: dict | None = None) -> httpx.Client:
    return httpx.Client(base_url="http://flashscore.test", transport=ReplayTransport(overrides=overrides))
