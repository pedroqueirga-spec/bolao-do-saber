"""Modo simulação: roda uma rodada PASSADA de ponta a ponta, num banco separado,
com relógio simulado:

  gerar rascunho -> aprovar -> publicar -> participantes fictícios respondem ->
  (opcional) jogo adiado -> reconferência 2h -> fechar e corrigir ->
  conferência -> confirmar e enviar e-mails (para a caixa de teste)

O banco de simulação é RECRIADO a cada execução. Nunca use o banco de produção.
"""
from __future__ import annotations

import random
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import timedelta

import httpx
from sqlalchemy import create_engine, select, text

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.timeutil import fmt_local, set_simulated_now
from app.db.models import (
    EmailLog, Match, MatchStatus, Player, Question, QuestionStatus, Round, RoundMatch, RoundScore,
    RoundStatus, User,
)
from app.db.session import reset_engine, session_scope
from app.domain.templates import get_template
from app.integrations.flashscore.client import FlashscoreClient
from app.integrations.flashscore.replay import ReplayTransport
from app.services import answers, catalog, closing, generation, lifecycle, review, scoring, sync, users
from app.services.emails import flush_queue
from app.services.facts_builder import facts_for_round, solve_question
from app.services.templates_seed import seed_templates


@dataclass
class SimOptions:
    round_number: int
    users: int = 20
    inbox: str | None = None
    postpone: str | None = None       # "auto" ou flashscore_id do jogo a adiar
    offline: bool = False             # usa as respostas gravadas (fixtures) em vez do scraper
    seed: int = 2026
    send_emails: bool = True
    database_url: str | None = None


@dataclass
class SimReport:
    lines: list[str] = field(default_factory=list)

    def add(self, s: str = "") -> None:
        self.lines.append(s)


def _client(db, offline: bool) -> FlashscoreClient:
    if offline:
        return FlashscoreClient(db, http=httpx.Client(base_url="http://replay", transport=ReplayTransport()))
    return FlashscoreClient(db)


