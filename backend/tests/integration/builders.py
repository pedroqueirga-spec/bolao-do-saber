"""Temporada sintética controlada para os testes de fechamento/adiados/pontuação."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db.models import (
    EventKind, Match, MatchEvent, MatchStatus, Player, Question, QuestionStatus, Round, RoundStatus, Season, Team,
)
from app.domain.templates import REGISTRY
from app.services import catalog, generation, sync
from app.services.templates_seed import seed_templates

UTC = timezone.utc
T0 = datetime(2027, 5, 1, 19, 0, tzinfo=UTC)  # sábado da Rodada 1


class World:
    def __init__(self, db, rounds: int = 3, per_round: int = 3, gap_days: int = 7):
        self.db = db
        catalog.seed_teams(db)
        seed_templates(db)
        self.teams = db.scalars(select(Team).order_by(Team.id)).all()
        self.season = Season(year=2027, name="Teste", flashscore_link="/x/", active=True)
        db.add(self.season)
        db.flush()
        self.rounds: dict[int, Round] = {}
        self.matches: dict[int, list[Match]] = {}
        for r in range(1, rounds + 1):
            rnd = Round(season_id=self.season.id, number=r, status=RoundStatus.scheduled)
            db.add(rnd)
            db.flush()
            self.rounds[r] = rnd
            self.matches[r] = []
            for i in range(per_round):
                h, a = self.teams[(2 * i + r) % 20], self.teams[(2 * i + 1 + 3 * r) % 20]
                if h.id == a.id:
                    a = self.teams[(2 * i + 5) % 20]
                m = Match(flashscore_id=f"R{r}M{i}", season_id=self.season.id, original_round_id=rnd.id,
                          home_team_id=h.id, away_team_id=a.id,
                          kickoff_at=T0 + timedelta(days=gap_days * (r - 1), hours=2 * i),
                          status=MatchStatus.scheduled)
                db.add(m)
                self.matches[r].append(m)
        db.flush()
        self.players: dict[int, Player] = {}
        for t in self.teams:
            p = Player(flashscore_id=f"P{t.id}", name=f"Atacante {t.name}", team_id=t.id, active=True)
            db.add(p)
            db.flush()
            catalog.refresh_player_search(p)
            self.players[t.id] = p
        sync.recompute_effective_rounds(db, self.season)
        for m in [m for ms in self.matches.values() for m in ms]:
            db.refresh(m)

    def m(self, r: int, i: int) -> Match:
        return self.matches[r][i]

    def kickoff_round(self, r: int) -> datetime:
        return self.rounds[r].first_kickoff

    def snapshot(self, r: int) -> None:
        rnd = self.rounds[r]
        generation.snapshot_round_matches(self.db, rnd, generation.round_candidate_matches(self.db, rnd))
        rnd.status = RoundStatus.in_review

    def question(self, r: int, key: str, variant: str | None = None, **match) -> Question:
        """Cria e publica uma pergunta do modelo `key` (variante opcional)."""
        rnd = self.rounds[r]
        ms = generation.round_candidate_matches(self.db, rnd)
        from app.db.models import RoundMatch
        in_set = [x for x in self.db.scalars(select(Match).join(RoundMatch, RoundMatch.match_id == Match.id)
                                             .where(RoundMatch.round_id == rnd.id))]
        ctx = generation.build_context(self.db, rnd, in_set or ms)
        drafts = REGISTRY[key].variants(ctx, None)
        if variant is not None:
            drafts = [d for d in drafts if d.variant == variant]
        if "match_id" in match:
            drafts = [d for d in drafts if d.params.get("match_id") == match["match_id"]]
        d = drafts[0]
        q = generation.save_draft(self.db, rnd, d, None, status=QuestionStatus.published)
        q.position = len(self.db.scalars(select(Question).where(Question.round_id == rnd.id)).all())
        rnd.status = RoundStatus.published
        self.db.flush()
        return q

    def finish(self, m: Match, home: int, away: int, events: list[tuple] = (), stable: bool = True) -> None:
        """events: (kind, side, team_id_do_jogador)"""
        m.status, m.home_score, m.away_score = MatchStatus.finished, home, away
        m.finished_at = (m.kickoff_at or T0) + timedelta(hours=2)
        m.events.clear()
        for seq, (kind, side, team_id) in enumerate(events, 1):
            p = self.players[team_id]
            m.events.append(MatchEvent(seq=seq, kind=EventKind(kind), side=side, player_id=p.id,
                                       player_flashscore_id=p.flashscore_id, player_name=p.name, raw={}))
        m.events_synced_at = m.finished_at
        m.stable_at = m.finished_at + timedelta(hours=2) if stable else None
        self.db.flush()

    def goals(self, m: Match, home: int, away: int) -> list[tuple]:
        return [("goal", "home", m.home_team_id)] * home + [("goal", "away", m.away_team_id)] * away
