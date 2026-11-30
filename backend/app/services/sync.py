"""Sincronização com o Flashscore: calendário, elencos e eventos das partidas."""
from __future__ import annotations

import hashlib
import json
import logging
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.timeutil import local, now
from app.db.models import (
    EventKind, Match, MatchEvent, MatchStatus, Player, Round, RoundStatus, Season,
)
from app.domain.rounds import core_windows, effective_round
from app.integrations.flashscore.adapter import SummaryDTO
from app.integrations.flashscore.client import FlashscoreClient
from app.integrations.flashscore.dto import MatchDTO
from app.integrations.flashscore.errors import FlashscoreError
from app.services.catalog import ensure_season, refresh_player_search, upsert_team_from_ref
from app.services.emails import queue_admin

log = logging.getLogger("sync")

UNPLAYED = (MatchStatus.postponed, MatchStatus.cancelled, MatchStatus.abandoned, MatchStatus.interrupted)
FINAL = (MatchStatus.finished, MatchStatus.awarded)


def get_or_create_round(db: Session, season: Season, number: int) -> Round:
    rnd = db.scalar(select(Round).where(Round.season_id == season.id, Round.number == number))
    if rnd is None:
        rnd = Round(season_id=season.id, number=number, status=RoundStatus.scheduled)
        db.add(rnd)
        db.flush()
    return rnd


def apply_match_dto(db: Session, season: Season, dto: MatchDTO, rounds: dict[int, Round]) -> Match | None:
    match = db.scalar(select(Match).where(Match.flashscore_id == dto.flashscore_id))
    if match is None:
        if dto.round_number is None:
            return None  # sem rodada (ex.: /matches por dia): só atualizamos jogos conhecidos
        rnd = rounds.setdefault(dto.round_number, get_or_create_round(db, season, dto.round_number))
        home = upsert_team_from_ref(db, dto.home)
        away = upsert_team_from_ref(db, dto.away)
        match = Match(flashscore_id=dto.flashscore_id, season_id=season.id, original_round_id=rnd.id,
                      home_team_id=home.id, away_team_id=away.id)
        db.add(match)
    if match.manual_override:  # resultado corrigido pelo admin: só a data pode mudar
        match.kickoff_at = dto.kickoff_at or match.kickoff_at
        match.last_synced_at = now()
        db.flush()
        return match
    status = MatchStatus(dto.status)
    if match.status in FINAL and status not in FINAL and status != MatchStatus.live:
        log.warning("jogo %s voltou de %s para %s no Flashscore", dto.flashscore_id, match.status, status)
    if match.kickoff_at != dto.kickoff_at and match.kickoff_at is not None:
        log.info("jogo %s remarcado: %s -> %s", dto.flashscore_id, match.kickoff_at, dto.kickoff_at)
    match.kickoff_at = dto.kickoff_at
    match.status = status
    match.home_score, match.away_score = dto.home_score, dto.away_score
    if status in FINAL and match.finished_at is None:
        match.finished_at = dto.finished_at or now()
    match.last_synced_at = now()
    db.flush()
    return match


def recompute_effective_rounds(db: Session, season: Season) -> list[Match]:
    """Atualiza matches.effective_round_id e as janelas das rodadas.
    Devolve os jogos cuja rodada efetiva mudou."""
    s = get_settings()
    rounds = {r.id: r for r in db.scalars(select(Round).where(Round.season_id == season.id))}
    by_number = {r.number: r for r in rounds.values()}
    matches = db.scalars(select(Match).where(Match.season_id == season.id)).all()
    kick = defaultdict(list)
    for m in matches:
        if m.kickoff_at and m.status not in (MatchStatus.cancelled,):
            kick[rounds[m.original_round_id].number].append(m.kickoff_at)
    windows = core_windows(kick, s.round_outlier_days)
    changed = []
    for m in matches:
        orig = rounds[m.original_round_id].number
        if m.status == MatchStatus.cancelled or (m.status in UNPLAYED and m.kickoff_at is None):
            eff = None
        elif m.status == MatchStatus.postponed:
            eff = None  # adiado sem nova data confirmada
        else:
            eff = effective_round(m.kickoff_at, orig, windows, s.round_outlier_days)
        new_id = by_number[eff].id if eff in by_number else None
        old_id = m.effective_round_id
        if old_id != new_id:
            # entrar/voltar na rodada original não é "movimento" (só sair dela ou ir para outra)
            if not (old_id is None and new_id == m.original_round_id):
                changed.append(m)
            m.effective_round_id = new_id
    for number, w in windows.items():
        r = by_number[number]
        r.first_kickoff, r.last_kickoff = w.start, w.end
    db.flush()
    return changed


def sync_calendar(db: Session, fs: FlashscoreClient, force: bool = False) -> dict:
    season = ensure_season(db, fs)
    dtos = fs.season_matches(force=force)
    rounds = {r.number: r for r in db.scalars(select(Round).where(Round.season_id == season.id))}
    n = 0
    for dto in sorted(dtos, key=lambda d: (d.round_number or 0)):
        if apply_match_dto(db, season, dto, rounds):
            n += 1
    changed = recompute_effective_rounds(db, season)
    for m in changed:
        _on_effective_round_changed(db, m)
    return {"matches": n, "rounds": len(rounds), "moved": len(changed)}


def _on_effective_round_changed(db: Session, match: Match) -> None:
    """Gancho para a regra de adiados (pendências e crédito na rodada B)."""
    try:
        from app.services.postponed import on_match_moved
    except ImportError:
        return
    on_match_moved(db, match)


# ------------------------------------------------------------------ eventos