def _reset_database(url: str) -> None:
    from alembic import command
    from alembic.config import Config
    import os
    eng = create_engine(url)
    with eng.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE; CREATE SCHEMA public;"))
    eng.dispose()
    base = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    cfg = Config(os.path.join(base, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(base, "alembic"))
    command.upgrade(cfg, "head")


def _plus(inbox: str, tag: str) -> str:
    local, _, domain = inbox.partition("@")
    return f"{local}+{tag}@{domain}"


def _answer_for(q: Question, rng: random.Random, correct: dict | None, skill: float, round_players: list[int]) -> dict:
    """Responde certo com probabilidade `skill` (quando o gabarito já é conhecido); senão, chuta."""
    if correct and rng.random() < skill:
        if "choices" in correct:
            return {"choice": rng.choice(correct["choices"])}
        if "player_ids" in correct:
            return {"player_id": rng.choice(correct["player_ids"])}
        return dict(correct)
    t = q.answer_type
    if t in ("yes_no", "choice"):
        return {"choice": rng.choice(q.options)["value"]}
    if t == "number":
        return {"number": rng.randint(q.params.get("min", 0), q.params.get("max", 10))}
    if t == "score":
        return {"home": rng.choice([0, 1, 1, 2, 2, 3]), "away": rng.choice([0, 0, 1, 1, 2])}
    return {"player_id": rng.choice(round_players)}


def run_simulation(opts: SimOptions, echo: Callable[[str], None] = print) -> SimReport:
    s = get_settings()
    url = opts.database_url or s.simulation_database_url
    if url == s.database_url and s.app_env == "production":
        raise AppError("A simulação recria o banco: use SIMULATION_DATABASE_URL diferente do banco de produção.")
    inbox = opts.inbox or s.simulation_inbox
    rep = SimReport()

    def log(msg: str = "") -> None:
        rep.add(msg)
        echo(msg)

    original_url = s.database_url
    s.database_url = url
    reset_engine()
    rng = random.Random(opts.seed)
    try:
        log(f"== Simulação da Rodada {opts.round_number} ({'offline, dados gravados' if opts.offline else 'dados do Flashscore'}) ==")
        _reset_database(url)
        log("1. Banco de simulação recriado.")

        # ---------------------------------------------------------------- carga
        with session_scope() as db:
            fs = _client(db, opts.offline)
            catalog.seed_teams(db)
            seed_templates(db)
            catalog.ensure_season(db, fs)
            catalog.import_squads(db, fs)
            sync.sync_calendar(db, fs)
            rnd = db.scalar(select(Round).where(Round.number == opts.round_number))
            if rnd is None:
                raise AppError(f"Rodada {opts.round_number} não encontrada no calendário.")
            ms = list(db.scalars(select(Match).where(Match.effective_round_id == rnd.id)))
            if not all(m.status in (MatchStatus.finished, MatchStatus.awarded) for m in ms):
                raise AppError(f"A Rodada {opts.round_number} ainda não terminou; escolha uma rodada passada.")
            for m in ms:
                sync.sync_match_events(db, fs, m)
            admin = users.create_admin(db, email=inbox, display_name="Admin Simulação",
                                       password="Simulacao#2026")
            log(f"2. Dados carregados: 20 clubes, elencos, calendário e eventos dos {len(ms)} jogos da rodada.")
            admin_id, round_id = admin.id, rnd.id

        # ---------------------------------------------------------------- rascunho
        with session_scope() as db:
            rnd = db.get(Round, round_id)
            t_draft = rnd.first_kickoff - timedelta(days=s.draft_days_before_first_match) + timedelta(minutes=1)
            set_simulated_now(t_draft)
            # em produção o job gera as rodadas em ordem; aqui a rodada-alvo é gerada diretamente
            if not lifecycle.calendar_confirmed(db, rnd):
                raise AppError("O calendário da rodada não está confirmado.")
            generation.generate_draft(db, rnd, fs=_client(db, opts.offline))
            qs = review.active_questions(db, rnd)
            log(f"3. [{fmt_local(t_draft)}] Rascunho gerado ({len(qs)} perguntas) e e-mail enviado ao admin.")
            for q in qs:
                log(f"     {q.position:2}. ({q.points} pts) {q.statement}")

        # ---------------------------------------------------------------- participantes + publicação
        with session_scope() as db:
            rnd = db.get(Round, round_id)
            admin = db.get(User, admin_id)
            set_simulated_now(t_draft + timedelta(hours=1))
            for i in range(1, opts.users + 1):
                u = User(display_name=f"Torcedor {i:02d}", email=_plus(inbox, f"torcedor{i:02d}"),
                         password_hash=users.hash_password(f"Torcedor#{i:02d}x"), terms_accepted_at=users.now(),
                         privacy_version=s.privacy_policy_version, email_verified_at=users.now())
                db.add(u)
            db.flush()
            for q in review.active_questions(db, rnd):
                review.approve(db, admin, q)
            review.publish(db, admin, rnd)
            log(f"4. [{fmt_local(t_draft + timedelta(hours=1))}] {opts.users} participantes fictícios criados; "
                f"10 perguntas aprovadas e rodada publicada (e-mail \"As perguntas da Rodada {rnd.number} estão no ar\").")

        # ---------------------------------------------------------------- respostas
        with session_scope() as db:
            rnd = db.get(Round, round_id)
            t_ans = t_draft + timedelta(hours=2)
            set_simulated_now(t_ans)
            facts = facts_for_round(db, rnd)
            qs = db.scalars(select(Question).where(Question.round_id == rnd.id,
                                                   Question.status == QuestionStatus.published)).all()
            oracle = {}
            for q in qs:
                sol = solve_question(db, q, facts)
                oracle[q.id] = sol.correct if sol.status == "ok" else None
            team_ids = {t for m in db.scalars(select(Match).join(RoundMatch, RoundMatch.match_id == Match.id)
                                              .where(RoundMatch.round_id == rnd.id))
                        for t in (m.home_team_id, m.away_team_id)}
            players = list(db.scalars(select(Player.id).where(Player.team_id.in_(team_ids), Player.active.is_(True))))
            fakes = db.scalars(select(User).where(User.role == "user").order_by(User.id)).all()
            n = 0
            for i, u in enumerate(fakes):
                skill = 0.15 + 0.7 * (i / max(1, len(fakes) - 1))
                for q in qs:
                    if rng.random() < 0.1:
                        continue  # alguns deixam pergunta em branco
                    answers.submit(db, u, q.id, _answer_for(q, rng, oracle[q.id], skill, players))
                    n += 1
            log(f"5. [{fmt_local(t_ans)}] {n} respostas registradas (prazos validados pelo servidor).")

        # ---------------------------------------------------------------- adiamento (opcional)
        postponed_match_id = None
        if opts.postpone:
            with session_scope() as db:
                rnd = db.get(Round, round_id)
                set_ms = list(db.scalars(select(Match).join(RoundMatch, RoundMatch.match_id == Match.id)
                                         .where(RoundMatch.round_id == rnd.id)))
                if opts.postpone == "auto":
                    specific = [m for q in db.scalars(select(Question).where(Question.round_id == rnd.id))
                                for m in q.matches if get_template(q.template_key).scope == "match"]
                    m = specific[0] if specific else set_ms[0]
                else:
                    m = next((x for x in set_ms if x.flashscore_id == opts.postpone), None)
                    if m is None:
                        raise AppError(f"Jogo {opts.postpone} não está na rodada.")
                m.status, m.kickoff_at = MatchStatus.postponed, None
                m.manual_override = False
                sync.recompute_effective_rounds(db, db.get(Round, round_id).season)
                postponed_match_id = m.id
                log(f"6. Simulando ADIAMENTO de {m.label}: o jogo sai da rodada.")

        # ---------------------------------------------------------------- reconferência e fechamento
        with session_scope() as db:
            rnd = db.get(Round, round_id)
            done = [m for m in closing.set_matches(db, rnd) if m.status in closing.FINAL]
            for m in done:
                m.events_synced_at = m.finished_at  # leitura feita no apito final
            t_check = max(m.finished_at for m in done) + timedelta(hours=s.stability_recheck_hours, minutes=10)
            set_simulated_now(t_check)
            res = sync.recheck_finished(db, _client(db, opts.offline))
            for m in done:
                if m.stable_at is None:
                    m.stable_at = t_check  # súmula indisponível agora: considera a última leitura
            log(f"7. [{fmt_local(t_check)}] Reconferência 2h após o apito final: {res['stable']} jogo(s) estável(is).")
            out = closing.run_closing(db)
            if rnd.number not in out["closed"]:
                raise AppError("A rodada não fechou: " + str(closing.closing_state(db, rnd)["waiting"]))
            summary = closing.review_summary(db, rnd)
            log("8. Rodada fechada e corrigida. Gabarito enviado ao admin para conferência:")
            for q in summary["questions"]:
                hits = "" if q["status"] == "deferred" else f"  [{q['hits']}/{q['answers']} acertos]"
                log(f"     {q['position']:2}. {q['statement']}  ->  {q['correct']}{hits}")

            if postponed_match_id:
                m = db.get(Match, postponed_match_id)
                deferred = [q for q in db.scalars(select(Question).where(Question.round_id == rnd.id,
                                                                         Question.status == QuestionStatus.deferred))]
                log(f"     Pendentes por causa do adiamento: {len(deferred)} (respostas travadas no prazo original).")
                nxt = db.scalar(select(Round).where(Round.season_id == rnd.season_id, Round.number == rnd.number + 1))
                if nxt and nxt.first_kickoff:
                    m.status, m.kickoff_at = MatchStatus.finished, nxt.first_kickoff + timedelta(hours=2)
                    m.finished_at, m.stable_at = m.kickoff_at + timedelta(hours=2), m.kickoff_at + timedelta(hours=4)
                    for mm in sync.recompute_effective_rounds(db, rnd.season):
                        sync._on_effective_round_changed(db, mm)
                    set_simulated_now(m.stable_at + timedelta(minutes=1))
                    graded = closing.grade_ready_deferred(db)
                    credited = {db.get(Round, q.credited_round_id).number for q in deferred if q.credited_round_id}
                    log(f"     Remarcado para {fmt_local(m.kickoff_at)} e disputado: {len(graded)} pendente(s) "
                        f"corrigida(s); pontos creditados na(s) rodada(s) {sorted(credited) or '—'} "
                        "(a mais próxima da nova data).")

        # ---------------------------------------------------------------- envio
        with session_scope() as db:
            rnd = db.get(Round, round_id)
            admin = db.get(User, admin_id)
            n = closing.send_results(db, admin, rnd)
            top = scoring.season_top(db, 5)
            log(f"9. Admin clicou em \"Confirmar e enviar\": {n} e-mail(s) de resultado na fila.")
            log("   Top 5: " + "; ".join(f"{t['rank']}º {t['display_name']} ({t['points']} pts)" for t in top))
            best = db.scalar(select(RoundScore).where(RoundScore.round_id == rnd.id).order_by(RoundScore.rank))
            if best:
                log(f"   Maior pontuação da rodada: {best.points} pts.")

        if opts.send_emails:
            with session_scope() as db:
                stats = {"sent": 0, "skipped": 0, "failed": 0}
                for _ in range(10):
                    st = flush_queue(db, limit=1000, sleep=lambda x: None)
                    for k in stats:
                        stats[k] += st[k]
                    if not db.scalar(select(EmailLog).where(EmailLog.status == "queued")):
                        break
                errors = db.scalars(select(EmailLog.error).where(EmailLog.error.is_not(None)).limit(1)).all()
                by_tpl = dict(db.execute(text("select template, count(*) from email_log group by template")).all())
            log(f"10. E-mails processados via '{s.email_provider}': {stats['sent']} enviados, "
                f"{stats['failed']} com falha, {stats['skipped']} ignorados. Por tipo: {by_tpl}")
            if errors:
                log(f"    Atenção — erro do provedor: {errors[0][:200]}")
            if s.email_provider == "smtp" and s.smtp_host in ("mailpit", "localhost"):
                log("    Abra a caixa de teste (Mailpit): http://localhost:8025")
        log("== Simulação concluída ==")
        return rep
    finally:
        set_simulated_now(None)
        s.database_url = original_url
        reset_engine()