def events_hash(summary: SummaryDTO) -> str:
    data = [summary.status, summary.home_score, summary.away_score] + [
        [e.kind, e.minute, e.side, e.player.flashscore_id if e.player else None] for e in summary.events
    ]
    return hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()


def _player_id(db: Session, ref, team_id: int | None) -> int | None:
    if ref is None:
        return None
    p = db.scalar(select(Player).where(Player.flashscore_id == ref.flashscore_id))
    if p is None:
        # jogador fora do elenco importado (ex.: recém-contratado): cria registro mínimo
        p = Player(flashscore_id=ref.flashscore_id, name=ref.name, team_id=team_id, active=True)
        db.add(p)
        db.flush()
        refresh_player_search(p)
    return p.id


def store_summary(db: Session, match: Match, summary: SummaryDTO) -> bool:
    """Grava os eventos da partida. Devolve True se algo mudou."""
    if match.manual_override:
        return False
    h = events_hash(summary)
    match.status = MatchStatus(summary.status)
    match.home_score, match.away_score = summary.home_score, summary.away_score
    if match.status in FINAL and match.finished_at is None:
        match.finished_at = now()
    if match.events_hash == h:
        return False
    match.events.clear()
    db.flush()
    for e in summary.events:
        # gol contra: o jogador é do time adversário ao lado beneficiado
        own = e.kind == "own_goal"
        player_side = ({"home": "away", "away": "home"}.get(e.side) if own else e.side)
        team_id = match.home_team_id if player_side == "home" else match.away_team_id if player_side else None
        match.events.append(MatchEvent(
            seq=e.seq, kind=EventKind(e.kind), minute=e.minute, side=e.side,
            player_id=_player_id(db, e.player, team_id),
            player_flashscore_id=e.player.flashscore_id if e.player else None,
            player_name=e.player.name if e.player else None,
            assist_player_id=_player_id(db, e.assist, team_id),
            assist_flashscore_id=e.assist.flashscore_id if e.assist else None,
            raw=e.raw,
        ))
    match.events_hash = h
    match.events_synced_at = now()
    match.stable_at = None
    db.flush()
    return True


def sync_match_events(db: Session, fs: FlashscoreClient, match: Match, force: bool = True) -> bool:
    summary = fs.summary(match.flashscore_id, force=force)
    if not summary.consistent:
        log.warning("súmula de %s não bate com o placar (%s x %s): %s", match.flashscore_id,
                    summary.home_score, summary.away_score, summary.goals_by_side)
    return store_summary(db, match, summary)


def poll_live(db: Session, fs: FlashscoreClient) -> dict:
    """Janela de jogo: atualiza status/placar e eventos dos jogos em andamento.
    Uma chamada /matches por dia cobre todos os jogos; súmula só dos ativos."""
    t = now()
    active = db.scalars(select(Match).where(
        Match.kickoff_at <= t + timedelta(minutes=5),
        Match.kickoff_at >= t - timedelta(hours=4),
        or_(Match.status.in_([MatchStatus.scheduled, MatchStatus.live]), Match.stable_at.is_(None)),
        Match.finished_at.is_(None) | (Match.finished_at >= t - timedelta(minutes=30)),
    )).all()
    if not active:
        return {"active": 0}
    season = db.get(Season, active[0].season_id)
    days = {local(m.kickoff_at).date() for m in active}
    for d in days:
        for dto in fs.matches_on(d, force=True):
            apply_match_dto(db, season, dto, {})
    updated = 0
    for m in active:
        if m.status in (MatchStatus.live,) + FINAL:
            try:
                updated += sync_match_events(db, fs, m)
            except FlashscoreError as exc:
                log.error("eventos de %s indisponíveis agora: %s", m.flashscore_id, exc)
    return {"active": len(active), "updated": updated}


def recheck_finished(db: Session, fs: FlashscoreClient) -> dict:
    """Reconferência N horas após o apito final (captura correções de súmula).
    Estável = a nova leitura não mudou nada em relação à anterior."""
    s = get_settings()
    wait = timedelta(hours=s.stability_recheck_hours)
    t = now()
    candidates = db.scalars(select(Match).where(
        Match.status.in_(FINAL), Match.stable_at.is_(None), Match.finished_at <= t - wait,
        Match.events_synced_at.is_not(None),  # sem eventos ainda: ver matches_needing_events
    )).all()
    stable = changed = 0
    for m in candidates:
        if t - max(m.finished_at, m.events_synced_at) < wait:
            continue
        try:
            summary = fs.summary(m.flashscore_id, force=True)
        except FlashscoreError as exc:
            log.error("reconferência de %s falhou; tenta de novo no próximo ciclo: %s", m.flashscore_id, exc)
            continue
        if store_summary(db, m, summary):
            changed += 1
            log.info("súmula de %s mudou na reconferência; nova checagem em %s", m.flashscore_id, wait)
            continue
        if not summary.consistent:
            queue_admin(db, template="admin_alert", dedupe_key=f"inconsistent:{m.id}", context={
                "title": f"Súmula inconsistente: {m.label}",
                "message": "Os gols registrados nos eventos não batem com o placar oficial. "
                           "A rodada só será corrigida depois que os dados se estabilizarem ou "
                           "você corrigir o resultado manualmente.", "link": ""})
            continue
        m.stable_at = t
        stable += 1
    db.flush()
    return {"stable": stable, "changed": changed}


def matches_needing_events(db: Session) -> list[Match]:
    """Jogos encerrados sem eventos gravados (ex.: após um período fora do ar)."""
    return db.scalars(select(Match).where(Match.status.in_(FINAL), Match.events_synced_at.is_(None))).all()

